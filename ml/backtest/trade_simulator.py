"""
MFT Trading System - Trade Simulator
=====================================

Simulate option trades with realistic assumptions:
- Slippage: 0.5% of option price
- Brokerage: ₹20 per order
- STT: 0.05% on sell side (options)
- Stamp Duty: 0.003% on buy side
- Exchange charges: 0.05%
- GST: 18% on brokerage + exchange charges
- SEBI turnover fee: 0.0001%
"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional
from datetime import datetime
from enum import Enum
import numpy as np


class OrderSide(Enum):
    BUY = "BUY"
    SELL = "SELL"


class PositionType(Enum):
    LONG = "LONG"
    SHORT = "SHORT"


class InstrumentType(Enum):
    CE = "CE"  # Call Option
    PE = "PE"  # Put Option
    FUT = "FUT"  # Future
    EQ = "EQ"  # Equity


@dataclass
class TradeCosts:
    """Breakdown of trade costs"""
    slippage: float = 0.0
    brokerage: float = 0.0
    stt: float = 0.0
    stamp_duty: float = 0.0
    exchange_charges: float = 0.0
    sebi_fee: float = 0.0
    gst: float = 0.0
    total: float = 0.0


@dataclass
class Trade:
    """Represents a single trade"""
    trade_id: str
    timestamp: datetime
    symbol: str
    instrument_type: InstrumentType
    strike: Optional[float]
    expiry: Optional[datetime]
    side: OrderSide
    quantity: int
    entry_price: float
    exit_price: float = 0.0
    exit_timestamp: Optional[datetime] = None
    
    # Costs
    entry_costs: TradeCosts = field(default_factory=TradeCosts)
    exit_costs: TradeCosts = field(default_factory=TradeCosts)
    
    # P&L
    gross_pnl: float = 0.0
    net_pnl: float = 0.0
    total_costs: float = 0.0
    
    # Status
    is_open: bool = True
    
    def to_dict(self) -> Dict:
        """Convert to dictionary"""
        return {
            'trade_id': self.trade_id,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'symbol': self.symbol,
            'instrument_type': self.instrument_type.value,
            'strike': self.strike,
            'expiry': self.expiry.isoformat() if self.expiry else None,
            'side': self.side.value,
            'quantity': self.quantity,
            'entry_price': self.entry_price,
            'exit_price': self.exit_price,
            'exit_timestamp': self.exit_timestamp.isoformat() if self.exit_timestamp else None,
            'gross_pnl': self.gross_pnl,
            'net_pnl': self.net_pnl,
            'total_costs': self.total_costs,
            'pnl': self.net_pnl,  # For metrics compatibility
            'is_open': self.is_open
        }


@dataclass
class Position:
    """Represents an open position"""
    position_id: str
    symbol: str
    instrument_type: InstrumentType
    strike: Optional[float]
    expiry: Optional[datetime]
    position_type: PositionType
    quantity: int
    avg_entry_price: float
    entry_timestamp: datetime
    trades: List[Trade] = field(default_factory=list)
    
    # Current state
    current_price: float = 0.0
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0


class TradeSimulator:
    """
    Simulate trades with realistic costs for Indian markets.
    
    Default costs (as of 2024):
    - Slippage: 0.5% of option price
    - Brokerage: ₹20 per order (flat fee brokers)
    - STT: 0.05% on sell side (options), 0.0125% on futures
    - Stamp Duty: 0.003% on buy side
    - Exchange charges: ~0.05% NSE
    - SEBI: 0.0001%
    - GST: 18% on (brokerage + exchange + SEBI)
    """
    
    # Default cost parameters
    DEFAULT_SLIPPAGE_PCT = 0.005  # 0.5%
    DEFAULT_BROKERAGE = 20.0  # ₹20 per order
    DEFAULT_STT_OPTIONS_SELL = 0.0005  # 0.05% on sell
    DEFAULT_STT_FUTURES = 0.000125  # 0.0125% both sides
    DEFAULT_STAMP_DUTY = 0.00003  # 0.003% on buy
    DEFAULT_EXCHANGE_CHARGES = 0.0005  # 0.05%
    DEFAULT_SEBI_FEE = 0.000001  # 0.0001%
    DEFAULT_GST = 0.18  # 18%
    
    # Lot sizes for Indian index options
    LOT_SIZES = {
        'NIFTY': 25,     # Changed from 50 to 25 in 2023
        'BANKNIFTY': 15, # Changed from 25 to 15 in 2023
        'FINNIFTY': 25,
    }
    
    def __init__(
        self,
        slippage_pct: float = None,
        brokerage_per_order: float = None,
        use_realistic_costs: bool = True
    ):
        """
        Initialize trade simulator.
        
        Args:
            slippage_pct: Slippage as decimal (0.005 = 0.5%)
            brokerage_per_order: Fixed brokerage per order in ₹
            use_realistic_costs: Include all regulatory costs
        """
        self.slippage_pct = slippage_pct or self.DEFAULT_SLIPPAGE_PCT
        self.brokerage = brokerage_per_order or self.DEFAULT_BROKERAGE
        self.use_realistic_costs = use_realistic_costs
        
        # Track all trades and positions
        self.trades: List[Trade] = []
        self.positions: Dict[str, Position] = {}
        self.trade_counter = 0
    
    def calculate_costs(
        self,
        price: float,
        quantity: int,
        side: OrderSide,
        instrument_type: InstrumentType,
        include_slippage: bool = True
    ) -> TradeCosts:
        """
        Calculate all trading costs for an order.
        
        Args:
            price: Order price per unit
            quantity: Number of units
            side: BUY or SELL
            instrument_type: CE, PE, FUT, EQ
            include_slippage: Include slippage in costs
        
        Returns:
            TradeCosts object with breakdown
        """
        costs = TradeCosts()
        turnover = price * quantity
        
        # Slippage
        if include_slippage:
            costs.slippage = turnover * self.slippage_pct
        
        # Brokerage (per order, not per lot)
        costs.brokerage = self.brokerage
        
        if self.use_realistic_costs:
            # STT (only on sell side for options, both sides for futures)
            if instrument_type in [InstrumentType.CE, InstrumentType.PE]:
                if side == OrderSide.SELL:
                    costs.stt = turnover * self.DEFAULT_STT_OPTIONS_SELL
            elif instrument_type == InstrumentType.FUT:
                costs.stt = turnover * self.DEFAULT_STT_FUTURES
            
            # Stamp duty (only on buy side)
            if side == OrderSide.BUY:
                costs.stamp_duty = turnover * self.DEFAULT_STAMP_DUTY
            
            # Exchange charges
            costs.exchange_charges = turnover * self.DEFAULT_EXCHANGE_CHARGES
            
            # SEBI fee
            costs.sebi_fee = turnover * self.DEFAULT_SEBI_FEE
            
            # GST on brokerage + exchange charges + SEBI
            taxable = costs.brokerage + costs.exchange_charges + costs.sebi_fee
            costs.gst = taxable * self.DEFAULT_GST
        
        # Total costs
        costs.total = (
            costs.slippage +
            costs.brokerage +
            costs.stt +
            costs.stamp_duty +
            costs.exchange_charges +
            costs.sebi_fee +
            costs.gst
        )
        
        return costs
    
    def get_execution_price(
        self,
        price: float,
        side: OrderSide,
        bid: float = None,
        ask: float = None
    ) -> float:
        """
        Get execution price after slippage.
        
        If bid/ask available, use mid-point + spread cost.
        Otherwise, apply percentage slippage.
        
        Args:
            price: Reference price (usually LTP)
            side: BUY or SELL
            bid: Best bid price (optional)
            ask: Best ask price (optional)
        
        Returns:
            Execution price after slippage
        """
        if bid is not None and ask is not None:
            # Use spread-based slippage
            if side == OrderSide.BUY:
                # Buy at ask + small slippage
                return ask * (1 + self.slippage_pct / 2)
            else:
                # Sell at bid - small slippage
                return bid * (1 - self.slippage_pct / 2)
        else:
            # Use percentage slippage
            slippage = price * self.slippage_pct
            if side == OrderSide.BUY:
                return price + slippage
            else:
                return price - slippage
    
    def simulate_trade(
        self,
        entry_price: float,
        exit_price: float,
        quantity: int,
        is_buy: bool,
        symbol: str = "NIFTY",
        instrument_type: InstrumentType = InstrumentType.CE,
        strike: float = None,
        expiry: datetime = None,
        entry_timestamp: datetime = None,
        exit_timestamp: datetime = None,
        entry_bid: float = None,
        entry_ask: float = None,
        exit_bid: float = None,
        exit_ask: float = None
    ) -> Trade:
        """
        Simulate a complete trade (entry + exit).
        
        Args:
            entry_price: Entry price per unit
            exit_price: Exit price per unit
            quantity: Number of units (not lots)
            is_buy: True for long trade, False for short
            symbol: Underlying symbol
            instrument_type: CE, PE, FUT, EQ
            strike: Option strike price
            expiry: Option expiry date
            entry_timestamp: Entry time
            exit_timestamp: Exit time
            entry_bid/ask: Optional bid-ask for entry
            exit_bid/ask: Optional bid-ask for exit
        
        Returns:
            Trade object with all details
        """
        self.trade_counter += 1
        trade_id = f"T{self.trade_counter:06d}"
        
        entry_side = OrderSide.BUY if is_buy else OrderSide.SELL
        exit_side = OrderSide.SELL if is_buy else OrderSide.BUY
        
        # Calculate execution prices with slippage
        actual_entry = self.get_execution_price(
            entry_price, entry_side, entry_bid, entry_ask
        )
        actual_exit = self.get_execution_price(
            exit_price, exit_side, exit_bid, exit_ask
        )
        
        # Calculate costs
        entry_costs = self.calculate_costs(
            actual_entry, quantity, entry_side, instrument_type
        )
        exit_costs = self.calculate_costs(
            actual_exit, quantity, exit_side, instrument_type
        )
        
        # Calculate P&L
        if is_buy:
            gross_pnl = (actual_exit - actual_entry) * quantity
        else:
            gross_pnl = (actual_entry - actual_exit) * quantity
        
        total_costs = entry_costs.total + exit_costs.total
        net_pnl = gross_pnl - total_costs
        
        # Create trade object
        trade = Trade(
            trade_id=trade_id,
            timestamp=entry_timestamp or datetime.now(),
            symbol=symbol,
            instrument_type=instrument_type,
            strike=strike,
            expiry=expiry,
            side=entry_side,
            quantity=quantity,
            entry_price=actual_entry,
            exit_price=actual_exit,
            exit_timestamp=exit_timestamp or datetime.now(),
            entry_costs=entry_costs,
            exit_costs=exit_costs,
            gross_pnl=gross_pnl,
            net_pnl=net_pnl,
            total_costs=total_costs,
            is_open=False
        )
        
        self.trades.append(trade)
        return trade
    
    def simulate_spread_trade(
        self,
        leg1_entry: float,
        leg1_exit: float,
        leg2_entry: float,
        leg2_exit: float,
        quantity: int,
        leg1_is_buy: bool,
        symbol: str = "NIFTY",
        leg1_strike: float = None,
        leg2_strike: float = None,
        leg1_type: InstrumentType = InstrumentType.CE,
        leg2_type: InstrumentType = InstrumentType.CE,
        expiry: datetime = None,
        entry_timestamp: datetime = None,
        exit_timestamp: datetime = None
    ) -> List[Trade]:
        """
        Simulate a spread trade (2 legs).
        
        For debit spread: leg1_is_buy=True (buy lower strike, sell higher strike CE)
        For credit spread: leg1_is_buy=False
        
        Args:
            leg1_entry/exit: Prices for leg 1
            leg2_entry/exit: Prices for leg 2
            quantity: Quantity for each leg
            leg1_is_buy: Direction of leg 1
            ... other params
        
        Returns:
            List of 2 Trade objects
        """
        # Leg 1
        leg1_trade = self.simulate_trade(
            entry_price=leg1_entry,
            exit_price=leg1_exit,
            quantity=quantity,
            is_buy=leg1_is_buy,
            symbol=symbol,
            instrument_type=leg1_type,
            strike=leg1_strike,
            expiry=expiry,
            entry_timestamp=entry_timestamp,
            exit_timestamp=exit_timestamp
        )
        
        # Leg 2 (opposite direction)
        leg2_trade = self.simulate_trade(
            entry_price=leg2_entry,
            exit_price=leg2_exit,
            quantity=quantity,
            is_buy=not leg1_is_buy,
            symbol=symbol,
            instrument_type=leg2_type,
            strike=leg2_strike,
            expiry=expiry,
            entry_timestamp=entry_timestamp,
            exit_timestamp=exit_timestamp
        )
        
        return [leg1_trade, leg2_trade]
    
    def get_lot_size(self, symbol: str) -> int:
        """Get lot size for a symbol"""
        return self.LOT_SIZES.get(symbol.upper(), 1)
    
    def reset(self):
        """Reset simulator state"""
        self.trades = []
        self.positions = {}
        self.trade_counter = 0
    
    def get_all_trades(self) -> List[Dict]:
        """Get all trades as dictionaries"""
        return [t.to_dict() for t in self.trades]
    
    def get_trade_summary(self) -> Dict:
        """Get summary of all trades"""
        if not self.trades:
            return {
                'total_trades': 0,
                'gross_pnl': 0,
                'total_costs': 0,
                'net_pnl': 0
            }
        
        gross_pnl = sum(t.gross_pnl for t in self.trades)
        total_costs = sum(t.total_costs for t in self.trades)
        net_pnl = sum(t.net_pnl for t in self.trades)
        
        return {
            'total_trades': len(self.trades),
            'gross_pnl': round(gross_pnl, 2),
            'total_costs': round(total_costs, 2),
            'net_pnl': round(net_pnl, 2),
            'cost_percentage': round(total_costs / gross_pnl * 100, 2) if gross_pnl else 0
        }


# Convenience function matching prompt specification
def simulate_trade(
    entry_price: float,
    exit_price: float,
    quantity: int,
    is_buy: bool,
    slippage_pct: float = 0.005,
    brokerage: float = 20
) -> Dict:
    """
    Simple trade simulation function.
    
    Args:
        entry_price: Entry price
        exit_price: Exit price  
        quantity: Number of units
        is_buy: True for long, False for short
        slippage_pct: Slippage percentage (default 0.5%)
        brokerage: Brokerage per order (default ₹20)
    
    Returns:
        Dictionary with trade details
    """
    slippage = entry_price * slippage_pct
    actual_entry = entry_price + slippage if is_buy else entry_price - slippage
    
    slippage_exit = exit_price * slippage_pct
    actual_exit = exit_price - slippage_exit if is_buy else exit_price + slippage_exit
    
    if is_buy:
        gross_pnl = (actual_exit - actual_entry) * quantity
    else:
        gross_pnl = (actual_entry - actual_exit) * quantity
    
    # Total brokerage (entry + exit)
    total_brokerage = brokerage * 2
    
    # STT (0.05% on sell side for options)
    stt = actual_exit * quantity * 0.0005 if is_buy else actual_entry * quantity * 0.0005
    
    total_costs = total_brokerage + stt
    net_pnl = gross_pnl - total_costs
    
    return {
        'actual_entry': round(actual_entry, 2),
        'actual_exit': round(actual_exit, 2),
        'slippage_entry': round(slippage, 2),
        'slippage_exit': round(slippage_exit, 2),
        'gross_pnl': round(gross_pnl, 2),
        'brokerage': round(total_brokerage, 2),
        'stt': round(stt, 2),
        'total_costs': round(total_costs, 2),
        'net_pnl': round(net_pnl, 2)
    }

