"""
MFT Trading System - Strategy Framework
========================================

Base classes and structures for option trading strategies.

Components:
- TradeSetup: Complete trade configuration
- SpreadLeg: Individual option leg
- BaseStrategy: Abstract strategy base class
- StrategyContext: Redis-based data access

Risk Controls:
- Time-based trading windows
- Daily trade limits
- Daily P&L limits
- VIX-based filters
- Position sizing

Usage:
    class MyStrategy(BaseStrategy):
        def check_entry(self, features, prediction):
            # Return TradeSetup if entry conditions met
            pass
        
        def check_exit(self, features, position):
            # Return exit reason if should exit
            pass
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from enum import Enum
from datetime import datetime, time as dt_time
import time
import json
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# =============================================================================
# ENUMS
# =============================================================================

class Direction(Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class StructureType(Enum):
    DEBIT_SPREAD = "DEBIT_SPREAD"       # Buy spread (limited risk/reward)
    CREDIT_SPREAD = "CREDIT_SPREAD"     # Sell spread (premium collection)
    STRADDLE = "STRADDLE"               # ATM CE + PE
    STRANGLE = "STRANGLE"               # OTM CE + PE
    IRON_CONDOR = "IRON_CONDOR"         # 4-leg neutral
    BUTTERFLY = "BUTTERFLY"             # 3-strike structure
    NAKED_OPTION = "NAKED_OPTION"       # Single leg (high risk)


class OptionType(Enum):
    CE = "CE"
    PE = "PE"


class Action(Enum):
    BUY = "BUY"
    SELL = "SELL"


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class SpreadLeg:
    """Individual option leg in a spread"""
    strike: int
    option_type: str          # CE or PE
    action: str               # BUY or SELL
    quantity: int
    price: float = 0.0
    iv: float = 0.0
    delta: float = 0.0
    theta: float = 0.0
    instrument_token: int = 0  # Kite instrument token for real-time subscription
    expiry: str = ""          # Expiry date (YYYY-MM-DD format)
    symbol: str = ""          # Underlying symbol (NIFTY, BANKNIFTY)
    
    def to_dict(self) -> Dict:
        return {
            'strike': self.strike,
            'option_type': self.option_type,
            'action': self.action,
            'quantity': self.quantity,
            'price': self.price,
            'iv': self.iv,
            'delta': self.delta,
            'theta': self.theta,
            'instrument_token': self.instrument_token,
            'expiry': self.expiry,
            'symbol': self.symbol
        }
    
    @property
    def is_buy(self) -> bool:
        return self.action == Action.BUY.value or self.action == 'BUY'
    
    @property
    def is_sell(self) -> bool:
        return self.action == Action.SELL.value or self.action == 'SELL'
    
    @property
    def premium(self) -> float:
        """Premium paid (positive) or received (negative)"""
        if self.is_buy:
            return self.price * self.quantity
        else:
            return -self.price * self.quantity


@dataclass
class TradeSetup:
    """Complete trade setup with all parameters"""
    strategy_id: str
    instrument: str               # NIFTY or BANKNIFTY
    direction: str                # BULLISH or BEARISH
    structure: str                # DEBIT_SPREAD, CREDIT_SPREAD, etc.
    legs: List[Dict]              # List of leg dictionaries
    entry_price: float            # Net debit (positive) or credit (negative)
    stop_loss: float              # Stop loss level (in ₹ or %)
    target: float                 # Target level (in ₹ or %)
    max_loss: float               # Maximum loss in ₹
    max_profit: float             # Maximum profit in ₹
    confidence: float             # 0-1 confidence score
    reason: str                   # Human-readable entry reason
    
    # Additional fields
    timestamp: int = 0
    expiry: str = ""
    spot_price: float = 0.0
    vix_at_entry: float = 0.0
    regime: str = ""
    
    def __post_init__(self):
        if self.timestamp == 0:
            self.timestamp = int(datetime.now().timestamp() * 1000)
    
    def to_dict(self) -> Dict:
        return {
            'strategy_id': self.strategy_id,
            'instrument': self.instrument,
            'direction': self.direction,
            'structure': self.structure,
            'legs': self.legs,
            'entry_price': self.entry_price,
            'stop_loss': self.stop_loss,
            'target': self.target,
            'max_loss': self.max_loss,
            'max_profit': self.max_profit,
            'confidence': self.confidence,
            'reason': self.reason,
            'timestamp': self.timestamp,
            'expiry': self.expiry,
            'spot_price': self.spot_price,
            'vix_at_entry': self.vix_at_entry,
            'regime': self.regime
        }
    
    @property
    def risk_reward_ratio(self) -> float:
        """Calculate risk/reward ratio"""
        if self.max_loss == 0:
            return float('inf')
        return abs(self.max_profit / self.max_loss)
    
    def validate(self) -> tuple:
        """Validate trade setup, return (is_valid, reason)"""
        # Check required fields
        if not self.instrument:
            return False, "Missing instrument"
        if not self.legs:
            return False, "No legs defined"
        if self.max_loss <= 0 and self.max_loss != float('inf'):
            return False, "Invalid max_loss"
        if self.confidence < 0 or self.confidence > 1:
            return False, "Invalid confidence"
        
        # Check risk/reward (skip for undefined risk strategies like naked strangles)
        if self.max_loss != float('inf') and self.risk_reward_ratio < 0.5:
            return False, f"Poor risk/reward ratio: {self.risk_reward_ratio:.2f}"
        
        return True, "Valid"


@dataclass
class Position:
    """Active position tracking"""
    trade_setup: TradeSetup
    entry_time: datetime
    current_price: float = 0.0
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0
    status: str = "OPEN"  # OPEN, CLOSED, PARTIAL
    
    # Tracking
    highest_pnl: float = 0.0
    lowest_pnl: float = 0.0
    
    def update_pnl(self, current_price: float):
        """Update P&L tracking"""
        self.current_price = current_price
        self.unrealized_pnl = current_price - self.trade_setup.entry_price
        
        # Track high/low water marks
        self.highest_pnl = max(self.highest_pnl, self.unrealized_pnl)
        self.lowest_pnl = min(self.lowest_pnl, self.unrealized_pnl)


# =============================================================================
# BASE STRATEGY
# =============================================================================

class BaseStrategy(ABC):
    """
    Abstract base class for all trading strategies.
    
    Implement check_entry() and check_exit() in subclasses.
    """
    
    # Default lot sizes
    LOT_SIZES = {
        'NIFTY': 25,
        'BANKNIFTY': 15,
        'FINNIFTY': 25,
    }
    
    # Strike intervals
    STRIKE_INTERVALS = {
        'NIFTY': 50,
        'BANKNIFTY': 100,
        'FINNIFTY': 50,
    }
    
    def __init__(self, config: Dict = None):
        self.config = config or {}
        
        # Strategy identification
        self.strategy_id = self.config.get('strategy_id', self.__class__.__name__)
        self.name = self.config.get('name', self.strategy_id)
        
        # Current state
        self.position: Optional[Position] = None
        self.daily_trades: int = 0
        self.daily_pnl: float = 0.0
        
        # Risk parameters (configurable)
        self.max_daily_trades = self.config.get('max_daily_trades', 3)
        self.max_daily_loss = self.config.get('max_daily_loss', -3000)  # ₹
        self.max_position_loss = self.config.get('max_position_loss', -2000)  # ₹
        self.max_vix = self.config.get('max_vix', 25)
        
        # Time windows
        self.no_trade_first_minutes = self.config.get('no_trade_first_minutes', 10)
        self.no_trade_last_minutes = self.config.get('no_trade_last_minutes', 45)
        
        # Default instrument
        self.default_instrument = self.config.get('instrument', 'NIFTY')
        
        logger.info(f"Initialized strategy: {self.name}")
    
    @abstractmethod
    def check_entry(self, features: Dict, prediction: Dict) -> Optional[TradeSetup]:
        """
        Check if entry conditions are met.
        
        Args:
            features: Current market features from Feature Engine
            prediction: ML predictions from Prediction Engine
        
        Returns:
            TradeSetup if entry conditions met, else None
        """
        pass
    
    @abstractmethod
    def check_exit(self, features: Dict, position: Dict) -> Optional[str]:
        """
        Check if exit conditions are met.
        
        Args:
            features: Current market features
            position: Current position details
        
        Returns:
            Exit reason string if should exit, else None
        """
        pass
    
    def can_trade(self, features: Dict) -> tuple:
        """
        Pre-flight checks before any trade.
        
        Returns:
            (can_trade: bool, reason: str)
        """
        # Time check - first N minutes
        minutes_since_open = features.get('minutes_since_open', 0)
        if minutes_since_open < self.no_trade_first_minutes:
            return False, f"Too early: {minutes_since_open} min since open"
        
        # Time check - last N minutes
        minutes_to_close = features.get('minutes_to_close', 375)
        if minutes_to_close < self.no_trade_last_minutes:
            return False, f"Too late: {minutes_to_close} min to close"
        
        # Daily trade limit
        if self.daily_trades >= self.max_daily_trades:
            return False, f"Daily trade limit reached: {self.daily_trades}"
        
        # Daily P&L limit
        if self.daily_pnl <= self.max_daily_loss:
            return False, f"Daily loss limit reached: ₹{self.daily_pnl}"
        
        # VIX check - don't trade in extreme fear
        vix_level = features.get('vix_level', 15)
        if vix_level > self.max_vix:
            return False, f"VIX too high: {vix_level}"
        
        # Already in position
        if self.position is not None and self.position.status == "OPEN":
            return False, "Already in position"
        
        return True, "OK"
    
    def get_lot_size(self, instrument: str = None) -> int:
        """Get lot size for instrument"""
        instrument = instrument or self.default_instrument
        return self.LOT_SIZES.get(instrument, 25)
    
    def get_strike_interval(self, instrument: str = None) -> int:
        """Get strike interval for instrument"""
        instrument = instrument or self.default_instrument
        return self.STRIKE_INTERVALS.get(instrument, 50)
    
    def find_atm_strike(self, spot: float, instrument: str = None) -> int:
        """Find ATM strike for given spot price"""
        interval = self.get_strike_interval(instrument)
        return round(spot / interval) * interval
    
    def find_strikes_around_atm(
        self, 
        spot: float, 
        num_strikes: int = 5,
        instrument: str = None
    ) -> List[int]:
        """Find N strikes around ATM"""
        atm = self.find_atm_strike(spot, instrument)
        interval = self.get_strike_interval(instrument)
        
        strikes = []
        for i in range(-num_strikes, num_strikes + 1):
            strikes.append(atm + i * interval)
        
        return strikes
    
    def on_trade_entry(self, trade_setup: TradeSetup):
        """Called when trade is entered"""
        self.position = Position(
            trade_setup=trade_setup,
            entry_time=datetime.now()
        )
        self.daily_trades += 1
        logger.info(f"[{self.name}] Entered trade: {trade_setup.reason}")
    
    def on_trade_exit(self, reason: str, pnl: float):
        """Called when trade is exited"""
        if self.position:
            self.position.status = "CLOSED"
            self.position.realized_pnl = pnl
        
        self.daily_pnl += pnl
        self.position = None
        
        logger.info(f"[{self.name}] Exited trade: {reason}, P&L: ₹{pnl:.2f}")
    
    def reset_daily(self):
        """Reset daily counters (call at day start)"""
        self.daily_trades = 0
        self.daily_pnl = 0.0
        logger.info(f"[{self.name}] Daily counters reset")


# =============================================================================
# SPREAD CREATORS
# =============================================================================

def create_bull_call_spread(
    spot: float,
    strikes: List[int],
    prices: Dict[str, float],
    lot_size: int = 25,
    spread_width: int = 50
) -> List[SpreadLeg]:
    """
    Create bullish debit call spread.
    
    Buy ATM CE, Sell OTM CE.
    Max profit = Spread width - Net debit
    Max loss = Net debit
    """
    # Find ATM strike
    atm_strike = min(strikes, key=lambda x: abs(x - spot))
    otm_strike = atm_strike + spread_width
    
    if otm_strike not in strikes:
        # Find next available strike
        otm_strike = min([s for s in strikes if s > atm_strike], default=atm_strike + spread_width)
    
    atm_price = prices.get(f'{atm_strike}CE', 0)
    otm_price = prices.get(f'{otm_strike}CE', 0)
    
    return [
        SpreadLeg(atm_strike, 'CE', 'BUY', lot_size, atm_price),
        SpreadLeg(otm_strike, 'CE', 'SELL', lot_size, otm_price)
    ]


def create_bear_put_spread(
    spot: float,
    strikes: List[int],
    prices: Dict[str, float],
    lot_size: int = 25,
    spread_width: int = 50
) -> List[SpreadLeg]:
    """
    Create bearish debit put spread.
    
    Buy ATM PE, Sell OTM PE.
    Max profit = Spread width - Net debit
    Max loss = Net debit
    """
    atm_strike = min(strikes, key=lambda x: abs(x - spot))
    otm_strike = atm_strike - spread_width
    
    if otm_strike not in strikes:
        otm_strike = max([s for s in strikes if s < atm_strike], default=atm_strike - spread_width)
    
    atm_price = prices.get(f'{atm_strike}PE', 0)
    otm_price = prices.get(f'{otm_strike}PE', 0)
    
    return [
        SpreadLeg(atm_strike, 'PE', 'BUY', lot_size, atm_price),
        SpreadLeg(otm_strike, 'PE', 'SELL', lot_size, otm_price)
    ]


def create_bull_put_spread(
    spot: float,
    strikes: List[int],
    prices: Dict[str, float],
    lot_size: int = 25,
    spread_width: int = 100,
    otm_distance: int = 200
) -> List[SpreadLeg]:
    """
    Create bullish credit put spread (Bull Put).
    
    Sell OTM PE, Buy further OTM PE.
    Max profit = Net credit
    Max loss = Spread width - Net credit
    """
    atm_strike = min(strikes, key=lambda x: abs(x - spot))
    short_strike = atm_strike - otm_distance
    long_strike = short_strike - spread_width
    
    short_price = prices.get(f'{short_strike}PE', 0)
    long_price = prices.get(f'{long_strike}PE', 0)
    
    return [
        SpreadLeg(short_strike, 'PE', 'SELL', lot_size, short_price),
        SpreadLeg(long_strike, 'PE', 'BUY', lot_size, long_price)
    ]


def create_bear_call_spread(
    spot: float,
    strikes: List[int],
    prices: Dict[str, float],
    lot_size: int = 25,
    spread_width: int = 100,
    otm_distance: int = 200
) -> List[SpreadLeg]:
    """
    Create bearish credit call spread (Bear Call).
    
    Sell OTM CE, Buy further OTM CE.
    Max profit = Net credit
    Max loss = Spread width - Net credit
    """
    atm_strike = min(strikes, key=lambda x: abs(x - spot))
    short_strike = atm_strike + otm_distance
    long_strike = short_strike + spread_width
    
    short_price = prices.get(f'{short_strike}CE', 0)
    long_price = prices.get(f'{long_strike}CE', 0)
    
    return [
        SpreadLeg(short_strike, 'CE', 'SELL', lot_size, short_price),
        SpreadLeg(long_strike, 'CE', 'BUY', lot_size, long_price)
    ]


def create_iron_condor(
    spot: float,
    strikes: List[int],
    prices: Dict[str, float],
    lot_size: int = 25,
    wing_width: int = 100,
    otm_distance: int = 300
) -> List[SpreadLeg]:
    """
    Create Iron Condor (neutral strategy).
    
    Sell OTM CE + Buy further OTM CE
    Sell OTM PE + Buy further OTM PE
    """
    atm_strike = min(strikes, key=lambda x: abs(x - spot))
    
    # Call side
    short_ce = atm_strike + otm_distance
    long_ce = short_ce + wing_width
    
    # Put side
    short_pe = atm_strike - otm_distance
    long_pe = short_pe - wing_width
    
    return [
        SpreadLeg(short_ce, 'CE', 'SELL', lot_size, prices.get(f'{short_ce}CE', 0)),
        SpreadLeg(long_ce, 'CE', 'BUY', lot_size, prices.get(f'{long_ce}CE', 0)),
        SpreadLeg(short_pe, 'PE', 'SELL', lot_size, prices.get(f'{short_pe}PE', 0)),
        SpreadLeg(long_pe, 'PE', 'BUY', lot_size, prices.get(f'{long_pe}PE', 0))
    ]


def create_straddle(
    spot: float,
    strikes: List[int],
    prices: Dict[str, float],
    lot_size: int = 25,
    is_short: bool = True
) -> List[SpreadLeg]:
    """
    Create ATM Straddle.
    
    Short straddle: Sell ATM CE + Sell ATM PE (collect premium)
    Long straddle: Buy ATM CE + Buy ATM PE (pay premium)
    """
    atm_strike = min(strikes, key=lambda x: abs(x - spot))
    action = 'SELL' if is_short else 'BUY'
    
    return [
        SpreadLeg(atm_strike, 'CE', action, lot_size, prices.get(f'{atm_strike}CE', 0)),
        SpreadLeg(atm_strike, 'PE', action, lot_size, prices.get(f'{atm_strike}PE', 0))
    ]


def create_strangle(
    spot: float,
    strikes: List[int],
    prices: Dict[str, float],
    lot_size: int = 25,
    otm_distance: int = 200,
    is_short: bool = True
) -> List[SpreadLeg]:
    """
    Create OTM Strangle.
    
    Short strangle: Sell OTM CE + Sell OTM PE (collect premium)
    Long strangle: Buy OTM CE + Buy OTM PE (pay premium)
    """
    atm_strike = min(strikes, key=lambda x: abs(x - spot))
    ce_strike = atm_strike + otm_distance
    pe_strike = atm_strike - otm_distance
    action = 'SELL' if is_short else 'BUY'
    
    return [
        SpreadLeg(ce_strike, 'CE', action, lot_size, prices.get(f'{ce_strike}CE', 0)),
        SpreadLeg(pe_strike, 'PE', action, lot_size, prices.get(f'{pe_strike}PE', 0))
    ]


def calculate_spread_metrics(legs: List[SpreadLeg]) -> Dict:
    """Calculate spread metrics from legs"""
    net_premium = sum(leg.premium for leg in legs)
    
    buy_legs = [l for l in legs if l.is_buy]
    sell_legs = [l for l in legs if l.is_sell]
    
    total_buy = sum(l.price * l.quantity for l in buy_legs)
    total_sell = sum(l.price * l.quantity for l in sell_legs)
    
    # Determine spread width (for spreads)
    strikes = sorted(set(l.strike for l in legs))
    spread_width = max(strikes) - min(strikes) if len(strikes) > 1 else 0
    
    # Max profit/loss depends on structure
    if net_premium > 0:  # Net credit
        max_profit = net_premium
        max_loss = spread_width * legs[0].quantity - net_premium if spread_width > 0 else float('inf')
    else:  # Net debit
        max_loss = abs(net_premium)
        max_profit = spread_width * legs[0].quantity - max_loss if spread_width > 0 else float('inf')
    
    return {
        'net_premium': net_premium,
        'is_credit': net_premium > 0,
        'total_buy': total_buy,
        'total_sell': total_sell,
        'spread_width': spread_width,
        'max_profit': max_profit,
        'max_loss': max_loss,
        'risk_reward': max_profit / max_loss if max_loss > 0 else float('inf')
    }


# =============================================================================
# STRATEGY CONTEXT
# =============================================================================

class StrategyContext:
    """
    Context for strategy execution.
    Provides access to market data via Redis.
    Supports both sync and async Redis clients.
    """
    
    def __init__(self, redis_client=None):
        self.redis = redis_client
        self._cache = {}  # Cache for sync access
        self._cache_ttl = 1.0  # Cache TTL in seconds
        self._cache_times = {}
    
    async def get_features_async(self, instrument: str) -> Dict:
        """Get latest features from Feature Engine (async version)"""
        if self.redis is None:
            return {}
        
        try:
            data = await self.redis.get(f'mft:features:{instrument}')
            result = json.loads(data) if data else {}
            # Update cache for sync access
            self._cache[f'features:{instrument}'] = result
            self._cache_times[f'features:{instrument}'] = time.time()
            return result
        except Exception as e:
            logger.warning(f"Failed to get features: {e}")
            return {}
    
    async def get_prediction_async(self, instrument: str) -> Dict:
        """Get latest prediction from Prediction Engine (async version)"""
        if self.redis is None:
            return {}
        
        try:
            data = await self.redis.get(f'mft:predictions:{instrument}')
            result = json.loads(data) if data else {}
            # Update cache for sync access
            self._cache[f'predictions:{instrument}'] = result
            self._cache_times[f'predictions:{instrument}'] = time.time()
            return result
        except Exception as e:
            logger.warning(f"Failed to get prediction: {e}")
            return {}
    
    def get_features(self, instrument: str) -> Dict:
        """Get latest features from cache (sync version)"""
        cache_key = f'features:{instrument}'
        cache_time = self._cache_times.get(cache_key, 0)
        if time.time() - cache_time < self._cache_ttl:
            return self._cache.get(cache_key, {})
        return {}
    
    def get_prediction(self, instrument: str) -> Dict:
        """Get latest prediction from cache (sync version)"""
        cache_key = f'predictions:{instrument}'
        cache_time = self._cache_times.get(cache_key, 0)
        if time.time() - cache_time < self._cache_ttl:
            return self._cache.get(cache_key, {})
        return {}
    
    def get_option_chain(self, symbol: str) -> Dict:
        """Get current option chain"""
        if self.redis is None:
            return {}
        
        try:
            data = self.redis.get(f'mft:optionchain:{symbol}')
            return json.loads(data) if data else {}
        except Exception as e:
            logger.warning(f"Failed to get option chain: {e}")
            return {}
    
    def get_position(self) -> Optional[Dict]:
        """Get current open position"""
        if self.redis is None:
            return None
        
        try:
            data = self.redis.get('mft:position:current')
            return json.loads(data) if data else None
        except Exception as e:
            logger.warning(f"Failed to get position: {e}")
            return None
    
    def set_position(self, position: Dict):
        """Store current position"""
        if self.redis is None:
            return
        
        try:
            self.redis.set('mft:position:current', json.dumps(position))
        except Exception as e:
            logger.warning(f"Failed to set position: {e}")
    
    def get_spot_price(self, instrument: str) -> float:
        """Get current spot price"""
        features = self.get_features(instrument)
        return features.get('last_price', features.get('close', 0))
    
    def get_vix(self) -> float:
        """Get current VIX level"""
        features = self.get_features('NIFTY')
        return features.get('vix_level', 15)
    
    def is_market_open(self) -> bool:
        """Check if market is currently open"""
        now = datetime.now()
        
        # Weekends
        if now.weekday() >= 5:
            return False
        
        # Trading hours: 9:15 AM to 3:30 PM IST
        market_open = dt_time(9, 15)
        market_close = dt_time(15, 30)
        current_time = now.time()
        
        return market_open <= current_time <= market_close
    
    def get_minutes_since_open(self) -> int:
        """Get minutes since market open"""
        now = datetime.now()
        market_open = datetime(now.year, now.month, now.day, 9, 15)
        
        if now < market_open:
            return 0
        
        return int((now - market_open).total_seconds() / 60)
    
    def get_minutes_to_close(self) -> int:
        """Get minutes until market close"""
        now = datetime.now()
        market_close = datetime(now.year, now.month, now.day, 15, 30)
        
        if now > market_close:
            return 0
        
        return int((market_close - now).total_seconds() / 60)

