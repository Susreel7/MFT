"""
MFT Trading System - Prediction Engine Service
===============================================

Real-time market regime and direction prediction using trained ML models.

Features:
- Load ONNX models for fast inference
- Real-time feature calculation
- Regime classification (TRENDING_UP, TRENDING_DOWN, RANGE_BOUND, VOLATILE_CHOPPY)
- Direction prediction with confidence threshold
- Redis stream publishing
- REST API for predictions

Endpoints:
- GET /health - Health check
- GET /prediction/{instrument} - Latest prediction
- GET /regime - Current regime
- GET /stats - Model performance stats
"""

import asyncio
import json
import time
import os
import logging
from datetime import datetime, timedelta
from typing import Dict, Optional, List
from dataclasses import dataclass, asdict
from enum import Enum
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
import uvicorn

# ONNX Runtime
try:
    import onnxruntime as ort
except ImportError:
    ort = None
    print("Warning: onnxruntime not installed. Using fallback.")

# Redis
try:
    import redis.asyncio as redis
except ImportError:
    import redis

# Model fallback
try:
    import joblib
except ImportError:
    joblib = None

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class MarketRegime(Enum):
    TRENDING_UP = "TRENDING_UP"
    TRENDING_DOWN = "TRENDING_DOWN"
    RANGE_BOUND = "RANGE_BOUND"
    VOLATILE_CHOPPY = "VOLATILE_CHOPPY"
    MARKET_CLOSED = "MARKET_CLOSED"
    UNKNOWN = "UNKNOWN"


class Direction(Enum):
    UP = "UP"
    DOWN = "DOWN"
    NEUTRAL = "NEUTRAL"


@dataclass
class Prediction:
    """Prediction result"""
    timestamp: int
    instrument: str
    regime: str
    direction: str
    confidence: float
    tradeable: bool
    regime_proba: Dict[str, float]
    direction_proba: Dict[str, float]
    features_used: int


@dataclass
class EngineStats:
    """Engine statistics"""
    predictions_made: int = 0
    regime_distribution: Dict[str, int] = None
    avg_confidence: float = 0.0
    tradeable_rate: float = 0.0
    uptime_seconds: float = 0.0
    last_prediction_time: int = 0
    
    def __post_init__(self):
        if self.regime_distribution is None:
            self.regime_distribution = {r.value: 0 for r in MarketRegime}


class FeatureBuffer:
    """Rolling buffer for feature calculation"""
    
    def __init__(self, max_size: int = 100):
        self.max_size = max_size
        self.data: List[Dict] = []
    
    def add(self, tick: Dict):
        """Add tick data"""
        self.data.append({
            'timestamp': tick.get('timestamp', time.time()),
            'open': tick.get('open', tick.get('last_price', 0)),
            'high': tick.get('high', tick.get('last_price', 0)),
            'low': tick.get('low', tick.get('last_price', 0)),
            'close': tick.get('last_price', tick.get('close', 0)),
            'volume': tick.get('volume', 0),
        })
        
        if len(self.data) > self.max_size:
            self.data.pop(0)
    
    def get_features(self) -> Optional[np.ndarray]:
        """Calculate features from buffer"""
        if len(self.data) < 30:
            return None
        
        df = self._to_dataframe()
        features = self._calculate_features(df)
        
        return features
    
    def _to_dataframe(self):
        """Convert buffer to DataFrame-like structure"""
        import pandas as pd
        return pd.DataFrame(self.data)
    
    def _calculate_features(self, df) -> np.ndarray:
        """Calculate all features"""
        # Regime features (22 features)
        regime_features = self._calc_regime_features(df)
        return regime_features
    
    def _calc_regime_features(self, df) -> np.ndarray:
        """Calculate regime classifier features"""
        close = df['close'].values
        high = df['high'].values
        low = df['low'].values
        volume = df['volume'].values
        
        # Momentum
        momentum_5 = (close[-1] / close[-6] - 1) * 100 if len(close) > 5 else 0
        momentum_10 = (close[-1] / close[-11] - 1) * 100 if len(close) > 10 else 0
        momentum_20 = (close[-1] / close[-21] - 1) * 100 if len(close) > 20 else 0
        
        # VWAP deviation (simplified)
        typical = (high + low + close) / 3
        vwap = np.sum(typical[-20:] * volume[-20:]) / np.sum(volume[-20:]) if np.sum(volume[-20:]) > 0 else close[-1]
        vwap_dev = (close[-1] - vwap) / vwap * 100 if vwap > 0 else 0
        
        # ATR
        tr = np.maximum(high[1:] - low[1:], 
                       np.maximum(abs(high[1:] - close[:-1]), 
                                  abs(low[1:] - close[:-1])))
        atr_14 = np.mean(tr[-14:]) if len(tr) >= 14 else np.mean(tr)
        atr_pct = atr_14 / close[-1] * 100 if close[-1] > 0 else 0
        atr_compression = atr_14 / np.mean(tr[-50:]) if len(tr) >= 50 and np.mean(tr[-50:]) > 0 else 1
        
        # VIX proxy
        vix_level = atr_pct * 15
        vix_change_5 = vix_level - (np.mean(tr[-10:-5]) / close[-6] * 100 * 15) if len(tr) >= 10 else 0
        vix_change_15 = vix_level - (np.mean(tr[-20:-15]) / close[-16] * 100 * 15) if len(tr) >= 20 else 0
        
        # Candlestick
        range_pct = (high[-1] - low[-1]) / close[-1] * 100 if close[-1] > 0 else 0
        body_pct = abs(close[-1] - df['open'].values[-1]) / close[-1] * 100 if close[-1] > 0 else 0
        
        body = close[-1] - df['open'].values[-1]
        if body >= 0:
            upper_wick = (high[-1] - close[-1]) / close[-1] * 100
            lower_wick = (df['open'].values[-1] - low[-1]) / close[-1] * 100
        else:
            upper_wick = (high[-1] - df['open'].values[-1]) / close[-1] * 100
            lower_wick = (close[-1] - low[-1]) / close[-1] * 100
        
        # Position in range
        rolling_high = np.max(high[-20:])
        rolling_low = np.min(low[-20:])
        pos_in_range = (close[-1] - rolling_low) / (rolling_high - rolling_low) if rolling_high > rolling_low else 0.5
        
        # Gap
        gap = (df['open'].values[-1] - close[-2]) / close[-2] * 100 if len(close) > 1 else 0
        
        # Volume
        vol_ratio = volume[-1] / np.mean(volume[-20:]) if np.mean(volume[-20:]) > 0 else 1
        
        # Cumulative delta proxy
        delta = np.where(close > df['open'].values, volume, -volume)
        cum_delta = np.sum(delta[-10:])
        
        # Time (use current time)
        now = datetime.now()
        minutes_since_open = now.hour * 60 + now.minute - (9 * 60 + 15)
        day_of_week = now.weekday()
        
        # IV/PCR proxy
        iv_proxy = atr_pct * 2
        pcr_proxy = 1.0
        
        features = np.array([
            momentum_5, momentum_10, momentum_20,
            vwap_dev, atr_14, atr_pct, atr_compression,
            vix_level, vix_change_5, vix_change_15,
            range_pct, body_pct, upper_wick, lower_wick,
            pos_in_range, gap,
            vol_ratio, cum_delta,
            minutes_since_open, day_of_week,
            iv_proxy, pcr_proxy
        ], dtype=np.float32)
        
        return features


class PredictionEngine:
    """
    Main prediction engine using ONNX models.
    """
    
    def __init__(self):
        self.regime_model = None
        self.direction_model = None
        self.feature_buffer = FeatureBuffer(max_size=100)
        
        self.last_prediction: Optional[Prediction] = None
        self.prediction_count = 0
        self.start_time = time.time()
        
        self.stats = EngineStats()
        
        # Redis
        self.redis_client = None
        
        # Model paths
        self.regime_onnx_path = os.getenv('REGIME_MODEL_PATH', 'models/regime_classifier.onnx')
        self.direction_onnx_path = os.getenv('DIRECTION_MODEL_PATH', 'models/direction_model.onnx')
        self.regime_joblib_path = os.getenv('REGIME_JOBLIB_PATH', 'models/regime_classifier.joblib')
        self.direction_joblib_path = os.getenv('DIRECTION_JOBLIB_PATH', 'models/direction_model.joblib')
        
        # Confidence threshold
        self.confidence_threshold = float(os.getenv('CONFIDENCE_THRESHOLD', '0.65'))
        
        # Trading hours (IST)
        self.market_open_hour = 9
        self.market_open_minute = 15
        self.market_close_hour = 15
        self.market_close_minute = 30
    
    async def initialize(self):
        """Initialize models and connections"""
        logger.info("Initializing Prediction Engine...")
        
        # Load models
        await self._load_models()
        
        # Connect to Redis
        await self._connect_redis()
        
        logger.info("Prediction Engine initialized")
    
    async def _load_models(self):
        """Load ONNX or joblib models"""
        
        # Try ONNX first
        if ort is not None:
            # Regime model
            if os.path.exists(self.regime_onnx_path):
                self.regime_model = ort.InferenceSession(self.regime_onnx_path)
                logger.info(f"Loaded regime ONNX model from {self.regime_onnx_path}")
            
            # Direction model
            if os.path.exists(self.direction_onnx_path):
                self.direction_model = ort.InferenceSession(self.direction_onnx_path)
                logger.info(f"Loaded direction ONNX model from {self.direction_onnx_path}")
        
        # Fallback to joblib
        if self.regime_model is None and joblib is not None:
            if os.path.exists(self.regime_joblib_path):
                self.regime_model = joblib.load(self.regime_joblib_path)
                logger.info(f"Loaded regime joblib model from {self.regime_joblib_path}")
        
        if self.direction_model is None and joblib is not None:
            if os.path.exists(self.direction_joblib_path):
                self.direction_model = joblib.load(self.direction_joblib_path)
                logger.info(f"Loaded direction joblib model from {self.direction_joblib_path}")
        
        if self.regime_model is None:
            logger.warning("No regime model loaded - will use fallback predictions")
        
        if self.direction_model is None:
            logger.warning("No direction model loaded - will use fallback predictions")
    
    async def _connect_redis(self):
        """Connect to Redis"""
        redis_host = os.getenv('REDIS_HOST', 'localhost')
        redis_port = int(os.getenv('REDIS_PORT', '6379'))
        redis_password = os.getenv('REDIS_PASSWORD', '')
        
        try:
            self.redis_client = redis.Redis(
                host=redis_host,
                port=redis_port,
                password=redis_password or None,
                decode_responses=True
            )
            await self.redis_client.ping()
            logger.info(f"Connected to Redis at {redis_host}:{redis_port}")
        except Exception as e:
            logger.warning(f"Redis connection failed: {e}")
            self.redis_client = None
    
    def is_trading_time(self, timestamp: datetime = None) -> bool:
        """Check if within trading hours"""
        if timestamp is None:
            timestamp = datetime.now()
        
        # Check day
        if timestamp.weekday() >= 5:  # Saturday or Sunday
            return False
        
        # Check time
        current_minutes = timestamp.hour * 60 + timestamp.minute
        open_minutes = self.market_open_hour * 60 + self.market_open_minute
        close_minutes = self.market_close_hour * 60 + self.market_close_minute
        
        return open_minutes <= current_minutes <= close_minutes
    
    def update_features(self, tick: Dict):
        """Update feature buffer with new tick"""
        self.feature_buffer.add(tick)
    
    async def predict(self, features: Dict = None) -> Prediction:
        """
        Generate prediction from current features.
        
        Args:
            features: Optional pre-calculated features dict
        
        Returns:
            Prediction object
        """
        timestamp = time.time_ns()
        
        # Check trading time
        if not self.is_trading_time():
            prediction = Prediction(
                timestamp=timestamp,
                instrument='NIFTY',
                regime=MarketRegime.MARKET_CLOSED.value,
                direction=Direction.NEUTRAL.value,
                confidence=0.0,
                tradeable=False,
                regime_proba={},
                direction_proba={},
                features_used=0
            )
            self.last_prediction = prediction
            return prediction
        
        # Get features from buffer
        feature_array = self.feature_buffer.get_features()
        
        if feature_array is None:
            prediction = Prediction(
                timestamp=timestamp,
                instrument='NIFTY',
                regime=MarketRegime.UNKNOWN.value,
                direction=Direction.NEUTRAL.value,
                confidence=0.0,
                tradeable=False,
                regime_proba={},
                direction_proba={},
                features_used=0
            )
            self.last_prediction = prediction
            return prediction
        
        # Predict regime
        regime, regime_proba = self._predict_regime(feature_array)
        
        # Predict direction (only if regime is tradeable)
        direction = Direction.NEUTRAL.value
        direction_confidence = 0.0
        direction_proba = {}
        
        if regime in [MarketRegime.TRENDING_UP.value, MarketRegime.TRENDING_DOWN.value]:
            direction, direction_confidence, direction_proba = self._predict_direction(feature_array)
        
        # Determine if tradeable
        confidence = max(regime_proba.values()) if regime_proba else 0
        tradeable = (
            regime in [MarketRegime.TRENDING_UP.value, MarketRegime.TRENDING_DOWN.value]
            and direction_confidence >= self.confidence_threshold
        )
        
        prediction = Prediction(
            timestamp=timestamp,
            instrument='NIFTY',
            regime=regime,
            direction=direction,
            confidence=direction_confidence if tradeable else confidence,
            tradeable=tradeable,
            regime_proba=regime_proba,
            direction_proba=direction_proba,
            features_used=len(feature_array)
        )
        
        # Update stats
        self.prediction_count += 1
        self.stats.predictions_made += 1
        self.stats.regime_distribution[regime] = self.stats.regime_distribution.get(regime, 0) + 1
        self.stats.last_prediction_time = timestamp
        
        # Publish to Redis
        await self._publish_prediction(prediction)
        
        self.last_prediction = prediction
        return prediction
    
    def _predict_regime(self, features: np.ndarray) -> tuple:
        """Predict market regime"""
        regime_names = ['TRENDING_UP', 'TRENDING_DOWN', 'RANGE_BOUND', 'VOLATILE_CHOPPY']
        
        if self.regime_model is None:
            # Fallback: use simple rules
            momentum = features[0]  # momentum_5
            atr_pct = features[5]   # atr_pct
            
            if momentum > 0.3:
                return MarketRegime.TRENDING_UP.value, {'TRENDING_UP': 0.6, 'RANGE_BOUND': 0.4}
            elif momentum < -0.3:
                return MarketRegime.TRENDING_DOWN.value, {'TRENDING_DOWN': 0.6, 'RANGE_BOUND': 0.4}
            elif atr_pct > 1.5:
                return MarketRegime.VOLATILE_CHOPPY.value, {'VOLATILE_CHOPPY': 0.6}
            else:
                return MarketRegime.RANGE_BOUND.value, {'RANGE_BOUND': 0.7}
        
        # ONNX inference
        if hasattr(self.regime_model, 'run'):
            # ONNX model
            input_name = self.regime_model.get_inputs()[0].name
            proba = self.regime_model.run(None, {input_name: features.reshape(1, -1)})[1][0]
            
            regime_idx = np.argmax(proba)
            regime = regime_names[regime_idx]
            regime_proba = {name: float(p) for name, p in zip(regime_names, proba)}
        else:
            # sklearn model
            proba = self.regime_model.predict_proba(features.reshape(1, -1))[0]
            regime_idx = np.argmax(proba)
            regime = regime_names[regime_idx]
            regime_proba = {name: float(p) for name, p in zip(regime_names, proba)}
        
        return regime, regime_proba
    
    def _predict_direction(self, features: np.ndarray) -> tuple:
        """Predict direction (UP/DOWN)"""
        
        if self.direction_model is None:
            # Fallback
            momentum = features[0]
            if momentum > 0:
                return Direction.UP.value, 0.55, {'UP': 0.55, 'DOWN': 0.45}
            else:
                return Direction.DOWN.value, 0.55, {'UP': 0.45, 'DOWN': 0.55}
        
        # ONNX inference
        if hasattr(self.direction_model, 'run'):
            input_name = self.direction_model.get_inputs()[0].name
            proba = self.direction_model.run(None, {input_name: features.reshape(1, -1)})[1][0]
            
            if proba[1] >= self.confidence_threshold:
                return Direction.UP.value, float(proba[1]), {'DOWN': float(proba[0]), 'UP': float(proba[1])}
            elif proba[0] >= self.confidence_threshold:
                return Direction.DOWN.value, float(proba[0]), {'DOWN': float(proba[0]), 'UP': float(proba[1])}
            else:
                return Direction.NEUTRAL.value, float(max(proba)), {'DOWN': float(proba[0]), 'UP': float(proba[1])}
        else:
            # sklearn model
            proba = self.direction_model.predict_proba(features.reshape(1, -1))[0]
            confidence = float(max(proba))
            direction_proba = {'DOWN': float(proba[0]), 'UP': float(proba[1])}
            
            if proba[1] >= self.confidence_threshold:
                return Direction.UP.value, float(proba[1]), direction_proba
            elif proba[0] >= self.confidence_threshold:
                return Direction.DOWN.value, float(proba[0]), direction_proba
            else:
                return Direction.NEUTRAL.value, confidence, direction_proba
    
    async def _publish_prediction(self, prediction: Prediction):
        """Publish prediction to Redis stream"""
        if self.redis_client is None:
            return
        
        try:
            await self.redis_client.xadd(
                'mft:predictions',
                {
                    'timestamp': str(prediction.timestamp),
                    'instrument': prediction.instrument,
                    'regime': prediction.regime,
                    'direction': prediction.direction,
                    'confidence': str(prediction.confidence),
                    'tradeable': str(prediction.tradeable)
                },
                maxlen=10000
            )
        except Exception as e:
            logger.warning(f"Failed to publish prediction: {e}")
    
    def get_stats(self) -> EngineStats:
        """Get engine statistics"""
        self.stats.uptime_seconds = time.time() - self.start_time
        
        if self.stats.predictions_made > 0:
            tradeable_count = sum(1 for r in ['TRENDING_UP', 'TRENDING_DOWN'] 
                                  if r in self.stats.regime_distribution)
            self.stats.tradeable_rate = tradeable_count / self.stats.predictions_made
        
        return self.stats


# FastAPI Application
app = FastAPI(title="MFT Prediction Engine", version="1.0.0")
engine = PredictionEngine()


@app.on_event("startup")
async def startup():
    await engine.initialize()


@app.get("/health")
async def health():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "uptime": time.time() - engine.start_time,
        "predictions_made": engine.prediction_count,
        "model_loaded": engine.regime_model is not None
    }


@app.get("/prediction/{instrument}")
async def get_prediction(instrument: str):
    """Get latest prediction for instrument"""
    if instrument.upper() not in ['NIFTY', 'BANKNIFTY']:
        raise HTTPException(status_code=400, detail="Unsupported instrument")
    
    prediction = await engine.predict()
    return asdict(prediction)


@app.get("/regime")
async def get_regime():
    """Get current market regime"""
    if engine.last_prediction is None:
        await engine.predict()
    
    return {
        "regime": engine.last_prediction.regime if engine.last_prediction else "UNKNOWN",
        "timestamp": engine.last_prediction.timestamp if engine.last_prediction else 0,
        "proba": engine.last_prediction.regime_proba if engine.last_prediction else {}
    }


@app.get("/stats")
async def get_stats():
    """Get engine statistics"""
    stats = engine.get_stats()
    return asdict(stats)


@app.post("/tick")
async def receive_tick(tick: Dict):
    """Receive market tick data"""
    engine.update_features(tick)
    return {"status": "received"}


def main():
    """Run the prediction engine server"""
    port = int(os.getenv('PORT', '8004'))
    host = os.getenv('HOST', '0.0.0.0')
    
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == '__main__':
    main()

