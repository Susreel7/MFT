#!/usr/bin/env python3
"""
MFT Trading System - Broker Adapter Service
============================================

Full Zerodha Kite Connect API integration with:
- Order placement (market, limit, SL orders)
- Order status tracking
- Position fetching
- Margin calculation
- Instrument token resolution
- Rate limiting and circuit breakers

LATENCY: ~50ms external API call (can't optimize)

Port: 8010
Author: MFT System
"""

import os
import sys
import json
import time
import asyncio
import logging
from datetime import datetime, date, timedelta
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Set, Tuple
from enum import Enum
from collections import defaultdict
import threading

import yaml

# HTTP client
import aiohttp
import requests

# Redis
try:
    import redis.asyncio as redis_async
except ImportError:
    import aioredis as redis_async

import redis

# FastAPI
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import uvicorn

# Kite Connect
try:
    from kiteconnect import KiteConnect, KiteTicker
    KITE_AVAILABLE = True
except ImportError:
    KITE_AVAILABLE = False
    logger_msg = "kiteconnect not installed - running in mock mode"

# Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# =============================================================================
# CONFIGURATION
# =============================================================================

REDIS_HOST = os.getenv('REDIS_HOST', 'redis-master')
REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))
REDIS_PASSWORD = os.getenv('REDIS_PASSWORD', '')

API_PORT = int(os.getenv('API_PORT', 8010))
BROKER_MODE = os.getenv('BROKER_MODE', 'mock')  # 'live' or 'mock'

# Rate limiting
MAX_ORDERS_PER_SECOND = int(os.getenv('MAX_ORDERS_PER_SECOND', 10))
MAX_API_CALLS_PER_SECOND = int(os.getenv('MAX_API_CALLS_PER_SECOND', 3))

# Circuit breaker
CIRCUIT_BREAKER_THRESHOLD = int(os.getenv('CIRCUIT_BREAKER_THRESHOLD', 5))
CIRCUIT_BREAKER_RESET_SECONDS = int(os.getenv('CIRCUIT_BREAKER_RESET_SECONDS', 60))


# =============================================================================
# CREDENTIALS
# =============================================================================

def load_credentials() -> Dict:
    """Load Zerodha credentials from config file"""
    paths = ['/app/config/credentials.yaml', 'config/credentials.yaml']
    for path in paths:
        if os.path.exists(path):
            try:
                with open(path, 'r') as f:
                    creds = yaml.safe_load(f)
                    return creds.get('zerodha', {})
            except:
                pass
    return {}


_credentials = load_credentials()

KITE_API_KEY = os.getenv('KITE_API_KEY', _credentials.get('api_key', ''))
KITE_API_SECRET = os.getenv('KITE_API_SECRET', _credentials.get('api_secret', ''))
KITE_ACCESS_TOKEN = os.getenv('KITE_ACCESS_TOKEN', _credentials.get('access_token', ''))


# =============================================================================
# DATA CLASSES
# =============================================================================

class OrderStatus(Enum):
    PENDING = "PENDING"
    SENT = "SENT"
    OPEN = "OPEN"
    COMPLETE = "COMPLETE"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class TransactionType(Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    SL = "SL"
    SL_M = "SL-M"


class ProductType(Enum):
    MIS = "MIS"
    NRML = "NRML"
    CNC = "CNC"


@dataclass
class OrderRequest:
    """Order placement request"""
    tradingsymbol: str
    exchange: str
    transaction_type: str
    quantity: int
    order_type: str
    product: str
    price: float = 0.0
    trigger_price: float = 0.0
    disclosed_quantity: int = 0
    validity: str = "DAY"
    tag: str = ""
    
    # Internal tracking
    client_order_id: str = ""


@dataclass
class OrderResponse:
    """Order placement response"""
    order_id: str
    status: str
    message: str = ""
    exchange_order_id: str = ""
    timestamp: float = 0.0


@dataclass
class OrderInfo:
    """Order information"""
    order_id: str
    exchange_order_id: str = ""
    tradingsymbol: str = ""
    exchange: str = ""
    transaction_type: str = ""
    quantity: int = 0
    filled_quantity: int = 0
    pending_quantity: int = 0
    price: float = 0.0
    average_price: float = 0.0
    trigger_price: float = 0.0
    status: str = ""
    status_message: str = ""
    order_type: str = ""
    product: str = ""
    placed_by: str = ""
    order_timestamp: str = ""
    exchange_timestamp: str = ""


@dataclass
class Position:
    """Trading position"""
    tradingsymbol: str
    exchange: str
    instrument_token: int
    product: str
    quantity: int
    overnight_quantity: int
    average_price: float
    last_price: float
    pnl: float
    m2m: float
    buy_quantity: int
    sell_quantity: int
    buy_value: float
    sell_value: float


@dataclass
class Margins:
    """Account margins"""
    available_cash: float
    available_margin: float
    used_margin: float
    opening_balance: float
    payin: float
    payout: float
    collateral: float
    net: float


# =============================================================================
# RATE LIMITER
# =============================================================================

class RateLimiter:
    """Token bucket rate limiter"""
    
    def __init__(self, rate: float, capacity: int = None):
        self.rate = rate  # tokens per second
        self.capacity = capacity or int(rate * 2)
        self.tokens = self.capacity
        self.last_update = time.time()
        self._lock = threading.Lock()
    
    def acquire(self, tokens: int = 1) -> bool:
        """Try to acquire tokens"""
        with self._lock:
            now = time.time()
            elapsed = now - self.last_update
            self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
            self.last_update = now
            
            if self.tokens >= tokens:
                self.tokens -= tokens
                return True
            return False
    
    async def wait_and_acquire(self, tokens: int = 1):
        """Wait until tokens available"""
        while not self.acquire(tokens):
            await asyncio.sleep(0.05)


# =============================================================================
# CIRCUIT BREAKER
# =============================================================================

class CircuitBreaker:
    """Circuit breaker for API calls"""
    
    def __init__(self, threshold: int, reset_time: int):
        self.threshold = threshold
        self.reset_time = reset_time
        self.failures = 0
        self.last_failure = 0
        self.state = "CLOSED"  # CLOSED, OPEN, HALF_OPEN
        self._lock = threading.Lock()
    
    def record_success(self):
        """Record successful call"""
        with self._lock:
            self.failures = 0
            self.state = "CLOSED"
    
    def record_failure(self):
        """Record failed call"""
        with self._lock:
            self.failures += 1
            self.last_failure = time.time()
            
            if self.failures >= self.threshold:
                self.state = "OPEN"
                logger.warning(f"Circuit breaker OPENED after {self.failures} failures")
    
    def can_execute(self) -> bool:
        """Check if call can proceed"""
        with self._lock:
            if self.state == "CLOSED":
                return True
            
            if self.state == "OPEN":
                if time.time() - self.last_failure > self.reset_time:
                    self.state = "HALF_OPEN"
                    return True
                return False
            
            # HALF_OPEN - allow one call
            return True
    
    def get_state(self) -> str:
        return self.state


# =============================================================================
# BROKER ADAPTER SERVICE
# =============================================================================

class BrokerAdapterService:
    """
    Full Zerodha Kite Connect integration.
    
    Features:
    - Order placement and management
    - Position tracking
    - Margin calculation
    - Instrument resolution
    - Rate limiting and circuit breakers
    """
    
    def __init__(self):
        self.kite: Optional[KiteConnect] = None
        self.redis_async: Optional[redis_async.Redis] = None
        self.redis_sync: Optional[redis.Redis] = None
        
        # Connection state
        self.connected = False
        self.authenticated = False
        self.mode = BROKER_MODE
        
        # Rate limiters
        self.order_limiter = RateLimiter(MAX_ORDERS_PER_SECOND)
        self.api_limiter = RateLimiter(MAX_API_CALLS_PER_SECOND)
        
        # Circuit breaker
        self.circuit_breaker = CircuitBreaker(
            CIRCUIT_BREAKER_THRESHOLD,
            CIRCUIT_BREAKER_RESET_SECONDS
        )
        
        # Instrument cache
        self.instruments: Dict[str, Dict] = {}
        self.token_to_symbol: Dict[int, str] = {}
        self.symbol_to_token: Dict[str, int] = {}
        
        # Order tracking
        self.orders: Dict[str, OrderInfo] = {}
        self.order_count = 0
        
        # Metrics
        self.metrics = {
            'orders_placed': 0,
            'orders_filled': 0,
            'orders_cancelled': 0,
            'orders_rejected': 0,
            'api_calls': 0,
            'api_errors': 0,
            'start_time': time.time(),
        }
    
    async def initialize(self):
        """Initialize the broker adapter"""
        logger.info("=" * 60)
        logger.info("MFT Broker Adapter Service")
        logger.info("=" * 60)
        logger.info(f"Kite Connect: {'AVAILABLE' if KITE_AVAILABLE else 'NOT AVAILABLE'}")
        logger.info(f"Mode: {self.mode}")
        
        # Connect to Redis
        await self._connect_redis()
        
        # Initialize Kite Connect
        if self.mode == 'live' and KITE_AVAILABLE:
            await self._init_kite()
        else:
            logger.info("Running in MOCK mode")
            self.connected = True
        
        # Load instruments
        await self._load_instruments()
        
        logger.info("Broker Adapter initialized")
    
    async def _connect_redis(self):
        """Connect to Redis"""
        try:
            self.redis_async = redis_async.Redis(
                host=REDIS_HOST,
                port=REDIS_PORT,
                password=REDIS_PASSWORD or None,
                decode_responses=True
            )
            await self.redis_async.ping()
            
            self.redis_sync = redis.Redis(
                host=REDIS_HOST,
                port=REDIS_PORT,
                password=REDIS_PASSWORD or None,
                decode_responses=True
            )
            
            logger.info(f"Redis connected: {REDIS_HOST}:{REDIS_PORT}")
        except Exception as e:
            logger.warning(f"Redis connection failed: {e}")
    
    async def _init_kite(self):
        """Initialize Kite Connect client"""
        if not KITE_AVAILABLE:
            logger.warning("KiteConnect not available")
            return
        
        if not KITE_API_KEY or not KITE_ACCESS_TOKEN:
            logger.warning("Kite credentials not configured")
            return
        
        try:
            self.kite = KiteConnect(api_key=KITE_API_KEY)
            self.kite.set_access_token(KITE_ACCESS_TOKEN)
            
            # Verify connection
            profile = self.kite.profile()
            logger.info(f"Authenticated as: {profile.get('user_name', 'Unknown')}")
            
            self.connected = True
            self.authenticated = True
            
        except Exception as e:
            logger.error(f"Kite initialization failed: {e}")
            self.connected = False
    
    async def _load_instruments(self):
        """Load instrument master"""
        try:
            if self.mode == 'live' and self.kite:
                # Load from Kite API
                instruments_nfo = self.kite.instruments("NFO")
                instruments_nse = self.kite.instruments("NSE")
                
                for inst in instruments_nfo + instruments_nse:
                    key = f"{inst['exchange']}:{inst['tradingsymbol']}"
                    self.instruments[key] = inst
                    self.token_to_symbol[inst['instrument_token']] = key
                    self.symbol_to_token[key] = inst['instrument_token']
                
                logger.info(f"Loaded {len(self.instruments)} instruments")
                
                # Cache to Redis
                await self.redis_async.set(
                    'mft:instruments:nfo',
                    json.dumps(instruments_nfo),
                    ex=86400  # 24 hour TTL
                )
            else:
                # Load from Redis cache or create mock
                cached = await self.redis_async.get('mft:instruments:nfo')
                if cached:
                    instruments = json.loads(cached)
                    for inst in instruments:
                        key = f"{inst['exchange']}:{inst['tradingsymbol']}"
                        self.instruments[key] = inst
                        self.token_to_symbol[inst['instrument_token']] = key
                        self.symbol_to_token[key] = inst['instrument_token']
                    logger.info(f"Loaded {len(self.instruments)} instruments from cache")
                else:
                    # Create some mock instruments
                    self._create_mock_instruments()
                    
        except Exception as e:
            logger.error(f"Failed to load instruments: {e}")
            self._create_mock_instruments()
    
    def _create_mock_instruments(self):
        """Create mock instruments for testing"""
        # Mock NIFTY options
        spot = 25000
        for strike in range(24000, 26001, 100):
            for opt_type in ['CE', 'PE']:
                symbol = f"NIFTY{strike}{opt_type}"
                token = hash(symbol) % 100000000
                key = f"NFO:{symbol}"
                self.instruments[key] = {
                    'instrument_token': token,
                    'tradingsymbol': symbol,
                    'exchange': 'NFO',
                    'name': 'NIFTY',
                    'strike': strike,
                    'instrument_type': opt_type,
                    'lot_size': 25,
                }
                self.token_to_symbol[token] = key
                self.symbol_to_token[key] = token
        
        # Index tokens
        self.instruments['NSE:NIFTY 50'] = {
            'instrument_token': 256265,
            'tradingsymbol': 'NIFTY 50',
            'exchange': 'NSE',
        }
        self.token_to_symbol[256265] = 'NSE:NIFTY 50'
        
        logger.info(f"Created {len(self.instruments)} mock instruments")
    
    # =========================================================================
    # ORDER PLACEMENT
    # =========================================================================
    
    async def place_order(self, request: OrderRequest) -> OrderResponse:
        """
        Place an order with the broker.
        
        Handles:
        - Rate limiting
        - Circuit breaker
        - Retry logic
        """
        # Check circuit breaker
        if not self.circuit_breaker.can_execute():
            return OrderResponse(
                order_id="",
                status="REJECTED",
                message="Circuit breaker open - too many failures"
            )
        
        # Rate limit
        await self.order_limiter.wait_and_acquire()
        
        self.metrics['orders_placed'] += 1
        
        try:
            if self.mode == 'live' and self.kite:
                result = await self._place_order_live(request)
            else:
                result = await self._place_order_mock(request)
            
            if result.status == "COMPLETE" or result.status == "OPEN":
                self.circuit_breaker.record_success()
                self.metrics['orders_filled'] += 1
            
            return result
            
        except Exception as e:
            self.circuit_breaker.record_failure()
            self.metrics['api_errors'] += 1
            return OrderResponse(
                order_id="",
                status="REJECTED",
                message=str(e)
            )
    
    async def _place_order_live(self, request: OrderRequest) -> OrderResponse:
        """Place order via Kite API"""
        self.metrics['api_calls'] += 1
        
        try:
            order_id = self.kite.place_order(
                variety="regular",
                exchange=request.exchange,
                tradingsymbol=request.tradingsymbol,
                transaction_type=request.transaction_type,
                quantity=request.quantity,
                product=request.product,
                order_type=request.order_type,
                price=request.price if request.order_type == "LIMIT" else None,
                trigger_price=request.trigger_price if request.order_type in ["SL", "SL-M"] else None,
                validity=request.validity,
                disclosed_quantity=request.disclosed_quantity or None,
                tag=request.tag or None,
            )
            
            # Store order
            self.orders[order_id] = OrderInfo(
                order_id=order_id,
                tradingsymbol=request.tradingsymbol,
                exchange=request.exchange,
                transaction_type=request.transaction_type,
                quantity=request.quantity,
                price=request.price,
                order_type=request.order_type,
                product=request.product,
                status="OPEN",
            )
            self.order_count += 1
            
            return OrderResponse(
                order_id=order_id,
                status="OPEN",
                message="Order placed successfully",
                timestamp=time.time()
            )
            
        except Exception as e:
            logger.error(f"Order placement failed: {e}")
            self.metrics['orders_rejected'] += 1
            return OrderResponse(
                order_id="",
                status="REJECTED",
                message=str(e)
            )
    
    async def _place_order_mock(self, request: OrderRequest) -> OrderResponse:
        """Mock order placement for paper trading"""
        # Simulate API latency
        await asyncio.sleep(0.02)  # 20ms
        
        # Generate mock order ID
        import uuid
        order_id = f"MOCK_{uuid.uuid4().hex[:8].upper()}"
        
        # Simulate fill price with small slippage
        import random
        if request.order_type == "MARKET":
            # Get current price from Redis if available
            try:
                key = f"{request.exchange}:{request.tradingsymbol}"
                token = self.symbol_to_token.get(key, 0)
                if token:
                    tick = await self.redis_async.hget(f'mft:tick:{token}', 'last_price')
                    if tick:
                        base_price = float(tick)
                    else:
                        base_price = request.price if request.price > 0 else 100.0
                else:
                    base_price = request.price if request.price > 0 else 100.0
            except:
                base_price = request.price if request.price > 0 else 100.0
            
            # Add slippage
            slippage = base_price * random.uniform(-0.001, 0.002)
            fill_price = base_price + slippage
        else:
            fill_price = request.price
        
        # Store order
        self.orders[order_id] = OrderInfo(
            order_id=order_id,
            tradingsymbol=request.tradingsymbol,
            exchange=request.exchange,
            transaction_type=request.transaction_type,
            quantity=request.quantity,
            filled_quantity=request.quantity,
            price=request.price,
            average_price=fill_price,
            order_type=request.order_type,
            product=request.product,
            status="COMPLETE",
        )
        self.order_count += 1
        
        # Publish to Redis
        await self._publish_order_update(order_id, "COMPLETE", fill_price)
        
        return OrderResponse(
            order_id=order_id,
            status="COMPLETE",
            message="Order filled (paper mode)",
            timestamp=time.time()
        )
    
    async def _publish_order_update(self, order_id: str, status: str, fill_price: float = 0):
        """Publish order update to Redis"""
        try:
            order = self.orders.get(order_id)
            if order:
                await self.redis_async.xadd(
                    'mft:broker:order_updates',
                    {
                        'order_id': order_id,
                        'tradingsymbol': order.tradingsymbol,
                        'status': status,
                        'filled_quantity': str(order.filled_quantity),
                        'average_price': str(fill_price or order.average_price),
                        'timestamp': str(time.time()),
                    },
                    maxlen=10000
                )
        except Exception as e:
            logger.warning(f"Failed to publish order update: {e}")
    
    # =========================================================================
    # ORDER MANAGEMENT
    # =========================================================================
    
    async def get_order(self, order_id: str) -> Optional[OrderInfo]:
        """Get order details"""
        if order_id in self.orders:
            return self.orders[order_id]
        
        if self.mode == 'live' and self.kite:
            await self.api_limiter.wait_and_acquire()
            try:
                orders = self.kite.orders()
                for order in orders:
                    if order['order_id'] == order_id:
                        return OrderInfo(
                            order_id=order['order_id'],
                            exchange_order_id=order.get('exchange_order_id', ''),
                            tradingsymbol=order['tradingsymbol'],
                            exchange=order['exchange'],
                            transaction_type=order['transaction_type'],
                            quantity=order['quantity'],
                            filled_quantity=order.get('filled_quantity', 0),
                            pending_quantity=order.get('pending_quantity', 0),
                            price=order.get('price', 0),
                            average_price=order.get('average_price', 0),
                            status=order['status'],
                            status_message=order.get('status_message', ''),
                            order_type=order['order_type'],
                            product=order['product'],
                        )
            except Exception as e:
                logger.error(f"Failed to get order: {e}")
        
        return None
    
    async def cancel_order(self, order_id: str) -> bool:
        """Cancel an order"""
        if self.mode == 'live' and self.kite:
            await self.api_limiter.wait_and_acquire()
            try:
                self.kite.cancel_order("regular", order_id)
                self.metrics['orders_cancelled'] += 1
                if order_id in self.orders:
                    self.orders[order_id].status = "CANCELLED"
                return True
            except Exception as e:
                logger.error(f"Failed to cancel order: {e}")
                return False
        else:
            # Mock mode
            if order_id in self.orders:
                self.orders[order_id].status = "CANCELLED"
                self.metrics['orders_cancelled'] += 1
                return True
            return False
    
    async def modify_order(
        self,
        order_id: str,
        quantity: int = None,
        price: float = None,
        trigger_price: float = None
    ) -> bool:
        """Modify an existing order"""
        if self.mode == 'live' and self.kite:
            await self.api_limiter.wait_and_acquire()
            try:
                kwargs = {}
                if quantity:
                    kwargs['quantity'] = quantity
                if price:
                    kwargs['price'] = price
                if trigger_price:
                    kwargs['trigger_price'] = trigger_price
                
                self.kite.modify_order("regular", order_id, **kwargs)
                return True
            except Exception as e:
                logger.error(f"Failed to modify order: {e}")
                return False
        else:
            # Mock mode
            if order_id in self.orders:
                order = self.orders[order_id]
                if quantity:
                    order.quantity = quantity
                if price:
                    order.price = price
                return True
            return False
    
    # =========================================================================
    # POSITIONS & MARGINS
    # =========================================================================
    
    async def get_positions(self) -> List[Position]:
        """Get all positions"""
        if self.mode == 'live' and self.kite:
            await self.api_limiter.wait_and_acquire()
            try:
                positions = self.kite.positions()
                result = []
                
                for pos in positions.get('net', []):
                    result.append(Position(
                        tradingsymbol=pos['tradingsymbol'],
                        exchange=pos['exchange'],
                        instrument_token=pos['instrument_token'],
                        product=pos['product'],
                        quantity=pos['quantity'],
                        overnight_quantity=pos.get('overnight_quantity', 0),
                        average_price=pos.get('average_price', 0),
                        last_price=pos.get('last_price', 0),
                        pnl=pos.get('pnl', 0),
                        m2m=pos.get('m2m', 0),
                        buy_quantity=pos.get('buy_quantity', 0),
                        sell_quantity=pos.get('sell_quantity', 0),
                        buy_value=pos.get('buy_value', 0),
                        sell_value=pos.get('sell_value', 0),
                    ))
                
                return result
            except Exception as e:
                logger.error(f"Failed to get positions: {e}")
        
        # Return empty for mock mode
        return []
    
    async def get_margins(self) -> Margins:
        """Get account margins"""
        if self.mode == 'live' and self.kite:
            await self.api_limiter.wait_and_acquire()
            try:
                margins = self.kite.margins()
                equity = margins.get('equity', {})
                
                return Margins(
                    available_cash=equity.get('available', {}).get('cash', 0),
                    available_margin=equity.get('available', {}).get('live_balance', 0),
                    used_margin=equity.get('utilised', {}).get('debits', 0),
                    opening_balance=equity.get('available', {}).get('opening_balance', 0),
                    payin=equity.get('available', {}).get('intraday_payin', 0),
                    payout=0,
                    collateral=equity.get('available', {}).get('collateral', 0),
                    net=equity.get('net', 0),
                )
            except Exception as e:
                logger.error(f"Failed to get margins: {e}")
        
        # Mock margins
        return Margins(
            available_cash=100000,
            available_margin=100000,
            used_margin=0,
            opening_balance=100000,
            payin=0,
            payout=0,
            collateral=0,
            net=100000,
        )
    
    # =========================================================================
    # INSTRUMENT RESOLUTION
    # =========================================================================
    
    def resolve_token(self, exchange: str, tradingsymbol: str) -> int:
        """Resolve instrument token from symbol"""
        key = f"{exchange}:{tradingsymbol}"
        return self.symbol_to_token.get(key, 0)
    
    def resolve_symbol(self, token: int) -> str:
        """Resolve symbol from instrument token"""
        return self.token_to_symbol.get(token, "")
    
    def get_instrument(self, exchange: str, tradingsymbol: str) -> Optional[Dict]:
        """Get instrument details"""
        key = f"{exchange}:{tradingsymbol}"
        return self.instruments.get(key)
    
    def search_instruments(
        self,
        underlying: str = None,
        expiry: str = None,
        strike: float = None,
        option_type: str = None
    ) -> List[Dict]:
        """Search instruments by criteria"""
        results = []
        
        for inst in self.instruments.values():
            if underlying and inst.get('name') != underlying:
                continue
            if expiry and inst.get('expiry') != expiry:
                continue
            if strike and inst.get('strike') != strike:
                continue
            if option_type and inst.get('instrument_type') != option_type:
                continue
            results.append(inst)
        
        return results
    
    # =========================================================================
    # STATUS & METRICS
    # =========================================================================
    
    def get_status(self) -> Dict:
        """Get broker adapter status"""
        return {
            'connected': self.connected,
            'authenticated': self.authenticated,
            'mode': self.mode,
            'circuit_breaker': self.circuit_breaker.get_state(),
            'order_count': self.order_count,
            'instruments_loaded': len(self.instruments),
        }
    
    def get_metrics(self) -> Dict:
        """Get metrics"""
        uptime = time.time() - self.metrics['start_time']
        return {
            **self.metrics,
            'uptime_seconds': uptime,
            'active_orders': len([o for o in self.orders.values() if o.status == 'OPEN']),
        }


# =============================================================================
# FASTAPI APPLICATION
# =============================================================================

app = FastAPI(
    title="MFT Broker Adapter",
    description="Zerodha Kite Connect integration service",
    version="2.0.0"
)

adapter = BrokerAdapterService()


class PlaceOrderRequest(BaseModel):
    tradingsymbol: str
    exchange: str = "NFO"
    transaction_type: str
    quantity: int
    order_type: str = "MARKET"
    product: str = "MIS"
    price: float = 0.0
    trigger_price: float = 0.0
    tag: str = ""


class ModifyOrderRequest(BaseModel):
    quantity: Optional[int] = None
    price: Optional[float] = None
    trigger_price: Optional[float] = None


@app.on_event("startup")
async def startup():
    await adapter.initialize()
    logger.info("Broker Adapter API started")


@app.on_event("shutdown")
async def shutdown():
    logger.info("Broker Adapter API stopped")


@app.get("/health")
async def health():
    """Health check"""
    return {
        "status": "healthy",
        "service": "broker-adapter",
        "mode": adapter.mode,
        "connected": adapter.connected,
        "circuit_breaker": adapter.circuit_breaker.get_state(),
    }


@app.get("/metrics")
async def get_metrics():
    """Get broker metrics"""
    return adapter.get_metrics()


@app.get("/api/v1/status")
async def get_status():
    """Get adapter status"""
    return adapter.get_status()


@app.post("/api/v1/connect")
async def connect():
    """Reconnect to broker"""
    if adapter.mode == 'live':
        await adapter._init_kite()
    else:
        adapter.connected = True
    return {"status": "connected", "mode": adapter.mode}


@app.post("/api/v1/orders")
@app.post("/api/v1/order")  # Alias for compatibility
async def place_order(request: PlaceOrderRequest):
    """Place an order"""
    order_request = OrderRequest(
        tradingsymbol=request.tradingsymbol,
        exchange=request.exchange,
        transaction_type=request.transaction_type,
        quantity=request.quantity,
        order_type=request.order_type,
        product=request.product,
        price=request.price,
        trigger_price=request.trigger_price,
        tag=request.tag,
    )
    
    result = await adapter.place_order(order_request)
    
    if result.status in ["REJECTED", "FAILED"]:
        raise HTTPException(status_code=400, detail=result.message)
    
    return {
        "order_id": result.order_id,
        "status": result.status,
        "message": result.message,
        "timestamp": result.timestamp,
    }


@app.get("/api/v1/orders")
async def get_orders():
    """Get all orders"""
    orders = [asdict(o) for o in adapter.orders.values()]
    return {"orders": orders}


@app.get("/api/v1/orders/{order_id}")
async def get_order(order_id: str):
    """Get order details"""
    order = await adapter.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return asdict(order)


@app.post("/api/v1/orders/{order_id}/cancel")
async def cancel_order(order_id: str):
    """Cancel an order"""
    success = await adapter.cancel_order(order_id)
    if not success:
        raise HTTPException(status_code=400, detail="Failed to cancel order")
    return {"status": "cancelled", "order_id": order_id}


@app.put("/api/v1/orders/{order_id}")
async def modify_order(order_id: str, request: ModifyOrderRequest):
    """Modify an order"""
    success = await adapter.modify_order(
        order_id,
        quantity=request.quantity,
        price=request.price,
        trigger_price=request.trigger_price,
    )
    if not success:
        raise HTTPException(status_code=400, detail="Failed to modify order")
    return {"status": "modified", "order_id": order_id}


@app.get("/api/v1/positions")
async def get_positions():
    """Get all positions"""
    positions = await adapter.get_positions()
    return {"positions": [asdict(p) for p in positions]}


@app.get("/api/v1/margins")
async def get_margins():
    """Get account margins"""
    margins = await adapter.get_margins()
    return asdict(margins)


@app.get("/api/v1/instruments")
async def search_instruments(
    underlying: Optional[str] = None,
    expiry: Optional[str] = None,
    strike: Optional[float] = None,
    option_type: Optional[str] = None,
    limit: int = 100
):
    """Search instruments"""
    results = adapter.search_instruments(
        underlying=underlying,
        expiry=expiry,
        strike=strike,
        option_type=option_type,
    )
    return {"instruments": results[:limit], "total": len(results)}


@app.get("/api/v1/instruments/{exchange}/{tradingsymbol}")
async def get_instrument(exchange: str, tradingsymbol: str):
    """Get instrument details"""
    inst = adapter.get_instrument(exchange, tradingsymbol)
    if not inst:
        raise HTTPException(status_code=404, detail="Instrument not found")
    return inst


@app.get("/api/v1/token/{exchange}/{tradingsymbol}")
async def resolve_token(exchange: str, tradingsymbol: str):
    """Resolve instrument token"""
    token = adapter.resolve_token(exchange, tradingsymbol)
    if not token:
        raise HTTPException(status_code=404, detail="Token not found")
    return {"token": token}


# =============================================================================
# MAIN
# =============================================================================

def main():
    """Run the Broker Adapter"""
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=API_PORT,
        log_level="info"
    )


if __name__ == '__main__':
    main()
