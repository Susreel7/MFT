#!/usr/bin/env python3
"""
MFT Trading System - Feature Engine Service
============================================

High-performance feature calculation service with:
- Numba JIT compilation for C-speed calculations
- GC control during hot path
- Lock-free latency tracking
- orjson with numpy serialization support

Performance Target: <100 μs per feature calculation
"""

import os
import sys
import gc
import time
import threading
import signal
from datetime import datetime
from typing import Dict, List, Optional
from http.server import HTTPServer, BaseHTTPRequestHandler
import urllib.parse

import numpy as np

# Numba JIT (optional but recommended)
try:
    from numba import jit
    NUMBA_AVAILABLE = True
except ImportError:
    NUMBA_AVAILABLE = False
    def jit(*args, **kwargs):
        def decorator(func):
            return func
        return decorator

# orjson with numpy support
try:
    import orjson
    def json_dumps(obj):
        return orjson.dumps(obj, option=orjson.OPT_SERIALIZE_NUMPY).decode('utf-8')
    def json_loads(s):
        return orjson.loads(s)
except ImportError:
    import json
    class NumpyEncoder(json.JSONEncoder):
        def default(self, obj):
            if isinstance(obj, np.integer):
                return int(obj)
            if isinstance(obj, np.floating):
                return float(obj)
            if isinstance(obj, np.ndarray):
                return obj.tolist()
            return super().default(obj)
    def json_dumps(obj):
        return json.dumps(obj, cls=NumpyEncoder)
    def json_loads(s):
        return json.loads(s)

import redis

# =============================================================================
# CONFIGURATION
# =============================================================================

REDIS_HOST = os.getenv('REDIS_HOST', 'redis-master')
REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))
REDIS_PASSWORD = os.getenv('REDIS_PASSWORD', '')
API_PORT = int(os.getenv('API_PORT', 8003))
TICK_STREAM = os.getenv('TICK_STREAM', 'mft:ticks')
CALCULATION_INTERVAL_MS = int(os.getenv('CALCULATION_INTERVAL_MS', 25))
DEFAULT_INSTRUMENTS = os.getenv('DEFAULT_INSTRUMENTS', '256265,260105')

GC_COLLECTION_INTERVAL = 200

# =============================================================================
# LOGGING
# =============================================================================

def log_info(msg):
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f"[{ts}] [INFO] {msg}", flush=True)

def log_error(msg):
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f"[{ts}] [ERROR] {msg}", flush=True)

# =============================================================================
# JIT-COMPILED CALCULATIONS
# =============================================================================

@jit(nopython=True, cache=True, fastmath=True)
def calc_momentum(prices: np.ndarray, n: int):
    """Calculate momentum indicators"""
    if n < 21:
        return 0.0, 0.0, 0.0
    roc_5 = (prices[n-1] / prices[n-6] - 1.0) * 100.0 if n > 5 else 0.0
    roc_10 = (prices[n-1] / prices[n-11] - 1.0) * 100.0 if n > 10 else 0.0
    roc_20 = (prices[n-1] / prices[n-21] - 1.0) * 100.0 if n > 20 else 0.0
    return roc_5, roc_10, roc_20

@jit(nopython=True, cache=True, fastmath=True)
def calc_vwap(total_pv: float, total_vol: int, spot: float):
    """Calculate VWAP and deviation"""
    if total_vol <= 0:
        return spot, 0.0
    vwap = total_pv / total_vol
    deviation = (spot - vwap) / vwap * 100.0 if vwap > 0 else 0.0
    return vwap, deviation

@jit(nopython=True, cache=True, fastmath=True)
def calc_range(high: float, low: float, spot: float):
    """Calculate range metrics"""
    day_range = high - low
    if low <= 0:
        return 0.0, 0.5
    range_pct = day_range / low * 100.0
    pos_in_range = (spot - low) / day_range if day_range > 0 else 0.5
    return range_pct, pos_in_range

@jit(nopython=True, cache=True, fastmath=True)
def calc_orderflow(buy_vol: int, sell_vol: int):
    """Calculate order flow metrics"""
    total = buy_vol + sell_vol
    if total <= 0:
        return 0.0, 0.0, 0.0
    buy_ratio = buy_vol / total
    sell_ratio = sell_vol / total
    delta = (buy_vol - sell_vol) / total
    return buy_ratio, sell_ratio, delta

@jit(nopython=True, cache=True, fastmath=True)
def calc_spread(bid: float, ask: float, bid_qty: int, ask_qty: int):
    """Calculate spread and depth imbalance"""
    if bid <= 0:
        return 0.0, 0.0
    spread = (ask - bid) / bid * 100.0
    total_qty = bid_qty + ask_qty
    depth_imb = (bid_qty - ask_qty) / total_qty if total_qty > 0 else 0.0
    return spread, depth_imb

# =============================================================================
# LATENCY TRACKER
# =============================================================================

class LatencyTracker:
    """Lock-free latency tracking with numpy"""
    
    __slots__ = ('buffer', 'idx', 'count', '_min', '_max', '_sum', 'size')
    
    def __init__(self, size: int = 2000):
        self.size = size
        self.buffer = np.zeros(size, dtype=np.float64)
        self.idx = 0
        self.count = 0
        self._min = float('inf')
        self._max = 0.0
        self._sum = 0.0
    
    def record(self, latency_ns: float):
        idx = self.idx % self.size
        old = self.buffer[idx]
        self.buffer[idx] = latency_ns
        self._sum = self._sum - old + latency_ns
        self.idx += 1
        self.count += 1
        if latency_ns < self._min:
            self._min = latency_ns
        if latency_ns > self._max:
            self._max = latency_ns
    
    def get_stats(self) -> Dict:
        n = min(self.count, self.size)
        if n == 0:
            return {'count': 0, 'min_us': 0.0, 'avg_us': 0.0, 'p50_us': 0.0, 'p99_us': 0.0}
        
        data = np.sort(self.buffer[:n])
        return {
            'count': int(self.count),
            'min_us': float(round(self._min / 1000, 2)),
            'max_us': float(round(self._max / 1000, 2)),
            'avg_us': float(round(self._sum / n / 1000, 2)),
            'p50_us': float(round(data[int(n * 0.5)] / 1000, 2)),
            'p95_us': float(round(data[int(n * 0.95)] / 1000, 2)),
            'p99_us': float(round(data[min(int(n * 0.99), n-1)] / 1000, 2))
        }

calc_latency = LatencyTracker()

# =============================================================================
# FEATURE CALCULATOR
# =============================================================================

class FeatureCalculator:
    """High-performance feature calculator"""
    
    __slots__ = ('token', 'symbol', 'prices', 'idx', 'max_size',
                 'last_price', 'day_high', 'day_low', 'open_price', 'prev_close',
                 'vwap_pv', 'vwap_vol', 'oi', 'prev_oi', 'bid', 'ask',
                 'bid_qty', 'ask_qty', 'buy_vol', 'sell_vol', 'last_update',
                 '_gc_counter')
    
    def __init__(self, token: int, symbol: str = "", max_size: int = 500):
        self.token = token
        self.symbol = symbol or str(token)
        self.max_size = max_size
        self.prices = np.zeros(max_size, dtype=np.float64)
        self.idx = 0
        
        self.last_price = 0.0
        self.day_high = 0.0
        self.day_low = float('inf')
        self.open_price = 0.0
        self.prev_close = 0.0
        
        self.vwap_pv = 0.0
        self.vwap_vol = 0
        self.oi = 0
        self.prev_oi = 0
        self.bid = 0.0
        self.ask = 0.0
        self.bid_qty = 0
        self.ask_qty = 0
        self.buy_vol = 0
        self.sell_vol = 0
        self.last_update = 0.0
        self._gc_counter = 0
    
    def update(self, price: float, volume: int = 0, bid: float = 0.0, ask: float = 0.0,
               bid_qty: int = 0, ask_qty: int = 0, oi: int = 0):
        """Update with new tick data"""
        if price <= 0:
            return
        
        self.prices[self.idx % self.max_size] = price
        self.idx += 1
        
        if self.last_price > 0:
            if price > self.last_price:
                self.buy_vol += volume
            elif price < self.last_price:
                self.sell_vol += volume
        
        self.last_price = price
        
        if self.day_high == 0:
            self.day_high = price
            self.day_low = price
            self.open_price = price
        else:
            if price > self.day_high:
                self.day_high = price
            if price < self.day_low:
                self.day_low = price
        
        self.vwap_pv += price * volume
        self.vwap_vol += volume
        
        if bid > 0: self.bid = bid
        if ask > 0: self.ask = ask
        if bid_qty > 0: self.bid_qty = bid_qty
        if ask_qty > 0: self.ask_qty = ask_qty
        if oi > 0:
            self.prev_oi = self.oi
            self.oi = oi
        
        self.last_update = time.time()
    
    def calculate(self) -> Dict:
        """Calculate all features"""
        start = time.perf_counter_ns()
        
        # GC management
        self._gc_counter += 1
        if self._gc_counter == 1:
            gc.disable()
        elif self._gc_counter >= GC_COLLECTION_INTERVAL:
            gc.enable()
            gc.collect(0)
            gc.disable()
            self._gc_counter = 0
        
        n = min(self.idx, self.max_size)
        if n < 2:
            return self._empty()
        
        spot = float(self.last_price)
        prices = self.prices[:n]
        
        # JIT calculations
        vwap, vwap_dev = calc_vwap(self.vwap_pv, self.vwap_vol, spot)
        roc_5, roc_10, roc_20 = calc_momentum(prices, n)
        range_pct, pos_in_range = calc_range(self.day_high, self.day_low, spot)
        buy_ratio, sell_ratio, delta = calc_orderflow(self.buy_vol, self.sell_vol)
        spread, depth_imb = calc_spread(self.bid, self.ask, self.bid_qty, self.ask_qty)
        
        oi_change = float((self.oi - self.prev_oi) / self.prev_oi * 100) if self.prev_oi > 0 else 0.0
        oi_dir = 1 if self.oi > self.prev_oi else (-1 if self.oi < self.prev_oi else 0)
        gap_pct = float((self.open_price - self.prev_close) / self.prev_close * 100) if self.prev_close > 0 else 0.0
        
        now = datetime.now()
        ist_hour = (now.hour + 5) % 24
        ist_min = now.minute + 30
        if ist_min >= 60:
            ist_min -= 60
            ist_hour = (ist_hour + 1) % 24
        
        mins_since_open = max(0, (ist_hour * 60 + ist_min) - 555)
        mins_to_close = max(0, 930 - (ist_hour * 60 + ist_min))
        
        calc_time_ns = time.perf_counter_ns() - start
        calc_latency.record(calc_time_ns)
        
        return {
            'instrument_token': int(self.token),
            'symbol': str(self.symbol),
            'timestamp_ns': int(time.time_ns()),
            'spot_price': float(round(spot, 2)),
            'vwap': float(round(vwap, 2)),
            'vwap_deviation': float(round(vwap_dev, 4)),
            'momentum_5': float(round(roc_5, 4)),
            'momentum_10': float(round(roc_10, 4)),
            'momentum_20': float(round(roc_20, 4)),
            'day_range_pct': float(round(range_pct, 4)),
            'position_in_range': float(round(pos_in_range, 4)),
            'gap_size': float(round(gap_pct, 4)),
            'open_interest': int(self.oi),
            'oi_change_pct': float(round(oi_change, 4)),
            'oi_direction': int(oi_dir),
            'cumulative_delta': float(round(delta, 4)),
            'buy_ratio': float(round(buy_ratio, 4)),
            'sell_ratio': float(round(sell_ratio, 4)),
            'order_imbalance': float(round(delta, 4)),
            'bid_ask_spread': float(round(spread, 4)),
            'market_depth_imbalance': float(round(depth_imb, 4)),
            'best_bid': float(round(self.bid, 2)),
            'best_ask': float(round(self.ask, 2)),
            'minutes_since_open': int(mins_since_open),
            'minutes_to_close': int(mins_to_close),
            'day_of_week': int(now.weekday()),
            'is_valid': True,
            'calculation_time_us': float(round(calc_time_ns / 1000, 2))
        }
    
    def _empty(self) -> Dict:
        return {
            'instrument_token': int(self.token),
            'symbol': str(self.symbol),
            'timestamp_ns': int(time.time_ns()),
            'is_valid': False
        }

# =============================================================================
# FEATURE ENGINE SERVICE
# =============================================================================

class FeatureEngine:
    """Main feature engine service"""
    
    def __init__(self):
        self.running = False
        self.redis: Optional[redis.Redis] = None
        self.calculators: Dict[int, FeatureCalculator] = {}
        self.features: Dict[int, Dict] = {}
        self.stats = {
            'features_calculated': 0,
            'errors': 0,
            'last_calculation_ms': 0.0,
            'numba_enabled': NUMBA_AVAILABLE
        }
    
    def start(self):
        log_info("=" * 60)
        log_info("MFT Feature Engine Service")
        log_info("=" * 60)
        log_info(f"Numba JIT: {'ENABLED' if NUMBA_AVAILABLE else 'DISABLED'}")
        
        # Warm up JIT
        if NUMBA_AVAILABLE:
            log_info("Warming up Numba JIT...")
            dummy = np.array([100.0] * 25, dtype=np.float64)
            _ = calc_momentum(dummy, 25)
            _ = calc_vwap(1000.0, 100, 10.0)
            _ = calc_range(110.0, 90.0, 100.0)
            _ = calc_orderflow(500, 500)
            _ = calc_spread(99.5, 100.5, 1000, 1000)
            log_info("JIT compiled!")
        
        # Connect Redis
        try:
            self.redis = redis.Redis(
                host=REDIS_HOST,
                port=REDIS_PORT,
                password=REDIS_PASSWORD if REDIS_PASSWORD else None,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=1
            )
            self.redis.ping()
            log_info(f"Connected to Redis at {REDIS_HOST}:{REDIS_PORT}")
        except Exception as e:
            log_error(f"Redis connection failed: {e}")
            raise
        
        # Initialize calculators for default instruments + options
        tokens = [int(t.strip()) for t in DEFAULT_INSTRUMENTS.split(',') if t.strip()]
        # Add option tokens
        tokens.extend([12345001, 12345002, 12345003, 12345004, 12345005])
        
        symbols = {
            256265: 'NIFTY 50', 
            260105: 'NIFTY BANK',
            12345001: 'NIFTY25700CE',
            12345002: 'NIFTY25700PE',
            12345003: 'NIFTY25800CE',
            12345004: 'NIFTY25600PE',
            12345005: 'NIFTY25900CE'
        }
        for token in tokens:
            self.calculators[token] = FeatureCalculator(token, symbols.get(token, str(token)))
        log_info(f"Initialized {len(self.calculators)} calculators")
        
        self.running = True
        
        threading.Thread(target=self._consumer_loop, daemon=True).start()
        threading.Thread(target=self._calculation_loop, daemon=True).start()
        
        log_info("Feature Engine started!")
    
    def stop(self):
        log_info("Stopping Feature Engine...")
        self.running = False
        gc.enable()
        if self.redis:
            self.redis.close()
    
    def _consumer_loop(self):
        """Consume ticks from Redis Stream"""
        try:
            self.redis.xgroup_create(TICK_STREAM, 'feature_engine', id='0', mkstream=True)
        except redis.ResponseError:
            pass
        
        while self.running:
            try:
                messages = self.redis.xreadgroup(
                    'feature_engine', 'consumer_1',
                    {TICK_STREAM: '>'},
                    count=200,
                    block=100
                )
                
                if not messages:
                    continue
                
                for stream, entries in messages:
                    for msg_id, data in entries:
                        try:
                            token = int(data.get('instrument_token', 0))
                            if token in self.calculators:
                                self.calculators[token].update(
                                    price=float(data.get('last_price', 0)),
                                    volume=int(data.get('volume', 0)),
                                    bid=float(data.get('best_bid', 0)),
                                    ask=float(data.get('best_ask', 0)),
                                    bid_qty=int(data.get('total_buy_quantity', 0)),
                                    ask_qty=int(data.get('total_sell_quantity', 0)),
                                    oi=int(data.get('oi', 0))
                                )
                            self.redis.xack(TICK_STREAM, 'feature_engine', msg_id)
                        except Exception as e:
                            self.stats['errors'] += 1
            except Exception as e:
                log_error(f"Consumer error: {e}")
                time.sleep(0.1)
    
    def _calculation_loop(self):
        """Periodic feature calculation"""
        while self.running:
            start = time.perf_counter()
            
            try:
                for token, calc in self.calculators.items():
                    fv = calc.calculate()
                    self.features[token] = fv
                    self.stats['features_calculated'] += 1
                    
                    try:
                        self.redis.setex(f"features:{token}", 60, json_dumps(fv))
                    except:
                        pass
                
                self.stats['last_calculation_ms'] = float((time.perf_counter() - start) * 1000)
            except Exception as e:
                log_error(f"Calculation error: {e}")
                self.stats['errors'] += 1
            
            sleep_time = max(0, CALCULATION_INTERVAL_MS / 1000 - (time.perf_counter() - start))
            time.sleep(sleep_time)
    
    def get_features(self, token: int) -> Optional[Dict]:
        return self.features.get(token)
    
    def get_all_features(self) -> Dict:
        return dict(self.features)

# =============================================================================
# HTTP API
# =============================================================================

class APIHandler(BaseHTTPRequestHandler):
    engine: FeatureEngine = None
    
    def log_message(self, format, *args):
        pass
    
    def send_json(self, data, status=200):
        body = json_dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', len(body))
        self.end_headers()
        self.wfile.write(body)
    
    def do_GET(self):
        if not self.engine:
            self.send_json({'error': 'Not initialized'}, 500)
            return
        
        path = urllib.parse.urlparse(self.path).path
        
        try:
            if path == '/health':
                self.send_json({
                    'status': 'healthy',
                    'service': 'feature-engine',
                    'numba': NUMBA_AVAILABLE,
                    'instruments': len(self.engine.calculators)
                })
            elif path == '/stats':
                stats = dict(self.engine.stats)
                stats['calculation_latency'] = calc_latency.get_stats()
                self.send_json({
                    'stats': stats,
                    'instruments': len(self.engine.calculators),
                    'timestamp': datetime.now().isoformat()
                })
            elif path == '/features/current':
                self.send_json({
                    'data': self.engine.get_all_features(),
                    'count': len(self.engine.features)
                })
            elif path.startswith('/features/'):
                token = int(path.split('/')[-1])
                fv = self.engine.get_features(token)
                if fv:
                    self.send_json({'features': fv})
                else:
                    self.send_json({'error': f'No features for {token}'}, 404)
            elif path.startswith('/iv/'):
                self.send_json({'iv': {}})
            elif path.startswith('/greeks/'):
                self.send_json({'greeks': {}})
            else:
                self.send_json({'error': 'Not found'}, 404)
        except Exception as e:
            self.send_json({'error': str(e)}, 500)

# =============================================================================
# MAIN
# =============================================================================

def main():
    engine = FeatureEngine()
    
    def shutdown(signum, frame):
        engine.stop()
        sys.exit(0)
    
    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)
    
    try:
        engine.start()
    except Exception as e:
        log_error(f"Failed to start: {e}")
        sys.exit(1)
    
    APIHandler.engine = engine
    
    server = HTTPServer(('0.0.0.0', API_PORT), APIHandler)
    log_info(f"API server on port {API_PORT}")
    
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        engine.stop()
        server.shutdown()

if __name__ == '__main__':
    main()

