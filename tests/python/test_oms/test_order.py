"""
MFT Trading System - Order Data Structures Tests
==================================================

Tests for order and spread order data structures.
"""

import pytest
import time
from datetime import date, timedelta
from dataclasses import asdict


# ============================================================================
# INLINE IMPLEMENTATION FOR TESTING
# ============================================================================

from enum import Enum
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
import uuid


class OrderStatus(Enum):
    PENDING = "PENDING"
    SENT = "SENT"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    PARTIAL = "PARTIAL"
    FILLED = "FILLED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    FAILED = "FAILED"


class OrderType(Enum):
    LIMIT = "LIMIT"
    MARKET = "MARKET"


class OrderSide(Enum):
    BUY = "BUY"
    SELL = "SELL"


class ProductType(Enum):
    NRML = "NRML"
    MIS = "MIS"


class Exchange(Enum):
    NSE = "NSE"
    NFO = "NFO"
    BSE = "BSE"
    BFO = "BFO"


class SpreadOrderStatus(Enum):
    PENDING = "PENDING"
    PLACING_HEDGE = "PLACING_HEDGE"
    HEDGE_PLACED = "HEDGE_PLACED"
    PLACING_PRIMARY = "PLACING_PRIMARY"
    FILLED = "FILLED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    UNWINDING = "UNWINDING"
    CANCELLED = "CANCELLED"


class LegType(Enum):
    PRIMARY = "PRIMARY"
    HEDGE = "HEDGE"


@dataclass
class Order:
    order_id: str = ""
    client_order_id: str = ""
    broker_order_id: str = ""
    broker_exchange_id: str = ""
    instrument_token: int = 0
    tradingsymbol: str = ""
    exchange: Exchange = Exchange.NFO
    side: OrderSide = OrderSide.BUY
    order_type: OrderType = OrderType.LIMIT
    product: ProductType = ProductType.NRML
    quantity: int = 0
    lot_size: int = 25
    price: float = 0.0
    trigger_price: float = 0.0
    filled_quantity: int = 0
    pending_quantity: int = 0
    average_price: float = 0.0
    status: OrderStatus = OrderStatus.PENDING
    status_message: str = ""
    rejection_reason: str = ""
    created_at: int = 0
    sent_at: int = 0
    acknowledged_at: int = 0
    filled_at: int = 0
    updated_at: int = 0
    tag: str = ""
    parent_spread_id: str = ""
    leg_type: LegType = LegType.PRIMARY
    estimated_slippage: float = 0.0
    actual_slippage: float = 0.0
    
    def __post_init__(self):
        if not self.order_id:
            self.order_id = str(uuid.uuid4())
        if not self.created_at:
            self.created_at = int(time.time() * 1000)
        if not self.pending_quantity:
            self.pending_quantity = self.quantity
    
    @property
    def is_complete(self) -> bool:
        return self.status in [
            OrderStatus.FILLED, OrderStatus.REJECTED,
            OrderStatus.CANCELLED, OrderStatus.EXPIRED, OrderStatus.FAILED
        ]
    
    @property
    def is_active(self) -> bool:
        return self.status in [
            OrderStatus.PENDING, OrderStatus.SENT,
            OrderStatus.ACKNOWLEDGED, OrderStatus.PARTIAL
        ]
    
    @property
    def fill_rate(self) -> float:
        if self.quantity == 0:
            return 0.0
        return self.filled_quantity / self.quantity
    
    @property
    def value(self) -> float:
        return self.quantity * self.lot_size * self.price
    
    @property
    def filled_value(self) -> float:
        return self.filled_quantity * self.lot_size * self.average_price
    
    def calculate_slippage(self) -> float:
        if self.average_price == 0 or self.price == 0:
            return 0.0
        if self.side == OrderSide.BUY:
            return self.average_price - self.price
        else:
            return self.price - self.average_price
    
    def update_status(self, new_status: OrderStatus, message: str = ""):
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
            params['tag'] = self.tag[:20]
        return params


@dataclass
class SpreadLeg:
    leg_id: str = ""
    leg_type: LegType = LegType.PRIMARY
    sequence: int = 0
    option_type: str = "CE"
    strike: float = 0.0
    expiry: date = None
    side: OrderSide = OrderSide.BUY
    quantity: int = 1
    lot_size: int = 25
    target_price: float = 0.0
    order: Optional[Order] = None
    order_id: str = ""
    
    def __post_init__(self):
        if not self.leg_id:
            self.leg_id = str(uuid.uuid4())
    
    @property
    def is_filled(self) -> bool:
        return self.order and self.order.status == OrderStatus.FILLED


@dataclass
class SpreadOrder:
    spread_id: str = ""
    client_id: str = ""
    strategy_name: str = ""
    underlying: str = "NIFTY"
    legs: List[SpreadLeg] = field(default_factory=list)
    status: SpreadOrderStatus = SpreadOrderStatus.PENDING
    status_message: str = ""
    created_at: int = 0
    started_at: int = 0
    completed_at: int = 0
    updated_at: int = 0
    max_profit: float = 0.0
    max_loss: float = 0.0
    breakeven_upper: float = 0.0
    breakeven_lower: float = 0.0
    net_premium: float = 0.0
    entry_premium: float = 0.0
    current_premium: float = 0.0
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    execution_mode: str = "PASSIVE"
    timeout_seconds: int = 30
    max_slippage_pct: float = 0.10
    
    def __post_init__(self):
        if not self.spread_id:
            self.spread_id = str(uuid.uuid4())
        if not self.created_at:
            self.created_at = int(time.time() * 1000)
    
    @property
    def hedge_legs(self) -> List[SpreadLeg]:
        return [leg for leg in self.legs if leg.leg_type == LegType.HEDGE]
    
    @property
    def primary_legs(self) -> List[SpreadLeg]:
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
    
    def add_leg(self, leg: SpreadLeg):
        leg.order = Order(
            tradingsymbol="",
            side=leg.side,
            quantity=leg.quantity,
            lot_size=leg.lot_size,
            price=leg.target_price,
            leg_type=leg.leg_type,
            parent_spread_id=self.spread_id
        )
        self.legs.append(leg)
    
    def get_next_legs_to_execute(self) -> List[SpreadLeg]:
        unfilled = [leg for leg in self.legs if not leg.is_filled]
        if not unfilled:
            return []
        min_seq = min(leg.sequence for leg in unfilled)
        return [leg for leg in unfilled if leg.sequence == min_seq]
    
    def update_status(self, new_status: SpreadOrderStatus, message: str = ""):
        self.status = new_status
        self.status_message = message
        self.updated_at = int(time.time() * 1000)
        if new_status == SpreadOrderStatus.FILLED:
            self.completed_at = self.updated_at


# ============================================================================
# TESTS
# ============================================================================

class TestOrderStatus:
    """Tests for order status tracking"""
    
    def test_order_default_pending(self):
        """New order should be PENDING"""
        order = Order(tradingsymbol="NIFTY24JAN24700CE", quantity=1)
        assert order.status == OrderStatus.PENDING
    
    def test_order_id_generated(self):
        """Order ID should be auto-generated"""
        order = Order(tradingsymbol="NIFTY24JAN24700CE", quantity=1)
        assert order.order_id != ""
        assert len(order.order_id) > 0
    
    def test_created_at_set(self):
        """Created timestamp should be set"""
        order = Order(tradingsymbol="NIFTY24JAN24700CE", quantity=1)
        assert order.created_at > 0
    
    def test_pending_quantity_initialized(self):
        """Pending quantity should equal order quantity"""
        order = Order(tradingsymbol="NIFTY24JAN24700CE", quantity=5)
        assert order.pending_quantity == 5


class TestOrderProperties:
    """Tests for order computed properties"""
    
    @pytest.fixture
    def order(self):
        return Order(
            tradingsymbol="NIFTY24JAN24700CE",
            quantity=2,
            lot_size=25,
            price=150.0
        )
    
    def test_is_complete_filled(self, order):
        """Filled order should be complete"""
        order.status = OrderStatus.FILLED
        assert order.is_complete
    
    def test_is_complete_rejected(self, order):
        """Rejected order should be complete"""
        order.status = OrderStatus.REJECTED
        assert order.is_complete
    
    def test_is_active_pending(self, order):
        """Pending order should be active"""
        assert order.is_active
    
    def test_is_active_partial(self, order):
        """Partial order should be active"""
        order.status = OrderStatus.PARTIAL
        assert order.is_active
    
    def test_fill_rate_zero(self, order):
        """Fill rate should be 0 when nothing filled"""
        assert order.fill_rate == 0.0
    
    def test_fill_rate_partial(self, order):
        """Fill rate should be partial when partially filled"""
        order.filled_quantity = 1
        assert order.fill_rate == 0.5
    
    def test_fill_rate_full(self, order):
        """Fill rate should be 1.0 when fully filled"""
        order.filled_quantity = 2
        assert order.fill_rate == 1.0
    
    def test_order_value(self, order):
        """Order value calculation"""
        # 2 lots * 25 * 150 = 7500
        assert order.value == 7500.0


class TestOrderSlippage:
    """Tests for slippage calculation"""
    
    def test_buy_slippage_positive(self):
        """Buy slippage: paid more than expected"""
        order = Order(
            tradingsymbol="NIFTY24JAN24700CE",
            side=OrderSide.BUY,
            price=100.0,
            average_price=102.0
        )
        assert order.calculate_slippage() == 2.0
    
    def test_buy_slippage_negative(self):
        """Buy slippage: paid less than expected"""
        order = Order(
            tradingsymbol="NIFTY24JAN24700CE",
            side=OrderSide.BUY,
            price=100.0,
            average_price=98.0
        )
        assert order.calculate_slippage() == -2.0
    
    def test_sell_slippage_positive(self):
        """Sell slippage: received less than expected"""
        order = Order(
            tradingsymbol="NIFTY24JAN24700CE",
            side=OrderSide.SELL,
            price=100.0,
            average_price=98.0
        )
        assert order.calculate_slippage() == 2.0
    
    def test_sell_slippage_negative(self):
        """Sell slippage: received more than expected"""
        order = Order(
            tradingsymbol="NIFTY24JAN24700CE",
            side=OrderSide.SELL,
            price=100.0,
            average_price=102.0
        )
        assert order.calculate_slippage() == -2.0


class TestOrderStatusTransitions:
    """Tests for order status updates"""
    
    @pytest.fixture
    def order(self):
        return Order(tradingsymbol="NIFTY24JAN24700CE", quantity=2)
    
    def test_update_status_sent(self, order):
        """Sent status should set sent_at"""
        order.update_status(OrderStatus.SENT)
        assert order.status == OrderStatus.SENT
        assert order.sent_at > 0
    
    def test_update_status_acknowledged(self, order):
        """Acknowledged status should set acknowledged_at"""
        order.update_status(OrderStatus.ACKNOWLEDGED)
        assert order.status == OrderStatus.ACKNOWLEDGED
        assert order.acknowledged_at > 0
    
    def test_update_status_filled(self, order):
        """Filled status should set filled_at"""
        order.update_status(OrderStatus.FILLED)
        assert order.status == OrderStatus.FILLED
        assert order.filled_at > 0


class TestOrderFillUpdate:
    """Tests for fill updates"""
    
    @pytest.fixture
    def order(self):
        return Order(
            tradingsymbol="NIFTY24JAN24700CE",
            quantity=2,
            price=100.0
        )
    
    def test_partial_fill(self, order):
        """Partial fill should update status"""
        order.update_fill(1, 101.0)
        
        assert order.filled_quantity == 1
        assert order.pending_quantity == 1
        assert order.average_price == 101.0
        assert order.status == OrderStatus.PARTIAL
    
    def test_full_fill(self, order):
        """Full fill should set status to FILLED"""
        order.update_fill(2, 99.5)
        
        assert order.filled_quantity == 2
        assert order.pending_quantity == 0
        assert order.status == OrderStatus.FILLED


class TestKiteParams:
    """Tests for Kite API parameter conversion"""
    
    def test_basic_params(self):
        """Basic order should convert to Kite params"""
        order = Order(
            tradingsymbol="NIFTY24JAN24700CE",
            exchange=Exchange.NFO,
            side=OrderSide.BUY,
            quantity=2,
            lot_size=25,
            price=150.0
        )
        
        params = order.to_kite_params()
        
        assert params['tradingsymbol'] == "NIFTY24JAN24700CE"
        assert params['exchange'] == "NFO"
        assert params['transaction_type'] == "BUY"
        assert params['quantity'] == 50  # 2 * 25
        assert params['price'] == 150.0
    
    def test_tag_truncated(self):
        """Tag should be truncated to 20 chars"""
        order = Order(
            tradingsymbol="NIFTY24JAN24700CE",
            tag="this_is_a_very_long_tag_that_exceeds_twenty_chars"
        )
        
        params = order.to_kite_params()
        
        assert len(params['tag']) == 20


class TestSpreadOrder:
    """Tests for spread order management"""
    
    @pytest.fixture
    def spread(self):
        spread = SpreadOrder(
            strategy_name="BULL_CALL_SPREAD",
            underlying="NIFTY"
        )
        
        # Add hedge leg (sell higher strike)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.HEDGE,
            sequence=0,
            option_type="CE",
            strike=24800,
            side=OrderSide.SELL,
            quantity=1,
            target_price=50.0
        ))
        
        # Add primary leg (buy lower strike)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.PRIMARY,
            sequence=1,
            option_type="CE",
            strike=24700,
            side=OrderSide.BUY,
            quantity=1,
            target_price=100.0
        ))
        
        return spread
    
    def test_spread_id_generated(self, spread):
        """Spread ID should be auto-generated"""
        assert spread.spread_id != ""
    
    def test_total_legs(self, spread):
        """Total legs should be correct"""
        assert spread.total_legs == 2
    
    def test_hedge_legs(self, spread):
        """Should identify hedge legs"""
        assert len(spread.hedge_legs) == 1
        assert spread.hedge_legs[0].leg_type == LegType.HEDGE
    
    def test_primary_legs(self, spread):
        """Should identify primary legs"""
        assert len(spread.primary_legs) == 1
        assert spread.primary_legs[0].leg_type == LegType.PRIMARY
    
    def test_filled_legs_initially_zero(self, spread):
        """Filled legs should be 0 initially"""
        assert spread.filled_legs == 0
    
    def test_get_next_legs_hedge_first(self, spread):
        """Should return hedge legs first (sequence 0)"""
        next_legs = spread.get_next_legs_to_execute()
        
        assert len(next_legs) == 1
        assert next_legs[0].leg_type == LegType.HEDGE
        assert next_legs[0].sequence == 0
    
    def test_get_next_legs_primary_after_hedge(self, spread):
        """Should return primary legs after hedge filled"""
        # Mark hedge as filled
        spread.legs[0].order.status = OrderStatus.FILLED
        
        next_legs = spread.get_next_legs_to_execute()
        
        assert len(next_legs) == 1
        assert next_legs[0].leg_type == LegType.PRIMARY
    
    def test_all_hedge_filled(self, spread):
        """all_hedge_filled should check all hedge legs"""
        assert not spread.all_hedge_filled
        
        spread.legs[0].order.status = OrderStatus.FILLED
        assert spread.all_hedge_filled
    
    def test_is_complete_filled(self, spread):
        """Spread should be complete when FILLED"""
        spread.status = SpreadOrderStatus.FILLED
        assert spread.is_complete


class TestSpreadOrderStatus:
    """Tests for spread order status tracking"""
    
    @pytest.fixture
    def spread(self):
        return SpreadOrder(strategy_name="IRON_CONDOR")
    
    def test_default_pending(self, spread):
        """Default status should be PENDING"""
        assert spread.status == SpreadOrderStatus.PENDING
    
    def test_update_status(self, spread):
        """Status update should set timestamp"""
        spread.update_status(SpreadOrderStatus.PLACING_HEDGE, "Starting hedge")
        
        assert spread.status == SpreadOrderStatus.PLACING_HEDGE
        assert spread.status_message == "Starting hedge"
        assert spread.updated_at > 0
    
    def test_filled_sets_completed_at(self, spread):
        """FILLED status should set completed_at"""
        spread.update_status(SpreadOrderStatus.FILLED)
        
        assert spread.completed_at > 0


class TestSpreadLeg:
    """Tests for spread leg"""
    
    def test_leg_id_generated(self):
        """Leg ID should be auto-generated"""
        leg = SpreadLeg(option_type="CE", strike=24700)
        assert leg.leg_id != ""
    
    def test_is_filled_false_no_order(self):
        """is_filled should be False without order"""
        leg = SpreadLeg(option_type="CE", strike=24700)
        assert not leg.is_filled
    
    def test_is_filled_false_pending(self):
        """is_filled should be False when order pending"""
        leg = SpreadLeg(option_type="CE", strike=24700)
        leg.order = Order()
        assert not leg.is_filled
    
    def test_is_filled_true(self):
        """is_filled should be True when order filled"""
        leg = SpreadLeg(option_type="CE", strike=24700)
        leg.order = Order()
        leg.order.status = OrderStatus.FILLED
        assert leg.is_filled


class TestIronCondorSpread:
    """Tests for Iron Condor spread structure"""
    
    @pytest.fixture
    def iron_condor(self):
        spread = SpreadOrder(
            strategy_name="IRON_CONDOR",
            underlying="NIFTY"
        )
        
        # Buy OTM Put (hedge)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.HEDGE,
            sequence=0,
            option_type="PE",
            strike=24400,
            side=OrderSide.BUY
        ))
        
        # Buy OTM Call (hedge)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.HEDGE,
            sequence=0,
            option_type="CE",
            strike=25000,
            side=OrderSide.BUY
        ))
        
        # Sell OTM Put (primary)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.PRIMARY,
            sequence=1,
            option_type="PE",
            strike=24500,
            side=OrderSide.SELL
        ))
        
        # Sell OTM Call (primary)
        spread.add_leg(SpreadLeg(
            leg_type=LegType.PRIMARY,
            sequence=1,
            option_type="CE",
            strike=24900,
            side=OrderSide.SELL
        ))
        
        return spread
    
    def test_iron_condor_legs(self, iron_condor):
        """Iron Condor should have 4 legs"""
        assert iron_condor.total_legs == 4
    
    def test_iron_condor_hedge_legs(self, iron_condor):
        """Iron Condor should have 2 hedge legs"""
        assert len(iron_condor.hedge_legs) == 2
    
    def test_iron_condor_primary_legs(self, iron_condor):
        """Iron Condor should have 2 primary legs"""
        assert len(iron_condor.primary_legs) == 2
    
    def test_iron_condor_execution_sequence(self, iron_condor):
        """Both hedge legs should execute first (same sequence)"""
        next_legs = iron_condor.get_next_legs_to_execute()
        
        assert len(next_legs) == 2
        assert all(leg.sequence == 0 for leg in next_legs)
        assert all(leg.leg_type == LegType.HEDGE for leg in next_legs)


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

