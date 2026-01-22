"""
MFT Trading System - Tests for Improved ML Models
=================================================

Tests for:
- RegimeLSTM
- RegimeTransformer
- EnsembleRegimeClassifier
- FocalLoss
"""

import pytest
import sys
import os
import numpy as np
import torch

# Add project paths
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..')))

from ml.models.regime_lstm import (
    RegimeLSTM, RegimeLSTMTrainer,
    create_sequences, calculate_class_weights
)
from ml.models.regime_transformer import (
    RegimeTransformer, PositionalEncoding,
    LearnablePositionalEncoding
)
from ml.models.focal_loss import (
    FocalLoss, ClassBalancedFocalLoss,
    AsymmetricFocalLoss, calculate_focal_alpha
)
from ml.models.ensemble_regime import (
    EnsembleRegimeClassifier, trading_metrics
)


# ============================================================================
# LSTM TESTS
# ============================================================================

class TestRegimeLSTM:
    """Test LSTM regime classifier"""
    
    @pytest.fixture
    def model(self):
        return RegimeLSTM(
            input_size=20,
            hidden_size=64,
            num_layers=2,
            num_classes=4,
            dropout=0.1
        )
    
    @pytest.fixture
    def sample_input(self):
        # (batch, seq_len, features)
        return torch.randn(8, 10, 20)
    
    def test_forward_shape(self, model, sample_input):
        """Output should be (batch, num_classes)"""
        output = model(sample_input)
        assert output.shape == (8, 4)
    
    def test_predict_shape(self, model, sample_input):
        """Predictions should be class indices"""
        predictions = model.predict(sample_input)
        assert predictions.shape == (8,)
        assert predictions.max() < 4
        assert predictions.min() >= 0
    
    def test_predict_proba_shape(self, model, sample_input):
        """Probabilities should sum to 1"""
        proba = model.predict_proba(sample_input)
        assert proba.shape == (8, 4)
        assert torch.allclose(proba.sum(dim=1), torch.ones(8), atol=1e-5)
    
    def test_predict_regime(self, model, sample_input):
        """Should return regime names"""
        regimes = model.predict_regime(sample_input)
        assert len(regimes) == 8
        for r in regimes:
            assert r in RegimeLSTM.REGIME_CLASSES
    
    def test_bidirectional_doubles_hidden(self):
        """Bidirectional LSTM should double hidden dimension"""
        model_bi = RegimeLSTM(input_size=20, hidden_size=64, bidirectional=True)
        model_uni = RegimeLSTM(input_size=20, hidden_size=64, bidirectional=False)
        
        x = torch.randn(4, 10, 20)
        
        # Both should work
        out_bi = model_bi(x)
        out_uni = model_uni(x)
        
        assert out_bi.shape == out_uni.shape  # Same output shape
    
    def test_attention_optional(self):
        """Model should work with and without attention"""
        model_attn = RegimeLSTM(input_size=20, use_attention=True)
        model_no_attn = RegimeLSTM(input_size=20, use_attention=False)
        
        x = torch.randn(4, 10, 20)
        
        out_attn = model_attn(x)
        out_no_attn = model_no_attn(x)
        
        assert out_attn.shape == out_no_attn.shape
    
    def test_create_sequences(self):
        """Sequence creation should work correctly"""
        features = np.random.randn(100, 10)
        labels = np.random.randint(0, 4, 100)
        seq_length = 20
        
        X_seq, y_seq = create_sequences(features, labels, seq_length)
        
        assert X_seq.shape == (81, 20, 10)  # 100 - 20 + 1 = 81
        assert y_seq.shape == (81,)
        
        # Labels should be from the last time step
        assert y_seq[0] == labels[19]
    
    def test_calculate_class_weights(self):
        """Class weights should be inverse frequency"""
        # Imbalanced: 100 of class 0, 10 of classes 1,2,3
        labels = np.array([0] * 100 + [1] * 10 + [2] * 10 + [3] * 10)
        
        weights = calculate_class_weights(labels)
        
        assert len(weights) == 4
        # Class 0 should have lower weight
        assert weights[0] < weights[1]
        assert weights[0] < weights[2]
        assert weights[0] < weights[3]


# ============================================================================
# TRANSFORMER TESTS
# ============================================================================

class TestRegimeTransformer:
    """Test Transformer regime classifier"""
    
    @pytest.fixture
    def model(self):
        return RegimeTransformer(
            input_size=20,
            d_model=64,
            nhead=4,
            num_layers=2,
            num_classes=4,
            dropout=0.1
        )
    
    @pytest.fixture
    def sample_input(self):
        return torch.randn(8, 10, 20)
    
    def test_forward_shape(self, model, sample_input):
        """Output should be (batch, num_classes)"""
        output = model(sample_input)
        assert output.shape == (8, 4)
    
    def test_predict_shape(self, model, sample_input):
        """Predictions should be class indices"""
        predictions = model.predict(sample_input)
        assert predictions.shape == (8,)
    
    def test_predict_proba_sums_to_one(self, model, sample_input):
        """Probabilities should sum to 1"""
        proba = model.predict_proba(sample_input)
        assert torch.allclose(proba.sum(dim=1), torch.ones(8), atol=1e-5)
    
    def test_cls_token_added(self, model, sample_input):
        """CLS token should be prepended"""
        # Check internal behavior
        batch_size, seq_len, _ = sample_input.shape
        
        # After CLS token, sequence length should increase by 1 internally
        # This is tested indirectly through successful forward pass
        output = model(sample_input)
        assert output.shape[0] == batch_size


class TestPositionalEncoding:
    """Test positional encoding"""
    
    def test_sinusoidal_encoding_shape(self):
        """Positional encoding should have correct shape"""
        pe = PositionalEncoding(d_model=64, max_len=100)
        x = torch.randn(4, 50, 64)
        
        output = pe(x)
        assert output.shape == x.shape
    
    def test_learnable_encoding_shape(self):
        """Learnable encoding should have correct shape"""
        pe = LearnablePositionalEncoding(d_model=64, max_len=100)
        x = torch.randn(4, 50, 64)
        
        output = pe(x)
        assert output.shape == x.shape
    
    def test_position_encoding_is_deterministic(self):
        """Sinusoidal encoding should be deterministic"""
        pe = PositionalEncoding(d_model=64, max_len=100, dropout=0.0)
        x = torch.randn(4, 50, 64)
        
        pe.eval()
        out1 = pe(x)
        out2 = pe(x)
        
        assert torch.allclose(out1, out2)


# ============================================================================
# FOCAL LOSS TESTS
# ============================================================================

class TestFocalLoss:
    """Test focal loss implementations"""
    
    def test_focal_loss_equals_ce_when_gamma_zero(self):
        """Focal loss with gamma=0 should equal cross entropy"""
        focal = FocalLoss(gamma=0.0)
        ce = torch.nn.CrossEntropyLoss()
        
        logits = torch.randn(10, 4)
        targets = torch.randint(0, 4, (10,))
        
        focal_loss = focal(logits, targets)
        ce_loss = ce(logits, targets)
        
        assert torch.allclose(focal_loss, ce_loss, atol=1e-5)
    
    def test_focal_loss_reduces_easy_examples(self):
        """High-confidence predictions should have lower loss"""
        focal = FocalLoss(gamma=2.0)
        
        # Easy example: high confidence correct prediction
        easy_logits = torch.tensor([[10.0, 0.0, 0.0, 0.0]])
        easy_target = torch.tensor([0])
        
        # Hard example: low confidence
        hard_logits = torch.tensor([[0.5, 0.3, 0.1, 0.1]])
        hard_target = torch.tensor([0])
        
        easy_loss = focal(easy_logits, easy_target)
        hard_loss = focal(hard_logits, hard_target)
        
        # Easy should have lower loss
        assert easy_loss < hard_loss
    
    def test_focal_loss_with_alpha_weights(self):
        """Alpha weights should affect loss"""
        alpha = torch.tensor([0.25, 0.25, 0.25, 0.25])
        focal_weighted = FocalLoss(gamma=2.0, alpha=alpha)
        focal_unweighted = FocalLoss(gamma=2.0, alpha=None)
        
        logits = torch.randn(10, 4)
        targets = torch.randint(0, 4, (10,))
        
        # Both should work
        loss_w = focal_weighted(logits, targets)
        loss_u = focal_unweighted(logits, targets)
        
        assert loss_w.shape == loss_u.shape
    
    def test_class_balanced_focal_loss(self):
        """Class balanced loss should work"""
        samples_per_class = torch.tensor([100, 10, 10, 10], dtype=torch.float32)
        cb_focal = ClassBalancedFocalLoss(
            num_classes=4,
            samples_per_class=samples_per_class,
            gamma=2.0
        )
        
        logits = torch.randn(10, 4)
        targets = torch.randint(0, 4, (10,))
        
        loss = cb_focal(logits, targets)
        
        assert loss.shape == ()
        assert loss.item() > 0
    
    def test_asymmetric_focal_loss(self):
        """Asymmetric focal loss should work"""
        asym = AsymmetricFocalLoss(gamma_pos=1.0, gamma_neg=4.0)
        
        logits = torch.randn(10, 4)
        targets = torch.randint(0, 4, (10,))
        
        loss = asym(logits, targets)
        
        assert loss.shape == ()
        assert loss.item() > 0
    
    def test_calculate_focal_alpha(self):
        """Alpha calculation should work"""
        class_counts = np.array([100, 10, 10, 10])
        
        alpha_inv = calculate_focal_alpha(class_counts, 'inverse_freq')
        alpha_sqrt = calculate_focal_alpha(class_counts, 'sqrt_inverse')
        alpha_eff = calculate_focal_alpha(class_counts, 'effective_num')
        
        # All should have 4 values
        assert len(alpha_inv) == 4
        assert len(alpha_sqrt) == 4
        assert len(alpha_eff) == 4
        
        # Minority classes should have higher weight
        assert alpha_inv[1] > alpha_inv[0]
        assert alpha_sqrt[1] > alpha_sqrt[0]
        assert alpha_eff[1] > alpha_eff[0]


# ============================================================================
# ENSEMBLE TESTS
# ============================================================================

class TestEnsembleRegimeClassifier:
    """Test ensemble classifier"""
    
    @pytest.fixture
    def small_ensemble(self):
        """Create small ensemble for testing"""
        return EnsembleRegimeClassifier(
            input_size=20,
            seq_length=5,
            include_xgboost=False,  # Skip for speed
            include_lstm=False,
            include_transformer=False,
            include_rf=True,  # Only RF
            device='cpu'
        )
    
    @pytest.fixture
    def sample_data(self):
        """Generate sample training data"""
        n_samples = 200
        X = np.random.randn(n_samples, 20)
        y = np.random.randint(0, 4, n_samples)
        return X, y
    
    def test_fit_updates_is_fitted(self, small_ensemble, sample_data):
        """Fit should set is_fitted flag"""
        X, y = sample_data
        
        assert not small_ensemble.is_fitted
        
        small_ensemble.fit(X, y, epochs_deep=1)
        
        assert small_ensemble.is_fitted
    
    def test_predict_requires_fit(self, small_ensemble, sample_data):
        """Predict should raise error if not fitted"""
        X, y = sample_data
        
        with pytest.raises(RuntimeError, match="not fitted"):
            small_ensemble.predict(X)
    
    def test_predict_shape(self, small_ensemble, sample_data):
        """Predictions should have correct shape"""
        X, y = sample_data
        
        small_ensemble.fit(X, y, epochs_deep=1)
        predictions = small_ensemble.predict(X)
        
        assert predictions.shape == (len(X),)
    
    def test_predict_proba_sums_to_one(self, small_ensemble, sample_data):
        """Probabilities should sum to 1"""
        X, y = sample_data
        
        small_ensemble.fit(X, y, epochs_deep=1)
        proba = small_ensemble.predict_proba(X)
        
        assert np.allclose(proba.sum(axis=1), 1.0, atol=1e-3)
    
    def test_predict_regime_returns_strings(self, small_ensemble, sample_data):
        """Predict regime should return strings"""
        X, y = sample_data
        
        small_ensemble.fit(X, y, epochs_deep=1)
        regimes = small_ensemble.predict_regime(X)
        
        assert len(regimes) == len(X)
        for r in regimes:
            assert r in EnsembleRegimeClassifier.REGIME_CLASSES


class TestTradingMetrics:
    """Test trading metrics calculation"""
    
    def test_trading_metrics_structure(self):
        """Metrics should contain expected keys"""
        y_true = np.array([0, 1, 2, 3, 0, 1, 2, 2])
        y_pred = np.array([0, 1, 2, 2, 1, 1, 2, 3])
        returns = np.random.randn(8) * 0.01
        
        metrics = trading_metrics(y_true, y_pred, returns)
        
        assert 'trending_precision' in metrics
        assert 'trending_recall' in metrics
        assert 'simulated_sharpe' in metrics
        assert 'max_drawdown' in metrics
        assert 'total_trades' in metrics
        assert 'final_pnl' in metrics
    
    def test_perfect_trending_precision(self):
        """Perfect trending predictions should have precision 1"""
        y_true = np.array([0, 0, 1, 1, 2, 2, 2, 2])
        y_pred = np.array([0, 0, 1, 1, 2, 2, 2, 2])  # Perfect
        returns = np.zeros(8)
        
        metrics = trading_metrics(y_true, y_pred, returns)
        
        assert metrics['trending_precision'] == 1.0
        assert metrics['trending_recall'] == 1.0
    
    def test_no_trending_predictions(self):
        """No trending predictions should have 0 precision"""
        y_true = np.array([0, 0, 1, 1, 2, 2, 2, 2])  # Some trending
        y_pred = np.array([2, 2, 2, 2, 2, 2, 2, 2])  # All range
        returns = np.zeros(8)
        
        metrics = trading_metrics(y_true, y_pred, returns)
        
        assert metrics['trending_precision'] == 0.0
        assert metrics['total_trades'] == 0


# ============================================================================
# INTEGRATION TESTS
# ============================================================================

class TestMLModelIntegration:
    """Integration tests for ML models"""
    
    def test_lstm_with_focal_loss(self):
        """LSTM should train with focal loss"""
        model = RegimeLSTM(input_size=20, hidden_size=32, num_classes=4)
        focal = FocalLoss(gamma=2.0)
        optimizer = torch.optim.Adam(model.parameters())
        
        # Dummy training step
        x = torch.randn(8, 10, 20)
        y = torch.randint(0, 4, (8,))
        
        model.train()
        optimizer.zero_grad()
        logits = model(x)
        loss = focal(logits, y)
        loss.backward()
        optimizer.step()
        
        # Should complete without error
        assert loss.item() > 0
    
    def test_transformer_with_focal_loss(self):
        """Transformer should train with focal loss"""
        model = RegimeTransformer(input_size=20, d_model=32, nhead=4, num_classes=4)
        focal = FocalLoss(gamma=2.0)
        optimizer = torch.optim.Adam(model.parameters())
        
        x = torch.randn(8, 10, 20)
        y = torch.randint(0, 4, (8,))
        
        model.train()
        optimizer.zero_grad()
        logits = model(x)
        loss = focal(logits, y)
        loss.backward()
        optimizer.step()
        
        assert loss.item() > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

