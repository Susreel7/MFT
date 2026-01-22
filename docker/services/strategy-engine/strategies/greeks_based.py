"""
MFT Trading System - Greeks-Based Strategies
=============================================

Sophisticated strategies based on options Greeks for market makers
and volatility traders.

Strategies:
- DeltaNeutralStrategy: Maintain delta-neutral, profit from gamma/theta
- GammaScalpingStrategy: Buy gamma, profit from realized vol > implied vol
- VegaTradingStrategy: Trade volatility via calendar spreads

Author: MFT System
"""

from datetime import datetime, date, timedelta
from typing import Dict, List, Optional
import math

from .base import (
    BaseStrategy, TradeSetup, OptionLeg, OptionType, OrderSide
)


class DeltaNeutralStrategy(BaseStrategy):
    """
    Delta-Neutral Market Making Strategy
    
    Maintain delta-neutral position to profit from:
    - Theta decay (time value erosion)
    - Gamma (when market moves and we re-hedge)
    
    Classic market maker approach - sell straddle, hedge delta.
    
    Entry Conditions:
    - High IV rank (> 60) - premium is rich
    - Range-bound regime - expect mean reversion
    - VIX in comfortable range
    
    Exit Conditions:
    - Delta drift exceeds threshold (need re-hedge)
    - Theta target captured
    - Time stop
    - EOD mandatory exit
    """
    
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "DeltaNeutralStrategy"
        
        # Strategy parameters
        self.min_iv_rank = config.get('min_iv_rank', 60) if config else 60
        self.delta_drift_threshold = config.get('delta_drift_threshold', 0.3) if config else 0.3
        self.theta_target_pct = config.get('theta_target_pct', 0.5) if config else 0.5
        self.max_hold_minutes = config.get('max_hold_minutes', 180) if config else 180
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        """Check delta-neutral entry conditions"""
        if not self.can_trade(timestamp):
            return None
        
        # Condition 1: High IV rank - premiums are rich
        iv_rank = features.get('iv_rank', 0)
        if iv_rank < self.min_iv_rank:
            return None
        
        # Condition 2: Range-bound regime expected
        regime = features.get('regime', '')
        if regime not in ['RANGE_BOUND', 'RANGE_BOUND_NEUTRAL']:
            return None
        
        # Condition 3: VIX in comfortable range (not extreme)
        if vix < 12 or vix > 25:
            return None
        
        # Condition 4: Low realized volatility relative to IV
        rv = features.get('realized_vol_10', vix)
        iv = features.get('atm_iv', vix)
        if rv > iv * 1.2:  # RV too high, avoid selling vol
            return None
        
        # Create delta-neutral straddle
        return self._create_delta_neutral_straddle(spot, vix, expiry, features)
    
    def _create_delta_neutral_straddle(self, spot: float, vix: float,
                                       expiry: date, features: Dict) -> TradeSetup:
        """Create delta-neutral short straddle position"""
        atm_strike = self.get_atm_strike(spot, step=50)
        
        # Get option deltas
        ce_delta = features.get(f'delta_{atm_strike}CE', 0.5)
        pe_delta = features.get(f'delta_{atm_strike}PE', -0.5)
        
        # Estimate premiums
        ce_premium = self.estimate_premium(spot, vix, moneyness=1.0)
        pe_premium = self.estimate_premium(spot, vix, moneyness=1.0)
        
        # Create legs - sell ATM straddle
        legs = [
            OptionLeg(
                option_type=OptionType.CE,
                strike=atm_strike,
                expiry=expiry,
                side=OrderSide.SELL,
                quantity=1,
                entry_price=ce_premium
            ),
            OptionLeg(
                option_type=OptionType.PE,
                strike=atm_strike,
                expiry=expiry,
                side=OrderSide.SELL,
                quantity=1,
                entry_price=pe_premium
            ),
        ]
        
        # Calculate net delta
        net_delta = ce_delta + pe_delta
        
        # Entry reason with Greeks info
        entry_reason = (
            f"Delta-Neutral: IV_Rank={features.get('iv_rank', 0):.0f}%, "
            f"ATM={atm_strike}, Net_Delta={net_delta:.2f}, "
            f"Premium={ce_premium + pe_premium:.1f}"
        )
        
        return TradeSetup(
            strategy_name=self.name,
            direction='NEUTRAL',
            structure='SHORT_STRADDLE',
            entry_reason=entry_reason,
            legs=legs,
            target_pct=self.theta_target_pct,  # 50% of premium
            stop_loss_pct=0.75,  # 75% of premium
            max_hold_minutes=self.max_hold_minutes,
            confidence=0.6
        )
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        """Check delta-neutral exit conditions"""
        setup = position.get('setup')
        if not setup:
            return None
        
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        entry_spot = position.get('spot_at_entry', spot)
        
        # Exit 1: Delta drift - position no longer neutral
        current_delta = self._calculate_position_delta(position, features, spot)
        if abs(current_delta) > self.delta_drift_threshold:
            return 'DELTA_DRIFT'
        
        # Exit 2: Theta target captured (estimate based on time decay)
        days_held = hold_minutes / (24 * 60)
        theta_captured = self._estimate_theta_captured(position, days_held)
        if theta_captured > self.theta_target_pct:
            return 'THETA_TARGET'
        
        # Exit 3: Spot moved significantly - breakout
        spot_move_pct = abs(spot - entry_spot) / entry_spot
        if spot_move_pct > 0.015:  # 1.5% move
            return 'BREAKOUT_EXIT'
        
        # Exit 4: Time stop
        if hold_minutes >= self.max_hold_minutes:
            return 'TIME_STOP'
        
        # Exit 5: EOD mandatory
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        
        return None
    
    def _calculate_position_delta(self, position: Dict, features: Dict,
                                  spot: float) -> float:
        """Calculate current position delta"""
        setup = position.get('setup')
        if not setup:
            return 0.0
        
        total_delta = 0.0
        for leg in setup.legs:
            strike = leg.strike
            opt_type = leg.option_type.value
            delta_key = f'delta_{strike}{opt_type}'
            leg_delta = features.get(delta_key, 0.5 if opt_type == 'CE' else -0.5)
            
            # Sell position has negative delta exposure
            if leg.side == OrderSide.SELL:
                leg_delta = -leg_delta
            
            total_delta += leg_delta * leg.quantity
        
        return total_delta
    
    def _estimate_theta_captured(self, position: Dict, days_held: float) -> float:
        """Estimate theta captured as fraction of premium"""
        setup = position.get('setup')
        if not setup:
            return 0.0
        
        # Rough estimate: theta decay accelerates near expiry
        # For simplicity, assume linear decay for short-term
        total_premium = sum(l.entry_price for l in setup.legs)
        if total_premium == 0:
            return 0.0
        
        # Assume 1 day = ~2% decay on average
        decay_pct = min(days_held * 0.02, 0.8)
        return decay_pct


class GammaScalpingStrategy(BaseStrategy):
    """
    Gamma Scalping Strategy
    
    Buy options (long gamma) and profit by delta hedging as spot moves.
    Profitable when realized volatility > implied volatility.
    
    Entry Conditions:
    - Realized vol > Implied vol (vol underpriced)
    - Trending or volatile regime expected
    - Sufficient liquidity
    
    Exit Conditions:
    - Gamma decays too much (near expiry)
    - Target profit reached
    - Time stop
    """
    
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "GammaScalpingStrategy"
        
        # Strategy parameters
        self.rv_iv_threshold = config.get('rv_iv_threshold', 0.8) if config else 0.8
        self.min_gamma_days = config.get('min_gamma_days', 5) if config else 5
        self.target_pct = config.get('target_pct', 0.3) if config else 0.3
        self.max_hold_minutes = config.get('max_hold_minutes', 240) if config else 240
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        """Check gamma scalping entry conditions"""
        if not self.can_trade(timestamp):
            return None
        
        # Condition 1: Realized vol > Implied vol (vol is underpriced)
        rv = features.get('realized_vol_10', 0)
        iv = features.get('atm_iv', vix)
        
        if iv == 0 or rv < iv * self.rv_iv_threshold:
            return None  # Not profitable to buy gamma
        
        # Condition 2: Trending or volatile regime
        regime = features.get('regime', '')
        if regime in ['RANGE_BOUND', 'RANGE_BOUND_NEUTRAL']:
            return None  # Need movement for gamma scalping
        
        # Condition 3: Sufficient days to expiry
        days_to_expiry = (expiry - timestamp.date()).days
        if days_to_expiry < self.min_gamma_days:
            return None  # Gamma decays too fast
        
        # Condition 4: VIX not too low (some vol needed)
        if vix < 13:
            return None
        
        # Create long gamma position
        return self._create_long_gamma_position(spot, vix, expiry, features)
    
    def _create_long_gamma_position(self, spot: float, vix: float,
                                    expiry: date, features: Dict) -> TradeSetup:
        """Create long gamma (buy straddle) position"""
        atm_strike = self.get_atm_strike(spot, step=50)
        
        # Estimate premiums
        ce_premium = self.estimate_premium(spot, vix, moneyness=1.0)
        pe_premium = self.estimate_premium(spot, vix, moneyness=1.0)
        
        # Create legs - buy ATM straddle for gamma
        legs = [
            OptionLeg(
                option_type=OptionType.CE,
                strike=atm_strike,
                expiry=expiry,
                side=OrderSide.BUY,
                quantity=1,
                entry_price=ce_premium
            ),
            OptionLeg(
                option_type=OptionType.PE,
                strike=atm_strike,
                expiry=expiry,
                side=OrderSide.BUY,
                quantity=1,
                entry_price=pe_premium
            ),
        ]
        
        rv = features.get('realized_vol_10', vix)
        iv = features.get('atm_iv', vix)
        
        entry_reason = (
            f"Gamma_Scalp: RV={rv:.1f}% > IV={iv:.1f}%, "
            f"ATM={atm_strike}, Cost={ce_premium + pe_premium:.1f}"
        )
        
        return TradeSetup(
            strategy_name=self.name,
            direction='NEUTRAL',
            structure='LONG_STRADDLE',
            entry_reason=entry_reason,
            legs=legs,
            target_pct=self.target_pct,
            stop_loss_pct=0.5,  # 50% of premium paid
            max_hold_minutes=self.max_hold_minutes,
            confidence=0.55
        )
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        """Check gamma scalping exit conditions"""
        setup = position.get('setup')
        if not setup:
            return None
        
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        entry_spot = position.get('spot_at_entry', spot)
        
        # Exit 1: Gamma decayed too much (near expiry)
        days_to_expiry = features.get('days_to_expiry', 30)
        if days_to_expiry < self.min_gamma_days:
            return 'GAMMA_DECAY'
        
        # Exit 2: Target profit - large spot move captured gamma
        spot_move_pct = abs(spot - entry_spot) / entry_spot
        if spot_move_pct > 0.02:  # 2% move = good gamma capture
            return 'TARGET_HIT'
        
        # Exit 3: Time stop
        if hold_minutes >= self.max_hold_minutes:
            return 'TIME_STOP'
        
        # Exit 4: EOD
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        
        # Exit 5: RV collapsed below IV
        rv = features.get('realized_vol_10', 15)
        iv = features.get('atm_iv', 15)
        if rv < iv * 0.7:
            return 'VOL_COLLAPSED'
        
        return None


class VegaTradingStrategy(BaseStrategy):
    """
    Vega Trading Strategy using Calendar Spreads
    
    Trade volatility term structure using calendar spreads.
    Buy near-term, sell far-term when term structure inverted.
    
    Entry Conditions:
    - Term structure inverted (near IV > far IV)
    - Significant IV differential
    - Event expected in near term
    
    Exit Conditions:
    - Term structure normalizes
    - Target profit reached
    - Near-term expiry approaching
    """
    
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "VegaTradingStrategy"
        
        # Strategy parameters
        self.term_inversion_threshold = config.get('term_inversion_threshold', 1.1) if config else 1.1
        self.min_iv_diff = config.get('min_iv_diff', 2.0) if config else 2.0
        self.target_pct = config.get('target_pct', 0.4) if config else 0.4
        self.max_hold_minutes = config.get('max_hold_minutes', 300) if config else 300
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        """Check vega trading entry conditions"""
        if not self.can_trade(timestamp):
            return None
        
        # Get term structure data
        near_iv = features.get('front_month_iv', vix)
        far_iv = features.get('back_month_iv', vix)
        
        if far_iv == 0:
            return None
        
        # Condition 1: Term structure inverted
        if near_iv < far_iv * self.term_inversion_threshold:
            return None  # Normal term structure
        
        # Condition 2: Significant IV differential
        iv_diff = near_iv - far_iv
        if iv_diff < self.min_iv_diff:
            return None
        
        # Condition 3: VIX elevated (vol trading conditions)
        if vix < 14:
            return None
        
        # Create calendar spread
        return self._create_calendar_spread(spot, vix, expiry, features, near_iv, far_iv)
    
    def _create_calendar_spread(self, spot: float, vix: float,
                                expiry: date, features: Dict,
                                near_iv: float, far_iv: float) -> TradeSetup:
        """Create calendar spread for vega trading"""
        atm_strike = self.get_atm_strike(spot, step=50)
        
        # Near-term expiry (current week)
        near_expiry = expiry
        # Far-term expiry (next week/month)
        far_expiry = expiry + timedelta(days=7)
        
        # Estimate premiums based on IV
        near_premium = self.estimate_premium(spot, near_iv, moneyness=1.0)
        far_premium = self.estimate_premium(spot, far_iv, moneyness=1.0)
        
        # Calendar spread: Buy near (higher IV), Sell far (lower IV)
        # When term structure normalizes, near IV drops more
        legs = [
            OptionLeg(
                option_type=OptionType.CE,
                strike=atm_strike,
                expiry=near_expiry,
                side=OrderSide.BUY,
                quantity=1,
                entry_price=near_premium
            ),
            OptionLeg(
                option_type=OptionType.CE,
                strike=atm_strike,
                expiry=far_expiry,
                side=OrderSide.SELL,
                quantity=1,
                entry_price=far_premium
            ),
        ]
        
        iv_diff = near_iv - far_iv
        entry_reason = (
            f"Vega_Calendar: Near_IV={near_iv:.1f}% > Far_IV={far_iv:.1f}%, "
            f"Diff={iv_diff:.1f}%, ATM={atm_strike}"
        )
        
        return TradeSetup(
            strategy_name=self.name,
            direction='NEUTRAL',
            structure='CALENDAR_SPREAD',
            entry_reason=entry_reason,
            legs=legs,
            target_pct=self.target_pct,
            stop_loss_pct=0.4,
            max_hold_minutes=self.max_hold_minutes,
            confidence=0.55
        )
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        """Check vega trading exit conditions"""
        setup = position.get('setup')
        if not setup:
            return None
        
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        
        # Get current term structure
        near_iv = features.get('front_month_iv', 15)
        far_iv = features.get('back_month_iv', 15)
        
        # Exit 1: Term structure normalized (target)
        if far_iv > 0 and near_iv <= far_iv * 1.02:
            return 'TERM_STRUCTURE_NORMALIZED'
        
        # Exit 2: IV differential collapsed
        iv_diff = near_iv - far_iv
        if iv_diff < 0.5:
            return 'IV_DIFF_COLLAPSED'
        
        # Exit 3: Near-term expiry approaching (avoid gamma risk)
        days_to_expiry = features.get('days_to_expiry', 30)
        if days_to_expiry < 2:
            return 'NEAR_EXPIRY'
        
        # Exit 4: Time stop
        if hold_minutes >= self.max_hold_minutes:
            return 'TIME_STOP'
        
        # Exit 5: EOD
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        
        return None


# Helper functions for Greeks calculations

def estimate_delta(spot: float, strike: float, is_call: bool,
                   time_to_expiry: float, volatility: float) -> float:
    """
    Estimate option delta using simplified Black-Scholes.
    
    Args:
        spot: Current spot price
        strike: Option strike
        is_call: True for call, False for put
        time_to_expiry: Time to expiry in years
        volatility: Implied volatility (decimal)
    
    Returns:
        Delta value
    """
    if time_to_expiry <= 0 or volatility <= 0:
        # At expiry
        if is_call:
            return 1.0 if spot > strike else 0.0
        return -1.0 if spot < strike else 0.0
    
    # Simplified delta calculation
    moneyness = spot / strike
    sqrt_t = math.sqrt(time_to_expiry)
    
    # d1 approximation
    d1 = (math.log(moneyness) + 0.5 * volatility * volatility * time_to_expiry) / (volatility * sqrt_t)
    
    # N(d1) approximation using error function
    delta = 0.5 * (1 + math.erf(d1 / math.sqrt(2)))
    
    if not is_call:
        delta = delta - 1.0
    
    return delta


def estimate_gamma(spot: float, strike: float, time_to_expiry: float,
                   volatility: float) -> float:
    """
    Estimate option gamma.
    
    Args:
        spot: Current spot price
        strike: Option strike
        time_to_expiry: Time to expiry in years
        volatility: Implied volatility (decimal)
    
    Returns:
        Gamma value
    """
    if time_to_expiry <= 0 or volatility <= 0:
        return 0.0
    
    moneyness = spot / strike
    sqrt_t = math.sqrt(time_to_expiry)
    
    # d1 approximation
    d1 = (math.log(moneyness) + 0.5 * volatility * volatility * time_to_expiry) / (volatility * sqrt_t)
    
    # n(d1) - standard normal PDF
    n_d1 = math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi)
    
    gamma = n_d1 / (spot * volatility * sqrt_t)
    return gamma


def estimate_theta(spot: float, strike: float, is_call: bool,
                   time_to_expiry: float, volatility: float,
                   risk_free_rate: float = 0.05) -> float:
    """
    Estimate option theta (daily decay).
    
    Args:
        spot: Current spot price
        strike: Option strike
        is_call: True for call, False for put
        time_to_expiry: Time to expiry in years
        volatility: Implied volatility (decimal)
        risk_free_rate: Risk-free rate
    
    Returns:
        Theta value (daily decay, negative for long positions)
    """
    if time_to_expiry <= 0 or volatility <= 0:
        return 0.0
    
    moneyness = spot / strike
    sqrt_t = math.sqrt(time_to_expiry)
    
    # d1 approximation
    d1 = (math.log(moneyness) + 0.5 * volatility * volatility * time_to_expiry) / (volatility * sqrt_t)
    
    # n(d1) - standard normal PDF
    n_d1 = math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi)
    
    # First component (common to calls and puts)
    theta1 = -(spot * n_d1 * volatility) / (2 * sqrt_t)
    
    # Convert to daily
    theta_daily = theta1 / 365
    
    return theta_daily


def estimate_vega(spot: float, strike: float, time_to_expiry: float,
                  volatility: float) -> float:
    """
    Estimate option vega.
    
    Args:
        spot: Current spot price
        strike: Option strike
        time_to_expiry: Time to expiry in years
        volatility: Implied volatility (decimal)
    
    Returns:
        Vega value (change per 1% vol change)
    """
    if time_to_expiry <= 0 or volatility <= 0:
        return 0.0
    
    moneyness = spot / strike
    sqrt_t = math.sqrt(time_to_expiry)
    
    # d1 approximation
    d1 = (math.log(moneyness) + 0.5 * volatility * volatility * time_to_expiry) / (volatility * sqrt_t)
    
    # n(d1) - standard normal PDF
    n_d1 = math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi)
    
    vega = spot * sqrt_t * n_d1
    
    # Per 1% change in vol
    return vega / 100

