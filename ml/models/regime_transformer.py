"""
MFT Trading System - Transformer Regime Classifier
===================================================

Transformer-based model for market regime classification.

WHY TRANSFORMER FOR REGIME DETECTION:
- Self-attention captures long-range dependencies better than LSTM
- Can learn which past time steps are most relevant for current regime
- More parallelizable than LSTM - faster training
- Better at detecting regime TRANSITIONS

The model uses:
- Positional encoding for temporal information
- Multi-layer transformer encoder
- Classification head with final hidden state
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
import numpy as np
import math
from typing import Optional, Tuple, Dict, List


class PositionalEncoding(nn.Module):
    """
    Positional encoding for transformer.
    
    Adds temporal position information since attention is permutation invariant.
    Uses sinusoidal encoding as in original "Attention is All You Need" paper.
    """
    
    def __init__(self, d_model: int, max_len: int = 500, dropout: float = 0.1):
        """
        Initialize positional encoding.
        
        Args:
            d_model: Model dimension
            max_len: Maximum sequence length
            dropout: Dropout probability
        """
        super().__init__()
        self.dropout = nn.Dropout(p=dropout)
        
        # Create positional encoding matrix
        pe = torch.zeros(max_len, d_model)
        position = torch.arange(0, max_len, dtype=torch.float).unsqueeze(1)
        div_term = torch.exp(torch.arange(0, d_model, 2).float() * (-math.log(10000.0) / d_model))
        
        pe[:, 0::2] = torch.sin(position * div_term)
        pe[:, 1::2] = torch.cos(position * div_term)
        pe = pe.unsqueeze(0)  # Shape: (1, max_len, d_model)
        
        # Register as buffer (not a parameter, but saved with model)
        self.register_buffer('pe', pe)
    
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Add positional encoding to input.
        
        Args:
            x: Input tensor of shape (batch, seq_len, d_model)
        
        Returns:
            Tensor with positional encoding added
        """
        x = x + self.pe[:, :x.size(1), :]
        return self.dropout(x)


class RegimeTransformer(nn.Module):
    """
    Transformer for market regime classification.
    
    Attention mechanism captures which past time steps are most
    important for determining the current regime.
    
    Better than LSTM for detecting regime transitions because
    it can directly attend to arbitrary past positions.
    """
    
    REGIME_CLASSES = ['TRENDING_UP', 'TRENDING_DOWN', 'RANGE_BOUND', 'VOLATILE_CHOPPY']
    
    def __init__(
        self,
        input_size: int = 80,
        d_model: int = 128,
        nhead: int = 8,
        num_layers: int = 4,
        dim_feedforward: int = 512,
        dropout: float = 0.1,
        num_classes: int = 4,
        max_seq_len: int = 500
    ):
        """
        Initialize transformer regime classifier.
        
        Args:
            input_size: Number of input features
            d_model: Model dimension
            nhead: Number of attention heads
            num_layers: Number of transformer layers
            dim_feedforward: Feedforward network dimension
            dropout: Dropout probability
            num_classes: Number of output classes
            max_seq_len: Maximum sequence length
        """
        super().__init__()
        
        self.input_size = input_size
        self.d_model = d_model
        self.num_classes = num_classes
        
        # Input projection
        self.input_projection = nn.Linear(input_size, d_model)
        
        # Positional encoding
        self.pos_encoding = PositionalEncoding(d_model, max_seq_len, dropout)
        
        # Transformer encoder
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=nhead,
            dim_feedforward=dim_feedforward,
            dropout=dropout,
            activation='gelu',
            batch_first=True
        )
        self.transformer = nn.TransformerEncoder(encoder_layer, num_layers)
        
        # Layer normalization
        self.norm = nn.LayerNorm(d_model)
        
        # Classification head
        self.fc = nn.Sequential(
            nn.Linear(d_model, d_model // 2),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(d_model // 2, num_classes)
        )
        
        # CLS token for classification (like BERT)
        self.cls_token = nn.Parameter(torch.randn(1, 1, d_model))
        
        # Initialize weights
        self._init_weights()
    
    def _init_weights(self):
        """Initialize model weights"""
        for name, param in self.named_parameters():
            if 'weight' in name and param.dim() >= 2:
                nn.init.xavier_uniform_(param)
            elif 'bias' in name:
                nn.init.zeros_(param)
    
    def forward(
        self,
        x: torch.Tensor,
        src_mask: Optional[torch.Tensor] = None
    ) -> torch.Tensor:
        """
        Forward pass.
        
        Args:
            x: Input tensor of shape (batch, seq_len, features)
            src_mask: Optional attention mask
        
        Returns:
            Logits of shape (batch, num_classes)
        """
        batch_size, seq_len, _ = x.shape
        
        # Project input to model dimension
        x = self.input_projection(x)  # (batch, seq_len, d_model)
        
        # Add CLS token at the beginning
        cls_tokens = self.cls_token.expand(batch_size, -1, -1)
        x = torch.cat([cls_tokens, x], dim=1)  # (batch, seq_len + 1, d_model)
        
        # Add positional encoding
        x = self.pos_encoding(x)
        
        # Transformer forward
        x = self.transformer(x, src_mask)
        
        # Normalize
        x = self.norm(x)
        
        # Use CLS token output for classification
        cls_output = x[:, 0, :]  # (batch, d_model)
        
        # Classification
        logits = self.fc(cls_output)
        
        return logits
    
    def predict(self, x: torch.Tensor) -> torch.Tensor:
        """Make predictions"""
        self.eval()
        with torch.no_grad():
            logits = self.forward(x)
            return torch.argmax(logits, dim=1)
    
    def predict_proba(self, x: torch.Tensor) -> torch.Tensor:
        """Get class probabilities"""
        self.eval()
        with torch.no_grad():
            logits = self.forward(x)
            return F.softmax(logits, dim=1)
    
    def predict_regime(self, x: torch.Tensor) -> List[str]:
        """Predict regime names"""
        predictions = self.predict(x)
        return [self.REGIME_CLASSES[p] for p in predictions.cpu().numpy()]
    
    def get_attention_maps(
        self,
        x: torch.Tensor,
        layer_idx: int = -1
    ) -> torch.Tensor:
        """
        Get attention maps for interpretability.
        
        Args:
            x: Input tensor
            layer_idx: Which transformer layer to get attention from
        
        Returns:
            Attention weights
        """
        # This requires modifying forward to save attention weights
        # For now, return None - would need hook implementation
        return None


class RegimeTransformerTrainer:
    """
    Trainer for RegimeTransformer with proper handling of class imbalance.
    """
    
    def __init__(
        self,
        model: RegimeTransformer,
        device: str = 'cpu',
        learning_rate: float = 1e-4,
        weight_decay: float = 1e-4
    ):
        """
        Initialize trainer.
        
        Args:
            model: RegimeTransformer model
            device: Device to train on
            learning_rate: Learning rate
            weight_decay: Weight decay
        """
        self.model = model.to(device)
        self.device = device
        
        self.optimizer = torch.optim.AdamW(
            model.parameters(),
            lr=learning_rate,
            weight_decay=weight_decay
        )
        
        # Warmup scheduler
        self.warmup_steps = 100
        self.scheduler = torch.optim.lr_scheduler.OneCycleLR(
            self.optimizer,
            max_lr=learning_rate * 10,
            total_steps=1000,  # Will be updated in fit()
            pct_start=0.1,
            anneal_strategy='cos'
        )
        
        self.criterion = None
    
    def fit(
        self,
        train_loader: torch.utils.data.DataLoader,
        val_loader: Optional[torch.utils.data.DataLoader] = None,
        epochs: int = 100,
        class_weights: Optional[torch.Tensor] = None,
        early_stopping_patience: int = 15,
        label_smoothing: float = 0.1
    ) -> Dict[str, List[float]]:
        """
        Train the model.
        
        Args:
            train_loader: Training data loader
            val_loader: Validation data loader
            epochs: Number of epochs
            class_weights: Optional class weights
            early_stopping_patience: Early stopping patience
            label_smoothing: Label smoothing factor
        
        Returns:
            Training history
        """
        # Update scheduler total steps
        total_steps = epochs * len(train_loader)
        self.scheduler = torch.optim.lr_scheduler.OneCycleLR(
            self.optimizer,
            max_lr=self.optimizer.param_groups[0]['lr'] * 10,
            total_steps=total_steps,
            pct_start=0.1,
            anneal_strategy='cos'
        )
        
        # Set up loss function
        if class_weights is not None:
            self.criterion = nn.CrossEntropyLoss(
                weight=class_weights.to(self.device),
                label_smoothing=label_smoothing
            )
        else:
            self.criterion = nn.CrossEntropyLoss(label_smoothing=label_smoothing)
        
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
                self.scheduler.step()
                
                train_loss += loss.item()
            
            avg_train_loss = train_loss / len(train_loader)
            history['train_loss'].append(avg_train_loss)
            
            # Validation
            if val_loader is not None:
                val_loss, val_acc = self._validate(val_loader)
                history['val_loss'].append(val_loss)
                history['val_acc'].append(val_acc)
                
                # Early stopping
                if val_loss < best_val_loss:
                    best_val_loss = val_loss
                    patience_counter = 0
                    self.best_state = self.model.state_dict().copy()
                else:
                    patience_counter += 1
                    if patience_counter >= early_stopping_patience:
                        print(f"Early stopping at epoch {epoch}")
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


class LearnablePositionalEncoding(nn.Module):
    """
    Learnable positional encoding - alternative to sinusoidal.
    
    Can learn task-specific position representations.
    """
    
    def __init__(self, d_model: int, max_len: int = 500, dropout: float = 0.1):
        super().__init__()
        self.dropout = nn.Dropout(p=dropout)
        self.pe = nn.Parameter(torch.randn(1, max_len, d_model))
    
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = x + self.pe[:, :x.size(1), :]
        return self.dropout(x)

