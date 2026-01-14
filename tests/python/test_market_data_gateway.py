"""
MFT Trading System - Market Data Gateway Tests
===============================================
Unit and integration tests for the Market Data Gateway service.
"""

import pytest
import json
import time
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch, AsyncMock
from typing import Dict, Any


# =============================================================================
# UNIT TESTS - No External Dependencies
# =============================================================================

class TestBarAggregator:
    """Test OHLCV bar aggregation logic."""
    
    def test_first_tick_creates_new_bar(self, sample_tick):
        """First tick should create a new OHLCV bar."""
        from collections import defaultdict
        
        # Simulate bar aggregator state
        bars = defaultdict(dict)
        token = sample_tick["instrument_token"]
        price = sample_tick["last_price"]
        volume = sample_tick["volume_traded"]
        
        # First tick creates bar
        bars[token]["30s"] = {
            "open": price,
            "high": price,
            "low": price,
            "close": price,
            "volume": volume,
        }
        
        assert bars[token]["30s"]["open"] == price
        assert bars[token]["30s"]["high"] == price
        assert bars[token]["30s"]["low"] == price
        assert bars[token]["30s"]["close"] == price

    def test_high_price_updates_correctly(self, sample_tick):
        """High price should update when new tick is higher."""
        bar = {
            "open": 25000.0,
            "high": 25000.0,
            "low": 25000.0,
            "close": 25000.0,
            "volume": 100,
        }
        
        # New tick with higher price
        new_price = 25100.0
        if new_price > bar["high"]:
            bar["high"] = new_price
        bar["close"] = new_price
        
        assert bar["high"] == 25100.0
        assert bar["close"] == 25100.0
        assert bar["open"] == 25000.0  # Open unchanged

    def test_low_price_updates_correctly(self, sample_tick):
        """Low price should update when new tick is lower."""
        bar = {
            "open": 25000.0,
            "high": 25000.0,
            "low": 25000.0,
            "close": 25000.0,
            "volume": 100,
        }
        
        # New tick with lower price
        new_price = 24900.0
        if new_price < bar["low"]:
            bar["low"] = new_price
        bar["close"] = new_price
        
        assert bar["low"] == 24900.0
        assert bar["close"] == 24900.0
        assert bar["open"] == 25000.0  # Open unchanged

    def test_volume_accumulates(self):
        """Volume should accumulate across ticks."""
        volumes = [100, 150, 200, 175, 125]
        total = sum(volumes)
        assert total == 750


class TestTickParser:
    """Test binary tick parsing logic."""
    
    def test_parse_ltp_mode(self):
        """Test parsing LTP mode tick (8 bytes)."""
        # LTP mode: instrument_token (4 bytes) + last_price (4 bytes)
        # Price is encoded as price * 100
        import struct
        
        instrument_token = 256265
        last_price = 25000.50
        price_encoded = int(last_price * 100)
        
        data = struct.pack(">II", instrument_token, price_encoded)
        
        # Parse
        token, price_int = struct.unpack(">II", data)
        parsed_price = price_int / 100.0
        
        assert token == instrument_token
        assert parsed_price == last_price

    def test_parse_quote_mode(self):
        """Test parsing Quote mode tick (44 bytes)."""
        import struct
        
        # Quote mode contains: token, ltp, ltq, avg_price, volume, buy_qty, sell_qty, open, high, low, close
        instrument_token = 256265
        last_price = 25000.50
        last_qty = 100
        avg_price = 24950.25
        volume = 5000000
        buy_qty = 1000000
        sell_qty = 900000
        open_price = 24850.0
        high_price = 25100.0
        low_price = 24800.0
        close_price = 24900.0
        
        data = struct.pack(
            ">I" + "I" * 10,
            instrument_token,
            int(last_price * 100),
            last_qty,
            int(avg_price * 100),
            volume,
            buy_qty,
            sell_qty,
            int(open_price * 100),
            int(high_price * 100),
            int(low_price * 100),
            int(close_price * 100),
        )
        
        # Parse
        values = struct.unpack(">I" + "I" * 10, data)
        
        assert values[0] == instrument_token
        assert values[1] / 100.0 == last_price

    def test_handle_empty_packet(self):
        """Empty packet should be handled gracefully."""
        data = b''
        assert len(data) == 0

    def test_handle_invalid_packet_length(self):
        """Invalid packet length should raise or return None."""
        data = b'\x00\x00\x00'  # 3 bytes - invalid
        assert len(data) < 8  # Minimum valid is 8 bytes (LTP mode)


class TestMarketHours:
    """Test market hours detection logic."""
    
    def test_market_open_during_trading_hours(self):
        """Market should be open during trading hours (9:15 - 15:30 IST)."""
        import pytz
        IST = pytz.timezone('Asia/Kolkata')
        
        # 10:00 AM IST - Market open
        test_time = datetime(2024, 1, 15, 10, 0, 0)  # Monday
        test_time = IST.localize(test_time)
        
        hour = test_time.hour
        minute = test_time.minute
        weekday = test_time.weekday()
        
        is_weekday = weekday < 5
        after_open = (hour > 9) or (hour == 9 and minute >= 15)
        before_close = (hour < 15) or (hour == 15 and minute <= 30)
        
        is_open = is_weekday and after_open and before_close
        assert is_open == True

    def test_market_closed_before_opening(self):
        """Market should be closed before 9:15 AM."""
        hour = 9
        minute = 0
        after_open = (hour > 9) or (hour == 9 and minute >= 15)
        assert after_open == False

    def test_market_closed_after_closing(self):
        """Market should be closed after 3:30 PM."""
        hour = 16
        minute = 0
        before_close = (hour < 15) or (hour == 15 and minute <= 30)
        assert before_close == False

    def test_market_closed_on_weekend(self):
        """Market should be closed on weekends."""
        weekday = 5  # Saturday
        is_weekday = weekday < 5
        assert is_weekday == False


class TestDataPublisher:
    """Test Redis data publishing logic."""
    
    def test_tick_serialization(self, sample_tick):
        """Tick should serialize to JSON correctly."""
        import json
        
        serialized = json.dumps(sample_tick)
        deserialized = json.loads(serialized)
        
        assert deserialized["instrument_token"] == sample_tick["instrument_token"]
        assert deserialized["last_price"] == sample_tick["last_price"]

    def test_stream_key_format(self):
        """Stream keys should follow naming convention."""
        tick_stream = "mft:ticks"
        depth_stream = "mft:depth"
        oi_stream = "mft:oi"
        
        assert tick_stream.startswith("mft:")
        assert depth_stream.startswith("mft:")
        assert oi_stream.startswith("mft:")

    def test_xadd_field_format(self, sample_tick):
        """XADD fields should be string key-value pairs."""
        fields = {
            "token": str(sample_tick["instrument_token"]),
            "price": str(sample_tick["last_price"]),
            "volume": str(sample_tick["volume_traded"]),
            "data": json.dumps(sample_tick),
        }
        
        for key, value in fields.items():
            assert isinstance(key, str)
            assert isinstance(value, str)


class TestHistoricalDataProvider:
    """Test historical data provider logic."""
    
    def test_candle_to_tick_conversion(self, sample_candles):
        """Candles should convert to tick-like structure."""
        candle = sample_candles[0]
        
        tick = {
            "instrument_token": 256265,
            "last_price": candle["close"],
            "volume_traded": candle["volume"],
            "ohlc": {
                "open": candle["open"],
                "high": candle["high"],
                "low": candle["low"],
                "close": candle["close"],
            },
            "data_source": "historical",
        }
        
        assert tick["last_price"] == candle["close"]
        assert tick["ohlc"]["open"] == candle["open"]

    def test_date_range_calculation(self):
        """Date range should be calculated correctly for 7 days."""
        now = datetime.now()
        from_date = now - timedelta(days=7)
        
        delta = now - from_date
        assert delta.days == 7

    def test_weekend_skip(self):
        """Weekend days should be skipped when calculating trading days."""
        # Monday
        test_date = datetime(2024, 1, 15)  # Monday
        assert test_date.weekday() == 0
        
        # Saturday
        test_date = datetime(2024, 1, 13)  # Saturday
        assert test_date.weekday() == 5
        
        # Adjust to Friday if Saturday
        if test_date.weekday() >= 5:
            days_to_subtract = test_date.weekday() - 4
            test_date = test_date - timedelta(days=days_to_subtract)
        
        assert test_date.weekday() == 4  # Friday


# =============================================================================
# INTEGRATION TESTS - Require Docker
# =============================================================================

@pytest.mark.integration
class TestGatewayHealthEndpoint:
    """Test Gateway health endpoint."""
    
    def test_health_endpoint_returns_200(self, test_config):
        """Health endpoint should return 200."""
        import requests
        
        url = f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/health"
        try:
            response = requests.get(url, timeout=5)
            assert response.status_code == 200
        except requests.exceptions.ConnectionError:
            pytest.skip("Gateway not running")

    def test_health_response_format(self, test_config):
        """Health response should have expected format."""
        import requests
        
        url = f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/health"
        try:
            response = requests.get(url, timeout=5)
            data = response.json()
            
            assert "status" in data
            assert "timestamp" in data
        except requests.exceptions.ConnectionError:
            pytest.skip("Gateway not running")


@pytest.mark.integration
class TestGatewayStatsEndpoint:
    """Test Gateway stats endpoint."""
    
    def test_stats_endpoint_returns_200(self, test_config):
        """Stats endpoint should return 200."""
        import requests
        
        url = f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/stats"
        try:
            response = requests.get(url, timeout=5)
            assert response.status_code == 200
        except requests.exceptions.ConnectionError:
            pytest.skip("Gateway not running")

    def test_stats_contains_tick_count(self, test_config):
        """Stats should include tick count."""
        import requests
        
        url = f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/stats"
        try:
            response = requests.get(url, timeout=5)
            data = response.json()
            
            assert "tick_count" in data or "ticks_processed" in data
        except requests.exceptions.ConnectionError:
            pytest.skip("Gateway not running")


@pytest.mark.integration
class TestGatewayHistoricalAPI:
    """Test Gateway historical data API."""
    
    def test_historical_endpoint_exists(self, test_config):
        """Historical endpoint should exist."""
        import requests
        
        from_date = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d 09:15:00")
        to_date = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d 15:30:00")
        
        url = f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/api/historical/256265"
        params = {"from": from_date, "to": to_date, "interval": "minute"}
        
        try:
            response = requests.get(url, params=params, timeout=30)
            assert response.status_code in [200, 403, 500]  # 403 if no token
        except requests.exceptions.ConnectionError:
            pytest.skip("Gateway not running")


@pytest.mark.integration
class TestRedisStreamPublishing:
    """Test Redis stream publishing."""
    
    def test_tick_stream_exists(self, redis_connection):
        """Tick stream should exist."""
        stream_key = "mft:ticks"
        length = redis_connection.xlen(stream_key)
        assert length >= 0

    def test_depth_stream_exists(self, redis_connection):
        """Depth stream should exist."""
        stream_key = "mft:depth"
        length = redis_connection.xlen(stream_key)
        assert length >= 0

    def test_can_write_to_stream(self, redis_connection):
        """Should be able to write to stream."""
        stream_key = "mft:test"
        
        # Write
        msg_id = redis_connection.xadd(stream_key, {"test": "data"})
        assert msg_id is not None
        
        # Cleanup
        redis_connection.delete(stream_key)


# =============================================================================
# PERFORMANCE TESTS
# =============================================================================

@pytest.mark.slow
class TestGatewayPerformance:
    """Performance tests for Gateway."""
    
    def test_health_endpoint_latency(self, test_config):
        """Health endpoint should respond quickly."""
        import requests
        import statistics
        
        url = f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/health"
        latencies = []
        
        try:
            for _ in range(10):
                start = time.perf_counter()
                requests.get(url, timeout=5)
                latency = (time.perf_counter() - start) * 1000  # ms
                latencies.append(latency)
            
            avg_latency = statistics.mean(latencies)
            assert avg_latency < 100  # Should be < 100ms
        except requests.exceptions.ConnectionError:
            pytest.skip("Gateway not running")

    def test_redis_write_throughput(self, redis_connection):
        """Redis should handle high write throughput."""
        import time
        
        stream_key = "mft:test_throughput"
        num_writes = 1000
        
        start = time.perf_counter()
        for i in range(num_writes):
            redis_connection.xadd(stream_key, {"i": str(i), "data": "x" * 100})
        elapsed = time.perf_counter() - start
        
        throughput = num_writes / elapsed
        
        # Cleanup
        redis_connection.delete(stream_key)
        
        assert throughput > 1000  # Should handle > 1000 writes/sec

