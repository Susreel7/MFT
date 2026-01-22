#!/usr/bin/env python3
"""
MFT Trading System - Smoke Test
================================

Quick smoke test to verify all services start correctly.
Run after docker-compose up to validate deployment.

Usage:
    python scripts/smoke_test.py
    
    # With custom timeout
    python scripts/smoke_test.py --timeout 30
    
    # Test specific services
    python scripts/smoke_test.py --services gateway,orderbook
"""

import argparse
import sys
import time
from typing import Dict, List, Tuple
from dataclasses import dataclass

try:
    import requests
except ImportError:
    print("Error: requests library not installed")
    print("Install with: pip install requests")
    sys.exit(1)


# ============================================================================
# SERVICE DEFINITIONS
# ============================================================================

@dataclass
class ServiceConfig:
    """Service configuration for health check"""
    name: str
    url: str
    expected_status: int = 200
    timeout: int = 10


# Default service endpoints
SERVICES: Dict[str, ServiceConfig] = {
    'gateway': ServiceConfig(
        name='Market Data Gateway',
        url='http://localhost:8001/health'
    ),
    'orderbook': ServiceConfig(
        name='Orderbook Manager',
        url='http://localhost:8002/health'
    ),
    'features': ServiceConfig(
        name='Feature Engine',
        url='http://localhost:8003/health'
    ),
    'prediction': ServiceConfig(
        name='Prediction Engine',
        url='http://localhost:8004/health'
    ),
    'strategy': ServiceConfig(
        name='Strategy Engine',
        url='http://localhost:8005/health'
    ),
    'simulator': ServiceConfig(
        name='Simulator Engine',
        url='http://localhost:8006/health'
    ),
    'risk': ServiceConfig(
        name='Risk Engine',
        url='http://localhost:8007/health'
    ),
    'oms': ServiceConfig(
        name='OMS Service',
        url='http://localhost:8008/health'
    ),
    'position': ServiceConfig(
        name='Position Sizing',
        url='http://localhost:8009/health'
    ),
    'broker': ServiceConfig(
        name='Broker Adapter',
        url='http://localhost:8010/health'
    ),
    'monitoring': ServiceConfig(
        name='Monitoring Service',
        url='http://localhost:8011/health'
    ),
    'external': ServiceConfig(
        name='External Data Client',
        url='http://localhost:8012/health'
    ),
    'backtest': ServiceConfig(
        name='Backtest Service',
        url='http://localhost:8013/health'
    ),
}


# ============================================================================
# HEALTH CHECK FUNCTIONS
# ============================================================================

def check_service_health(config: ServiceConfig, timeout: int = None) -> Tuple[bool, str]:
    """
    Check if a service is healthy.
    
    Args:
        config: Service configuration
        timeout: Request timeout in seconds
    
    Returns:
        Tuple of (is_healthy, message)
    """
    timeout = timeout or config.timeout
    
    try:
        response = requests.get(config.url, timeout=timeout)
        
        if response.status_code == config.expected_status:
            # Try to get additional info from response
            try:
                data = response.json()
                status = data.get('status', 'healthy')
                return True, f"OK (status: {status})"
            except:
                return True, "OK"
        else:
            return False, f"HTTP {response.status_code}"
            
    except requests.exceptions.ConnectionError:
        return False, "Connection refused"
    except requests.exceptions.Timeout:
        return False, f"Timeout ({timeout}s)"
    except Exception as e:
        return False, str(e)


def run_smoke_tests(
    services: List[str] = None,
    timeout: int = 10,
    retries: int = 3,
    retry_delay: int = 5
) -> Tuple[int, int]:
    """
    Run smoke tests for all or specified services.
    
    Args:
        services: List of service names to test (None = all)
        timeout: Request timeout per service
        retries: Number of retries for failed services
        retry_delay: Delay between retries in seconds
    
    Returns:
        Tuple of (passed_count, failed_count)
    """
    services_to_test = services or list(SERVICES.keys())
    
    passed = 0
    failed = 0
    failed_services = []
    
    print("=" * 60)
    print("MFT Trading System - Smoke Test")
    print("=" * 60)
    print(f"\nTesting {len(services_to_test)} services...\n")
    
    for service_key in services_to_test:
        if service_key not in SERVICES:
            print(f"[?] {service_key}: Unknown service, skipping")
            continue
        
        config = SERVICES[service_key]
        success = False
        message = ""
        
        # Try with retries
        for attempt in range(retries):
            is_healthy, msg = check_service_health(config, timeout)
            
            if is_healthy:
                success = True
                message = msg
                break
            else:
                message = msg
                if attempt < retries - 1:
                    print(f"[.] {config.name}: Retry {attempt + 1}/{retries} ({message})")
                    time.sleep(retry_delay)
        
        if success:
            print(f"[+] {config.name}: {message}")
            passed += 1
        else:
            print(f"[X] {config.name}: FAILED - {message}")
            failed += 1
            failed_services.append(config.name)
    
    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Passed: {passed}/{len(services_to_test)}")
    print(f"Failed: {failed}/{len(services_to_test)}")
    
    if failed_services:
        print(f"\nFailed services: {', '.join(failed_services)}")
    
    return passed, failed


def check_database_connectivity() -> bool:
    """Check if databases are accessible (optional)."""
    print("\nChecking database connectivity...")
    
    # Check Redis
    try:
        import redis
        r = redis.Redis(host='localhost', port=6379, socket_timeout=5)
        r.ping()
        print("[+] Redis: OK")
    except:
        print("[X] Redis: Not accessible")
        return False
    
    # Check PostgreSQL/TimescaleDB
    try:
        import psycopg2
        conn = psycopg2.connect(
            host='localhost',
            port=5434,
            user='mft_user',
            password='change_this_timescale_password',
            database='mft_timescale',
            connect_timeout=5
        )
        conn.close()
        print("[+] TimescaleDB: OK")
    except:
        print("[X] TimescaleDB: Not accessible (may be expected in CI)")
    
    return True


# ============================================================================
# MAIN
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='MFT Trading System Smoke Test',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python scripts/smoke_test.py
    python scripts/smoke_test.py --timeout 30
    python scripts/smoke_test.py --services gateway,strategy
    python scripts/smoke_test.py --retries 5 --retry-delay 10
        """
    )
    
    parser.add_argument(
        '--services',
        type=str,
        help='Comma-separated list of services to test (default: all)'
    )
    parser.add_argument(
        '--timeout',
        type=int,
        default=10,
        help='Request timeout in seconds (default: 10)'
    )
    parser.add_argument(
        '--retries',
        type=int,
        default=3,
        help='Number of retries for failed services (default: 3)'
    )
    parser.add_argument(
        '--retry-delay',
        type=int,
        default=5,
        help='Delay between retries in seconds (default: 5)'
    )
    parser.add_argument(
        '--check-db',
        action='store_true',
        help='Also check database connectivity'
    )
    parser.add_argument(
        '--list',
        action='store_true',
        help='List available services and exit'
    )
    
    args = parser.parse_args()
    
    # List services
    if args.list:
        print("Available services:")
        for key, config in SERVICES.items():
            print(f"  {key}: {config.name} ({config.url})")
        sys.exit(0)
    
    # Parse services
    services = None
    if args.services:
        services = [s.strip() for s in args.services.split(',')]
    
    # Run smoke tests
    passed, failed = run_smoke_tests(
        services=services,
        timeout=args.timeout,
        retries=args.retries,
        retry_delay=args.retry_delay
    )
    
    # Optional database check
    if args.check_db:
        check_database_connectivity()
    
    # Exit with appropriate code
    if failed > 0:
        print(f"\nSMOKE TEST FAILED: {failed} service(s) unhealthy")
        sys.exit(1)
    else:
        print("\nSMOKE TEST PASSED: All services healthy!")
        sys.exit(0)


if __name__ == "__main__":
    main()

