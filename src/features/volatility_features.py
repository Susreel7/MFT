"""
MFT Trading System - Volatility Features (Python Implementation)
=================================================================

High-performance volatility feature calculations.
Mirrors the C++ implementation for testing and Python service integration.

Performance Requirements:
- All calculations must complete in <1ms
- Optimized with NumPy/Numba where possible

Features:
- Implied Volatility (Newton-Raphson)
- IV Percentile (20-day rolling)
- IV Rank (252-day range)
- IV Skew (25-delta put vs call)
- Realized vs Implied Spread
"""

import math
import time
import numpy as np
from dataclasses import dataclass
from typing import Optional, List, Tuple
from collections import deque
from enum import Enum
from scipy import stats

# Try to import numba for JIT compilation
try:
    from numba import jit, float64
    NUMBA_AVAILABLE = True
except ImportError:
    NUMBA_AVAILABLE = False
    def jit(*args, **kwargs):
        def decorator(func):
            return func
        return decorator


# =============================================================================
# CONSTANTS
# =============================================================================

PI = 3.14159265358979323846
SQRT_2PI = 2.5066282746310002
INV_SQRT_2PI = 0.3989422804014327

MAX_NEWTON_ITERATIONS = 50
IV_TOLERANCE = 1e-8
MIN_IV = 0.001   # 0.1%
MAX_IV = 5.0     # 500%

IV_PERCENTILE_WINDOW = 20
IV_RANK_WINDOW = 252
REALIZED_VOL_WINDOW = 20


# =============================================================================
# ENUMS
# =============================================================================

class OptionType(Enum):
    CALL = 0
    PUT = 1


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class IVResult:
    """Implied Volatility calculation result"""
    iv: float = 0.0
    iterations: int = 0
    converged: bool = False
    error: float = 0.0
    calc_time_ns: int = 0


@dataclass
class IVSkewResult:
    """IV Skew calculation result"""
    skew: float = 0.0
    put_iv: float = 0.0
    call_iv: float = 0.0
    atm_iv: float = 0.0
    valid: bool = False


@dataclass
class VolatilityFeatures:
    """Complete volatility features for an instrument"""
    implied_vol: float = 0.0
    realized_vol: float = 0.0
    iv_rv_spread: float = 0.0
    iv_percentile: float = -1.0
    iv_rank: float = -1.0
    iv_min_252d: float = 0.0
    iv_max_252d: float = 0.0
    iv_skew: float = 0.0
    put_25d_iv: float = 0.0
    call_25d_iv: float = 0.0
    timestamp_ns: int = 0
    is_valid: bool = False


# =============================================================================
# MATH UTILITIES (JIT-compiled for performance)
# =============================================================================

@jit(nopython=True, cache=True)
def norm_cdf(x: float) -> float:
    """
    Fast approximation of standard normal CDF.
    Uses Abramowitz and Stegun approximation (accuracy ~1e-7)
    """
    a1 = 0.254829592
    a2 = -0.284496736
    a3 = 1.421413741
    a4 = -1.453152027
    a5 = 1.061405429
    p = 0.3275911
    
    sign = 1
    if x < 0:
        sign = -1
        x = -x
    
    t = 1.0 / (1.0 + p * x)
    t2 = t * t
    t3 = t2 * t
    t4 = t3 * t
    t5 = t4 * t
    
    y = 1.0 - INV_SQRT_2PI * math.exp(-0.5 * x * x) * (
        a1 * t + a2 * t2 + a3 * t3 + a4 * t4 + a5 * t5
    )
    
    return 0.5 * (1.0 + sign * y)


@jit(nopython=True, cache=True)
def norm_pdf(x: float) -> float:
    """Standard normal PDF"""
    return INV_SQRT_2PI * math.exp(-0.5 * x * x)


@jit(nopython=True, cache=True)
def norm_inv(p: float) -> float:
    """Fast inverse normal CDF (Beasley-Springer-Moro algorithm)"""
    if p <= 0.0:
        return -10.0
    if p >= 1.0:
        return 10.0
    
    a0 = 2.50662823884
    a1 = -18.61500062529
    a2 = 41.39119773534
    a3 = -25.44106049637
    
    b1 = -8.47351093090
    b2 = 23.08336743743
    b3 = -21.06224101826
    b4 = 3.13082909833
    
    c0 = 0.3374754822726147
    c1 = 0.9761690190917186
    c2 = 0.1607979714918209
    c3 = 0.0276438810333863
    c4 = 0.0038405729373609
    c5 = 0.0003951896511919
    c6 = 0.0000321767881768
    c7 = 0.0000002888167364
    c8 = 0.0000003960315187
    
    x = p - 0.5
    
    if abs(x) < 0.42:
        r = x * x
        return x * (((a3 * r + a2) * r + a1) * r + a0) / (
            (((b4 * r + b3) * r + b2) * r + b1) * r + 1.0
        )
    
    r = p if x <= 0 else 1.0 - p
    r = math.log(-math.log(r))
    
    result = c0 + r * (c1 + r * (c2 + r * (c3 + r * (c4 + r * (c5 + r * (c6 + r * (c7 + r * c8)))))))
    
    return result if x > 0 else -result


# =============================================================================
# BLACK-SCHOLES CALCULATIONS
# =============================================================================

@jit(nopython=True, cache=True)
def calc_d1_d2(S: float, K: float, T: float, r: float, sigma: float) -> Tuple[float, float, float]:
    """Calculate d1 and d2 for Black-Scholes"""
    sqrt_t = math.sqrt(T)
    sigma_sqrt_t = sigma * sqrt_t
    
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / sigma_sqrt_t
    d2 = d1 - sigma_sqrt_t
    
    return d1, d2, sqrt_t


@jit(nopython=True, cache=True)
def black_scholes_price(S: float, K: float, T: float, r: float, sigma: float, 
                        is_call: bool) -> float:
    """
    Black-Scholes option price
    
    Args:
        S: Spot price
        K: Strike price
        T: Time to expiry (years)
        r: Risk-free rate
        sigma: Volatility
        is_call: True for call, False for put
    
    Returns:
        Option price
    """
    if T <= 0.0:
        if is_call:
            return max(0.0, S - K)
        else:
            return max(0.0, K - S)
    
    d1, d2, _ = calc_d1_d2(S, K, T, r, sigma)
    discount = math.exp(-r * T)
    
    if is_call:
        return S * norm_cdf(d1) - K * discount * norm_cdf(d2)
    else:
        return K * discount * norm_cdf(-d2) - S * norm_cdf(-d1)


@jit(nopython=True, cache=True)
def black_scholes_vega(S: float, K: float, T: float, r: float, sigma: float) -> float:
    """Vega - sensitivity to volatility"""
    if T <= 0.0:
        return 0.0
    
    d1, _, sqrt_t = calc_d1_d2(S, K, T, r, sigma)
    return S * sqrt_t * norm_pdf(d1)


@jit(nopython=True, cache=True)
def black_scholes_delta(S: float, K: float, T: float, r: float, sigma: float,
                        is_call: bool) -> float:
    """Delta - sensitivity to spot price"""
    if T <= 0.0:
        if is_call:
            return 1.0 if S > K else 0.0
        else:
            return -1.0 if S < K else 0.0
    
    d1, _, _ = calc_d1_d2(S, K, T, r, sigma)
    
    if is_call:
        return norm_cdf(d1)
    else:
        return norm_cdf(d1) - 1.0


# =============================================================================
# IMPLIED VOLATILITY CALCULATOR
# =============================================================================

class ImpliedVolatilityCalculator:
    """High-performance Implied Volatility Calculator using Newton-Raphson"""
    
    def calculate(self, option_price: float, S: float, K: float, 
                  T: float, r: float, option_type: OptionType) -> IVResult:
        """
        Calculate implied volatility
        
        Args:
            option_price: Market price of the option
            S: Spot price
            K: Strike price
            T: Time to expiry (years)
            r: Risk-free rate
            option_type: CALL or PUT
        
        Returns:
            IVResult with IV and convergence info
        """
        start = time.perf_counter_ns()
        result = IVResult()
        is_call = option_type == OptionType.CALL
        
        # Edge cases
        if T <= 0.0:
            intrinsic = max(0.0, S - K) if is_call else max(0.0, K - S)
            if abs(option_price - intrinsic) < IV_TOLERANCE:
                result.iv = 0.0
                result.converged = True
            result.calc_time_ns = time.perf_counter_ns() - start
            return result
        
        if option_price <= 0.0 or S <= 0.0 or K <= 0.0:
            result.calc_time_ns = time.perf_counter_ns() - start
            return result
        
        # Arbitrage bounds check
        discount = math.exp(-r * T)
        if is_call:
            lower_bound = max(0.0, S - K * discount)
            upper_bound = S
        else:
            lower_bound = max(0.0, K * discount - S)
            upper_bound = K * discount
        
        if option_price < lower_bound - IV_TOLERANCE or option_price > upper_bound + IV_TOLERANCE:
            result.calc_time_ns = time.perf_counter_ns() - start
            return result
        
        # Initial guess
        sigma = self._initial_guess(option_price, S, K, T)
        
        # Newton-Raphson iteration
        for i in range(MAX_NEWTON_ITERATIONS):
            price = black_scholes_price(S, K, T, r, sigma, is_call)
            vega = black_scholes_vega(S, K, T, r, sigma)
            
            diff = price - option_price
            result.error = abs(diff)
            
            if result.error < IV_TOLERANCE:
                result.iv = sigma
                result.iterations = i + 1
                result.converged = True
                break
            
            if vega < 1e-10:
                # Bisection for low vega
                sigma = self._bisection_step(option_price, S, K, T, r, sigma, is_call)
            else:
                step = diff / vega
                if abs(step) > 0.5 * sigma:
                    step = 0.5 * sigma * (1.0 if step > 0 else -1.0)
                sigma -= step
            
            sigma = max(MIN_IV, min(MAX_IV, sigma))
            result.iterations = i + 1
        
        if not result.converged and result.error < 1e-4:
            result.iv = sigma
            result.converged = True
        
        result.calc_time_ns = time.perf_counter_ns() - start
        return result
    
    def _initial_guess(self, price: float, S: float, K: float, T: float) -> float:
        """Brenner-Subrahmanyam initial guess"""
        atm_approx = price * math.sqrt(2.0 * PI / T) / S
        
        moneyness = S / K
        if moneyness > 1.1 or moneyness < 0.9:
            atm_approx = max(atm_approx, 0.4)
        
        return max(MIN_IV, min(MAX_IV, atm_approx))
    
    def _bisection_step(self, target_price: float, S: float, K: float, 
                        T: float, r: float, sigma: float, is_call: bool) -> float:
        """Bisection step for low vega situations"""
        low = MIN_IV
        high = MAX_IV
        
        price_at_sigma = black_scholes_price(S, K, T, r, sigma, is_call)
        
        if price_at_sigma > target_price:
            high = sigma
        else:
            low = sigma
        
        return (low + high) / 2.0


# =============================================================================
# IV PERCENTILE CALCULATOR
# =============================================================================

class IVPercentileCalculator:
    """Rolling IV Percentile Calculator (20-day window)"""
    
    def __init__(self):
        self._iv_history: deque = deque(maxlen=IV_PERCENTILE_WINDOW)
    
    def add_observation(self, iv: float) -> None:
        """Add new IV observation"""
        self._iv_history.append(iv)
    
    def calculate_percentile(self, current_iv: float) -> float:
        """
        Calculate percentile of current IV
        
        Returns:
            Percentile (0-100) or -1 if insufficient data
        """
        if len(self._iv_history) < IV_PERCENTILE_WINDOW:
            return -1.0
        
        count_below = sum(1 for iv in self._iv_history if iv < current_iv)
        return (count_below / len(self._iv_history)) * 100.0
    
    @property
    def size(self) -> int:
        return len(self._iv_history)
    
    def clear(self) -> None:
        self._iv_history.clear()


# =============================================================================
# IV RANK CALCULATOR
# =============================================================================

class IVRankCalculator:
    """IV Rank Calculator (252-day range)"""
    
    def __init__(self):
        self._iv_history: deque = deque(maxlen=IV_RANK_WINDOW)
        self._min_iv: float = float('inf')
        self._max_iv: float = float('-inf')
    
    def add_observation(self, iv: float) -> None:
        """Add new IV observation"""
        self._iv_history.append(iv)
        self._update_minmax()
    
    def calculate_rank(self, current_iv: float) -> float:
        """
        Calculate IV Rank for current IV
        
        Returns:
            IV Rank (0-1) or -1 if insufficient data
        """
        if len(self._iv_history) < IV_RANK_WINDOW // 4:
            return -1.0
        
        range_iv = self._max_iv - self._min_iv
        if range_iv < 1e-10:
            return 0.5
        
        rank = (current_iv - self._min_iv) / range_iv
        return max(0.0, min(1.0, rank))
    
    def _update_minmax(self) -> None:
        if not self._iv_history:
            return
        self._min_iv = min(self._iv_history)
        self._max_iv = max(self._iv_history)
    
    @property
    def min_iv(self) -> float:
        return self._min_iv
    
    @property
    def max_iv(self) -> float:
        return self._max_iv
    
    @property
    def size(self) -> int:
        return len(self._iv_history)
    
    def clear(self) -> None:
        self._iv_history.clear()
        self._min_iv = float('inf')
        self._max_iv = float('-inf')


# =============================================================================
# REALIZED VOLATILITY CALCULATOR
# =============================================================================

class RealizedVolCalculator:
    """Realized vs Implied Volatility Spread Calculator"""
    
    def __init__(self):
        self._prices: deque = deque(maxlen=REALIZED_VOL_WINDOW + 1)
        self._returns: deque = deque(maxlen=REALIZED_VOL_WINDOW)
    
    def add_price(self, price: float) -> None:
        """Add new price observation"""
        if self._prices:
            log_return = math.log(price / self._prices[-1])
            self._returns.append(log_return)
        self._prices.append(price)
    
    def calculate_realized_vol(self) -> float:
        """
        Calculate realized volatility (annualized)
        
        Returns:
            Annualized realized volatility or -1 if insufficient data
        """
        if len(self._returns) < REALIZED_VOL_WINDOW // 2:
            return -1.0
        
        returns = np.array(self._returns)
        variance = np.var(returns, ddof=1)
        daily_vol = math.sqrt(variance)
        
        return daily_vol * math.sqrt(252.0)
    
    def calculate_iv_rv_spread(self, implied_vol: float) -> float:
        """Calculate IV vs RV spread"""
        rv = self.calculate_realized_vol()
        if rv < 0:
            return 0.0
        return implied_vol - rv
    
    @property
    def size(self) -> int:
        return len(self._returns)
    
    def clear(self) -> None:
        self._prices.clear()
        self._returns.clear()


# =============================================================================
# IV SKEW CALCULATOR
# =============================================================================

class IVSkewCalculator:
    """IV Skew Calculator - compares 25-delta put IV vs 25-delta call IV"""
    
    def calculate(self, put_25d_iv: float, call_25d_iv: float, 
                  atm_iv: float = 0.0) -> IVSkewResult:
        """Calculate 25-delta skew"""
        result = IVSkewResult()
        
        if put_25d_iv <= 0.0 or call_25d_iv <= 0.0:
            return result
        
        result.put_iv = put_25d_iv
        result.call_iv = call_25d_iv
        result.atm_iv = atm_iv
        result.skew = put_25d_iv - call_25d_iv
        result.valid = True
        
        return result
    
    def find_25_delta_strike(self, S: float, T: float, r: float, 
                              sigma: float, option_type: OptionType) -> float:
        """Find 25-delta strike given spot and IV"""
        target_d1 = norm_inv(0.25) if option_type == OptionType.CALL else norm_inv(0.75)
        
        sqrt_t = math.sqrt(T)
        log_moneyness = target_d1 * sigma * sqrt_t - (r + 0.5 * sigma * sigma) * T
        
        return S * math.exp(-log_moneyness)


# =============================================================================
# VOLATILITY FEATURE ENGINE
# =============================================================================

class VolatilityFeatureEngine:
    """High-performance Volatility Feature Engine for a single instrument"""
    
    def __init__(self, instrument_token: int):
        self._instrument_token = instrument_token
        self._iv_calc = ImpliedVolatilityCalculator()
        self._iv_percentile_calc = IVPercentileCalculator()
        self._iv_rank_calc = IVRankCalculator()
        self._skew_calc = IVSkewCalculator()
        self._rv_calc = RealizedVolCalculator()
        self._current_iv = 0.0
        self._current_skew = IVSkewResult()
    
    def update(self, spot_price: float, atm_option_price: float, atm_strike: float,
               time_to_expiry: float, risk_free_rate: float,
               put_25d_iv: float = 0.0, call_25d_iv: float = 0.0) -> None:
        """Update with new market data"""
        # Update realized vol with spot price
        self._rv_calc.add_price(spot_price)
        
        # Calculate IV
        iv_result = self._iv_calc.calculate(
            atm_option_price, spot_price, atm_strike,
            time_to_expiry, risk_free_rate, OptionType.CALL
        )
        
        if iv_result.converged:
            self._current_iv = iv_result.iv
            self._iv_percentile_calc.add_observation(self._current_iv)
            self._iv_rank_calc.add_observation(self._current_iv)
        
        # Update skew if provided
        if put_25d_iv > 0 and call_25d_iv > 0:
            skew_result = self._skew_calc.calculate(put_25d_iv, call_25d_iv, self._current_iv)
            if skew_result.valid:
                self._current_skew = skew_result
    
    def get_features(self) -> VolatilityFeatures:
        """Get all current volatility features"""
        features = VolatilityFeatures()
        
        features.implied_vol = self._current_iv
        features.realized_vol = self._rv_calc.calculate_realized_vol()
        features.iv_rv_spread = self._rv_calc.calculate_iv_rv_spread(self._current_iv)
        
        features.iv_percentile = self._iv_percentile_calc.calculate_percentile(self._current_iv)
        features.iv_rank = self._iv_rank_calc.calculate_rank(self._current_iv)
        features.iv_min_252d = self._iv_rank_calc.min_iv if self._iv_rank_calc.min_iv != float('inf') else 0.0
        features.iv_max_252d = self._iv_rank_calc.max_iv if self._iv_rank_calc.max_iv != float('-inf') else 0.0
        
        features.iv_skew = self._current_skew.skew
        features.put_25d_iv = self._current_skew.put_iv
        features.call_25d_iv = self._current_skew.call_iv
        
        features.timestamp_ns = time.time_ns()
        features.is_valid = self._current_iv > 0
        
        return features
    
    @property
    def instrument_token(self) -> int:
        return self._instrument_token


# =============================================================================
# BENCHMARK UTILITIES
# =============================================================================

def benchmark_iv_calculation(num_iterations: int = 10000) -> dict:
    """Benchmark IV calculation performance"""
    calc = ImpliedVolatilityCalculator()
    times = []
    successes = 0
    
    spots = [100.0, 150.0, 200.0, 250.0, 300.0]
    strikes = [90.0, 100.0, 110.0, 120.0]
    expiries = [0.1, 0.25, 0.5, 1.0]
    
    r = 0.05
    
    for i in range(num_iterations):
        S = spots[i % len(spots)]
        K = strikes[i % len(strikes)]
        T = expiries[i % len(expiries)]
        is_call = (i % 2 == 0)
        
        sigma = 0.2 + 0.1 * (i % 5)
        price = black_scholes_price(S, K, T, r, sigma, is_call)
        price *= (1.0 + 0.001 * ((i % 21) - 10))
        
        option_type = OptionType.CALL if is_call else OptionType.PUT
        result = calc.calculate(price, S, K, T, r, option_type)
        
        times.append(result.calc_time_ns)
        if result.converged:
            successes += 1
    
    times.sort()
    
    return {
        'num_iterations': num_iterations,
        'success_rate': successes / num_iterations,
        'avg_time_ns': sum(times) / len(times),
        'min_time_ns': times[0],
        'max_time_ns': times[-1],
        'p99_time_ns': times[int(num_iterations * 0.99)],
        'meets_1ms_requirement': times[int(num_iterations * 0.99)] < 1_000_000
    }


# =============================================================================
# TESTS
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("MFT Volatility Features - Performance Benchmark")
    print("=" * 60)
    
    # Run benchmark
    results = benchmark_iv_calculation(10000)
    
    print(f"\nIV Calculation Benchmark:")
    print(f"  Iterations:    {results['num_iterations']}")
    print(f"  Success Rate:  {results['success_rate'] * 100:.2f}%")
    print(f"  Avg Time:      {results['avg_time_ns'] / 1000:.2f} us")
    print(f"  Min Time:      {results['min_time_ns'] / 1000:.2f} us")
    print(f"  Max Time:      {results['max_time_ns'] / 1000:.2f} us")
    print(f"  P99 Time:      {results['p99_time_ns'] / 1000:.2f} us")
    print(f"  Meets <1ms:    {'YES' if results['meets_1ms_requirement'] else 'NO'}")
    
    # Test accuracy
    print("\nAccuracy Tests:")
    calc = ImpliedVolatilityCalculator()
    
    # Known values
    test_cases = [
        (100.0, 100.0, 1.0, 0.05, 0.20, True, 10.4506),
        (100.0, 100.0, 1.0, 0.05, 0.20, False, 5.5735),
        (100.0, 90.0, 1.0, 0.05, 0.20, True, 17.2787),
    ]
    
    for S, K, T, r, expected_sigma, is_call, price in test_cases:
        option_type = OptionType.CALL if is_call else OptionType.PUT
        result = calc.calculate(price, S, K, T, r, option_type)
        type_str = "Call" if is_call else "Put"
        status = "PASS" if result.converged and abs(result.iv - expected_sigma) < 0.001 else "FAIL"
        print(f"  {type_str} K={K}: Expected vol={expected_sigma:.2%}, Got vol={result.iv:.2%} {status}")
    
    print("\n" + "=" * 60)

