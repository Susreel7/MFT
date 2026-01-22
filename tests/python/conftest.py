"""
MFT Trading System - Test Configuration & Fixtures
===================================================

Shared fixtures and configuration for all Python tests.
"""

import sys
import os

# Configure paths BEFORE any other imports
# This is critical for test discovery
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '../..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Add strategy engine path for strategy imports
STRATEGY_ENGINE_PATH = os.path.join(PROJECT_ROOT, 'docker/services/strategy-engine')
if STRATEGY_ENGINE_PATH not in sys.path:
    sys.path.insert(0, STRATEGY_ENGINE_PATH)

# Now import other modules
import pytest
from datetime import datetime, date, timedelta
from typing import Dict
import numpy as np

# Test configuration
@pytest.fixture(scope="session")
def test_config():
    """Test configuration for services"""
    return {
        "gateway": {"host": "localhost", "port": 8001},
        "orderbook": {"host": "localhost", "port": 8002},
        "features": {"host": "localhost", "port": 8003},
        "prediction": {"host": "localhost", "port": 8004},
        "strategy": {"host": "localhost", "port": 8010},
        "simulator": {"host": "localhost", "port": 8006},
        "ml": {"host": "localhost", "port": 8007},
        "redis": {"host": "localhost", "port": 6379, "password": "redis_secure_password"},
        "postgres": {
            "host": "localhost",
            "port": 5432,
            "database": "mft_db",
            "user": "mft_admin",
            "password": "change_this_timescale_password"
        },
        "timescale": {
            "host": "localhost",
            "port": 5434,
            "database": "mft_timeseries",
            "user": "mft_admin",
            "password": "change_this_timescale_password"
        }
    }


# ============================================================================
# DATABASE FIXTURES
# ============================================================================

@pytest.fixture(scope="module")
def postgres_connection(test_config):
    """PostgreSQL connection fixture"""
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


@pytest.fixture(scope="module")
def redis_connection(test_config):
    """Redis connection fixture"""
    import redis
    
    try:
        r = redis.Redis(
            host=test_config["redis"]["host"],
            port=test_config["redis"]["port"],
            password=test_config["redis"].get("password"),
            decode_responses=True
        )
        r.ping()
        yield r
        r.close()
    except Exception as e:
        pytest.skip(f"Redis not available: {e}")


@pytest.fixture(scope="module")
def timescale_connection(test_config):
    """TimescaleDB connection fixture"""
    import psycopg2
    
    try:
        conn = psycopg2.connect(
            host=test_config["timescale"]["host"],
            port=test_config["timescale"]["port"],
            database=test_config["timescale"]["database"],
            user=test_config["timescale"]["user"],
            password=test_config["timescale"]["password"],
        )
        yield conn
        conn.close()
    except Exception as e:
        pytest.skip(f"TimescaleDB not available: {e}")


# ============================================================================
# MARKET DATA FIXTURES
# ============================================================================

@pytest.fixture
def sample_timestamp():
    """Sample trading timestamp (10:30 AM IST)"""
    return datetime(2026, 1, 15, 10, 30, 0)


@pytest.fixture
def sample_expiry():
    """Sample expiry date (nearest Thursday)"""
    today = date(2026, 1, 15)
    days_until_thursday = (3 - today.weekday()) % 7
    return today + timedelta(days=days_until_thursday)


@pytest.fixture
def sample_spot():
    """Sample NIFTY spot price"""
    return 25000.0


@pytest.fixture
def sample_vix():
    """Sample VIX level (normal market)"""
    return 14.5


# ============================================================================
# STRATEGY TEST FIXTURES
# ============================================================================

@pytest.fixture
def bullish_features():
    """Features for bullish market conditions"""
    return {
        'spot_price': 25000,
        'momentum_5': 0.002,  # Strong positive momentum
        'momentum_10': 0.0015,
        'rsi': 58,
        'vix_level': 14.5,
        'atr_compression': 0.65,
        'range_pct': 0.005,
        'pcr_oi': 0.85,
        'iv_rank': 35,
        'minutes_since_open': 60,
        'minutes_to_close': 180,
        'bb_width': 0.012,
    }


@pytest.fixture
def bearish_features():
    """Features for bearish market conditions"""
    return {
        'spot_price': 25000,
        'momentum_5': -0.002,  # Strong negative momentum
        'momentum_10': -0.0018,
        'rsi': 38,
        'vix_level': 16.5,
        'atr_compression': 0.7,
        'range_pct': 0.006,
        'pcr_oi': 1.25,
        'iv_rank': 45,
        'minutes_since_open': 90,
        'minutes_to_close': 150,
        'bb_width': 0.015,
    }


@pytest.fixture
def range_bound_features():
    """Features for range-bound market conditions"""
    return {
        'spot_price': 25000,
        'momentum_5': 0.0003,  # Very low momentum
        'momentum_10': 0.0005,
        'rsi': 50,
        'vix_level': 15.0,
        'atr_compression': 0.85,
        'range_pct': 0.004,
        'pcr_oi': 1.0,
        'iv_rank': 50,
        'minutes_since_open': 120,
        'minutes_to_close': 120,
        'bb_width': 0.008,
    }


@pytest.fixture
def high_volatility_features():
    """Features for high volatility conditions"""
    return {
        'spot_price': 25000,
        'momentum_5': 0.006,  # Very high momentum
        'momentum_10': 0.008,
        'rsi': 75,
        'vix_level': 25.0,  # High VIX
        'atr_compression': 1.2,  # Expanded ATR
        'range_pct': 0.015,
        'pcr_oi': 0.6,  # Extreme bullish
        'iv_rank': 85,
        'minutes_since_open': 30,
        'minutes_to_close': 210,
        'bb_width': 0.025,
    }


@pytest.fixture
def squeeze_features():
    """Features for volatility squeeze (pre-breakout)"""
    return {
        'spot_price': 25000,
        'momentum_5': 0.0001,
        'momentum_10': 0.0002,
        'rsi': 50,
        'vix_level': 12.0,  # Low VIX
        'atr_compression': 0.55,  # Compressed
        'range_pct': 0.003,
        'pcr_oi': 1.0,
        'iv_rank': 20,
        'minutes_since_open': 90,
        'minutes_to_close': 150,
        'bb_width': 0.008,  # Narrow Bollinger
    }


# ============================================================================
# ML MODEL FIXTURES
# ============================================================================

@pytest.fixture
def sample_ml_features():
    """Sample feature vector for ML models (80 features)"""
    np.random.seed(42)
    return np.random.randn(1, 80)


@pytest.fixture
def sample_ml_batch():
    """Batch of feature vectors for ML models"""
    np.random.seed(42)
    return np.random.randn(100, 80)


# ============================================================================
# BACKTEST FIXTURES
# ============================================================================

@pytest.fixture
def sample_equity_curve():
    """Sample equity curve for metrics testing"""
    # Simulates a profitable strategy with some drawdowns
    return [
        200000,  # Start
        201000, 202500, 200800, 203000, 204500,  # Week 1
        203500, 205000, 206200, 204800, 207500,  # Week 2
        206000, 208500, 210000, 208000, 212000,  # Week 3
        211000, 213500, 215000,  # Final days
    ]


@pytest.fixture
def sample_trades():
    """Sample trades for metrics testing"""
    return [
        {'pnl': 1000, 'strategy': 'bull_call_spread', 'duration_min': 45},
        {'pnl': 1500, 'strategy': 'iron_condor', 'duration_min': 60},
        {'pnl': -500, 'strategy': 'bull_call_spread', 'duration_min': 30},
        {'pnl': 3000, 'strategy': 'long_straddle', 'duration_min': 25},
        {'pnl': 1200, 'strategy': 'iron_condor', 'duration_min': 55},
        {'pnl': -800, 'strategy': 'bear_put_spread', 'duration_min': 20},
        {'pnl': 2000, 'strategy': 'vix_spike_fade', 'duration_min': 90},
        {'pnl': 1800, 'strategy': 'iron_butterfly', 'duration_min': 45},
        {'pnl': -300, 'strategy': 'bull_call_spread', 'duration_min': 15},
        {'pnl': 2500, 'strategy': 'long_straddle', 'duration_min': 35},
    ]


@pytest.fixture
def losing_trades():
    """Sample of mostly losing trades"""
    return [
        {'pnl': -500},
        {'pnl': -800},
        {'pnl': 200},
        {'pnl': -1200},
        {'pnl': -600},
        {'pnl': 100},
        {'pnl': -400},
    ]


@pytest.fixture
def winning_trades():
    """Sample of mostly winning trades"""
    return [
        {'pnl': 1500},
        {'pnl': 2000},
        {'pnl': -200},
        {'pnl': 1800},
        {'pnl': 2500},
        {'pnl': -100},
        {'pnl': 3000},
    ]


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def generate_mock_tick(token=256265, base_price=25000):
    """Generate a mock tick"""
    import random
    return {
        'instrument_token': token,
        'last_price': base_price + random.uniform(-50, 50),
        'volume': random.randint(100, 10000),
        'timestamp': datetime.now().isoformat(),
    }


def generate_mock_bar(symbol='NIFTY', interval='5minute'):
    """Generate a mock OHLCV bar"""
    import random
    base = 25000
    return {
        'symbol': symbol,
        'interval': interval,
        'open': base + random.uniform(-20, 20),
        'high': base + random.uniform(10, 50),
        'low': base + random.uniform(-50, -10),
        'close': base + random.uniform(-20, 20),
        'volume': random.randint(10000, 100000),
    }


def generate_mock_features(base_momentum=0.001, vix=15):
    """Generate mock feature vector"""
    return {
        'spot_price': 25000,
        'momentum_5': base_momentum,
        'momentum_10': base_momentum * 0.8,
        'rsi': 50 + base_momentum * 10000,
        'vix_level': vix,
        'atr_compression': 0.7,
        'range_pct': 0.005,
        'pcr_oi': 1.0,
        'iv_rank': 40,
        'bb_width': 0.015,
    }
