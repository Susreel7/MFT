"""
MFT Trading System - Volatility-Based Strategies
=================================================

- Long Straddle: Volatility breakout play
- VIX Spike Reversion: Mean reversion on fear spikes

Updated to match strategy_engine interface: check_entry(features, prediction)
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
    
    def check_entry(self, features: Dict, prediction: Dict) -> Optional[TradeSetup]:
        """Check entry - compatible with strategy engine interface"""
        timestamp = datetime.now()
        
        if not self.can_trade(timestamp):
            return None
        
        # Extract data from features
        spot = features.get('spot_price', features.get('last_price', 0))
        vix = features.get('vix_level', 15.0)
        
        if spot == 0:
            return None
        
        # Get expiry
        expiry_str = features.get('expiry', None)
        if expiry_str:
            try:
                expiry = datetime.strptime(str(expiry_str), '%y%m%d').date() if isinstance(expiry_str, (int, str)) else expiry_str
            except:
                expiry = date.today()
        else:
            expiry = date.today()
        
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
    
    def check_exit(self, features: Dict, position: Dict) -> Optional[str]:
        """Custom exit for straddle - look for breakout completion"""
        if not position:
            return None
            
        setup = position.get('setup')
        if not setup:
            return None
        
        timestamp = datetime.now()
        spot = features.get('spot_price', features.get('last_price', 0))
        
        entry_time = position.get('entry_time', timestamp)
        if isinstance(entry_time, str):
            try:
                entry_time = datetime.fromisoformat(entry_time)
            except:
                entry_time = timestamp
        
        hold_minutes = (timestamp - entry_time).total_seconds() / 60
        spot_at_entry = position.get('spot_at_entry', spot)
        spot_change_pct = abs(spot - spot_at_entry) / spot_at_entry if spot_at_entry > 0 else 0
        
        # Target hit on big move
        if spot_change_pct > 0.01:  # 1% move
            return 'TARGET_HIT'
        
        # Time decay eats premium
        if hold_minutes > 45 and spot_change_pct < 0.003:
            return 'THETA_DECAY_EXIT'
        
        # Time stop
        max_hold = setup.get('max_hold_minutes', 60) if isinstance(setup, dict) else getattr(setup, 'max_hold_minutes', 60)
        if hold_minutes >= max_hold:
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
    
    def check_entry(self, features: Dict, prediction: Dict) -> Optional[TradeSetup]:
        """Check entry - compatible with strategy engine interface"""
        timestamp = datetime.now()
        
        if not self.can_trade(timestamp):
            return None
        
        # Extract data from features
        spot = features.get('spot_price', features.get('last_price', 0))
        vix = features.get('vix_level', 15.0)
        
        if spot == 0:
            return None
        
        # Get expiry
        expiry_str = features.get('expiry', None)
        if expiry_str:
            try:
                expiry = datetime.strptime(str(expiry_str), '%y%m%d').date() if isinstance(expiry_str, (int, str)) else expiry_str
            except:
                expiry = date.today()
        else:
            expiry = date.today()
        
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
    
    def check_exit(self, features: Dict, position: Dict) -> Optional[str]:
        """Custom exit for VIX reversion"""
        if not position:
            return None
            
        setup = position.get('setup')
        if not setup:
            return None
        
        timestamp = datetime.now()
        
        entry_time = position.get('entry_time', timestamp)
        if isinstance(entry_time, str):
            try:
                entry_time = datetime.fromisoformat(entry_time)
            except:
                entry_time = timestamp
        
        hold_minutes = (timestamp - entry_time).total_seconds() / 60
        
        # Get current VIX (would need to be passed in features)
        current_vix = features.get('vix_level', features.get('vix', 15))
        entry_vix = position.get('vix_at_entry', 20)
        
        # VIX dropped significantly - take profit
        if current_vix < entry_vix * 0.85:
            return 'VIX_REVERSION_TARGET'
        
        # VIX spiked more - stop out
        if current_vix > entry_vix * 1.15:
            return 'VIX_SPIKE_STOP'
        
        # Default checks
        max_hold = setup.get('max_hold_minutes', 120) if isinstance(setup, dict) else getattr(setup, 'max_hold_minutes', 120)
        if hold_minutes >= max_hold:
            return 'TIME_STOP'
        
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        
        return None

