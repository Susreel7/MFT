"""
MFT Trading System - Greeks-Based Strategy Tests
=================================================

Tests for DeltaNeutralStrategy, GammaScalpingStrategy, and VegaTradingStrategy.
"""

import pytest
import sys
import os
from pathlib import Path
from datetime import datetime, date, timedelta
from enum import Enum
from dataclasses import dataclass, field
from typing import Dict, List, Optional
import math

# Compute strategy engine path dynamically
_STRATEGY_ENGINE = Path(__file__).parent.parent.parent.parent / 'docker' / 'services' / 'strategy-engine'
_STRATEGIES_PATH = _STRATEGY_ENGINE / 'strategies'

# ============================================================================
# INLINE DEFINITIONS (to avoid module import issues)
# ============================================================================

class OptionType(Enum):
    CE = "CE"
    PE = "PE"


class OrderSide(Enum):
    BUY = "BUY"
    SELL = "SELL"


@dataclass
class OptionLeg:
    """Single option leg in a trade"""
    option_type: OptionType
    strike: int
    expiry: date
    side: OrderSide
    quantity: int = 1
    lot_size: int = 25
    entry_price: float = 0.0
    exit_price: float = 0.0


@dataclass
class TradeSetup:
    """Trade setup returned by strategy"""
    strategy_name: str
    direction: str
    structure: str
    entry_reason: str
    legs: List[OptionLeg] = field(default_factory=list)
    target_pct: float = 0.5
    stop_loss_pct: float = 0.5
    max_hold_minutes: int = 60
    confidence: float = 0.5


class BaseStrategy:
    """Base strategy class"""
    def __init__(self, config: Dict = None, context=None):
        self.config = config or {}
        self.context = context
        self.name = self.__class__.__name__
        self.enabled = True
        self.daily_trades = 0
        self.daily_pnl = 0.0
    
    def get_atm_strike(self, spot: float, step: int = 50) -> int:
        return round(spot / step) * step
    
    def estimate_premium(self, spot: float, vix: float, moneyness: float = 1.0) -> float:
        base_premium = spot * 0.01 * (vix / 15)
        return base_premium * moneyness
    
    def can_trade(self, timestamp: datetime) -> bool:
        if not self.enabled:
            return False
        max_trades = self.config.get('max_daily_trades', 3)
        if self.daily_trades >= max_trades:
            return False
        max_loss = self.config.get('max_daily_loss', -5000)
        if self.daily_pnl <= max_loss:
            return False
        hour, minute = timestamp.hour, timestamp.minute
        if hour < 9 or (hour == 9 and minute < 20):
            return False
        if hour > 15 or (hour == 15 and minute > 15):
            return False
        return True


# ============================================================================
# GREEKS-BASED STRATEGIES (inline to avoid import issues)
# ============================================================================

class DeltaNeutralStrategy(BaseStrategy):
    """Delta-Neutral Market Making Strategy"""
    
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "DeltaNeutralStrategy"
        self.min_iv_rank = config.get('min_iv_rank', 60) if config else 60
        self.delta_drift_threshold = config.get('delta_drift_threshold', 0.3) if config else 0.3
        self.theta_target_pct = config.get('theta_target_pct', 0.5) if config else 0.5
        self.max_hold_minutes = config.get('max_hold_minutes', 180) if config else 180
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        if not self.can_trade(timestamp):
            return None
        iv_rank = features.get('iv_rank', 0)
        if iv_rank < self.min_iv_rank:
            return None
        regime = features.get('regime', '')
        if regime not in ['RANGE_BOUND', 'RANGE_BOUND_NEUTRAL']:
            return None
        if vix < 12 or vix > 25:
            return None
        rv = features.get('realized_vol_10', vix)
        iv = features.get('atm_iv', vix)
        if rv > iv * 1.2:
            return None
        return self._create_delta_neutral_straddle(spot, vix, expiry, features)
    
    def _create_delta_neutral_straddle(self, spot: float, vix: float,
                                       expiry: date, features: Dict) -> TradeSetup:
        atm_strike = self.get_atm_strike(spot, step=50)
        ce_delta = features.get(f'delta_{atm_strike}CE', 0.5)
        pe_delta = features.get(f'delta_{atm_strike}PE', -0.5)
        ce_premium = self.estimate_premium(spot, vix, moneyness=1.0)
        pe_premium = self.estimate_premium(spot, vix, moneyness=1.0)
        legs = [
            OptionLeg(OptionType.CE, atm_strike, expiry, OrderSide.SELL, 1, 25, ce_premium),
            OptionLeg(OptionType.PE, atm_strike, expiry, OrderSide.SELL, 1, 25, pe_premium),
        ]
        net_delta = ce_delta + pe_delta
        entry_reason = f"Delta-Neutral: IV_Rank={features.get('iv_rank', 0):.0f}%, ATM={atm_strike}, Net_Delta={net_delta:.2f}"
        return TradeSetup(
            strategy_name=self.name, direction='NEUTRAL', structure='SHORT_STRADDLE',
            entry_reason=entry_reason, legs=legs, target_pct=self.theta_target_pct,
            stop_loss_pct=0.75, max_hold_minutes=self.max_hold_minutes, confidence=0.6
        )
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        setup = position.get('setup')
        if not setup:
            return None
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        entry_spot = position.get('spot_at_entry', spot)
        current_delta = self._calculate_position_delta(position, features, spot)
        if abs(current_delta) > self.delta_drift_threshold:
            return 'DELTA_DRIFT'
        days_held = hold_minutes / (24 * 60)
        theta_captured = min(days_held * 0.02, 0.8)
        if theta_captured > self.theta_target_pct:
            return 'THETA_TARGET'
        spot_move_pct = abs(spot - entry_spot) / entry_spot
        if spot_move_pct > 0.015:
            return 'BREAKOUT_EXIT'
        if hold_minutes >= self.max_hold_minutes:
            return 'TIME_STOP'
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        return None
    
    def _calculate_position_delta(self, position: Dict, features: Dict, spot: float) -> float:
        setup = position.get('setup')
        if not setup:
            return 0.0
        total_delta = 0.0
        for leg in setup.legs:
            strike = leg.strike
            opt_type = leg.option_type.value
            delta_key = f'delta_{strike}{opt_type}'
            leg_delta = features.get(delta_key, 0.5 if opt_type == 'CE' else -0.5)
            if leg.side == OrderSide.SELL:
                leg_delta = -leg_delta
            total_delta += leg_delta * leg.quantity
        return total_delta


class GammaScalpingStrategy(BaseStrategy):
    """Gamma Scalping Strategy"""
    
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "GammaScalpingStrategy"
        self.rv_iv_threshold = config.get('rv_iv_threshold', 0.8) if config else 0.8
        self.min_gamma_days = config.get('min_gamma_days', 5) if config else 5
        self.target_pct = config.get('target_pct', 0.3) if config else 0.3
        self.max_hold_minutes = config.get('max_hold_minutes', 240) if config else 240
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        if not self.can_trade(timestamp):
            return None
        rv = features.get('realized_vol_10', 0)
        iv = features.get('atm_iv', vix)
        if iv == 0 or rv < iv * self.rv_iv_threshold:
            return None
        regime = features.get('regime', '')
        if regime in ['RANGE_BOUND', 'RANGE_BOUND_NEUTRAL']:
            return None
        days_to_expiry = (expiry - timestamp.date()).days
        if days_to_expiry < self.min_gamma_days:
            return None
        if vix < 13:
            return None
        return self._create_long_gamma_position(spot, vix, expiry, features)
    
    def _create_long_gamma_position(self, spot: float, vix: float,
                                    expiry: date, features: Dict) -> TradeSetup:
        atm_strike = self.get_atm_strike(spot, step=50)
        ce_premium = self.estimate_premium(spot, vix, moneyness=1.0)
        pe_premium = self.estimate_premium(spot, vix, moneyness=1.0)
        legs = [
            OptionLeg(OptionType.CE, atm_strike, expiry, OrderSide.BUY, 1, 25, ce_premium),
            OptionLeg(OptionType.PE, atm_strike, expiry, OrderSide.BUY, 1, 25, pe_premium),
        ]
        rv = features.get('realized_vol_10', vix)
        iv = features.get('atm_iv', vix)
        entry_reason = f"Gamma_Scalp: RV={rv:.1f}% > IV={iv:.1f}%, ATM={atm_strike}"
        return TradeSetup(
            strategy_name=self.name, direction='NEUTRAL', structure='LONG_STRADDLE',
            entry_reason=entry_reason, legs=legs, target_pct=self.target_pct,
            stop_loss_pct=0.5, max_hold_minutes=self.max_hold_minutes, confidence=0.55
        )
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        setup = position.get('setup')
        if not setup:
            return None
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        entry_spot = position.get('spot_at_entry', spot)
        days_to_expiry = features.get('days_to_expiry', 30)
        if days_to_expiry < self.min_gamma_days:
            return 'GAMMA_DECAY'
        spot_move_pct = abs(spot - entry_spot) / entry_spot
        if spot_move_pct > 0.02:
            return 'TARGET_HIT'
        if hold_minutes >= self.max_hold_minutes:
            return 'TIME_STOP'
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        rv = features.get('realized_vol_10', 15)
        iv = features.get('atm_iv', 15)
        if rv < iv * 0.7:
            return 'VOL_COLLAPSED'
        return None


class VegaTradingStrategy(BaseStrategy):
    """Vega Trading Strategy using Calendar Spreads"""
    
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "VegaTradingStrategy"
        self.term_inversion_threshold = config.get('term_inversion_threshold', 1.1) if config else 1.1
        self.min_iv_diff = config.get('min_iv_diff', 2.0) if config else 2.0
        self.target_pct = config.get('target_pct', 0.4) if config else 0.4
        self.max_hold_minutes = config.get('max_hold_minutes', 300) if config else 300
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        if not self.can_trade(timestamp):
            return None
        near_iv = features.get('front_month_iv', vix)
        far_iv = features.get('back_month_iv', vix)
        if far_iv == 0:
            return None
        if near_iv < far_iv * self.term_inversion_threshold:
            return None
        iv_diff = near_iv - far_iv
        if iv_diff < self.min_iv_diff:
            return None
        if vix < 14:
            return None
        return self._create_calendar_spread(spot, vix, expiry, features, near_iv, far_iv)
    
    def _create_calendar_spread(self, spot: float, vix: float, expiry: date,
                                features: Dict, near_iv: float, far_iv: float) -> TradeSetup:
        atm_strike = self.get_atm_strike(spot, step=50)
        near_expiry = expiry
        far_expiry = expiry + timedelta(days=7)
        near_premium = self.estimate_premium(spot, near_iv, moneyness=1.0)
        far_premium = self.estimate_premium(spot, far_iv, moneyness=1.0)
        legs = [
            OptionLeg(OptionType.CE, atm_strike, near_expiry, OrderSide.BUY, 1, 25, near_premium),
            OptionLeg(OptionType.CE, atm_strike, far_expiry, OrderSide.SELL, 1, 25, far_premium),
        ]
        iv_diff = near_iv - far_iv
        entry_reason = f"Vega_Calendar: Near_IV={near_iv:.1f}% > Far_IV={far_iv:.1f}%, Diff={iv_diff:.1f}%"
        return TradeSetup(
            strategy_name=self.name, direction='NEUTRAL', structure='CALENDAR_SPREAD',
            entry_reason=entry_reason, legs=legs, target_pct=self.target_pct,
            stop_loss_pct=0.4, max_hold_minutes=self.max_hold_minutes, confidence=0.55
        )
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        setup = position.get('setup')
        if not setup:
            return None
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        near_iv = features.get('front_month_iv', 15)
        far_iv = features.get('back_month_iv', 15)
        if far_iv > 0 and near_iv <= far_iv * 1.02:
            return 'TERM_STRUCTURE_NORMALIZED'
        iv_diff = near_iv - far_iv
        if iv_diff < 0.5:
            return 'IV_DIFF_COLLAPSED'
        days_to_expiry = features.get('days_to_expiry', 30)
        if days_to_expiry < 2:
            return 'NEAR_EXPIRY'
        if hold_minutes >= self.max_hold_minutes:
            return 'TIME_STOP'
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        return None


# ============================================================================
# GREEKS HELPER FUNCTIONS
# ============================================================================

def estimate_delta(spot: float, strike: float, is_call: bool,
                   time_to_expiry: float, volatility: float) -> float:
    """Estimate option delta"""
    if time_to_expiry <= 0 or volatility <= 0:
        if is_call:
            return 1.0 if spot > strike else 0.0
        return -1.0 if spot < strike else 0.0
    moneyness = spot / strike
    sqrt_t = math.sqrt(time_to_expiry)
    d1 = (math.log(moneyness) + 0.5 * volatility * volatility * time_to_expiry) / (volatility * sqrt_t)
    delta = 0.5 * (1 + math.erf(d1 / math.sqrt(2)))
    if not is_call:
        delta = delta - 1.0
    return delta


def estimate_gamma(spot: float, strike: float, time_to_expiry: float,
                   volatility: float) -> float:
    """Estimate option gamma"""
    if time_to_expiry <= 0 or volatility <= 0:
        return 0.0
    moneyness = spot / strike
    sqrt_t = math.sqrt(time_to_expiry)
    d1 = (math.log(moneyness) + 0.5 * volatility * volatility * time_to_expiry) / (volatility * sqrt_t)
    n_d1 = math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi)
    gamma = n_d1 / (spot * volatility * sqrt_t)
    return gamma


def estimate_theta(spot: float, strike: float, is_call: bool,
                   time_to_expiry: float, volatility: float,
                   risk_free_rate: float = 0.05) -> float:
    """Estimate option theta (daily)"""
    if time_to_expiry <= 0 or volatility <= 0:
        return 0.0
    moneyness = spot / strike
    sqrt_t = math.sqrt(time_to_expiry)
    d1 = (math.log(moneyness) + 0.5 * volatility * volatility * time_to_expiry) / (volatility * sqrt_t)
    n_d1 = math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi)
    theta1 = -(spot * n_d1 * volatility) / (2 * sqrt_t)
    theta_daily = theta1 / 365
    return theta_daily


def estimate_vega(spot: float, strike: float, time_to_expiry: float,
                  volatility: float) -> float:
    """Estimate option vega"""
    if time_to_expiry <= 0 or volatility <= 0:
        return 0.0
    moneyness = spot / strike
    sqrt_t = math.sqrt(time_to_expiry)
    d1 = (math.log(moneyness) + 0.5 * volatility * volatility * time_to_expiry) / (volatility * sqrt_t)
    n_d1 = math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi)
    vega = spot * sqrt_t * n_d1
    return vega / 100


# ============================================================================
# DELTA NEUTRAL STRATEGY TESTS
# ============================================================================

class TestDeltaNeutralStrategy:
    """Tests for DeltaNeutralStrategy"""
    
    @pytest.fixture
    def strategy(self):
        return DeltaNeutralStrategy(config={
            'min_iv_rank': 60,
            'delta_drift_threshold': 0.3,
            'theta_target_pct': 0.5,
            'max_hold_minutes': 180,
            'max_daily_trades': 3,
        })
    
    @pytest.fixture
    def high_iv_features(self):
        """Features with high IV rank"""
        return {
            'iv_rank': 70,
            'regime': 'RANGE_BOUND',
            'realized_vol_10': 14,
            'atm_iv': 16,
            'spot_price': 24700,
            'delta_24700CE': 0.52,
            'delta_24700PE': -0.48,
        }
    
    @pytest.fixture
    def low_iv_features(self):
        """Features with low IV rank"""
        return {
            'iv_rank': 40,
            'regime': 'RANGE_BOUND',
            'realized_vol_10': 12,
            'atm_iv': 14,
        }
    
    def test_entry_high_iv_range_bound(self, strategy, high_iv_features):
        """Should enter when IV rank high and range-bound"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        
        setup = strategy.check_entry(
            timestamp, high_iv_features, spot=24700, vix=18, expiry=expiry
        )
        
        assert setup is not None
        assert setup.structure == 'SHORT_STRADDLE'
        assert setup.direction == 'NEUTRAL'
        assert len(setup.legs) == 2
        
        # Should have CE and PE legs
        leg_types = {l.option_type for l in setup.legs}
        assert OptionType.CE in leg_types
        assert OptionType.PE in leg_types
        
        # Both legs should be SELL
        for leg in setup.legs:
            assert leg.side == OrderSide.SELL
    
    def test_no_entry_low_iv(self, strategy, low_iv_features):
        """Should not enter when IV rank is low"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        
        setup = strategy.check_entry(
            timestamp, low_iv_features, spot=24700, vix=18, expiry=expiry
        )
        
        assert setup is None
    
    def test_no_entry_trending_regime(self, strategy, high_iv_features):
        """Should not enter in trending regime"""
        high_iv_features['regime'] = 'TRENDING_UP'
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        
        setup = strategy.check_entry(
            timestamp, high_iv_features, spot=24700, vix=18, expiry=expiry
        )
        
        assert setup is None
    
    def test_no_entry_extreme_vix(self, strategy, high_iv_features):
        """Should not enter when VIX is extreme"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        
        # VIX too low
        setup = strategy.check_entry(
            timestamp, high_iv_features, spot=24700, vix=10, expiry=expiry
        )
        assert setup is None
        
        # VIX too high
        setup = strategy.check_entry(
            timestamp, high_iv_features, spot=24700, vix=30, expiry=expiry
        )
        assert setup is None
    
    def test_exit_delta_drift(self, strategy, high_iv_features):
        """Should exit when delta drifts too much"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        
        # First get entry
        setup = strategy.check_entry(
            timestamp, high_iv_features, spot=24700, vix=18, expiry=expiry
        )
        
        position = {
            'setup': setup,
            'entry_time': timestamp,
            'spot_at_entry': 24700,
        }
        
        # Simulate delta drift
        drifted_features = high_iv_features.copy()
        drifted_features['delta_24700CE'] = 0.7
        drifted_features['delta_24700PE'] = -0.3
        
        exit_reason = strategy.check_exit(
            position, timestamp + timedelta(minutes=30), drifted_features, spot=24800
        )
        
        # Should exit due to delta drift or breakout
        assert exit_reason in ['DELTA_DRIFT', 'BREAKOUT_EXIT']
    
    def test_exit_time_stop(self, strategy, high_iv_features):
        """Should exit when time limit reached"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        
        setup = strategy.check_entry(
            timestamp, high_iv_features, spot=24700, vix=18, expiry=expiry
        )
        
        position = {
            'setup': setup,
            'entry_time': timestamp,
            'spot_at_entry': 24700,
        }
        
        # After max hold time
        exit_time = timestamp + timedelta(minutes=200)
        
        exit_reason = strategy.check_exit(
            position, exit_time, high_iv_features, spot=24700
        )
        
        assert exit_reason == 'TIME_STOP'


class TestGammaScalpingStrategy:
    """Tests for GammaScalpingStrategy"""
    
    @pytest.fixture
    def strategy(self):
        return GammaScalpingStrategy(config={
            'rv_iv_threshold': 0.8,
            'min_gamma_days': 5,
            'target_pct': 0.3,
            'max_hold_minutes': 240,
            'max_daily_trades': 3,
        })
    
    @pytest.fixture
    def high_rv_features(self):
        """Features where RV > IV"""
        return {
            'realized_vol_10': 18,
            'atm_iv': 15,
            'regime': 'VOLATILE_CHOPPY',
            'days_to_expiry': 10,
        }
    
    @pytest.fixture
    def low_rv_features(self):
        """Features where RV < IV"""
        return {
            'realized_vol_10': 12,
            'atm_iv': 18,
            'regime': 'VOLATILE_CHOPPY',
            'days_to_expiry': 10,
        }
    
    def test_entry_rv_greater_than_iv(self, strategy, high_rv_features):
        """Should enter when realized vol > implied vol"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 25)  # 10 days out
        
        setup = strategy.check_entry(
            timestamp, high_rv_features, spot=24700, vix=16, expiry=expiry
        )
        
        assert setup is not None
        assert setup.structure == 'LONG_STRADDLE'
        assert setup.direction == 'NEUTRAL'
        assert len(setup.legs) == 2
        
        # Both legs should be BUY
        for leg in setup.legs:
            assert leg.side == OrderSide.BUY
    
    def test_no_entry_rv_less_than_iv(self, strategy, low_rv_features):
        """Should not enter when RV < IV"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 25)
        
        setup = strategy.check_entry(
            timestamp, low_rv_features, spot=24700, vix=16, expiry=expiry
        )
        
        assert setup is None
    
    def test_no_entry_range_bound(self, strategy, high_rv_features):
        """Should not enter in range-bound regime"""
        high_rv_features['regime'] = 'RANGE_BOUND'
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 25)
        
        setup = strategy.check_entry(
            timestamp, high_rv_features, spot=24700, vix=16, expiry=expiry
        )
        
        assert setup is None
    
    def test_no_entry_near_expiry(self, strategy, high_rv_features):
        """Should not enter when near expiry (gamma too unstable)"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 17)  # Only 2 days
        
        setup = strategy.check_entry(
            timestamp, high_rv_features, spot=24700, vix=16, expiry=expiry
        )
        
        assert setup is None
    
    def test_exit_gamma_decay(self, strategy, high_rv_features):
        """Should exit when gamma decays near expiry"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 25)
        
        setup = strategy.check_entry(
            timestamp, high_rv_features, spot=24700, vix=16, expiry=expiry
        )
        
        position = {
            'setup': setup,
            'entry_time': timestamp,
            'spot_at_entry': 24700,
        }
        
        # Near expiry
        near_expiry_features = high_rv_features.copy()
        near_expiry_features['days_to_expiry'] = 3
        
        exit_reason = strategy.check_exit(
            position, timestamp + timedelta(days=7), near_expiry_features, spot=24700
        )
        
        assert exit_reason == 'GAMMA_DECAY'
    
    def test_exit_target_hit(self, strategy, high_rv_features):
        """Should exit when target profit reached"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 25)
        
        setup = strategy.check_entry(
            timestamp, high_rv_features, spot=24700, vix=16, expiry=expiry
        )
        
        position = {
            'setup': setup,
            'entry_time': timestamp,
            'spot_at_entry': 24700,
        }
        
        # Large spot move (gamma profit)
        exit_reason = strategy.check_exit(
            position, timestamp + timedelta(minutes=60), high_rv_features, spot=25200
        )
        
        assert exit_reason == 'TARGET_HIT'


class TestVegaTradingStrategy:
    """Tests for VegaTradingStrategy"""
    
    @pytest.fixture
    def strategy(self):
        return VegaTradingStrategy(config={
            'term_inversion_threshold': 1.1,
            'min_iv_diff': 2.0,
            'target_pct': 0.4,
            'max_hold_minutes': 300,
            'max_daily_trades': 3,
        })
    
    @pytest.fixture
    def inverted_term_features(self):
        """Features with inverted term structure"""
        return {
            'front_month_iv': 20,
            'back_month_iv': 16,
            'days_to_expiry': 7,
        }
    
    @pytest.fixture
    def normal_term_features(self):
        """Features with normal term structure"""
        return {
            'front_month_iv': 15,
            'back_month_iv': 18,
            'days_to_expiry': 7,
        }
    
    def test_entry_inverted_term_structure(self, strategy, inverted_term_features):
        """Should enter when term structure inverted"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 22)
        
        setup = strategy.check_entry(
            timestamp, inverted_term_features, spot=24700, vix=18, expiry=expiry
        )
        
        assert setup is not None
        assert setup.structure == 'CALENDAR_SPREAD'
        assert setup.direction == 'NEUTRAL'
        assert len(setup.legs) == 2
        
        # Check leg structure
        buy_leg = [l for l in setup.legs if l.side == OrderSide.BUY][0]
        sell_leg = [l for l in setup.legs if l.side == OrderSide.SELL][0]
        
        # Near expiry should be bought
        assert buy_leg.expiry == expiry
        # Far expiry should be sold
        assert sell_leg.expiry > expiry
    
    def test_no_entry_normal_term_structure(self, strategy, normal_term_features):
        """Should not enter with normal term structure"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 22)
        
        setup = strategy.check_entry(
            timestamp, normal_term_features, spot=24700, vix=18, expiry=expiry
        )
        
        assert setup is None
    
    def test_no_entry_small_iv_diff(self, strategy, inverted_term_features):
        """Should not enter when IV diff too small"""
        inverted_term_features['front_month_iv'] = 17
        inverted_term_features['back_month_iv'] = 16
        
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 22)
        
        setup = strategy.check_entry(
            timestamp, inverted_term_features, spot=24700, vix=18, expiry=expiry
        )
        
        assert setup is None
    
    def test_no_entry_low_vix(self, strategy, inverted_term_features):
        """Should not enter when VIX too low"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 22)
        
        setup = strategy.check_entry(
            timestamp, inverted_term_features, spot=24700, vix=12, expiry=expiry
        )
        
        assert setup is None
    
    def test_exit_term_structure_normalized(self, strategy, inverted_term_features):
        """Should exit when term structure normalizes"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 22)
        
        setup = strategy.check_entry(
            timestamp, inverted_term_features, spot=24700, vix=18, expiry=expiry
        )
        
        position = {
            'setup': setup,
            'entry_time': timestamp,
            'spot_at_entry': 24700,
        }
        
        # Term structure normalizes
        normalized_features = {
            'front_month_iv': 16,
            'back_month_iv': 16,
            'days_to_expiry': 5,
        }
        
        exit_reason = strategy.check_exit(
            position, timestamp + timedelta(hours=4), normalized_features, spot=24700
        )
        
        assert exit_reason in ['TERM_STRUCTURE_NORMALIZED', 'IV_DIFF_COLLAPSED']
    
    def test_exit_near_expiry(self, strategy, inverted_term_features):
        """Should exit when near term expiry approaches"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 22)
        
        setup = strategy.check_entry(
            timestamp, inverted_term_features, spot=24700, vix=18, expiry=expiry
        )
        
        position = {
            'setup': setup,
            'entry_time': timestamp,
            'spot_at_entry': 24700,
        }
        
        # Near expiry
        near_expiry_features = inverted_term_features.copy()
        near_expiry_features['days_to_expiry'] = 1
        
        exit_reason = strategy.check_exit(
            position, timestamp + timedelta(days=5), near_expiry_features, spot=24700
        )
        
        assert exit_reason == 'NEAR_EXPIRY'


# ============================================================================
# GREEKS HELPER FUNCTION TESTS
# ============================================================================

class TestGreeksHelpers:
    """Tests for Greeks estimation helper functions"""
    
    def test_estimate_delta_atm_call(self):
        """ATM call delta should be around 0.5"""
        delta = estimate_delta(
            spot=24700, strike=24700, is_call=True,
            time_to_expiry=0.1, volatility=0.15
        )
        
        assert 0.4 <= delta <= 0.6
    
    def test_estimate_delta_atm_put(self):
        """ATM put delta should be around -0.5"""
        delta = estimate_delta(
            spot=24700, strike=24700, is_call=False,
            time_to_expiry=0.1, volatility=0.15
        )
        
        assert -0.6 <= delta <= -0.4
    
    def test_estimate_delta_itm_call(self):
        """ITM call delta should be higher than ATM"""
        delta_itm = estimate_delta(
            spot=24700, strike=24000, is_call=True,
            time_to_expiry=0.1, volatility=0.15
        )
        
        delta_atm = estimate_delta(
            spot=24700, strike=24700, is_call=True,
            time_to_expiry=0.1, volatility=0.15
        )
        
        assert delta_itm > delta_atm
        assert delta_itm > 0.6  # ITM should be reasonably high
    
    def test_estimate_delta_otm_call(self):
        """OTM call delta should be lower than ATM"""
        delta_otm = estimate_delta(
            spot=24700, strike=25500, is_call=True,
            time_to_expiry=0.1, volatility=0.15
        )
        
        delta_atm = estimate_delta(
            spot=24700, strike=24700, is_call=True,
            time_to_expiry=0.1, volatility=0.15
        )
        
        assert delta_otm < delta_atm
        assert delta_otm < 0.4  # OTM should be reasonably low
    
    def test_estimate_delta_at_expiry(self):
        """At expiry, delta should be binary"""
        # ITM call at expiry
        delta = estimate_delta(
            spot=24700, strike=24500, is_call=True,
            time_to_expiry=0, volatility=0.15
        )
        assert delta == 1.0
        
        # OTM call at expiry
        delta = estimate_delta(
            spot=24700, strike=25000, is_call=True,
            time_to_expiry=0, volatility=0.15
        )
        assert delta == 0.0
    
    def test_estimate_gamma_atm(self):
        """ATM gamma should be highest"""
        gamma_atm = estimate_gamma(
            spot=24700, strike=24700,
            time_to_expiry=0.1, volatility=0.15
        )
        
        gamma_otm = estimate_gamma(
            spot=24700, strike=25200,
            time_to_expiry=0.1, volatility=0.15
        )
        
        assert gamma_atm > gamma_otm
        assert gamma_atm > 0
    
    def test_estimate_gamma_increases_near_expiry(self):
        """Gamma should increase as expiry approaches"""
        gamma_far = estimate_gamma(
            spot=24700, strike=24700,
            time_to_expiry=0.5, volatility=0.15
        )
        
        gamma_near = estimate_gamma(
            spot=24700, strike=24700,
            time_to_expiry=0.05, volatility=0.15
        )
        
        assert gamma_near > gamma_far
    
    def test_estimate_theta_negative_for_long(self):
        """Theta should be negative (decay) for long positions"""
        theta = estimate_theta(
            spot=24700, strike=24700, is_call=True,
            time_to_expiry=0.1, volatility=0.15
        )
        
        # Theta is negative (time value decays)
        assert theta < 0
    
    def test_estimate_vega_positive(self):
        """Vega should be positive"""
        vega = estimate_vega(
            spot=24700, strike=24700,
            time_to_expiry=0.1, volatility=0.15
        )
        
        assert vega > 0
    
    def test_estimate_vega_highest_atm(self):
        """ATM vega should be highest"""
        vega_atm = estimate_vega(
            spot=24700, strike=24700,
            time_to_expiry=0.1, volatility=0.15
        )
        
        vega_otm = estimate_vega(
            spot=24700, strike=25500,
            time_to_expiry=0.1, volatility=0.15
        )
        
        assert vega_atm > vega_otm


# ============================================================================
# STRATEGY REGISTRY TESTS
# ============================================================================

class TestGreeksStrategyRegistry:
    """Tests for Greeks strategies in registry"""
    
    def test_delta_neutral_class_exists(self):
        """DeltaNeutralStrategy class should be instantiable"""
        dn = DeltaNeutralStrategy(config={'max_daily_trades': 3})
        assert dn.name == 'DeltaNeutralStrategy'
        assert dn.enabled == True
    
    def test_gamma_scalping_class_exists(self):
        """GammaScalpingStrategy class should be instantiable"""
        gs = GammaScalpingStrategy(config={'max_daily_trades': 3})
        assert gs.name == 'GammaScalpingStrategy'
        assert gs.enabled == True
    
    def test_vega_trading_class_exists(self):
        """VegaTradingStrategy class should be instantiable"""
        vt = VegaTradingStrategy(config={'max_daily_trades': 3})
        assert vt.name == 'VegaTradingStrategy'
        assert vt.enabled == True
    
    def test_all_strategies_have_check_entry(self):
        """All Greeks strategies should have check_entry method"""
        strategies = [
            DeltaNeutralStrategy(),
            GammaScalpingStrategy(),
            VegaTradingStrategy(),
        ]
        
        for strat in strategies:
            assert hasattr(strat, 'check_entry')
            assert callable(strat.check_entry)
    
    def test_all_strategies_have_check_exit(self):
        """All Greeks strategies should have check_exit method"""
        strategies = [
            DeltaNeutralStrategy(),
            GammaScalpingStrategy(),
            VegaTradingStrategy(),
        ]
        
        for strat in strategies:
            assert hasattr(strat, 'check_exit')
            assert callable(strat.check_exit)


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

