"""
MFT Trading System - Tests for RL Strategy Selector
====================================================

Tests for:
- TradingEnv environment
- RLStrategySelector
- Reward calculations
- Episode management
"""

import pytest
import sys
import os
import numpy as np

# Add project paths
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..')))

from ml.models.strategy_rl import (
    TradingEnv, RLStrategySelector, TradeResult, Position,
    STRATEGY_REGISTRY, create_trading_env
)


# ============================================================================
# TRADING ENVIRONMENT TESTS
# ============================================================================

class TestTradingEnv:
    """Test the custom trading environment"""
    
    @pytest.fixture
    def sample_data(self):
        """Generate sample feature data"""
        n_samples = 1000
        features = np.random.randn(n_samples, 80).astype(np.float32)
        returns = np.random.randn(n_samples).astype(np.float32) * 0.01
        return features, returns
    
    @pytest.fixture
    def env(self, sample_data):
        """Create environment with sample data"""
        features, returns = sample_data
        return TradingEnv(data=features, returns=returns)
    
    def test_init(self, env):
        """Environment should initialize correctly"""
        assert env.current_step == 0
        assert env.capital == 100000.0
        assert env.episode_trades == 0
        assert not env.position.is_open
    
    def test_observation_space_shape(self, env):
        """Observation space should have correct shape"""
        expected_dim = TradingEnv.FEATURE_DIM + TradingEnv.POSITION_DIM
        assert env.observation_space['shape'] == (expected_dim,)
    
    def test_action_space_size(self, env):
        """Action space should have 14 actions (0=hold + 13 strategies)"""
        assert env.action_space['n'] == 14
    
    def test_reset_returns_observation(self, env):
        """Reset should return observation and info dict"""
        obs, info = env.reset()
        
        assert isinstance(obs, np.ndarray)
        assert len(obs) == TradingEnv.FEATURE_DIM + TradingEnv.POSITION_DIM
        assert isinstance(info, dict)
    
    def test_reset_clears_state(self, env):
        """Reset should clear episode state"""
        # Run some steps
        for _ in range(10):
            env.step(1)
        
        # Reset
        env.reset()
        
        assert env.current_step == 0
        assert env.capital == 100000.0
        assert env.episode_trades == 0
        assert env.episode_pnl == 0.0
    
    def test_step_returns_correct_tuple(self, env):
        """Step should return (obs, reward, terminated, truncated, info)"""
        env.reset()
        result = env.step(0)
        
        assert len(result) == 5
        obs, reward, terminated, truncated, info = result
        
        assert isinstance(obs, np.ndarray)
        assert isinstance(reward, (int, float))
        assert isinstance(terminated, bool)
        assert isinstance(truncated, bool)
        assert isinstance(info, dict)
    
    def test_step_increments_counter(self, env):
        """Step should increment current_step"""
        env.reset()
        initial_step = env.current_step
        
        env.step(0)
        
        assert env.current_step == initial_step + 1
    
    def test_hold_action_no_trade(self, env):
        """Action 0 should not execute a trade"""
        env.reset()
        
        env.step(0)  # Hold
        
        assert env.episode_trades == 0
    
    def test_strategy_action_executes_trade(self, env):
        """Non-zero action should execute trade"""
        env.reset()
        
        _, _, _, _, info = env.step(1)  # BullCallSpread
        
        assert env.episode_trades == 1
        assert info['trade'] is not None
    
    def test_episode_terminates_at_end(self, sample_data):
        """Episode should terminate when data exhausted"""
        features, returns = sample_data
        env = TradingEnv(data=features[:100], returns=returns[:100])
        env.reset()
        
        # Step until done
        done = False
        steps = 0
        while not done and steps < 200:
            _, _, terminated, truncated, _ = env.step(0)
            done = terminated or truncated
            steps += 1
        
        assert done
        assert env.current_step >= 100
    
    def test_episode_truncates_on_capital_loss(self, sample_data):
        """Episode should truncate if capital goes to 0"""
        features, returns = sample_data
        env = TradingEnv(data=features, returns=returns, initial_capital=100)
        env.reset()
        env.capital = 0  # Simulate capital loss
        
        _, _, terminated, truncated, _ = env.step(0)
        
        assert truncated
    
    def test_observation_no_nan(self, env):
        """Observations should not contain NaN"""
        env.reset()
        
        for _ in range(10):
            obs, _, _, _, _ = env.step(np.random.randint(0, 14))
            assert not np.any(np.isnan(obs)), "Observation contains NaN"


class TestTradingEnvRewards:
    """Test reward calculations"""
    
    @pytest.fixture
    def env(self):
        features = np.random.randn(100, 80).astype(np.float32)
        returns = np.random.randn(100).astype(np.float32) * 0.01
        return TradingEnv(data=features, returns=returns)
    
    def test_positive_pnl_gives_positive_reward(self, env):
        """Profitable trade should give positive reward"""
        trade = TradeResult(
            strategy='BullCallSpread',
            pnl=100.0,
            gross_pnl=120.0,
            costs=20.0,
            drawdown=0.0,
            hold_time=5,
            risk_respected=True
        )
        
        reward = env._calculate_reward(trade)
        
        assert reward > 0
    
    def test_negative_pnl_gives_negative_reward(self, env):
        """Losing trade should give negative reward"""
        trade = TradeResult(
            strategy='BullCallSpread',
            pnl=-500.0,  # Large loss to overcome risk bonus
            gross_pnl=-480.0,
            costs=20.0,
            drawdown=0.05,  # High drawdown
            hold_time=5,
            risk_respected=False  # Also penalize for not respecting risk
        )
        
        reward = env._calculate_reward(trade)
        
        assert reward < 0
    
    def test_high_drawdown_penalty(self, env):
        """Large drawdowns should be penalized"""
        trade_low_dd = TradeResult(
            strategy='Test', pnl=100, gross_pnl=120, costs=20,
            drawdown=0.01, hold_time=5, risk_respected=True
        )
        
        trade_high_dd = TradeResult(
            strategy='Test', pnl=100, gross_pnl=120, costs=20,
            drawdown=0.05, hold_time=5, risk_respected=True
        )
        
        reward_low = env._calculate_reward(trade_low_dd)
        reward_high = env._calculate_reward(trade_high_dd)
        
        # High drawdown should get lower reward despite same P&L
        assert reward_low > reward_high
    
    def test_risk_bonus_for_respecting_limits(self, env):
        """Respecting risk limits should give bonus"""
        trade_respected = TradeResult(
            strategy='Test', pnl=0, gross_pnl=20, costs=20,
            drawdown=0.01, hold_time=5, risk_respected=True
        )
        
        trade_not_respected = TradeResult(
            strategy='Test', pnl=0, gross_pnl=20, costs=20,
            drawdown=0.01, hold_time=5, risk_respected=False
        )
        
        reward_respected = env._calculate_reward(trade_respected)
        reward_not = env._calculate_reward(trade_not_respected)
        
        assert reward_respected > reward_not
    
    def test_reward_is_bounded(self, env):
        """Rewards should be clipped to reasonable range"""
        # Extreme positive
        trade = TradeResult(
            strategy='Test', pnl=1000000, gross_pnl=1000020, costs=20,
            drawdown=0, hold_time=5, risk_respected=True
        )
        reward = env._calculate_reward(trade)
        assert -10 <= reward <= 10


# ============================================================================
# RL STRATEGY SELECTOR TESTS
# ============================================================================

class TestRLStrategySelector:
    """Test the RL-based strategy selector"""
    
    @pytest.fixture
    def selector(self):
        """Create selector without model (uses rule-based fallback)"""
        return RLStrategySelector(model=None)
    
    def test_init_without_model(self, selector):
        """Should initialize without model"""
        assert selector.model is None
        assert selector.confidence_threshold == 0.6
    
    def test_select_strategy_fallback(self, selector):
        """Should use rule-based selection when no model"""
        # High positive momentum -> BullCallSpread
        features = np.zeros(80)
        features[0] = 1.0  # High momentum
        
        strategy = selector.select_strategy(features)
        
        assert strategy in ['BullCallSpread', None]
    
    def test_select_strategy_bearish(self, selector):
        """Bearish momentum should select BearPutSpread"""
        features = np.zeros(80)
        features[0] = -1.0  # Negative momentum
        
        strategy = selector.select_strategy(features)
        
        assert strategy in ['BearPutSpread', None]
    
    def test_select_strategy_low_vol(self, selector):
        """Low volatility should select IronCondor"""
        features = np.zeros(80)
        features[0] = 0.0   # No momentum
        features[5] = 0.1   # Low volatility
        
        strategy = selector.select_strategy(features)
        
        assert strategy in ['IronCondor', None]
    
    def test_selection_history_tracking(self, selector):
        """Should track selection history"""
        features = np.random.randn(80)
        
        selector.select_strategy(features)
        selector.select_strategy(features)
        
        assert len(selector.selection_history) == 2
    
    def test_get_selection_stats(self, selector):
        """Should calculate selection statistics"""
        for _ in range(10):
            features = np.random.randn(80)
            selector.select_strategy(features)
        
        stats = selector.get_selection_stats()
        
        assert 'total_selections' in stats
        assert 'strategy_counts' in stats
        assert stats['total_selections'] == 10
    
    def test_prepare_observation_padding(self, selector):
        """Should pad short feature vectors"""
        short_features = np.random.randn(50)  # Less than 80
        
        obs = selector._prepare_observation(short_features, False, 1.0)
        
        assert len(obs) == TradingEnv.FEATURE_DIM + TradingEnv.POSITION_DIM
    
    def test_prepare_observation_truncation(self, selector):
        """Should truncate long feature vectors"""
        long_features = np.random.randn(100)  # More than 80
        
        obs = selector._prepare_observation(long_features, False, 1.0)
        
        assert len(obs) == TradingEnv.FEATURE_DIM + TradingEnv.POSITION_DIM


# ============================================================================
# STRATEGY REGISTRY TESTS
# ============================================================================

class TestStrategyRegistry:
    """Test strategy registry"""
    
    def test_registry_has_all_strategies(self):
        """Registry should contain all 14 actions"""
        assert len(STRATEGY_REGISTRY) == 14
    
    def test_action_0_is_no_trade(self):
        """Action 0 should be NO_TRADE"""
        assert STRATEGY_REGISTRY[0] == 'NO_TRADE'
    
    def test_all_strategy_names_unique(self):
        """All strategy names should be unique"""
        names = list(STRATEGY_REGISTRY.values())
        assert len(names) == len(set(names))
    
    def test_known_strategies_present(self):
        """Known strategies should be in registry"""
        strategies = list(STRATEGY_REGISTRY.values())
        
        assert 'BullCallSpread' in strategies
        assert 'BearPutSpread' in strategies
        assert 'IronCondor' in strategies
        assert 'LongStraddle' in strategies


# ============================================================================
# DATA CLASSES TESTS
# ============================================================================

class TestTradeResult:
    """Test TradeResult dataclass"""
    
    def test_create_trade_result(self):
        """Should create TradeResult with all fields"""
        trade = TradeResult(
            strategy='Test',
            pnl=100.0,
            gross_pnl=120.0,
            costs=20.0,
            drawdown=0.01,
            hold_time=5,
            risk_respected=True
        )
        
        assert trade.strategy == 'Test'
        assert trade.pnl == 100.0
        assert trade.costs == 20.0
    
    def test_trade_result_optional_fields(self):
        """Optional fields should have defaults"""
        trade = TradeResult(
            strategy='Test',
            pnl=100.0,
            gross_pnl=120.0,
            costs=20.0,
            drawdown=0.01,
            hold_time=5,
            risk_respected=True
        )
        
        assert trade.entry_reason == ""
        assert trade.exit_reason == ""


class TestPosition:
    """Test Position dataclass"""
    
    def test_create_position(self):
        """Should create Position with defaults"""
        pos = Position()
        
        assert pos.is_open == False
        assert pos.strategy == ""
        assert pos.entry_price == 0.0
        assert pos.unrealized_pnl == 0.0


# ============================================================================
# FACTORY FUNCTION TESTS
# ============================================================================

class TestCreateTradingEnv:
    """Test factory function"""
    
    def test_create_basic_env(self):
        """Should create environment with data"""
        data = np.random.randn(100, 80)
        
        env = create_trading_env(data)
        
        assert isinstance(env, TradingEnv)
        assert len(env.data) == 100
    
    def test_create_env_with_returns(self):
        """Should create environment with returns"""
        data = np.random.randn(100, 80)
        returns = np.random.randn(100) * 0.01
        
        env = create_trading_env(data, returns=returns)
        
        assert len(env.returns) == 100
    
    def test_create_env_with_kwargs(self):
        """Should pass kwargs to environment"""
        data = np.random.randn(100, 80)
        
        env = create_trading_env(
            data,
            initial_capital=50000,
            max_position_pct=0.01
        )
        
        assert env.initial_capital == 50000
        assert env.max_position_pct == 0.01


# ============================================================================
# INTEGRATION TESTS
# ============================================================================

class TestRLIntegration:
    """Integration tests for RL system"""
    
    def test_full_episode_run(self):
        """Should run complete episode without errors"""
        data = np.random.randn(100, 80).astype(np.float32)
        returns = np.random.randn(100).astype(np.float32) * 0.01
        
        env = TradingEnv(data=data, returns=returns)
        obs, _ = env.reset()
        
        done = False
        total_reward = 0
        steps = 0
        
        while not done and steps < 200:
            action = np.random.randint(0, 14)
            obs, reward, terminated, truncated, _ = env.step(action)
            done = terminated or truncated
            total_reward += reward
            steps += 1
        
        assert steps > 0
        assert isinstance(total_reward, (int, float, np.floating))
    
    def test_selector_with_env_observations(self):
        """Selector should work with env observations"""
        data = np.random.randn(100, 80).astype(np.float32)
        returns = np.random.randn(100).astype(np.float32) * 0.01
        
        env = TradingEnv(data=data, returns=returns)
        selector = RLStrategySelector(model=None)
        
        obs, _ = env.reset()
        
        # Use observation features (first 80) for selection
        strategy = selector.select_strategy(obs[:80])
        
        # Should return valid strategy or None
        assert strategy is None or strategy in STRATEGY_REGISTRY.values()


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

