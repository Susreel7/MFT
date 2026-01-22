#!/usr/bin/env python3
"""
MFT Trading System - Integration Test Runner
=============================================

Runs all integration tests against the running MFT services.

Usage:
    python run_integration_tests.py [options]
    
Options:
    --quick         Run only health check tests
    --verbose       Show detailed output
    --html          Generate HTML report
    --parallel      Run tests in parallel
    --filter        Filter tests by keyword
"""

import os
import sys
import time
import argparse
import subprocess
from datetime import datetime
from pathlib import Path


# Test categories
TEST_CATEGORIES = {
    'market_data': 'test_market_data_flow.py',
    'signal_order': 'test_signal_to_order.py',
    'risk': 'test_risk_validation.py',
    'killswitch': 'test_killswitch.py',
    'failover': 'test_failover.py',
}

# Service health checks
SERVICES = {
    'market_data_gateway': 'http://localhost:8001/health',
    'orderbook': 'http://localhost:8002/health',
    'feature_engine': 'http://localhost:8003/health',
    'prediction_engine': 'http://localhost:8004/health',
    'strategy_engine': 'http://localhost:8015/health',
    'simulator': 'http://localhost:8006/health',
    'risk_engine': 'http://localhost:8007/health',
    'oms': 'http://localhost:8008/health',
    'position_sizing': 'http://localhost:8009/health',
    'broker_adapter': 'http://localhost:8010/health',
    'monitoring': 'http://localhost:8011/health',
    'external_data': 'http://localhost:8012/health',
    'backtest': 'http://localhost:8013/health',
    'ml_engine': 'http://localhost:8014/health',
    'prometheus': 'http://localhost:9090/-/healthy',
    'grafana': 'http://localhost:3001/api/health',
}


def check_service_health(url: str, timeout: float = 5.0) -> bool:
    """Check if a service is healthy."""
    try:
        import requests
        response = requests.get(url, timeout=timeout)
        return response.status_code == 200
    except Exception:
        return False


def wait_for_services(max_wait: int = 60) -> dict:
    """Wait for services to become healthy."""
    print("\n[*] Checking service health...")
    
    results = {}
    start_time = time.time()
    
    while time.time() - start_time < max_wait:
        all_healthy = True
        for name, url in SERVICES.items():
            if name not in results or not results[name]:
                healthy = check_service_health(url)
                results[name] = healthy
                if not healthy:
                    all_healthy = False
        
        healthy_count = sum(1 for v in results.values() if v)
        print(f"  [+] {healthy_count}/{len(SERVICES)} services healthy", end='\r')
        
        if healthy_count >= len(SERVICES) * 0.8:  # 80% threshold
            break
        
        time.sleep(2)
    
    print()
    return results


def print_service_status(results: dict):
    """Print service health status."""
    print("\n[STATUS] Service Health:")
    print("-" * 50)
    
    healthy = []
    unhealthy = []
    
    for name, status in sorted(results.items()):
        if status:
            healthy.append(name)
        else:
            unhealthy.append(name)
    
    for name in healthy:
        print(f"  [OK] {name}")
    
    for name in unhealthy:
        print(f"  [FAIL] {name}")
    
    print("-" * 50)
    print(f"  Total: {len(healthy)}/{len(results)} healthy")
    print()


def run_pytest(args: list, verbose: bool = False) -> int:
    """Run pytest with given arguments."""
    cmd = [sys.executable, '-m', 'pytest'] + args
    
    if verbose:
        print(f"\n[RUN] Command: {' '.join(cmd)}\n")
    
    try:
        result = subprocess.run(cmd, cwd=str(Path(__file__).parent))
        return result.returncode
    except Exception as e:
        print(f"Error running tests: {e}")
        return 1


def main():
    parser = argparse.ArgumentParser(description='MFT Integration Test Runner')
    parser.add_argument('--quick', action='store_true', help='Run only quick health tests')
    parser.add_argument('--verbose', '-v', action='store_true', help='Verbose output')
    parser.add_argument('--html', action='store_true', help='Generate HTML report')
    parser.add_argument('--parallel', '-p', action='store_true', help='Run tests in parallel')
    parser.add_argument('--filter', '-k', type=str, help='Filter tests by keyword')
    parser.add_argument('--category', '-c', type=str, choices=list(TEST_CATEGORIES.keys()),
                        help='Run specific test category')
    parser.add_argument('--skip-health', action='store_true', help='Skip health check')
    parser.add_argument('--timeout', type=int, default=30, help='Test timeout in seconds')
    
    args = parser.parse_args()
    
    print("=" * 60)
    print("  MFT Trading System - Integration Tests")
    print("=" * 60)
    print(f"  Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)
    
    # Check service health
    if not args.skip_health:
        results = wait_for_services()
        print_service_status(results)
        
        healthy_count = sum(1 for v in results.values() if v)
        if healthy_count < len(SERVICES) * 0.5:  # Less than 50%
            print("[ERROR] Too many services unhealthy. Aborting tests.")
            return 1
    
    # Build pytest arguments
    pytest_args = [
        'integration/',
        f'--timeout={args.timeout}',
        '-v' if args.verbose else '-q',
    ]
    
    if args.html:
        report_file = f"reports/integration_test_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
        os.makedirs('reports', exist_ok=True)
        pytest_args.extend(['--html', report_file, '--self-contained-html'])
    
    if args.parallel:
        pytest_args.extend(['-n', 'auto'])
    
    if args.filter:
        pytest_args.extend(['-k', args.filter])
    
    if args.quick:
        pytest_args.extend(['-k', 'health'])
    
    if args.category:
        test_file = TEST_CATEGORIES.get(args.category)
        pytest_args = [f'integration/{test_file}'] + pytest_args[1:]
    
    # Run tests
    print("\n[TEST] Running Integration Tests...")
    print("-" * 60)
    
    start_time = time.time()
    exit_code = run_pytest(pytest_args, args.verbose)
    elapsed = time.time() - start_time
    
    print("-" * 60)
    print(f"\n[TIME] Tests completed in {elapsed:.2f} seconds")
    
    if exit_code == 0:
        print("[PASS] All tests passed!")
    else:
        print(f"[FAIL] Some tests failed (exit code: {exit_code})")
    
    if args.html:
        print(f"\n[REPORT] HTML report: {report_file}")
    
    return exit_code


if __name__ == '__main__':
    sys.exit(main())

