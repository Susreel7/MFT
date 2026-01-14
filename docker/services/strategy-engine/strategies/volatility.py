"""
MFT Trading System - Volatility-Based Strategies
=================================================

- Long Straddle: Volatility breakout play
- VIX Spike Reversion: Mean reversion on fear spikes
"""

from datetime import datetime, date
from typing import Dict, Optional

from .base import (
    BaseStrategy, TradeSetup, OptionLeg, 
    OptionType, OrderSide
)


class LongStraddleStrategy(BaseStrategy):
    """
    Long Straddle - Volatility Breakout Play
    
    Structure: Buy ATM CE + Buy ATM PE
    Entry: Volatility compression (squeeze), low VIX
    Profit from large move in either direction
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        if not self.can_trade(timestamp):
            return None
        
        atr_comp = features.get('atr_compression', 1.0)
        bb_width = features.get('bb_width', 0.02)
        
        # Need volatility compression (squeeze before breakout)
        if atr_comp > self.config.get('max_atr_compression', 0.7):
            return None
        if bb_width > self.config.get('max_bb_width', 0.015):
            return None
        if vix > self.config.get('max_vix', 16):  # Low IV = cheaper straddle
            return None
        
        atm = self.get_atm_strike(spot)
        premium = self.estimate_premium(spot, vix, 1.2)
        
        legs = [
            OptionLeg(OptionType.CE, atm, expiry, OrderSide.BUY, entry_price=premium),
            OptionLeg(OptionType.PE, atm, expiry, OrderSide.BUY, entry_price=premium),
        ]
        
        return TradeSetup(
            strategy_name="Long Straddle",
            direction="NEUTRAL",
            structure="LONG_STRADDLE",
            entry_reason=f"Vol squeeze: ATR_comp={atr_comp:.2f}, BB_width={bb_width:.4f}, VIX={vix:.1f}",
            legs=legs,
            target_pct=self.config.get('target_pct', 0.3),
            stop_loss_pct=self.config.get('stop_loss_pct', 0.4),
            max_hold_minutes=self.config.get('max_hold_minutes', 60),
            confidence=0.55
        )
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        """Custom exit for straddle - look for breakout completion"""
        setup = position.get('setup')
        if not setup:
            return None
        
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        spot_change_pct = abs(spot - position['spot_at_entry']) / position['spot_at_entry']
        
        # Target hit on big move
        if spot_change_pct > 0.01:  # 1% move
            return 'TARGET_HIT'
        
        # Time decay eats premium
        if hold_minutes > 45 and spot_change_pct < 0.003:
            return 'THETA_DECAY_EXIT'
        
        # Time stop
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        
        # EOD
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        
        return None


class VIXSpikeReversionStrategy(BaseStrategy):
    """
    VIX Spike Mean Reversion
    
    Structure: Bull Put Spread (expect recovery from fear spike)
    Entry: VIX 18-30, RSI < 40 (oversold)
    Fade the fear, collect premium on recovery
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        if not self.can_trade(timestamp):
            return None
        
        if vix < self.config.get('min_vix', 18) or vix > self.config.get('max_vix', 30):
            return None
        
        rsi = features.get('rsi', 50)
        if rsi > self.config.get('max_rsi', 40):
            return None
        
        atm = self.get_atm_strike(spot)
        
        put_sell_strike = atm - 100
        put_buy_strike = atm - 150
        
        sell_premium = self.estimate_premium(spot, vix, 0.6)
        buy_premium = sell_premium * 0.45
        
        legs = [
            OptionLeg(OptionType.PE, put_sell_strike, expiry, OrderSide.SELL, entry_price=sell_premium),
            OptionLeg(OptionType.PE, put_buy_strike, expiry, OrderSide.BUY, entry_price=buy_premium),
        ]
        
        return TradeSetup(
            strategy_name="VIX Spike Fade",
            direction="BULLISH",
            structure="CREDIT_SPREAD",
            entry_reason=f"VIX spike reversion: VIX={vix:.1f}, RSI={rsi:.1f}",
            legs=legs,
            target_pct=0.5,
            stop_loss_pct=0.6,
            max_hold_minutes=120,
            confidence=0.55
        )
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        """Custom exit for VIX reversion"""
        setup = position.get('setup')
        if not setup:
            return None
        
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        
        # Get current VIX (would need to be passed in features)
        current_vix = features.get('vix', 15)
        entry_vix = position.get('vix_at_entry', 20)
        
        # VIX dropped significantly - take profit
        if current_vix < entry_vix * 0.85:
            return 'VIX_REVERSION_TARGET'
        
        # VIX spiked more - stop out
        if current_vix > entry_vix * 1.15:
            return 'VIX_SPIKE_STOP'
        
        # Default checks
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        
        return None

