"""
MFT Trading System - Premium Collection Strategies
==================================================

- Iron Condor: Range-bound premium collection
- Iron Butterfly: ATM premium collection (expiry day)
- Short Strangle: OTM premium selling
- EOD Theta: End of day theta decay

Updated to match strategy_engine interface: check_entry(features, prediction)
"""

from datetime import datetime, date
from typing import Dict, Optional

from .base import (
    BaseStrategy, TradeSetup, OptionLeg, 
    OptionType, OrderSide
)


class IronCondorStrategy(BaseStrategy):
    """
    Iron Condor - Range-Bound Premium Collection
    
    Structure: Sell OTM CE + Buy further OTM CE + Sell OTM PE + Buy further OTM PE
    Entry: Low momentum, VIX 13-24, tight range
    Target: 40% of credit received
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
        
        mom_5 = abs(features.get('momentum_5', 0))
        mom_10 = abs(features.get('momentum_10', 0))
        range_pct = features.get('range_pct', features.get('day_range_pct', 0.01))
        
        # Need quiet market
        if mom_5 > self.config.get('max_momentum_5', 0.001):
            return None
        if mom_10 > self.config.get('max_momentum_10', 0.002):
            return None
        if vix < self.config.get('min_vix', 13) or vix > self.config.get('max_vix', 24):
            return None
        if range_pct > self.config.get('max_range_pct', 0.008):
            return None
        
        atm = self.get_atm_strike(spot)
        otm_distance = self.config.get('otm_distance', 100)
        wing_width = self.config.get('wing_width', 50)
        
        ce_sell = self.estimate_premium(spot, vix, 0.4)
        ce_buy = ce_sell * 0.35
        pe_sell = self.estimate_premium(spot, vix, 0.4)
        pe_buy = pe_sell * 0.35
        
        legs = [
            OptionLeg(OptionType.CE, atm + otm_distance, expiry, OrderSide.SELL, entry_price=ce_sell),
            OptionLeg(OptionType.CE, atm + otm_distance + wing_width, expiry, OrderSide.BUY, entry_price=ce_buy),
            OptionLeg(OptionType.PE, atm - otm_distance, expiry, OrderSide.SELL, entry_price=pe_sell),
            OptionLeg(OptionType.PE, atm - otm_distance - wing_width, expiry, OrderSide.BUY, entry_price=pe_buy),
        ]
        
        return TradeSetup(
            strategy_name="Iron Condor",
            direction="NEUTRAL",
            structure="IRON_CONDOR",
            entry_reason=f"Range-bound: mom5={mom_5:.4f}, range={range_pct:.4f}, VIX={vix:.1f}",
            legs=legs,
            target_pct=self.config.get('target_pct', 0.4),
            stop_loss_pct=self.config.get('stop_loss_pct', 0.6),
            max_hold_minutes=self.config.get('max_hold_minutes', 60),
            confidence=0.6
        )


class IronButterflyStrategy(BaseStrategy):
    """
    Iron Butterfly - ATM Premium Collection (Expiry Day Special)
    
    Structure: Sell ATM CE + Sell ATM PE + Buy OTM wings
    Entry: Expiry day, afternoon, low momentum, VIX < 18
    """
    
    def check_entry(self, features: Dict, prediction: Dict) -> Optional[TradeSetup]:
        """Check entry - compatible with strategy engine interface"""
        timestamp = datetime.now()
        
        if not self.can_trade(timestamp):
            return None
        
        # Only on expiry days (Thursday for NIFTY, Wednesday for BANKNIFTY)
        if timestamp.weekday() not in [2, 3]:  # Wed or Thu
            return None
        
        hour = timestamp.hour
        if hour < 12 or hour > 14:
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
        
        mom_5 = abs(features.get('momentum_5', 0))
        if mom_5 > 0.0015:
            return None
        if vix > 18:
            return None
        
        atm = self.get_atm_strike(spot)
        wing_width = self.config.get('wing_width', 100)
        
        atm_premium = self.estimate_premium(spot, vix, 0.6)
        otm_premium = atm_premium * 0.15
        
        legs = [
            OptionLeg(OptionType.CE, atm, expiry, OrderSide.SELL, entry_price=atm_premium),
            OptionLeg(OptionType.PE, atm, expiry, OrderSide.SELL, entry_price=atm_premium),
            OptionLeg(OptionType.CE, atm + wing_width, expiry, OrderSide.BUY, entry_price=otm_premium),
            OptionLeg(OptionType.PE, atm - wing_width, expiry, OrderSide.BUY, entry_price=otm_premium),
        ]
        
        return TradeSetup(
            strategy_name="Iron Butterfly",
            direction="NEUTRAL",
            structure="IRON_BUTTERFLY",
            entry_reason=f"Expiry theta: ATM straddle @ {atm}, VIX={vix:.1f}",
            legs=legs,
            target_pct=0.5,
            stop_loss_pct=0.5,
            max_hold_minutes=120,
            confidence=0.65
        )


class ShortStrangleStrategy(BaseStrategy):
    """
    Short Strangle - OTM Premium Selling
    
    Structure: Sell OTM CE + Sell OTM PE (naked, high margin)
    Entry: Very quiet market, VIX 14-22
    Warning: High risk due to naked positions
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
        
        mom_5 = abs(features.get('momentum_5', 0))
        mom_10 = abs(features.get('momentum_10', 0))
        
        # Need very quiet market for naked selling
        if mom_5 > 0.0008:
            return None
        if mom_10 > 0.0015:
            return None
        if vix < 14 or vix > 22:
            return None
        
        atm = self.get_atm_strike(spot)
        otm_distance = self.config.get('otm_distance', 150)
        
        ce_premium = self.estimate_premium(spot, vix, 0.3)
        pe_premium = self.estimate_premium(spot, vix, 0.3)
        
        legs = [
            OptionLeg(OptionType.CE, atm + otm_distance, expiry, OrderSide.SELL, entry_price=ce_premium),
            OptionLeg(OptionType.PE, atm - otm_distance, expiry, OrderSide.SELL, entry_price=pe_premium),
        ]
        
        return TradeSetup(
            strategy_name="Short Strangle",
            direction="NEUTRAL",
            structure="SHORT_STRANGLE",
            entry_reason=f"OTM premium: quiet market mom5={mom_5:.4f}, VIX={vix:.1f}",
            legs=legs,
            target_pct=0.5,
            stop_loss_pct=1.0,  # Wide stop due to naked risk
            max_hold_minutes=90,
            confidence=0.5
        )


class EODThetaStrategy(BaseStrategy):
    """
    End of Day Theta Collection
    
    Structure: Sell OTM strangle late in day
    Entry: 2:30-3:15 PM, low momentum, VIX 12-20
    Hold overnight for theta decay
    """
    
    def check_entry(self, features: Dict, prediction: Dict) -> Optional[TradeSetup]:
        """Check entry - compatible with strategy engine interface"""
        timestamp = datetime.now()
        
        if not self.can_trade(timestamp):
            return None
        
        hour = timestamp.hour
        minute = timestamp.minute
        
        # Only between 2:30 and 3:15 PM
        if hour < 14 or (hour == 14 and minute < 30):
            return None
        if hour > 15 or (hour == 15 and minute > 15):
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
        
        mom_5 = abs(features.get('momentum_5', 0))
        
        if mom_5 > 0.001:
            return None
        if vix < 12 or vix > 20:
            return None
        
        atm = self.get_atm_strike(spot)
        otm_distance = self.config.get('otm_distance', 100)
        
        ce_premium = self.estimate_premium(spot, vix, 0.3)
        pe_premium = self.estimate_premium(spot, vix, 0.3)
        
        legs = [
            OptionLeg(OptionType.CE, atm + otm_distance, expiry, OrderSide.SELL, entry_price=ce_premium),
            OptionLeg(OptionType.PE, atm - otm_distance, expiry, OrderSide.SELL, entry_price=pe_premium),
        ]
        
        return TradeSetup(
            strategy_name="EOD Theta",
            direction="NEUTRAL",
            structure="SHORT_STRANGLE",
            entry_reason=f"EOD theta collection at {timestamp.strftime('%H:%M')}, VIX={vix:.1f}",
            legs=legs,
            target_pct=0.6,
            stop_loss_pct=1.0,
            max_hold_minutes=1440,  # Hold overnight
            confidence=0.55
        )

