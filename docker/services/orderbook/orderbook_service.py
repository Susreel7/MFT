#!/usr/bin/env python3
"""
MFT Trading System - Order Book Service
=========================================
High-performance order book service that:
- Consumes ticks and depth from Redis Streams
- Maintains L2 order books for all instruments
- Calculates real-time VWAP, OI, spread, imbalance
- Exposes REST API for queries
"""

import os
import sys
import time
import asyncio
import logging
import threading
from datetime import datetime
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from collections import defaultdict
import statistics

# Third-party imports
import redis
from aiohttp import web
import orjson
from prometheus_client import Counter, Histogram, Gauge, generate_latest
import numpy as np

# Configure logging
logging.basicConfig(
    level=getattr(logging, os.environ.get('LOG_LEVEL', 'INFO').upper()),
    format='%(asctime)s.%(msecs)03d | %(levelname)-8s | %(name)s | %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('OrderBookService')

# =============================================================================
# CONFIGURATION
# =============================================================================

@dataclass
class Config:
    """Service configuration from environment variables"""
    redis_host: str = os.environ.get('REDIS_HOST', 'redis-master')
    redis_port: int = int(os.environ.get('REDIS_PORT', 6379))
    redis_password: str = os.environ.get('REDIS_PASSWORD', '')
    api_port: int = int(os.environ.get('ORDERBOOK_PORT', 8002))
    tick_stream: str = os.environ.get('TICK_STREAM', 'mft:ticks')
    depth_stream: str = os.environ.get('DEPTH_STREAM', 'mft:depth')
    oi_stream: str = os.environ.get('OI_STREAM', 'mft:oi')
    consumer_group: str = os.environ.get('CONSUMER_GROUP', 'orderbook_service')
    consumer_name: str = os.environ.get('CONSUMER_NAME', 'consumer_1')
    batch_size: int = int(os.environ.get('BATCH_SIZE', 100))
    vwap_window_sec: int = int(os.environ.get('VWAP_WINDOW_SEC', 300))

config = Config()

# =============================================================================
# METRICS
# =============================================================================

UPDATES_PROCESSED = Counter('orderbook_updates_processed_total', 'Total updates processed', ['type'])
PROCESSING_LATENCY = Histogram('orderbook_processing_latency_seconds', 'Processing latency',
                               buckets=[.00001, .00005, .0001, .0005, .001, .005, .01, .05])
ACTIVE_BOOKS = Gauge('orderbook_active_books', 'Number of active order books')
STREAM_LAG = Gauge('orderbook_stream_lag', 'Redis stream consumer lag', ['stream'])

# =============================================================================
# LATENCY TRACKER
# =============================================================================

class LatencyTracker:
    """Track latency statistics"""
    
    def __init__(self, window_size: int = 10000):
        self.window_size = window_size
        self.latencies: List[float] = []
        self.lock = threading.Lock()
        self.total_count = 0
        self.min_latency = float('inf')
        self.max_latency = 0.0
        
    def record(self, latency_ns: float):
        with self.lock:
            self.latencies.append(latency_ns)
            self.total_count += 1
            self.min_latency = min(self.min_latency, latency_ns)
            self.max_latency = max(self.max_latency, latency_ns)
            if len(self.latencies) > self.window_size:
                self.latencies = self.latencies[-self.window_size:]
    
    def get_stats(self) -> Dict[str, Any]:
        with self.lock:
            if not self.latencies:
                return {'count': 0, 'min_us': 0, 'max_us': 0, 'avg_us': 0, 'p50_us': 0, 'p95_us': 0, 'p99_us': 0}
            
            sorted_latencies = sorted(self.latencies)
            n = len(sorted_latencies)
            
            return {
                'count': self.total_count,
                'min_us': self.min_latency / 1000,
                'max_us': self.max_latency / 1000,
                'avg_us': statistics.mean(sorted_latencies) / 1000,
                'p50_us': sorted_latencies[int(n * 0.5)] / 1000,
                'p95_us': sorted_latencies[int(n * 0.95)] / 1000,
                'p99_us': sorted_latencies[min(int(n * 0.99), n - 1)] / 1000
            }
    
    def reset(self):
        with self.lock:
            self.latencies = []
            self.total_count = 0
            self.min_latency = float('inf')
            self.max_latency = 0.0

# Global latency tracker
update_latency_tracker = LatencyTracker()

# =============================================================================
# PRICE LEVEL & ORDER BOOK
# =============================================================================

@dataclass
class PriceLevel:
    """Single price level in order book"""
    price: float = 0.0
    quantity: int = 0
    order_count: int = 0
    
    def is_valid(self) -> bool:
        return self.price > 0 and self.quantity > 0

@dataclass
class VWAPData:
    """Rolling VWAP calculation"""
    trades: List[Tuple[float, int, float]] = field(default_factory=list)  # (price, qty, timestamp)
    window_sec: int = 300
    
    def add_trade(self, price: float, quantity: int, timestamp: float):
        self.trades.append((price, quantity, timestamp))
        self._prune(timestamp)
    
    def _prune(self, current_time: float):
        cutoff = current_time - self.window_sec
        self.trades = [(p, q, t) for p, q, t in self.trades if t >= cutoff]
    
    @property
    def vwap(self) -> float:
        if not self.trades:
            return 0.0
        total_value = sum(p * q for p, q, _ in self.trades)
        total_qty = sum(q for _, q, _ in self.trades)
        return total_value / total_qty if total_qty > 0 else 0.0
    
    @property
    def volume(self) -> int:
        return sum(q for _, q, _ in self.trades)
    
    @property
    def trade_count(self) -> int:
        return len(self.trades)

@dataclass
class OpenInterestData:
    """Open interest tracking"""
    current_oi: int = 0
    previous_oi: int = 0
    day_high_oi: int = 0
    day_low_oi: int = 0
    last_update: float = 0.0
    
    def update(self, oi: int, timestamp: float):
        self.previous_oi = self.current_oi
        self.current_oi = oi
        if self.day_high_oi == 0 or oi > self.day_high_oi:
            self.day_high_oi = oi
        if self.day_low_oi == 0 or oi < self.day_low_oi:
            self.day_low_oi = oi
        self.last_update = timestamp
    
    @property
    def change(self) -> int:
        return self.current_oi - self.previous_oi

class OrderBook:
    """L2 Order Book with real-time metrics"""
    
    L2_DEPTH = 5
    
    def __init__(self, instrument_token: int, symbol: str = "", vwap_window: int = 300):
        self.instrument_token = instrument_token
        self.symbol = symbol
        
        # L2 book (top 5 levels)
        self.bids: List[PriceLevel] = [PriceLevel() for _ in range(self.L2_DEPTH)]
        self.asks: List[PriceLevel] = [PriceLevel() for _ in range(self.L2_DEPTH)]
        
        # Summary data
        self.best_bid = 0.0
        self.best_ask = 0.0
        self.mid_price = 0.0
        self.spread = 0.0
        self.spread_bps = 0.0
        self.last_price = 0.0
        self.last_quantity = 0
        
        # Metrics
        self.vwap_data = VWAPData(window_sec=vwap_window)
        self.oi_data = OpenInterestData()
        
        # Statistics
        self.update_count = 0
        self.last_update_time = 0.0
        self.lock = threading.Lock()
        
        # Latency tracking
        self.latency_tracker = LatencyTracker()
    
    def update_depth(self, bids: List[Dict], asks: List[Dict], timestamp: float):
        """Update order book depth"""
        start_time = time.perf_counter_ns()
        
        with self.lock:
            # Update bids
            for i, bid in enumerate(bids[:self.L2_DEPTH]):
                self.bids[i] = PriceLevel(
                    price=float(bid.get('price', 0)),
                    quantity=int(bid.get('quantity', 0)),
                    order_count=int(bid.get('orders', 0))
                )
            
            # Update asks
            for i, ask in enumerate(asks[:self.L2_DEPTH]):
                self.asks[i] = PriceLevel(
                    price=float(ask.get('price', 0)),
                    quantity=int(ask.get('quantity', 0)),
                    order_count=int(ask.get('orders', 0))
                )
            
            # Recalculate summary
            self._calculate_summary()
            
            self.update_count += 1
            self.last_update_time = timestamp
        
        # Record latency
        latency_ns = time.perf_counter_ns() - start_time
        self.latency_tracker.record(latency_ns)
        update_latency_tracker.record(latency_ns)
    
    def update_tick(self, tick: Dict, timestamp: float):
        """Update from tick data"""
        start_time = time.perf_counter_ns()
        
        with self.lock:
            self.last_price = float(tick.get('last_price', 0))
            self.last_quantity = int(tick.get('last_quantity', 0))
            
            # Add to VWAP
            if self.last_price > 0 and self.last_quantity > 0:
                self.vwap_data.add_trade(self.last_price, self.last_quantity, timestamp)
            
            # Update OI if present
            if 'oi' in tick:
                self.oi_data.update(int(tick['oi']), timestamp)
            
            # Update depth if present
            if all(f'bid0_price' in tick for _ in [1]):
                self._update_depth_from_flat(tick)
            
            self.update_count += 1
            self.last_update_time = timestamp
        
        latency_ns = time.perf_counter_ns() - start_time
        self.latency_tracker.record(latency_ns)
        update_latency_tracker.record(latency_ns)
    
    def _update_depth_from_flat(self, data: Dict):
        """Update depth from flat key format"""
        for i in range(self.L2_DEPTH):
            bid_price = data.get(f'bid{i}_price')
            if bid_price:
                self.bids[i] = PriceLevel(
                    price=float(bid_price),
                    quantity=int(data.get(f'bid{i}_qty', 0)),
                    order_count=int(data.get(f'bid{i}_orders', 0))
                )
            
            ask_price = data.get(f'ask{i}_price')
            if ask_price:
                self.asks[i] = PriceLevel(
                    price=float(ask_price),
                    quantity=int(data.get(f'ask{i}_qty', 0)),
                    order_count=int(data.get(f'ask{i}_orders', 0))
                )
        
        self._calculate_summary()
    
    def _calculate_summary(self):
        """Calculate summary metrics"""
        self.best_bid = self.bids[0].price if self.bids[0].is_valid() else 0.0
        self.best_ask = self.asks[0].price if self.asks[0].is_valid() else 0.0
        
        if self.best_bid > 0 and self.best_ask > 0:
            self.mid_price = (self.best_bid + self.best_ask) / 2
            self.spread = self.best_ask - self.best_bid
            self.spread_bps = (self.spread / self.mid_price) * 10000
        else:
            self.mid_price = 0.0
            self.spread = 0.0
            self.spread_bps = 0.0
    
    @property
    def imbalance(self) -> float:
        """Calculate order book imbalance"""
        with self.lock:
            total_bid_qty = sum(level.quantity for level in self.bids if level.is_valid())
            total_ask_qty = sum(level.quantity for level in self.asks if level.is_valid())
            total = total_bid_qty + total_ask_qty
            if total == 0:
                return 0.0
            return (total_bid_qty - total_ask_qty) / total
    
    @property
    def tob_imbalance(self) -> float:
        """Top-of-book imbalance"""
        with self.lock:
            bid_qty = self.bids[0].quantity if self.bids[0].is_valid() else 0
            ask_qty = self.asks[0].quantity if self.asks[0].is_valid() else 0
            total = bid_qty + ask_qty
            if total == 0:
                return 0.0
            return (bid_qty - ask_qty) / total
    
    def get_snapshot(self) -> Dict[str, Any]:
        """Get current order book snapshot"""
        with self.lock:
            return {
                'instrument_token': self.instrument_token,
                'symbol': self.symbol,
                'best_bid': self.best_bid,
                'best_ask': self.best_ask,
                'mid_price': self.mid_price,
                'spread': self.spread,
                'spread_bps': self.spread_bps,
                'last_price': self.last_price,
                'imbalance': self.imbalance,
                'tob_imbalance': self.tob_imbalance,
                'bids': [{'price': b.price, 'quantity': b.quantity, 'orders': b.order_count} 
                         for b in self.bids if b.is_valid()],
                'asks': [{'price': a.price, 'quantity': a.quantity, 'orders': a.order_count}
                         for a in self.asks if a.is_valid()],
                'update_count': self.update_count,
                'last_update_time': self.last_update_time
            }
    
    def get_vwap(self) -> Dict[str, Any]:
        """Get VWAP data"""
        with self.lock:
            return {
                'instrument_token': self.instrument_token,
                'vwap': self.vwap_data.vwap,
                'volume': self.vwap_data.volume,
                'trade_count': self.vwap_data.trade_count
            }
    
    def get_oi(self) -> Dict[str, Any]:
        """Get open interest data"""
        with self.lock:
            return {
                'instrument_token': self.instrument_token,
                'current_oi': self.oi_data.current_oi,
                'previous_oi': self.oi_data.previous_oi,
                'change': self.oi_data.change,
                'day_high_oi': self.oi_data.day_high_oi,
                'day_low_oi': self.oi_data.day_low_oi,
                'last_update': self.oi_data.last_update
            }
    
    def get_latency_stats(self) -> Dict[str, Any]:
        """Get latency statistics for this book"""
        return self.latency_tracker.get_stats()

# =============================================================================
# ORDER BOOK MANAGER
# =============================================================================

class OrderBookManager:
    """Manages multiple order books and consumes Redis streams"""
    
    def __init__(self, config: Config):
        self.config = config
        self.books: Dict[int, OrderBook] = {}
        self.redis_client: Optional[redis.Redis] = None
        self.running = False
        self.consumer_thread: Optional[threading.Thread] = None
        self.stats = {
            'tick_updates': 0,
            'depth_updates': 0,
            'oi_updates': 0,
            'parse_errors': 0
        }
        self.lock = threading.Lock()
    
    def connect(self) -> bool:
        """Connect to Redis"""
        try:
            self.redis_client = redis.Redis(
                host=self.config.redis_host,
                port=self.config.redis_port,
                password=self.config.redis_password or None,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=1
            )
            self.redis_client.ping()
            logger.info(f"Connected to Redis at {self.config.redis_host}:{self.config.redis_port}")
            
            # Create consumer groups
            self._create_consumer_groups()
            
            return True
        except Exception as e:
            logger.error(f"Failed to connect to Redis: {e}")
            return False
    
    def _create_consumer_groups(self):
        """Create consumer groups for streams"""
        streams = [self.config.tick_stream, self.config.depth_stream, self.config.oi_stream]
        for stream in streams:
            try:
                self.redis_client.xgroup_create(stream, self.config.consumer_group, id='0', mkstream=True)
                logger.debug(f"Created consumer group for {stream}")
            except redis.ResponseError as e:
                if 'BUSYGROUP' not in str(e):
                    logger.warning(f"Could not create consumer group for {stream}: {e}")
    
    def get_or_create_book(self, instrument_token: int, symbol: str = "") -> OrderBook:
        """Get or create order book for instrument"""
        with self.lock:
            if instrument_token not in self.books:
                self.books[instrument_token] = OrderBook(
                    instrument_token, symbol, self.config.vwap_window_sec
                )
                ACTIVE_BOOKS.set(len(self.books))
                logger.info(f"Created order book for {instrument_token} ({symbol})")
            return self.books[instrument_token]
    
    def get_book(self, instrument_token: int) -> Optional[OrderBook]:
        """Get order book by instrument token"""
        with self.lock:
            return self.books.get(instrument_token)
    
    def get_all_books(self) -> List[int]:
        """Get all instrument tokens"""
        with self.lock:
            return list(self.books.keys())
    
    def start_consumer(self):
        """Start consuming from Redis streams"""
        if self.running:
            return
        
        self.running = True
        self.consumer_thread = threading.Thread(target=self._consumer_loop, daemon=True)
        self.consumer_thread.start()
        logger.info("Started stream consumer")
    
    def stop_consumer(self):
        """Stop consumer"""
        self.running = False
        if self.consumer_thread:
            self.consumer_thread.join(timeout=5)
    
    def _consumer_loop(self):
        """Main consumer loop"""
        streams = {
            self.config.tick_stream: '>',
            self.config.depth_stream: '>',
            self.config.oi_stream: '>'
        }
        
        while self.running:
            try:
                # Read from multiple streams
                result = self.redis_client.xreadgroup(
                    self.config.consumer_group,
                    self.config.consumer_name,
                    streams,
                    count=self.config.batch_size,
                    block=100  # 100ms timeout
                )
                
                if not result:
                    continue
                
                for stream_name, messages in result:
                    for msg_id, fields in messages:
                        self._process_message(stream_name, msg_id, fields)
                        
                        # Acknowledge message
                        self.redis_client.xack(stream_name, self.config.consumer_group, msg_id)
                        
            except Exception as e:
                logger.error(f"Consumer error: {e}")
                time.sleep(0.1)
    
    def _process_message(self, stream_name: str, msg_id: str, fields: Dict):
        """Process a single message from stream"""
        try:
            instrument_token = int(fields.get('instrument_token', 0))
            if instrument_token == 0:
                return
            
            timestamp = float(fields.get('timestamp', time.time() * 1e9)) / 1e9
            book = self.get_or_create_book(instrument_token)
            
            if stream_name == self.config.tick_stream:
                book.update_tick(fields, timestamp)
                self.stats['tick_updates'] += 1
                UPDATES_PROCESSED.labels(type='tick').inc()
                
            elif stream_name == self.config.depth_stream:
                # Parse depth from flat format
                book._update_depth_from_flat(fields)
                self.stats['depth_updates'] += 1
                UPDATES_PROCESSED.labels(type='depth').inc()
                
            elif stream_name == self.config.oi_stream:
                oi = int(fields.get('oi', 0))
                book.oi_data.update(oi, timestamp)
                self.stats['oi_updates'] += 1
                UPDATES_PROCESSED.labels(type='oi').inc()
                
        except Exception as e:
            logger.warning(f"Failed to process message: {e}")
            self.stats['parse_errors'] += 1
    
    def get_stats(self) -> Dict[str, Any]:
        """Get manager statistics"""
        return {
            **self.stats,
            'active_books': len(self.books),
            'latency': update_latency_tracker.get_stats()
        }

# =============================================================================
# HTTP API
# =============================================================================

class OrderBookService:
    """Order Book REST API Service"""
    
    def __init__(self, config: Config):
        self.config = config
        self.manager = OrderBookManager(config)
        self.start_time = time.time()
        self.app = web.Application()
        self._setup_routes()
    
    def _setup_routes(self):
        """Set up HTTP routes"""
        self.app.router.add_get('/health', self.handle_health)
        self.app.router.add_get('/ready', self.handle_ready)
        self.app.router.add_get('/metrics', self.handle_metrics)
        self.app.router.add_get('/stats', self.handle_stats)
        self.app.router.add_get('/latency', self.handle_latency)
        self.app.router.add_get('/instruments', self.handle_instruments)
        self.app.router.add_get('/book/{instrument}', self.handle_book)
        self.app.router.add_get('/vwap/{instrument}', self.handle_vwap)
        self.app.router.add_get('/oi/{instrument}', self.handle_oi)
        self.app.router.add_get('/spread/{instrument}', self.handle_spread)
        self.app.router.add_get('/imbalance/{instrument}', self.handle_imbalance)
        self.app.router.add_get('/latency/{instrument}', self.handle_book_latency)
        self.app.router.add_get('/books', self.handle_all_books)
    
    async def handle_health(self, request):
        return web.json_response({
            'status': 'healthy',
            'service': 'orderbook',
            'timestamp': datetime.utcnow().isoformat(),
            'uptime_seconds': time.time() - self.start_time
        })
    
    async def handle_ready(self, request):
        ready = self.manager.redis_client is not None
        return web.json_response({
            'ready': ready,
            'active_books': len(self.manager.books)
        }, status=200 if ready else 503)
    
    async def handle_metrics(self, request):
        return web.Response(
            body=generate_latest(),
            content_type='text/plain; version=0.0.4'
        )
    
    async def handle_stats(self, request):
        return web.json_response({
            'service': 'orderbook',
            'uptime_seconds': time.time() - self.start_time,
            **self.manager.get_stats()
        })
    
    async def handle_latency(self, request):
        return web.json_response({
            'update_processing': update_latency_tracker.get_stats()
        })
    
    async def handle_instruments(self, request):
        instruments = self.manager.get_all_books()
        return web.json_response({
            'count': len(instruments),
            'instruments': instruments
        })
    
    async def handle_book(self, request):
        instrument = int(request.match_info['instrument'])
        book = self.manager.get_book(instrument)
        if not book:
            return web.json_response({'error': 'Instrument not found'}, status=404)
        return web.json_response(book.get_snapshot())
    
    async def handle_vwap(self, request):
        instrument = int(request.match_info['instrument'])
        book = self.manager.get_book(instrument)
        if not book:
            return web.json_response({'error': 'Instrument not found'}, status=404)
        return web.json_response(book.get_vwap())
    
    async def handle_oi(self, request):
        instrument = int(request.match_info['instrument'])
        book = self.manager.get_book(instrument)
        if not book:
            return web.json_response({'error': 'Instrument not found'}, status=404)
        return web.json_response(book.get_oi())
    
    async def handle_spread(self, request):
        instrument = int(request.match_info['instrument'])
        book = self.manager.get_book(instrument)
        if not book:
            return web.json_response({'error': 'Instrument not found'}, status=404)
        with book.lock:
            return web.json_response({
                'instrument_token': instrument,
                'best_bid': book.best_bid,
                'best_ask': book.best_ask,
                'spread': book.spread,
                'spread_bps': book.spread_bps,
                'mid_price': book.mid_price
            })
    
    async def handle_imbalance(self, request):
        instrument = int(request.match_info['instrument'])
        book = self.manager.get_book(instrument)
        if not book:
            return web.json_response({'error': 'Instrument not found'}, status=404)
        return web.json_response({
            'instrument_token': instrument,
            'book_imbalance': book.imbalance,
            'tob_imbalance': book.tob_imbalance
        })
    
    async def handle_book_latency(self, request):
        instrument = int(request.match_info['instrument'])
        book = self.manager.get_book(instrument)
        if not book:
            return web.json_response({'error': 'Instrument not found'}, status=404)
        return web.json_response({
            'instrument_token': instrument,
            **book.get_latency_stats()
        })
    
    async def handle_all_books(self, request):
        books = []
        for instrument in self.manager.get_all_books():
            book = self.manager.get_book(instrument)
            if book:
                books.append(book.get_snapshot())
        return web.json_response(books)
    
    def start(self):
        """Start the service"""
        logger.info("Starting Order Book Service...")
        
        # Connect to Redis
        if not self.manager.connect():
            logger.error("Failed to connect to Redis")
            return
        
        # Start consumer
        self.manager.start_consumer()
        
        # Start HTTP server
        logger.info(f"Starting HTTP server on port {self.config.api_port}")
        web.run_app(self.app, host='0.0.0.0', port=self.config.api_port, print=None)

# =============================================================================
# MAIN
# =============================================================================

def main():
    logger.info("=" * 60)
    logger.info("MFT Trading System - Order Book Service")
    logger.info("=" * 60)
    logger.info(f"Redis: {config.redis_host}:{config.redis_port}")
    logger.info(f"API Port: {config.api_port}")
    logger.info(f"VWAP Window: {config.vwap_window_sec}s")
    logger.info("=" * 60)
    
    service = OrderBookService(config)
    service.start()

if __name__ == '__main__':
    main()

