#!/usr/bin/env python3
"""
MFT Trading System - ML Engine Service
======================================

REST API service for ML model training and prediction.

Endpoints:
- GET /health - Health check
- POST /train/regime - Train regime classifier
- POST /train/direction - Train direction model
- POST /predict - Get predictions for features
- GET /models - List available models
"""

import os
import json
import logging
from datetime import datetime
from typing import Dict, List, Optional
from pathlib import Path
import numpy as np
import pandas as pd
import psycopg2
import joblib

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
import uvicorn

try:
    from xgboost import XGBClassifier
    XGBOOST_AVAILABLE = True
except ImportError:
    XGBOOST_AVAILABLE = False

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = FastAPI(title="MFT ML Engine", version="1.0.0")

# Model storage
MODELS_DIR = Path("/app/models")
MODELS_DIR.mkdir(exist_ok=True)

# In-memory models
loaded_models: Dict = {}


# =============================================================================
# DATABASE
# =============================================================================

class DatabaseConnection:
    def __init__(self):
        self.conn = None
        self._connect()
    
    def _connect(self):
        host = os.getenv('TIMESCALE_HOST', 'timescale-primary')
        port = int(os.getenv('TIMESCALE_PORT', 5432))
        database = os.getenv('TIMESCALE_DB', 'mft_timeseries')
        user = os.getenv('TIMESCALE_USER', 'mft_admin')
        password = os.getenv('TIMESCALE_PASSWORD', 'change_this_timescale_password')
        
        try:
            self.conn = psycopg2.connect(
                host=host, port=port, database=database,
                user=user, password=password
            )
            logger.info(f"Connected to TimescaleDB at {host}:{port}")
        except Exception as e:
            logger.error(f"Database connection failed: {e}")
    
    def get_training_data(self, symbol: str = 'NIFTY') -> pd.DataFrame:
        if not self.conn:
            return pd.DataFrame()
        
        query = """
            SELECT 
                s.timestamp, s.open, s.high, s.low, s.close, s.volume,
                v.close as vix
            FROM mft_spot_ohlcv s
            LEFT JOIN mft_vix v ON s.timestamp = v.timestamp
            WHERE s.symbol = %s
            ORDER BY s.timestamp
        """
        
        try:
            df = pd.read_sql(query, self.conn, params=(symbol,))
            return df
        except Exception as e:
            logger.error(f"Query failed: {e}")
            return pd.DataFrame()


db_conn: Optional[DatabaseConnection] = None


# =============================================================================
# FEATURE ENGINEERING
# =============================================================================

def calculate_features(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate features for ML models"""
    if df.empty:
        return df
    
    df = df.copy()
    
    # Price features
    df['returns_1'] = df['close'].pct_change(1)
    df['returns_5'] = df['close'].pct_change(5)
    df['returns_10'] = df['close'].pct_change(10)
    df['returns_20'] = df['close'].pct_change(20)
    
    # Volatility
    df['volatility_5'] = df['returns_1'].rolling(5).std()
    df['volatility_10'] = df['returns_1'].rolling(10).std()
    df['volatility_20'] = df['returns_1'].rolling(20).std()
    
    # Moving averages
    df['sma_5'] = df['close'].rolling(5).mean()
    df['sma_10'] = df['close'].rolling(10).mean()
    df['sma_20'] = df['close'].rolling(20).mean()
    df['sma_50'] = df['close'].rolling(50).mean()
    
    # Price relative to MAs
    df['price_sma5_ratio'] = df['close'] / df['sma_5']
    df['price_sma20_ratio'] = df['close'] / df['sma_20']
    df['sma5_sma20_ratio'] = df['sma_5'] / df['sma_20']
    
    # RSI
    delta = df['close'].diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / loss.replace(0, 0.0001)
    df['rsi'] = 100 - (100 / (1 + rs))
    
    # MACD
    ema12 = df['close'].ewm(span=12).mean()
    ema26 = df['close'].ewm(span=26).mean()
    df['macd'] = ema12 - ema26
    df['macd_signal'] = df['macd'].ewm(span=9).mean()
    df['macd_hist'] = df['macd'] - df['macd_signal']
    
    # ATR
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    df['atr'] = tr.rolling(14).mean()
    df['atr_pct'] = df['atr'] / df['close']
    
    # Bollinger Bands
    df['bb_middle'] = df['close'].rolling(20).mean()
    bb_std = df['close'].rolling(20).std()
    df['bb_upper'] = df['bb_middle'] + 2 * bb_std
    df['bb_lower'] = df['bb_middle'] - 2 * bb_std
    df['bb_width'] = (df['bb_upper'] - df['bb_lower']) / df['bb_middle']
    df['bb_position'] = (df['close'] - df['bb_lower']) / (df['bb_upper'] - df['bb_lower'])
    
    # VIX features
    if 'vix' in df.columns:
        df['vix'] = df['vix'].fillna(method='ffill')
        df['vix_sma5'] = df['vix'].rolling(5).mean()
        df['vix_change'] = df['vix'].pct_change(1)
    
    # Volume features
    df['volume_sma10'] = df['volume'].rolling(10).mean()
    df['volume_ratio'] = df['volume'] / df['volume_sma10']
    
    # Range
    df['range_pct'] = (df['high'] - df['low']) / df['close']
    
    return df


def label_regime(df: pd.DataFrame, forward_periods: int = 20) -> pd.DataFrame:
    """Label market regime based on future returns"""
    df = df.copy()
    
    # Future returns
    df['future_return'] = df['close'].pct_change(forward_periods).shift(-forward_periods)
    df['future_volatility'] = df['returns_1'].rolling(forward_periods).std().shift(-forward_periods)
    
    # Regime labels
    def classify_regime(row):
        ret = row['future_return']
        vol = row['future_volatility']
        
        if pd.isna(ret) or pd.isna(vol):
            return None
        
        if ret > 0.02:  # > 2% up
            return 0  # TRENDING_UP
        elif ret < -0.02:  # > 2% down
            return 1  # TRENDING_DOWN
        elif vol > 0.015:  # High volatility
            return 3  # VOLATILE_CHOPPY
        else:
            return 2  # RANGE_BOUND
    
    df['regime'] = df.apply(classify_regime, axis=1)
    
    return df


def label_direction(df: pd.DataFrame, forward_periods: int = 10) -> pd.DataFrame:
    """Label direction based on future returns"""
    df = df.copy()
    
    df['future_return'] = df['close'].pct_change(forward_periods).shift(-forward_periods)
    df['direction'] = (df['future_return'] > 0).astype(int)  # 1 = UP, 0 = DOWN
    
    return df


# =============================================================================
# MODEL TRAINING
# =============================================================================

FEATURE_COLUMNS = [
    'returns_5', 'returns_10', 'returns_20',
    'volatility_5', 'volatility_10', 'volatility_20',
    'price_sma5_ratio', 'price_sma20_ratio', 'sma5_sma20_ratio',
    'rsi', 'macd_hist', 'atr_pct', 'bb_width', 'bb_position',
    'volume_ratio', 'range_pct'
]


def train_regime_model(df: pd.DataFrame) -> Dict:
    """Train regime classification model"""
    if not XGBOOST_AVAILABLE:
        return {"error": "XGBoost not available"}
    
    # Calculate features and labels
    df = calculate_features(df)
    df = label_regime(df)
    
    # Drop NaN
    df = df.dropna(subset=FEATURE_COLUMNS + ['regime'])
    
    if len(df) < 100:
        return {"error": "Insufficient data"}
    
    X = df[FEATURE_COLUMNS].values
    y = df['regime'].values
    
    # Train/test split (time-based)
    split_idx = int(len(df) * 0.8)
    X_train, X_test = X[:split_idx], X[split_idx:]
    y_train, y_test = y[:split_idx], y[split_idx:]
    
    # Train model
    model = XGBClassifier(
        n_estimators=100,
        max_depth=5,
        learning_rate=0.1,
        random_state=42
    )
    model.fit(X_train, y_train)
    
    # Evaluate
    train_acc = model.score(X_train, y_train)
    test_acc = model.score(X_test, y_test)
    
    # Save model
    model_path = MODELS_DIR / "regime_classifier.joblib"
    joblib.dump(model, model_path)
    loaded_models['regime'] = model
    
    return {
        "model": "regime_classifier",
        "train_accuracy": train_acc,
        "test_accuracy": test_acc,
        "samples": len(df),
        "path": str(model_path)
    }


def train_direction_model(df: pd.DataFrame) -> Dict:
    """Train direction prediction model"""
    if not XGBOOST_AVAILABLE:
        return {"error": "XGBoost not available"}
    
    df = calculate_features(df)
    df = label_direction(df)
    
    df = df.dropna(subset=FEATURE_COLUMNS + ['direction'])
    
    if len(df) < 100:
        return {"error": "Insufficient data"}
    
    X = df[FEATURE_COLUMNS].values
    y = df['direction'].values
    
    split_idx = int(len(df) * 0.8)
    X_train, X_test = X[:split_idx], X[split_idx:]
    y_train, y_test = y[:split_idx], y[split_idx:]
    
    model = XGBClassifier(
        n_estimators=100,
        max_depth=4,
        learning_rate=0.1,
        random_state=42
    )
    model.fit(X_train, y_train)
    
    train_acc = model.score(X_train, y_train)
    test_acc = model.score(X_test, y_test)
    
    model_path = MODELS_DIR / "direction_model.joblib"
    joblib.dump(model, model_path)
    loaded_models['direction'] = model
    
    return {
        "model": "direction_model",
        "train_accuracy": train_acc,
        "test_accuracy": test_acc,
        "samples": len(df),
        "path": str(model_path)
    }


# =============================================================================
# PREDICTION
# =============================================================================

def predict(features: Dict) -> Dict:
    """Make predictions using loaded models"""
    results = {}
    
    # Convert features to array
    feature_values = [features.get(f, 0) for f in FEATURE_COLUMNS]
    X = np.array([feature_values])
    
    if 'regime' in loaded_models:
        regime_pred = loaded_models['regime'].predict(X)[0]
        regime_proba = loaded_models['regime'].predict_proba(X)[0]
        regime_names = ['TRENDING_UP', 'TRENDING_DOWN', 'RANGE_BOUND', 'VOLATILE_CHOPPY']
        results['regime'] = {
            'prediction': regime_names[int(regime_pred)],
            'confidence': float(max(regime_proba)),
            'probabilities': {regime_names[i]: float(p) for i, p in enumerate(regime_proba)}
        }
    
    if 'direction' in loaded_models:
        dir_pred = loaded_models['direction'].predict(X)[0]
        dir_proba = loaded_models['direction'].predict_proba(X)[0]
        results['direction'] = {
            'prediction': 'UP' if dir_pred == 1 else 'DOWN',
            'confidence': float(max(dir_proba)),
            'up_probability': float(dir_proba[1]) if len(dir_proba) > 1 else 0.5
        }
    
    return results


# =============================================================================
# API ENDPOINTS
# =============================================================================

@app.on_event("startup")
async def startup():
    global db_conn
    
    # Connect to database
    db_conn = DatabaseConnection()
    
    # Load existing models
    for model_name in ['regime_classifier', 'direction_model']:
        model_path = MODELS_DIR / f"{model_name}.joblib"
        if model_path.exists():
            try:
                key = 'regime' if 'regime' in model_name else 'direction'
                loaded_models[key] = joblib.load(model_path)
                logger.info(f"Loaded model: {model_name}")
            except Exception as e:
                logger.error(f"Failed to load {model_name}: {e}")
    
    logger.info("ML Engine started")


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "ml-engine",
        "timestamp": datetime.now().isoformat(),
        "models_loaded": list(loaded_models.keys()),
        "xgboost_available": XGBOOST_AVAILABLE
    }


@app.post("/train/regime")
async def train_regime(background_tasks: BackgroundTasks, symbol: str = "NIFTY"):
    if not db_conn:
        raise HTTPException(status_code=500, detail="Database not connected")
    
    df = db_conn.get_training_data(symbol)
    if df.empty:
        raise HTTPException(status_code=400, detail="No training data available")
    
    result = train_regime_model(df)
    return result


@app.post("/train/direction")
async def train_direction(symbol: str = "NIFTY"):
    if not db_conn:
        raise HTTPException(status_code=500, detail="Database not connected")
    
    df = db_conn.get_training_data(symbol)
    if df.empty:
        raise HTTPException(status_code=400, detail="No training data available")
    
    result = train_direction_model(df)
    return result


@app.post("/predict")
async def make_prediction(features: Dict):
    if not loaded_models:
        raise HTTPException(status_code=400, detail="No models loaded")
    
    return predict(features)


@app.get("/models")
async def list_models():
    models = []
    for model_file in MODELS_DIR.glob("*.joblib"):
        models.append({
            "name": model_file.stem,
            "path": str(model_file),
            "loaded": model_file.stem.replace('_model', '').replace('_classifier', '') in loaded_models
        })
    return {"models": models}


if __name__ == "__main__":
    port = int(os.getenv('PORT', '8014'))
    host = os.getenv('HOST', '0.0.0.0')
    uvicorn.run(app, host=host, port=port)

