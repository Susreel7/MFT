"""
MFT Trading System - Ensemble Regime Classifier
================================================

Ensemble of multiple models for robust regime classification.

WHY ENSEMBLE:
- Single models can be biased or overfit
- Different models have different strengths:
  - XGBoost: Good at learning complex feature interactions
  - LSTM: Captures temporal patterns
  - Transformer: Long-range dependencies
  - RandomForest: Robust to noise
- Ensemble combines strengths, reduces weaknesses
- Calibrated probabilities improve confidence estimates

Uses soft voting with probability calibration for best results.
"""

import numpy as np
import torch
import torch.nn as nn
from typing import Dict, List, Optional, Tuple, Union
from sklearn.ensemble import RandomForestClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.preprocessing import StandardScaler
import joblib
import warnings

try:
    from xgboost import XGBClassifier
    HAS_XGBOOST = True
except ImportError:
    HAS_XGBOOST = False
    warnings.warn("XGBoost not installed. Ensemble will work without it.")

from .regime_lstm import RegimeLSTM, create_sequences, calculate_class_weights
from .regime_transformer import RegimeTransformer


class EnsembleRegimeClassifier:
    """
    Ensemble of multiple models for regime classification.
    
    Each model votes, uses soft voting with calibration.
    More robust than single model - combines strengths of:
    - XGBoost (feature interactions)
    - LSTM (temporal patterns)
    - Transformer (long-range dependencies)
    - RandomForest (robustness)
    
    Attributes:
        models: Dict of model name -> model
        weights: Dict of model name -> voting weight
        calibrator: Probability calibrator
    """
    
    REGIME_CLASSES = ['TRENDING_UP', 'TRENDING_DOWN', 'RANGE_BOUND', 'VOLATILE_CHOPPY']
    
    def __init__(
        self,
        input_size: int = 80,
        seq_length: int = 20,
        include_xgboost: bool = True,
        include_lstm: bool = True,
        include_transformer: bool = True,
        include_rf: bool = True,
        device: str = 'cpu'
    ):
        """
        Initialize ensemble classifier.
        
        Args:
            input_size: Number of input features
            seq_length: Sequence length for sequential models
            include_xgboost: Include XGBoost model
            include_lstm: Include LSTM model
            include_transformer: Include Transformer model
            include_rf: Include RandomForest model
            device: Device for PyTorch models
        """
        self.input_size = input_size
        self.seq_length = seq_length
        self.device = device
        self.num_classes = len(self.REGIME_CLASSES)
        
        self.models: Dict = {}
        self.weights: Dict[str, float] = {}
        self.scaler = StandardScaler()
        
        # Initialize models
        if include_xgboost and HAS_XGBOOST:
            self.models['xgboost'] = XGBClassifier(
                n_estimators=200,
                max_depth=6,
                learning_rate=0.1,
                scale_pos_weight=10,  # Weight rare classes
                eval_metric='mlogloss',
                use_label_encoder=False,
                random_state=42
            )
            self.weights['xgboost'] = 1.0
        
        if include_lstm:
            self.models['lstm'] = RegimeLSTM(
                input_size=input_size,
                hidden_size=128,
                num_layers=2,
                num_classes=self.num_classes,
                dropout=0.3
            )
            self.weights['lstm'] = 1.2  # Slightly higher weight for temporal models
        
        if include_transformer:
            self.models['transformer'] = RegimeTransformer(
                input_size=input_size,
                d_model=128,
                nhead=8,
                num_layers=4,
                num_classes=self.num_classes,
                dropout=0.1
            )
            self.weights['transformer'] = 1.2
        
        if include_rf:
            self.models['random_forest'] = RandomForestClassifier(
                n_estimators=200,
                max_depth=10,
                class_weight='balanced',
                random_state=42,
                n_jobs=-1
            )
            self.weights['random_forest'] = 0.8
        
        # Probability calibrator
        self.calibrator = None
        self.is_fitted = False
    
    def fit(
        self,
        X: np.ndarray,
        y: np.ndarray,
        val_X: Optional[np.ndarray] = None,
        val_y: Optional[np.ndarray] = None,
        epochs_deep: int = 50,
        batch_size: int = 32
    ) -> Dict[str, float]:
        """
        Train all models in ensemble.
        
        Args:
            X: Training features of shape (n_samples, n_features)
            y: Training labels of shape (n_samples,)
            val_X: Validation features
            val_y: Validation labels
            epochs_deep: Epochs for deep learning models
            batch_size: Batch size for deep learning
        
        Returns:
            Dict of model accuracies
        """
        print("Fitting ensemble models...")
        accuracies = {}
        
        # Scale features
        X_scaled = self.scaler.fit_transform(X)
        if val_X is not None:
            val_X_scaled = self.scaler.transform(val_X)
        
        # Calculate class weights
        class_weights = calculate_class_weights(y)
        
        for name, model in self.models.items():
            print(f"\nTraining {name}...")
            
            if name in ['xgboost', 'random_forest']:
                # Sklearn-style models - use flat features
                model.fit(X_scaled, y)
                pred = model.predict(X_scaled)
                acc = np.mean(pred == y)
                
            elif name in ['lstm', 'transformer']:
                # Sequential models - create sequences
                X_seq, y_seq = create_sequences(X_scaled, y, self.seq_length)
                
                # Convert to tensors
                X_tensor = torch.tensor(X_seq, dtype=torch.float32)
                y_tensor = torch.tensor(y_seq, dtype=torch.long)
                
                # Create data loader
                dataset = torch.utils.data.TensorDataset(X_tensor, y_tensor)
                loader = torch.utils.data.DataLoader(
                    dataset, batch_size=batch_size, shuffle=True
                )
                
                # Validation loader
                val_loader = None
                if val_X is not None:
                    val_X_seq, val_y_seq = create_sequences(
                        val_X_scaled, val_y, self.seq_length
                    )
                    val_X_tensor = torch.tensor(val_X_seq, dtype=torch.float32)
                    val_y_tensor = torch.tensor(val_y_seq, dtype=torch.long)
                    val_dataset = torch.utils.data.TensorDataset(val_X_tensor, val_y_tensor)
                    val_loader = torch.utils.data.DataLoader(
                        val_dataset, batch_size=batch_size, shuffle=False
                    )
                
                # Train
                model.to(self.device)
                optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3)
                criterion = nn.CrossEntropyLoss(weight=class_weights.to(self.device))
                
                for epoch in range(epochs_deep):
                    model.train()
                    for batch_x, batch_y in loader:
                        batch_x = batch_x.to(self.device)
                        batch_y = batch_y.to(self.device)
                        
                        optimizer.zero_grad()
                        logits = model(batch_x)
                        loss = criterion(logits, batch_y)
                        loss.backward()
                        optimizer.step()
                
                # Evaluate
                model.eval()
                with torch.no_grad():
                    pred = model.predict(X_tensor.to(self.device))
                    acc = (pred.cpu().numpy() == y_seq).mean()
            
            accuracies[name] = acc
            print(f"  {name} accuracy: {acc:.4f}")
        
        # Calibrate probabilities using validation set or training set
        cal_X = val_X_scaled if val_X is not None else X_scaled
        cal_y = val_y if val_y is not None else y
        
        print("\nCalibrating probabilities...")
        raw_probas = self._get_raw_probas(cal_X)
        
        # Use isotonic regression for calibration
        from sklearn.linear_model import LogisticRegression
        self.calibrator = LogisticRegression(max_iter=1000)
        self.calibrator.fit(raw_probas, cal_y)
        
        self.is_fitted = True
        print("Ensemble training complete!")
        
        return accuracies
    
    def _get_raw_probas(self, X: np.ndarray) -> np.ndarray:
        """Get raw probabilities from all models"""
        all_probas = []
        
        for name, model in self.models.items():
            if name in ['xgboost', 'random_forest']:
                proba = model.predict_proba(X)
            else:
                # Sequential models
                X_seq, _ = create_sequences(X, np.zeros(len(X)), self.seq_length)
                X_tensor = torch.tensor(X_seq, dtype=torch.float32).to(self.device)
                
                model.eval()
                with torch.no_grad():
                    proba = model.predict_proba(X_tensor).cpu().numpy()
                
                # Pad to match original length
                padding = np.zeros((self.seq_length - 1, self.num_classes))
                padding[:] = 1.0 / self.num_classes  # Uniform for padded
                proba = np.vstack([padding, proba])
            
            # Weight by model weight
            all_probas.append(proba * self.weights[name])
        
        # Average weighted probabilities
        avg_proba = np.mean(all_probas, axis=0)
        
        return avg_proba
    
    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """
        Predict class probabilities with calibration.
        
        Args:
            X: Features of shape (n_samples, n_features)
        
        Returns:
            Calibrated probabilities of shape (n_samples, num_classes)
        """
        if not self.is_fitted:
            raise RuntimeError("Model not fitted. Call fit() first.")
        
        X_scaled = self.scaler.transform(X)
        raw_probas = self._get_raw_probas(X_scaled)
        
        if self.calibrator is not None:
            # Get calibrated predictions
            calibrated = self.calibrator.predict_proba(raw_probas)
            return calibrated
        
        # Normalize raw probas
        return raw_probas / raw_probas.sum(axis=1, keepdims=True)
    
    def predict(self, X: np.ndarray) -> np.ndarray:
        """
        Predict class labels.
        
        Args:
            X: Features of shape (n_samples, n_features)
        
        Returns:
            Predicted class indices
        """
        probas = self.predict_proba(X)
        return np.argmax(probas, axis=1)
    
    def predict_regime(self, X: np.ndarray) -> List[str]:
        """
        Predict regime names.
        
        Args:
            X: Features
        
        Returns:
            List of regime names
        """
        predictions = self.predict(X)
        return [self.REGIME_CLASSES[p] for p in predictions]
    
    def get_model_votes(self, X: np.ndarray) -> Dict[str, np.ndarray]:
        """
        Get individual model predictions for analysis.
        
        Args:
            X: Features
        
        Returns:
            Dict of model name -> predictions
        """
        X_scaled = self.scaler.transform(X)
        votes = {}
        
        for name, model in self.models.items():
            if name in ['xgboost', 'random_forest']:
                votes[name] = model.predict(X_scaled)
            else:
                X_seq, _ = create_sequences(X_scaled, np.zeros(len(X_scaled)), self.seq_length)
                X_tensor = torch.tensor(X_seq, dtype=torch.float32).to(self.device)
                
                model.eval()
                with torch.no_grad():
                    pred = model.predict(X_tensor).cpu().numpy()
                
                # Pad
                padding = np.zeros(self.seq_length - 1, dtype=np.int64)
                votes[name] = np.concatenate([padding, pred])
        
        return votes
    
    def get_agreement_score(self, X: np.ndarray) -> np.ndarray:
        """
        Get model agreement score (0-1).
        
        High agreement = high confidence
        Low agreement = uncertain
        
        Args:
            X: Features
        
        Returns:
            Agreement scores
        """
        votes = self.get_model_votes(X)
        vote_matrix = np.stack(list(votes.values()), axis=1)
        
        agreement = []
        for i in range(len(X)):
            row_votes = vote_matrix[i]
            # Count most common vote
            unique, counts = np.unique(row_votes, return_counts=True)
            max_agreement = counts.max() / len(self.models)
            agreement.append(max_agreement)
        
        return np.array(agreement)
    
    def save(self, path: str):
        """Save ensemble to disk"""
        state = {
            'input_size': self.input_size,
            'seq_length': self.seq_length,
            'weights': self.weights,
            'scaler': self.scaler,
            'calibrator': self.calibrator,
            'is_fitted': self.is_fitted,
        }
        
        # Save sklearn models
        for name, model in self.models.items():
            if name in ['xgboost', 'random_forest']:
                state[f'model_{name}'] = model
        
        # Save PyTorch models
        for name, model in self.models.items():
            if name in ['lstm', 'transformer']:
                state[f'model_{name}_state'] = model.state_dict()
                state[f'model_{name}_config'] = {
                    'input_size': model.input_size,
                }
        
        joblib.dump(state, path)
    
    @classmethod
    def load(cls, path: str, device: str = 'cpu') -> 'EnsembleRegimeClassifier':
        """Load ensemble from disk"""
        state = joblib.load(path)
        
        ensemble = cls(
            input_size=state['input_size'],
            seq_length=state['seq_length'],
            device=device
        )
        
        ensemble.weights = state['weights']
        ensemble.scaler = state['scaler']
        ensemble.calibrator = state['calibrator']
        ensemble.is_fitted = state['is_fitted']
        
        # Load sklearn models
        for name in ['xgboost', 'random_forest']:
            if f'model_{name}' in state:
                ensemble.models[name] = state[f'model_{name}']
        
        # Load PyTorch models
        for name in ['lstm', 'transformer']:
            if f'model_{name}_state' in state:
                ensemble.models[name].load_state_dict(state[f'model_{name}_state'])
                ensemble.models[name].to(device)
        
        return ensemble


def trading_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    returns: np.ndarray
) -> Dict[str, float]:
    """
    Evaluate if regime predictions would be profitable.
    
    Args:
        y_true: True regimes
        y_pred: Predicted regimes
        returns: Actual returns at each time step
    
    Returns:
        Dict with trading metrics
    """
    from sklearn.metrics import precision_score, recall_score
    
    # Convert to numpy if needed
    y_true = np.array(y_true)
    y_pred = np.array(y_pred)
    returns = np.array(returns)
    
    # Create masks for trending regimes
    true_trending = np.isin(y_true, [0, 1])  # TRENDING_UP, TRENDING_DOWN
    pred_trending = np.isin(y_pred, [0, 1])
    
    # Precision on trending (how many predicted trending are actually trending)
    if pred_trending.sum() > 0:
        trending_precision = (true_trending & pred_trending).sum() / pred_trending.sum()
    else:
        trending_precision = 0.0
    
    # Recall on trending (how many true trending did we catch)
    if true_trending.sum() > 0:
        trending_recall = (true_trending & pred_trending).sum() / true_trending.sum()
    else:
        trending_recall = 0.0
    
    # Simulate trading based on predictions
    # TRENDING_UP = 1 (long), TRENDING_DOWN = -1 (short), else 0
    signals = np.where(y_pred == 0, 1, np.where(y_pred == 1, -1, 0))
    
    # Calculate PnL
    pnl = signals * returns
    cumulative_pnl = np.cumsum(pnl)
    
    # Trading metrics
    sharpe = pnl.mean() / (pnl.std() + 1e-8) * np.sqrt(252)
    
    # Max drawdown
    peak = np.maximum.accumulate(cumulative_pnl)
    drawdown = (peak - cumulative_pnl)
    max_drawdown = drawdown.max() if len(drawdown) > 0 else 0.0
    
    return {
        'trending_precision': trending_precision,
        'trending_recall': trending_recall,
        'simulated_sharpe': sharpe,
        'max_drawdown': max_drawdown,
        'total_trades': (signals != 0).sum(),
        'final_pnl': cumulative_pnl[-1] if len(cumulative_pnl) > 0 else 0.0,
    }

