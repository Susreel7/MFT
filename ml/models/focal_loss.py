"""
MFT Trading System - Focal Loss
===============================

Focal Loss for handling class imbalance in regime classification.

WHY FOCAL LOSS:
- Standard cross-entropy treats all samples equally
- With class imbalance (97% RANGE_BOUND), model learns to always predict majority
- Focal loss DOWN-WEIGHTS easy examples (majority class)
- Model focuses on hard examples (rare trending classes)

Formula:
    FL(p_t) = -alpha_t * (1 - p_t)^gamma * log(p_t)
    
    - p_t is the probability of the correct class
    - gamma (focusing parameter) reduces loss for well-classified examples
    - alpha_t is the class weight
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
import numpy as np
from typing import Optional


class FocalLoss(nn.Module):
    """
    Focal Loss for multi-class classification with class imbalance.
    
    From "Focal Loss for Dense Object Detection" (Lin et al., 2017)
    
    The focusing parameter gamma smoothly adjusts the rate at which easy
    examples are down-weighted. When gamma = 0, focal loss equals CE loss.
    
    Typical gamma values: 0.5, 1, 2, 5
    """
    
    def __init__(
        self,
        gamma: float = 2.0,
        alpha: Optional[torch.Tensor] = None,
        reduction: str = 'mean',
        label_smoothing: float = 0.0
    ):
        """
        Initialize Focal Loss.
        
        Args:
            gamma: Focusing parameter. Higher = more focus on hard examples.
                   0 = standard CE loss
                   2 = typical good value
                   5 = very aggressive focusing
            alpha: Per-class weights tensor. Shape: (num_classes,)
                   Set higher weights for minority classes.
            reduction: 'mean', 'sum', or 'none'
            label_smoothing: Label smoothing factor (0-1)
        """
        super().__init__()
        
        self.gamma = gamma
        self.alpha = alpha
        self.reduction = reduction
        self.label_smoothing = label_smoothing
    
    def forward(
        self,
        inputs: torch.Tensor,
        targets: torch.Tensor
    ) -> torch.Tensor:
        """
        Compute focal loss.
        
        Args:
            inputs: Predicted logits of shape (N, C) where C = num_classes
            targets: Ground truth class indices of shape (N,)
        
        Returns:
            Focal loss value
        """
        # Get number of classes
        num_classes = inputs.size(1)
        
        # Apply label smoothing if specified
        if self.label_smoothing > 0:
            with torch.no_grad():
                targets_one_hot = F.one_hot(targets, num_classes).float()
                targets_smooth = targets_one_hot * (1 - self.label_smoothing) + \
                                self.label_smoothing / num_classes
        
        # Compute softmax probabilities
        p = F.softmax(inputs, dim=1)
        
        # Get the probability of the true class for each sample
        # Shape: (N, 1)
        p_t = p.gather(1, targets.unsqueeze(1)).squeeze(1)
        
        # Compute standard cross-entropy loss (without reduction)
        ce_loss = F.cross_entropy(inputs, targets, reduction='none')
        
        # Compute focal weight: (1 - p_t)^gamma
        focal_weight = (1 - p_t) ** self.gamma
        
        # Apply focal weight
        focal_loss = focal_weight * ce_loss
        
        # Apply class weights if provided
        if self.alpha is not None:
            alpha = self.alpha.to(inputs.device)
            alpha_t = alpha.gather(0, targets)
            focal_loss = alpha_t * focal_loss
        
        # Reduction
        if self.reduction == 'mean':
            return focal_loss.mean()
        elif self.reduction == 'sum':
            return focal_loss.sum()
        else:
            return focal_loss


class ClassBalancedFocalLoss(nn.Module):
    """
    Class-Balanced Focal Loss.
    
    From "Class-Balanced Loss Based on Effective Number of Samples" (Cui et al., 2019)
    
    Combines focal loss with effective number of samples weighting.
    Better than just inverse frequency weighting for extreme imbalance.
    """
    
    def __init__(
        self,
        num_classes: int,
        samples_per_class: torch.Tensor,
        beta: float = 0.9999,
        gamma: float = 2.0,
        reduction: str = 'mean'
    ):
        """
        Initialize Class-Balanced Focal Loss.
        
        Args:
            num_classes: Number of classes
            samples_per_class: Tensor of sample counts per class
            beta: Beta parameter for effective number calculation
                  Higher beta = stronger class balancing
            gamma: Focal loss gamma parameter
            reduction: 'mean', 'sum', or 'none'
        """
        super().__init__()
        
        self.num_classes = num_classes
        self.gamma = gamma
        self.reduction = reduction
        
        # Calculate effective number of samples
        # E_n = (1 - beta^n) / (1 - beta)
        effective_num = 1.0 - torch.pow(beta, samples_per_class)
        effective_num = effective_num / (1.0 - beta)
        
        # Calculate weights (inverse of effective number)
        weights = 1.0 / effective_num
        weights = weights / weights.sum() * num_classes  # Normalize
        
        self.register_buffer('weights', weights)
    
    def forward(
        self,
        inputs: torch.Tensor,
        targets: torch.Tensor
    ) -> torch.Tensor:
        """
        Compute class-balanced focal loss.
        
        Args:
            inputs: Predicted logits of shape (N, C)
            targets: Ground truth class indices of shape (N,)
        
        Returns:
            Loss value
        """
        # Compute softmax probabilities
        p = F.softmax(inputs, dim=1)
        p_t = p.gather(1, targets.unsqueeze(1)).squeeze(1)
        
        # Compute CE loss
        ce_loss = F.cross_entropy(inputs, targets, reduction='none')
        
        # Focal weight
        focal_weight = (1 - p_t) ** self.gamma
        
        # Class balance weight
        cb_weight = self.weights.gather(0, targets)
        
        # Combined loss
        loss = cb_weight * focal_weight * ce_loss
        
        if self.reduction == 'mean':
            return loss.mean()
        elif self.reduction == 'sum':
            return loss.sum()
        return loss


class AsymmetricFocalLoss(nn.Module):
    """
    Asymmetric Focal Loss.
    
    Different gamma values for positive and negative classes.
    Useful when we care more about detecting minority class (trending).
    """
    
    def __init__(
        self,
        gamma_pos: float = 1.0,
        gamma_neg: float = 4.0,
        alpha: Optional[torch.Tensor] = None,
        reduction: str = 'mean'
    ):
        """
        Initialize Asymmetric Focal Loss.
        
        Args:
            gamma_pos: Focusing parameter for positive (correct) predictions
            gamma_neg: Focusing parameter for negative (incorrect) predictions
                       Higher = more focus on hard negatives
            alpha: Per-class weights
            reduction: 'mean', 'sum', or 'none'
        """
        super().__init__()
        
        self.gamma_pos = gamma_pos
        self.gamma_neg = gamma_neg
        self.alpha = alpha
        self.reduction = reduction
    
    def forward(
        self,
        inputs: torch.Tensor,
        targets: torch.Tensor
    ) -> torch.Tensor:
        """
        Compute asymmetric focal loss.
        
        Args:
            inputs: Predicted logits of shape (N, C)
            targets: Ground truth class indices of shape (N,)
        
        Returns:
            Loss value
        """
        num_classes = inputs.size(1)
        
        # Convert to one-hot
        targets_one_hot = F.one_hot(targets, num_classes).float()
        
        # Compute probabilities
        p = F.softmax(inputs, dim=1)
        
        # Compute positive and negative weights
        pos_weight = (1 - p) ** self.gamma_pos
        neg_weight = p ** self.gamma_neg
        
        # Compute loss
        loss = -targets_one_hot * pos_weight * torch.log(p + 1e-8) - \
               (1 - targets_one_hot) * neg_weight * torch.log(1 - p + 1e-8)
        
        # Apply class weights
        if self.alpha is not None:
            alpha = self.alpha.to(inputs.device)
            loss = loss * alpha.unsqueeze(0)
        
        # Sum across classes
        loss = loss.sum(dim=1)
        
        if self.reduction == 'mean':
            return loss.mean()
        elif self.reduction == 'sum':
            return loss.sum()
        return loss


def calculate_focal_alpha(
    class_counts: np.ndarray,
    method: str = 'inverse_freq'
) -> torch.Tensor:
    """
    Calculate alpha weights for focal loss.
    
    Args:
        class_counts: Array of sample counts per class
        method: 'inverse_freq', 'sqrt_inverse', or 'effective_num'
    
    Returns:
        Alpha tensor for focal loss
    """
    class_counts = np.array(class_counts, dtype=np.float32)
    total = class_counts.sum()
    
    if method == 'inverse_freq':
        # Simple inverse frequency
        alpha = total / (len(class_counts) * class_counts)
    elif method == 'sqrt_inverse':
        # Square root of inverse (less aggressive)
        alpha = np.sqrt(total / (len(class_counts) * class_counts))
    elif method == 'effective_num':
        # Effective number of samples
        beta = 0.9999
        effective = (1 - np.power(beta, class_counts)) / (1 - beta)
        alpha = 1.0 / effective
    else:
        raise ValueError(f"Unknown method: {method}")
    
    # Normalize
    alpha = alpha / alpha.sum() * len(class_counts)
    
    return torch.tensor(alpha, dtype=torch.float32)

