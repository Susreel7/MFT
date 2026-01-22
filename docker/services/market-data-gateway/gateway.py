#!/usr/bin/env python3
"""
MFT Trading System - Market Data Gateway Service
=================================================

High-performance market data gateway with:
- Direct WebSocket connection (not kiteconnect KiteTicker)
- Redis pipelining for batch publishing
- GC control during hot path

Performance Target: <100 μs tick processing
"""

import os
import sys
import gc
import time
import asyncio
import threading
import struct
import ssl
import random
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any

import numpy as np

try:
    import orjson
    def json_dumps(obj):
        return orjson.dumps(obj, option=orjson.OPT_SERIALIZE_NUMPY).decode('utf-8')
except ImportError:
    import json
    def json_dumps(obj):
        return json.dumps(obj)

import redis
from aiohttp import web
import yaml
import websocket

# Try to import kiteconnect for REST API only
try:
    from kiteconnect import KiteConnect
    KITE_AVAILABLE = True
except ImportError:
    KITE_AVAILABLE = False

# =============================================================================
# CONFIGURATION
# =============================================================================

REDIS_HOST = os.getenv('REDIS_HOST', 'redis-master')
REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))
REDIS_PASSWORD = os.getenv('REDIS_PASSWORD', '')
API_PORT = int(os.getenv('API_PORT', 8001))
TICK_STREAM = os.getenv('TICK_STREAM', 'mft:ticks')
# Default instruments: NIFTY (256265), BANKNIFTY (260105), INDIA VIX (264969)
DEFAULT_INSTRUMENTS = os.getenv('DEFAULT_INSTRUMENTS', '256265,260105,264969')
OPERATING_MODE = os.getenv('OPERATING_MODE', 'auto')

PIPELINE_SIZE = 100
FLUSH_INTERVAL_MS = 50
GC_COLLECTION_INTERVAL = 500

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
# CREDENTIALS
# =============================================================================

def load_credentials() -> Dict:
    paths = ['/app/config/credentials.yaml', 'config/credentials.yaml']
    for path in paths:
        if os.path.exists(path):
            try:
                with open(path, 'r') as f:
                    return yaml.safe_load(f)
            except:
                pass
    return {}

_creds = load_credentials()

def get_kite_credentials():
    zerodha = _creds.get('zerodha', {})
    return {
        'api_key': zerodha.get('api_key', os.getenv('KITE_API_KEY', '')),
        'access_token': zerodha.get('access_token', os.getenv('KITE_ACCESS_TOKEN', ''))
    }

# =============================================================================
# MARKET HOURS
# =============================================================================

def is_market_open() -> bool:
    utc_now = datetime.utcnow()
    ist_now = utc_now + timedelta(hours=5, minutes=30)
    if ist_now.weekday() >= 5:
        return False
    market_start = ist_now.replace(hour=9, minute=15, second=0, microsecond=0)
    market_end = ist_now.replace(hour=15, minute=30, second=0, microsecond=0)
    return market_start <= ist_now <= market_end

# =============================================================================
# LATENCY TRACKER
# =============================================================================

class LatencyTracker:
    __slots__ = ('buffer', 'idx', 'count', '_min', '_max', '_sum', 'size')
    
    def __init__(self, size: int = 5000):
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
        if latency_ns < self._min: self._min = latency_ns
        if latency_ns > self._max: self._max = latency_ns
    
    def get_stats(self) -> Dict:
        n = min(self.count, self.size)
        if n == 0:
            return {'count': 0}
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

tick_latency = LatencyTracker()
publish_latency = LatencyTracker()

# =============================================================================
# REDIS PUBLISHER
# =============================================================================

class RedisPublisher:
    def __init__(self):
        self.redis: Optional[redis.Redis] = None
        self.connected = False
        self.tick_buffer: List[Dict] = []
        self.publish_count = 0
        self.pipeline_count = 0
        self._running = False
        self._gc_counter = 0
    
    def connect(self):
        try:
            self.redis = redis.Redis(
                host=REDIS_HOST, port=REDIS_PORT,
                password=REDIS_PASSWORD if REDIS_PASSWORD else None,
                decode_responses=True, socket_connect_timeout=5
            )
            self.redis.ping()
            self.connected = True
            self._running = True
            threading.Thread(target=self._flush_loop, daemon=True).start()
            log_info(f"Connected to Redis at {REDIS_HOST}:{REDIS_PORT}")
            return True
        except Exception as e:
            log_error(f"Redis error: {e}")
            return False
    
    def disconnect(self):
        self._running = False
        if self.redis: self.redis.close()
    
    def queue_tick(self, tick: Dict):
        start = time.perf_counter_ns()
        self._gc_counter += 1
        if self._gc_counter == 1:
            gc.disable()
        elif self._gc_counter >= GC_COLLECTION_INTERVAL:
            gc.enable()
            gc.collect(0)
            gc.disable()
            self._gc_counter = 0
        
        self.tick_buffer.append(tick)
        if len(self.tick_buffer) >= PIPELINE_SIZE:
            self._flush()
        tick_latency.record(time.perf_counter_ns() - start)
    
    def _flush_loop(self):
        while self._running:
            time.sleep(FLUSH_INTERVAL_MS / 1000)
            if self.tick_buffer: self._flush()
    
    def _flush(self):
        if not self.connected or not self.tick_buffer:
            return
        start = time.perf_counter_ns()
        ticks = self.tick_buffer
        self.tick_buffer = []
        try:
            pipe = self.redis.pipeline(transaction=False)
            for tick in ticks:
                pipe.xadd(TICK_STREAM, {
                    'instrument_token': str(tick.get('instrument_token', 0)),
                    'last_price': str(tick.get('last_price', 0)),
                    'volume': str(tick.get('volume', 0)),
                    'oi': str(tick.get('oi', 0)),
                    'best_bid': str(tick.get('best_bid', 0)),
                    'best_ask': str(tick.get('best_ask', 0)),
                    'total_buy_quantity': str(tick.get('total_buy_quantity', 0)),
                    'total_sell_quantity': str(tick.get('total_sell_quantity', 0)),
                    'ts': str(time.time_ns())
                }, maxlen=10000)
            pipe.execute()
            self.publish_count += len(ticks)
            self.pipeline_count += 1
            publish_latency.record(time.perf_counter_ns() - start)
        except Exception as e:
            log_error(f"Flush error: {e}")
    
    def get_stats(self) -> Dict:
        return {
            'connected': self.connected,
            'publish_count': int(self.publish_count),
            'pipeline_count': int(self.pipeline_count),
            'avg_batch_size': float(round(self.publish_count / max(1, self.pipeline_count), 1)),
            'latency': publish_latency.get_stats()
        }

# =============================================================================
# KITE WEBSOCKET DATA SOURCE (Direct WebSocket - NOT KiteTicker)
# =============================================================================

class KiteWebSocketSource:
    """Real-time market data using direct WebSocket connection"""
    
    # Packet types
    MODE_LTP = 1
    MODE_QUOTE = 2
    MODE_FULL = 3
    
    def __init__(self, publisher: RedisPublisher):
        self.publisher = publisher
        self.running = False
        self.connected = False
        self.ws: Optional[websocket.WebSocketApp] = None
        self.subscriptions: set = set()
        self.tick_count = 0
        self.tps = 0
        self._tps_counter = 0
        self._last_tps = time.time()
        self.api_key = ""
        self.access_token = ""
    
    def start(self, instruments: List[int] = None):
        creds = get_kite_credentials()
        self.api_key = creds['api_key']
        self.access_token = creds['access_token']
        
        if not self.api_key or not self.access_token:
            log_error("Kite credentials not configured")
            return False
        
        # Test REST API first
        if KITE_AVAILABLE:
            try:
                kite = KiteConnect(api_key=self.api_key)
                kite.set_access_token(self.access_token)
                profile = kite.profile()
                log_info(f"Authenticated as: {profile.get('user_name', 'Unknown')}")
            except Exception as e:
                log_error(f"REST API auth failed: {e}")
                return False
        
        self.subscriptions = set(instruments) if instruments else set()
        self.running = True
        
        # Start WebSocket in background thread
        threading.Thread(target=self._run_websocket, daemon=True).start()
        threading.Thread(target=self._tps_loop, daemon=True).start()
        
        log_info(f"Kite WebSocket starting with {len(self.subscriptions)} instruments")
        return True
    
    def _run_websocket(self):
        """Run WebSocket connection with auto-reconnect"""
        while self.running:
            try:
                ws_url = f"wss://ws.kite.trade?api_key={self.api_key}&access_token={self.access_token}"
                
                self.ws = websocket.WebSocketApp(
                    ws_url,
                    on_open=self._on_open,
                    on_message=self._on_message,
                    on_error=self._on_error,
                    on_close=self._on_close
                )
                
                self.ws.run_forever(sslopt={"cert_reqs": ssl.CERT_NONE})
                
            except Exception as e:
                log_error(f"WebSocket exception: {e}")
            
            if self.running:
                log_info("Reconnecting in 5 seconds...")
                time.sleep(5)
    
    def _on_open(self, ws):
        log_info("WebSocket CONNECTED!")
        self.connected = True
        
        # Subscribe to instruments
        if self.subscriptions:
            self._subscribe_internal(list(self.subscriptions))
    
    def _on_message(self, ws, message):
        """Parse binary tick data"""
        # Text messages (JSON) - skip
        if isinstance(message, str):
            return
        
        # Skip heartbeat (1 byte)
        if len(message) <= 1:
            return
        
        try:
            ticks = self._parse_binary(message)
            for tick in ticks:
                self.publisher.queue_tick(tick)
                self.tick_count += 1
                self._tps_counter += 1
                
                # Log first few ticks
                if self.tick_count <= 5:
                    log_info(f"TICK: {tick.get('instrument_token')} LTP={tick.get('last_price')}")
        except Exception as e:
            log_error(f"Parse error: {e} (msg len={len(message)})")
    
    def _on_error(self, ws, error):
        log_error(f"WebSocket error: {error}")
    
    def _on_close(self, ws, close_status_code, close_msg):
        log_info(f"WebSocket closed: {close_status_code} - {close_msg}")
        self.connected = False
    
    def _subscribe_internal(self, tokens: List[int]):
        """Send subscribe message using JSON format"""
        if not self.ws or not self.connected:
            return
        
        try:
            import json
            # Subscribe message
            subscribe_msg = json.dumps({'a': 'subscribe', 'v': tokens})
            self.ws.send(subscribe_msg)
            log_info(f"Sent subscribe for {len(tokens)} instruments")
            
            # Set mode to LTP (simplest mode)
            import time
            time.sleep(0.3)
            mode_msg = json.dumps({'a': 'mode', 'v': ['ltp', tokens]})
            self.ws.send(mode_msg)
            log_info(f"Set mode to LTP")
            
            log_info(f"Subscribed to {len(tokens)} instruments")
        except Exception as e:
            log_error(f"Subscribe error: {e}")
    
    def _parse_binary(self, data: bytes) -> List[Dict]:
        """Parse Kite binary tick format"""
        ticks = []
        
        if len(data) < 2:
            return ticks
        
        num_packets = struct.unpack('>H', data[0:2])[0]
        offset = 2
        
        for i in range(num_packets):
            if offset + 2 > len(data):
                break
            
            packet_len = struct.unpack('>H', data[offset:offset+2])[0]
            offset += 2
            
            if offset + packet_len > len(data):
                break
            
            packet = data[offset:offset+packet_len]
            offset += packet_len
            
            # Simple LTP parsing (8 bytes: 4 token + 4 price)
            if len(packet) >= 8:
                token = struct.unpack('>I', packet[0:4])[0]
                ltp = struct.unpack('>i', packet[4:8])[0] / 100.0
                
                tick = {
                    'instrument_token': token,
                    'last_price': ltp,
                    'volume': 0,
                    'oi': 0,
                    'best_bid': ltp - 0.05,
                    'best_ask': ltp + 0.05,
                    'total_buy_quantity': 0,
                    'total_sell_quantity': 0
                }
                ticks.append(tick)
        
        return ticks
    
    def _parse_packet(self, packet: bytes) -> Optional[Dict]:
        """Parse single tick packet"""
        if len(packet) < 8:
            return None
        
        token = struct.unpack('>I', packet[0:4])[0]
        
        # LTP mode (8 bytes)
        if len(packet) == 8:
            ltp = struct.unpack('>i', packet[4:8])[0] / 100.0
            return {
                'instrument_token': token,
                'last_price': ltp,
                'volume': 0, 'oi': 0,
                'best_bid': 0, 'best_ask': 0,
                'total_buy_quantity': 0, 'total_sell_quantity': 0
            }
        
        # Quote mode (44 bytes) or Full mode (184+ bytes)
        if len(packet) >= 44:
            ltp = struct.unpack('>i', packet[4:8])[0] / 100.0
            high = struct.unpack('>i', packet[8:12])[0] / 100.0
            low = struct.unpack('>i', packet[12:16])[0] / 100.0
            open_price = struct.unpack('>i', packet[16:20])[0] / 100.0
            close = struct.unpack('>i', packet[20:24])[0] / 100.0
            volume = struct.unpack('>I', packet[28:32])[0] if len(packet) >= 32 else 0
            
            tick = {
                'instrument_token': token,
                'last_price': ltp,
                'ohlc': {'open': open_price, 'high': high, 'low': low, 'close': close},
                'volume': volume,
                'oi': 0, 'best_bid': 0, 'best_ask': 0,
                'total_buy_quantity': 0, 'total_sell_quantity': 0
            }
            
            # Full mode has more data
            if len(packet) >= 184:
                tick['oi'] = struct.unpack('>I', packet[36:40])[0] if len(packet) >= 40 else 0
                tick['total_buy_quantity'] = struct.unpack('>I', packet[44:48])[0] if len(packet) >= 48 else 0
                tick['total_sell_quantity'] = struct.unpack('>I', packet[48:52])[0] if len(packet) >= 52 else 0
                
                # Depth (5 levels each)
                if len(packet) >= 184:
                    # Best bid/ask from depth
                    tick['best_bid'] = struct.unpack('>i', packet[64:68])[0] / 100.0
                    tick['best_ask'] = struct.unpack('>i', packet[124:128])[0] / 100.0
            
            return tick
        
        return None
    
    def subscribe(self, tokens: List[int]):
        self.subscriptions.update(tokens)
        if self.connected:
            self._subscribe_internal(tokens)
    
    def _tps_loop(self):
        while self.running:
            time.sleep(1)
            self.tps = self._tps_counter
            self._tps_counter = 0
    
    def stop(self):
        self.running = False
        if self.ws:
            self.ws.close()
    
    def get_stats(self) -> Dict:
        return {
            'mode': 'realtime_websocket',
            'connected': self.connected,
            'subscriptions': list(self.subscriptions),
            'subscription_count': len(self.subscriptions),
            'tick_count': int(self.tick_count),
            'ticks_per_second': int(self.tps),
            'latency': tick_latency.get_stats()
        }

# =============================================================================
# SIMULATION DATA SOURCE
# =============================================================================

class SimulationDataSource:
    """
    Simulated market data for testing when Kite WebSocket is unavailable.
    Prices are based on Jan 2026 approximate market levels.
    """
    # Current market approximate prices (Jan 2026)
    NIFTY_BASE = 23500
    BANKNIFTY_BASE = 49000
    
    INSTRUMENTS = {
        # Index tokens
        256265: {'name': 'NIFTY 50', 'price': 23500, 'vol': 0.003},      # Lower vol for index
        260105: {'name': 'NIFTY BANK', 'price': 49000, 'vol': 0.004},    # Bank more volatile
        264969: {'name': 'INDIA VIX', 'price': 14.5, 'vol': 0.05},       # VIX
        
        # NIFTY ATM Options (strike 23500)
        11101: {'name': 'NIFTY23500CE', 'price': 150, 'vol': 0.08, 'index': 256265, 'strike': 23500, 'type': 'CE'},
        11102: {'name': 'NIFTY23500PE', 'price': 145, 'vol': 0.08, 'index': 256265, 'strike': 23500, 'type': 'PE'},
        11103: {'name': 'NIFTY23550CE', 'price': 120, 'vol': 0.09, 'index': 256265, 'strike': 23550, 'type': 'CE'},
        11104: {'name': 'NIFTY23450PE', 'price': 115, 'vol': 0.09, 'index': 256265, 'strike': 23450, 'type': 'PE'},
        11105: {'name': 'NIFTY23600CE', 'price': 95, 'vol': 0.10, 'index': 256265, 'strike': 23600, 'type': 'CE'},
        11106: {'name': 'NIFTY23400PE', 'price': 90, 'vol': 0.10, 'index': 256265, 'strike': 23400, 'type': 'PE'},
        
        # BANKNIFTY ATM Options (strike 49000)
        12101: {'name': 'BANKNIFTY49000CE', 'price': 200, 'vol': 0.10, 'index': 260105, 'strike': 49000, 'type': 'CE'},
        12102: {'name': 'BANKNIFTY49000PE', 'price': 195, 'vol': 0.10, 'index': 260105, 'strike': 49000, 'type': 'PE'},
        12103: {'name': 'BANKNIFTY49100CE', 'price': 160, 'vol': 0.11, 'index': 260105, 'strike': 49100, 'type': 'CE'},
        12104: {'name': 'BANKNIFTY48900PE', 'price': 155, 'vol': 0.11, 'index': 260105, 'strike': 48900, 'type': 'PE'},
    }
    
    def __init__(self, publisher: RedisPublisher):
        self.publisher = publisher
        self.running = False
        self.tick_count = 0
        self.tps = 0
        self._tps_counter = 0
        self._last_tps = time.time()
        self._chain_update_counter = 0
        self.prices = {t: i['price'] for t, i in self.INSTRUMENTS.items()}
        self.subscriptions: set = set()
    
    def start(self, instruments: List[int] = None):
        # Subscribe to all instruments including options
        self.subscriptions = set(self.INSTRUMENTS.keys())
        self.running = True
        threading.Thread(target=self._run, daemon=True).start()
        log_info(f"Simulation started with {len(self.subscriptions)} instruments (indices + options)")
        return True
    
    def stop(self):
        self.running = False
    
    def subscribe(self, tokens: List[int]):
        for t in tokens:
            if t not in self.prices:
                self.prices[t] = 100.0
        self.subscriptions.update(tokens)
    
    def _run(self):
        while self.running:
            # Update index prices with small random walk
            for token in [256265, 260105, 264969]:  # NIFTY, BANKNIFTY, VIX
                info = self.INSTRUMENTS.get(token, {'vol': 0.003})
                price = self.prices.get(token, 100.0)
                change = price * info.get('vol', 0.003) * (random.random() - 0.5) * 0.1
                price = max(price * 0.99, min(price * 1.01, price + change))
                self.prices[token] = price
                
                self.publisher.queue_tick({
                    'instrument_token': token,
                    'last_price': round(price, 2),
                    'volume': random.randint(100, 10000) * 50,
                    'oi': random.randint(100000, 5000000),
                    'best_bid': round(price - 0.5, 2),
                    'best_ask': round(price + 0.5, 2),
                    'total_buy_quantity': random.randint(10000, 500000),
                    'total_sell_quantity': random.randint(10000, 500000)
                })
                self.tick_count += 1
                self._tps_counter += 1
            
            # Update option prices (correlated with index)
            nifty_price = self.prices.get(256265, 23500)
            banknifty_price = self.prices.get(260105, 49000)
            
            for token, info in self.INSTRUMENTS.items():
                if 'strike' in info:  # It's an option
                    idx_token = info.get('index')
                    strike = info.get('strike')
                    opt_type = info.get('type')
                    idx_price = self.prices.get(idx_token, 23500)
                    
                    # Simple option price model: intrinsic + time value
                    if opt_type == 'CE':
                        intrinsic = max(0, idx_price - strike)
                    else:
                        intrinsic = max(0, strike - idx_price)
                    
                    time_value = info['price'] * 0.5  # Base time value
                    vol_component = info['vol'] * (random.random() - 0.5) * 10
                    
                    price = intrinsic + time_value + vol_component
                    price = max(5, price)  # Minimum 5 Rs
                    self.prices[token] = round(price, 2)
                    
                    self.publisher.queue_tick({
                        'instrument_token': token,
                        'last_price': round(price, 2),
                        'volume': random.randint(100, 5000) * 75,
                        'oi': random.randint(50000, 2000000),
                        'best_bid': round(price - 0.5, 2),
                        'best_ask': round(price + 0.5, 2),
                        'total_buy_quantity': random.randint(5000, 100000),
                        'total_sell_quantity': random.randint(5000, 100000)
                    })
                    self.tick_count += 1
                    self._tps_counter += 1
            
            # Update option chains in Redis every 10 cycles
            self._chain_update_counter += 1
            if self._chain_update_counter >= 10:
                self._update_option_chains()
                self._chain_update_counter = 0
            
            now = time.time()
            if now - self._last_tps >= 1.0:
                self.tps = self._tps_counter
                self._tps_counter = 0
                self._last_tps = now
            time.sleep(0.005)
    
    def _update_option_chains(self):
        """Publish option chain data to Redis for strategy engine"""
        try:
            nifty_spot = self.prices.get(256265, 23500)
            nifty_atm = round(nifty_spot / 50) * 50
            
            nifty_chain = {
                'symbol': 'NIFTY',
                'spot_price': round(nifty_spot, 2),
                'atm_strike': int(nifty_atm),
                'strikes': {}
            }
            
            # Build strike data from option prices (use string keys for JSON)
            for token, info in self.INSTRUMENTS.items():
                if 'strike' in info and info.get('index') == 256265:
                    strike = str(info['strike'])  # String key for JSON
                    opt_type = info['type']
                    price = self.prices.get(token, 100)
                    
                    if strike not in nifty_chain['strikes']:
                        nifty_chain['strikes'][strike] = {}
                    
                    if opt_type == 'CE':
                        nifty_chain['strikes'][strike]['ce_price'] = round(price, 2)
                        nifty_chain['strikes'][strike]['ce_token'] = token
                    else:
                        nifty_chain['strikes'][strike]['pe_price'] = round(price, 2)
                        nifty_chain['strikes'][strike]['pe_token'] = token
            
            # Store in Redis
            self.publisher.redis.setex(
                'mft:optionchain:NIFTY',
                60,  # 60 second expiry
                json_dumps(nifty_chain)
            )
            
            # Same for BANKNIFTY
            banknifty_spot = self.prices.get(260105, 49000)
            banknifty_atm = round(banknifty_spot / 100) * 100
            
            banknifty_chain = {
                'symbol': 'BANKNIFTY',
                'spot_price': round(banknifty_spot, 2),
                'atm_strike': int(banknifty_atm),
                'strikes': {}
            }
            
            for token, info in self.INSTRUMENTS.items():
                if 'strike' in info and info.get('index') == 260105:
                    strike = str(info['strike'])  # String key for JSON
                    opt_type = info['type']
                    price = self.prices.get(token, 100)
                    
                    if strike not in banknifty_chain['strikes']:
                        banknifty_chain['strikes'][strike] = {}
                    
                    if opt_type == 'CE':
                        banknifty_chain['strikes'][strike]['ce_price'] = round(price, 2)
                        banknifty_chain['strikes'][strike]['ce_token'] = token
                    else:
                        banknifty_chain['strikes'][strike]['pe_price'] = round(price, 2)
                        banknifty_chain['strikes'][strike]['pe_token'] = token
            
            self.publisher.redis.setex(
                'mft:optionchain:BANKNIFTY',
                60,
                json_dumps(banknifty_chain)
            )
            
        except Exception as e:
            log_error(f"Failed to update option chains: {e}")
    
    def get_stats(self) -> Dict:
        return {
            'mode': 'simulation',
            'connected': True,
            'subscriptions': list(self.subscriptions),
            'subscription_count': len(self.subscriptions),
            'tick_count': int(self.tick_count),
            'ticks_per_second': int(self.tps),
            'nifty_price': round(self.prices.get(256265, 0), 2),
            'banknifty_price': round(self.prices.get(260105, 0), 2),
            'latency': tick_latency.get_stats()
        }

# =============================================================================
# GATEWAY SERVICE
# =============================================================================

class Gateway:
    def __init__(self):
        self.publisher = RedisPublisher()
        self.data_source = None
        self.app = web.Application()
        self.start_time = time.time()
        self.mode = 'unknown'
        self._setup_routes()
    
    def _setup_routes(self):
        self.app.router.add_get('/health', self.handle_health)
        self.app.router.add_get('/stats', self.handle_stats)
        self.app.router.add_get('/latency', self.handle_latency)
        self.app.router.add_post('/subscribe', self.handle_subscribe)
        self.app.router.add_get('/subscriptions', self.handle_subscriptions)
    
    async def start(self):
        log_info("=" * 60)
        log_info("MFT Market Data Gateway")
        log_info("=" * 60)
        
        if not self.publisher.connect():
            raise RuntimeError("Redis connection failed")
        
        tokens = [int(t.strip()) for t in DEFAULT_INSTRUMENTS.split(',') if t.strip()]
        
        market_open = is_market_open()
        log_info(f"Market status: {'OPEN' if market_open else 'CLOSED'}")
        log_info(f"Operating mode: {OPERATING_MODE}")
        
        use_realtime = OPERATING_MODE == 'realtime' or (OPERATING_MODE == 'auto' and market_open)
        
        if use_realtime:
            log_info("Starting REALTIME WebSocket mode...")
            self.data_source = KiteWebSocketSource(self.publisher)
            if self.data_source.start(tokens):
                self.mode = 'realtime'
            else:
                log_info("Falling back to simulation...")
                self.data_source = SimulationDataSource(self.publisher)
                self.data_source.start(tokens)
                self.mode = 'simulation'
        else:
            log_info("Starting SIMULATION mode...")
            self.data_source = SimulationDataSource(self.publisher)
            self.data_source.start(tokens)
            self.mode = 'simulation'
        
        log_info(f"Gateway started in {self.mode.upper()} mode!")
    
    async def stop(self):
        if self.data_source: self.data_source.stop()
        self.publisher.disconnect()
        gc.enable()
    
    async def handle_health(self, request):
        return web.json_response({
            'status': 'healthy', 'service': 'market-data-gateway',
            'mode': self.mode, 'market_open': is_market_open()
        })
    
    async def handle_stats(self, request):
        return web.json_response({
            'service': 'market-data-gateway', 'mode': self.mode,
            'uptime_seconds': int(time.time() - self.start_time),
            'data_source': self.data_source.get_stats() if self.data_source else {},
            'publisher': self.publisher.get_stats()
        })
    
    async def handle_latency(self, request):
        return web.json_response({
            'tick_processing': tick_latency.get_stats(),
            'redis_publish': publish_latency.get_stats()
        })
    
    async def handle_subscribe(self, request):
        try:
            data = await request.json()
            instruments = data.get('instruments', [])
            if self.data_source and instruments:
                self.data_source.subscribe(instruments)
            return web.json_response({
                'status': 'subscribed', 'instruments': instruments,
                'total': len(self.data_source.subscriptions) if self.data_source else 0
            })
        except Exception as e:
            return web.json_response({'error': str(e)}, status=400)
    
    async def handle_subscriptions(self, request):
        return web.json_response({
            'subscriptions': list(self.data_source.subscriptions) if self.data_source else []
        })

# =============================================================================
# MAIN
# =============================================================================

async def main():
    gateway = Gateway()
    await gateway.start()
    
    runner = web.AppRunner(gateway.app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', API_PORT)
    await site.start()
    
    log_info(f"API server on port {API_PORT}")
    
    try:
        while True:
            await asyncio.sleep(3600)
    except:
        pass
    finally:
        await gateway.stop()
        await runner.cleanup()

if __name__ == '__main__':
    asyncio.run(main())
