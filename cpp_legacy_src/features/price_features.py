"""
MFT Trading System - Price Features (Python Implementation)
============================================================

High-performance price and technical indicator calculations.
Mirrors the C++ implementation for testing and Python service integration.

Features:
- VWAP Calculator (Rolling intraday)
- ATR Calculator (14-period)
- Momentum Indicators (ROC)
- Range Analysis
- Gap Analysis
"""

import time
from dataclasses import dataclass, field
from typing import Optional, List, Deque
from collections import deque
from enum import Enum


# =============================================================================
# CONSTANTS
# =============================================================================

ATR_PERIOD = 14
ROC_PERIOD_SHORT = 5
ROC_PERIOD_MEDIUM = 10
ROC_PERIOD_LONG = 20


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class OHLCVBar:
    """OHLCV bar structure"""
    open: float = 0.0
    high: float = 0.0
    low: float = 0.0
    close: float = 0.0
    volume: int = 0
    timestamp_ns: int = 0
    
    def true_range(self, prev_close: float) -> float:
        """Calculate True Range"""
        hl = self.high - self.low
        hc = abs(self.high - prev_close)
        lc = abs(self.low - prev_close)
        return max(hl, hc, lc)
    
    def range_pct(self) -> float:
        """Range as percentage of close"""
        if self.close <= 0:
            return 0.0
        return ((self.high - self.low) / self.close) * 100.0
    
    def is_valid(self) -> bool:
        """Check if bar is valid"""
        return (self.open > 0 and self.high > 0 and self.low > 0 and self.close > 0 and
                self.high >= self.low and self.high >= self.open and self.high >= self.close and
                self.low <= self.open and self.low <= self.close)


@dataclass
class VWAPResult:
    """VWAP calculation result"""
    vwap: float = 0.0
    deviation: float = 0.0
    deviation_pct: float = 0.0
    cumulative_volume: float = 0.0
    cumulative_pv: float = 0.0
    is_valid: bool = False


@dataclass
class ATRResult:
    """ATR calculation result"""
    atr: float = 0.0
    atr_pct: float = 0.0
    compression_ratio: float = 0.0
    current_tr: float = 0.0
    is_valid: bool = False


@dataclass
class ROCResult:
    """Rate of Change result"""
    roc_5: float = 0.0
    roc_10: float = 0.0
    roc_20: float = 0.0
    direction: int = 0  # -1=down, 0=neutral, 1=up
    is_valid: bool = False


@dataclass
class RangeResult:
    """Intraday range analysis result"""
    day_high: float = 0.0
    day_low: float = 0.0
    range: float = 0.0
    range_pct: float = 0.0
    position_in_range: float = 0.0
    is_valid: bool = False


@dataclass
class GapResult:
    """Gap analysis result"""
    gap: float = 0.0
    gap_pct: float = 0.0
    gap_fill_pct: float = 0.0
    is_gap_up: bool = False
    is_gap_down: bool = False
    gap_filled: bool = False
    fill_probability: float = 0.0
    is_valid: bool = False


@dataclass
class PriceFeatures:
    """Complete price features for an instrument"""
    # VWAP
    vwap: float = 0.0
    vwap_deviation: float = 0.0
    vwap_deviation_pct: float = 0.0
    
    # ATR
    atr: float = 0.0
    atr_pct: float = 0.0
    atr_compression: float = 0.0
    
    # Momentum
    roc_5: float = 0.0
    roc_10: float = 0.0
    roc_20: float = 0.0
    momentum_direction: int = 0
    
    # Range
    day_high: float = 0.0
    day_low: float = 0.0
    day_range_pct: float = 0.0
    position_in_range: float = 0.0
    
    # Gap
    gap_pct: float = 0.0
    gap_fill_pct: float = 0.0
    gap_fill_probability: float = 0.0
    
    # Metadata
    timestamp_ns: int = 0
    is_valid: bool = False


# =============================================================================
# VWAP CALCULATOR
# =============================================================================

class VWAPCalculator:
    """Rolling Intraday VWAP Calculator"""
    
    def __init__(self):
        self._cumulative_pv = 0.0
        self._cumulative_volume = 0
        self._vwap = 0.0
    
    def update(self, price: float, volume: int) -> None:
        """Update VWAP with new trade"""
        if price <= 0 or volume <= 0:
            return
        
        self._cumulative_pv += price * volume
        self._cumulative_volume += volume
        
        if self._cumulative_volume > 0:
            self._vwap = self._cumulative_pv / self._cumulative_volume
    
    def update_bar(self, bar: OHLCVBar) -> None:
        """Update with OHLCV bar (uses typical price)"""
        typical_price = (bar.high + bar.low + bar.close) / 3.0
        self.update(typical_price, bar.volume)
    
    def get_result(self, current_price: float) -> VWAPResult:
        """Get current VWAP result"""
        result = VWAPResult()
        result.vwap = self._vwap
        result.cumulative_volume = float(self._cumulative_volume)
        result.cumulative_pv = self._cumulative_pv
        
        if self._vwap > 0 and current_price > 0:
            result.deviation = current_price - self._vwap
            result.deviation_pct = (result.deviation / self._vwap) * 100.0
            result.is_valid = True
        
        return result
    
    @property
    def vwap(self) -> float:
        return self._vwap
    
    def reset(self) -> None:
        """Reset for new trading day"""
        self._cumulative_pv = 0.0
        self._cumulative_volume = 0
        self._vwap = 0.0


# =============================================================================
# ATR CALCULATOR
# =============================================================================

class ATRCalculator:
    """Average True Range Calculator (14-period default)"""
    
    def __init__(self, period: int = ATR_PERIOD):
        self._period = period
        self._multiplier = 1.0 / period
        self._atr = 0.0
        self._tr_sum = 0.0
        self._tr_count = 0
        self._prev_close = 0.0
        self._current_tr = 0.0
    
    def update(self, bar: OHLCVBar) -> None:
        """Update ATR with new bar"""
        if not bar.is_valid():
            return
        
        tr = bar.true_range(self._prev_close) if self._prev_close > 0 else bar.high - bar.low
        self._current_tr = tr
        
        if self._tr_count < self._period:
            self._tr_sum += tr
            self._tr_count += 1
            
            if self._tr_count == self._period:
                self._atr = self._tr_sum / self._period
        else:
            # Wilder's smoothing
            self._atr = ((self._atr * (self._period - 1)) + tr) * self._multiplier
        
        self._prev_close = bar.close
    
    def get_result(self, current_price: float) -> ATRResult:
        """Get ATR result"""
        result = ATRResult()
        result.atr = self._atr
        result.current_tr = self._current_tr
        
        if self._atr > 0 and current_price > 0:
            result.atr_pct = (self._atr / current_price) * 100.0
            result.compression_ratio = self._current_tr / self._atr if self._atr > 0 else 0
            result.is_valid = self._tr_count >= self._period
        
        return result
    
    @property
    def atr(self) -> float:
        return self._atr
    
    @property
    def count(self) -> int:
        return self._tr_count
    
    def reset(self) -> None:
        """Reset calculator"""
        self._atr = 0.0
        self._tr_sum = 0.0
        self._tr_count = 0
        self._prev_close = 0.0
        self._current_tr = 0.0


# =============================================================================
# ROC CALCULATOR
# =============================================================================

class ROCCalculator:
    """Rate of Change (ROC) Calculator"""
    
    def __init__(self):
        self._prices: Deque[float] = deque(maxlen=ROC_PERIOD_LONG + 1)
    
    def update(self, price: float) -> None:
        """Update with new price"""
        if price <= 0:
            return
        self._prices.append(price)
    
    def get_result(self) -> ROCResult:
        """Get ROC result"""
        result = ROCResult()
        n = len(self._prices)
        
        if n < 2:
            return result
        
        current = self._prices[-1]
        
        # 5-period ROC
        if n > ROC_PERIOD_SHORT:
            prev = self._prices[-(ROC_PERIOD_SHORT + 1)]
            if prev > 0:
                result.roc_5 = ((current - prev) / prev) * 100.0
        
        # 10-period ROC
        if n > ROC_PERIOD_MEDIUM:
            prev = self._prices[-(ROC_PERIOD_MEDIUM + 1)]
            if prev > 0:
                result.roc_10 = ((current - prev) / prev) * 100.0
        
        # 20-period ROC
        if n > ROC_PERIOD_LONG:
            prev = self._prices[-(ROC_PERIOD_LONG + 1)]
            if prev > 0:
                result.roc_20 = ((current - prev) / prev) * 100.0
                result.is_valid = True
        
        # Direction
        if result.roc_5 > 0.1:
            result.direction = 1
        elif result.roc_5 < -0.1:
            result.direction = -1
        
        return result
    
    def reset(self) -> None:
        """Reset calculator"""
        self._prices.clear()


# =============================================================================
# RANGE ANALYZER
# =============================================================================

class RangeAnalyzer:
    """Intraday Range Analyzer"""
    
    def __init__(self):
        self._day_high = 0.0
        self._day_low = float('inf')
        self._initialized = False
    
    def update(self, price: float) -> None:
        """Update with new price"""
        if price <= 0:
            return
        
        if not self._initialized:
            self._day_high = price
            self._day_low = price
            self._initialized = True
        else:
            self._day_high = max(self._day_high, price)
            self._day_low = min(self._day_low, price)
    
    def update_bar(self, bar: OHLCVBar) -> None:
        """Update with OHLCV bar"""
        if not bar.is_valid():
            return
        
        if not self._initialized:
            self._day_high = bar.high
            self._day_low = bar.low
            self._initialized = True
        else:
            self._day_high = max(self._day_high, bar.high)
            self._day_low = min(self._day_low, bar.low)
    
    def get_result(self, current_price: float) -> RangeResult:
        """Get range analysis result"""
        result = RangeResult()
        
        if not self._initialized:
            return result
        
        result.day_high = self._day_high
        result.day_low = self._day_low
        result.range = self._day_high - self._day_low
        
        if self._day_low > 0:
            result.range_pct = (result.range / self._day_low) * 100.0
        
        if result.range > 0 and current_price > 0:
            result.position_in_range = (current_price - self._day_low) / result.range
            result.position_in_range = max(0.0, min(1.0, result.position_in_range))
        
        result.is_valid = True
        return result
    
    def reset(self) -> None:
        """Reset for new day"""
        self._day_high = 0.0
        self._day_low = float('inf')
        self._initialized = False


# =============================================================================
# GAP ANALYZER
# =============================================================================

class GapAnalyzer:
    """Gap Analysis Calculator"""
    
    def __init__(self):
        self._prev_close = 0.0
        self._open_price = 0.0
        self._gap = 0.0
        self._gap_pct = 0.0
        self._gap_calculated = False
    
    def set_prev_close(self, prev_close: float) -> None:
        """Set previous day's close"""
        self._prev_close = prev_close
        self._gap_calculated = False
    
    def set_open(self, open_price: float) -> None:
        """Set today's open and calculate gap"""
        if self._prev_close <= 0 or open_price <= 0:
            return
        
        self._open_price = open_price
        self._gap = open_price - self._prev_close
        self._gap_pct = (self._gap / self._prev_close) * 100.0
        self._gap_calculated = True
    
    def analyze(self, current_price: float) -> GapResult:
        """Analyze gap status"""
        result = GapResult()
        
        if not self._gap_calculated or current_price <= 0:
            return result
        
        result.gap = self._gap
        result.gap_pct = self._gap_pct
        result.is_gap_up = self._gap > 0
        result.is_gap_down = self._gap < 0
        result.is_valid = True
        
        # Calculate gap fill
        if result.is_gap_up:
            if current_price <= self._prev_close:
                result.gap_filled = True
                result.gap_fill_pct = 1.0
            else:
                filled = self._open_price - current_price
                result.gap_fill_pct = max(0.0, filled / self._gap)
        elif result.is_gap_down:
            if current_price >= self._prev_close:
                result.gap_filled = True
                result.gap_fill_pct = 1.0
            else:
                filled = current_price - self._open_price
                result.gap_fill_pct = max(0.0, filled / abs(self._gap))
        
        # Fill probability estimate
        gap_size = abs(self._gap_pct)
        if gap_size < 0.3:
            base_prob = 0.85
        elif gap_size < 0.5:
            base_prob = 0.70
        elif gap_size < 1.0:
            base_prob = 0.55
        else:
            base_prob = 0.40
        
        result.fill_probability = base_prob + (1.0 - base_prob) * result.gap_fill_pct
        
        return result
    
    def reset(self) -> None:
        """Reset for new day"""
        self._gap_calculated = False
        self._gap = 0.0
        self._gap_pct = 0.0


# =============================================================================
# PRICE FEATURE ENGINE
# =============================================================================

class PriceFeatureEngine:
    """High-performance Price Feature Engine"""
    
    def __init__(self, instrument_token: int):
        self._instrument_token = instrument_token
        self._vwap_calc = VWAPCalculator()
        self._atr_calc = ATRCalculator()
        self._roc_calc = ROCCalculator()
        self._range_analyzer = RangeAnalyzer()
        self._gap_analyzer = GapAnalyzer()
        self._last_price = 0.0
    
    def update_bar(self, bar: OHLCVBar) -> None:
        """Update with new OHLCV bar"""
        if not bar.is_valid():
            return
        
        self._vwap_calc.update_bar(bar)
        self._atr_calc.update(bar)
        self._roc_calc.update(bar.close)
        self._range_analyzer.update_bar(bar)
        self._last_price = bar.close
    
    def update_tick(self, price: float, volume: int) -> None:
        """Update with tick price"""
        if price <= 0:
            return
        
        self._vwap_calc.update(price, volume)
        self._roc_calc.update(price)
        self._range_analyzer.update(price)
        self._last_price = price
    
    def set_prev_close(self, prev_close: float) -> None:
        """Set previous day's close for gap analysis"""
        self._gap_analyzer.set_prev_close(prev_close)
    
    def set_open(self, open_price: float) -> None:
        """Set today's open for gap analysis"""
        self._gap_analyzer.set_open(open_price)
    
    def get_features(self) -> PriceFeatures:
        """Get all current price features"""
        features = PriceFeatures()
        
        # VWAP
        vwap_result = self._vwap_calc.get_result(self._last_price)
        features.vwap = vwap_result.vwap
        features.vwap_deviation = vwap_result.deviation
        features.vwap_deviation_pct = vwap_result.deviation_pct
        
        # ATR
        atr_result = self._atr_calc.get_result(self._last_price)
        features.atr = atr_result.atr
        features.atr_pct = atr_result.atr_pct
        features.atr_compression = atr_result.compression_ratio
        
        # Momentum
        roc_result = self._roc_calc.get_result()
        features.roc_5 = roc_result.roc_5
        features.roc_10 = roc_result.roc_10
        features.roc_20 = roc_result.roc_20
        features.momentum_direction = roc_result.direction
        
        # Range
        range_result = self._range_analyzer.get_result(self._last_price)
        features.day_high = range_result.day_high
        features.day_low = range_result.day_low
        features.day_range_pct = range_result.range_pct
        features.position_in_range = range_result.position_in_range
        
        # Gap
        gap_result = self._gap_analyzer.analyze(self._last_price)
        features.gap_pct = gap_result.gap_pct
        features.gap_fill_pct = gap_result.gap_fill_pct
        features.gap_fill_probability = gap_result.fill_probability
        
        features.timestamp_ns = time.time_ns()
        features.is_valid = self._last_price > 0
        
        return features
    
    def reset_day(self) -> None:
        """Reset for new trading day"""
        self._vwap_calc.reset()
        self._range_analyzer.reset()
        self._gap_analyzer.reset()
    
    @property
    def instrument_token(self) -> int:
        return self._instrument_token


# =============================================================================
# BENCHMARK
# =============================================================================

def benchmark_price_features(num_iterations: int = 10000) -> dict:
    """Benchmark price feature calculations"""
    engine = PriceFeatureEngine(12345)
    
    # Pre-populate with some data
    for i in range(25):
        bar = OHLCVBar(
            open=100.0 + i * 0.1,
            high=101.0 + i * 0.1,
            low=99.0 + i * 0.1,
            close=100.5 + i * 0.1,
            volume=1000 + i * 100,
            timestamp_ns=0
        )
        engine.update_bar(bar)
    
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
    print("MFT Price Features - Performance Benchmark")
    print("=" * 60)
    
    results = benchmark_price_features(10000)
    
    print(f"\nPrice Features Benchmark:")
    print(f"  Iterations:    {results['num_iterations']}")
    print(f"  Avg Time:      {results['avg_time_ns'] / 1000:.2f} us")
    print(f"  Min Time:      {results['min_time_ns'] / 1000:.2f} us")
    print(f"  Max Time:      {results['max_time_ns'] / 1000:.2f} us")
    print(f"  P99 Time:      {results['p99_time_ns'] / 1000:.2f} us")
    print(f"  Meets <1ms:    {'YES' if results['meets_1ms_requirement'] else 'NO'}")
    print("\n" + "=" * 60)

