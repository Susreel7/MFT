"""
MFT Trading System - Order Data Structures
============================================

Core order management data structures for options trading.

Order Types:
- Single orders (individual option legs)
- Spread orders (multi-leg option strategies)

Author: MFT System
"""

import os
import uuid
import json
import time
from datetime import datetime, date
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Any
from enum import Enum


# ============================================================================
# ENUMS
# ============================================================================

class OrderStatus(Enum):
    """Order lifecycle status"""
    PENDING = "PENDING"          # Created, not sent to broker
    SENT = "SENT"                # Sent to broker, awaiting ack
    ACKNOWLEDGED = "ACKNOWLEDGED" # Broker acknowledged receipt
    PARTIAL = "PARTIAL"          # Partially filled
    FILLED = "FILLED"            # Fully filled
    REJECTED = "REJECTED"        # Rejected by broker
    CANCELLED = "CANCELLED"      # Cancelled (by user or system)
    EXPIRED = "EXPIRED"          # Expired (GTC/GTD)
    FAILED = "FAILED"            # Internal failure


class OrderType(Enum):
    """Order type - LIMIT only for MFT"""
    LIMIT = "LIMIT"
    MARKET = "MARKET"  # Emergency use only


class OrderSide(Enum):
    """Order side"""
    BUY = "BUY"
    SELL = "SELL"


class ProductType(Enum):
    """Product type for Zerodha"""
    NRML = "NRML"    # Normal (carry forward)
    MIS = "MIS"      # Margin Intraday Square-off


class Exchange(Enum):
    """Exchange"""
    NSE = "NSE"
    NFO = "NFO"
    BSE = "BSE"
    BFO = "BFO"


class SpreadOrderStatus(Enum):
    """Spread order lifecycle status"""
    PENDING = "PENDING"              # Created, not started
    PLACING_HEDGE = "PLACING_HEDGE"  # Placing hedge leg(s)
    HEDGE_PLACED = "HEDGE_PLACED"    # Hedge leg(s) placed, awaiting fill
    PLACING_PRIMARY = "PLACING_PRIMARY"  # Placing primary leg(s)
    FILLED = "FILLED"                # All legs filled
    PARTIAL = "PARTIAL"              # Some legs filled
    FAILED = "FAILED"                # Failed, may need unwind
    UNWINDING = "UNWINDING"          # Unwinding failed spread
    CANCELLED = "CANCELLED"          # Cancelled


class LegType(Enum):
    """Leg type in a spread"""
    PRIMARY = "PRIMARY"    # Main leg (usually the profit leg)
    HEDGE = "HEDGE"        # Protection leg


# ============================================================================
# ORDER DATA STRUCTURES
# ============================================================================

@dataclass
class Order:
    """
    Single order for an option leg.
    
    Maps to Zerodha order format with internal tracking.
    """
    # Internal identification
    order_id: str = ""              # Internal UUID
    client_order_id: str = ""       # Client-specified ID
    
    # Broker identification
    broker_order_id: str = ""       # Zerodha order ID
    broker_exchange_id: str = ""    # Exchange order ID
    
    # Instrument details
    instrument_token: int = 0       # Kite instrument token
    tradingsymbol: str = ""         # e.g., "NIFTY24JAN24700CE"
    exchange: Exchange = Exchange.NFO
    
    # Order details
    side: OrderSide = OrderSide.BUY
    order_type: OrderType = OrderType.LIMIT
    product: ProductType = ProductType.NRML
    
    # Quantity and price
    quantity: int = 0               # Order quantity (total)
    lot_size: int = 25              # Lot size for the instrument
    price: float = 0.0              # Limit price
    trigger_price: float = 0.0      # For SL orders
    
    # Fill information
    filled_quantity: int = 0        # Quantity filled
    pending_quantity: int = 0       # Remaining quantity
    average_price: float = 0.0      # Average fill price
    
    # Status tracking
    status: OrderStatus = OrderStatus.PENDING
    status_message: str = ""        # Additional status info
    rejection_reason: str = ""      # Reason if rejected
    
    # Timestamps (Unix timestamps in milliseconds)
    created_at: int = 0
    sent_at: int = 0
    acknowledged_at: int = 0
    filled_at: int = 0
    updated_at: int = 0
    
    # Tags for grouping
    tag: str = ""                   # Zerodha tag (max 20 chars)
    parent_spread_id: str = ""      # Parent spread order ID
    leg_type: LegType = LegType.PRIMARY
    
    # Risk metrics
    estimated_slippage: float = 0.0
    actual_slippage: float = 0.0
    
    def __post_init__(self):
        """Generate order ID if not provided"""
        if not self.order_id:
            self.order_id = str(uuid.uuid4())
        if not self.created_at:
            self.created_at = int(time.time() * 1000)
        if not self.pending_quantity:
            self.pending_quantity = self.quantity
    
    @property
    def is_complete(self) -> bool:
        """Check if order is in a terminal state"""
        return self.status in [
            OrderStatus.FILLED,
            OrderStatus.REJECTED,
            OrderStatus.CANCELLED,
            OrderStatus.EXPIRED,
            OrderStatus.FAILED
        ]
    
    @property
    def is_active(self) -> bool:
        """Check if order is still active"""
        return self.status in [
            OrderStatus.PENDING,
            OrderStatus.SENT,
            OrderStatus.ACKNOWLEDGED,
            OrderStatus.PARTIAL
        ]
    
    @property
    def fill_rate(self) -> float:
        """Calculate fill percentage"""
        if self.quantity == 0:
            return 0.0
        return self.filled_quantity / self.quantity
    
    @property
    def value(self) -> float:
        """Calculate total order value"""
        return self.quantity * self.lot_size * self.price
    
    @property
    def filled_value(self) -> float:
        """Calculate filled value"""
        return self.filled_quantity * self.lot_size * self.average_price
    
    def calculate_slippage(self) -> float:
        """Calculate actual slippage from target price"""
        if self.average_price == 0 or self.price == 0:
            return 0.0
        
        if self.side == OrderSide.BUY:
            # Buying higher than expected is positive slippage (bad)
            return self.average_price - self.price
        else:
            # Selling lower than expected is positive slippage (bad)
            return self.price - self.average_price
    
    def update_status(self, new_status: OrderStatus, message: str = ""):
        """Update order status with timestamp"""
        self.status = new_status
        self.status_message = message
        self.updated_at = int(time.time() * 1000)
        
        if new_status == OrderStatus.SENT:
            self.sent_at = self.updated_at
        elif new_status == OrderStatus.ACKNOWLEDGED:
            self.acknowledged_at = self.updated_at
        elif new_status == OrderStatus.FILLED:
            self.filled_at = self.updated_at
    
    def update_fill(self, filled_qty: int, avg_price: float):
        """Update fill information"""
        self.filled_quantity = filled_qty
        self.pending_quantity = self.quantity - filled_qty
        self.average_price = avg_price
        self.actual_slippage = self.calculate_slippage()
        self.updated_at = int(time.time() * 1000)
        
        if self.pending_quantity == 0:
            self.update_status(OrderStatus.FILLED)
        elif self.filled_quantity > 0:
            self.update_status(OrderStatus.PARTIAL)
    
    def to_kite_params(self) -> Dict[str, Any]:
        """Convert to Kite API order parameters"""
        params = {
            'tradingsymbol': self.tradingsymbol,
            'exchange': self.exchange.value,
            'transaction_type': self.side.value,
            'order_type': self.order_type.value,
            'product': self.product.value,
            'quantity': self.quantity * self.lot_size,
            'price': self.price,
            'validity': 'DAY',
        }
        
        if self.trigger_price > 0:
            params['trigger_price'] = self.trigger_price
        
        if self.tag:
            params['tag'] = self.tag[:20]  # Max 20 chars
        
        return params
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        d = asdict(self)
        d['side'] = self.side.value
        d['order_type'] = self.order_type.value
        d['product'] = self.product.value
        d['exchange'] = self.exchange.value
        d['status'] = self.status.value
        d['leg_type'] = self.leg_type.value
        return d
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Order':
        """Create Order from dictionary"""
        data['side'] = OrderSide(data['side'])
        data['order_type'] = OrderType(data['order_type'])
        data['product'] = ProductType(data['product'])
        data['exchange'] = Exchange(data['exchange'])
        data['status'] = OrderStatus(data['status'])
        data['leg_type'] = LegType(data['leg_type'])
        return cls(**data)


# ============================================================================
# SPREAD ORDER DATA STRUCTURES
# ============================================================================

@dataclass
class SpreadLeg:
    """
    Single leg of a spread order.
    
    Contains order information and execution sequence.
    """
    leg_id: str = ""
    leg_type: LegType = LegType.PRIMARY
    sequence: int = 0               # Execution sequence (lower = first)
    
    # Option details
    option_type: str = "CE"         # CE or PE
    strike: float = 0.0
    expiry: date = None
    
    # Order details
    side: OrderSide = OrderSide.BUY
    quantity: int = 1
    lot_size: int = 25
    target_price: float = 0.0       # Target entry price
    
    # Linked order
    order: Optional[Order] = None
    order_id: str = ""
    
    def __post_init__(self):
        if not self.leg_id:
            self.leg_id = str(uuid.uuid4())
    
    @property
    def is_filled(self) -> bool:
        return self.order and self.order.status == OrderStatus.FILLED
    
    @property
    def tradingsymbol(self) -> str:
        """Generate trading symbol"""
        if self.expiry:
            exp_str = self.expiry.strftime('%y%b').upper()
            return f"NIFTY{exp_str}{int(self.strike)}{self.option_type}"
        return ""


@dataclass
class SpreadOrder:
    """
    Multi-leg spread order.
    
    Handles complex option strategies:
    - Bull/Bear Call/Put Spreads
    - Iron Condors
    - Straddles/Strangles
    - Butterflies
    
    Execution sequence:
    1. Place HEDGE legs first (protection)
    2. Wait for hedge fills
    3. Place PRIMARY legs
    4. If primary fails, unwind hedge
    """
    # Identification
    spread_id: str = ""
    client_id: str = ""
    
    # Strategy info
    strategy_name: str = ""         # e.g., "IRON_CONDOR"
    underlying: str = "NIFTY"
    
    # Legs
    legs: List[SpreadLeg] = field(default_factory=list)
    
    # Status
    status: SpreadOrderStatus = SpreadOrderStatus.PENDING
    status_message: str = ""
    
    # Timestamps
    created_at: int = 0
    started_at: int = 0
    completed_at: int = 0
    updated_at: int = 0
    
    # Risk metrics
    max_profit: float = 0.0
    max_loss: float = 0.0
    breakeven_upper: float = 0.0
    breakeven_lower: float = 0.0
    net_premium: float = 0.0        # Positive = credit, Negative = debit
    
    # P&L tracking
    entry_premium: float = 0.0      # Net premium at entry
    current_premium: float = 0.0    # Current mark-to-market
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    
    # Execution settings
    execution_mode: str = "PASSIVE"  # PASSIVE, AGGRESSIVE, SMART
    timeout_seconds: int = 30
    max_slippage_pct: float = 0.10
    
    def __post_init__(self):
        if not self.spread_id:
            self.spread_id = str(uuid.uuid4())
        if not self.created_at:
            self.created_at = int(time.time() * 1000)
    
    @property
    def hedge_legs(self) -> List[SpreadLeg]:
        """Get all hedge legs"""
        return [leg for leg in self.legs if leg.leg_type == LegType.HEDGE]
    
    @property
    def primary_legs(self) -> List[SpreadLeg]:
        """Get all primary legs"""
        return [leg for leg in self.legs if leg.leg_type == LegType.PRIMARY]
    
    @property
    def total_legs(self) -> int:
        return len(self.legs)
    
    @property
    def filled_legs(self) -> int:
        return sum(1 for leg in self.legs if leg.is_filled)
    
    @property
    def all_hedge_filled(self) -> bool:
        return all(leg.is_filled for leg in self.hedge_legs)
    
    @property
    def all_primary_filled(self) -> bool:
        return all(leg.is_filled for leg in self.primary_legs)
    
    @property
    def is_complete(self) -> bool:
        return self.status in [
            SpreadOrderStatus.FILLED,
            SpreadOrderStatus.CANCELLED,
            SpreadOrderStatus.FAILED
        ]
    
    @property
    def is_partial(self) -> bool:
        return 0 < self.filled_legs < self.total_legs
    
    def add_leg(self, leg: SpreadLeg):
        """Add a leg to the spread"""
        leg.order = Order(
            tradingsymbol=leg.tradingsymbol,
            side=leg.side,
            quantity=leg.quantity,
            lot_size=leg.lot_size,
            price=leg.target_price,
            leg_type=leg.leg_type,
            parent_spread_id=self.spread_id
        )
        self.legs.append(leg)
    
    def get_leg_by_id(self, leg_id: str) -> Optional[SpreadLeg]:
        """Get leg by ID"""
        for leg in self.legs:
            if leg.leg_id == leg_id:
                return leg
        return None
    
    def get_next_legs_to_execute(self) -> List[SpreadLeg]:
        """Get legs that should be executed next based on sequence"""
        unfilled = [leg for leg in self.legs if not leg.is_filled]
        if not unfilled:
            return []
        
        min_seq = min(leg.sequence for leg in unfilled)
        return [leg for leg in unfilled if leg.sequence == min_seq]
    
    def calculate_net_premium(self) -> float:
        """Calculate net premium (credit positive, debit negative)"""
        net = 0.0
        for leg in self.legs:
            if leg.order and leg.order.average_price > 0:
                price = leg.order.average_price
            else:
                price = leg.target_price
            
            value = price * leg.quantity * leg.lot_size
            
            if leg.side == OrderSide.SELL:
                net += value  # Credit
            else:
                net -= value  # Debit
        
        return net
    
    def calculate_pnl(self, current_prices: Dict[str, float] = None) -> float:
        """Calculate current P&L based on current prices"""
        if current_prices is None:
            return 0.0
        
        current_value = 0.0
        for leg in self.legs:
            if leg.tradingsymbol in current_prices:
                price = current_prices[leg.tradingsymbol]
                value = price * leg.quantity * leg.lot_size
                
                if leg.side == OrderSide.BUY:
                    current_value += value  # We own it
                else:
                    current_value -= value  # We owe it
        
        # P&L = current value - entry cost
        return current_value - self.entry_premium
    
    def update_status(self, new_status: SpreadOrderStatus, message: str = ""):
        """Update spread status"""
        self.status = new_status
        self.status_message = message
        self.updated_at = int(time.time() * 1000)
        
        if new_status == SpreadOrderStatus.FILLED:
            self.completed_at = self.updated_at
            self.entry_premium = self.calculate_net_premium()
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            'spread_id': self.spread_id,
            'client_id': self.client_id,
            'strategy_name': self.strategy_name,
            'underlying': self.underlying,
            'legs': [
                {
                    'leg_id': leg.leg_id,
                    'leg_type': leg.leg_type.value,
                    'sequence': leg.sequence,
                    'option_type': leg.option_type,
                    'strike': leg.strike,
                    'expiry': leg.expiry.isoformat() if leg.expiry else None,
                    'side': leg.side.value,
                    'quantity': leg.quantity,
                    'lot_size': leg.lot_size,
                    'target_price': leg.target_price,
                    'order_id': leg.order.order_id if leg.order else "",
                    'is_filled': leg.is_filled,
                }
                for leg in self.legs
            ],
            'status': self.status.value,
            'status_message': self.status_message,
            'total_legs': self.total_legs,
            'filled_legs': self.filled_legs,
            'net_premium': self.net_premium,
            'max_profit': self.max_profit,
            'max_loss': self.max_loss,
            'created_at': self.created_at,
            'updated_at': self.updated_at,
        }


# ============================================================================
# SPREAD BUILDERS
# ============================================================================

class SpreadBuilder:
    """Factory for creating common spread types"""
    
    @staticmethod
    def create_bull_call_spread(
        underlying: str,
        expiry: date,
        long_strike: float,
        short_strike: float,
        quantity: int = 1,
        lot_size: int = 25,
        long_price: float = 0.0,
        short_price: float = 0.0
    ) -> SpreadOrder:
        """Create Bull Call Spread (Debit)"""
        spread = SpreadOrder(
            strategy_name="BULL_CALL_SPREAD",
            underlying=underlying
        )
        
        # Buy lower strike (primary - profit leg)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.PRIMARY,
            sequence=1,  # Place after hedge
            option_type="CE",
            strike=long_strike,
            expiry=expiry,
            side=OrderSide.BUY,
            quantity=quantity,
            lot_size=lot_size,
            target_price=long_price
        ))
        
        # Sell higher strike (hedge - protection)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.HEDGE,
            sequence=0,  # Place first
            option_type="CE",
            strike=short_strike,
            expiry=expiry,
            side=OrderSide.SELL,
            quantity=quantity,
            lot_size=lot_size,
            target_price=short_price
        ))
        
        # Calculate max profit/loss
        spread.max_loss = (long_price - short_price) * quantity * lot_size
        spread.max_profit = (short_strike - long_strike - (long_price - short_price)) * quantity * lot_size
        
        return spread
    
    @staticmethod
    def create_bear_put_spread(
        underlying: str,
        expiry: date,
        long_strike: float,
        short_strike: float,
        quantity: int = 1,
        lot_size: int = 25,
        long_price: float = 0.0,
        short_price: float = 0.0
    ) -> SpreadOrder:
        """Create Bear Put Spread (Debit)"""
        spread = SpreadOrder(
            strategy_name="BEAR_PUT_SPREAD",
            underlying=underlying
        )
        
        # Buy higher strike (primary)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.PRIMARY,
            sequence=1,
            option_type="PE",
            strike=long_strike,
            expiry=expiry,
            side=OrderSide.BUY,
            quantity=quantity,
            lot_size=lot_size,
            target_price=long_price
        ))
        
        # Sell lower strike (hedge)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.HEDGE,
            sequence=0,
            option_type="PE",
            strike=short_strike,
            expiry=expiry,
            side=OrderSide.SELL,
            quantity=quantity,
            lot_size=lot_size,
            target_price=short_price
        ))
        
        spread.max_loss = (long_price - short_price) * quantity * lot_size
        spread.max_profit = (long_strike - short_strike - (long_price - short_price)) * quantity * lot_size
        
        return spread
    
    @staticmethod
    def create_iron_condor(
        underlying: str,
        expiry: date,
        put_long_strike: float,
        put_short_strike: float,
        call_short_strike: float,
        call_long_strike: float,
        quantity: int = 1,
        lot_size: int = 25,
        prices: Dict[str, float] = None
    ) -> SpreadOrder:
        """
        Create Iron Condor (Credit).
        
        Structure:
        - Buy OTM Put (long_put_strike) - hedge
        - Sell OTM Put (short_put_strike) - credit
        - Sell OTM Call (short_call_strike) - credit
        - Buy OTM Call (long_call_strike) - hedge
        """
        spread = SpreadOrder(
            strategy_name="IRON_CONDOR",
            underlying=underlying
        )
        
        prices = prices or {}
        
        # Buy OTM Put (hedge - place first)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.HEDGE,
            sequence=0,
            option_type="PE",
            strike=put_long_strike,
            expiry=expiry,
            side=OrderSide.BUY,
            quantity=quantity,
            lot_size=lot_size,
            target_price=prices.get('put_long', 0)
        ))
        
        # Buy OTM Call (hedge - place first)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.HEDGE,
            sequence=0,
            option_type="CE",
            strike=call_long_strike,
            expiry=expiry,
            side=OrderSide.BUY,
            quantity=quantity,
            lot_size=lot_size,
            target_price=prices.get('call_long', 0)
        ))
        
        # Sell OTM Put (primary - place after hedge)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.PRIMARY,
            sequence=1,
            option_type="PE",
            strike=put_short_strike,
            expiry=expiry,
            side=OrderSide.SELL,
            quantity=quantity,
            lot_size=lot_size,
            target_price=prices.get('put_short', 0)
        ))
        
        # Sell OTM Call (primary - place after hedge)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.PRIMARY,
            sequence=1,
            option_type="CE",
            strike=call_short_strike,
            expiry=expiry,
            side=OrderSide.SELL,
            quantity=quantity,
            lot_size=lot_size,
            target_price=prices.get('call_short', 0)
        ))
        
        # Max profit = net credit received
        # Max loss = width of wider spread - net credit
        wing_width = max(
            put_short_strike - put_long_strike,
            call_long_strike - call_short_strike
        )
        
        net_credit = (
            prices.get('put_short', 0) + prices.get('call_short', 0) -
            prices.get('put_long', 0) - prices.get('call_long', 0)
        )
        
        spread.max_profit = net_credit * quantity * lot_size
        spread.max_loss = (wing_width - net_credit) * quantity * lot_size
        
        return spread
    
    @staticmethod
    def create_straddle(
        underlying: str,
        expiry: date,
        strike: float,
        quantity: int = 1,
        lot_size: int = 25,
        call_price: float = 0.0,
        put_price: float = 0.0,
        is_long: bool = True
    ) -> SpreadOrder:
        """Create Long or Short Straddle"""
        side = OrderSide.BUY if is_long else OrderSide.SELL
        
        spread = SpreadOrder(
            strategy_name="LONG_STRADDLE" if is_long else "SHORT_STRADDLE",
            underlying=underlying
        )
        
        # Both legs have same sequence (execute together)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.PRIMARY if is_long else LegType.HEDGE,
            sequence=0,
            option_type="CE",
            strike=strike,
            expiry=expiry,
            side=side,
            quantity=quantity,
            lot_size=lot_size,
            target_price=call_price
        ))
        
        spread.add_leg(SpreadLeg(
            leg_type=LegType.PRIMARY if is_long else LegType.HEDGE,
            sequence=0,
            option_type="PE",
            strike=strike,
            expiry=expiry,
            side=side,
            quantity=quantity,
            lot_size=lot_size,
            target_price=put_price
        ))
        
        total_premium = (call_price + put_price) * quantity * lot_size
        
        if is_long:
            spread.max_loss = total_premium  # Premium paid
            spread.max_profit = float('inf')  # Unlimited
        else:
            spread.max_profit = total_premium  # Premium received
            spread.max_loss = float('inf')  # Unlimited
        
        return spread

