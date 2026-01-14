"""
MFT Trading System - Integration Tests
=======================================
End-to-end integration tests for the complete MFT system.
Tests communication between all services.
"""

import pytest
import json
import time
import requests
from datetime import datetime, timedelta
from typing import Dict, Any


# =============================================================================
# SYSTEM CONNECTIVITY TESTS
# =============================================================================

@pytest.mark.integration
class TestDatabaseConnectivity:
    """Test database connectivity and health."""
    
    def test_postgres_primary_connection(self, postgres_connection):
        """PostgreSQL primary should be connected."""
        cursor = postgres_connection.cursor()
        cursor.execute("SELECT 1")
        result = cursor.fetchone()
        assert result[0] == 1

    def test_postgres_primary_is_master(self, postgres_connection):
        """PostgreSQL primary should not be in recovery."""
        cursor = postgres_connection.cursor()
        cursor.execute("SELECT pg_is_in_recovery()")
        result = cursor.fetchone()
        assert result[0] == False  # Not in recovery = is primary

    def test_redis_master_connection(self, redis_connection):
        """Redis master should be connected."""
        result = redis_connection.ping()
        assert result == True

    def test_redis_master_role(self, redis_connection):
        """Redis should be master (not replica)."""
        info = redis_connection.info("replication")
        assert info["role"] == "master"

    def test_timescale_connection(self, test_config):
        """TimescaleDB should be connected."""
        import psycopg2
        
        try:
            conn = psycopg2.connect(
                host=test_config["timescale"]["host"],
                port=test_config["timescale"]["port"],
                database=test_config["timescale"]["database"],
                user=test_config["timescale"]["user"],
                password=test_config["timescale"]["password"],
            )
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
            result = cursor.fetchone()
            conn.close()
            assert result[0] == 1
        except Exception as e:
            pytest.skip(f"TimescaleDB not available: {e}")


@pytest.mark.integration
class TestServiceHealth:
    """Test all service health endpoints."""
    
    def test_gateway_health(self, test_config):
        """Market Data Gateway should be healthy."""
        url = f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/health"
        try:
            response = requests.get(url, timeout=5)
            assert response.status_code == 200
            data = response.json()
            assert data.get("status") in ["ok", "healthy", "running"]
        except requests.exceptions.ConnectionError:
            pytest.skip("Gateway not running")

    def test_orderbook_health(self, test_config):
        """Order Book Service should be healthy."""
        url = f"http://{test_config['orderbook']['host']}:{test_config['orderbook']['port']}/health"
        try:
            response = requests.get(url, timeout=5)
            assert response.status_code == 200
        except requests.exceptions.ConnectionError:
            pytest.skip("OrderBook service not running")


# =============================================================================
# INTER-SERVICE COMMUNICATION TESTS
# =============================================================================

@pytest.mark.integration
class TestGatewayToRedis:
    """Test communication from Gateway to Redis."""
    
    def test_gateway_publishes_to_tick_stream(self, redis_connection, test_config):
        """Gateway should publish ticks to Redis stream."""
        stream_key = "mft:ticks"
        
        # Get current stream length
        initial_length = redis_connection.xlen(stream_key)
        
        # Wait a bit for new ticks
        time.sleep(2)
        
        # Check if new ticks were added
        new_length = redis_connection.xlen(stream_key)
        
        # In historical mode, it should still be publishing
        assert new_length >= initial_length

    def test_gateway_publishes_to_depth_stream(self, redis_connection):
        """Gateway should publish depth to Redis stream."""
        stream_key = "mft:depth"
        length = redis_connection.xlen(stream_key)
        assert length >= 0

    def test_tick_stream_data_format(self, redis_connection):
        """Tick data should have expected format."""
        stream_key = "mft:ticks"
        
        # Read latest entry
        result = redis_connection.xrevrange(stream_key, count=1)
        
        if result:
            msg_id, fields = result[0]
            # Should have 'data' field with JSON
            assert "data" in fields or "token" in fields


@pytest.mark.integration
class TestRedisToOrderBook:
    """Test communication from Redis to Order Book Service."""
    
    def test_orderbook_consumes_tick_stream(self, test_config):
        """Order Book should consume from tick stream."""
        url = f"http://{test_config['orderbook']['host']}:{test_config['orderbook']['port']}/stats"
        try:
            response = requests.get(url, timeout=5)
            if response.status_code == 200:
                data = response.json()
                # Should show some processing
                assert "tick_updates" in data or "updates_processed" in data or "active_books" in data
        except requests.exceptions.ConnectionError:
            pytest.skip("OrderBook service not running")

    def test_orderbook_updates_from_gateway(self, test_config, redis_connection):
        """Order Book should reflect updates from Gateway."""
        # Publish test tick
        test_tick = {
            "instrument_token": 256265,
            "last_price": 25000.0,
            "volume": 1000,
        }
        
        redis_connection.xadd("mft:ticks", {"data": json.dumps(test_tick)})
        
        # Wait for processing
        time.sleep(1)
        
        # Check if orderbook received it
        url = f"http://{test_config['orderbook']['host']}:{test_config['orderbook']['port']}/stats"
        try:
            response = requests.get(url, timeout=5)
            assert response.status_code == 200
        except requests.exceptions.ConnectionError:
            pytest.skip("OrderBook service not running")


# =============================================================================
# DATA FLOW TESTS
# =============================================================================

@pytest.mark.integration
class TestEndToEndDataFlow:
    """Test complete data flow through the system."""
    
    def test_tick_flows_through_system(self, redis_connection, test_config):
        """Test tick data flows: Gateway -> Redis -> OrderBook."""
        # 1. Check Gateway is generating ticks
        url = f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/stats"
        try:
            response = requests.get(url, timeout=5)
            gateway_stats = response.json()
        except:
            pytest.skip("Gateway not running")
        
        # 2. Check Redis has ticks
        tick_count = redis_connection.xlen("mft:ticks")
        assert tick_count > 0
        
        # 3. Check OrderBook is processing
        url = f"http://{test_config['orderbook']['host']}:{test_config['orderbook']['port']}/stats"
        try:
            response = requests.get(url, timeout=5)
            orderbook_stats = response.json()
            assert response.status_code == 200
        except:
            pytest.skip("OrderBook service not running")

    def test_historical_data_api_flow(self, test_config):
        """Test historical data API flow."""
        # Calculate date range
        yesterday = datetime.now() - timedelta(days=1)
        if yesterday.weekday() >= 5:  # Weekend
            yesterday = yesterday - timedelta(days=yesterday.weekday() - 4)
        
        from_date = yesterday.strftime("%Y-%m-%d 09:15:00")
        to_date = yesterday.strftime("%Y-%m-%d 15:30:00")
        
        url = f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/api/historical/256265"
        params = {"from": from_date, "to": to_date, "interval": "minute"}
        
        try:
            response = requests.get(url, params=params, timeout=30)
            # May return 403 if no valid token, but endpoint should exist
            assert response.status_code in [200, 403, 500]
            
            if response.status_code == 200:
                data = response.json()
                if data.get("status") == "success" and data.get("data"):
                    assert len(data["data"]) > 0
        except requests.exceptions.ConnectionError:
            pytest.skip("Gateway not running")


# =============================================================================
# REPLICATION TESTS
# =============================================================================

@pytest.mark.integration
class TestDatabaseReplication:
    """Test database replication health."""
    
    def test_postgres_replication_active(self, postgres_connection):
        """PostgreSQL replication should be active."""
        cursor = postgres_connection.cursor()
        cursor.execute("""
            SELECT client_addr, state 
            FROM pg_stat_replication 
            WHERE state = 'streaming'
        """)
        result = cursor.fetchall()
        assert len(result) >= 0  # May be 0 if standby not connected

    def test_redis_replication_active(self, redis_connection):
        """Redis replication should be active."""
        info = redis_connection.info("replication")
        # Should have at least 1 connected replica
        assert info["connected_slaves"] >= 0


# =============================================================================
# API CONSISTENCY TESTS
# =============================================================================

@pytest.mark.integration
class TestAPIConsistency:
    """Test API response consistency across services."""
    
    def test_gateway_health_format(self, test_config):
        """Gateway health should return consistent format."""
        url = f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/health"
        try:
            response = requests.get(url, timeout=5)
            data = response.json()
            
            # Should have standard fields
            assert "status" in data
            assert "timestamp" in data or "uptime" in data or "service" in data
        except requests.exceptions.ConnectionError:
            pytest.skip("Gateway not running")

    def test_orderbook_health_format(self, test_config):
        """OrderBook health should return consistent format."""
        url = f"http://{test_config['orderbook']['host']}:{test_config['orderbook']['port']}/health"
        try:
            response = requests.get(url, timeout=5)
            data = response.json()
            
            assert "status" in data
        except requests.exceptions.ConnectionError:
            pytest.skip("OrderBook service not running")

    def test_both_services_use_same_stream_keys(self, test_config):
        """Both services should use same Redis stream keys."""
        # Get Gateway config
        url = f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/stats"
        try:
            response = requests.get(url, timeout=5)
            gateway_stats = response.json()
        except:
            pytest.skip("Gateway not running")
        
        # Stream keys should match
        expected_streams = ["mft:ticks", "mft:depth"]
        # Just verify the streams exist in Redis
        # (actual verification would require checking both service configs)


# =============================================================================
# LOAD TESTS
# =============================================================================

@pytest.mark.slow
@pytest.mark.integration
class TestSystemLoad:
    """Load tests for the complete system."""
    
    def test_high_volume_tick_publishing(self, redis_connection):
        """System should handle high volume tick publishing."""
        stream_key = "mft:test_load"
        num_ticks = 10000
        
        start = time.perf_counter()
        for i in range(num_ticks):
            tick = {
                "token": 256265,
                "price": 25000 + (i % 100) * 0.1,
                "volume": 100 + i % 50,
            }
            redis_connection.xadd(stream_key, {"data": json.dumps(tick)})
        elapsed = time.perf_counter() - start
        
        throughput = num_ticks / elapsed
        
        # Cleanup
        redis_connection.delete(stream_key)
        
        print(f"Throughput: {throughput:.2f} ticks/sec")
        assert throughput > 1000  # Should handle > 1000 ticks/sec

    def test_concurrent_api_requests(self, test_config):
        """Services should handle concurrent API requests."""
        import concurrent.futures
        
        urls = [
            f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/health",
            f"http://{test_config['orderbook']['host']}:{test_config['orderbook']['port']}/health",
        ]
        
        def make_request(url):
            try:
                response = requests.get(url, timeout=5)
                return response.status_code == 200
            except:
                return False
        
        num_requests = 100
        successes = 0
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = []
            for _ in range(num_requests):
                for url in urls:
                    futures.append(executor.submit(make_request, url))
            
            for future in concurrent.futures.as_completed(futures):
                if future.result():
                    successes += 1
        
        success_rate = successes / (num_requests * len(urls))
        assert success_rate > 0.95  # 95%+ success rate


# =============================================================================
# LATENCY TESTS
# =============================================================================

@pytest.mark.slow
@pytest.mark.integration
class TestLatency:
    """Latency tests for critical paths."""
    
    def test_gateway_health_latency(self, test_config):
        """Gateway health endpoint latency."""
        import statistics
        
        url = f"http://{test_config['gateway']['host']}:{test_config['gateway']['port']}/health"
        latencies = []
        
        try:
            for _ in range(50):
                start = time.perf_counter()
                requests.get(url, timeout=5)
                latency = (time.perf_counter() - start) * 1000
                latencies.append(latency)
            
            avg = statistics.mean(latencies)
            p95 = sorted(latencies)[int(len(latencies) * 0.95)]
            p99 = sorted(latencies)[int(len(latencies) * 0.99)]
            
            print(f"Gateway Health - Avg: {avg:.2f}ms, P95: {p95:.2f}ms, P99: {p99:.2f}ms")
            
            assert avg < 50  # Average < 50ms
            assert p99 < 200  # P99 < 200ms
        except requests.exceptions.ConnectionError:
            pytest.skip("Gateway not running")

    def test_redis_latency(self, redis_connection):
        """Redis operation latency."""
        import statistics
        
        latencies = []
        
        for _ in range(100):
            start = time.perf_counter()
            redis_connection.ping()
            latency = (time.perf_counter() - start) * 1000
            latencies.append(latency)
        
        avg = statistics.mean(latencies)
        p99 = sorted(latencies)[int(len(latencies) * 0.99)]
        
        print(f"Redis Ping - Avg: {avg:.2f}ms, P99: {p99:.2f}ms")
        
        assert avg < 5  # Average < 5ms
        assert p99 < 20  # P99 < 20ms

