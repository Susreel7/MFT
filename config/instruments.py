"""
MFT Trading System - Instrument Configuration
=============================================

Centralized instrument configuration for NIFTY, BANKNIFTY, SENSEX, and FINNIFTY.

Usage:
    from config.instruments import INSTRUMENTS, get_instrument, get_lot_size
    
    # Get specific instrument
    nifty = get_instrument('NIFTY')
    
    # Get lot size
    lot_size = get_lot_size('SENSEX')
    
    # Get all enabled instruments
    enabled = get_enabled_instruments()
"""

from typing import Dict, List, Optional
from datetime import date, datetime, timedelta
from dataclasses import dataclass
from enum import Enum


class Exchange(Enum):
    """Exchange identifiers"""
    NSE = "NSE"
    BSE = "BSE"
    NFO = "NFO"  # NSE F&O
    BFO = "BFO"  # BSE F&O


class ExpiryDay(Enum):
    """Weekly expiry days"""
    MONDAY = 0
    TUESDAY = 1
    WEDNESDAY = 2
    THURSDAY = 3
    FRIDAY = 4


@dataclass
class InstrumentConfig:
    """Configuration for a trading instrument"""
    symbol: str
    exchange: Exchange
    segment: Exchange  # F&O segment
    token: int
    lot_size: int
    tick_size: float
    strike_interval: int
    expiry_day: ExpiryDay
    tradingsymbol_format: str
    options_exchange: Optional[Exchange] = None
    enabled: bool = True
    
    def get_atm_strike(self, spot_price: float) -> int:
        """Get ATM strike for given spot price"""
        return round(spot_price / self.strike_interval) * self.strike_interval
    
    def get_strike_range(self, spot_price: float, num_strikes: int = 10) -> List[int]:
        """Get range of strikes around ATM"""
        atm = self.get_atm_strike(spot_price)
        return [
            atm + (i * self.strike_interval)
            for i in range(-num_strikes, num_strikes + 1)
        ]
    
    def get_next_expiry(self, from_date: date = None) -> date:
        """Get next expiry date"""
        if from_date is None:
            from_date = datetime.now().date()
        
        # Find next occurrence of expiry day
        days_until = (self.expiry_day.value - from_date.weekday()) % 7
        if days_until == 0 and from_date <= datetime.now().date():
            days_until = 7
        
        return from_date + timedelta(days=days_until)
    
    def format_option_symbol(self, strike: int, expiry: date, option_type: str) -> str:
        """Format option trading symbol"""
        expiry_str = expiry.strftime('%y%b').upper()
        return f"{self.symbol}{expiry_str}{strike}{option_type}"


# Instrument configurations
INSTRUMENTS: Dict[str, InstrumentConfig] = {
    'NIFTY': InstrumentConfig(
        symbol='NIFTY',
        exchange=Exchange.NSE,
        segment=Exchange.NFO,
        token=256265,
        lot_size=25,
        tick_size=0.05,
        strike_interval=50,
        expiry_day=ExpiryDay.THURSDAY,
        tradingsymbol_format="NIFTY{expiry}{strike}{type}",
        enabled=True
    ),
    'BANKNIFTY': InstrumentConfig(
        symbol='BANKNIFTY',
        exchange=Exchange.NSE,
        segment=Exchange.NFO,
        token=260105,
        lot_size=15,
        tick_size=0.05,
        strike_interval=100,
        expiry_day=ExpiryDay.WEDNESDAY,
        tradingsymbol_format="BANKNIFTY{expiry}{strike}{type}",
        enabled=True
    ),
    'SENSEX': InstrumentConfig(
        symbol='SENSEX',
        exchange=Exchange.BSE,
        segment=Exchange.BFO,
        token=265,
        lot_size=10,
        tick_size=0.05,
        strike_interval=100,
        expiry_day=ExpiryDay.FRIDAY,
        tradingsymbol_format="SENSEX{expiry}{strike}{type}",
        options_exchange=Exchange.BFO,
        enabled=True
    ),
    'FINNIFTY': InstrumentConfig(
        symbol='FINNIFTY',
        exchange=Exchange.NSE,
        segment=Exchange.NFO,
        token=257801,
        lot_size=25,
        tick_size=0.05,
        strike_interval=50,
        expiry_day=ExpiryDay.TUESDAY,
        tradingsymbol_format="FINNIFTY{expiry}{strike}{type}",
        enabled=False  # Optional - enable if needed
    ),
}

# Tokens for subscription
INSTRUMENT_TOKENS = {
    'NIFTY': 256265,
    'BANKNIFTY': 260105,
    'SENSEX': 265,
    'FINNIFTY': 257801,
    'INDIA_VIX': 264969,
}


def get_instrument(symbol: str) -> Optional[InstrumentConfig]:
    """
    Get instrument configuration by symbol.
    
    Args:
        symbol: Instrument symbol (NIFTY, BANKNIFTY, SENSEX)
    
    Returns:
        InstrumentConfig or None
    """
    return INSTRUMENTS.get(symbol.upper())


def get_lot_size(symbol: str) -> int:
    """
    Get lot size for instrument.
    
    Args:
        symbol: Instrument symbol
    
    Returns:
        Lot size (default 1 if not found)
    """
    instrument = get_instrument(symbol)
    return instrument.lot_size if instrument else 1


def get_strike_interval(symbol: str) -> int:
    """
    Get strike interval for instrument.
    
    Args:
        symbol: Instrument symbol
    
    Returns:
        Strike interval (default 50 if not found)
    """
    instrument = get_instrument(symbol)
    return instrument.strike_interval if instrument else 50


def get_expiry_day(symbol: str) -> ExpiryDay:
    """
    Get expiry day for instrument.
    
    Args:
        symbol: Instrument symbol
    
    Returns:
        Expiry day enum
    """
    instrument = get_instrument(symbol)
    return instrument.expiry_day if instrument else ExpiryDay.THURSDAY


def get_enabled_instruments() -> List[str]:
    """
    Get list of enabled instrument symbols.
    
    Returns:
        List of enabled instrument symbols
    """
    return [symbol for symbol, config in INSTRUMENTS.items() if config.enabled]


def get_all_tokens() -> List[int]:
    """
    Get all instrument tokens for subscription.
    
    Returns:
        List of instrument tokens
    """
    tokens = []
    for config in INSTRUMENTS.values():
        if config.enabled:
            tokens.append(config.token)
    
    # Always include VIX
    tokens.append(INSTRUMENT_TOKENS['INDIA_VIX'])
    
    return tokens


def is_expiry_day(symbol: str, check_date: date = None) -> bool:
    """
    Check if given date is expiry day for instrument.
    
    Args:
        symbol: Instrument symbol
        check_date: Date to check (default today)
    
    Returns:
        True if it's expiry day
    """
    if check_date is None:
        check_date = datetime.now().date()
    
    instrument = get_instrument(symbol)
    if not instrument:
        return False
    
    return check_date.weekday() == instrument.expiry_day.value


def get_options_exchange(symbol: str) -> str:
    """
    Get options exchange for instrument.
    
    Args:
        symbol: Instrument symbol
    
    Returns:
        Exchange name (NFO or BFO)
    """
    instrument = get_instrument(symbol)
    if instrument and instrument.options_exchange:
        return instrument.options_exchange.value
    if instrument:
        return instrument.segment.value
    return "NFO"


# Mapping of expiry days to instruments
EXPIRY_DAY_INSTRUMENTS = {
    ExpiryDay.MONDAY: [],
    ExpiryDay.TUESDAY: ['FINNIFTY'],
    ExpiryDay.WEDNESDAY: ['BANKNIFTY'],
    ExpiryDay.THURSDAY: ['NIFTY'],
    ExpiryDay.FRIDAY: ['SENSEX'],
}


def get_expiring_today() -> List[str]:
    """
    Get instruments expiring today.
    
    Returns:
        List of instrument symbols expiring today
    """
    today = datetime.now().date()
    weekday = ExpiryDay(today.weekday())
    return [
        symbol for symbol in EXPIRY_DAY_INSTRUMENTS.get(weekday, [])
        if symbol in get_enabled_instruments()
    ]

