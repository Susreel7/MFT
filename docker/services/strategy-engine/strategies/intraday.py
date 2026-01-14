"""
MFT Trading System - Intraday Strategies
========================================

- Opening Range Breakout: 9:20 AM ORB strategy
- Momentum Scalp: Quick directional scalps
"""

from datetime import datetime, date
from typing import Dict, Optional

from .base import (
    BaseStrategy, TradeSetup, OptionLeg, 
    OptionType, OrderSide
)


class OpeningRangeBreakoutStrategy(BaseStrategy):
    """
    9:20 AM Opening Range Breakout (ORB)
    
    Structure: Debit spread on breakout direction
    Entry: Wait for 9:15-9:30 range, trade breakout with confirmation
    Popular institutional strategy in Indian markets
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        if not self.can_trade(timestamp):
            return None
        
        hour = timestamp.hour
        minute = timestamp.minute
        
        # Only between 9:30 and 11:00 (after ORB formation)
        if hour < 9 or (hour == 9 and minute < 30):
            return None
        if hour > 11:
            return None
        
        # Get ORB levels
        orb_high = features.get('orb_high', 0)
        orb_low = features.get('orb_low', 0)
        
        if orb_high == 0 or orb_low == 0:
            return None
        
        orb_range = orb_high - orb_low
        breakout_buffer = self.config.get('breakout_buffer', 0.1)
        
        # Check for breakout
        if spot > orb_high + orb_range * breakout_buffer:
            # Bullish breakout
            atm = self.get_atm_strike(spot)
            spread_width = self.config.get('spread_width', 50)
            
            premium = self.estimate_premium(spot, vix, 1.0)
            
            legs = [
                OptionLeg(OptionType.CE, atm, expiry, OrderSide.BUY, entry_price=premium),
                OptionLeg(OptionType.CE, atm + spread_width, expiry, OrderSide.SELL, entry_price=premium * 0.6),
            ]
            
            return TradeSetup(
                strategy_name="ORB Bullish",
                direction="BULLISH",
                structure="DEBIT_SPREAD",
                entry_reason=f"ORB breakout above {orb_high:.0f}, spot={spot:.2f}",
                legs=legs,
                target_pct=0.5,
                stop_loss_pct=0.5,
                max_hold_minutes=45,
                confidence=0.6
            )
        
        elif spot < orb_low - orb_range * breakout_buffer:
            # Bearish breakout
            atm = self.get_atm_strike(spot)
            spread_width = self.config.get('spread_width', 50)
            
            premium = self.estimate_premium(spot, vix, 1.0)
            
            legs = [
                OptionLeg(OptionType.PE, atm, expiry, OrderSide.BUY, entry_price=premium),
                OptionLeg(OptionType.PE, atm - spread_width, expiry, OrderSide.SELL, entry_price=premium * 0.6),
            ]
            
            return TradeSetup(
                strategy_name="ORB Bearish",
                direction="BEARISH",
                structure="DEBIT_SPREAD",
                entry_reason=f"ORB breakdown below {orb_low:.0f}, spot={spot:.2f}",
                legs=legs,
                target_pct=0.5,
                stop_loss_pct=0.5,
                max_hold_minutes=45,
                confidence=0.6
            )
        
        return None
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        """Custom exit for ORB - look for failed breakout"""
        setup = position.get('setup')
        if not setup:
            return None
        
        orb_high = features.get('orb_high', 0)
        orb_low = features.get('orb_low', 0)
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        
        # Failed breakout - price came back inside ORB
        if setup.direction == 'BULLISH' and spot < orb_high:
            return 'FAILED_BREAKOUT'
        if setup.direction == 'BEARISH' and spot > orb_low:
            return 'FAILED_BREAKOUT'
        
        # Target hit
        spot_change = spot - position['spot_at_entry']
        if setup.direction == 'BULLISH' and spot_change > 50:
            return 'TARGET_HIT'
        if setup.direction == 'BEARISH' and spot_change < -50:
            return 'TARGET_HIT'
        
        # Default checks
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        
        if timestamp.hour >= 14:  # Exit by 2 PM for ORB trades
            return 'ORB_TIME_EXIT'
        
        return None


class MomentumScalpStrategy(BaseStrategy):
    """
    Momentum Scalp - Quick Directional Trades
    
    Structure: Naked long ATM option for quick scalp
    Entry: Strong momentum + high volume
    Quick target, tight stop
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        if not self.can_trade(timestamp):
            return None
        
        mom_5 = features.get('momentum_5', 0)
        volume_ratio = features.get('volume_ratio', 1.0)
        
        # Need strong momentum + volume confirmation
        min_mom = self.config.get('min_momentum', 0.002)
        min_vol = self.config.get('min_volume_ratio', 1.3)
        
        if abs(mom_5) < min_mom:
            return None
        if volume_ratio < min_vol:
            return None
        if vix > self.config.get('max_vix', 22):
            return None
        
        is_bullish = mom_5 > 0
        atm = self.get_atm_strike(spot)
        premium = self.estimate_premium(spot, vix, 0.8)
        
        if is_bullish:
            legs = [
                OptionLeg(OptionType.CE, atm, expiry, OrderSide.BUY, entry_price=premium),
            ]
            direction = "BULLISH"
            reason = f"Strong bullish momentum: mom={mom_5:.4f}, vol_ratio={volume_ratio:.2f}"
        else:
            legs = [
                OptionLeg(OptionType.PE, atm, expiry, OrderSide.BUY, entry_price=premium),
            ]
            direction = "BEARISH"
            reason = f"Strong bearish momentum: mom={mom_5:.4f}, vol_ratio={volume_ratio:.2f}"
        
        return TradeSetup(
            strategy_name="Momentum Scalp",
            direction=direction,
            structure="NAKED_LONG",
            entry_reason=reason,
            legs=legs,
            target_pct=self.config.get('target_pct', 0.3),
            stop_loss_pct=self.config.get('stop_loss_pct', 0.3),
            max_hold_minutes=self.config.get('max_hold_minutes', 15),
            confidence=0.6
        )
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        """Fast exit for scalp"""
        setup = position.get('setup')
        if not setup:
            return None
        
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        spot_change = spot - position['spot_at_entry']
        
        # Quick target
        if setup.direction == 'BULLISH' and spot_change > 30:
            return 'TARGET_HIT'
        if setup.direction == 'BEARISH' and spot_change < -30:
            return 'TARGET_HIT'
        
        # Quick stop
        if setup.direction == 'BULLISH' and spot_change < -20:
            return 'STOP_LOSS'
        if setup.direction == 'BEARISH' and spot_change > 20:
            return 'STOP_LOSS'
        
        # Momentum died
        mom_5 = features.get('momentum_5', 0)
        if setup.direction == 'BULLISH' and mom_5 < 0:
            return 'MOMENTUM_DIED'
        if setup.direction == 'BEARISH' and mom_5 > 0:
            return 'MOMENTUM_DIED'
        
        # Strict time stop for scalp
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        
        return None

