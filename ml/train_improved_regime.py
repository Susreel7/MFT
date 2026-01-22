"""
MFT Trading System - Improved Regime Classifier Training
=========================================================

Train the improved ensemble regime classifier with:
- LSTM for temporal patterns
- Transformer for long-range dependencies
- XGBoost with class weighting
- RandomForest for robustness

Addresses issues with original classifier:
- 97% RANGE_BOUND predictions
- Only 12% trending accuracy
- Using Focal Loss and SMOTE for class imbalance
"""

import os
import sys
import json
import numpy as np
import pandas as pd
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

# Add project paths
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import torch
from sklearn.model_selection import TimeSeriesSplit
from sklearn.metrics import classification_report, confusion_matrix

try:
    from imblearn.over_sampling import SMOTE
    HAS_SMOTE = True
except ImportError:
    HAS_SMOTE = False
    print("imbalanced-learn not installed. SMOTE will be skipped.")

try:
    import psycopg2
    HAS_PSYCOPG2 = True
except ImportError:
    HAS_PSYCOPG2 = False

import yaml

from ml.models.ensemble_regime import EnsembleRegimeClassifier, trading_metrics
from ml.models.focal_loss import FocalLoss, calculate_focal_alpha
from ml.models.regime_lstm import RegimeLSTM, calculate_class_weights, create_sequences


REGIME_CLASSES = ['TRENDING_UP', 'TRENDING_DOWN', 'RANGE_BOUND', 'VOLATILE_CHOPPY']


def load_credentials():
    """Load database credentials"""
    cred_path = os.path.join(os.path.dirname(__file__), '..', 'config', 'credentials.yaml')
    try:
        with open(cred_path, 'r') as f:
            return yaml.safe_load(f)
    except:
        return None


def load_data_from_db() -> pd.DataFrame:
    """Load historical data from TimescaleDB"""
    creds = load_credentials()
    
    if not creds or not HAS_PSYCOPG2:
        print("Using synthetic data for demo")
        return generate_synthetic_data()
    
    try:
        conn = psycopg2.connect(
            host=creds['timescaledb']['host'],
            port=creds['timescaledb']['port'],
            database=creds['timescaledb']['database'],
            user=creds['timescaledb']['user'],
            password=creds['timescaledb']['password']
        )
        
        query = """
        SELECT timestamp, symbol, open, high, low, close, volume
        FROM spot_ohlcv
        WHERE symbol = 'NIFTY'
        ORDER BY timestamp
        """
        
        df = pd.read_sql(query, conn)
        conn.close()
        
        if len(df) < 1000:
            print(f"Only {len(df)} rows in database, using synthetic data")
            return generate_synthetic_data()
        
        return df
        
    except Exception as e:
        print(f"Database error: {e}")
        return generate_synthetic_data()


def generate_synthetic_data(n_samples: int = 50000) -> pd.DataFrame:
    """Generate synthetic market data with different regimes"""
    np.random.seed(42)
    
    timestamps = pd.date_range('2024-01-01', periods=n_samples, freq='5min')
    
    # Generate price with regime changes
    price = [25000.0]
    regimes = []
    
    current_regime = np.random.choice(4)
    regime_length = 0
    regime_lengths = {0: 50, 1: 50, 2: 200, 3: 30}  # Trending is shorter
    
    for i in range(1, n_samples):
        regime_length += 1
        
        # Transition to new regime
        if regime_length > regime_lengths[current_regime]:
            current_regime = np.random.choice(4)
            regime_length = 0
        
        regimes.append(current_regime)
        
        # Generate price based on regime
        if current_regime == 0:  # TRENDING_UP
            change = 0.0003 + np.random.randn() * 0.0005
        elif current_regime == 1:  # TRENDING_DOWN
            change = -0.0003 + np.random.randn() * 0.0005
        elif current_regime == 2:  # RANGE_BOUND
            change = np.random.randn() * 0.0002
        else:  # VOLATILE_CHOPPY
            change = np.random.randn() * 0.001
        
        price.append(price[-1] * (1 + change))
    
    regimes.append(regimes[-1])  # Pad last one
    
    # Generate OHLCV
    prices = np.array(price)
    
    df = pd.DataFrame({
        'timestamp': timestamps,
        'symbol': 'NIFTY',
        'open': prices * (1 + np.random.randn(n_samples) * 0.0002),
        'high': prices * (1 + abs(np.random.randn(n_samples)) * 0.0005),
        'low': prices * (1 - abs(np.random.randn(n_samples)) * 0.0005),
        'close': prices,
        'volume': np.random.randint(100000, 500000, n_samples),
        'regime': regimes,
    })
    
    return df


class FeatureEngineer:
    """Create features for regime classification"""
    
    FEATURE_NAMES = [
        'momentum_5', 'momentum_10', 'momentum_20',
        'vwap_deviation', 'atr_14', 'atr_pct', 'atr_compression',
        'vix_proxy', 'vix_change_5', 'vix_change_15',
        'range_pct', 'body_pct', 'upper_wick_pct', 'lower_wick_pct',
        'position_in_range_20', 'gap_from_prev_close',
        'volume_ratio', 'cumulative_delta',
        'rsi_14', 'macd_signal', 'bb_position',
        'minutes_since_open', 'day_of_week'
    ]
    
    def create_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Create feature matrix"""
        features = pd.DataFrame(index=df.index)
        
        # Momentum features
        features['momentum_5'] = (df['close'] / df['close'].shift(5) - 1) * 100
        features['momentum_10'] = (df['close'] / df['close'].shift(10) - 1) * 100
        features['momentum_20'] = (df['close'] / df['close'].shift(20) - 1) * 100
        
        # VWAP deviation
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
        
        # VIX proxy
        features['vix_proxy'] = features['atr_pct'] * 15
        features['vix_change_5'] = features['vix_proxy'].diff(5)
        features['vix_change_15'] = features['vix_proxy'].diff(15)
        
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
        features['position_in_range_20'] = (df['close'] - rolling_low) / (rolling_high - rolling_low + 1e-8)
        
        # Gap
        features['gap_from_prev_close'] = (df['open'] - df['close'].shift(1)) / df['close'].shift(1) * 100
        
        # Volume features
        features['volume_ratio'] = df['volume'] / df['volume'].rolling(20).mean()
        delta = np.where(df['close'] > df['open'], df['volume'], -df['volume'])
        features['cumulative_delta'] = pd.Series(delta, index=df.index).rolling(10).sum()
        
        # RSI
        change = df['close'].diff()
        gain = change.where(change > 0, 0)
        loss = -change.where(change < 0, 0)
        avg_gain = gain.ewm(com=13).mean()
        avg_loss = loss.ewm(com=13).mean()
        rs = avg_gain / (avg_loss + 1e-8)
        features['rsi_14'] = 100 - (100 / (1 + rs))
        
        # MACD
        ema_12 = df['close'].ewm(span=12).mean()
        ema_26 = df['close'].ewm(span=26).mean()
        macd = ema_12 - ema_26
        signal = macd.ewm(span=9).mean()
        features['macd_signal'] = macd - signal
        
        # Bollinger position
        sma_20 = df['close'].rolling(20).mean()
        std_20 = df['close'].rolling(20).std()
        features['bb_position'] = (df['close'] - sma_20) / (2 * std_20 + 1e-8)
        
        # Time features
        if 'timestamp' in df.columns:
            ts = pd.to_datetime(df['timestamp'])
            features['minutes_since_open'] = ts.dt.hour * 60 + ts.dt.minute - (9 * 60 + 15)
            features['day_of_week'] = ts.dt.dayofweek
        else:
            features['minutes_since_open'] = 0
            features['day_of_week'] = 0
        
        return features
    
    def create_labels(self, df: pd.DataFrame, lookahead: int = 10) -> np.ndarray:
        """
        Create regime labels from price data.
        
        Uses future returns to label current regime (for training only).
        """
        if 'regime' in df.columns:
            return df['regime'].values
        
        # Calculate forward returns
        forward_return = (df['close'].shift(-lookahead) / df['close'] - 1) * 100
        volatility = df['close'].pct_change().rolling(20).std() * 100
        
        labels = np.full(len(df), 2)  # Default: RANGE_BOUND
        
        # TRENDING_UP: Strong positive return
        labels[forward_return > volatility * 1.5] = 0
        
        # TRENDING_DOWN: Strong negative return
        labels[forward_return < -volatility * 1.5] = 1
        
        # VOLATILE_CHOPPY: High volatility but no direction
        vol_threshold = volatility.quantile(0.8)
        choppy = (volatility > vol_threshold) & (abs(forward_return) < volatility)
        labels[choppy] = 3
        
        return labels


def train_with_focal_loss():
    """Train LSTM with focal loss for class imbalance"""
    print("\n" + "=" * 60)
    print("TRAINING LSTM WITH FOCAL LOSS")
    print("=" * 60)
    
    # Load data
    df = load_data_from_db()
    print(f"Loaded {len(df)} samples")
    
    # Create features and labels
    engineer = FeatureEngineer()
    features = engineer.create_features(df)
    labels = engineer.create_labels(df)
    
    # Drop NaN rows
    valid_idx = features.dropna().index
    X = features.loc[valid_idx].values
    y = labels[valid_idx]
    
    print(f"Features shape: {X.shape}")
    print(f"Class distribution: {np.bincount(y)}")
    
    # Apply SMOTE if available
    if HAS_SMOTE:
        print("Applying SMOTE for minority class oversampling...")
        smote = SMOTE(sampling_strategy='auto', random_state=42)
        X_resampled, y_resampled = smote.fit_resample(X, y)
        print(f"After SMOTE: {np.bincount(y_resampled)}")
    else:
        X_resampled, y_resampled = X, y
    
    # Create sequences for LSTM
    seq_length = 20
    X_seq, y_seq = create_sequences(X_resampled, y_resampled, seq_length)
    
    # Time series split
    n_splits = 5
    tscv = TimeSeriesSplit(n_splits=n_splits, gap=10)
    
    # Calculate class weights
    class_counts = np.bincount(y_seq)
    alpha = calculate_focal_alpha(class_counts, method='effective_num')
    
    print(f"\nFocal Loss Alpha weights: {alpha}")
    
    # Train with cross-validation
    results = []
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    print(f"Using device: {device}")
    
    for fold, (train_idx, val_idx) in enumerate(tscv.split(X_seq)):
        print(f"\n--- Fold {fold + 1}/{n_splits} ---")
        
        X_train, X_val = X_seq[train_idx], X_seq[val_idx]
        y_train, y_val = y_seq[train_idx], y_seq[val_idx]
        
        # Convert to tensors
        X_train_t = torch.tensor(X_train, dtype=torch.float32)
        y_train_t = torch.tensor(y_train, dtype=torch.long)
        X_val_t = torch.tensor(X_val, dtype=torch.float32)
        y_val_t = torch.tensor(y_val, dtype=torch.long)
        
        # Create data loaders
        train_dataset = torch.utils.data.TensorDataset(X_train_t, y_train_t)
        train_loader = torch.utils.data.DataLoader(train_dataset, batch_size=64, shuffle=True)
        
        # Initialize model
        model = RegimeLSTM(
            input_size=X_seq.shape[2],
            hidden_size=128,
            num_layers=2,
            num_classes=4,
            dropout=0.3
        ).to(device)
        
        # Focal Loss
        focal_loss = FocalLoss(gamma=2.0, alpha=alpha.to(device))
        
        # Optimizer with warmup
        optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
        scheduler = torch.optim.lr_scheduler.OneCycleLR(
            optimizer, max_lr=1e-2, steps_per_epoch=len(train_loader), epochs=30
        )
        
        # Training loop
        for epoch in range(30):
            model.train()
            train_loss = 0
            
            for batch_x, batch_y in train_loader:
                batch_x = batch_x.to(device)
                batch_y = batch_y.to(device)
                
                optimizer.zero_grad()
                logits = model(batch_x)
                loss = focal_loss(logits, batch_y)
                loss.backward()
                
                torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
                optimizer.step()
                scheduler.step()
                
                train_loss += loss.item()
            
            if epoch % 10 == 0:
                print(f"  Epoch {epoch}: Loss = {train_loss/len(train_loader):.4f}")
        
        # Evaluate
        model.eval()
        with torch.no_grad():
            X_val_d = X_val_t.to(device)
            val_pred = model.predict(X_val_d).cpu().numpy()
        
        # Metrics
        acc = (val_pred == y_val).mean()
        
        # Trending precision/recall
        trending_mask = np.isin(y_val, [0, 1])
        pred_trending = np.isin(val_pred, [0, 1])
        
        if trending_mask.sum() > 0 and pred_trending.sum() > 0:
            trending_precision = (trending_mask & pred_trending).sum() / pred_trending.sum()
            trending_recall = (trending_mask & pred_trending).sum() / trending_mask.sum()
        else:
            trending_precision = 0
            trending_recall = 0
        
        print(f"\n  Fold {fold + 1} Results:")
        print(f"    Accuracy: {acc:.4f}")
        print(f"    Trending Precision: {trending_precision:.4f}")
        print(f"    Trending Recall: {trending_recall:.4f}")
        
        results.append({
            'fold': fold,
            'accuracy': acc,
            'trending_precision': trending_precision,
            'trending_recall': trending_recall,
        })
    
    # Summary
    print("\n" + "=" * 60)
    print("TRAINING SUMMARY")
    print("=" * 60)
    
    avg_acc = np.mean([r['accuracy'] for r in results])
    avg_precision = np.mean([r['trending_precision'] for r in results])
    avg_recall = np.mean([r['trending_recall'] for r in results])
    
    print(f"Average Accuracy: {avg_acc:.4f}")
    print(f"Average Trending Precision: {avg_precision:.4f}")
    print(f"Average Trending Recall: {avg_recall:.4f}")
    
    return results


def train_ensemble():
    """Train full ensemble model"""
    print("\n" + "=" * 60)
    print("TRAINING ENSEMBLE REGIME CLASSIFIER")
    print("=" * 60)
    
    # Load data
    df = load_data_from_db()
    print(f"Loaded {len(df)} samples")
    
    # Create features and labels
    engineer = FeatureEngineer()
    features = engineer.create_features(df)
    labels = engineer.create_labels(df)
    
    # Drop NaN rows
    valid_idx = features.dropna().index
    X = features.loc[valid_idx].values
    y = labels[valid_idx]
    
    print(f"Features shape: {X.shape}")
    print(f"Class distribution: {np.bincount(y)}")
    
    # Split data
    split_idx = int(len(X) * 0.8)
    X_train, X_val = X[:split_idx], X[split_idx:]
    y_train, y_val = y[:split_idx], y[split_idx:]
    
    # Initialize ensemble
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    
    ensemble = EnsembleRegimeClassifier(
        input_size=X.shape[1],
        seq_length=20,
        include_xgboost=True,
        include_lstm=True,
        include_transformer=False,  # Skip for speed
        include_rf=True,
        device=device
    )
    
    # Train
    accuracies = ensemble.fit(
        X_train, y_train,
        val_X=X_val, val_y=y_val,
        epochs_deep=30,
        batch_size=64
    )
    
    # Evaluate
    print("\n" + "=" * 60)
    print("ENSEMBLE EVALUATION")
    print("=" * 60)
    
    val_pred = ensemble.predict(X_val)
    
    print("\nClassification Report:")
    print(classification_report(
        y_val, val_pred,
        target_names=REGIME_CLASSES,
        zero_division=0
    ))
    
    # Simulated trading metrics
    returns = np.diff(df['close'].loc[valid_idx].values[-len(X_val):]) / df['close'].loc[valid_idx].values[-len(X_val):-1]
    returns = np.append(returns, 0)  # Pad
    
    metrics = trading_metrics(y_val, val_pred, returns)
    print("\nTrading Metrics:")
    for k, v in metrics.items():
        print(f"  {k}: {v:.4f}")
    
    # Save model
    model_path = os.path.join(os.path.dirname(__file__), 'models', 'ensemble_regime.joblib')
    ensemble.save(model_path)
    print(f"\nModel saved to {model_path}")
    
    # Save metrics
    metrics_path = os.path.join(os.path.dirname(__file__), 'models', 'ensemble_metrics.json')
    metrics['accuracies'] = {k: float(v) for k, v in accuracies.items()}
    with open(metrics_path, 'w') as f:
        json.dump(metrics, f, indent=2)
    print(f"Metrics saved to {metrics_path}")
    
    return ensemble, metrics


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Train improved regime classifier")
    parser.add_argument("--focal", action="store_true", help="Train LSTM with focal loss only")
    parser.add_argument("--ensemble", action="store_true", help="Train full ensemble")
    
    args = parser.parse_args()
    
    if args.focal:
        train_with_focal_loss()
    elif args.ensemble:
        train_ensemble()
    else:
        # Default: train with focal loss first, then ensemble
        print("Training LSTM with Focal Loss...")
        train_with_focal_loss()
        
        print("\n\nTraining Full Ensemble...")
        train_ensemble()

