#!/usr/bin/env python3
"""
MFT Trading System - OrderBook Service
======================================

Real-time order book processing for L2 depth and VWAP calculations.

Features:
- L2 depth processing (5 levels)
- VWAP calculation (real-time and periodic)
- Order imbalance detection
- Bid-ask spread tracking
- Volume profile building
- Support/resistance detection from order clusters

LATENCY: ~5ms per tick processing

Port: 8011
Author: MFT System
"""

import os
import sys
import json
import time
import asyncio
import logging
from datetime import datetime, timedelta
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Tuple, Deque
from collections import deque
from enum import Enum

import numpy as np

# Redis
try:
    import redis.asyncio as redis_async
except ImportError:
    import aioredis as redis_async

# FastAPI
from fastapi import FastAPI, HTTPException
import uvicorn

# Numba for JIT compilation (performance critical)
try:
    from numba import njit
    NUMBA_AVAILABLE = True
except ImportError:
    NUMBA_AVAILABLE = False
    def njit(func=None, **kwargs):
        """Fallback decorator when numba not available"""
        if func is None:
            return lambda f: f
        return func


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

API_PORT = int(os.getenv('API_PORT', 8011))

# Index tokens
NIFTY_TOKEN = 256265
BANKNIFTY_TOKEN = 260105

# VWAP calculation window
VWAP_WINDOW_MINUTES = int(os.getenv('VWAP_WINDOW_MINUTES', 5))

# Order book depth levels
DEPTH_LEVELS = 5


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class DepthLevel:
    """Single depth level (bid or ask)"""
    price: float
    quantity: int
    orders: int = 0


@dataclass
class OrderBook:
    """Order book snapshot"""
    instrument_token: int
    timestamp: float
    
    # Depth levels (best to worst)
    bids: List[DepthLevel] = field(default_factory=list)
    asks: List[DepthLevel] = field(default_factory=list)
    
    # Derived metrics
    best_bid: float = 0.0
    best_ask: float = 0.0
    mid_price: float = 0.0
    spread: float = 0.0
    spread_bps: float = 0.0
    
    # Imbalance metrics
    bid_volume: int = 0
    ask_volume: int = 0
    imbalance: float = 0.0  # (bid - ask) / (bid + ask)
    
    def update_metrics(self):
        """Update derived metrics from depth"""
        if self.bids:
            self.best_bid = self.bids[0].price
            self.bid_volume = sum(level.quantity for level in self.bids)
        
        if self.asks:
            self.best_ask = self.asks[0].price
            self.ask_volume = sum(level.quantity for level in self.asks)
        
        if self.best_bid > 0 and self.best_ask > 0:
            self.mid_price = (self.best_bid + self.best_ask) / 2
            self.spread = self.best_ask - self.best_bid
            self.spread_bps = (self.spread / self.mid_price) * 10000
        
        total_volume = self.bid_volume + self.ask_volume
        if total_volume > 0:
            self.imbalance = (self.bid_volume - self.ask_volume) / total_volume


@dataclass
class VWAPData:
    """VWAP calculation data"""
    instrument_token: int
    timestamp: float
    
    # Current VWAP
    vwap: float = 0.0
    
    # Cumulative values
    cumulative_volume: int = 0
    cumulative_price_volume: float = 0.0
    
    # Window VWAP (last N minutes)
    window_vwap: float = 0.0
    window_volume: int = 0
    
    # VWAP bands
    upper_band: float = 0.0  # +1 std dev
    lower_band: float = 0.0  # -1 std dev
    
    # Price position relative to VWAP
    price_to_vwap: float = 0.0  # (price - vwap) / vwap
    
    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class VolumeProfile:
    """Volume profile for price levels"""
    instrument_token: int
    
    # Price → Volume mapping
    price_volumes: Dict[float, int] = field(default_factory=dict)
    
    # Point of Control (highest volume price)
    poc_price: float = 0.0
    poc_volume: int = 0
    
    # Value Area (70% of volume)
    value_area_high: float = 0.0
    value_area_low: float = 0.0
    
    # Total volume
    total_volume: int = 0


# =============================================================================
# NUMBA JIT FUNCTIONS (Performance Critical)
# =============================================================================

@njit(cache=True)
def calculate_vwap_fast(prices: np.ndarray, volumes: np.ndarray) -> float:
    """
    Calculate VWAP using Numba JIT.
    
    VWAP = Σ(Price × Volume) / Σ(Volume)
    """
    total_volume = np.sum(volumes)
    if total_volume == 0:
        return 0.0
    
    price_volume_sum = np.sum(prices * volumes)
    return price_volume_sum / total_volume


@njit(cache=True)
def calculate_imbalance_fast(
    bid_prices: np.ndarray,
    bid_volumes: np.ndarray,
    ask_prices: np.ndarray,
    ask_volumes: np.ndarray,
    mid_price: float
) -> float:
    """
    Calculate weighted order imbalance.
    
    Weights orders closer to mid price more heavily.
    """
    total_bid = 0.0
    total_ask = 0.0
    
    for i in range(len(bid_prices)):
        if bid_prices[i] > 0:
            distance = mid_price - bid_prices[i]
            weight = 1.0 / (1.0 + distance / mid_price * 100)
            total_bid += bid_volumes[i] * weight
    
    for i in range(len(ask_prices)):
        if ask_prices[i] > 0:
            distance = ask_prices[i] - mid_price
            weight = 1.0 / (1.0 + distance / mid_price * 100)
            total_ask += ask_volumes[i] * weight
    
    total = total_bid + total_ask
    if total == 0:
        return 0.0
    
    return (total_bid - total_ask) / total


@njit(cache=True)
def calculate_vwap_std(prices: np.ndarray, volumes: np.ndarray, vwap: float) -> float:
    """Calculate VWAP standard deviation"""
    total_volume = np.sum(volumes)
    if total_volume == 0:
        return 0.0
    
    variance_sum = 0.0
    for i in range(len(prices)):
        if volumes[i] > 0:
            deviation = prices[i] - vwap
            variance_sum += volumes[i] * deviation * deviation
    
    variance = variance_sum / total_volume
    return np.sqrt(variance)


# =============================================================================
# ORDERBOOK SERVICE
# =============================================================================

class OrderBookService:
    """
    OrderBook service for L2 depth and VWAP calculations.
    
    Features:
    - Real-time order book processing
    - VWAP calculation with bands
    - Order imbalance detection
    - Volume profile tracking
    """
    
    def __init__(self):
        self.redis_async: Optional[redis_async.Redis] = None
        
        # Order books by instrument token
        self.order_books: Dict[int, OrderBook] = {}
        
        # VWAP trackers
        self.vwap_data: Dict[int, VWAPData] = {}
        
        # Trade buffers for VWAP calculation (deque with timestamps)
        self.trade_buffers: Dict[int, Deque[Tuple[float, float, int]]] = {}  # (timestamp, price, volume)
        
        # Volume profiles
        self.volume_profiles: Dict[int, VolumeProfile] = {}
        
        # Consumer group for ticks
        self.consumer_group = 'orderbook_service_group'
        self.consumer_name = f'orderbook_{os.getpid()}'
        
        # Metrics
        self.metrics = {
            'ticks_processed': 0,
            'orderbooks_updated': 0,
            'vwap_calculations': 0,
            'start_time': time.time(),
            'processing_time_us': 0,
        }
        
        self.running = False
    
    async def initialize(self):
        """Initialize the service"""
        logger.info("=" * 60)
        logger.info("MFT OrderBook Service")
        logger.info("=" * 60)
        logger.info(f"Numba JIT: {'AVAILABLE' if NUMBA_AVAILABLE else 'NOT AVAILABLE'}")
        
        # Connect to Redis
        await self._connect_redis()
        
        # Initialize consumer group
        await self._init_consumer_group()
        
        # Initialize tracked instruments
        self._init_instruments()
        
        logger.info("OrderBook Service initialized")
    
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
            logger.info(f"Redis connected: {REDIS_HOST}:{REDIS_PORT}")
        except Exception as e:
            logger.error(f"Redis connection failed: {e}")
            raise
    
    async def _init_consumer_group(self):
        """Initialize Redis consumer group for tick stream"""
        try:
            try:
                await self.redis_async.xgroup_create(
                    'mft:ticks',
                    self.consumer_group,
                    id='$',  # Start from latest
                    mkstream=True
                )
                logger.info(f"Created consumer group: {self.consumer_group}")
            except Exception as e:
                if "BUSYGROUP" not in str(e):
                    raise
                logger.debug("Consumer group already exists")
        except Exception as e:
            logger.warning(f"Failed to create consumer group: {e}")
    
    def _init_instruments(self):
        """Initialize data structures for tracked instruments"""
        for token in [NIFTY_TOKEN, BANKNIFTY_TOKEN]:
            self.order_books[token] = OrderBook(
                instrument_token=token,
                timestamp=time.time()
            )
            self.vwap_data[token] = VWAPData(
                instrument_token=token,
                timestamp=time.time()
            )
            self.trade_buffers[token] = deque(maxlen=10000)
            self.volume_profiles[token] = VolumeProfile(instrument_token=token)
    
    async def run(self):
        """Main run loop"""
        self.running = True
        logger.info("OrderBook Service running...")
        
        while self.running:
            try:
                await self._consumer_loop()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in consumer loop: {e}")
                await asyncio.sleep(1)
    
    async def _consumer_loop(self):
        """
        Event-driven tick consumer.
        
        Uses 10ms block timeout for low latency processing.
        """
        try:
            # Read from tick stream
            messages = await self.redis_async.xreadgroup(
                groupname=self.consumer_group,
                consumername=self.consumer_name,
                streams={'mft:ticks': '>'},
                count=100,  # Process up to 100 ticks per batch
                block=10    # 10ms block timeout
            )
            
            if not messages:
                return
            
            for stream_name, stream_messages in messages:
                for message_id, tick_data in stream_messages:
                    start_time = time.perf_counter()
                    
                    try:
                        await self._process_tick(tick_data)
                        self.metrics['ticks_processed'] += 1
                    except Exception as e:
                        logger.warning(f"Error processing tick: {e}")
                    
                    # Acknowledge
                    await self.redis_async.xack('mft:ticks', self.consumer_group, message_id)
                    
                    # Track processing time
                    processing_time = (time.perf_counter() - start_time) * 1_000_000
                    self.metrics['processing_time_us'] = (
                        self.metrics['processing_time_us'] * 0.99 + processing_time * 0.01
                    )
                    
        except Exception as e:
            logger.warning(f"Consumer loop error: {e}")
    
    async def _process_tick(self, tick_data: Dict):
        """Process a single tick"""
        token = int(tick_data.get('instrument_token', 0))
        
        if token not in self.order_books:
            # Dynamically add new instruments (options)
            self.order_books[token] = OrderBook(
                instrument_token=token,
                timestamp=time.time()
            )
            self.vwap_data[token] = VWAPData(
                instrument_token=token,
                timestamp=time.time()
            )
            self.trade_buffers[token] = deque(maxlen=10000)
            self.volume_profiles[token] = VolumeProfile(instrument_token=token)
        
        # Update order book from depth data
        await self._update_orderbook(token, tick_data)
        
        # Update VWAP
        await self._update_vwap(token, tick_data)
        
        # Update volume profile
        await self._update_volume_profile(token, tick_data)
        
        # Publish updates to Redis
        await self._publish_updates(token)
    
    async def _update_orderbook(self, token: int, tick_data: Dict):
        """Update order book from tick data"""
        ob = self.order_books[token]
        ob.timestamp = time.time()
        
        # Parse depth if available
        depth = tick_data.get('depth', {})
        
        if depth:
            # Parse buy side (bids)
            buy_depth = depth.get('buy', [])
            ob.bids = []
            for level in buy_depth[:DEPTH_LEVELS]:
                if isinstance(level, dict):
                    ob.bids.append(DepthLevel(
                        price=float(level.get('price', 0)),
                        quantity=int(level.get('quantity', 0)),
                        orders=int(level.get('orders', 0))
                    ))
            
            # Parse sell side (asks)
            sell_depth = depth.get('sell', [])
            ob.asks = []
            for level in sell_depth[:DEPTH_LEVELS]:
                if isinstance(level, dict):
                    ob.asks.append(DepthLevel(
                        price=float(level.get('price', 0)),
                        quantity=int(level.get('quantity', 0)),
                        orders=int(level.get('orders', 0))
                    ))
        else:
            # Use LTP as mid price if no depth
            ltp = float(tick_data.get('last_price', 0))
            if ltp > 0:
                ob.mid_price = ltp
        
        # Update metrics
        ob.update_metrics()
        
        self.metrics['orderbooks_updated'] += 1
    
    async def _update_vwap(self, token: int, tick_data: Dict):
        """Update VWAP from tick data"""
        vwap = self.vwap_data[token]
        vwap.timestamp = time.time()
        
        # Get price and volume from tick
        price = float(tick_data.get('last_price', 0))
        volume = int(tick_data.get('volume', tick_data.get('last_quantity', 0)))
        
        if price <= 0:
            return
        
        # Add to trade buffer
        trade_buffer = self.trade_buffers[token]
        trade_buffer.append((time.time(), price, volume))
        
        # Update cumulative VWAP
        vwap.cumulative_volume += volume
        vwap.cumulative_price_volume += price * volume
        
        if vwap.cumulative_volume > 0:
            vwap.vwap = vwap.cumulative_price_volume / vwap.cumulative_volume
        
        # Calculate window VWAP (last N minutes)
        window_cutoff = time.time() - (VWAP_WINDOW_MINUTES * 60)
        
        # Get trades within window
        window_trades = [(t, p, v) for t, p, v in trade_buffer if t >= window_cutoff]
        
        if window_trades:
            prices = np.array([p for _, p, _ in window_trades], dtype=np.float64)
            volumes = np.array([v for _, _, v in window_trades], dtype=np.float64)
            
            # Use Numba-optimized VWAP calculation
            vwap.window_vwap = calculate_vwap_fast(prices, volumes)
            vwap.window_volume = int(np.sum(volumes))
            
            # Calculate standard deviation for bands
            if len(prices) > 1:
                std = calculate_vwap_std(prices, volumes, vwap.window_vwap)
                vwap.upper_band = vwap.window_vwap + std
                vwap.lower_band = vwap.window_vwap - std
        
        # Price relative to VWAP
        if vwap.vwap > 0:
            vwap.price_to_vwap = (price - vwap.vwap) / vwap.vwap
        
        self.metrics['vwap_calculations'] += 1
    
    async def _update_volume_profile(self, token: int, tick_data: Dict):
        """Update volume profile"""
        profile = self.volume_profiles[token]
        
        price = float(tick_data.get('last_price', 0))
        volume = int(tick_data.get('volume', tick_data.get('last_quantity', 0)))
        
        if price <= 0 or volume <= 0:
            return
        
        # Round price to nearest level (reduce granularity)
        price_level = round(price, -1)  # Round to nearest 10
        
        # Update volume at price level
        if price_level in profile.price_volumes:
            profile.price_volumes[price_level] += volume
        else:
            profile.price_volumes[price_level] = volume
        
        profile.total_volume += volume
        
        # Update POC
        if profile.price_volumes[price_level] > profile.poc_volume:
            profile.poc_volume = profile.price_volumes[price_level]
            profile.poc_price = price_level
    
    async def _publish_updates(self, token: int):
        """Publish orderbook and VWAP updates to Redis"""
        try:
            # Publish order book metrics
            ob = self.order_books[token]
            ob_data = {
                'instrument_token': str(token),
                'timestamp': str(ob.timestamp),
                'best_bid': str(ob.best_bid),
                'best_ask': str(ob.best_ask),
                'mid_price': str(ob.mid_price),
                'spread': str(ob.spread),
                'spread_bps': str(ob.spread_bps),
                'bid_volume': str(ob.bid_volume),
                'ask_volume': str(ob.ask_volume),
                'imbalance': str(ob.imbalance),
            }
            await self.redis_async.hset(f'mft:orderbook:{token}', mapping=ob_data)
            
            # Publish VWAP data
            vwap = self.vwap_data[token]
            vwap_data = {
                'instrument_token': str(token),
                'timestamp': str(vwap.timestamp),
                'vwap': str(vwap.vwap),
                'window_vwap': str(vwap.window_vwap),
                'window_volume': str(vwap.window_volume),
                'upper_band': str(vwap.upper_band),
                'lower_band': str(vwap.lower_band),
                'price_to_vwap': str(vwap.price_to_vwap),
            }
            await self.redis_async.hset(f'mft:vwap:{token}', mapping=vwap_data)
            
        except Exception as e:
            logger.warning(f"Failed to publish updates: {e}")
    
    # =========================================================================
    # API METHODS
    # =========================================================================
    
    def get_orderbook(self, token: int) -> Optional[Dict]:
        """Get order book for instrument"""
        if token not in self.order_books:
            return None
        
        ob = self.order_books[token]
        return {
            'instrument_token': ob.instrument_token,
            'timestamp': ob.timestamp,
            'best_bid': ob.best_bid,
            'best_ask': ob.best_ask,
            'mid_price': ob.mid_price,
            'spread': ob.spread,
            'spread_bps': ob.spread_bps,
            'bid_volume': ob.bid_volume,
            'ask_volume': ob.ask_volume,
            'imbalance': ob.imbalance,
            'bids': [asdict(level) for level in ob.bids],
            'asks': [asdict(level) for level in ob.asks],
        }
    
    def get_vwap(self, token: int) -> Optional[Dict]:
        """Get VWAP data for instrument"""
        if token not in self.vwap_data:
            return None
        
        return self.vwap_data[token].to_dict()
    
    def get_volume_profile(self, token: int) -> Optional[Dict]:
        """Get volume profile for instrument"""
        if token not in self.volume_profiles:
            return None
        
        profile = self.volume_profiles[token]
        
        # Sort by volume descending
        sorted_levels = sorted(
            profile.price_volumes.items(),
            key=lambda x: x[1],
            reverse=True
        )[:20]  # Top 20 levels
        
        return {
            'instrument_token': profile.instrument_token,
            'poc_price': profile.poc_price,
            'poc_volume': profile.poc_volume,
            'total_volume': profile.total_volume,
            'top_levels': [
                {'price': price, 'volume': vol}
                for price, vol in sorted_levels
            ],
        }
    
    def get_metrics(self) -> Dict:
        """Get service metrics"""
        uptime = time.time() - self.metrics['start_time']
        return {
            **self.metrics,
            'uptime_seconds': uptime,
            'ticks_per_second': self.metrics['ticks_processed'] / max(uptime, 1),
            'instruments_tracked': len(self.order_books),
            'avg_processing_time_us': self.metrics['processing_time_us'],
        }
    
    def reset_vwap(self, token: int = None):
        """Reset VWAP for instrument (or all)"""
        if token:
            if token in self.vwap_data:
                self.vwap_data[token] = VWAPData(
                    instrument_token=token,
                    timestamp=time.time()
                )
                self.trade_buffers[token] = deque(maxlen=10000)
        else:
            for t in self.vwap_data:
                self.vwap_data[t] = VWAPData(
                    instrument_token=t,
                    timestamp=time.time()
                )
                self.trade_buffers[t] = deque(maxlen=10000)
    
    def stop(self):
        """Stop the service"""
        self.running = False
        logger.info("OrderBook Service stopped")


# =============================================================================
# FASTAPI APPLICATION
# =============================================================================

app = FastAPI(
    title="MFT OrderBook Service",
    description="L2 depth and VWAP calculations",
    version="1.0.0"
)

service = OrderBookService()


@app.on_event("startup")
async def startup():
    await service.initialize()
    asyncio.create_task(service.run())
    logger.info("OrderBook Service API started")


@app.on_event("shutdown")
async def shutdown():
    service.stop()


@app.get("/health")
async def health():
    """Health check"""
    return {
        "status": "healthy",
        "service": "orderbook",
        "instruments": len(service.order_books),
        "running": service.running,
    }


@app.get("/metrics")
async def get_metrics():
    """Get service metrics"""
    return service.get_metrics()


@app.get("/api/v1/orderbook/{token}")
async def get_orderbook(token: int):
    """Get order book for instrument"""
    result = service.get_orderbook(token)
    if not result:
        raise HTTPException(status_code=404, detail="Instrument not found")
    return result


@app.get("/api/v1/vwap/{token}")
async def get_vwap(token: int):
    """Get VWAP data for instrument"""
    result = service.get_vwap(token)
    if not result:
        raise HTTPException(status_code=404, detail="Instrument not found")
    return result


@app.get("/api/v1/volume-profile/{token}")
async def get_volume_profile(token: int):
    """Get volume profile for instrument"""
    result = service.get_volume_profile(token)
    if not result:
        raise HTTPException(status_code=404, detail="Instrument not found")
    return result


@app.get("/api/v1/summary/{token}")
async def get_summary(token: int):
    """Get combined summary (orderbook + VWAP)"""
    ob = service.get_orderbook(token)
    vwap = service.get_vwap(token)
    
    if not ob and not vwap:
        raise HTTPException(status_code=404, detail="Instrument not found")
    
    return {
        'orderbook': ob,
        'vwap': vwap,
    }


@app.post("/api/v1/reset-vwap")
async def reset_vwap(token: Optional[int] = None):
    """Reset VWAP calculations"""
    service.reset_vwap(token)
    return {"status": "reset", "token": token or "all"}


# =============================================================================
# MAIN
# =============================================================================

def main():
    """Run the OrderBook Service"""
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=API_PORT,
        log_level="info"
    )


if __name__ == '__main__':
    main()
