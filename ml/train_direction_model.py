"""
MFT Trading System - Direction Prediction Model
================================================

Binary classifier: Will price go UP or DOWN in next 15-30 min?

Key Points:
- Only predict when regime is TRENDING_UP or TRENDING_DOWN
- Use probability threshold: >0.65 for entry
- Features: momentum, order flow, VIX, IV changes

Training:
- XGBoost binary classifier
- Walk-forward validation
- Sharpe > 1.0 requirement
- Max drawdown < 10% requirement
"""

import numpy as np
import pandas as pd
import psycopg2
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
import yaml
from pathlib import Path
import logging
import joblib
import json

try:
    import xgboost as xgb
    from sklearn.model_selection import TimeSeriesSplit
    from sklearn.metrics import (
        classification_report, confusion_matrix, 
        accuracy_score, precision_score, recall_score, f1_score,
        roc_auc_score
    )
    from skl2onnx import convert_sklearn
    from skl2onnx.common.data_types import FloatTensorType
except ImportError as e:
    print(f"Missing ML dependencies: {e}")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class DirectionConfig:
    """Training configuration for direction model"""
    symbol: str = 'NIFTY'
    lookback_months: int = 6
    
    # Direction labeling
    up_threshold: float = 0.002    # 0.2% up = UP
    down_threshold: float = -0.002 # 0.2% down = DOWN
    lookahead_bars: int = 6        # 30 min at 5min bars
    
    # Model params
    n_estimators: int = 150
    max_depth: int = 5
    learning_rate: float = 0.1
    min_child_weight: int = 5
    subsample: float = 0.8
    colsample_bytree: float = 0.8
    scale_pos_weight: float = 1.0  # Adjust for imbalance
    
    # Confidence threshold
    confidence_threshold: float = 0.65
    
    # Paths
    model_path: str = 'ml/models/direction_model.joblib'
    onnx_path: str = 'ml/models/direction_model.onnx'
    metrics_path: str = 'ml/models/direction_metrics.json'


class DirectionLabeler:
    """Label data with UP (1) or DOWN (0) based on future move"""
    
    def __init__(self, config: DirectionConfig):
        self.config = config
    
    def label_direction(
        self,
        current_close: float,
        future_closes: np.ndarray
    ) -> Optional[int]:
        """
        Label direction based on future price.
        
        Returns:
            1 = UP, 0 = DOWN, None = Neutral (skip)
        """
        if len(future_closes) < self.config.lookahead_bars:
            return None
        
        final_close = future_closes[-1]
        pct_change = (final_close - current_close) / current_close
        
        if pct_change > self.config.up_threshold:
            return 1  # UP
        elif pct_change < self.config.down_threshold:
            return 0  # DOWN
        else:
            return None  # Neutral - skip


class DirectionFeatureEngineer:
    """Create features specifically for direction prediction"""
    
    FEATURE_NAMES = [
        # Momentum
        'momentum_3', 'momentum_5', 'momentum_10', 'momentum_15',
        'momentum_acceleration',
        
        # Price action
        'close_vs_open', 'close_vs_high', 'close_vs_low',
        'body_direction', 'consecutive_direction',
        
        # Volatility
        'atr_pct', 'range_pct', 'atr_change',
        
        # Volume/Order flow
        'volume_ratio', 'volume_trend', 'buy_pressure',
        
        # VIX
        'vix_level', 'vix_change', 'vix_regime',
        
        # Mean reversion
        'distance_from_vwap', 'distance_from_sma_20',
        'rsi_14', 'stoch_k',
        
        # Time
        'minutes_since_open', 'is_first_hour', 'is_last_hour'
    ]
    
    def create_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Create direction prediction features"""
        features = pd.DataFrame(index=df.index)
        
        # Momentum features (more granular)
        features['momentum_3'] = (df['close'] / df['close'].shift(3) - 1) * 100
        features['momentum_5'] = (df['close'] / df['close'].shift(5) - 1) * 100
        features['momentum_10'] = (df['close'] / df['close'].shift(10) - 1) * 100
        features['momentum_15'] = (df['close'] / df['close'].shift(15) - 1) * 100
        features['momentum_acceleration'] = features['momentum_5'] - features['momentum_5'].shift(5)
        
        # Price action
        features['close_vs_open'] = (df['close'] - df['open']) / df['open'] * 100
        features['close_vs_high'] = (df['high'] - df['close']) / df['close'] * 100
        features['close_vs_low'] = (df['close'] - df['low']) / df['close'] * 100
        
        # Body direction
        features['body_direction'] = np.sign(df['close'] - df['open'])
        
        # Consecutive direction
        direction = np.sign(df['close'] - df['close'].shift(1))
        features['consecutive_direction'] = direction.rolling(5).sum()
        
        # Volatility
        tr = pd.concat([
            df['high'] - df['low'],
            abs(df['high'] - df['close'].shift(1)),
            abs(df['low'] - df['close'].shift(1))
        ], axis=1).max(axis=1)
        atr = tr.rolling(14).mean()
        features['atr_pct'] = atr / df['close'] * 100
        features['range_pct'] = (df['high'] - df['low']) / df['close'] * 100
        features['atr_change'] = atr / atr.shift(5) - 1
        
        # Volume
        features['volume_ratio'] = df['volume'] / df['volume'].rolling(20).mean()
        features['volume_trend'] = df['volume'].rolling(5).mean() / df['volume'].rolling(20).mean()
        
        # Buy pressure (close position in bar)
        features['buy_pressure'] = (df['close'] - df['low']) / (df['high'] - df['low'])
        features['buy_pressure'] = features['buy_pressure'].fillna(0.5)
        
        # VIX proxy
        features['vix_level'] = features['atr_pct'] * 15
        features['vix_change'] = features['vix_level'].diff(5)
        features['vix_regime'] = np.where(features['vix_level'] > 20, 2, 
                                          np.where(features['vix_level'] > 15, 1, 0))
        
        # Mean reversion indicators
        typical_price = (df['high'] + df['low'] + df['close']) / 3
        vwap = (typical_price * df['volume']).rolling(20).sum() / df['volume'].rolling(20).sum()
        features['distance_from_vwap'] = (df['close'] - vwap) / vwap * 100
        
        sma_20 = df['close'].rolling(20).mean()
        features['distance_from_sma_20'] = (df['close'] - sma_20) / sma_20 * 100
        
        # RSI
        delta = df['close'].diff()
        gain = delta.where(delta > 0, 0).rolling(14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
        rs = gain / loss
        features['rsi_14'] = 100 - (100 / (1 + rs))
        
        # Stochastic
        low_14 = df['low'].rolling(14).min()
        high_14 = df['high'].rolling(14).max()
        features['stoch_k'] = (df['close'] - low_14) / (high_14 - low_14) * 100
        
        # Time features
        if 'timestamp' in df.columns:
            ts = pd.to_datetime(df['timestamp'])
            features['minutes_since_open'] = ts.dt.hour * 60 + ts.dt.minute - (9 * 60 + 15)
            features['is_first_hour'] = (features['minutes_since_open'] < 60).astype(int)
            features['is_last_hour'] = (features['minutes_since_open'] > 315).astype(int)  # After 2:30 PM
        else:
            features['minutes_since_open'] = 0
            features['is_first_hour'] = 0
            features['is_last_hour'] = 0
        
        return features


class DirectionModelTrainer:
    """Train and evaluate direction prediction model"""
    
    def __init__(self, config: DirectionConfig = None):
        self.config = config or DirectionConfig()
        self.labeler = DirectionLabeler(self.config)
        self.feature_engineer = DirectionFeatureEngineer()
        self.model = None
        
        self._load_db_config()
    
    def _load_db_config(self):
        """Load database configuration"""
        default_config = {
            'host': 'localhost',
            'port': 5434,
            'dbname': 'mft_timeseries',
            'user': 'mft_admin',
            'password': 'change_this_timescale_password'
        }
        
        try:
            config_file = Path("config/credentials.yaml")
            if config_file.exists():
                with open(config_file) as f:
                    config = yaml.safe_load(f)
                    db_config = config.get('databases', {}).get('timescaledb', {})
                    if db_config:
                        self.db_config = {
                            'host': db_config.get('host', default_config['host']),
                            'port': db_config.get('port', default_config['port']),
                            'dbname': db_config.get('database', default_config['dbname']),
                            'user': db_config.get('username', default_config['user']),
                            'password': db_config.get('password', default_config['password'])
                        }
                    else:
                        self.db_config = default_config
            else:
                self.db_config = default_config
        except Exception:
            self.db_config = default_config
    
    def load_data(self, start_date: datetime, end_date: datetime) -> pd.DataFrame:
        """Load OHLCV data"""
        conn = psycopg2.connect(**self.db_config)
        token = 256265 if self.config.symbol == 'NIFTY' else 260105
        
        query = """
        SELECT timestamp, open, high, low, close, volume
        FROM spot_ohlcv
        WHERE instrument_token = %s
        AND timestamp >= %s AND timestamp <= %s
        ORDER BY timestamp
        """
        
        df = pd.read_sql_query(query, conn, params=(token, start_date, end_date))
        conn.close()
        
        logger.info(f"Loaded {len(df)} bars")
        return df
    
    def prepare_training_data(self, df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
        """Prepare features and labels"""
        
        features = self.feature_engineer.create_features(df)
        
        # Fill NaN with 0 or forward fill
        features = features.fillna(method='ffill').fillna(0)
        
        # Create labels
        labels = []
        valid_indices = []
        closes = df['close'].values
        
        for i in range(50, len(df) - self.config.lookahead_bars):  # Skip first 50 for warm-up
            future_closes = closes[i+1:i+1+self.config.lookahead_bars]
            label = self.labeler.label_direction(closes[i], future_closes)
            
            if label is not None:  # Only include clear UP/DOWN
                labels.append(label)
                valid_indices.append(i)
        
        # Filter features
        features = features.iloc[valid_indices]
        labels = np.array(labels)
        
        # Final check for NaN/inf
        valid_mask = ~(features.isna().any(axis=1) | np.isinf(features).any(axis=1))
        features = features[valid_mask]
        labels = labels[valid_mask.values]
        
        logger.info(f"Prepared {len(features)} samples")
        if len(labels) > 0:
            logger.info(f"UP: {sum(labels)}, DOWN: {len(labels) - sum(labels)}")
        
        return features.values, labels
    
    def train(self, X: np.ndarray, y: np.ndarray) -> xgb.XGBClassifier:
        """Train XGBoost binary classifier"""
        
        # Calculate scale_pos_weight for imbalance
        n_pos = sum(y)
        n_neg = len(y) - n_pos
        scale_pos_weight = n_neg / n_pos if n_pos > 0 else 1.0
        
        self.model = xgb.XGBClassifier(
            n_estimators=self.config.n_estimators,
            max_depth=self.config.max_depth,
            learning_rate=self.config.learning_rate,
            min_child_weight=self.config.min_child_weight,
            subsample=self.config.subsample,
            colsample_bytree=self.config.colsample_bytree,
            scale_pos_weight=scale_pos_weight,
            objective='binary:logistic',
            use_label_encoder=False,
            eval_metric='logloss',
            random_state=42,
            n_jobs=-1
        )
        
        self.model.fit(X, y)
        return self.model
    
    def evaluate_with_confidence(
        self,
        X: np.ndarray,
        y: np.ndarray,
        threshold: float = 0.65
    ) -> Dict:
        """Evaluate model with confidence threshold"""
        
        proba = self.model.predict_proba(X)
        
        # Get predictions with confidence filter
        confident_mask = (proba.max(axis=1) >= threshold)
        
        if confident_mask.sum() == 0:
            return {'error': 'No confident predictions'}
        
        y_confident = y[confident_mask]
        pred_confident = proba[confident_mask].argmax(axis=1)
        
        return {
            'total_samples': len(y),
            'confident_samples': int(confident_mask.sum()),
            'confidence_rate': confident_mask.mean(),
            'accuracy_all': accuracy_score(y, proba.argmax(axis=1)),
            'accuracy_confident': accuracy_score(y_confident, pred_confident),
            'precision': precision_score(y_confident, pred_confident, zero_division=0),
            'recall': recall_score(y_confident, pred_confident, zero_division=0),
            'f1': f1_score(y_confident, pred_confident, zero_division=0),
            'auc': roc_auc_score(y, proba[:, 1]) if len(np.unique(y)) > 1 else 0
        }
    
    def calculate_backtest_sharpe(
        self,
        df: pd.DataFrame,
        X: np.ndarray,
        y: np.ndarray,
        threshold: float = 0.65
    ) -> Dict:
        """
        Calculate Sharpe ratio from trading signals.
        
        Simulates trading based on model predictions.
        """
        proba = self.model.predict_proba(X)
        
        returns = []
        trades = []
        
        for i in range(len(proba)):
            confidence = proba[i].max()
            pred = proba[i].argmax()
            
            if confidence >= threshold:
                # Simulate trade
                actual_direction = y[i]
                
                # Assume 0.2% move if correct, -0.2% if wrong
                if pred == actual_direction:
                    pnl = 0.002  # 0.2% profit
                else:
                    pnl = -0.002  # 0.2% loss
                
                returns.append(pnl)
                trades.append({
                    'pred': pred,
                    'actual': actual_direction,
                    'confidence': confidence,
                    'pnl': pnl
                })
        
        if not returns:
            return {'sharpe': 0, 'total_return': 0, 'max_drawdown': 0, 'trades': 0}
        
        returns = np.array(returns)
        
        # Sharpe ratio (annualized)
        daily_trades = 15  # Assuming ~15 trades per day
        annual_factor = np.sqrt(252 * daily_trades)
        sharpe = (returns.mean() / returns.std()) * annual_factor if returns.std() > 0 else 0
        
        # Total return
        total_return = (1 + returns).prod() - 1
        
        # Max drawdown
        cumulative = (1 + returns).cumprod()
        running_max = np.maximum.accumulate(cumulative)
        drawdown = (running_max - cumulative) / running_max
        max_drawdown = drawdown.max()
        
        return {
            'sharpe': sharpe,
            'total_return': total_return * 100,
            'max_drawdown': max_drawdown * 100,
            'trades': len(trades),
            'win_rate': sum(1 for t in trades if t['pnl'] > 0) / len(trades) * 100
        }
    
    def walk_forward_validation(self, df: pd.DataFrame, n_splits: int = 5) -> Dict:
        """Walk-forward validation with Sharpe calculation"""
        
        X, y = self.prepare_training_data(df)
        
        tscv = TimeSeriesSplit(n_splits=n_splits)
        
        results = {
            'fold_metrics': [],
            'sharpe_ratios': [],
            'max_drawdowns': []
        }
        
        for fold, (train_idx, test_idx) in enumerate(tscv.split(X)):
            logger.info(f"Fold {fold + 1}/{n_splits}")
            
            X_train, X_test = X[train_idx], X[test_idx]
            y_train, y_test = y[train_idx], y[test_idx]
            
            self.train(X_train, y_train)
            
            # Evaluate
            metrics = self.evaluate_with_confidence(X_test, y_test, self.config.confidence_threshold)
            results['fold_metrics'].append(metrics)
            
            # Backtest
            backtest = self.calculate_backtest_sharpe(df, X_test, y_test, self.config.confidence_threshold)
            results['sharpe_ratios'].append(backtest['sharpe'])
            results['max_drawdowns'].append(backtest['max_drawdown'])
            
            logger.info(f"  Accuracy (confident): {metrics.get('accuracy_confident', 0):.4f}")
            logger.info(f"  Sharpe: {backtest['sharpe']:.2f}")
            logger.info(f"  Max DD: {backtest['max_drawdown']:.2f}%")
        
        # Summary
        results['mean_sharpe'] = np.mean(results['sharpe_ratios'])
        results['mean_max_dd'] = np.mean(results['max_drawdowns'])
        results['mean_accuracy'] = np.mean([m.get('accuracy_confident', 0) for m in results['fold_metrics']])
        
        logger.info(f"\nMean Sharpe: {results['mean_sharpe']:.2f}")
        logger.info(f"Mean Max DD: {results['mean_max_dd']:.2f}%")
        
        # Check requirements
        if results['mean_sharpe'] >= 1.0:
            logger.info("[OK] Sharpe > 1.0 requirement met!")
        else:
            logger.warning("[!] Sharpe < 1.0 - model may not be reliable")
        
        if results['mean_max_dd'] <= 10:
            logger.info("[OK] Max DD < 10% requirement met!")
        else:
            logger.warning("[!] Max DD > 10% - model too risky")
        
        return results
    
    def save_model(self):
        """Save model"""
        if self.model is None:
            raise ValueError("Model not trained")
        
        Path(self.config.model_path).parent.mkdir(parents=True, exist_ok=True)
        
        joblib.dump(self.model, self.config.model_path)
        logger.info(f"Model saved to {self.config.model_path}")
        
        # ONNX export
        try:
            initial_type = [('features', FloatTensorType([None, len(DirectionFeatureEngineer.FEATURE_NAMES)]))]
            onnx_model = convert_sklearn(self.model, initial_types=initial_type, target_opset=12)
            
            with open(self.config.onnx_path, 'wb') as f:
                f.write(onnx_model.SerializeToString())
            logger.info(f"ONNX model saved to {self.config.onnx_path}")
        except Exception as e:
            logger.warning(f"ONNX export failed: {e}")
    
    def save_metrics(self, results: Dict):
        """Save metrics"""
        Path(self.config.metrics_path).parent.mkdir(parents=True, exist_ok=True)
        
        with open(self.config.metrics_path, 'w') as f:
            json.dump(results, f, indent=2, default=str)


def main():
    """Main training pipeline"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Train Direction Model')
    parser.add_argument('--symbol', default='NIFTY')
    parser.add_argument('--months', type=int, default=6)
    parser.add_argument('--validate', action='store_true')
    parser.add_argument('--threshold', type=float, default=0.65)
    
    args = parser.parse_args()
    
    config = DirectionConfig(
        symbol=args.symbol,
        lookback_months=args.months,
        confidence_threshold=args.threshold
    )
    
    trainer = DirectionModelTrainer(config)
    
    end_date = datetime.now()
    start_date = end_date - timedelta(days=args.months * 30)
    
    logger.info(f"Training direction model for {args.symbol}")
    
    df = trainer.load_data(start_date, end_date)
    
    if len(df) < 1000:
        logger.error("Insufficient data")
        return
    
    if args.validate:
        results = trainer.walk_forward_validation(df)
        trainer.save_metrics(results)
    
    # Final training
    X, y = trainer.prepare_training_data(df)
    trainer.train(X, y)
    trainer.save_model()
    
    logger.info("[OK] Training complete!")


if __name__ == '__main__':
    main()

