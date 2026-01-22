"""
MFT Trading System - Performance & Latency Tests
=================================================

Tests for ensuring system meets latency requirements:
- Feature calculation < 1ms per tick
- Strategy signal < 500us (0.5ms)
- Order placement < 2ms
- End-to-end tick-to-trade < 5ms
"""

import pytest
import sys
import os
import time
import statistics
import numpy as np
from pathlib import Path
from datetime import datetime, date, timedelta

# Add paths
_PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
_STRATEGY_ENGINE = _PROJECT_ROOT / 'docker' / 'services' / 'strategy-engine'
sys.path.insert(0, str(_PROJECT_ROOT))
sys.path.insert(0, str(_STRATEGY_ENGINE))

# Dynamic imports for strategies
import importlib.util
_STRATEGIES_PATH = _STRATEGY_ENGINE / 'strategies'

def _load_module(name):
    spec = importlib.util.spec_from_file_location(f"strategies.{name}", _STRATEGIES_PATH / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

_base = _load_module('base')
_spreads = _load_module('spreads')
_premium = _load_module('premium')

BaseStrategy = _base.BaseStrategy
BullCallSpreadStrategy = _spreads.BullCallSpreadStrategy
IronCondorStrategy = _premium.IronCondorStrategy


# ============================================================================
# LATENCY MEASUREMENT UTILITIES
# ============================================================================

class LatencyProfiler:
    """Utility class for measuring operation latencies"""
    
    def __init__(self):
        self.measurements = []
    
    def measure(self, func, *args, **kwargs):
        """Measure execution time of a function"""
        start = time.perf_counter_ns()
        result = func(*args, **kwargs)
        end = time.perf_counter_ns()
        
        latency_us = (end - start) / 1000  # Convert to microseconds
        self.measurements.append(latency_us)
        
        return result, latency_us
    
    def get_stats(self):
        """Get statistical summary of measurements"""
        if not self.measurements:
            return {}
        
        return {
            'count': len(self.measurements),
            'min_us': min(self.measurements),
            'max_us': max(self.measurements),
            'mean_us': statistics.mean(self.measurements),
            'median_us': statistics.median(self.measurements),
            'stdev_us': statistics.stdev(self.measurements) if len(self.measurements) > 1 else 0,
            'p95_us': np.percentile(self.measurements, 95),
            'p99_us': np.percentile(self.measurements, 99),
        }
    
    def reset(self):
        """Reset measurements"""
        self.measurements = []


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture
def profiler():
    """Fresh latency profiler for each test"""
    return LatencyProfiler()


@pytest.fixture
def sample_features():
    """Sample feature dictionary"""
    return {
        'momentum_5': 0.002,
        'momentum_10': 0.003,
        'rsi': 58,
        'range_pct': 0.005,
        'vwap_distance': 0.001,
        'spread_pct': 0.0002,
        'order_flow_imbalance': 0.1,
        'atr_compression': 0.6,
        'bb_width': 0.012,
    }


@pytest.fixture
def trading_timestamp():
    """Valid trading timestamp"""
    return datetime(2026, 1, 15, 10, 30, 0)


@pytest.fixture
def expiry_date():
    """Next expiry date"""
    return date(2026, 1, 22)


# ============================================================================
# STRATEGY ENTRY LATENCY TESTS
# ============================================================================

class TestStrategyEntryLatency:
    """Test strategy entry signal generation latency"""
    
    # Target: < 500us (0.5ms) per strategy check
    TARGET_LATENCY_US = 500
    
    def test_bull_call_spread_latency(self, profiler, sample_features, trading_timestamp, expiry_date):
        """Bull Call Spread entry check should be < 500us"""
        strategy = BullCallSpreadStrategy({
            'max_daily_trades': 3,
            'min_momentum': 0.001,
            'min_rsi': 52,
        })
        
        # Warm up
        for _ in range(10):
            strategy.check_entry(trading_timestamp, sample_features, 25000, 15.0, expiry_date)
        
        profiler.reset()
        
        # Measure 1000 iterations
        for _ in range(1000):
            profiler.measure(
                strategy.check_entry,
                trading_timestamp, sample_features, 25000, 15.0, expiry_date
            )
        
        stats = profiler.get_stats()
        
        print(f"\nBull Call Spread Entry Latency:")
        print(f"  Mean: {stats['mean_us']:.2f}us")
        print(f"  Median: {stats['median_us']:.2f}us")
        print(f"  P95: {stats['p95_us']:.2f}us")
        print(f"  P99: {stats['p99_us']:.2f}us")
        
        # Assert P95 latency is under target
        assert stats['p95_us'] < self.TARGET_LATENCY_US, \
            f"P95 latency {stats['p95_us']:.2f}us exceeds target {self.TARGET_LATENCY_US}us"
    
    def test_iron_condor_latency(self, profiler, sample_features, trading_timestamp, expiry_date):
        """Iron Condor entry check should be < 500us"""
        strategy = IronCondorStrategy({
            'max_daily_trades': 2,
            'max_momentum_5': 0.001,
            'max_momentum_10': 0.002,
        })
        
        # Use features that would pass entry conditions
        quiet_features = {
            'momentum_5': 0.0005,
            'momentum_10': 0.001,
            'range_pct': 0.005,
        }
        
        # Warm up
        for _ in range(10):
            strategy.check_entry(trading_timestamp, quiet_features, 25000, 15.0, expiry_date)
        
        profiler.reset()
        
        # Measure 1000 iterations
        for _ in range(1000):
            profiler.measure(
                strategy.check_entry,
                trading_timestamp, quiet_features, 25000, 15.0, expiry_date
            )
        
        stats = profiler.get_stats()
        
        print(f"\nIron Condor Entry Latency:")
        print(f"  Mean: {stats['mean_us']:.2f}us")
        print(f"  P95: {stats['p95_us']:.2f}us")
        
        assert stats['p95_us'] < self.TARGET_LATENCY_US
    
    def test_multiple_strategy_latency(self, profiler, sample_features, trading_timestamp, expiry_date):
        """Combined check of multiple strategies should be < 2ms"""
        strategies = [
            BullCallSpreadStrategy({'max_daily_trades': 3}),
            IronCondorStrategy({'max_daily_trades': 2}),
        ]
        
        def check_all_strategies():
            results = []
            for s in strategies:
                result = s.check_entry(trading_timestamp, sample_features, 25000, 15.0, expiry_date)
                results.append(result)
            return results
        
        # Warm up
        for _ in range(10):
            check_all_strategies()
        
        profiler.reset()
        
        # Measure combined latency
        for _ in range(500):
            profiler.measure(check_all_strategies)
        
        stats = profiler.get_stats()
        
        print(f"\nMultiple Strategy Combined Latency:")
        print(f"  Mean: {stats['mean_us']:.2f}us")
        print(f"  P95: {stats['p95_us']:.2f}us")
        
        # Combined should be under 2ms (2000us)
        assert stats['p95_us'] < 2000


# ============================================================================
# FEATURE CALCULATION LATENCY TESTS
# ============================================================================

class TestFeatureCalculationLatency:
    """Test feature calculation latency"""
    
    # Target: < 1ms (1000us) per tick
    TARGET_LATENCY_US = 1000
    
    def test_basic_feature_calculation(self, profiler):
        """Basic feature calculation should be < 1ms"""
        
        # Simulate feature calculation
        def calculate_features(closes, volumes, high, low):
            n = len(closes)
            if n < 20:
                return {}
            
            # Momentum calculations
            mom_5 = (closes[-1] - closes[-6]) / closes[-6]
            mom_10 = (closes[-1] - closes[-11]) / closes[-11]
            
            # VWAP
            vwap = np.sum(closes * volumes) / np.sum(volumes)
            vwap_distance = (closes[-1] - vwap) / vwap
            
            # RSI (simplified)
            deltas = np.diff(closes[-15:])
            gains = np.where(deltas > 0, deltas, 0)
            losses = np.where(deltas < 0, -deltas, 0)
            avg_gain = np.mean(gains)
            avg_loss = np.mean(losses)
            rsi = 100 - (100 / (1 + avg_gain / avg_loss)) if avg_loss > 0 else 50
            
            # Range
            range_pct = (max(high[-10:]) - min(low[-10:])) / closes[-1]
            
            return {
                'momentum_5': mom_5,
                'momentum_10': mom_10,
                'vwap_distance': vwap_distance,
                'rsi': rsi,
                'range_pct': range_pct,
            }
        
        # Generate sample data
        np.random.seed(42)
        n = 100
        closes = 25000 + np.cumsum(np.random.randn(n) * 5)
        volumes = np.random.randint(100, 1000, n).astype(float)
        high = closes + np.random.rand(n) * 10
        low = closes - np.random.rand(n) * 10
        
        # Warm up
        for _ in range(10):
            calculate_features(closes, volumes, high, low)
        
        profiler.reset()
        
        # Measure
        for _ in range(1000):
            profiler.measure(calculate_features, closes, volumes, high, low)
        
        stats = profiler.get_stats()
        
        print(f"\nFeature Calculation Latency:")
        print(f"  Mean: {stats['mean_us']:.2f}us")
        print(f"  P95: {stats['p95_us']:.2f}us")
        
        assert stats['p95_us'] < self.TARGET_LATENCY_US
    
    def test_numpy_operations(self, profiler):
        """NumPy operations for feature calculation should be fast"""
        
        np.random.seed(42)
        data = np.random.randn(1000)
        
        def numpy_ops():
            mean = np.mean(data)
            std = np.std(data)
            percentiles = np.percentile(data, [25, 50, 75, 95, 99])
            rolling_mean = np.convolve(data, np.ones(20)/20, mode='valid')
            return mean, std, percentiles, rolling_mean
        
        # Warm up
        for _ in range(10):
            numpy_ops()
        
        profiler.reset()
        
        for _ in range(1000):
            profiler.measure(numpy_ops)
        
        stats = profiler.get_stats()
        
        print(f"\nNumPy Operations Latency:")
        print(f"  Mean: {stats['mean_us']:.2f}us")
        print(f"  P95: {stats['p95_us']:.2f}us")
        
        # NumPy ops with rolling calculations can take a bit longer
        # Target is 3ms for comprehensive numpy operations
        assert stats['p95_us'] < 3000


# ============================================================================
# THROUGHPUT TESTS
# ============================================================================

class TestThroughput:
    """Test system throughput capabilities"""
    
    def test_ticks_per_second(self, profiler, sample_features, trading_timestamp, expiry_date):
        """System should handle at least 1000 ticks/second"""
        
        strategy = BullCallSpreadStrategy({'max_daily_trades': 3})
        
        # Simulate tick processing
        def process_tick():
            # 1. Update features (simulated)
            features = sample_features.copy()
            features['momentum_5'] += np.random.randn() * 0.0001
            
            # 2. Check strategy
            signal = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
            
            return signal
        
        # Measure for 1 second
        start = time.perf_counter()
        tick_count = 0
        
        while time.perf_counter() - start < 1.0:
            process_tick()
            tick_count += 1
        
        elapsed = time.perf_counter() - start
        tps = tick_count / elapsed
        
        print(f"\nThroughput Test:")
        print(f"  Ticks processed: {tick_count}")
        print(f"  Time: {elapsed:.2f}s")
        print(f"  Ticks/second: {tps:.0f}")
        
        # Should handle at least 1000 ticks/second
        assert tps > 1000, f"Only {tps:.0f} ticks/second, target is 1000+"
    
    def test_strategies_per_second(self, sample_features, trading_timestamp, expiry_date):
        """Should check all strategies > 500 times/second"""
        
        strategies = [
            BullCallSpreadStrategy({'max_daily_trades': 3}),
            IronCondorStrategy({'max_daily_trades': 2}),
        ]
        
        def check_all():
            for s in strategies:
                s.check_entry(trading_timestamp, sample_features, 25000, 15.0, expiry_date)
        
        # Measure for 1 second
        start = time.perf_counter()
        cycle_count = 0
        
        while time.perf_counter() - start < 1.0:
            check_all()
            cycle_count += 1
        
        elapsed = time.perf_counter() - start
        cps = cycle_count / elapsed
        
        print(f"\nStrategy Check Throughput:")
        print(f"  Cycles: {cycle_count}")
        print(f"  Cycles/second: {cps:.0f}")
        
        assert cps > 500


# ============================================================================
# MEMORY USAGE TESTS
# ============================================================================

class TestMemoryUsage:
    """Test memory usage doesn't grow unboundedly"""
    
    def test_strategy_memory_stability(self, sample_features, trading_timestamp, expiry_date):
        """Strategy memory should remain stable over many iterations"""
        import tracemalloc
        
        strategy = BullCallSpreadStrategy({'max_daily_trades': 1000})  # High limit
        
        # Initial allocation
        tracemalloc.start()
        
        for _ in range(1000):
            strategy.check_entry(trading_timestamp, sample_features, 25000, 15.0, expiry_date)
        
        snapshot1 = tracemalloc.take_snapshot()
        
        # Run many more iterations
        for _ in range(10000):
            strategy.check_entry(trading_timestamp, sample_features, 25000, 15.0, expiry_date)
        
        snapshot2 = tracemalloc.take_snapshot()
        
        tracemalloc.stop()
        
        # Compare memory usage
        stats1 = snapshot1.statistics('lineno')
        stats2 = snapshot2.statistics('lineno')
        
        total1 = sum(stat.size for stat in stats1[:10])
        total2 = sum(stat.size for stat in stats2[:10])
        
        growth = total2 - total1
        
        print(f"\nMemory Usage:")
        print(f"  After 1000 iterations: {total1:,} bytes")
        print(f"  After 11000 iterations: {total2:,} bytes")
        print(f"  Growth: {growth:,} bytes")
        
        # Memory growth should be < 1MB total (not percentage-based as base can be small)
        assert growth < 1024 * 1024, f"Memory grew by {growth:,} bytes, should be < 1MB"


# ============================================================================
# END-TO-END LATENCY TEST
# ============================================================================

class TestEndToEndLatency:
    """Test complete tick-to-signal latency"""
    
    # Target: < 5ms end-to-end
    TARGET_E2E_LATENCY_US = 5000
    
    def test_tick_to_signal(self, profiler, trading_timestamp, expiry_date):
        """Complete tick processing should be < 5ms"""
        
        strategies = [
            BullCallSpreadStrategy({'max_daily_trades': 3}),
            IronCondorStrategy({'max_daily_trades': 2}),
        ]
        
        # Historical data buffer
        closes = list(25000 + np.cumsum(np.random.randn(100) * 5))
        volumes = list(np.random.randint(100, 1000, 100).astype(float))
        
        def process_tick(tick_price, tick_volume):
            # 1. Update buffers
            closes.append(tick_price)
            volumes.append(tick_volume)
            if len(closes) > 200:
                closes.pop(0)
                volumes.pop(0)
            
            # 2. Calculate features
            closes_arr = np.array(closes)
            volumes_arr = np.array(volumes)
            
            mom_5 = (closes_arr[-1] - closes_arr[-6]) / closes_arr[-6]
            mom_10 = (closes_arr[-1] - closes_arr[-11]) / closes_arr[-11]
            vwap = np.sum(closes_arr * volumes_arr) / np.sum(volumes_arr)
            
            features = {
                'momentum_5': mom_5,
                'momentum_10': mom_10,
                'vwap_distance': (closes_arr[-1] - vwap) / vwap,
                'rsi': 55,
                'range_pct': 0.005,
            }
            
            # 3. Check all strategies
            signals = []
            for s in strategies:
                signal = s.check_entry(trading_timestamp, features, tick_price, 15.0, expiry_date)
                if signal:
                    signals.append(signal)
            
            return signals
        
        # Warm up
        for _ in range(20):
            process_tick(25000 + np.random.randn() * 10, 500)
        
        profiler.reset()
        
        # Measure
        for _ in range(500):
            tick_price = 25000 + np.random.randn() * 10
            tick_volume = 500 + np.random.randint(-100, 100)
            profiler.measure(process_tick, tick_price, tick_volume)
        
        stats = profiler.get_stats()
        
        print(f"\nEnd-to-End Latency (Tick to Signal):")
        print(f"  Mean: {stats['mean_us']:.2f}us ({stats['mean_us']/1000:.2f}ms)")
        print(f"  Median: {stats['median_us']:.2f}us")
        print(f"  P95: {stats['p95_us']:.2f}us ({stats['p95_us']/1000:.2f}ms)")
        print(f"  P99: {stats['p99_us']:.2f}us ({stats['p99_us']/1000:.2f}ms)")
        
        assert stats['p95_us'] < self.TARGET_E2E_LATENCY_US, \
            f"P95 latency {stats['p95_us']:.0f}us exceeds target {self.TARGET_E2E_LATENCY_US}us"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

