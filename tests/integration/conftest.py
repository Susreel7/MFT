"""
MFT Integration Tests - Pytest Configuration & Fixtures
"""

import os
import sys
import time
import pytest
import requests
from typing import Dict, Any, Generator

# Service endpoints
SERVICES = {
    'market_data_gateway': 'http://localhost:8001',
    'orderbook': 'http://localhost:8002',
    'feature_engine': 'http://localhost:8003',
    'prediction_engine': 'http://localhost:8004',
    'strategy_engine': 'http://localhost:8015',
    'simulator': 'http://localhost:8006',
    'risk_engine': 'http://localhost:8007',
    'oms': 'http://localhost:8008',
    'position_sizing': 'http://localhost:8009',
    'broker_adapter': 'http://localhost:8010',
    'monitoring': 'http://localhost:8011',
    'external_data': 'http://localhost:8012',
    'backtest': 'http://localhost:8013',
    'ml_engine': 'http://localhost:8014',
    'prometheus': 'http://localhost:9090',
    'grafana': 'http://localhost:3001',
}

REDIS_HOST = os.getenv('REDIS_HOST', 'localhost')
REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))
REDIS_PASSWORD = os.getenv('REDIS_PASSWORD', 'change_this_redis_password')
TIMESCALE_HOST = os.getenv('TIMESCALE_HOST', 'localhost')
TIMESCALE_PORT = int(os.getenv('TIMESCALE_PORT', 5434))


def check_service_health(url: str, timeout: float = 5.0) -> bool:
    """Check if a service is healthy."""
    try:
        response = requests.get(f"{url}/health", timeout=timeout)
        return response.status_code == 200
    except Exception:
        return False


@pytest.fixture(scope="session")
def services() -> Dict[str, str]:
    """Provide service endpoints."""
    return SERVICES


@pytest.fixture(scope="session")
def wait_for_services():
    """Wait for all critical services to be healthy."""
    critical_services = [
        'market_data_gateway', 'orderbook', 'feature_engine',
        'risk_engine', 'oms', 'broker_adapter'
    ]
    
    max_wait = 60
    start = time.time()
    
    for service in critical_services:
        url = SERVICES.get(service)
        if not url:
            continue
            
        while time.time() - start < max_wait:
            if check_service_health(url):
                break
            time.sleep(1)
        else:
            pytest.fail(f"Service {service} did not become healthy within {max_wait}s")
    
    return True


@pytest.fixture
def api_client():
    """Create a requests session with common settings."""
    session = requests.Session()
    session.headers.update({
        'Content-Type': 'application/json',
        'Accept': 'application/json'
    })
    yield session
    session.close()


@pytest.fixture
def redis_client():
    """Create Redis client for testing."""
    try:
        import redis
        client = redis.Redis(
            host=REDIS_HOST,
            port=REDIS_PORT,
            password=REDIS_PASSWORD if REDIS_PASSWORD else None,
            decode_responses=True,
            socket_timeout=5
        )
        client.ping()
        yield client
        client.close()
    except Exception as e:
        pytest.skip(f"Redis not available: {e}")


@pytest.fixture
def timescale_client():
    """Create TimescaleDB connection for testing."""
    try:
        import psycopg2
        conn = psycopg2.connect(
            host=TIMESCALE_HOST,
            port=TIMESCALE_PORT,
            database='mft_timeseries',
            user='mft_admin',
            password='change_this_timescale_password',
            connect_timeout=5
        )
        yield conn
        conn.close()
    except Exception as e:
        pytest.skip(f"TimescaleDB not available: {e}")


class TestMetrics:
    """Collect test metrics for reporting."""
    
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.skipped = 0
        self.latencies = []
    
    def record_latency(self, latency_ms: float):
        self.latencies.append(latency_ms)
    
    @property
    def avg_latency(self) -> float:
        return sum(self.latencies) / len(self.latencies) if self.latencies else 0


@pytest.fixture(scope="session")
def test_metrics():
    """Provide test metrics collector."""
    return TestMetrics()

