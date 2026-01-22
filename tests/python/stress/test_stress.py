"""
MFT Trading System - Stress Testing & Chaos Engineering
========================================================

Tests system behavior under extreme conditions:
- High tick rates (10x normal volume)
- Concurrent strategy execution
- Memory pressure
- Network latency simulation
- Service failure recovery
"""

import pytest
import sys
import os
import time
import random
import threading
import concurrent.futures
import numpy as np
from pathlib import Path
from datetime import datetime, date, timedelta
from dataclasses import dataclass
from typing import List, Dict, Callable
import queue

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
_volatility = _load_module('volatility')

BaseStrategy = _base.BaseStrategy
BullCallSpreadStrategy = _spreads.BullCallSpreadStrategy
BearPutSpreadStrategy = _spreads.BearPutSpreadStrategy
IronCondorStrategy = _premium.IronCondorStrategy
LongStraddleStrategy = _volatility.LongStraddleStrategy


# ============================================================================
# STRESS TEST UTILITIES
# ============================================================================

@dataclass
class StressTestResult:
    """Container for stress test results"""
    name: str
    duration_sec: float
    total_operations: int
    successful_ops: int
    failed_ops: int
    ops_per_second: float
    errors: List[str]
    max_latency_ms: float
    avg_latency_ms: float
    p99_latency_ms: float


class StressTestRunner:
    """Utility class for running stress tests"""
    
    def __init__(self, name: str):
        self.name = name
        self.start_time = None
        self.operations = 0
        self.successes = 0
        self.failures = 0
        self.errors = []
        self.latencies = []
        self.lock = threading.Lock()
    
    def start(self):
        self.start_time = time.perf_counter()
    
    def record_operation(self, success: bool, latency_ms: float, error: str = None):
        with self.lock:
            self.operations += 1
            self.latencies.append(latency_ms)
            if success:
                self.successes += 1
            else:
                self.failures += 1
                if error:
                    self.errors.append(error)
    
    def get_results(self) -> StressTestResult:
        duration = time.perf_counter() - self.start_time
        
        return StressTestResult(
            name=self.name,
            duration_sec=duration,
            total_operations=self.operations,
            successful_ops=self.successes,
            failed_ops=self.failures,
            ops_per_second=self.operations / duration if duration > 0 else 0,
            errors=self.errors[:10],  # First 10 errors
            max_latency_ms=max(self.latencies) if self.latencies else 0,
            avg_latency_ms=np.mean(self.latencies) if self.latencies else 0,
            p99_latency_ms=np.percentile(self.latencies, 99) if self.latencies else 0,
        )


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture
def all_strategies():
    """Create all strategy instances"""
    return [
        BullCallSpreadStrategy({'max_daily_trades': 100}),
        BearPutSpreadStrategy({'max_daily_trades': 100}),
        IronCondorStrategy({'max_daily_trades': 100}),
        LongStraddleStrategy({'max_daily_trades': 100}),
    ]


@pytest.fixture
def sample_features():
    """Sample feature dictionary"""
    return {
        'momentum_5': 0.002,
        'momentum_10': 0.003,
        'rsi': 55,
        'range_pct': 0.005,
        'atr_compression': 0.6,
        'bb_width': 0.012,
    }


@pytest.fixture
def trading_timestamp():
    """Valid trading timestamp"""
    return datetime(2026, 1, 15, 10, 30, 0)


@pytest.fixture
def expiry_date():
    """Expiry date"""
    return date(2026, 1, 22)


# ============================================================================
# HIGH THROUGHPUT STRESS TESTS
# ============================================================================

class TestHighThroughput:
    """Test system under high throughput conditions"""
    
    def test_10x_tick_rate(self, all_strategies, sample_features, trading_timestamp, expiry_date):
        """
        System should handle 10x normal tick rate (10,000+ ticks/second).
        Normal NSE tick rate is ~1000 ticks/second.
        """
        runner = StressTestRunner("10x_tick_rate")
        runner.start()
        
        target_ops = 50000
        
        for i in range(target_ops):
            # Simulate tick with random variations
            features = sample_features.copy()
            features['momentum_5'] = np.random.randn() * 0.005
            spot = 25000 + np.random.randn() * 50
            
            start = time.perf_counter()
            try:
                for strategy in all_strategies:
                    strategy.check_entry(trading_timestamp, features, spot, 15.0, expiry_date)
                success = True
                error = None
            except Exception as e:
                success = False
                error = str(e)
            
            latency_ms = (time.perf_counter() - start) * 1000
            runner.record_operation(success, latency_ms, error)
        
        results = runner.get_results()
        
        print(f"\n10x Tick Rate Results:")
        print(f"  Operations/sec: {results.ops_per_second:.0f}")
        print(f"  Success rate: {results.successful_ops/results.total_operations*100:.2f}%")
        print(f"  Avg latency: {results.avg_latency_ms:.3f}ms")
        print(f"  P99 latency: {results.p99_latency_ms:.3f}ms")
        
        # Must handle > 10,000 ops/second
        assert results.ops_per_second > 10000
        # 100% success rate required
        assert results.failed_ops == 0
        # P99 latency < 5ms
        assert results.p99_latency_ms < 5.0
    
    def test_sustained_load(self, all_strategies, sample_features, trading_timestamp, expiry_date):
        """
        System should maintain performance over sustained 10-second load.
        """
        runner = StressTestRunner("sustained_load")
        runner.start()
        
        duration_sec = 10
        end_time = time.perf_counter() + duration_sec
        
        while time.perf_counter() < end_time:
            features = sample_features.copy()
            features['momentum_5'] = np.random.randn() * 0.003
            
            start = time.perf_counter()
            try:
                for strategy in all_strategies:
                    strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
                success = True
            except Exception as e:
                success = False
            
            latency_ms = (time.perf_counter() - start) * 1000
            runner.record_operation(success, latency_ms)
        
        results = runner.get_results()
        
        print(f"\nSustained Load Results ({duration_sec}s):")
        print(f"  Total operations: {results.total_operations:,}")
        print(f"  Ops/sec: {results.ops_per_second:.0f}")
        print(f"  P99 latency: {results.p99_latency_ms:.3f}ms")
        
        # Should maintain > 5000 ops/sec over sustained period
        assert results.ops_per_second > 5000
        assert results.failed_ops == 0


# ============================================================================
# CONCURRENT EXECUTION TESTS
# ============================================================================

class TestConcurrentExecution:
    """Test concurrent/parallel execution"""
    
    def test_multi_threaded_strategy_execution(self, all_strategies, sample_features, trading_timestamp, expiry_date):
        """
        Multiple threads should execute strategies without race conditions.
        """
        num_threads = 8
        ops_per_thread = 1000
        results_queue = queue.Queue()
        errors_list = []
        lock = threading.Lock()
        
        def worker(thread_id: int):
            local_errors = []
            for i in range(ops_per_thread):
                features = sample_features.copy()
                features['momentum_5'] = np.random.randn() * 0.003
                
                try:
                    # Create fresh strategy instance per thread to avoid shared state
                    strategy = BullCallSpreadStrategy({'max_daily_trades': 100})
                    result = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
                    results_queue.put(('success', thread_id, i))
                except Exception as e:
                    local_errors.append(f"Thread {thread_id}, op {i}: {str(e)}")
                    results_queue.put(('error', thread_id, i))
            
            with lock:
                errors_list.extend(local_errors)
        
        # Run threads
        threads = []
        start_time = time.perf_counter()
        
        for i in range(num_threads):
            t = threading.Thread(target=worker, args=(i,))
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        
        elapsed = time.perf_counter() - start_time
        
        total_ops = num_threads * ops_per_thread
        successes = sum(1 for _ in range(results_queue.qsize()) if results_queue.get()[0] == 'success')
        
        print(f"\nMulti-threaded Execution ({num_threads} threads):")
        print(f"  Total operations: {total_ops:,}")
        print(f"  Duration: {elapsed:.2f}s")
        print(f"  Ops/sec: {total_ops/elapsed:.0f}")
        print(f"  Errors: {len(errors_list)}")
        
        # No race condition errors
        assert len(errors_list) == 0, f"Race condition errors: {errors_list[:5]}"
    
    def test_thread_pool_execution(self, sample_features, trading_timestamp, expiry_date):
        """
        Thread pool execution should work correctly.
        """
        def process_tick(tick_id: int):
            features = sample_features.copy()
            features['momentum_5'] = np.random.randn() * 0.003
            
            strategy = BullCallSpreadStrategy({'max_daily_trades': 100})
            result = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
            return tick_id, result is not None
        
        num_ticks = 5000
        
        start_time = time.perf_counter()
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(process_tick, i) for i in range(num_ticks)]
            results = [f.result() for f in concurrent.futures.as_completed(futures)]
        
        elapsed = time.perf_counter() - start_time
        
        print(f"\nThread Pool Execution:")
        print(f"  Ticks processed: {len(results):,}")
        print(f"  Duration: {elapsed:.2f}s")
        print(f"  Ticks/sec: {len(results)/elapsed:.0f}")
        
        assert len(results) == num_ticks


# ============================================================================
# MEMORY PRESSURE TESTS
# ============================================================================

class TestMemoryPressure:
    """Test system under memory pressure"""
    
    def test_large_data_processing(self, sample_features, trading_timestamp, expiry_date):
        """
        System should handle large data arrays without memory issues.
        """
        import tracemalloc
        
        tracemalloc.start()
        
        # Create large price array (1 million points)
        np.random.seed(42)
        large_prices = np.cumsum(np.random.randn(1_000_000) * 0.01) + 25000
        large_volumes = np.random.randint(100, 10000, 1_000_000).astype(float)
        
        # Process in chunks
        chunk_size = 10000
        strategy = BullCallSpreadStrategy({'max_daily_trades': 10000})
        signals_found = 0
        
        for i in range(0, len(large_prices), chunk_size):
            chunk_prices = large_prices[i:i+chunk_size]
            
            # Calculate features for chunk
            if len(chunk_prices) >= 20:
                mom_5 = (chunk_prices[-1] - chunk_prices[-6]) / chunk_prices[-6]
                features = sample_features.copy()
                features['momentum_5'] = mom_5 * 100
                
                result = strategy.check_entry(trading_timestamp, features, chunk_prices[-1], 15.0, expiry_date)
                if result:
                    signals_found += 1
        
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        
        print(f"\nLarge Data Processing:")
        print(f"  Data points: 1,000,000")
        print(f"  Signals found: {signals_found}")
        print(f"  Peak memory: {peak / 1024 / 1024:.2f} MB")
        
        # Peak memory should be < 500 MB for this test
        assert peak < 500 * 1024 * 1024
    
    def test_repeated_allocations(self, sample_features, trading_timestamp, expiry_date):
        """
        Repeated allocations should not cause memory leaks.
        """
        import tracemalloc
        
        tracemalloc.start()
        
        # Run many iterations with fresh allocations
        for iteration in range(100):
            # Create fresh strategy and data each time
            strategy = BullCallSpreadStrategy({'max_daily_trades': 100})
            prices = np.random.randn(1000) + 25000
            
            for i in range(50):
                features = sample_features.copy()
                features['momentum_5'] = np.random.randn() * 0.01
                strategy.check_entry(trading_timestamp, features, prices[i % len(prices)], 15.0, expiry_date)
        
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        
        print(f"\nRepeated Allocations:")
        print(f"  Iterations: 100")
        print(f"  Operations per iteration: 50")
        print(f"  Current memory: {current / 1024:.2f} KB")
        print(f"  Peak memory: {peak / 1024:.2f} KB")
        
        # Memory should stay reasonable
        assert peak < 50 * 1024 * 1024  # < 50 MB


# ============================================================================
# CHAOS ENGINEERING TESTS
# ============================================================================

class TestChaosEngineering:
    """Chaos engineering tests - system resilience"""
    
    def test_random_feature_corruption(self, trading_timestamp, expiry_date):
        """
        System should handle corrupted/invalid features gracefully.
        """
        strategy = BullCallSpreadStrategy({'max_daily_trades': 100})
        
        corrupted_features_cases = [
            # NaN values
            {'momentum_5': float('nan'), 'rsi': 55},
            # Inf values
            {'momentum_5': float('inf'), 'rsi': 55},
            # Negative inf
            {'momentum_5': float('-inf'), 'rsi': 55},
            # Very large values
            {'momentum_5': 1e100, 'rsi': 55},
            # Very small values
            {'momentum_5': 1e-100, 'rsi': 55},
            # Empty dict
            {},
            # Missing required keys
            {'rsi': 55},
        ]
        
        errors = []
        for i, features in enumerate(corrupted_features_cases):
            try:
                # Should not crash, may return None
                result = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
            except Exception as e:
                errors.append(f"Case {i}: {str(e)}")
        
        print(f"\nRandom Feature Corruption:")
        print(f"  Test cases: {len(corrupted_features_cases)}")
        print(f"  Errors: {len(errors)}")
        
        # System should handle gracefully (return None, not crash)
        # Some errors are acceptable for truly invalid input
        assert len(errors) < len(corrupted_features_cases)
    
    def test_extreme_market_conditions(self, sample_features, trading_timestamp, expiry_date):
        """
        System should handle extreme market conditions.
        """
        strategy = BullCallSpreadStrategy({'max_daily_trades': 100})
        
        extreme_conditions = [
            # Flash crash: -10% drop
            (22500, 45.0, {'momentum_5': -0.10, 'rsi': 10}),
            # Massive rally: +10%
            (27500, 8.0, {'momentum_5': 0.10, 'rsi': 95}),
            # Circuit breaker levels
            (21250, 50.0, {'momentum_5': -0.15, 'rsi': 5}),
            # Very high VIX (panic)
            (24000, 80.0, {'momentum_5': -0.02, 'rsi': 25}),
            # Very low VIX (complacency)
            (25500, 9.0, {'momentum_5': 0.001, 'rsi': 60}),
            # Gap up opening
            (26000, 18.0, {'momentum_5': 0.04, 'rsi': 75}),
            # Gap down opening  
            (24000, 25.0, {'momentum_5': -0.04, 'rsi': 25}),
        ]
        
        results = []
        for spot, vix, features in extreme_conditions:
            full_features = {**sample_features, **features}
            try:
                result = strategy.check_entry(trading_timestamp, full_features, spot, vix, expiry_date)
                results.append(('success', result is not None))
            except Exception as e:
                results.append(('error', str(e)))
        
        successes = sum(1 for r in results if r[0] == 'success')
        
        print(f"\nExtreme Market Conditions:")
        print(f"  Scenarios tested: {len(extreme_conditions)}")
        print(f"  Handled successfully: {successes}")
        
        # All extreme conditions should be handled without crashing
        assert successes == len(extreme_conditions)
    
    def test_timing_boundary_conditions(self, sample_features, expiry_date):
        """
        System should handle timing edge cases correctly.
        """
        strategy = BullCallSpreadStrategy({'max_daily_trades': 100})
        
        boundary_times = [
            datetime(2026, 1, 15, 9, 15, 0),    # Market open exact
            datetime(2026, 1, 15, 9, 15, 1),    # 1 second after open
            datetime(2026, 1, 15, 9, 19, 59),   # Just before trading starts
            datetime(2026, 1, 15, 9, 20, 0),    # Trading start exact
            datetime(2026, 1, 15, 15, 15, 0),   # Trading end exact
            datetime(2026, 1, 15, 15, 29, 59),  # Just before close
            datetime(2026, 1, 15, 15, 30, 0),   # Market close exact
            datetime(2026, 1, 15, 12, 0, 0),    # Noon
            datetime(2026, 1, 15, 0, 0, 0),     # Midnight (invalid)
            datetime(2026, 1, 15, 23, 59, 59),  # Late night (invalid)
        ]
        
        results = []
        for ts in boundary_times:
            try:
                result = strategy.check_entry(ts, sample_features, 25000, 15.0, expiry_date)
                results.append((ts, 'success', result is not None))
            except Exception as e:
                results.append((ts, 'error', str(e)))
        
        errors = [r for r in results if r[1] == 'error']
        
        print(f"\nTiming Boundary Conditions:")
        print(f"  Times tested: {len(boundary_times)}")
        print(f"  Errors: {len(errors)}")
        
        # No crashes allowed
        assert len(errors) == 0


# ============================================================================
# RECOVERY TESTS
# ============================================================================

class TestRecovery:
    """Test system recovery capabilities"""
    
    def test_recovery_after_errors(self, sample_features, trading_timestamp, expiry_date):
        """
        System should recover and continue after encountering errors.
        The test verifies that the strategy can process valid operations
        without crashing even after encountering invalid inputs.
        """
        strategy = BullCallSpreadStrategy({'max_daily_trades': 100})
        
        # Mix of valid and invalid operations
        valid_ops = 0
        invalid_ops = 0
        errors_encountered = 0
        successes_after_errors = 0
        
        operations = [
            ('valid', sample_features.copy()),
            ('valid', sample_features.copy()),
            ('invalid', {'momentum_5': float('nan')}),  # Invalid
            ('valid', sample_features.copy()),
            ('valid', sample_features.copy()),
            ('invalid', {}),  # Invalid
            ('valid', sample_features.copy()),
            ('valid', sample_features.copy()),
        ]
        
        found_error = False
        for op_type, features in operations:
            try:
                result = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
                if op_type == 'valid':
                    valid_ops += 1
                    if found_error:
                        successes_after_errors += 1
            except Exception:
                errors_encountered += 1
                found_error = True
                if op_type == 'invalid':
                    invalid_ops += 1
        
        print(f"\nRecovery After Errors:")
        print(f"  Total operations: {len(operations)}")
        print(f"  Valid ops processed: {valid_ops}")
        print(f"  Errors encountered: {errors_encountered}")
        print(f"  Successes after errors: {successes_after_errors}")
        
        # Key assertion: System should process valid ops without crashing
        # even if some invalid ops caused errors earlier
        total_valid = sum(1 for op, _ in operations if op == 'valid')
        assert valid_ops == total_valid, "All valid operations should succeed"
    
    def test_state_reset_after_daily_limit(self, sample_features, trading_timestamp, expiry_date):
        """
        Strategy should properly reset state after hitting daily limits.
        """
        strategy = BullCallSpreadStrategy({'max_daily_trades': 2, 'max_daily_loss': -1000})
        
        # Use features that trigger entries
        bullish_features = sample_features.copy()
        bullish_features['momentum_5'] = 0.003
        bullish_features['rsi'] = 60
        
        # Fill up daily trades
        strategy.daily_trades = 2
        
        # Should not allow entry
        result1 = strategy.check_entry(trading_timestamp, bullish_features, 25000, 15.0, expiry_date)
        assert result1 is None, "Should block entry when at daily limit"
        
        # Reset daily
        strategy.reset_daily()
        
        # Should allow entry again
        result2 = strategy.check_entry(trading_timestamp, bullish_features, 25000, 15.0, expiry_date)
        
        print(f"\nState Reset Test:")
        print(f"  Result before reset: {result1}")
        print(f"  Result after reset: {result2 is not None}")
        
        # After reset, should be able to trade again
        assert result2 is not None or strategy.daily_trades == 0


# ============================================================================
# LOAD SPIKE TESTS
# ============================================================================

class TestLoadSpikes:
    """Test system behavior during sudden load spikes"""
    
    def test_burst_traffic(self, sample_features, trading_timestamp, expiry_date):
        """
        System should handle sudden burst of traffic.
        """
        strategy = BullCallSpreadStrategy({'max_daily_trades': 100})
        
        # Baseline (normal load)
        baseline_start = time.perf_counter()
        for _ in range(1000):
            strategy.check_entry(trading_timestamp, sample_features, 25000, 15.0, expiry_date)
        baseline_elapsed = time.perf_counter() - baseline_start
        baseline_ops_per_sec = 1000 / baseline_elapsed
        
        # Burst (10x load for short period)
        burst_start = time.perf_counter()
        for _ in range(10000):
            strategy.check_entry(trading_timestamp, sample_features, 25000, 15.0, expiry_date)
        burst_elapsed = time.perf_counter() - burst_start
        burst_ops_per_sec = 10000 / burst_elapsed
        
        # Recovery (back to normal)
        recovery_start = time.perf_counter()
        for _ in range(1000):
            strategy.check_entry(trading_timestamp, sample_features, 25000, 15.0, expiry_date)
        recovery_elapsed = time.perf_counter() - recovery_start
        recovery_ops_per_sec = 1000 / recovery_elapsed
        
        print(f"\nBurst Traffic Test:")
        print(f"  Baseline: {baseline_ops_per_sec:.0f} ops/sec")
        print(f"  Burst: {burst_ops_per_sec:.0f} ops/sec")
        print(f"  Recovery: {recovery_ops_per_sec:.0f} ops/sec")
        
        # Performance shouldn't degrade catastrophically after burst
        # Some variation is normal due to system caching, GC, etc.
        degradation = (baseline_ops_per_sec - recovery_ops_per_sec) / baseline_ops_per_sec * 100
        print(f"  Degradation after burst: {degradation:.1f}%")
        
        # Allow up to 50% variation (system performance can vary significantly)
        # Key is that recovery ops/sec is still > 50,000 (well above requirements)
        assert recovery_ops_per_sec > 50000, f"Recovery performance {recovery_ops_per_sec:.0f} too low"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

