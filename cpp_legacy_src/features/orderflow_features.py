"""
MFT Trading System - Order Flow Features (Python Implementation)
=================================================================

High-performance order flow feature calculations.
Mirrors the C++ implementation for testing and Python service integration.

Features:
- OI Build-up Analysis
- Put-Call Ratio (OI and Volume based)
- Cumulative Delta (Buy vs Sell pressure)
"""

import time
from dataclasses import dataclass
from typing import Optional, List, Deque
from collections import deque


# =============================================================================
# CONSTANTS
# =============================================================================

OI_CHANGE_PERIODS = 20
DELTA_EMA_ALPHA = 0.1


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class OIBuildupResult:
    """OI Build-up analysis result"""
    current_oi: int = 0
    prev_oi: int = 0
    oi_change: int = 0
    oi_change_pct: float = 0.0
    direction: int = 0  # -1=unwinding, 0=stable, 1=buildup
    change_rate: float = 0.0
    long_buildup: bool = False
    short_buildup: bool = False
    long_unwinding: bool = False
    short_covering: bool = False
    is_valid: bool = False


@dataclass
class PCRResult:
    """Put-Call Ratio result"""
    pcr_oi: float = 0.0
    put_oi: int = 0
    call_oi: int = 0
    pcr_volume: float = 0.0
    put_volume: int = 0
    call_volume: int = 0
    pcr_oi_change: float = 0.0
    pcr_volume_change: float = 0.0
    sentiment: int = 0  # -1=bearish, 0=neutral, 1=bullish
    is_valid: bool = False


@dataclass
class CumulativeDeltaResult:
    """Cumulative Delta result"""
    cumulative_delta: float = 0.0
    delta_change: float = 0.0
    delta_ema: float = 0.0
    buy_volume: int = 0
    sell_volume: int = 0
    total_volume: int = 0
    buy_ratio: float = 0.0
    sell_ratio: float = 0.0
    aggressor_ratio: float = 0.0
    pressure: int = 0  # -1=sell, 0=neutral, 1=buy
    pressure_strength: float = 0.0
    is_valid: bool = False


@dataclass
class OrderFlowFeatures:
    """Complete order flow features for an instrument"""
    # OI Analysis
    current_oi: int = 0
    oi_change_pct: float = 0.0
    oi_direction: int = 0
    long_buildup: bool = False
    short_buildup: bool = False
    long_unwinding: bool = False
    short_covering: bool = False
    
    # PCR
    pcr_oi: float = 0.0
    pcr_volume: float = 0.0
    pcr_change: float = 0.0
    pcr_sentiment: int = 0
    
    # Cumulative Delta
    cumulative_delta: float = 0.0
    buy_ratio: float = 0.0
    sell_ratio: float = 0.0
    pressure: int = 0
    pressure_strength: float = 0.0
    
    # Metadata
    timestamp_ns: int = 0
    is_valid: bool = False


# =============================================================================
# OI BUILD-UP CALCULATOR
# =============================================================================

class OIBuildupCalculator:
    """OI Build-up Analysis Calculator"""
    
    def __init__(self):
        self._oi_history: Deque[int] = deque(maxlen=OI_CHANGE_PERIODS)
        self._price_history: Deque[float] = deque(maxlen=OI_CHANGE_PERIODS)
        self._current_oi = 0
        self._current_price = 0.0
    
    def update(self, oi: int, price: float) -> None:
        """Update with new OI and price data"""
        if oi < 0 or price <= 0:
            return
        
        self._oi_history.append(oi)
        self._price_history.append(price)
        self._current_oi = oi
        self._current_price = price
    
    def analyze(self) -> OIBuildupResult:
        """Get OI buildup analysis"""
        result = OIBuildupResult()
        result.current_oi = self._current_oi
        
        if len(self._oi_history) < 2:
            return result
        
        # Get previous OI
        result.prev_oi = self._oi_history[-2]
        result.oi_change = self._current_oi - result.prev_oi
        
        if result.prev_oi > 0:
            result.oi_change_pct = (result.oi_change / result.prev_oi) * 100.0
        
        # Direction
        if result.oi_change > 0:
            result.direction = 1
        elif result.oi_change < 0:
            result.direction = -1
        
        # Change rate
        if len(self._oi_history) >= 5:
            start_oi = self._oi_history[0]
            if start_oi > 0:
                result.change_rate = (self._current_oi - start_oi) / (len(self._oi_history) - 1)
        
        # Price-OI relationship analysis
        if len(self._price_history) >= 2:
            prev_price = self._price_history[-2]
            price_change = self._current_price - prev_price
            
            if result.oi_change > 0:
                if price_change > 0:
                    result.long_buildup = True
                else:
                    result.short_buildup = True
            elif result.oi_change < 0:
                if price_change < 0:
                    result.long_unwinding = True
                else:
                    result.short_covering = True
        
        result.is_valid = True
        return result
    
    def reset(self) -> None:
        """Reset calculator"""
        self._oi_history.clear()
        self._price_history.clear()
        self._current_oi = 0
        self._current_price = 0.0


# =============================================================================
# PUT-CALL RATIO CALCULATOR
# =============================================================================

class PCRCalculator:
    """Put-Call Ratio Calculator"""
    
    def __init__(self):
        self._put_oi = 0
        self._call_oi = 0
        self._put_volume = 0
        self._call_volume = 0
        self._current_pcr_oi = 0.0
        self._current_pcr_volume = 0.0
        self._prev_pcr_oi = 0.0
        self._prev_pcr_volume = 0.0
        self._pcr_oi_history: Deque[float] = deque(maxlen=20)
    
    def update(self, put_oi: int, call_oi: int,
               put_volume: int = 0, call_volume: int = 0) -> None:
        """Update with new put and call data"""
        # Save previous
        self._prev_pcr_oi = self._current_pcr_oi
        self._prev_pcr_volume = self._current_pcr_volume
        
        # Update current
        self._put_oi = put_oi
        self._call_oi = call_oi
        self._put_volume = put_volume
        self._call_volume = call_volume
        
        # Calculate PCR OI
        if call_oi > 0:
            self._current_pcr_oi = put_oi / call_oi
        
        # Calculate PCR Volume
        if call_volume > 0:
            self._current_pcr_volume = put_volume / call_volume
        
        self._pcr_oi_history.append(self._current_pcr_oi)
    
    def get_result(self) -> PCRResult:
        """Get PCR result"""
        result = PCRResult()
        
        result.put_oi = self._put_oi
        result.call_oi = self._call_oi
        result.put_volume = self._put_volume
        result.call_volume = self._call_volume
        
        result.pcr_oi = self._current_pcr_oi
        result.pcr_volume = self._current_pcr_volume
        
        result.pcr_oi_change = self._current_pcr_oi - self._prev_pcr_oi
        result.pcr_volume_change = self._current_pcr_volume - self._prev_pcr_volume
        
        # Sentiment (contrarian)
        if self._current_pcr_oi > 1.2:
            result.sentiment = 1  # Bullish
        elif self._current_pcr_oi < 0.7:
            result.sentiment = -1  # Bearish
        else:
            result.sentiment = 0
        
        result.is_valid = self._call_oi > 0
        return result
    
    def get_average_pcr(self) -> float:
        """Get 20-period PCR average"""
        if not self._pcr_oi_history:
            return 0.0
        return sum(self._pcr_oi_history) / len(self._pcr_oi_history)
    
    def get_pcr_percentile(self) -> float:
        """Get PCR percentile vs recent history"""
        if len(self._pcr_oi_history) < 5:
            return -1.0
        
        count_below = sum(1 for pcr in self._pcr_oi_history if pcr < self._current_pcr_oi)
        return (count_below / len(self._pcr_oi_history)) * 100.0
    
    def reset(self) -> None:
        """Reset calculator"""
        self._put_oi = 0
        self._call_oi = 0
        self._put_volume = 0
        self._call_volume = 0
        self._current_pcr_oi = 0.0
        self._current_pcr_volume = 0.0
        self._prev_pcr_oi = 0.0
        self._prev_pcr_volume = 0.0
        self._pcr_oi_history.clear()


# =============================================================================
# CUMULATIVE DELTA CALCULATOR
# =============================================================================

class CumulativeDeltaCalculator:
    """Cumulative Delta Calculator"""
    
    def __init__(self):
        self._cumulative_delta = 0.0
        self._prev_cumulative_delta = 0.0
        self._delta_ema = 0.0
        self._buy_volume = 0
        self._sell_volume = 0
        self._total_volume = 0
        self._last_price = 0.0
        self._last_direction = 0
    
    def add_trade(self, volume: int, is_buy: bool) -> None:
        """Add trade with known direction"""
        if volume <= 0:
            return
        
        if is_buy:
            self._buy_volume += volume
            self._cumulative_delta += volume
        else:
            self._sell_volume += volume
            self._cumulative_delta -= volume
        
        self._total_volume += volume
        
        # Update EMA
        delta = volume if is_buy else -volume
        self._delta_ema = DELTA_EMA_ALPHA * delta + (1.0 - DELTA_EMA_ALPHA) * self._delta_ema
    
    def add_trade_tick_rule(self, volume: int, price: float) -> None:
        """Infer trade direction from tick rule"""
        if volume <= 0 or price <= 0:
            return
        
        if price > self._last_price and self._last_price > 0:
            is_buy = True
            self._last_direction = 1
        elif price < self._last_price and self._last_price > 0:
            is_buy = False
            self._last_direction = -1
        else:
            is_buy = self._last_direction > 0
        
        self._last_price = price
        self.add_trade(volume, is_buy)
    
    def add_trade_quote_rule(self, volume: int, trade_price: float,
                             bid: float, ask: float) -> None:
        """Infer trade direction from bid-ask"""
        if volume <= 0:
            return
        
        mid = (bid + ask) / 2.0
        is_buy = trade_price >= mid
        self.add_trade(volume, is_buy)
    
    def get_result(self) -> CumulativeDeltaResult:
        """Get cumulative delta result"""
        result = CumulativeDeltaResult()
        
        result.cumulative_delta = self._cumulative_delta
        result.delta_ema = self._delta_ema
        result.buy_volume = self._buy_volume
        result.sell_volume = self._sell_volume
        result.total_volume = self._total_volume
        
        if self._total_volume > 0:
            result.buy_ratio = self._buy_volume / self._total_volume
            result.sell_ratio = self._sell_volume / self._total_volume
        
        # Pressure
        if self._total_volume > 0:
            result.aggressor_ratio = abs(result.buy_ratio - result.sell_ratio)
            
            if result.buy_ratio > 0.55:
                result.pressure = 1
                result.pressure_strength = (result.buy_ratio - 0.5) * 2.0
            elif result.sell_ratio > 0.55:
                result.pressure = -1
                result.pressure_strength = (result.sell_ratio - 0.5) * 2.0
            else:
                result.pressure = 0
                result.pressure_strength = 0.0
            
            result.pressure_strength = min(1.0, result.pressure_strength)
        
        result.is_valid = self._total_volume > 0
        return result
    
    def get_period_delta(self) -> int:
        """Get delta for current period"""
        return self._buy_volume - self._sell_volume
    
    def reset_period(self) -> None:
        """Reset for new period (keeps cumulative)"""
        self._prev_cumulative_delta = self._cumulative_delta
        self._buy_volume = 0
        self._sell_volume = 0
        self._total_volume = 0
    
    def reset(self) -> None:
        """Full reset"""
        self._cumulative_delta = 0.0
        self._prev_cumulative_delta = 0.0
        self._delta_ema = 0.0
        self._buy_volume = 0
        self._sell_volume = 0
        self._total_volume = 0
        self._last_price = 0.0
        self._last_direction = 0


# =============================================================================
# ORDER FLOW FEATURE ENGINE
# =============================================================================

class OrderFlowFeatureEngine:
    """High-performance Order Flow Feature Engine"""
    
    def __init__(self, instrument_token: int):
        self._instrument_token = instrument_token
        self._oi_calc = OIBuildupCalculator()
        self._pcr_calc = PCRCalculator()
        self._delta_calc = CumulativeDeltaCalculator()
    
    def update_oi(self, oi: int, price: float) -> None:
        """Update OI data"""
        self._oi_calc.update(oi, price)
    
    def update_pcr(self, put_oi: int, call_oi: int,
                   put_volume: int = 0, call_volume: int = 0) -> None:
        """Update PCR data"""
        self._pcr_calc.update(put_oi, call_oi, put_volume, call_volume)
    
    def add_trade(self, volume: int, price: float) -> None:
        """Add trade for delta calculation (tick rule)"""
        self._delta_calc.add_trade_tick_rule(volume, price)
    
    def add_trade_quote(self, volume: int, price: float, bid: float, ask: float) -> None:
        """Add trade for delta calculation (quote rule)"""
        self._delta_calc.add_trade_quote_rule(volume, price, bid, ask)
    
    def get_features(self) -> OrderFlowFeatures:
        """Get all current order flow features"""
        features = OrderFlowFeatures()
        
        # OI
        oi_result = self._oi_calc.analyze()
        features.current_oi = oi_result.current_oi
        features.oi_change_pct = oi_result.oi_change_pct
        features.oi_direction = oi_result.direction
        features.long_buildup = oi_result.long_buildup
        features.short_buildup = oi_result.short_buildup
        features.long_unwinding = oi_result.long_unwinding
        features.short_covering = oi_result.short_covering
        
        # PCR
        pcr_result = self._pcr_calc.get_result()
        features.pcr_oi = pcr_result.pcr_oi
        features.pcr_volume = pcr_result.pcr_volume
        features.pcr_change = pcr_result.pcr_oi_change
        features.pcr_sentiment = pcr_result.sentiment
        
        # Delta
        delta_result = self._delta_calc.get_result()
        features.cumulative_delta = delta_result.cumulative_delta
        features.buy_ratio = delta_result.buy_ratio
        features.sell_ratio = delta_result.sell_ratio
        features.pressure = delta_result.pressure
        features.pressure_strength = delta_result.pressure_strength
        
        features.timestamp_ns = time.time_ns()
        features.is_valid = True
        
        return features
    
    def reset_period(self) -> None:
        """Reset for new period"""
        self._delta_calc.reset_period()
    
    def reset_day(self) -> None:
        """Full reset for new day"""
        self._oi_calc.reset()
        self._pcr_calc.reset()
        self._delta_calc.reset()
    
    @property
    def instrument_token(self) -> int:
        return self._instrument_token


# =============================================================================
# BENCHMARK
# =============================================================================

def benchmark_orderflow_features(num_iterations: int = 10000) -> dict:
    """Benchmark order flow feature calculations"""
    engine = OrderFlowFeatureEngine(12345)
    
    # Pre-populate with some data
    for i in range(20):
        engine.update_oi(100000 + i * 1000, 100.0 + i * 0.5)
        engine.update_pcr(100000, 90000)
        engine.add_trade(1000, 100.0)
    
    times = []
    for i in range(num_iterations):
        start = time.perf_counter_ns()
        features = engine.get_features()
        end = time.perf_counter_ns()
        times.append(end - start)
    
    times.sort()
    
    return {
        'num_iterations': num_iterations,
        'avg_time_ns': sum(times) / len(times),
        'min_time_ns': times[0],
        'max_time_ns': times[-1],
        'p99_time_ns': times[int(num_iterations * 0.99)],
        'meets_1ms_requirement': times[int(num_iterations * 0.99)] < 1_000_000
    }


if __name__ == "__main__":
    print("=" * 60)
    print("MFT Order Flow Features - Performance Benchmark")
    print("=" * 60)
    
    results = benchmark_orderflow_features(10000)
    
    print(f"\nOrder Flow Features Benchmark:")
    print(f"  Iterations:    {results['num_iterations']}")
    print(f"  Avg Time:      {results['avg_time_ns'] / 1000:.2f} us")
    print(f"  Min Time:      {results['min_time_ns'] / 1000:.2f} us")
    print(f"  Max Time:      {results['max_time_ns'] / 1000:.2f} us")
    print(f"  P99 Time:      {results['p99_time_ns'] / 1000:.2f} us")
    print(f"  Meets <1ms:    {'YES' if results['meets_1ms_requirement'] else 'NO'}")
    print("\n" + "=" * 60)

