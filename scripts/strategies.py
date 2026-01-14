#!/usr/bin/env python3
"""
MFT Trading System - Options Trading Strategies
================================================

Comprehensive collection of institutional-grade options strategies:

1. BULL_CALL_SPREAD - Bullish debit spread
2. BEAR_PUT_SPREAD - Bearish debit spread  
3. IRON_CONDOR - Range-bound premium collection
4. IRON_BUTTERFLY - ATM premium collection
5. LONG_STRADDLE - Volatility breakout
6. SHORT_STRANGLE - OTM premium selling
7. JADE_LIZARD - Skewed credit spread
8. RATIO_SPREAD - Directional with hedge
9. CALENDAR_SPREAD - Time decay play
10. OPENING_RANGE_BREAKOUT - 9:20 AM strategy
11. EXPIRY_THETA - Weekly expiry decay
12. VIX_SPIKE_REVERSION - Fear spike fade
13. MOMENTUM_SCALP - Quick directional
14. PCR_EXTREME - Put-Call ratio based
"""

from dataclasses import dataclass, field
from datetime import datetime, date
from typing import Dict, List, Optional, Tuple
from enum import Enum
import math


class OptionType(Enum):
    CE = "CE"
    PE = "PE"


class OrderSide(Enum):
    BUY = "BUY"
    SELL = "SELL"


@dataclass
class OptionLeg:
    """Single option leg"""
    option_type: OptionType
    strike: int
    expiry: date
    side: OrderSide
    quantity: int = 1
    lot_size: int = 25
    entry_price: float = 0.0
    exit_price: float = 0.0
    
    def get_symbol(self, underlying: str = "NIFTY") -> str:
        expiry_str = self.expiry.strftime('%y%b').upper()
        return f"{underlying}{expiry_str}{self.strike}{self.option_type.value}"
    
    def get_pnl(self) -> float:
        multiplier = self.quantity * self.lot_size
        if self.side == OrderSide.BUY:
            return (self.exit_price - self.entry_price) * multiplier
        return (self.entry_price - self.exit_price) * multiplier


@dataclass
class TradeSetup:
    """Trade setup returned by strategy"""
    strategy_name: str
    direction: str  # BULLISH, BEARISH, NEUTRAL
    structure: str  # DEBIT_SPREAD, CREDIT_SPREAD, etc.
    entry_reason: str
    legs: List[OptionLeg] = field(default_factory=list)
    target_pct: float = 0.5  # Target as % of max profit
    stop_loss_pct: float = 0.5  # Stop as % of max loss
    max_hold_minutes: int = 60
    confidence: float = 0.5


class BaseStrategy:
    """Base class for all strategies"""
    
    def __init__(self, config: Dict = None):
        self.config = config or {}
        self.name = self.__class__.__name__
    
    def check_entry(self, timestamp: datetime, features: Dict, 
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        raise NotImplementedError
    
    def get_atm_strike(self, spot: float, step: int = 50) -> int:
        return round(spot / step) * step


class BullCallSpreadStrategy(BaseStrategy):
    """
    Bull Call Spread - Bullish debit spread
    Buy ATM CE, Sell OTM CE
    
    Entry: Strong bullish momentum, RSI > 55, VIX normal
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        mom_5 = features.get('momentum_5', 0)
        rsi = features.get('rsi', 50)
        
        # Entry conditions
        if mom_5 < 0.001:
            return None
        if rsi < 52:
            return None
        if vix < 10 or vix > 25:
            return None
        
        atm = self.get_atm_strike(spot)
        spread_width = self.config.get('spread_width', 50)
        
        # Estimate premiums
        buy_premium = spot * 0.012 * (vix / 15)
        sell_premium = buy_premium * 0.55
        
        legs = [
            OptionLeg(OptionType.CE, atm, expiry, OrderSide.BUY, entry_price=buy_premium),
            OptionLeg(OptionType.CE, atm + spread_width, expiry, OrderSide.SELL, entry_price=sell_premium)
        ]
        
        return TradeSetup(
            strategy_name="Bull Call Spread",
            direction="BULLISH",
            structure="DEBIT_SPREAD",
            entry_reason=f"Bullish momentum: mom={mom_5:.4f}, RSI={rsi:.1f}, VIX={vix:.1f}",
            legs=legs,
            target_pct=0.5,
            stop_loss_pct=0.5,
            max_hold_minutes=30,
            confidence=min(0.8, 0.5 + abs(mom_5) * 50)
        )


class BearPutSpreadStrategy(BaseStrategy):
    """
    Bear Put Spread - Bearish debit spread
    Buy ATM PE, Sell OTM PE
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        mom_5 = features.get('momentum_5', 0)
        rsi = features.get('rsi', 50)
        
        if mom_5 > -0.001:
            return None
        if rsi > 48:
            return None
        if vix < 10 or vix > 25:
            return None
        
        atm = self.get_atm_strike(spot)
        spread_width = self.config.get('spread_width', 50)
        
        buy_premium = spot * 0.012 * (vix / 15)
        sell_premium = buy_premium * 0.55
        
        legs = [
            OptionLeg(OptionType.PE, atm, expiry, OrderSide.BUY, entry_price=buy_premium),
            OptionLeg(OptionType.PE, atm - spread_width, expiry, OrderSide.SELL, entry_price=sell_premium)
        ]
        
        return TradeSetup(
            strategy_name="Bear Put Spread",
            direction="BEARISH",
            structure="DEBIT_SPREAD",
            entry_reason=f"Bearish momentum: mom={mom_5:.4f}, RSI={rsi:.1f}, VIX={vix:.1f}",
            legs=legs,
            target_pct=0.5,
            stop_loss_pct=0.5,
            max_hold_minutes=30,
            confidence=min(0.8, 0.5 + abs(mom_5) * 50)
        )


class IronCondorStrategy(BaseStrategy):
    """
    Iron Condor - Range-bound premium collection
    Sell OTM CE + OTM PE, Buy further OTM for protection
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        mom_5 = abs(features.get('momentum_5', 0))
        mom_10 = abs(features.get('momentum_10', 0))
        range_pct = features.get('range_pct', 0.01)
        
        # Need quiet market
        if mom_5 > 0.001:
            return None
        if mom_10 > 0.002:
            return None
        if vix < 13 or vix > 24:
            return None
        if range_pct > 0.008:
            return None
        
        atm = self.get_atm_strike(spot)
        otm_distance = self.config.get('otm_distance', 100)
        wing_width = self.config.get('wing_width', 50)
        
        # Premium estimates
        ce_sell = spot * 0.004 * (vix / 15)
        ce_buy = ce_sell * 0.35
        pe_sell = spot * 0.004 * (vix / 15)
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
            target_pct=0.4,
            stop_loss_pct=0.6,
            max_hold_minutes=60,
            confidence=0.6
        )


class IronButterflyStrategy(BaseStrategy):
    """
    Iron Butterfly - ATM premium collection
    Sell ATM CE + ATM PE, Buy OTM wings
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        # Only on expiry days
        if timestamp.weekday() != 3:  # Thursday
            return None
        
        hour = timestamp.hour
        if hour < 12 or hour > 14:
            return None
        
        mom_5 = abs(features.get('momentum_5', 0))
        if mom_5 > 0.0015:
            return None
        if vix > 18:
            return None
        
        atm = self.get_atm_strike(spot)
        wing_width = 100
        
        # Near-expiry premium
        atm_premium = spot * 0.006 * (vix / 15)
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
            entry_reason=f"Expiry theta: ATM straddle collection, VIX={vix:.1f}",
            legs=legs,
            target_pct=0.5,
            stop_loss_pct=0.5,
            max_hold_minutes=120,
            confidence=0.65
        )


class LongStraddleStrategy(BaseStrategy):
    """
    Long Straddle - Volatility breakout
    Buy ATM CE + ATM PE
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        atr_comp = features.get('atr_compression', 1.0)
        bb_width = features.get('bb_width', 0.02)
        
        # Need volatility compression (squeeze)
        if atr_comp > 0.7:
            return None
        if bb_width > 0.015:
            return None
        if vix > 16:  # Low IV = cheaper straddle
            return None
        
        atm = self.get_atm_strike(spot)
        premium = spot * 0.015 * (vix / 15)
        
        legs = [
            OptionLeg(OptionType.CE, atm, expiry, OrderSide.BUY, entry_price=premium),
            OptionLeg(OptionType.PE, atm, expiry, OrderSide.BUY, entry_price=premium),
        ]
        
        return TradeSetup(
            strategy_name="Long Straddle",
            direction="NEUTRAL",
            structure="LONG_STRADDLE",
            entry_reason=f"Volatility squeeze: ATR_comp={atr_comp:.2f}, BB_width={bb_width:.4f}",
            legs=legs,
            target_pct=0.3,
            stop_loss_pct=0.4,
            max_hold_minutes=60,
            confidence=0.55
        )


class ShortStrangleStrategy(BaseStrategy):
    """
    Short Strangle - OTM premium selling
    Sell OTM CE + OTM PE (NAKED - high risk)
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        mom_5 = abs(features.get('momentum_5', 0))
        mom_10 = abs(features.get('momentum_10', 0))
        
        # Need very quiet market
        if mom_5 > 0.0008:
            return None
        if mom_10 > 0.0015:
            return None
        if vix < 14 or vix > 22:
            return None
        
        atm = self.get_atm_strike(spot)
        otm_distance = 150
        
        ce_premium = spot * 0.003 * (vix / 15)
        pe_premium = spot * 0.003 * (vix / 15)
        
        legs = [
            OptionLeg(OptionType.CE, atm + otm_distance, expiry, OrderSide.SELL, entry_price=ce_premium),
            OptionLeg(OptionType.PE, atm - otm_distance, expiry, OrderSide.SELL, entry_price=pe_premium),
        ]
        
        return TradeSetup(
            strategy_name="Short Strangle",
            direction="NEUTRAL",
            structure="SHORT_STRANGLE",
            entry_reason=f"OTM premium: quiet market, VIX={vix:.1f}",
            legs=legs,
            target_pct=0.5,
            stop_loss_pct=1.0,  # Wide stop due to naked risk
            max_hold_minutes=90,
            confidence=0.5
        )


class JadeLizardStrategy(BaseStrategy):
    """
    Jade Lizard - Skewed credit spread (no upside risk)
    Sell OTM Put Spread + Sell OTM Call
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        mom_5 = features.get('momentum_5', 0)
        rsi = features.get('rsi', 50)
        
        # Slightly bullish bias
        if mom_5 < -0.0005:
            return None
        if rsi < 45:
            return None
        if vix < 14 or vix > 22:
            return None
        
        atm = self.get_atm_strike(spot)
        
        # Put spread
        put_sell_strike = atm - 100
        put_buy_strike = atm - 150
        
        # Naked call far OTM
        call_strike = atm + 200
        
        put_sell = spot * 0.005 * (vix / 15)
        put_buy = put_sell * 0.4
        call_sell = spot * 0.002 * (vix / 15)
        
        legs = [
            OptionLeg(OptionType.PE, put_sell_strike, expiry, OrderSide.SELL, entry_price=put_sell),
            OptionLeg(OptionType.PE, put_buy_strike, expiry, OrderSide.BUY, entry_price=put_buy),
            OptionLeg(OptionType.CE, call_strike, expiry, OrderSide.SELL, entry_price=call_sell),
        ]
        
        return TradeSetup(
            strategy_name="Jade Lizard",
            direction="BULLISH",
            structure="JADE_LIZARD",
            entry_reason=f"Slight bullish: mom={mom_5:.4f}, RSI={rsi:.1f}",
            legs=legs,
            target_pct=0.5,
            stop_loss_pct=0.8,
            max_hold_minutes=60,
            confidence=0.55
        )


class OpeningRangeBreakoutStrategy(BaseStrategy):
    """
    9:20 AM Opening Range Breakout
    Wait for first 15 min range, trade breakout
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        hour = timestamp.hour
        minute = timestamp.minute
        
        # Only between 9:20 and 10:30
        if hour < 9 or (hour == 9 and minute < 20):
            return None
        if hour > 10 or (hour == 10 and minute > 30):
            return None
        
        # Need first 15 min range data
        orb_high = features.get('orb_high', 0)
        orb_low = features.get('orb_low', 0)
        
        if orb_high == 0 or orb_low == 0:
            return None
        
        orb_range = orb_high - orb_low
        
        # Check for breakout
        if spot > orb_high + orb_range * 0.1:
            # Bullish breakout
            atm = self.get_atm_strike(spot)
            premium = spot * 0.01 * (vix / 15)
            
            legs = [
                OptionLeg(OptionType.CE, atm, expiry, OrderSide.BUY, entry_price=premium),
                OptionLeg(OptionType.CE, atm + 50, expiry, OrderSide.SELL, entry_price=premium * 0.6),
            ]
            
            return TradeSetup(
                strategy_name="ORB Bullish",
                direction="BULLISH",
                structure="DEBIT_SPREAD",
                entry_reason=f"ORB breakout above {orb_high:.0f}",
                legs=legs,
                target_pct=0.5,
                stop_loss_pct=0.5,
                max_hold_minutes=45,
                confidence=0.6
            )
        
        elif spot < orb_low - orb_range * 0.1:
            # Bearish breakout
            atm = self.get_atm_strike(spot)
            premium = spot * 0.01 * (vix / 15)
            
            legs = [
                OptionLeg(OptionType.PE, atm, expiry, OrderSide.BUY, entry_price=premium),
                OptionLeg(OptionType.PE, atm - 50, expiry, OrderSide.SELL, entry_price=premium * 0.6),
            ]
            
            return TradeSetup(
                strategy_name="ORB Bearish",
                direction="BEARISH",
                structure="DEBIT_SPREAD",
                entry_reason=f"ORB breakdown below {orb_low:.0f}",
                legs=legs,
                target_pct=0.5,
                stop_loss_pct=0.5,
                max_hold_minutes=45,
                confidence=0.6
            )
        
        return None


class VIXSpikeReversionStrategy(BaseStrategy):
    """
    VIX Spike Mean Reversion
    When VIX spikes, sell premium expecting reversion
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        if vix < 18 or vix > 30:
            return None
        
        rsi = features.get('rsi', 50)
        if rsi > 40:  # Want oversold
            return None
        
        atm = self.get_atm_strike(spot)
        
        # Bull put spread (expect recovery)
        put_sell = atm - 100
        put_buy = atm - 150
        
        sell_premium = spot * 0.006 * (vix / 15)
        buy_premium = sell_premium * 0.45
        
        legs = [
            OptionLeg(OptionType.PE, put_sell, expiry, OrderSide.SELL, entry_price=sell_premium),
            OptionLeg(OptionType.PE, put_buy, expiry, OrderSide.BUY, entry_price=buy_premium),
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


class MomentumScalpStrategy(BaseStrategy):
    """
    Quick momentum scalp with tight stops
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        mom_5 = features.get('momentum_5', 0)
        volume_ratio = features.get('volume_ratio', 1.0)
        
        # Need strong momentum + volume
        if abs(mom_5) < 0.002:
            return None
        if volume_ratio < 1.3:
            return None
        if vix > 22:
            return None
        
        is_bullish = mom_5 > 0
        atm = self.get_atm_strike(spot)
        
        if is_bullish:
            premium = spot * 0.008 * (vix / 15)
            legs = [
                OptionLeg(OptionType.CE, atm, expiry, OrderSide.BUY, entry_price=premium),
            ]
            direction = "BULLISH"
            reason = f"Strong bullish momentum: mom={mom_5:.4f}, vol_ratio={volume_ratio:.2f}"
        else:
            premium = spot * 0.008 * (vix / 15)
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
            target_pct=0.3,
            stop_loss_pct=0.3,
            max_hold_minutes=15,
            confidence=0.6
        )


class PCRExtremeStrategy(BaseStrategy):
    """
    Put-Call Ratio extreme - Contrarian
    High PCR = Bullish, Low PCR = Bearish
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        pcr = features.get('pcr_oi', 1.0)
        
        if pcr < 0.7:
            # Low PCR = Too bullish = Bearish signal
            atm = self.get_atm_strike(spot)
            premium = spot * 0.008 * (vix / 15)
            
            legs = [
                OptionLeg(OptionType.PE, atm, expiry, OrderSide.BUY, entry_price=premium),
                OptionLeg(OptionType.PE, atm - 50, expiry, OrderSide.SELL, entry_price=premium * 0.55),
            ]
            
            return TradeSetup(
                strategy_name="PCR Contrarian",
                direction="BEARISH",
                structure="DEBIT_SPREAD",
                entry_reason=f"Low PCR contrarian: PCR={pcr:.2f} (bearish signal)",
                legs=legs,
                target_pct=0.4,
                stop_loss_pct=0.5,
                max_hold_minutes=60,
                confidence=0.5
            )
        
        elif pcr > 1.4:
            # High PCR = Too bearish = Bullish signal
            atm = self.get_atm_strike(spot)
            premium = spot * 0.008 * (vix / 15)
            
            legs = [
                OptionLeg(OptionType.CE, atm, expiry, OrderSide.BUY, entry_price=premium),
                OptionLeg(OptionType.CE, atm + 50, expiry, OrderSide.SELL, entry_price=premium * 0.55),
            ]
            
            return TradeSetup(
                strategy_name="PCR Contrarian",
                direction="BULLISH",
                structure="DEBIT_SPREAD",
                entry_reason=f"High PCR contrarian: PCR={pcr:.2f} (bullish signal)",
                legs=legs,
                target_pct=0.4,
                stop_loss_pct=0.5,
                max_hold_minutes=60,
                confidence=0.5
            )
        
        return None


class RatioSpreadStrategy(BaseStrategy):
    """
    Ratio Call/Put Spread - Directional with extra premium
    Buy 1 ATM, Sell 2 OTM
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        mom_5 = features.get('momentum_5', 0)
        rsi = features.get('rsi', 50)
        
        if abs(mom_5) < 0.001:
            return None
        if vix < 14 or vix > 20:
            return None
        
        atm = self.get_atm_strike(spot)
        
        if mom_5 > 0 and rsi > 55:
            # Bullish ratio call spread
            buy_premium = spot * 0.012 * (vix / 15)
            sell_premium = buy_premium * 0.5
            
            legs = [
                OptionLeg(OptionType.CE, atm, expiry, OrderSide.BUY, quantity=1, entry_price=buy_premium),
                OptionLeg(OptionType.CE, atm + 100, expiry, OrderSide.SELL, quantity=2, entry_price=sell_premium),
            ]
            
            return TradeSetup(
                strategy_name="Ratio Call Spread",
                direction="BULLISH",
                structure="RATIO_SPREAD",
                entry_reason=f"Bullish ratio: mom={mom_5:.4f}, RSI={rsi:.1f}",
                legs=legs,
                target_pct=0.4,
                stop_loss_pct=0.6,
                max_hold_minutes=60,
                confidence=0.55
            )
        
        elif mom_5 < 0 and rsi < 45:
            # Bearish ratio put spread
            buy_premium = spot * 0.012 * (vix / 15)
            sell_premium = buy_premium * 0.5
            
            legs = [
                OptionLeg(OptionType.PE, atm, expiry, OrderSide.BUY, quantity=1, entry_price=buy_premium),
                OptionLeg(OptionType.PE, atm - 100, expiry, OrderSide.SELL, quantity=2, entry_price=sell_premium),
            ]
            
            return TradeSetup(
                strategy_name="Ratio Put Spread",
                direction="BEARISH",
                structure="RATIO_SPREAD",
                entry_reason=f"Bearish ratio: mom={mom_5:.4f}, RSI={rsi:.1f}",
                legs=legs,
                target_pct=0.4,
                stop_loss_pct=0.6,
                max_hold_minutes=60,
                confidence=0.55
            )
        
        return None


class EODThetaStrategy(BaseStrategy):
    """
    End of Day Theta Collection
    Sell premium late in day for overnight decay
    """
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        hour = timestamp.hour
        minute = timestamp.minute
        
        # Only between 2:30 and 3:15 PM
        if hour < 14 or (hour == 14 and minute < 30):
            return None
        if hour > 15 or (hour == 15 and minute > 15):
            return None
        
        mom_5 = abs(features.get('momentum_5', 0))
        
        if mom_5 > 0.001:
            return None
        if vix < 12 or vix > 20:
            return None
        
        atm = self.get_atm_strike(spot)
        
        ce_premium = spot * 0.003 * (vix / 15)
        pe_premium = spot * 0.003 * (vix / 15)
        
        legs = [
            OptionLeg(OptionType.CE, atm + 100, expiry, OrderSide.SELL, entry_price=ce_premium),
            OptionLeg(OptionType.PE, atm - 100, expiry, OrderSide.SELL, entry_price=pe_premium),
        ]
        
        return TradeSetup(
            strategy_name="EOD Theta",
            direction="NEUTRAL",
            structure="SHORT_STRANGLE",
            entry_reason=f"EOD theta collection at {timestamp.strftime('%H:%M')}",
            legs=legs,
            target_pct=0.6,
            stop_loss_pct=1.0,
            max_hold_minutes=1440,  # Hold overnight
            confidence=0.55
        )


# Strategy Registry
ALL_STRATEGIES = {
    'bull_call_spread': BullCallSpreadStrategy,
    'bear_put_spread': BearPutSpreadStrategy,
    'iron_condor': IronCondorStrategy,
    'iron_butterfly': IronButterflyStrategy,
    'long_straddle': LongStraddleStrategy,
    'short_strangle': ShortStrangleStrategy,
    'jade_lizard': JadeLizardStrategy,
    'orb_breakout': OpeningRangeBreakoutStrategy,
    'vix_spike': VIXSpikeReversionStrategy,
    'momentum_scalp': MomentumScalpStrategy,
    'pcr_extreme': PCRExtremeStrategy,
    'ratio_spread': RatioSpreadStrategy,
    'eod_theta': EODThetaStrategy,
}


def get_all_strategies(config: Dict = None) -> Dict[str, BaseStrategy]:
    """Get all strategy instances"""
    return {name: cls(config) for name, cls in ALL_STRATEGIES.items()}

