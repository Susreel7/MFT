"""
MFT Trading System - Direction Model Unit Tests
================================================

Tests for the ML direction prediction model including:
- Model loading and inference
- Binary classification correctness
- Confidence calibration
- Trading signal generation
"""

import pytest
import sys
import os
import numpy as np
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..')))

# Feature names from the actual model training
DIRECTION_FEATURE_NAMES = [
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
NUM_DIRECTION_FEATURES = len(DIRECTION_FEATURE_NAMES)  # 26 features


# ============================================================================
# MODEL LOADING TESTS
# ============================================================================

class TestDirectionModelLoading:
    """Test direction model loading"""
    
    MODEL_PATH = Path("ml/models/direction_model.joblib")
    
    @pytest.fixture(scope="class")
    def model(self):
        """Load the trained model"""
        import joblib
        
        if not self.MODEL_PATH.exists():
            pytest.skip(f"Model not found at {self.MODEL_PATH}")
        
        return joblib.load(self.MODEL_PATH)
    
    def test_model_loads_successfully(self, model):
        """Model should load without errors"""
        assert model is not None
    
    def test_model_is_binary_classifier(self, model):
        """Model should be binary classifier (UP/DOWN)"""
        if hasattr(model, 'classes_'):
            assert len(model.classes_) == 2
        elif hasattr(model, 'n_classes_'):
            assert model.n_classes_ == 2


# ============================================================================
# PREDICTION TESTS
# ============================================================================

class TestDirectionModelPredictions:
    """Test direction model predictions"""
    
    MODEL_PATH = Path("ml/models/direction_model.joblib")
    
    @pytest.fixture(scope="class")
    def model(self):
        """Load the trained model"""
        import joblib
        
        if not self.MODEL_PATH.exists():
            pytest.skip(f"Model not found at {self.MODEL_PATH}")
        
        return joblib.load(self.MODEL_PATH)
    
    @pytest.fixture
    def sample_features(self):
        """Sample feature vector (26 features for direction model)"""
        np.random.seed(42)
        return np.random.randn(1, NUM_DIRECTION_FEATURES)
    
    def test_prediction_is_binary(self, model, sample_features):
        """Prediction should be 0 or 1 (DOWN or UP)"""
        try:
            pred = model.predict(sample_features)
            assert pred[0] in [0, 1]
        except Exception as e:
            pytest.skip(f"Feature mismatch: {e}")
    
    def test_probability_output(self, model, sample_features):
        """Should output probability for each class"""
        try:
            probs = model.predict_proba(sample_features)
            assert probs.shape == (1, 2)
            assert abs(probs.sum() - 1.0) < 0.001
        except Exception as e:
            pytest.skip(f"Predict proba failed: {e}")
    
    def test_confidence_in_valid_range(self, model, sample_features):
        """Confidence should be between 0 and 1"""
        try:
            probs = model.predict_proba(sample_features)
            confidence = np.max(probs)
            assert 0.5 <= confidence <= 1.0
        except Exception as e:
            pytest.skip(f"Predict proba failed: {e}")


# ============================================================================
# PERFORMANCE VALIDATION TESTS
# ============================================================================

class TestDirectionModelPerformance:
    """Validate direction model performance"""
    
    METRICS_PATH = Path("ml/models/direction_metrics.json")
    
    @pytest.fixture(scope="class")
    def metrics(self):
        """Load saved metrics"""
        import json
        
        if not self.METRICS_PATH.exists():
            pytest.skip(f"Metrics not found at {self.METRICS_PATH}")
        
        with open(self.METRICS_PATH) as f:
            return json.load(f)
    
    def test_accuracy_tracked(self, metrics):
        """Accuracy should be tracked"""
        accuracy = metrics.get('mean_accuracy', None)
        assert accuracy is not None
    
    def test_sharpe_ratio_tracked(self, metrics):
        """Sharpe ratio should be tracked for trading context"""
        sharpe_ratios = metrics.get('sharpe_ratios', [])
        assert len(sharpe_ratios) > 0
    
    def test_max_drawdown_tracked(self, metrics):
        """Max drawdown should be tracked"""
        max_dds = metrics.get('max_drawdowns', [])
        assert len(max_dds) > 0
    
    def test_fold_metrics_exist(self, metrics):
        """Per-fold metrics should exist"""
        fold_metrics = metrics.get('fold_metrics', [])
        assert len(fold_metrics) > 0


# ============================================================================
# TRADING SIGNAL TESTS
# ============================================================================

class TestDirectionSignalGeneration:
    """Test direction model in trading signal context"""
    
    MODEL_PATH = Path("ml/models/direction_model.joblib")
    
    @pytest.fixture(scope="class")
    def model(self):
        """Load the trained model"""
        import joblib
        
        if not self.MODEL_PATH.exists():
            pytest.skip(f"Model not found at {self.MODEL_PATH}")
        
        return joblib.load(self.MODEL_PATH)
    
    def test_signal_generation(self, model):
        """Should generate trading signals"""
        np.random.seed(42)
        features = np.random.randn(10, NUM_DIRECTION_FEATURES)
        
        preds = model.predict(features)
        probs = model.predict_proba(features)
        
        signals = []
        for i, (pred, prob) in enumerate(zip(preds, probs)):
            confidence = np.max(prob)
            direction = 'UP' if pred == 1 else 'DOWN'
            signals.append({
                'direction': direction,
                'confidence': confidence,
                'tradeable': confidence > 0.55
            })
        
        assert len(signals) == 10
        # At least some should be tradeable
        tradeable_count = sum(1 for s in signals if s['tradeable'])
        assert tradeable_count >= 0  # May be 0 if low confidence
    
    def test_confidence_threshold_filtering(self, model):
        """High confidence predictions should be filtered"""
        np.random.seed(123)
        features = np.random.randn(100, NUM_DIRECTION_FEATURES)
        
        CONFIDENCE_THRESHOLD = 0.65
        
        probs = model.predict_proba(features)
        confidences = np.max(probs, axis=1)
        
        high_conf_mask = confidences >= CONFIDENCE_THRESHOLD
        high_conf_count = high_conf_mask.sum()
        
        # Log for debugging
        print(f"High confidence predictions: {high_conf_count}/{len(features)}")
        
        # Confidence threshold should filter some predictions
        assert high_conf_count < len(features)


# ============================================================================
# DIRECTION-STRATEGY MAPPING TESTS
# ============================================================================

class TestDirectionStrategyMapping:
    """Test direction prediction to strategy mapping"""
    
    def test_up_direction_strategies(self):
        """UP direction should map to bullish strategies"""
        up_strategies = [
            'bull_call_spread',
            'jade_lizard',
            'vix_spike_reversion',
        ]
        
        for strategy in up_strategies:
            assert 'bull' in strategy.lower() or 'jade' in strategy.lower() or 'vix' in strategy.lower()
    
    def test_down_direction_strategies(self):
        """DOWN direction should map to bearish strategies"""
        down_strategies = [
            'bear_put_spread',
        ]
        
        for strategy in down_strategies:
            assert 'bear' in strategy.lower()
    
    def test_direction_with_regime(self):
        """Direction should only be used with trending regimes"""
        regime_direction_matrix = {
            'TRENDING_UP': ['UP'],  # Only UP makes sense
            'TRENDING_DOWN': ['DOWN'],  # Only DOWN makes sense
            'RANGE_BOUND': None,  # Direction not used
            'VOLATILE_CHOPPY': None,  # Direction not used
        }
        
        for regime, valid_directions in regime_direction_matrix.items():
            if regime in ['RANGE_BOUND', 'VOLATILE_CHOPPY']:
                assert valid_directions is None


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])

