"""
MFT Trading System - Reinforcement Learning Strategy Selector
=============================================================

RL agent for dynamic strategy selection based on market conditions.

WHY RL FOR STRATEGY SELECTION:
- Different market regimes need different strategies
- Static rules don't adapt to changing conditions
- RL learns optimal policy from historical data
- Can balance multiple objectives (profit, risk, costs)

The agent:
- Observes market features + current position
- Selects which strategy to activate (or no trade)
- Gets rewarded based on risk-adjusted P&L
- Learns to pick right strategy for each market state
"""

import numpy as np
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field
from datetime import datetime
import warnings

try:
    import gymnasium as gym
    from gymnasium import spaces
    HAS_GYMNASIUM = True
except ImportError:
    HAS_GYMNASIUM = False
    # Create mock classes for when gymnasium is not installed
    class spaces:
        @staticmethod
        def Box(low, high, shape, dtype=np.float32):
            return {'type': 'box', 'shape': shape}
        
        @staticmethod
        def Discrete(n):
            return {'type': 'discrete', 'n': n}
    
    class gym:
        class Env:
            pass


# Strategy registry - maps action indices to strategy names
STRATEGY_REGISTRY = {
    0: 'NO_TRADE',
    1: 'BullCallSpread',
    2: 'BearPutSpread',
    3: 'IronCondor',
    4: 'IronButterfly',
    5: 'LongStraddle',
    6: 'VIXSpikeReversion',
    7: 'ShortStrangle',
    8: 'EODTheta',
    9: 'JadeLizard',
    10: 'RatioSpread',
    11: 'MomentumBreakout',
    12: 'RangeTrading',
    13: 'ExpiryDay',
}


@dataclass
class TradeResult:
    """Result of executing a strategy"""
    strategy: str
    pnl: float
    gross_pnl: float
    costs: float
    drawdown: float
    hold_time: int  # minutes
    risk_respected: bool
    entry_reason: str = ""
    exit_reason: str = ""


@dataclass
class Position:
    """Current position state"""
    is_open: bool = False
    strategy: str = ""
    entry_price: float = 0.0
    entry_time: Optional[datetime] = None
    unrealized_pnl: float = 0.0
    max_drawdown: float = 0.0


class TradingEnv:
    """
    Custom trading environment for RL strategy selection.
    
    State: Market features (80) + Position info (5)
    Action: Which strategy to use (0=hold, 1-13=activate strategy)
    Reward: Risk-adjusted P&L
    
    Compatible with gymnasium/gym interface.
    """
    
    # Environment constants
    FEATURE_DIM = 80
    POSITION_DIM = 5
    NUM_STRATEGIES = 14  # 0=hold + 13 strategies
    
    def __init__(
        self,
        data: np.ndarray,
        returns: np.ndarray = None,
        strategies: Dict = None,
        initial_capital: float = 100000.0,
        max_position_pct: float = 0.02,
        transaction_cost: float = 0.001,
        max_steps: int = None
    ):
        """
        Initialize trading environment.
        
        Args:
            data: Feature matrix of shape (n_samples, n_features)
            returns: Returns array of shape (n_samples,)
            strategies: Dict of strategy name -> strategy instance
            initial_capital: Starting capital
            max_position_pct: Maximum position size as % of capital
            transaction_cost: Transaction cost as % of trade value
            max_steps: Maximum steps per episode
        """
        self.data = np.array(data, dtype=np.float32)
        self.returns = returns if returns is not None else np.zeros(len(data))
        self.strategies = strategies or {}
        self.initial_capital = initial_capital
        self.max_position_pct = max_position_pct
        self.transaction_cost = transaction_cost
        self.max_steps = max_steps or len(data)
        
        # Define spaces
        obs_dim = self.FEATURE_DIM + self.POSITION_DIM
        self.observation_space = spaces.Box(
            low=-np.inf,
            high=np.inf,
            shape=(obs_dim,),
            dtype=np.float32
        )
        self.action_space = spaces.Discrete(self.NUM_STRATEGIES)
        
        # Initialize state
        self.reset()
    
    def reset(self, seed: int = None) -> Tuple[np.ndarray, Dict]:
        """
        Reset environment to initial state.
        
        Returns:
            observation: Initial observation
            info: Additional info dict
        """
        if seed is not None:
            np.random.seed(seed)
        
        self.current_step = 0
        self.capital = self.initial_capital
        self.position = Position()
        self.episode_pnl = 0.0
        self.episode_trades = 0
        self.max_drawdown = 0.0
        self.peak_capital = self.initial_capital
        
        # Trade history for this episode
        self.trade_history: List[TradeResult] = []
        
        return self._get_observation(), {}
    
    def step(self, action: int) -> Tuple[np.ndarray, float, bool, bool, Dict]:
        """
        Execute action and return new state.
        
        Args:
            action: Strategy to activate (0=hold, 1-13=strategy)
        
        Returns:
            observation: New state
            reward: Risk-adjusted reward
            terminated: Episode ended naturally
            truncated: Episode ended early
            info: Additional info
        """
        reward = 0.0
        info = {'trade': None, 'action': action}
        
        # Get current market state
        features = self._get_features()
        current_return = self.returns[self.current_step] if self.current_step < len(self.returns) else 0
        
        if action == 0:
            # Hold / No trade
            if self.position.is_open:
                # Update unrealized P&L
                self.position.unrealized_pnl += current_return * self.capital * self.max_position_pct
                reward = self._calculate_holding_reward(current_return)
        else:
            # Execute strategy
            if not self.position.is_open:
                # Open new position
                trade_result = self._execute_strategy(action, features, current_return)
                reward = self._calculate_reward(trade_result)
                info['trade'] = trade_result
                self.trade_history.append(trade_result)
                self.episode_trades += 1
        
        # Update capital and drawdown tracking
        self._update_capital_tracking()
        
        # Move to next step
        self.current_step += 1
        
        # Check if episode is done
        terminated = self.current_step >= min(len(self.data), self.max_steps)
        truncated = self.capital <= 0 or self.max_drawdown > 0.2  # Stop if capital depleted or 20% DD
        
        return self._get_observation(), reward, terminated, truncated, info
    
    def _get_observation(self) -> np.ndarray:
        """Get current observation (features + position info)"""
        features = self._get_features()
        
        # Position info
        position_info = np.array([
            float(self.position.is_open),
            self.position.unrealized_pnl / self.initial_capital if self.position.is_open else 0,
            self.capital / self.initial_capital,
            self.max_drawdown,
            self.episode_trades / 100.0,  # Normalized trade count
        ], dtype=np.float32)
        
        # Combine
        obs = np.concatenate([features, position_info])
        
        # Handle NaN/Inf
        obs = np.nan_to_num(obs, nan=0.0, posinf=1e6, neginf=-1e6)
        
        return obs
    
    def _get_features(self) -> np.ndarray:
        """Get market features for current step"""
        if self.current_step >= len(self.data):
            return np.zeros(self.FEATURE_DIM, dtype=np.float32)
        
        features = self.data[self.current_step]
        
        # Pad or truncate to FEATURE_DIM
        if len(features) < self.FEATURE_DIM:
            features = np.pad(features, (0, self.FEATURE_DIM - len(features)))
        elif len(features) > self.FEATURE_DIM:
            features = features[:self.FEATURE_DIM]
        
        return features.astype(np.float32)
    
    def _execute_strategy(
        self,
        action: int,
        features: np.ndarray,
        current_return: float
    ) -> TradeResult:
        """
        Simulate executing a strategy.
        
        Args:
            action: Strategy index
            features: Current market features
            current_return: Current period return
        
        Returns:
            TradeResult with P&L and metrics
        """
        strategy_name = STRATEGY_REGISTRY.get(action, 'Unknown')
        
        # Simulate trade based on features and strategy
        # In production, this would call actual strategy logic
        
        # Base P&L from market return
        position_size = self.capital * self.max_position_pct
        
        # Strategy-specific multiplier (simplified)
        multipliers = {
            1: 2.0,   # BullCallSpread - leveraged bullish
            2: 2.0,   # BearPutSpread - leveraged bearish
            3: 0.5,   # IronCondor - premium selling, capped
            4: 0.5,   # IronButterfly - premium selling
            5: 3.0,   # LongStraddle - volatility play
            6: 1.5,   # VIXSpikeReversion
            7: 0.3,   # ShortStrangle - premium, risky
            8: 0.4,   # EODTheta - time decay
            9: 0.8,   # JadeLizard
            10: 1.2,  # RatioSpread
            11: 2.5,  # MomentumBreakout
            12: 0.6,  # RangeTrading
            13: 0.5,  # ExpiryDay
        }
        
        multiplier = multipliers.get(action, 1.0)
        
        # Directional bias based on strategy
        bullish_strategies = {1, 9, 10, 11}
        bearish_strategies = {2}
        neutral_strategies = {3, 4, 5, 6, 7, 8, 12, 13}
        
        if action in bullish_strategies:
            base_pnl = current_return * position_size * multiplier
        elif action in bearish_strategies:
            base_pnl = -current_return * position_size * multiplier
        else:
            # Neutral strategies profit from low volatility
            volatility = abs(current_return)
            base_pnl = (0.01 - volatility) * position_size * multiplier
        
        # Add noise for realism
        noise = np.random.randn() * position_size * 0.005
        gross_pnl = base_pnl + noise
        
        # Transaction costs
        costs = position_size * self.transaction_cost * 2  # Entry + exit
        
        # Net P&L
        pnl = gross_pnl - costs
        
        # Calculate drawdown for this trade
        if pnl < 0:
            drawdown = abs(pnl) / self.capital
        else:
            drawdown = 0.0
        
        # Update capital
        self.capital += pnl
        self.episode_pnl += pnl
        
        # Determine if risk rules were respected
        risk_respected = abs(pnl) < position_size * 0.5  # Max 50% of position loss
        
        return TradeResult(
            strategy=strategy_name,
            pnl=pnl,
            gross_pnl=gross_pnl,
            costs=costs,
            drawdown=drawdown,
            hold_time=5,  # Simplified
            risk_respected=risk_respected,
            entry_reason=f"Action {action} selected",
            exit_reason="Trade completed"
        )
    
    def _calculate_reward(self, trade_result: TradeResult) -> float:
        """
        Calculate risk-adjusted reward for a trade.
        
        Reward structure:
        - Base: P&L normalized by position size
        - Penalty: Large drawdowns
        - Bonus: Risk management respected
        """
        # Normalize P&L
        pnl_reward = trade_result.pnl / (self.initial_capital * self.max_position_pct)
        
        # Drawdown penalty (exponential for large drawdowns)
        dd_penalty = 0.0
        if trade_result.drawdown > 0.02:  # > 2% drawdown
            dd_penalty = (trade_result.drawdown - 0.02) * 10
        
        # Risk management bonus
        risk_bonus = 0.5 if trade_result.risk_respected else -1.0
        
        # Win/loss asymmetry (losses hurt more)
        if pnl_reward < 0:
            pnl_reward *= 1.5  # Losses are 1.5x worse
        
        total_reward = pnl_reward - dd_penalty + risk_bonus
        
        # Clip to reasonable range
        return np.clip(total_reward, -10.0, 10.0)
    
    def _calculate_holding_reward(self, current_return: float) -> float:
        """Reward for holding existing position"""
        if not self.position.is_open:
            return 0.0
        
        # Small positive reward for profitable hold
        if self.position.unrealized_pnl > 0:
            return 0.1
        
        # Small negative for losing hold
        return -0.05
    
    def _update_capital_tracking(self):
        """Update peak capital and drawdown"""
        if self.capital > self.peak_capital:
            self.peak_capital = self.capital
        
        current_dd = (self.peak_capital - self.capital) / self.peak_capital
        self.max_drawdown = max(self.max_drawdown, current_dd)
    
    def render(self, mode: str = 'human'):
        """Render environment state"""
        print(f"Step: {self.current_step}")
        print(f"Capital: ${self.capital:,.2f}")
        print(f"Episode P&L: ${self.episode_pnl:,.2f}")
        print(f"Trades: {self.episode_trades}")
        print(f"Max DD: {self.max_drawdown:.2%}")


class RLStrategySelector:
    """
    Use trained RL agent to select strategies for live trading.
    
    Wraps the PPO model and handles:
    - Feature preprocessing
    - Action interpretation
    - Confidence filtering
    """
    
    def __init__(
        self,
        model_path: str = None,
        model = None,
        confidence_threshold: float = 0.6
    ):
        """
        Initialize strategy selector.
        
        Args:
            model_path: Path to saved PPO model
            model: Pre-loaded model (alternative to path)
            confidence_threshold: Minimum action probability to trade
        """
        self.model = model
        self.model_path = model_path
        self.confidence_threshold = confidence_threshold
        
        # Load model if path provided
        if model_path and model is None:
            self._load_model(model_path)
        
        # Track selection history
        self.selection_history: List[Dict] = []
    
    def _load_model(self, path: str):
        """Load trained PPO model"""
        try:
            from stable_baselines3 import PPO
            self.model = PPO.load(path)
            print(f"Loaded RL model from {path}")
        except ImportError:
            warnings.warn("stable_baselines3 not installed. Model loading disabled.")
            self.model = None
        except Exception as e:
            warnings.warn(f"Failed to load model: {e}")
            self.model = None
    
    def select_strategy(
        self,
        features: np.ndarray,
        position_open: bool = False,
        current_capital_ratio: float = 1.0
    ) -> Optional[str]:
        """
        Use RL agent to select best strategy.
        
        Args:
            features: Market features array
            position_open: Whether we have an open position
            current_capital_ratio: Current capital / initial capital
        
        Returns:
            Strategy name or None for no trade
        """
        if self.model is None:
            # Fallback to rule-based selection
            return self._rule_based_selection(features)
        
        # Prepare observation
        obs = self._prepare_observation(
            features, position_open, current_capital_ratio
        )
        
        # Get action from model
        action, _states = self.model.predict(obs, deterministic=True)
        
        # Get action probabilities for confidence check
        try:
            action_probs = self.model.policy.get_distribution(
                self.model.policy.obs_to_tensor(obs.reshape(1, -1))[0]
            ).distribution.probs.detach().numpy()[0]
            
            confidence = action_probs[action]
        except:
            confidence = 1.0  # Assume confident if can't get probs
        
        # Log selection
        self.selection_history.append({
            'timestamp': datetime.now(),
            'action': int(action),
            'confidence': float(confidence),
            'features_mean': float(features.mean()),
        })
        
        # Check confidence threshold
        if confidence < self.confidence_threshold:
            return None
        
        # Return strategy name
        if action == 0:
            return None
        
        return STRATEGY_REGISTRY.get(action, None)
    
    def _prepare_observation(
        self,
        features: np.ndarray,
        position_open: bool,
        current_capital_ratio: float
    ) -> np.ndarray:
        """Prepare observation for model"""
        # Ensure features are correct length
        if len(features) < TradingEnv.FEATURE_DIM:
            features = np.pad(features, (0, TradingEnv.FEATURE_DIM - len(features)))
        elif len(features) > TradingEnv.FEATURE_DIM:
            features = features[:TradingEnv.FEATURE_DIM]
        
        # Add position info
        position_info = np.array([
            float(position_open),
            0.0,  # Unrealized P&L (unknown)
            current_capital_ratio,
            0.0,  # Max drawdown (unknown)
            0.0,  # Trade count
        ])
        
        obs = np.concatenate([features, position_info]).astype(np.float32)
        obs = np.nan_to_num(obs, nan=0.0, posinf=1e6, neginf=-1e6)
        
        return obs
    
    def _rule_based_selection(self, features: np.ndarray) -> Optional[str]:
        """
        Fallback rule-based strategy selection.
        
        Used when RL model is not available.
        """
        if len(features) < 10:
            strategy = None
        else:
            # Simple rules based on momentum and volatility
            momentum = features[0] if len(features) > 0 else 0
            volatility = features[5] if len(features) > 5 else 0
            
            if momentum > 0.5:
                strategy = 'BullCallSpread'
            elif momentum < -0.5:
                strategy = 'BearPutSpread'
            elif volatility < 0.2:
                strategy = 'IronCondor'
            elif volatility > 0.5:
                strategy = 'LongStraddle'
            else:
                strategy = None
        
        # Track selection even for rule-based
        self.selection_history.append({
            'timestamp': datetime.now(),
            'action': list(STRATEGY_REGISTRY.values()).index(strategy) if strategy in STRATEGY_REGISTRY.values() else 0,
            'confidence': 1.0,  # Rule-based is deterministic
            'features_mean': float(features.mean()) if len(features) > 0 else 0,
            'method': 'rule_based',
        })
        
        return strategy
    
    def get_selection_stats(self) -> Dict:
        """Get statistics on strategy selections"""
        if not self.selection_history:
            return {}
        
        actions = [s['action'] for s in self.selection_history]
        confidences = [s['confidence'] for s in self.selection_history]
        
        # Count by strategy
        action_counts = {}
        for a in actions:
            strategy = STRATEGY_REGISTRY.get(a, 'Unknown')
            action_counts[strategy] = action_counts.get(strategy, 0) + 1
        
        return {
            'total_selections': len(self.selection_history),
            'avg_confidence': np.mean(confidences),
            'strategy_counts': action_counts,
            'no_trade_pct': action_counts.get('NO_TRADE', 0) / len(actions),
        }


def create_trading_env(
    data: np.ndarray,
    returns: np.ndarray = None,
    **kwargs
) -> TradingEnv:
    """
    Factory function to create trading environment.
    
    Args:
        data: Feature matrix
        returns: Returns array
        **kwargs: Additional env parameters
    
    Returns:
        TradingEnv instance
    """
    return TradingEnv(data=data, returns=returns, **kwargs)

