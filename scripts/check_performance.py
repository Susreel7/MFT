#!/usr/bin/env python3
"""
MFT Trading System - Performance Regression Check
===================================================

Analyze benchmark results and detect performance regressions.
Used in CI/CD pipeline after running pytest-benchmark.

Usage:
    python scripts/check_performance.py benchmark.json
    python scripts/check_performance.py benchmark.json --threshold 20
    python scripts/check_performance.py benchmark.json --baseline baseline.json
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional


# ============================================================================
# PERFORMANCE THRESHOLDS (Microseconds)
# ============================================================================

# Maximum acceptable latencies in microseconds
LATENCY_THRESHOLDS = {
    # Strategy operations
    'strategy_entry_check': 500,        # 500us max for entry check
    'strategy_exit_check': 500,         # 500us max for exit check
    
    # Feature calculations
    'feature_calculation': 1000,        # 1ms max for feature calc
    'momentum_calculation': 100,        # 100us for momentum
    'vwap_calculation': 200,            # 200us for VWAP
    
    # ML inference
    'regime_prediction': 5000,          # 5ms max for regime prediction
    'direction_prediction': 5000,       # 5ms max for direction prediction
    
    # End-to-end
    'tick_to_signal': 5000,             # 5ms max tick-to-signal
    
    # Default for unknown benchmarks
    '_default': 10000,                  # 10ms default
}

# Maximum acceptable regression percentage
DEFAULT_REGRESSION_THRESHOLD = 20  # 20% slower is a regression


# ============================================================================
# ANALYSIS FUNCTIONS
# ============================================================================

def load_benchmark_results(filepath: str) -> Dict:
    """Load benchmark results from JSON file."""
    path = Path(filepath)
    
    if not path.exists():
        print(f"Error: Benchmark file not found: {filepath}")
        sys.exit(1)
    
    with open(path, 'r') as f:
        return json.load(f)


def get_threshold_for_benchmark(name: str) -> float:
    """Get latency threshold for a benchmark name."""
    # Try exact match first
    if name in LATENCY_THRESHOLDS:
        return LATENCY_THRESHOLDS[name]
    
    # Try partial match
    name_lower = name.lower()
    for key, threshold in LATENCY_THRESHOLDS.items():
        if key in name_lower:
            return threshold
    
    return LATENCY_THRESHOLDS['_default']


def check_absolute_performance(benchmarks: List[Dict]) -> List[Dict]:
    """
    Check if benchmarks meet absolute latency requirements.
    
    Returns list of violations.
    """
    violations = []
    
    for benchmark in benchmarks:
        name = benchmark.get('name', 'unknown')
        stats = benchmark.get('stats', {})
        
        # Get mean latency in microseconds
        mean_sec = stats.get('mean', 0)
        mean_us = mean_sec * 1_000_000
        
        # Get p99 latency
        p99_sec = stats.get('max', mean_sec)  # Using max as approximation
        p99_us = p99_sec * 1_000_000
        
        threshold_us = get_threshold_for_benchmark(name)
        
        if mean_us > threshold_us:
            violations.append({
                'name': name,
                'type': 'absolute',
                'metric': 'mean',
                'value_us': mean_us,
                'threshold_us': threshold_us,
                'exceeded_by': f"{(mean_us / threshold_us - 1) * 100:.1f}%"
            })
        
        if p99_us > threshold_us * 2:  # P99 can be 2x threshold
            violations.append({
                'name': name,
                'type': 'absolute',
                'metric': 'p99',
                'value_us': p99_us,
                'threshold_us': threshold_us * 2,
                'exceeded_by': f"{(p99_us / (threshold_us * 2) - 1) * 100:.1f}%"
            })
    
    return violations


def check_regression(
    current: List[Dict],
    baseline: List[Dict],
    threshold_pct: float
) -> List[Dict]:
    """
    Check for performance regressions compared to baseline.
    
    Returns list of regressions.
    """
    regressions = []
    
    # Build baseline lookup
    baseline_lookup = {b['name']: b for b in baseline}
    
    for benchmark in current:
        name = benchmark.get('name', 'unknown')
        
        if name not in baseline_lookup:
            continue  # New benchmark, can't compare
        
        current_mean = benchmark.get('stats', {}).get('mean', 0)
        baseline_mean = baseline_lookup[name].get('stats', {}).get('mean', 0)
        
        if baseline_mean == 0:
            continue
        
        regression_pct = (current_mean - baseline_mean) / baseline_mean * 100
        
        if regression_pct > threshold_pct:
            regressions.append({
                'name': name,
                'type': 'regression',
                'current_us': current_mean * 1_000_000,
                'baseline_us': baseline_mean * 1_000_000,
                'regression_pct': regression_pct
            })
    
    return regressions


def print_report(
    benchmarks: List[Dict],
    violations: List[Dict],
    regressions: List[Dict]
):
    """Print performance analysis report."""
    print("=" * 70)
    print("MFT Performance Analysis Report")
    print("=" * 70)
    
    # Summary of all benchmarks
    print(f"\nAnalyzed {len(benchmarks)} benchmarks\n")
    
    print("BENCHMARK RESULTS:")
    print("-" * 70)
    for benchmark in benchmarks:
        name = benchmark.get('name', 'unknown')
        stats = benchmark.get('stats', {})
        mean_us = stats.get('mean', 0) * 1_000_000
        std_us = stats.get('stddev', 0) * 1_000_000
        threshold = get_threshold_for_benchmark(name)
        status = "PASS" if mean_us <= threshold else "FAIL"
        print(f"  {name[:40]:<40} {mean_us:>10.2f}us (+/- {std_us:.2f}us) [{status}]")
    
    # Violations
    if violations:
        print(f"\nABSOLUTE PERFORMANCE VIOLATIONS ({len(violations)}):")
        print("-" * 70)
        for v in violations:
            print(f"  [X] {v['name']}")
            print(f"      {v['metric']}: {v['value_us']:.2f}us (threshold: {v['threshold_us']:.2f}us)")
            print(f"      Exceeded by: {v['exceeded_by']}")
    else:
        print("\nNo absolute performance violations.")
    
    # Regressions
    if regressions:
        print(f"\nPERFORMANCE REGRESSIONS ({len(regressions)}):")
        print("-" * 70)
        for r in regressions:
            print(f"  [X] {r['name']}")
            print(f"      Current: {r['current_us']:.2f}us, Baseline: {r['baseline_us']:.2f}us")
            print(f"      Regression: {r['regression_pct']:.1f}%")
    elif len(benchmarks) > 0:
        print("\nNo performance regressions detected.")
    
    print("\n" + "=" * 70)


# ============================================================================
# MAIN
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='Check performance benchmark results for regressions',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    parser.add_argument(
        'benchmark_file',
        help='Path to benchmark JSON file'
    )
    parser.add_argument(
        '--baseline',
        type=str,
        help='Path to baseline benchmark JSON for regression detection'
    )
    parser.add_argument(
        '--threshold',
        type=float,
        default=DEFAULT_REGRESSION_THRESHOLD,
        help=f'Regression threshold percentage (default: {DEFAULT_REGRESSION_THRESHOLD}%%)'
    )
    parser.add_argument(
        '--fail-on-regression',
        action='store_true',
        default=True,
        help='Exit with error code on regression (default: True)'
    )
    parser.add_argument(
        '--fail-on-violation',
        action='store_true',
        default=True,
        help='Exit with error code on absolute threshold violation (default: True)'
    )
    
    args = parser.parse_args()
    
    # Load benchmark results
    results = load_benchmark_results(args.benchmark_file)
    benchmarks = results.get('benchmarks', [])
    
    if not benchmarks:
        print("Warning: No benchmarks found in file")
        sys.exit(0)
    
    # Check absolute performance
    violations = check_absolute_performance(benchmarks)
    
    # Check regressions if baseline provided
    regressions = []
    if args.baseline:
        baseline_results = load_benchmark_results(args.baseline)
        baseline_benchmarks = baseline_results.get('benchmarks', [])
        regressions = check_regression(benchmarks, baseline_benchmarks, args.threshold)
    
    # Print report
    print_report(benchmarks, violations, regressions)
    
    # Determine exit code
    exit_code = 0
    
    if violations and args.fail_on_violation:
        print(f"\nFAILED: {len(violations)} performance violation(s)")
        exit_code = 1
    
    if regressions and args.fail_on_regression:
        print(f"\nFAILED: {len(regressions)} performance regression(s)")
        exit_code = 1
    
    if exit_code == 0:
        print("\nPASSED: All performance checks OK")
    
    sys.exit(exit_code)


if __name__ == "__main__":
    main()

