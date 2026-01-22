"""
MFT Trading System - Sentiment-Based Strategies
===============================================

- PCR Extreme: Put-Call Ratio based contrarian

Updated to match strategy_engine interface: check_entry(features, prediction)
"""

from datetime import datetime, date
from typing import Dict, Optional

from .base import (
    BaseStrategy, TradeSetup, OptionLeg, 
    OptionType, OrderSide
)


class PCRExtremeStrategy(BaseStrategy):
    """
    Put-Call Ratio Extreme - Contrarian Strategy
    
    Structure: Debit spread opposite to crowd
    Entry: PCR < 0.7 (too bullish) -> Bearish trade
           PCR > 1.4 (too bearish) -> Bullish trade
    Fade the crowd at extremes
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
        
        pcr = features.get('pcr_oi', 1.0)
        
        low_pcr_threshold = self.config.get('low_pcr', 0.7)
        high_pcr_threshold = self.config.get('high_pcr', 1.4)
        
        atm = self.get_atm_strike(spot)
        spread_width = self.config.get('spread_width', 50)
        premium = self.estimate_premium(spot, vix, 1.0)
        
        if pcr < low_pcr_threshold:
            # Low PCR = Too bullish = Bearish contrarian signal
            legs = [
                OptionLeg(OptionType.PE, atm, expiry, OrderSide.BUY, entry_price=premium),
                OptionLeg(OptionType.PE, atm - spread_width, expiry, OrderSide.SELL, entry_price=premium * 0.55),
            ]
            
            return TradeSetup(
                strategy_name="PCR Contrarian Bear",
                direction="BEARISH",
                structure="DEBIT_SPREAD",
                entry_reason=f"Low PCR contrarian: PCR={pcr:.2f} (crowd too bullish)",
                legs=legs,
                target_pct=self.config.get('target_pct', 0.4),
                stop_loss_pct=self.config.get('stop_loss_pct', 0.5),
                max_hold_minutes=self.config.get('max_hold_minutes', 60),
                confidence=0.5
            )
        
        elif pcr > high_pcr_threshold:
            # High PCR = Too bearish = Bullish contrarian signal
            legs = [
                OptionLeg(OptionType.CE, atm, expiry, OrderSide.BUY, entry_price=premium),
                OptionLeg(OptionType.CE, atm + spread_width, expiry, OrderSide.SELL, entry_price=premium * 0.55),
            ]
            
            return TradeSetup(
                strategy_name="PCR Contrarian Bull",
                direction="BULLISH",
                structure="DEBIT_SPREAD",
                entry_reason=f"High PCR contrarian: PCR={pcr:.2f} (crowd too bearish)",
                legs=legs,
                target_pct=self.config.get('target_pct', 0.4),
                stop_loss_pct=self.config.get('stop_loss_pct', 0.5),
                max_hold_minutes=self.config.get('max_hold_minutes', 60),
                confidence=0.5
            )
        
        return None

