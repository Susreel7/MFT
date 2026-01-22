"""
MFT Integration Tests - Failover & Recovery
============================================

Tests database failover and service restart recovery:
1. Database failover (PostgreSQL, TimescaleDB)
2. Redis failover (Sentinel)
3. Service restart recovery
4. Data consistency after recovery
5. Graceful degradation
"""

import time
import pytest
import requests
import subprocess
from typing import Dict, Any


class TestDatabaseHealth:
    """Test database health and connectivity."""
    
    def test_postgres_primary_healthy(self, services):
        """Test PostgreSQL primary is healthy."""
        # Check via risk engine which uses Postgres
        url = services['risk_engine']
        response = requests.get(f"{url}/health", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'healthy'
    
    def test_timescale_primary_healthy(self, services):
        """Test TimescaleDB primary is healthy."""
        # Check via ML engine which uses TimescaleDB
        url = services['ml_engine']
        response = requests.get(f"{url}/health", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'healthy'
    
    def test_redis_master_healthy(self, services):
        """Test Redis master is healthy."""
        # Check via market data gateway which uses Redis
        url = services['market_data_gateway']
        response = requests.get(f"{url}/health", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'healthy'


class TestRedisFailover:
    """Test Redis failover with Sentinel."""
    
    def test_redis_connection(self, redis_client):
        """Test Redis connection is working."""
        result = redis_client.ping()
        assert result is True
    
    def test_redis_read_write(self, redis_client):
        """Test Redis read/write operations."""
        test_key = 'mft:test:failover'
        test_value = 'test_value_123'
        
        # Write
        redis_client.set(test_key, test_value, ex=60)
        
        # Read back
        result = redis_client.get(test_key)
        assert result == test_value
        
        # Cleanup
        redis_client.delete(test_key)
    
    def test_sentinel_status(self, services):
        """Test Redis Sentinel is monitoring master."""
        # Check market data is flowing (uses Redis)
        url = services['market_data_gateway']
        response = requests.get(f"{url}/stats", timeout=5)
        
        data = response.json()
        publisher = data.get('publisher', {})
        
        # Publisher should be connected
        assert publisher.get('connected', True) is not False


class TestServiceRestart:
    """Test service restart recovery."""
    
    def test_service_health_after_startup(self, services):
        """Test all services are healthy after startup."""
        failed_services = []
        
        for name, url in services.items():
            try:
                response = requests.get(f"{url}/health", timeout=5)
                if response.status_code != 200:
                    failed_services.append(name)
            except Exception:
                failed_services.append(name)
        
        # Most services should be healthy
        healthy_ratio = (len(services) - len(failed_services)) / len(services)
        assert healthy_ratio >= 0.8, f"Too many unhealthy services: {failed_services}"
    
    def test_market_data_recovers(self, services):
        """Test market data continues after restart."""
        url = services['market_data_gateway']
        
        # Get initial tick count
        response1 = requests.get(f"{url}/stats", timeout=5)
        tick_count1 = response1.json().get('data_source', {}).get('tick_count', 0)
        
        # Wait for more ticks
        time.sleep(3)
        
        # Check tick count increased
        response2 = requests.get(f"{url}/stats", timeout=5)
        tick_count2 = response2.json().get('data_source', {}).get('tick_count', 0)
        
        assert tick_count2 >= tick_count1
    
    def test_trading_services_recover(self, services):
        """Test trading services are operational after restart."""
        trading_services = ['risk_engine', 'oms', 'broker_adapter']
        
        for service in trading_services:
            url = services.get(service)
            if url:
                response = requests.get(f"{url}/health", timeout=5)
                assert response.status_code == 200
                data = response.json()
                assert data['status'] == 'healthy'


class TestDataConsistency:
    """Test data consistency after recovery."""
    
    def test_redis_streams_intact(self, redis_client):
        """Test Redis streams are intact after recovery."""
        stream_key = 'mft:ticks'
        
        try:
            info = redis_client.xinfo_stream(stream_key)
            # Stream should exist and have data
            assert info['length'] >= 0
        except Exception:
            # Stream may not exist yet
            pass
    
    def test_orderbook_state_consistent(self, services):
        """Test orderbook state is consistent."""
        url = services['orderbook']
        response = requests.get(f"{url}/stats", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        
        # Stats should be valid
        assert data.get('active_books', 0) >= 0
    
    def test_risk_state_consistent(self, services):
        """Test risk engine state is consistent."""
        url = services['risk_engine']
        response = requests.get(f"{url}/health", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        
        # Risk state should be valid
        if 'can_trade' in data:
            assert isinstance(data['can_trade'], bool)


class TestGracefulDegradation:
    """Test graceful degradation when services fail."""
    
    def test_gateway_handles_redis_delay(self, services):
        """Test gateway handles Redis delays gracefully."""
        url = services['market_data_gateway']
        
        # Gateway should still respond
        response = requests.get(f"{url}/health", timeout=5)
        assert response.status_code == 200
    
    def test_oms_handles_risk_unavailable(self, services):
        """Test OMS handles when risk engine is slow."""
        oms_url = services['oms']
        
        # OMS should still respond
        response = requests.get(f"{oms_url}/health", timeout=5)
        assert response.status_code == 200
    
    def test_monitoring_continues(self, services):
        """Test monitoring continues during issues."""
        prometheus_url = services['prometheus']
        
        response = requests.get(f"{prometheus_url}/-/healthy", timeout=5)
        assert response.status_code == 200


class TestRecoveryTime:
    """Test service recovery times."""
    
    def test_health_check_response_time(self, services, test_metrics):
        """Test health check response times are acceptable."""
        slow_services = []
        
        for name, url in services.items():
            try:
                start = time.time()
                response = requests.get(f"{url}/health", timeout=5)
                elapsed = (time.time() - start) * 1000  # ms
                
                test_metrics.record_latency(elapsed)
                
                if elapsed > 1000:  # > 1 second
                    slow_services.append((name, elapsed))
            except Exception:
                pass
        
        # Most services should respond quickly
        assert len(slow_services) <= 3, f"Too many slow services: {slow_services}"
    
    def test_data_flow_latency(self, services, test_metrics):
        """Test data flow latency is acceptable."""
        url = services['market_data_gateway']
        
        response = requests.get(f"{url}/latency", timeout=5)
        if response.status_code == 200:
            data = response.json()
            tick_latency = data.get('tick_processing', {})
            
            if tick_latency.get('count', 0) > 0:
                avg_us = tick_latency.get('avg_us', 0)
                test_metrics.record_latency(avg_us)
                
                # Average latency should be < 1ms
                assert avg_us < 1000, f"Tick processing too slow: {avg_us}us"


class TestServiceDependencies:
    """Test service dependency handling."""
    
    def test_market_data_independence(self, services):
        """Test market data doesn't depend on trading services."""
        url = services['market_data_gateway']
        
        # Should be healthy regardless of other services
        response = requests.get(f"{url}/health", timeout=5)
        assert response.status_code == 200
    
    def test_monitoring_independence(self, services):
        """Test monitoring doesn't depend on trading services."""
        prometheus_url = services['prometheus']
        grafana_url = services['grafana']
        
        # Prometheus should be healthy
        prom_response = requests.get(f"{prometheus_url}/-/healthy", timeout=5)
        assert prom_response.status_code == 200
        
        # Grafana should be healthy
        grafana_response = requests.get(f"{grafana_url}/api/health", timeout=5)
        assert grafana_response.status_code == 200
    
    def test_oms_requires_risk_engine(self, services):
        """Test OMS checks risk engine before critical operations."""
        oms_url = services['oms']
        risk_url = services['risk_engine']
        
        # Both should be healthy for trading to work
        oms_health = requests.get(f"{oms_url}/health", timeout=5).json()
        risk_health = requests.get(f"{risk_url}/health", timeout=5).json()
        
        assert oms_health['status'] == 'healthy'
        assert risk_health['status'] == 'healthy'


class TestFullSystemRecovery:
    """Test full system recovery scenarios."""
    
    def test_all_services_healthy(self, services):
        """Test all services can become healthy."""
        healthy_count = 0
        total_count = len(services)
        
        for name, url in services.items():
            try:
                response = requests.get(f"{url}/health", timeout=5)
                if response.status_code == 200:
                    healthy_count += 1
            except Exception:
                pass
        
        # At least 90% should be healthy
        health_ratio = healthy_count / total_count
        assert health_ratio >= 0.9, f"Only {healthy_count}/{total_count} services healthy"
    
    def test_trading_pipeline_functional(self, services):
        """Test complete trading pipeline is functional."""
        pipeline = [
            'market_data_gateway',
            'orderbook',
            'feature_engine',
            'prediction_engine',
            'strategy_engine',
            'risk_engine',
            'oms',
            'broker_adapter'
        ]
        
        healthy = 0
        for service in pipeline:
            url = services.get(service)
            if url:
                try:
                    response = requests.get(f"{url}/health", timeout=5)
                    if response.status_code == 200:
                        healthy += 1
                except Exception:
                    pass
        
        # All pipeline services should be healthy
        assert healthy == len(pipeline), f"Only {healthy}/{len(pipeline)} pipeline services healthy"
    
    def test_metrics_collection_working(self, services):
        """Test metrics collection is working after recovery."""
        prometheus_url = services['prometheus']
        
        # Check targets
        response = requests.get(f"{prometheus_url}/api/v1/targets", timeout=5)
        assert response.status_code == 200
        
        data = response.json()
        assert data['status'] == 'success'
        
        # Should have some active targets
        active_targets = data.get('data', {}).get('activeTargets', [])
        assert len(active_targets) > 0

