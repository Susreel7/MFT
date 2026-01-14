"""
MFT Trading System - Test Configuration
========================================
Shared fixtures and configuration for all Python tests.
"""

import os
import sys
import pytest
import asyncio
from typing import Dict, Any, Generator
from unittest.mock import MagicMock, AsyncMock

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)


# =============================================================================
# ENVIRONMENT CONFIGURATION
# =============================================================================

@pytest.fixture(scope="session")
def test_config() -> Dict[str, Any]:
    """Test configuration matching Docker compose settings."""
    return {
        # PostgreSQL
        "postgres": {
            "host": os.getenv("POSTGRES_HOST", "localhost"),
            "port": int(os.getenv("POSTGRES_PORT", "5432")),
            "database": os.getenv("POSTGRES_DB", "mft_trading"),
            "user": os.getenv("POSTGRES_USER", "mft_admin"),
            "password": os.getenv("POSTGRES_PASSWORD", "mft_secure_password"),
        },
        # Redis
        "redis": {
            "host": os.getenv("REDIS_HOST", "localhost"),
            "port": int(os.getenv("REDIS_PORT", "6379")),
            "password": os.getenv("REDIS_PASSWORD", "redis_secure_password"),
        },
        # TimescaleDB
        "timescale": {
            "host": os.getenv("TIMESCALE_HOST", "localhost"),
            "port": int(os.getenv("TIMESCALE_PORT", "5434")),
            "database": os.getenv("TIMESCALE_DB", "mft_timeseries"),
            "user": os.getenv("TIMESCALE_USER", "mft_admin"),
            "password": os.getenv("TIMESCALE_PASSWORD", "timescale_secure_password"),
        },
        # Services
        "gateway": {
            "host": os.getenv("GATEWAY_HOST", "localhost"),
            "port": int(os.getenv("GATEWAY_PORT", "8001")),
        },
        "orderbook": {
            "host": os.getenv("ORDERBOOK_HOST", "localhost"),
            "port": int(os.getenv("ORDERBOOK_PORT", "8002")),
        },
        # Kite API
        "kite": {
            "api_key": os.getenv("KITE_API_KEY", ""),
            "access_token": os.getenv("KITE_ACCESS_TOKEN", ""),
        },
        # Streams
        "streams": {
            "ticks": "mft:ticks",
            "depth": "mft:depth",
            "oi": "mft:oi",
        },
    }


# =============================================================================
# EVENT LOOP
# =============================================================================

@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


# =============================================================================
# MOCK FIXTURES
# =============================================================================

@pytest.fixture
def mock_redis():
    """Mock Redis client."""
    redis_mock = MagicMock()
    redis_mock.ping.return_value = True
    redis_mock.xadd.return_value = "1234567890-0"
    redis_mock.xlen.return_value = 100
    redis_mock.xread.return_value = []
    redis_mock.xreadgroup.return_value = []
    return redis_mock


@pytest.fixture
def mock_kite_client():
    """Mock Kite Connect client."""
    kite_mock = MagicMock()
    kite_mock.profile.return_value = {
        "user_id": "TEST123",
        "user_name": "Test User",
        "email": "test@example.com",
    }
    kite_mock.ltp.return_value = {
        "NSE:NIFTY 50": {"last_price": 25000.0},
        "NSE:NIFTY BANK": {"last_price": 52000.0},
    }
    kite_mock.quote.return_value = {
        "NSE:NIFTY 50": {
            "last_price": 25000.0,
            "ohlc": {"open": 24900, "high": 25100, "low": 24800, "close": 25000},
            "volume": 1000000,
        }
    }
    kite_mock.historical_data.return_value = [
        {"date": "2024-01-14 09:15:00", "open": 25000, "high": 25050, "low": 24950, "close": 25025, "volume": 10000},
        {"date": "2024-01-14 09:16:00", "open": 25025, "high": 25075, "low": 25000, "close": 25050, "volume": 12000},
    ]
    return kite_mock


@pytest.fixture
def mock_websocket():
    """Mock WebSocket connection."""
    ws_mock = AsyncMock()
    ws_mock.recv.return_value = b'\x00\x00\x00\x01\x00\x00\x00\x08'  # Sample tick
    ws_mock.send.return_value = None
    ws_mock.close.return_value = None
    return ws_mock


# =============================================================================
# SAMPLE DATA FIXTURES
# =============================================================================

@pytest.fixture
def sample_tick() -> Dict[str, Any]:
    """Sample tick data."""
    return {
        "instrument_token": 256265,
        "last_price": 25000.50,
        "last_traded_quantity": 100,
        "volume_traded": 5000000,
        "total_buy_quantity": 1000000,
        "total_sell_quantity": 900000,
        "change": 150.25,
        "ohlc": {
            "open": 24850.0,
            "high": 25100.0,
            "low": 24800.0,
            "close": 25000.50,
        },
        "oi": 1500000,
        "exchange_timestamp": "2024-01-14T10:30:00+0530",
    }


@pytest.fixture
def sample_depth() -> Dict[str, Any]:
    """Sample market depth data."""
    return {
        "instrument_token": 256265,
        "bids": [
            {"price": 25000.00, "quantity": 1000, "orders": 10},
            {"price": 24999.50, "quantity": 1500, "orders": 15},
            {"price": 24999.00, "quantity": 2000, "orders": 20},
            {"price": 24998.50, "quantity": 2500, "orders": 25},
            {"price": 24998.00, "quantity": 3000, "orders": 30},
        ],
        "asks": [
            {"price": 25000.50, "quantity": 1200, "orders": 12},
            {"price": 25001.00, "quantity": 1800, "orders": 18},
            {"price": 25001.50, "quantity": 2200, "orders": 22},
            {"price": 25002.00, "quantity": 2800, "orders": 28},
            {"price": 25002.50, "quantity": 3200, "orders": 32},
        ],
        "timestamp": "2024-01-14T10:30:00+0530",
    }


@pytest.fixture
def sample_candles() -> list:
    """Sample historical candle data."""
    return [
        {"date": "2024-01-14 09:15:00", "open": 25000, "high": 25050, "low": 24950, "close": 25025, "volume": 100000},
        {"date": "2024-01-14 09:16:00", "open": 25025, "high": 25075, "low": 25000, "close": 25050, "volume": 120000},
        {"date": "2024-01-14 09:17:00", "open": 25050, "high": 25100, "low": 25025, "close": 25075, "volume": 150000},
        {"date": "2024-01-14 09:18:00", "open": 25075, "high": 25125, "low": 25050, "close": 25100, "volume": 130000},
        {"date": "2024-01-14 09:19:00", "open": 25100, "high": 25150, "low": 25075, "close": 25125, "volume": 140000},
    ]


# =============================================================================
# INSTRUMENT FIXTURES
# =============================================================================

@pytest.fixture
def instruments() -> Dict[int, str]:
    """Map of instrument tokens to symbols."""
    return {
        256265: "NIFTY 50",
        260105: "NIFTY BANK",
        738561: "RELIANCE",
        341249: "HDFC BANK",
        2953217: "TCS",
    }


# =============================================================================
# CONNECTION HELPERS
# =============================================================================

@pytest.fixture
def redis_connection(test_config):
    """Real Redis connection for integration tests."""
    import redis
    try:
        r = redis.Redis(
            host=test_config["redis"]["host"],
            port=test_config["redis"]["port"],
            password=test_config["redis"]["password"],
            decode_responses=True,
        )
        r.ping()
        yield r
        r.close()
    except Exception as e:
        pytest.skip(f"Redis not available: {e}")


@pytest.fixture
def postgres_connection(test_config):
    """Real PostgreSQL connection for integration tests."""
    import psycopg2
    try:
        conn = psycopg2.connect(
            host=test_config["postgres"]["host"],
            port=test_config["postgres"]["port"],
            database=test_config["postgres"]["database"],
            user=test_config["postgres"]["user"],
            password=test_config["postgres"]["password"],
        )
        yield conn
        conn.close()
    except Exception as e:
        pytest.skip(f"PostgreSQL not available: {e}")


# =============================================================================
# MARKERS
# =============================================================================

def pytest_configure(config):
    """Register custom markers."""
    config.addinivalue_line("markers", "unit: Unit tests (no external dependencies)")
    config.addinivalue_line("markers", "integration: Integration tests (require Docker)")
    config.addinivalue_line("markers", "slow: Slow tests (load testing)")
    config.addinivalue_line("markers", "kite_api: Tests requiring Kite API access")

