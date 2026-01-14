"""
MFT Trading System - Market Regime Classifier
==============================================

Train XGBoost model to classify market regimes based on what happens NEXT.

Regime Labels:
- TRENDING_UP: Next 30min moved >0.3% up with low retracement
- TRENDING_DOWN: Next 30min moved >0.3% down with low retracement  
- RANGE_BOUND: Next 30min stayed within 0.2% range
- VOLATILE_CHOPPY: High movement but no clear direction (avoid trading)

Features:
- VWAP deviation, momentum (5, 10, 20 periods)
- ATR compression, ATR %
- VIX level, VIX change
- IV rank, IV percentile
- PCR (OI and volume)
- Order imbalance, cumulative delta
- Position in range, gap size
- Time features (minutes since open, day of week)

Training:
- XGBoost with class weights (regimes are imbalanced)
- Walk-forward validation (train on 6mo, test on 1mo)
- Target: >55% accuracy on TRENDING regimes
- Export to ONNX for production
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

# ML libraries
try:
    import xgboost as xgb
    from sklearn.model_selection import TimeSeriesSplit
    from sklearn.metrics import classification_report, confusion_matrix, accuracy_score
    from sklearn.preprocessing import LabelEncoder
    import onnx
    from skl2onnx import convert_sklearn
    from skl2onnx.common.data_types import FloatTensorType
except ImportError as e:
    print(f"Missing ML dependencies: {e}")
    print("Install with: pip install xgboost scikit-learn onnx skl2onnx onnxruntime")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# Regime definitions
class MarketRegime:
    TRENDING_UP = 0
    TRENDING_DOWN = 1
    RANGE_BOUND = 2
    VOLATILE_CHOPPY = 3
    
    NAMES = {
        0: 'TRENDING_UP',
        1: 'TRENDING_DOWN', 
        2: 'RANGE_BOUND',
        3: 'VOLATILE_CHOPPY'
    }
    
    @classmethod
    def to_name(cls, idx: int) -> str:
        return cls.NAMES.get(idx, 'UNKNOWN')


@dataclass
class TrainingConfig:
    """Training configuration"""
    # Data
    symbol: str = 'NIFTY'
    lookback_months: int = 6
    validation_months: int = 1
    
    # Regime labeling
    trending_threshold: float = 0.003  # 0.3% move
    range_threshold: float = 0.002     # 0.2% range
    retracement_ratio: float = 0.5     # Max 50% retracement for trend
    lookahead_bars: int = 6            # 30 min at 5min bars
    
    # Model
    n_estimators: int = 200
    max_depth: int = 6
    learning_rate: float = 0.1
    min_child_weight: int = 3
    subsample: float = 0.8
    colsample_bytree: float = 0.8
    
    # Class weights (handle imbalance)
    class_weights: Dict = None
    
    # Paths
    model_path: str = 'ml/models/regime_classifier.joblib'
    onnx_path: str = 'ml/models/regime_classifier.onnx'
    metrics_path: str = 'ml/models/regime_metrics.json'


class RegimeLabeler:
    """Label historical data with regime based on FUTURE price action"""
    
    def __init__(self, config: TrainingConfig):
        self.config = config
    
    def label_regime(
        self,
        current_close: float,
        future_prices: np.ndarray  # Next N bars OHLC
    ) -> int:
        """
        Determine regime based on what happened NEXT.
        
        Args:
            current_close: Current closing price
            future_prices: Array of (open, high, low, close) for next N bars
        
        Returns:
            Regime label (0-3)
        """
        if len(future_prices) < self.config.lookahead_bars:
            return MarketRegime.RANGE_BOUND  # Default
        
        # Calculate price movement
        future_highs = future_prices[:, 1]  # High column
        future_lows = future_prices[:, 2]   # Low column
        future_closes = future_prices[:, 3] # Close column
        
        max_high = np.max(future_highs)
        min_low = np.min(future_lows)
        final_close = future_closes[-1]
        
        # Price changes
        up_move = (max_high - current_close) / current_close
        down_move = (current_close - min_low) / current_close
        net_move = (final_close - current_close) / current_close
        total_range = (max_high - min_low) / current_close
        
        # Retracement calculation
        if net_move > 0:
            retracement = (max_high - final_close) / (max_high - current_close) if max_high > current_close else 0
        else:
            retracement = (final_close - min_low) / (current_close - min_low) if current_close > min_low else 0
        
        # Classify regime
        if total_range < self.config.range_threshold:
            # Very tight range
            return MarketRegime.RANGE_BOUND
        
        elif net_move > self.config.trending_threshold and retracement < self.config.retracement_ratio:
            # Strong up move with low retracement
            return MarketRegime.TRENDING_UP
        
        elif net_move < -self.config.trending_threshold and retracement < self.config.retracement_ratio:
            # Strong down move with low retracement
            return MarketRegime.TRENDING_DOWN
        
        elif total_range > self.config.trending_threshold * 2:
            # High volatility but no clear direction
            return MarketRegime.VOLATILE_CHOPPY
        
        else:
            return MarketRegime.RANGE_BOUND


class FeatureEngineer:
    """Create features from historical data"""
    
    FEATURE_NAMES = [
        'momentum_5', 'momentum_10', 'momentum_20',
        'vwap_deviation', 'atr_14', 'atr_pct', 'atr_compression',
        'vix_level', 'vix_change_5', 'vix_change_15',
        'range_pct', 'body_pct', 'upper_wick_pct', 'lower_wick_pct',
        'position_in_range_20', 'gap_from_prev_close',
        'volume_ratio', 'cumulative_delta',
        'minutes_since_open', 'day_of_week',
        'iv_proxy', 'pcr_proxy'
    ]
    
    def __init__(self):
        self.lookback = 20
    
    def create_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Create feature matrix from OHLCV data.
        
        Args:
            df: DataFrame with timestamp, open, high, low, close, volume columns
        
        Returns:
            DataFrame with features
        """
        features = pd.DataFrame(index=df.index)
        
        # Momentum features
        features['momentum_5'] = (df['close'] / df['close'].shift(5) - 1) * 100
        features['momentum_10'] = (df['close'] / df['close'].shift(10) - 1) * 100
        features['momentum_20'] = (df['close'] / df['close'].shift(20) - 1) * 100
        
        # VWAP deviation (simplified - using typical price)
        typical_price = (df['high'] + df['low'] + df['close']) / 3
        vwap = (typical_price * df['volume']).rolling(20).sum() / df['volume'].rolling(20).sum()
        features['vwap_deviation'] = (df['close'] - vwap) / vwap * 100
        
        # ATR features
        tr = pd.concat([
            df['high'] - df['low'],
            abs(df['high'] - df['close'].shift(1)),
            abs(df['low'] - df['close'].shift(1))
        ], axis=1).max(axis=1)
        atr_14 = tr.rolling(14).mean()
        features['atr_14'] = atr_14
        features['atr_pct'] = atr_14 / df['close'] * 100
        features['atr_compression'] = atr_14 / atr_14.rolling(50).mean()
        
        # VIX proxy (use ATR volatility as proxy if no VIX data)
        features['vix_level'] = features['atr_pct'] * 15  # Scale to VIX-like range
        features['vix_change_5'] = features['vix_level'].diff(5)
        features['vix_change_15'] = features['vix_level'].diff(15)
        
        # Candlestick features
        features['range_pct'] = (df['high'] - df['low']) / df['close'] * 100
        features['body_pct'] = abs(df['close'] - df['open']) / df['close'] * 100
        
        body = df['close'] - df['open']
        features['upper_wick_pct'] = np.where(
            body >= 0,
            (df['high'] - df['close']) / df['close'] * 100,
            (df['high'] - df['open']) / df['close'] * 100
        )
        features['lower_wick_pct'] = np.where(
            body >= 0,
            (df['open'] - df['low']) / df['close'] * 100,
            (df['close'] - df['low']) / df['close'] * 100
        )
        
        # Position in range
        rolling_high = df['high'].rolling(20).max()
        rolling_low = df['low'].rolling(20).min()
        features['position_in_range_20'] = (df['close'] - rolling_low) / (rolling_high - rolling_low)
        
        # Gap
        features['gap_from_prev_close'] = (df['open'] - df['close'].shift(1)) / df['close'].shift(1) * 100
        
        # Volume features
        features['volume_ratio'] = df['volume'] / df['volume'].rolling(20).mean()
        
        # Cumulative delta proxy (use close-open direction)
        delta = np.where(df['close'] > df['open'], df['volume'], -df['volume'])
        features['cumulative_delta'] = pd.Series(delta, index=df.index).rolling(10).sum()
        
        # Time features
        if 'timestamp' in df.columns:
            ts = pd.to_datetime(df['timestamp'])
            features['minutes_since_open'] = ts.dt.hour * 60 + ts.dt.minute - (9 * 60 + 15)
            features['day_of_week'] = ts.dt.dayofweek
        else:
            features['minutes_since_open'] = 0
            features['day_of_week'] = 0
        
        # IV/PCR proxy (when actual data not available)
        features['iv_proxy'] = features['atr_pct'] * 2  # Simplified IV proxy
        features['pcr_proxy'] = 1.0  # Neutral PCR when not available
        
        return features
    
    def add_vix_data(self, features: pd.DataFrame, vix_df: pd.DataFrame) -> pd.DataFrame:
        """Merge actual VIX data if available"""
        if vix_df is not None and not vix_df.empty:
            # Merge VIX data
            features = features.merge(
                vix_df[['timestamp', 'vix']], 
                left_index=True, 
                right_on='timestamp', 
                how='left'
            )
            features['vix_level'] = features['vix'].fillna(features['vix_level'])
            features.drop(columns=['vix', 'timestamp'], inplace=True, errors='ignore')
        return features


class RegimeClassifierTrainer:
    """Train and evaluate regime classification model"""
    
    def __init__(self, config: TrainingConfig = None):
        self.config = config or TrainingConfig()
        self.labeler = RegimeLabeler(self.config)
        self.feature_engineer = FeatureEngineer()
        self.model = None
        self.label_encoder = LabelEncoder()
        
        # Database config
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
        except Exception as e:
            logger.warning(f"Config error: {e}")
            self.db_config = default_config
    
    def load_data(self, start_date: datetime, end_date: datetime) -> pd.DataFrame:
        """Load OHLCV data from TimescaleDB"""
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
        
        logger.info(f"Loaded {len(df)} bars for {self.config.symbol}")
        return df
    
    def prepare_training_data(self, df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
        """Prepare features and labels for training"""
        
        # Create features
        features = self.feature_engineer.create_features(df)
        
        # Fill NaN with 0 or forward fill
        features = features.fillna(method='ffill').fillna(0)
        
        # Create labels (based on FUTURE price action)
        labels = []
        ohlc_array = df[['open', 'high', 'low', 'close']].values
        
        for i in range(len(df) - self.config.lookahead_bars):
            future_prices = ohlc_array[i+1:i+1+self.config.lookahead_bars]
            label = self.labeler.label_regime(df.iloc[i]['close'], future_prices)
            labels.append(label)
        
        # Trim features to match labels
        features = features.iloc[:len(labels)]
        labels = np.array(labels)
        
        # Skip first 50 rows (warm-up for indicators)
        skip_rows = 50
        features = features.iloc[skip_rows:]
        labels = labels[skip_rows:]
        
        # Final check for any remaining NaN/inf
        valid_idx = ~(features.isna().any(axis=1) | np.isinf(features).any(axis=1))
        features = features[valid_idx]
        labels = labels[valid_idx.values]
        
        logger.info(f"Prepared {len(features)} samples")
        if len(labels) > 0:
            logger.info(f"Regime distribution: {np.bincount(labels)}")
        
        return features.values, labels
    
    def calculate_class_weights(self, labels: np.ndarray) -> Dict[int, float]:
        """Calculate class weights for imbalanced data"""
        counts = np.bincount(labels)
        total = len(labels)
        n_classes = len(counts)
        
        weights = {}
        for i, count in enumerate(counts):
            # Inverse frequency weighting
            weights[i] = total / (n_classes * count) if count > 0 else 1.0
        
        # Boost trending regimes (more important for trading)
        weights[MarketRegime.TRENDING_UP] *= 1.5
        weights[MarketRegime.TRENDING_DOWN] *= 1.5
        
        return weights
    
    def train(self, X: np.ndarray, y: np.ndarray) -> xgb.XGBClassifier:
        """Train XGBoost classifier"""
        
        # Calculate class weights
        class_weights = self.calculate_class_weights(y)
        sample_weights = np.array([class_weights[label] for label in y])
        
        logger.info(f"Class weights: {class_weights}")
        
        # Initialize model
        self.model = xgb.XGBClassifier(
            n_estimators=self.config.n_estimators,
            max_depth=self.config.max_depth,
            learning_rate=self.config.learning_rate,
            min_child_weight=self.config.min_child_weight,
            subsample=self.config.subsample,
            colsample_bytree=self.config.colsample_bytree,
            objective='multi:softprob',
            num_class=4,
            use_label_encoder=False,
            eval_metric='mlogloss',
            random_state=42,
            n_jobs=-1
        )
        
        # Train
        self.model.fit(X, y, sample_weight=sample_weights)
        
        return self.model
    
    def walk_forward_validation(
        self,
        df: pd.DataFrame,
        n_splits: int = 5
    ) -> Dict:
        """Perform walk-forward validation"""
        
        X, y = self.prepare_training_data(df)
        
        tscv = TimeSeriesSplit(n_splits=n_splits)
        
        results = {
            'fold_accuracies': [],
            'trending_accuracies': [],
            'confusion_matrices': [],
            'classification_reports': []
        }
        
        for fold, (train_idx, test_idx) in enumerate(tscv.split(X)):
            logger.info(f"Fold {fold + 1}/{n_splits}")
            
            X_train, X_test = X[train_idx], X[test_idx]
            y_train, y_test = y[train_idx], y[test_idx]
            
            # Train
            self.train(X_train, y_train)
            
            # Predict
            y_pred = self.model.predict(X_test)
            
            # Calculate metrics
            accuracy = accuracy_score(y_test, y_pred)
            results['fold_accuracies'].append(accuracy)
            
            # Trending accuracy (TRENDING_UP and TRENDING_DOWN)
            trending_mask = (y_test == MarketRegime.TRENDING_UP) | (y_test == MarketRegime.TRENDING_DOWN)
            if trending_mask.sum() > 0:
                trending_acc = accuracy_score(y_test[trending_mask], y_pred[trending_mask])
                results['trending_accuracies'].append(trending_acc)
            
            # Confusion matrix
            cm = confusion_matrix(y_test, y_pred, labels=[0, 1, 2, 3])
            results['confusion_matrices'].append(cm.tolist())
            
            # Classification report
            try:
                report = classification_report(
                    y_test, y_pred, 
                    labels=[0, 1, 2, 3],
                    target_names=['TRENDING_UP', 'TRENDING_DOWN', 'RANGE_BOUND', 'VOLATILE_CHOPPY'],
                    output_dict=True,
                    zero_division=0
                )
                results['classification_reports'].append(report)
            except Exception as e:
                logger.warning(f"Could not generate classification report: {e}")
            
            logger.info(f"  Accuracy: {accuracy:.4f}")
            if trending_mask.sum() > 0:
                logger.info(f"  Trending Accuracy: {trending_acc:.4f}")
        
        # Summary
        results['mean_accuracy'] = np.mean(results['fold_accuracies'])
        results['mean_trending_accuracy'] = np.mean(results['trending_accuracies']) if results['trending_accuracies'] else 0
        
        logger.info(f"\nOverall Mean Accuracy: {results['mean_accuracy']:.4f}")
        logger.info(f"Trending Accuracy: {results['mean_trending_accuracy']:.4f}")
        
        return results
    
    def save_model(self):
        """Save model to disk"""
        if self.model is None:
            raise ValueError("Model not trained yet")
        
        # Create directories
        Path(self.config.model_path).parent.mkdir(parents=True, exist_ok=True)
        
        # Save sklearn model
        joblib.dump(self.model, self.config.model_path)
        logger.info(f"Model saved to {self.config.model_path}")
        
        # Export to ONNX
        try:
            self.export_onnx()
        except Exception as e:
            logger.warning(f"ONNX export failed: {e}")
    
    def export_onnx(self):
        """Export model to ONNX format"""
        initial_type = [('features', FloatTensorType([None, len(FeatureEngineer.FEATURE_NAMES)]))]
        
        onnx_model = convert_sklearn(
            self.model,
            initial_types=initial_type,
            target_opset=12
        )
        
        with open(self.config.onnx_path, 'wb') as f:
            f.write(onnx_model.SerializeToString())
        
        logger.info(f"ONNX model saved to {self.config.onnx_path}")
    
    def save_metrics(self, results: Dict):
        """Save validation metrics"""
        Path(self.config.metrics_path).parent.mkdir(parents=True, exist_ok=True)
        
        with open(self.config.metrics_path, 'w') as f:
            json.dump(results, f, indent=2, default=str)
        
        logger.info(f"Metrics saved to {self.config.metrics_path}")


def main():
    """Main training pipeline"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Train Regime Classifier')
    parser.add_argument('--symbol', default='NIFTY', help='Symbol to train on')
    parser.add_argument('--months', type=int, default=6, help='Months of data')
    parser.add_argument('--validate', action='store_true', help='Run validation')
    
    args = parser.parse_args()
    
    # Config
    config = TrainingConfig(symbol=args.symbol, lookback_months=args.months)
    trainer = RegimeClassifierTrainer(config)
    
    # Date range
    end_date = datetime.now()
    start_date = end_date - timedelta(days=args.months * 30)
    
    logger.info(f"Training regime classifier for {args.symbol}")
    logger.info(f"Date range: {start_date.date()} to {end_date.date()}")
    
    # Load data
    df = trainer.load_data(start_date, end_date)
    
    if len(df) < 1000:
        logger.error("Insufficient data for training. Need at least 1000 bars.")
        return
    
    if args.validate:
        # Walk-forward validation
        results = trainer.walk_forward_validation(df)
        
        # Check if meets requirements
        if results['mean_trending_accuracy'] >= 0.55:
            logger.info("[OK] Model meets 55% trending accuracy requirement!")
        else:
            logger.warning("[!] Model does not meet 55% trending accuracy")
        
        trainer.save_metrics(results)
    
    # Final training on all data
    X, y = trainer.prepare_training_data(df)
    trainer.train(X, y)
    trainer.save_model()
    
    logger.info("[OK] Training complete!")


if __name__ == '__main__':
    main()

