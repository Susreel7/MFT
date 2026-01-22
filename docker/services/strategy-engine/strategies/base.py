"""
MFT Trading System - Base Strategy Classes
==========================================

Core data structures and base strategy class.
"""

from dataclasses import dataclass, field
from datetime import datetime, date
from typing import Dict, List, Optional
from enum import Enum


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
    
    def get_symbol(self, underlying: str = "NIFTY") -> str:
        """Generate trading symbol"""
        expiry_str = self.expiry.strftime('%y%b').upper()
        return f"{underlying}{expiry_str}{self.strike}{self.option_type.value}"
    
    def get_pnl(self) -> float:
        """Calculate P&L for this leg"""
        multiplier = self.quantity * self.lot_size
        if self.side == OrderSide.BUY:
            return (self.exit_price - self.entry_price) * multiplier
        return (self.entry_price - self.exit_price) * multiplier


@dataclass
class TradeSetup:
    """Trade setup returned by strategy"""
    strategy_name: str
    direction: str  # BULLISH, BEARISH, NEUTRAL
    structure: str  # DEBIT_SPREAD, CREDIT_SPREAD, IRON_CONDOR, etc.
    entry_reason: str
    legs: List[OptionLeg] = field(default_factory=list)
    target_pct: float = 0.5
    stop_loss_pct: float = 0.5
    max_hold_minutes: int = 60
    confidence: float = 0.5
    
    def get_max_risk(self) -> float:
        """Calculate maximum risk for position sizing"""
        net_debit = sum(
            l.entry_price * l.quantity * l.lot_size 
            for l in self.legs if l.side == OrderSide.BUY
        )
        return net_debit if self.structure in ['DEBIT_SPREAD', 'NAKED_LONG', 'LONG_STRADDLE'] else 2000


class BaseStrategy:
    """Abstract base class for all strategies"""
    
    def __init__(self, config: Dict = None, context=None):
        self.config = config or {}
        self.context = context
        self.name = self.__class__.__name__
        self.enabled = True
        self.daily_trades = 0
        self.daily_pnl = 0.0
        self.position = None  # Current position tracking
    
    def check_entry(self, timestamp: datetime, features: Dict, 
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        """Check if entry conditions are met - Override in subclass"""
        raise NotImplementedError
    
    def check_exit(self, position: Dict, timestamp: datetime, 
                  features: Dict, spot: float) -> Optional[str]:
        """Check if exit conditions are met - Override or use default"""
        return self._default_exit_check(position, timestamp, features, spot)
    
    def _default_exit_check(self, position: Dict, timestamp: datetime,
                           features: Dict, spot: float) -> Optional[str]:
        """Default exit logic"""
        setup = position.get('setup')
        if not setup:
            return None
        
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        spot_change_pct = abs(spot - position['spot_at_entry']) / position['spot_at_entry']
        
        # Time stop
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        
        # EOD exit
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        
        # Breakout exit for neutral strategies
        if setup.structure in ['IRON_CONDOR', 'SHORT_STRANGLE', 'IRON_BUTTERFLY']:
            if spot_change_pct > 0.005:
                return 'BREAKOUT_EXIT'
        
        # Momentum reversal for directional
        mom_5 = features.get('momentum_5', 0)
        if setup.direction == 'BULLISH' and mom_5 < -0.002:
            return 'MOMENTUM_REVERSAL'
        if setup.direction == 'BEARISH' and mom_5 > 0.002:
            return 'MOMENTUM_REVERSAL'
        
        return None
    
    def get_atm_strike(self, spot: float, step: int = 50) -> int:
        """Get ATM strike rounded to nearest step"""
        return round(spot / step) * step
    
    def estimate_premium(self, spot: float, vix: float, 
                        moneyness: float = 1.0) -> float:
        """Estimate option premium based on spot, VIX and moneyness"""
        base_premium = spot * 0.01 * (vix / 15)
        return base_premium * moneyness
    
    def reset_daily(self):
        """Reset daily counters"""
        self.daily_trades = 0
        self.daily_pnl = 0.0
    
    def can_trade(self, timestamp: datetime) -> bool:
        """Check if strategy can trade"""
        if not self.enabled:
            return False
        
        max_trades = self.config.get('max_daily_trades', 3)
        if self.daily_trades >= max_trades:
            return False
        
        max_loss = self.config.get('max_daily_loss', -5000)
        if self.daily_pnl <= max_loss:
            return False
        
        # Trading hours check
        hour, minute = timestamp.hour, timestamp.minute
        if hour < 9 or (hour == 9 and minute < 20):
            return False
        if hour > 15 or (hour == 15 and minute > 15):
            return False
        
        return True

