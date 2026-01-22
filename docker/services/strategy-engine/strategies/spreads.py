"""
MFT Trading System - Directional Spread Strategies
===================================================

- Bull Call Spread: Bullish debit spread
- Bear Put Spread: Bearish debit spread
- Jade Lizard: Skewed credit (bullish bias)
- Ratio Spread: Directional with extra premium

Updated to match strategy_engine interface: check_entry(features, prediction)
"""

from datetime import datetime, date
from typing import Dict, Optional

from .base import (
    BaseStrategy, TradeSetup, OptionLeg, 
    OptionType, OrderSide
)


class BullCallSpreadStrategy(BaseStrategy):
    """
    Bull Call Spread - Bullish Debit Spread
    
    Structure: Buy ATM CE + Sell OTM CE
    Entry: Strong bullish momentum, RSI > 55, VIX 10-25
    Target: 50% of max profit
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
        
        mom_5 = features.get('momentum_5', 0)
        rsi = features.get('rsi', 50)
        
        # Entry conditions
        if mom_5 < self.config.get('min_momentum', 0.001):
            return None
        if rsi < self.config.get('min_rsi', 52):
            return None
        if vix < 10 or vix > 25:
            return None
        
        atm = self.get_atm_strike(spot)
        spread_width = self.config.get('spread_width', 50)
        
        buy_premium = self.estimate_premium(spot, vix, 1.0)
        sell_premium = buy_premium * 0.55
        
        legs = [
            OptionLeg(OptionType.CE, atm, expiry, OrderSide.BUY, entry_price=buy_premium),
            OptionLeg(OptionType.CE, atm + spread_width, expiry, OrderSide.SELL, entry_price=sell_premium)
        ]
        
        return TradeSetup(
            strategy_name="Bull Call Spread",
            direction="BULLISH",
            structure="DEBIT_SPREAD",
            entry_reason=f"Bullish: mom={mom_5:.4f}, RSI={rsi:.1f}, VIX={vix:.1f}",
            legs=legs,
            target_pct=self.config.get('target_pct', 0.5),
            stop_loss_pct=self.config.get('stop_loss_pct', 0.5),
            max_hold_minutes=self.config.get('max_hold_minutes', 45),
            confidence=min(0.8, 0.5 + abs(mom_5) * 50)
        )


class BearPutSpreadStrategy(BaseStrategy):
    """
    Bear Put Spread - Bearish Debit Spread
    
    Structure: Buy ATM PE + Sell OTM PE
    Entry: Strong bearish momentum, RSI < 45, VIX 10-25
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
        
        mom_5 = features.get('momentum_5', 0)
        rsi = features.get('rsi', 50)
        
        if mom_5 > -self.config.get('min_momentum', 0.001):
            return None
        if rsi > self.config.get('max_rsi', 48):
            return None
        if vix < 10 or vix > 25:
            return None
        
        atm = self.get_atm_strike(spot)
        spread_width = self.config.get('spread_width', 50)
        
        buy_premium = self.estimate_premium(spot, vix, 1.0)
        sell_premium = buy_premium * 0.55
        
        legs = [
            OptionLeg(OptionType.PE, atm, expiry, OrderSide.BUY, entry_price=buy_premium),
            OptionLeg(OptionType.PE, atm - spread_width, expiry, OrderSide.SELL, entry_price=sell_premium)
        ]
        
        return TradeSetup(
            strategy_name="Bear Put Spread",
            direction="BEARISH",
            structure="DEBIT_SPREAD",
            entry_reason=f"Bearish: mom={mom_5:.4f}, RSI={rsi:.1f}, VIX={vix:.1f}",
            legs=legs,
            target_pct=self.config.get('target_pct', 0.5),
            stop_loss_pct=self.config.get('stop_loss_pct', 0.5),
            max_hold_minutes=self.config.get('max_hold_minutes', 45),
            confidence=min(0.8, 0.5 + abs(mom_5) * 50)
        )


class JadeLizardStrategy(BaseStrategy):
    """
    Jade Lizard - Skewed Credit Spread (No Upside Risk)
    
    Structure: Sell OTM Put Spread + Sell far OTM Call
    Entry: Slight bullish bias, RSI > 45, VIX 14-22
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
        
        mom_5 = features.get('momentum_5', 0)
        rsi = features.get('rsi', 50)
        
        if mom_5 < -0.0005:
            return None
        if rsi < 45:
            return None
        if vix < 14 or vix > 22:
            return None
        
        atm = self.get_atm_strike(spot)
        
        put_sell_strike = atm - 100
        put_buy_strike = atm - 150
        call_strike = atm + 200
        
        put_sell = self.estimate_premium(spot, vix, 0.5)
        put_buy = put_sell * 0.4
        call_sell = self.estimate_premium(spot, vix, 0.2)
        
        legs = [
            OptionLeg(OptionType.PE, put_sell_strike, expiry, OrderSide.SELL, entry_price=put_sell),
            OptionLeg(OptionType.PE, put_buy_strike, expiry, OrderSide.BUY, entry_price=put_buy),
            OptionLeg(OptionType.CE, call_strike, expiry, OrderSide.SELL, entry_price=call_sell),
        ]
        
        return TradeSetup(
            strategy_name="Jade Lizard",
            direction="BULLISH",
            structure="JADE_LIZARD",
            entry_reason=f"Bullish bias: mom={mom_5:.4f}, RSI={rsi:.1f}",
            legs=legs,
            target_pct=0.5,
            stop_loss_pct=0.8,
            max_hold_minutes=60,
            confidence=0.55
        )


class RatioSpreadStrategy(BaseStrategy):
    """
    Ratio Spread - Directional with Extra Premium
    
    Structure: Buy 1 ATM + Sell 2 OTM
    Entry: Moderate directional conviction, VIX 14-20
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
        
        mom_5 = features.get('momentum_5', 0)
        rsi = features.get('rsi', 50)
        
        if abs(mom_5) < 0.001:
            return None
        if vix < 14 or vix > 20:
            return None
        
        atm = self.get_atm_strike(spot)
        
        if mom_5 > 0 and rsi > 55:
            buy_premium = self.estimate_premium(spot, vix, 1.2)
            sell_premium = buy_premium * 0.5
            
            legs = [
                OptionLeg(OptionType.CE, atm, expiry, OrderSide.BUY, quantity=1, entry_price=buy_premium),
                OptionLeg(OptionType.CE, atm + 100, expiry, OrderSide.SELL, quantity=2, entry_price=sell_premium),
            ]
            direction = "BULLISH"
            reason = f"Bullish ratio: mom={mom_5:.4f}, RSI={rsi:.1f}"
            
        elif mom_5 < 0 and rsi < 45:
            buy_premium = self.estimate_premium(spot, vix, 1.2)
            sell_premium = buy_premium * 0.5
            
            legs = [
                OptionLeg(OptionType.PE, atm, expiry, OrderSide.BUY, quantity=1, entry_price=buy_premium),
                OptionLeg(OptionType.PE, atm - 100, expiry, OrderSide.SELL, quantity=2, entry_price=sell_premium),
            ]
            direction = "BEARISH"
            reason = f"Bearish ratio: mom={mom_5:.4f}, RSI={rsi:.1f}"
        else:
            return None
        
        return TradeSetup(
            strategy_name="Ratio Spread",
            direction=direction,
            structure="RATIO_SPREAD",
            entry_reason=reason,
            legs=legs,
            target_pct=0.4,
            stop_loss_pct=0.6,
            max_hold_minutes=60,
            confidence=0.55
        )

