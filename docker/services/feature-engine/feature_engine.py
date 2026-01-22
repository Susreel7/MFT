#!/usr/bin/env python3
"""
MFT Trading System - Enhanced Feature Engine Service
=====================================================

High-performance feature calculation service with:
- Numba JIT compilation for C-speed calculations
- GC control during hot path
- Lock-free latency tracking
- orjson with numpy serialization support

NEW in v2.0:
- VIX Integration (fear gauge)
- ATR (Average True Range) calculation
- IV (Implied Volatility) calculation via Black-Scholes
- PCR (Put-Call Ratio) calculation
- Option Chain fetching

Performance Target: <100 μs per feature calculation
"""

import os
import sys
import gc
import time
import math
import threading
import signal
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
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

# Optional: Kite Connect for option chain fetching
try:
    from kiteconnect import KiteConnect
    import yaml
    KITE_AVAILABLE = True
except ImportError:
    KITE_AVAILABLE = False

# =============================================================================
# CONFIGURATION
# =============================================================================

REDIS_HOST = os.getenv('REDIS_HOST', 'redis-master')
REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))
REDIS_PASSWORD = os.getenv('REDIS_PASSWORD', '')
API_PORT = int(os.getenv('API_PORT', 8003))
TICK_STREAM = os.getenv('TICK_STREAM', 'mft:ticks')
CALCULATION_INTERVAL_MS = int(os.getenv('CALCULATION_INTERVAL_MS', 25))
OPTION_CHAIN_INTERVAL_SEC = int(os.getenv('OPTION_CHAIN_INTERVAL_SEC', 30))

# Default instruments: NIFTY, BANKNIFTY, VIX
DEFAULT_INSTRUMENTS = os.getenv('DEFAULT_INSTRUMENTS', '256265,260105,264969')

GC_COLLECTION_INTERVAL = 200

# Instrument tokens
NIFTY_TOKEN = 256265
BANKNIFTY_TOKEN = 260105
VIX_TOKEN = 264969

# Risk-free rate for options pricing (India 10Y yield ~ 7%)
RISK_FREE_RATE = 0.07

# =============================================================================
# LOGGING
# =============================================================================

def log_info(msg):
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f"[{ts}] [INFO] {msg}", flush=True)

def log_error(msg):
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f"[{ts}] [ERROR] {msg}", flush=True)

def log_debug(msg):
    if os.getenv('DEBUG', '').lower() == 'true':
        ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        print(f"[{ts}] [DEBUG] {msg}", flush=True)

# =============================================================================
# JIT-COMPILED CALCULATIONS - ORIGINAL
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
# JIT-COMPILED CALCULATIONS - NEW OPTIONS FEATURES
# =============================================================================

@jit(nopython=True, cache=True, fastmath=True)
def calc_atr(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14):
    """
    Calculate Average True Range (ATR)
    
    ATR = Average of True Range over N periods
    True Range = max(High-Low, |High-PrevClose|, |Low-PrevClose|)
    """
    n = len(closes)
    if n < period + 1:
        return 0.0, 0.0
    
    # Calculate True Range for each period
    tr_sum = 0.0
    for i in range(1, period + 1):
        idx = n - period - 1 + i
        high_low = highs[idx] - lows[idx]
        high_prev_close = abs(highs[idx] - closes[idx - 1])
        low_prev_close = abs(lows[idx] - closes[idx - 1])
        tr = max(high_low, max(high_prev_close, low_prev_close))
        tr_sum += tr
    
    atr = tr_sum / period
    atr_pct = (atr / closes[n - 1]) * 100.0 if closes[n - 1] > 0 else 0.0
    
    return atr, atr_pct

@jit(nopython=True, cache=True, fastmath=True)
def calc_atr_compression(current_atr: float, atr_history: np.ndarray, lookback: int = 20):
    """Calculate ATR compression ratio (current ATR vs average ATR)"""
    n = len(atr_history)
    if n < lookback or current_atr <= 0:
        return 1.0
    
    avg_atr = np.mean(atr_history[-lookback:])
    if avg_atr <= 0:
        return 1.0
    
    return current_atr / avg_atr

@jit(nopython=True, cache=True, fastmath=True)
def calc_vix_features(vix_prices: np.ndarray, n: int):
    """Calculate VIX-related features"""
    if n < 2:
        return 0.0, 0.0, 0.0, 0
    
    current_vix = vix_prices[n - 1]
    
    # VIX change over different periods
    vix_change_5m = 0.0
    vix_change_15m = 0.0
    
    if n > 1:
        vix_change_5m = ((current_vix / vix_prices[n - 2]) - 1.0) * 100.0
    if n > 3:
        vix_change_15m = ((current_vix / vix_prices[n - 4]) - 1.0) * 100.0
    
    # VIX regime: 0 = low (<13), 1 = normal (13-20), 2 = high (>20)
    regime = 1
    if current_vix < 13:
        regime = 0  # Complacency
    elif current_vix > 20:
        regime = 2  # Fear
    
    return current_vix, vix_change_5m, vix_change_15m, regime

# =============================================================================
# BLACK-SCHOLES IV CALCULATION (Non-JIT due to scipy dependency)
# =============================================================================

def norm_cdf(x: float) -> float:
    """Standard normal cumulative distribution function"""
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))

def norm_pdf(x: float) -> float:
    """Standard normal probability density function"""
    return math.exp(-0.5 * x * x) / math.sqrt(2 * math.pi)

def black_scholes_price(S: float, K: float, T: float, r: float, sigma: float, is_call: bool) -> float:
    """Calculate Black-Scholes option price"""
    if T <= 0 or sigma <= 0 or S <= 0 or K <= 0:
        return 0.0
    
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    
    if is_call:
        price = S * norm_cdf(d1) - K * math.exp(-r * T) * norm_cdf(d2)
    else:
        price = K * math.exp(-r * T) * norm_cdf(-d2) - S * norm_cdf(-d1)
    
    return price

def calc_iv_newton_raphson(
    option_price: float,
    spot: float,
    strike: float,
    tte_years: float,
    rate: float,
    is_call: bool,
    max_iterations: int = 50,
    tolerance: float = 1e-6
) -> float:
    """
    Calculate Implied Volatility using Newton-Raphson method.
    
    Args:
        option_price: Market price of the option
        spot: Current spot price
        strike: Strike price
        tte_years: Time to expiry in years
        rate: Risk-free interest rate
        is_call: True for call, False for put
    
    Returns:
        Implied volatility as decimal (0.20 = 20%)
    """
    if option_price <= 0 or spot <= 0 or strike <= 0 or tte_years <= 0:
        return 0.0
    
    # Initial guess using Brenner-Subrahmanyam approximation
    sigma = math.sqrt(2 * math.pi / tte_years) * (option_price / spot)
    sigma = max(0.01, min(sigma, 5.0))  # Clamp between 1% and 500%
    
    for _ in range(max_iterations):
        price = black_scholes_price(spot, strike, tte_years, rate, sigma, is_call)
        
        # Calculate vega
        d1 = (math.log(spot / strike) + (rate + 0.5 * sigma * sigma) * tte_years) / (sigma * math.sqrt(tte_years))
        vega = spot * math.sqrt(tte_years) * norm_pdf(d1)
        
        if vega < 1e-10:
            break
        
        diff = price - option_price
        if abs(diff) < tolerance:
            return sigma
        
        sigma = sigma - diff / vega
        sigma = max(0.001, min(sigma, 10.0))  # Keep sigma reasonable
    
    return sigma

def calc_iv_bisection(
    option_price: float,
    spot: float,
    strike: float,
    tte_years: float,
    rate: float,
    is_call: bool,
    max_iterations: int = 100
) -> float:
    """Fallback IV calculation using bisection method"""
    if option_price <= 0 or spot <= 0 or strike <= 0 or tte_years <= 0:
        return 0.0
    
    low, high = 0.001, 5.0
    
    for _ in range(max_iterations):
        mid = (low + high) / 2
        price = black_scholes_price(spot, strike, tte_years, rate, mid, is_call)
        
        if abs(price - option_price) < 0.01:
            return mid
        
        if price > option_price:
            high = mid
        else:
            low = mid
    
    return (low + high) / 2

def calc_implied_volatility(
    option_price: float,
    spot: float,
    strike: float,
    tte_years: float,
    rate: float = RISK_FREE_RATE,
    is_call: bool = True
) -> float:
    """
    Calculate IV using Newton-Raphson with bisection fallback.
    Returns annualized IV as percentage.
    """
    # Try Newton-Raphson first
    iv = calc_iv_newton_raphson(option_price, spot, strike, tte_years, rate, is_call)
    
    # Validate result
    if iv <= 0 or iv > 5.0:
        # Fallback to bisection
        iv = calc_iv_bisection(option_price, spot, strike, tte_years, rate, is_call)
    
    return iv * 100  # Return as percentage

def calc_iv_rank(current_iv: float, iv_history: List[float], lookback_days: int = 252) -> float:
    """
    Calculate IV Rank: (Current IV - 52wk Low) / (52wk High - 52wk Low)
    Returns value between 0-100
    """
    if not iv_history or len(iv_history) < 5:
        return 50.0
    
    recent_ivs = iv_history[-lookback_days:] if len(iv_history) > lookback_days else iv_history
    iv_min = min(recent_ivs)
    iv_max = max(recent_ivs)
    
    if iv_max == iv_min:
        return 50.0
    
    return ((current_iv - iv_min) / (iv_max - iv_min)) * 100

def calc_iv_percentile(current_iv: float, iv_history: List[float], lookback_days: int = 252) -> float:
    """
    Calculate IV Percentile: What percentage of days had IV lower than current?
    Returns value between 0-100
    """
    if not iv_history or len(iv_history) < 5:
        return 50.0
    
    recent_ivs = iv_history[-lookback_days:] if len(iv_history) > lookback_days else iv_history
    days_below = sum(1 for iv in recent_ivs if iv < current_iv)
    
    return (days_below / len(recent_ivs)) * 100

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
# VIX TRACKER
# =============================================================================

class VIXTracker:
    """Track India VIX data for feature calculations"""
    
    def __init__(self, max_size: int = 500):
        self.prices = np.zeros(max_size, dtype=np.float64)
        self.idx = 0
        self.max_size = max_size
        self.current_vix = 0.0
        self.last_update = 0.0
    
    def update(self, vix_value: float):
        if vix_value <= 0:
            return
        self.prices[self.idx % self.max_size] = vix_value
        self.idx += 1
        self.current_vix = vix_value
        self.last_update = time.time()
    
    def get_features(self) -> Dict:
        n = min(self.idx, self.max_size)
        if n < 2:
            return {
                'vix_level': 0.0,
                'vix_change_5m': 0.0,
                'vix_change_15m': 0.0,
                'vix_regime': 1  # Normal
            }
        
        vix, change_5m, change_15m, regime = calc_vix_features(self.prices, n)
        
        return {
            'vix_level': float(round(vix, 2)),
            'vix_change_5m': float(round(change_5m, 4)),
            'vix_change_15m': float(round(change_15m, 4)),
            'vix_regime': int(regime)  # 0=low, 1=normal, 2=high
        }

# =============================================================================
# ATR CALCULATOR
# =============================================================================

class ATRCalculator:
    """Calculate and track ATR for an instrument"""
    
    def __init__(self, max_size: int = 500):
        self.highs = np.zeros(max_size, dtype=np.float64)
        self.lows = np.zeros(max_size, dtype=np.float64)
        self.closes = np.zeros(max_size, dtype=np.float64)
        self.atr_history = np.zeros(max_size, dtype=np.float64)
        self.idx = 0
        self.atr_idx = 0
        self.max_size = max_size
        self.current_high = 0.0
        self.current_low = float('inf')
    
    def update_tick(self, price: float):
        """Update with tick data (tracks intraday high/low)"""
        if price <= 0:
            return
        if price > self.current_high:
            self.current_high = price
        if price < self.current_low:
            self.current_low = price
    
    def close_bar(self, close: float):
        """Close the current bar and record OHLC"""
        if close <= 0 or self.current_high == 0:
            return
        
        idx = self.idx % self.max_size
        self.highs[idx] = self.current_high
        self.lows[idx] = self.current_low
        self.closes[idx] = close
        self.idx += 1
        
        # Reset for next bar
        self.current_high = close
        self.current_low = close
    
    def calculate(self, period: int = 14) -> Tuple[float, float, float]:
        """Calculate ATR features"""
        n = min(self.idx, self.max_size)
        if n < period + 1:
            return 0.0, 0.0, 1.0
        
        atr, atr_pct = calc_atr(
            self.highs[:n],
            self.lows[:n],
            self.closes[:n],
            period
        )
        
        # Store ATR history
        self.atr_history[self.atr_idx % self.max_size] = atr
        self.atr_idx += 1
        
        # Calculate compression
        compression = calc_atr_compression(
            atr,
            self.atr_history[:min(self.atr_idx, self.max_size)],
            20
        )
        
        return atr, atr_pct, compression

# =============================================================================
# OPTION CHAIN FETCHER
# =============================================================================

class OptionChainFetcher:
    """Fetches option chain data using Kite API"""
    
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
        self.kite: Optional[KiteConnect] = None
        self.running = False
        self._init_kite()
        
        # IV history for rank/percentile calculations
        self.iv_history: Dict[str, List[float]] = {
            'NIFTY': [],
            'BANKNIFTY': []
        }
        
        # Option chain data
        self.option_chain: Dict[str, Dict] = {}
    
    def _init_kite(self):
        """Initialize Kite Connect"""
        if not KITE_AVAILABLE:
            log_info("Kite Connect not available - option chain fetching disabled")
            return
        
        try:
            paths = ['/app/config/credentials.yaml', 'config/credentials.yaml']
            for path in paths:
                if os.path.exists(path):
                    with open(path, 'r') as f:
                        creds = yaml.safe_load(f)
                    zerodha = creds.get('zerodha', {})
                    api_key = zerodha.get('api_key', '')
                    access_token = zerodha.get('access_token', '')
                    
                    if api_key and access_token:
                        self.kite = KiteConnect(api_key=api_key)
                        self.kite.set_access_token(access_token)
                        log_info("Kite Connect initialized for option chain")
                        return
            
            log_info("Kite credentials not found - option chain disabled")
        except Exception as e:
            log_error(f"Failed to init Kite: {e}")
    
    def start(self):
        """Start the option chain fetcher thread"""
        if not self.kite:
            return
        
        self.running = True
        threading.Thread(target=self._fetch_loop, daemon=True).start()
        log_info(f"Option chain fetcher started (interval: {OPTION_CHAIN_INTERVAL_SEC}s)")
    
    def stop(self):
        self.running = False
    
    def _fetch_loop(self):
        """Periodically fetch option chain"""
        while self.running:
            try:
                self._fetch_option_chain('NIFTY', NIFTY_TOKEN)
                time.sleep(2)  # Rate limiting
                self._fetch_option_chain('BANKNIFTY', BANKNIFTY_TOKEN)
            except Exception as e:
                log_error(f"Option chain fetch error: {e}")
            
            time.sleep(OPTION_CHAIN_INTERVAL_SEC)
    
    def _fetch_option_chain(self, symbol: str, spot_token: int):
        """Fetch option chain for a symbol"""
        if not self.kite:
            return
        
        try:
            # Get spot price - use correct index symbol names
            # NSE index symbols: "NIFTY 50" for NIFTY, "NIFTY BANK" for BANKNIFTY
            if symbol == 'NIFTY':
                index_symbol = "NIFTY 50"
            elif symbol == 'BANKNIFTY':
                index_symbol = "NIFTY BANK"
            else:
                index_symbol = symbol
            
            quote = self.kite.quote([f"NSE:{index_symbol}"])
            spot_key = f"NSE:{index_symbol}"
            if spot_key not in quote:
                log_error(f"No quote data for {spot_key}")
                return
            
            spot_price = quote[spot_key].get('last_price', 0)
            if spot_price <= 0:
                return
            
            # Calculate ATM strike (round to nearest 50 for NIFTY, 100 for BANKNIFTY)
            strike_interval = 50 if symbol == 'NIFTY' else 100
            atm_strike = round(spot_price / strike_interval) * strike_interval
            
            # Get strikes: ATM ± 5
            strikes = [atm_strike + (i * strike_interval) for i in range(-5, 6)]
            
            # Get current expiry (weekly)
            expiry = self._get_current_expiry()
            
            # Get NFO instruments for token lookup - filter by current expiry
            nfo_instruments = self.kite.instruments("NFO")
            
            # Get expiry date from expiry string (e.g., "26120" -> Jan 20, 2026)
            from datetime import datetime
            expiry_date = None
            try:
                # Parse Kite expiry format (YYMDD or YYMD)
                if len(expiry) == 5:
                    expiry_date = datetime.strptime(f"20{expiry[:2]}-{expiry[2]}-{expiry[3:]}", "%Y-%m-%d").date()
                elif len(expiry) == 6:
                    expiry_date = datetime.strptime(f"20{expiry[:2]}-{expiry[2:4]}-{expiry[4:]}", "%Y-%m-%d").date()
            except:
                pass
            
            token_map = {}
            for inst in nfo_instruments:
                if inst['name'] == symbol and inst['instrument_type'] in ['CE', 'PE']:
                    # Filter by expiry if available
                    if expiry_date and inst.get('expiry') != expiry_date:
                        continue
                    key = f"{int(inst['strike'])}{inst['instrument_type']}"
                    token_map[key] = inst['instrument_token']
            
            log_debug(f"Token map for {symbol}: {len(token_map)} tokens resolved")
            
            # Fetch quotes for ATM options
            instruments = []
            for strike in strikes:
                ce_symbol = f"NFO:{symbol}{expiry}{strike}CE"
                pe_symbol = f"NFO:{symbol}{expiry}{strike}PE"
                instruments.extend([ce_symbol, pe_symbol])
            
            quotes = self.kite.quote(instruments)
            
            # Process and store
            chain_data = {
                'spot_price': spot_price,
                'atm_strike': atm_strike,
                'expiry': expiry,
                'timestamp': time.time(),
                'strikes': {}
            }
            
            total_call_oi = 0
            total_put_oi = 0
            total_call_volume = 0
            total_put_volume = 0
            atm_ce_price = 0
            atm_pe_price = 0
            atm_iv = 0
            
            tte_years = self._get_tte_years(expiry)
            
            for strike in strikes:
                ce_key = f"NFO:{symbol}{expiry}{strike}CE"
                pe_key = f"NFO:{symbol}{expiry}{strike}PE"
                
                ce_data = quotes.get(ce_key, {})
                pe_data = quotes.get(pe_key, {})
                
                ce_price = ce_data.get('last_price', 0)
                pe_price = pe_data.get('last_price', 0)
                ce_oi = ce_data.get('oi', 0)
                pe_oi = pe_data.get('oi', 0)
                ce_vol = ce_data.get('volume', 0)
                pe_vol = pe_data.get('volume', 0)
                
                # Calculate IV
                ce_iv = calc_implied_volatility(ce_price, spot_price, strike, tte_years, RISK_FREE_RATE, True) if ce_price > 0 else 0
                pe_iv = calc_implied_volatility(pe_price, spot_price, strike, tte_years, RISK_FREE_RATE, False) if pe_price > 0 else 0
                
                # Get instrument tokens for this strike
                ce_token = token_map.get(f"{strike}CE", 0)
                pe_token = token_map.get(f"{strike}PE", 0)
                
                chain_data['strikes'][str(strike)] = {
                    'ce_price': ce_price,
                    'pe_price': pe_price,
                    'ce_oi': ce_oi,
                    'pe_oi': pe_oi,
                    'ce_volume': ce_vol,
                    'pe_volume': pe_vol,
                    'ce_iv': ce_iv,
                    'pe_iv': pe_iv,
                    'ce_token': ce_token,  # Instrument token for CE
                    'pe_token': pe_token   # Instrument token for PE
                }
                
                total_call_oi += ce_oi
                total_put_oi += pe_oi
                total_call_volume += ce_vol
                total_put_volume += pe_vol
                
                if strike == atm_strike:
                    atm_ce_price = ce_price
                    atm_pe_price = pe_price
                    atm_iv = (ce_iv + pe_iv) / 2 if ce_iv > 0 and pe_iv > 0 else max(ce_iv, pe_iv)
            
            # Calculate PCR
            pcr_oi = total_put_oi / total_call_oi if total_call_oi > 0 else 1.0
            pcr_volume = total_put_volume / total_call_volume if total_call_volume > 0 else 1.0
            
            chain_data['pcr_oi'] = round(pcr_oi, 4)
            chain_data['pcr_volume'] = round(pcr_volume, 4)
            chain_data['atm_ce_price'] = atm_ce_price
            chain_data['atm_pe_price'] = atm_pe_price
            chain_data['atm_iv'] = round(atm_iv, 2)
            chain_data['total_call_oi'] = total_call_oi
            chain_data['total_put_oi'] = total_put_oi
            
            # Update IV history
            if atm_iv > 0:
                self.iv_history[symbol].append(atm_iv)
                # Keep last 252 days
                if len(self.iv_history[symbol]) > 252:
                    self.iv_history[symbol] = self.iv_history[symbol][-252:]
            
            # Calculate IV Rank and Percentile
            iv_rank = calc_iv_rank(atm_iv, self.iv_history[symbol])
            iv_percentile = calc_iv_percentile(atm_iv, self.iv_history[symbol])
            
            chain_data['iv_rank'] = round(iv_rank, 2)
            chain_data['iv_percentile'] = round(iv_percentile, 2)
            
            # Store in class and Redis
            self.option_chain[symbol] = chain_data
            
            # Store in Redis
            redis_key = f"mft:optionchain:{symbol}"
            self.redis.setex(redis_key, 60, json_dumps(chain_data))
            
            log_debug(f"{symbol} chain updated: ATM={atm_strike}, IV={atm_iv:.1f}%, PCR={pcr_oi:.2f}")
            
        except Exception as e:
            log_error(f"Error fetching {symbol} chain: {e}")
    
    def _get_current_expiry(self) -> str:
        """Get current weekly expiry string from Kite instruments"""
        if not self.kite:
            return self._get_fallback_expiry()
        
        try:
            # Get NFO instruments and find nearest NIFTY weekly expiry
            instruments = self.kite.instruments("NFO")
            nifty_options = [i for i in instruments 
                           if i['name'] == 'NIFTY' and i['instrument_type'] == 'CE']
            
            today = datetime.now().date()
            # Get expiries that are >= today
            valid_expiries = sorted(set(
                i['expiry'] for i in nifty_options 
                if i['expiry'] >= today
            ))
            
            if valid_expiries:
                nearest_expiry = valid_expiries[0]
                # Convert to Kite symbol format: YYMD or YYMDD
                year = nearest_expiry.strftime('%y')
                month = str(nearest_expiry.month)
                day = nearest_expiry.strftime('%d')
                return f"{year}{month}{day}"
        except Exception as e:
            log_error(f"Error getting expiry: {e}")
        
        return self._get_fallback_expiry()
    
    def _get_fallback_expiry(self) -> str:
        """Fallback expiry calculation"""
        now = datetime.now()
        days_until_thursday = (3 - now.weekday()) % 7
        if days_until_thursday == 0 and now.hour >= 15:
            days_until_thursday = 7
        expiry_date = now + timedelta(days=days_until_thursday)
        year = expiry_date.strftime('%y')
        month = str(expiry_date.month)
        day = expiry_date.strftime('%d')
        return f"{year}{month}{day}"
    
    def _get_tte_years(self, expiry_str: str) -> float:
        """Calculate time to expiry in years from Kite format (e.g., '26120')"""
        try:
            now = datetime.now()
            # Parse format: YY + M + DD (e.g., "26120" = Jan 20, 2026)
            year = 2000 + int(expiry_str[:2])  # "26" -> 2026
            month = int(expiry_str[2:-2])      # "1" -> 1 (or "12" for December)
            day = int(expiry_str[-2:])         # "20" -> 20
            
            expiry_date = datetime(year, month, day, 15, 30)  # Market close at 15:30
            
            delta = expiry_date - now
            return max(delta.total_seconds() / (365 * 24 * 60 * 60), 0.0001)
        except:
            return 7 / 365  # Default to 7 days
    
    def get_chain(self, symbol: str) -> Dict:
        return self.option_chain.get(symbol, {})

# =============================================================================
# ENHANCED FEATURE CALCULATOR
# =============================================================================

class FeatureCalculator:
    """High-performance feature calculator with options data"""
    
    __slots__ = ('token', 'symbol', 'prices', 'idx', 'max_size',
                 'last_price', 'day_high', 'day_low', 'open_price', 'prev_close',
                 'vwap_pv', 'vwap_vol', 'oi', 'prev_oi', 'bid', 'ask',
                 'bid_qty', 'ask_qty', 'buy_vol', 'sell_vol', 'last_update',
                 '_gc_counter', 'atr_calc')
    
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
        
        # ATR calculator
        self.atr_calc = ATRCalculator(max_size)
    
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
        
        # Update ATR calculator
        self.atr_calc.update_tick(price)
    
    def close_bar(self):
        """Close current bar for ATR calculation"""
        self.atr_calc.close_bar(self.last_price)
    
    def calculate(self, vix_features: Dict = None, option_chain: Dict = None) -> Dict:
        """Calculate all features including new options features"""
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
        
        # JIT calculations (original)
        vwap, vwap_dev = calc_vwap(self.vwap_pv, self.vwap_vol, spot)
        roc_5, roc_10, roc_20 = calc_momentum(prices, n)
        range_pct, pos_in_range = calc_range(self.day_high, self.day_low, spot)
        buy_ratio, sell_ratio, delta = calc_orderflow(self.buy_vol, self.sell_vol)
        spread, depth_imb = calc_spread(self.bid, self.ask, self.bid_qty, self.ask_qty)
        
        oi_change = float((self.oi - self.prev_oi) / self.prev_oi * 100) if self.prev_oi > 0 else 0.0
        oi_dir = 1 if self.oi > self.prev_oi else (-1 if self.oi < self.prev_oi else 0)
        gap_pct = float((self.open_price - self.prev_close) / self.prev_close * 100) if self.prev_close > 0 else 0.0
        
        now = datetime.now()
        # Container is already in IST, no need to convert
        ist_hour = now.hour
        ist_min = now.minute
        
        # Market opens at 9:15 AM (555 minutes) and closes at 3:30 PM (930 minutes)
        current_minutes = ist_hour * 60 + ist_min
        mins_since_open = max(0, current_minutes - 555)
        mins_to_close = max(0, 930 - current_minutes)
        
        # ATR calculation
        atr_14, atr_pct, atr_compression = self.atr_calc.calculate(14)
        
        calc_time_ns = time.perf_counter_ns() - start
        calc_latency.record(calc_time_ns)
        
        # Build feature vector
        features = {
            'instrument_token': int(self.token),
            'symbol': str(self.symbol),
            'timestamp_ns': int(time.time_ns()),
            'spot_price': float(round(spot, 2)),
            
            # Original features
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
            
            # NEW: ATR features
            'atr_14': float(round(atr_14, 2)),
            'atr_pct': float(round(atr_pct, 4)),
            'atr_compression': float(round(atr_compression, 4)),
            
            'is_valid': True,
            'calculation_time_us': float(round(calc_time_ns / 1000, 2))
        }
        
        # Add VIX features if available
        if vix_features:
            features.update({
                'vix_level': vix_features.get('vix_level', 0.0),
                'vix_change_5m': vix_features.get('vix_change_5m', 0.0),
                'vix_change_15m': vix_features.get('vix_change_15m', 0.0),
                'vix_regime': vix_features.get('vix_regime', 1)
            })
        
        # Add option chain features if available
        if option_chain:
            features.update({
                'atm_iv': option_chain.get('atm_iv', 0.0),
                'iv_rank': option_chain.get('iv_rank', 50.0),
                'iv_percentile': option_chain.get('iv_percentile', 50.0),
                'pcr_oi': option_chain.get('pcr_oi', 1.0),
                'pcr_volume': option_chain.get('pcr_volume', 1.0),
                'atm_ce_price': option_chain.get('atm_ce_price', 0.0),
                'atm_pe_price': option_chain.get('atm_pe_price', 0.0),
                'atm_strike': option_chain.get('atm_strike', 0)
            })
        
        return features
    
    def _empty(self) -> Dict:
        return {
            'instrument_token': int(self.token),
            'symbol': str(self.symbol),
            'timestamp_ns': int(time.time_ns()),
            'is_valid': False
        }

# =============================================================================
# ENHANCED FEATURE ENGINE SERVICE
# =============================================================================

class FeatureEngine:
    """Main feature engine service with options data support"""
    
    def __init__(self):
        self.running = False
        self.redis: Optional[redis.Redis] = None
        self.calculators: Dict[int, FeatureCalculator] = {}
        self.features: Dict[int, Dict] = {}
        self.vix_tracker = VIXTracker()
        self.option_chain_fetcher: Optional[OptionChainFetcher] = None
        self.stats = {
            'features_calculated': 0,
            'errors': 0,
            'last_calculation_ms': 0.0,
            'numba_enabled': NUMBA_AVAILABLE,
            'option_chain_enabled': False
        }
    
    def start(self):
        log_info("=" * 60)
        log_info("MFT Enhanced Feature Engine Service v2.0")
        log_info("=" * 60)
        log_info(f"Numba JIT: {'ENABLED' if NUMBA_AVAILABLE else 'DISABLED'}")
        log_info(f"Kite Connect: {'AVAILABLE' if KITE_AVAILABLE else 'DISABLED'}")
        
        # Warm up JIT
        if NUMBA_AVAILABLE:
            log_info("Warming up Numba JIT...")
            dummy = np.array([100.0] * 25, dtype=np.float64)
            _ = calc_momentum(dummy, 25)
            _ = calc_vwap(1000.0, 100, 10.0)
            _ = calc_range(110.0, 90.0, 100.0)
            _ = calc_orderflow(500, 500)
            _ = calc_spread(99.5, 100.5, 1000, 1000)
            _ = calc_atr(dummy, dummy, dummy, 14)
            _ = calc_vix_features(dummy, 25)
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
        
        # Initialize calculators with VIX token
        tokens = [int(t.strip()) for t in DEFAULT_INSTRUMENTS.split(',') if t.strip()]
        
        # Ensure VIX is included
        if VIX_TOKEN not in tokens:
            tokens.append(VIX_TOKEN)
        
        symbols = {
            NIFTY_TOKEN: 'NIFTY 50',
            BANKNIFTY_TOKEN: 'NIFTY BANK',
            VIX_TOKEN: 'INDIA VIX'
        }
        
        for token in tokens:
            self.calculators[token] = FeatureCalculator(token, symbols.get(token, str(token)))
        log_info(f"Initialized {len(self.calculators)} calculators")
        
        # Initialize option chain fetcher
        self.option_chain_fetcher = OptionChainFetcher(self.redis)
        self.option_chain_fetcher.start()
        self.stats['option_chain_enabled'] = KITE_AVAILABLE
        
        self.running = True
        
        threading.Thread(target=self._consumer_loop, daemon=True).start()
        threading.Thread(target=self._calculation_loop, daemon=True).start()
        threading.Thread(target=self._bar_close_loop, daemon=True).start()
        
        log_info("Feature Engine started!")
        log_info("Features: VIX, ATR, IV, PCR enabled")
    
    def stop(self):
        log_info("Stopping Feature Engine...")
        self.running = False
        gc.enable()
        if self.option_chain_fetcher:
            self.option_chain_fetcher.stop()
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
                            price = float(data.get('last_price', 0))
                            
                            # Update VIX tracker
                            if token == VIX_TOKEN:
                                self.vix_tracker.update(price)
                            
                            if token in self.calculators:
                                self.calculators[token].update(
                                    price=price,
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
                # Get VIX features
                vix_features = self.vix_tracker.get_features()
                
                for token, calc in self.calculators.items():
                    # Get option chain for this symbol
                    option_chain = None
                    if token == NIFTY_TOKEN and self.option_chain_fetcher:
                        option_chain = self.option_chain_fetcher.get_chain('NIFTY')
                    elif token == BANKNIFTY_TOKEN and self.option_chain_fetcher:
                        option_chain = self.option_chain_fetcher.get_chain('BANKNIFTY')
                    
                    fv = calc.calculate(vix_features, option_chain)
                    self.features[token] = fv
                    self.stats['features_calculated'] += 1
                    
                    try:
                        self.redis.setex(f"features:{token}", 60, json_dumps(fv))
                        # Also write to symbol-keyed Redis for strategy engine
                        symbol = 'NIFTY' if token == NIFTY_TOKEN else ('BANKNIFTY' if token == BANKNIFTY_TOKEN else None)
                        if symbol:
                            self.redis.setex(f"mft:features:{symbol}", 60, json_dumps(fv))
                    except:
                        pass
                
                self.stats['last_calculation_ms'] = float((time.perf_counter() - start) * 1000)
            except Exception as e:
                log_error(f"Calculation error: {e}")
                self.stats['errors'] += 1
            
            sleep_time = max(0, CALCULATION_INTERVAL_MS / 1000 - (time.perf_counter() - start))
            time.sleep(sleep_time)
    
    def _bar_close_loop(self):
        """Close bars every 5 minutes for ATR calculation"""
        while self.running:
            # Sleep until next 5-minute mark
            now = datetime.now()
            seconds_to_next = 300 - (now.minute % 5) * 60 - now.second
            time.sleep(seconds_to_next)
            
            if not self.running:
                break
            
            # Close bars for all calculators
            for calc in self.calculators.values():
                calc.close_bar()
            
            log_debug("Bars closed for ATR calculation")
    
    def get_features(self, token: int) -> Optional[Dict]:
        return self.features.get(token)
    
    def get_all_features(self) -> Dict:
        # Convert integer token keys to strings for JSON serialization
        return {str(k): v for k, v in self.features.items()}
    
    def get_option_chain(self, symbol: str) -> Dict:
        if self.option_chain_fetcher:
            return self.option_chain_fetcher.get_chain(symbol)
        return {}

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
        # CORS headers
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.end_headers()
        self.wfile.write(body)
    
    def do_OPTIONS(self):
        """Handle CORS preflight requests"""
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.end_headers()
    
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
                    'version': '2.0',
                    'numba': NUMBA_AVAILABLE,
                    'kite': KITE_AVAILABLE,
                    'instruments': len(self.engine.calculators),
                    'vix_level': self.engine.vix_tracker.current_vix
                })
            elif path == '/stats':
                stats = dict(self.engine.stats)
                stats['calculation_latency'] = calc_latency.get_stats()
                stats['vix'] = self.engine.vix_tracker.get_features()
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
                symbol = path.split('/')[-1].upper()
                chain = self.engine.get_option_chain(symbol)
                self.send_json({
                    'symbol': symbol,
                    'atm_iv': chain.get('atm_iv', 0),
                    'iv_rank': chain.get('iv_rank', 0),
                    'iv_percentile': chain.get('iv_percentile', 0),
                    'timestamp': chain.get('timestamp', 0)
                })
            elif path.startswith('/greeks/'):
                symbol = path.split('/')[-1].upper()
                chain = self.engine.get_option_chain(symbol)
                self.send_json({
                    'symbol': symbol,
                    'chain': chain
                })
            elif path.startswith('/optionchain/'):
                symbol = path.split('/')[-1].upper()
                chain = self.engine.get_option_chain(symbol)
                self.send_json(chain)
            elif path == '/vix':
                self.send_json(self.engine.vix_tracker.get_features())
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
    log_info("Endpoints: /health, /stats, /features/current, /vix, /iv/{symbol}, /optionchain/{symbol}")
    
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        engine.stop()
        server.shutdown()

if __name__ == '__main__':
    main()
