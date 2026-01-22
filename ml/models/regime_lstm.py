"""
MFT Trading System - LSTM Regime Classifier
============================================

LSTM-based model for market regime classification.

WHY LSTM FOR REGIME DETECTION:
- Regime detection requires understanding SEQUENCES of market behavior
- Point-in-time classification (XGBoost) misses temporal patterns
- LSTMs capture how features evolve over time
- Bidirectional processing sees patterns from both directions

The model uses:
- Bidirectional LSTM for temporal pattern recognition
- Multi-head self-attention for focusing on important time steps
- Dropout for regularization
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
import numpy as np
from typing import Tuple, Optional, Dict, List


class RegimeLSTM(nn.Module):
    """
    LSTM for regime classification - captures temporal patterns.
    
    Regime detection needs SEQUENCE understanding, not point-in-time.
    This model processes windows of features and classifies the current regime.
    
    Attributes:
        input_size: Number of features per time step
        hidden_size: LSTM hidden dimension
        num_layers: Number of LSTM layers
        num_classes: Number of regime classes (4: TRENDING_UP, TRENDING_DOWN, RANGE_BOUND, VOLATILE)
    """
    
    REGIME_CLASSES = ['TRENDING_UP', 'TRENDING_DOWN', 'RANGE_BOUND', 'VOLATILE_CHOPPY']
    
    def __init__(
        self,
        input_size: int = 80,
        hidden_size: int = 128,
        num_layers: int = 2,
        num_classes: int = 4,
        dropout: float = 0.3,
        bidirectional: bool = True,
        use_attention: bool = True
    ):
        """
        Initialize LSTM regime classifier.
        
        Args:
            input_size: Number of input features
            hidden_size: LSTM hidden dimension
            num_layers: Number of LSTM layers
            num_classes: Number of output classes
            dropout: Dropout probability
            bidirectional: Use bidirectional LSTM
            use_attention: Use self-attention after LSTM
        """
        super().__init__()
        
        self.input_size = input_size
        self.hidden_size = hidden_size
        self.num_layers = num_layers
        self.num_classes = num_classes
        self.bidirectional = bidirectional
        self.use_attention = use_attention
        
        # Input normalization
        self.input_norm = nn.LayerNorm(input_size)
        
        # LSTM layers
        self.lstm = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0,
            bidirectional=bidirectional
        )
        
        # Calculate output dimension
        lstm_output_size = hidden_size * 2 if bidirectional else hidden_size
        
        # Self-attention for focusing on important time steps
        if use_attention:
            self.attention = nn.MultiheadAttention(
                embed_dim=lstm_output_size,
                num_heads=8,
                dropout=dropout,
                batch_first=True
            )
            self.attention_norm = nn.LayerNorm(lstm_output_size)
        
        # Classification head
        self.fc = nn.Sequential(
            nn.Linear(lstm_output_size, 64),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(64, 32),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(32, num_classes)
        )
        
        # Initialize weights
        self._init_weights()
    
    def _init_weights(self):
        """Initialize model weights"""
        for name, param in self.named_parameters():
            if 'weight' in name:
                if 'lstm' in name:
                    nn.init.orthogonal_(param)
                elif 'fc' in name and param.dim() >= 2:
                    nn.init.xavier_uniform_(param)
            elif 'bias' in name:
                nn.init.zeros_(param)
    
    def forward(
        self,
        x: torch.Tensor,
        lengths: Optional[torch.Tensor] = None
    ) -> torch.Tensor:
        """
        Forward pass.
        
        Args:
            x: Input tensor of shape (batch, seq_len, features)
            lengths: Optional tensor of actual sequence lengths
        
        Returns:
            Logits of shape (batch, num_classes)
        """
        batch_size, seq_len, _ = x.shape
        
        # Normalize input
        x = self.input_norm(x)
        
        # LSTM forward
        lstm_out, (h_n, c_n) = self.lstm(x)
        # lstm_out shape: (batch, seq_len, hidden_size * num_directions)
        
        # Apply self-attention
        if self.use_attention:
            attn_out, attn_weights = self.attention(lstm_out, lstm_out, lstm_out)
            lstm_out = self.attention_norm(lstm_out + attn_out)  # Residual connection
        
        # Use the last time step's output
        # For variable-length sequences, would use lengths to get correct final state
        final_output = lstm_out[:, -1, :]
        
        # Classification
        logits = self.fc(final_output)
        
        return logits
    
    def predict(self, x: torch.Tensor) -> torch.Tensor:
        """
        Make predictions.
        
        Args:
            x: Input tensor
        
        Returns:
            Predicted class indices
        """
        self.eval()
        with torch.no_grad():
            logits = self.forward(x)
            return torch.argmax(logits, dim=1)
    
    def predict_proba(self, x: torch.Tensor) -> torch.Tensor:
        """
        Get class probabilities.
        
        Args:
            x: Input tensor
        
        Returns:
            Class probabilities
        """
        self.eval()
        with torch.no_grad():
            logits = self.forward(x)
            return F.softmax(logits, dim=1)
    
    def predict_regime(self, x: torch.Tensor) -> List[str]:
        """
        Predict regime names.
        
        Args:
            x: Input tensor
        
        Returns:
            List of regime names
        """
        predictions = self.predict(x)
        return [self.REGIME_CLASSES[p] for p in predictions.cpu().numpy()]
    
    def get_attention_weights(self, x: torch.Tensor) -> Optional[torch.Tensor]:
        """
        Get attention weights for interpretability.
        
        Args:
            x: Input tensor
        
        Returns:
            Attention weights or None if attention not used
        """
        if not self.use_attention:
            return None
        
        self.eval()
        with torch.no_grad():
            x = self.input_norm(x)
            lstm_out, _ = self.lstm(x)
            _, attn_weights = self.attention(lstm_out, lstm_out, lstm_out)
            return attn_weights


class RegimeLSTMTrainer:
    """
    Trainer for RegimeLSTM model with proper handling of class imbalance.
    """
    
    def __init__(
        self,
        model: RegimeLSTM,
        device: str = 'cpu',
        learning_rate: float = 1e-3,
        weight_decay: float = 1e-5
    ):
        """
        Initialize trainer.
        
        Args:
            model: RegimeLSTM model
            device: Device to train on
            learning_rate: Learning rate
            weight_decay: Weight decay for regularization
        """
        self.model = model.to(device)
        self.device = device
        
        self.optimizer = torch.optim.AdamW(
            model.parameters(),
            lr=learning_rate,
            weight_decay=weight_decay
        )
        
        self.scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
            self.optimizer,
            mode='min',
            factor=0.5,
            patience=5,
            verbose=True
        )
        
        self.criterion = None  # Set in fit() based on class weights
    
    def fit(
        self,
        train_loader: torch.utils.data.DataLoader,
        val_loader: Optional[torch.utils.data.DataLoader] = None,
        epochs: int = 100,
        class_weights: Optional[torch.Tensor] = None,
        early_stopping_patience: int = 10
    ) -> Dict[str, List[float]]:
        """
        Train the model.
        
        Args:
            train_loader: Training data loader
            val_loader: Validation data loader
            epochs: Number of epochs
            class_weights: Optional class weights for imbalance
            early_stopping_patience: Early stopping patience
        
        Returns:
            Training history
        """
        # Set up loss function with class weights
        if class_weights is not None:
            self.criterion = nn.CrossEntropyLoss(weight=class_weights.to(self.device))
        else:
            self.criterion = nn.CrossEntropyLoss()
        
        history = {'train_loss': [], 'val_loss': [], 'val_acc': []}
        best_val_loss = float('inf')
        patience_counter = 0
        
        for epoch in range(epochs):
            # Training
            self.model.train()
            train_loss = 0.0
            
            for batch_x, batch_y in train_loader:
                batch_x = batch_x.to(self.device)
                batch_y = batch_y.to(self.device)
                
                self.optimizer.zero_grad()
                logits = self.model(batch_x)
                loss = self.criterion(logits, batch_y)
                loss.backward()
                
                # Gradient clipping
                torch.nn.utils.clip_grad_norm_(self.model.parameters(), max_norm=1.0)
                
                self.optimizer.step()
                train_loss += loss.item()
            
            avg_train_loss = train_loss / len(train_loader)
            history['train_loss'].append(avg_train_loss)
            
            # Validation
            if val_loader is not None:
                val_loss, val_acc = self._validate(val_loader)
                history['val_loss'].append(val_loss)
                history['val_acc'].append(val_acc)
                
                # Learning rate scheduling
                self.scheduler.step(val_loss)
                
                # Early stopping
                if val_loss < best_val_loss:
                    best_val_loss = val_loss
                    patience_counter = 0
                    # Save best model state
                    self.best_state = self.model.state_dict().copy()
                else:
                    patience_counter += 1
                    if patience_counter >= early_stopping_patience:
                        print(f"Early stopping at epoch {epoch}")
                        # Restore best model
                        self.model.load_state_dict(self.best_state)
                        break
            
            if epoch % 10 == 0:
                val_info = f", val_loss: {val_loss:.4f}, val_acc: {val_acc:.4f}" if val_loader else ""
                print(f"Epoch {epoch}: train_loss: {avg_train_loss:.4f}{val_info}")
        
        return history
    
    def _validate(self, val_loader: torch.utils.data.DataLoader) -> Tuple[float, float]:
        """Validate the model"""
        self.model.eval()
        val_loss = 0.0
        correct = 0
        total = 0
        
        with torch.no_grad():
            for batch_x, batch_y in val_loader:
                batch_x = batch_x.to(self.device)
                batch_y = batch_y.to(self.device)
                
                logits = self.model(batch_x)
                loss = self.criterion(logits, batch_y)
                val_loss += loss.item()
                
                predictions = torch.argmax(logits, dim=1)
                correct += (predictions == batch_y).sum().item()
                total += batch_y.size(0)
        
        avg_val_loss = val_loss / len(val_loader)
        accuracy = correct / total
        
        return avg_val_loss, accuracy


def create_sequences(
    features: np.ndarray,
    labels: np.ndarray,
    seq_length: int = 20
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Create sequences for LSTM training.
    
    Args:
        features: Feature array of shape (n_samples, n_features)
        labels: Label array of shape (n_samples,)
        seq_length: Length of each sequence
    
    Returns:
        X: Sequences of shape (n_sequences, seq_length, n_features)
        y: Labels of shape (n_sequences,)
    """
    n_samples = len(features)
    n_sequences = n_samples - seq_length + 1
    
    X = np.zeros((n_sequences, seq_length, features.shape[1]))
    y = np.zeros(n_sequences, dtype=np.int64)
    
    for i in range(n_sequences):
        X[i] = features[i:i + seq_length]
        y[i] = labels[i + seq_length - 1]  # Label for the last time step
    
    return X, y


def calculate_class_weights(labels: np.ndarray) -> torch.Tensor:
    """
    Calculate class weights for handling imbalance.
    
    Uses inverse frequency weighting - rare classes get higher weights.
    
    Args:
        labels: Array of class labels
    
    Returns:
        Tensor of class weights
    """
    unique, counts = np.unique(labels, return_counts=True)
    total = len(labels)
    
    # Inverse frequency weighting
    weights = total / (len(unique) * counts)
    
    # Normalize
    weights = weights / weights.sum() * len(unique)
    
    return torch.tensor(weights, dtype=torch.float32)

