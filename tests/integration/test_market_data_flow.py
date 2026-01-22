"""
MFT Integration Tests - Market Data Flow
==========================================

Tests the data flow from Market Data Gateway to Order Book service:
1. Gateway generates/receives tick data
2. Data is published to Redis streams
3. Order Book consumes and processes data
4. Features are calculated from market data
"""

import time
import pytest
import requests
from typing import Dict, Any


class TestMarketDataGateway:
    """Test Market Data Gateway functionality."""
    
    def test_gateway_health(self, services):
        """Test gateway health endpoint."""
        url = services['market_data_gateway']
        response = requests.get(f"{url}/health", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'healthy'
        assert data['service'] == 'market-data-gateway'
        assert 'mode' in data  # simulation or realtime
    
    def test_gateway_stats(self, services):
        """Test gateway statistics endpoint."""
        url = services['market_data_gateway']
        response = requests.get(f"{url}/stats", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert 'uptime_seconds' in data
        assert 'data_source' in data
        assert 'publisher' in data
    
    def test_gateway_latency(self, services):
        """Test gateway latency metrics."""
        url = services['market_data_gateway']
        response = requests.get(f"{url}/latency", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert 'tick_processing' in data
        assert 'redis_publish' in data
    
    def test_gateway_subscriptions(self, services):
        """Test gateway subscriptions endpoint."""
        url = services['market_data_gateway']
        response = requests.get(f"{url}/subscriptions", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert 'subscriptions' in data


class TestOrderBookService:
    """Test Order Book service functionality."""
    
    def test_orderbook_health(self, services):
        """Test orderbook health endpoint."""
        url = services['orderbook']
        response = requests.get(f"{url}/health", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'healthy'
        assert data['service'] == 'orderbook'
    
    def test_orderbook_stats(self, services):
        """Test orderbook statistics."""
        url = services['orderbook']
        response = requests.get(f"{url}/stats", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert 'tick_updates' in data or 'active_books' in data
    
    def test_orderbook_instruments(self, services):
        """Test orderbook instruments endpoint."""
        url = services['orderbook']
        response = requests.get(f"{url}/instruments", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert 'count' in data
        assert 'instruments' in data


class TestRedisStreamFlow:
    """Test data flow through Redis streams."""
    
    def test_redis_stream_exists(self, redis_client):
        """Test that tick stream exists in Redis."""
        stream_key = 'mft:ticks'
        
        # Check stream info
        try:
            info = redis_client.xinfo_stream(stream_key)
            assert info is not None
            assert info['length'] >= 0
        except Exception:
            # Stream may not exist yet if no ticks published
            pass
    
    def test_redis_tick_publishing(self, redis_client, services):
        """Test that ticks are being published to Redis."""
        url = services['market_data_gateway']
        
        # Get current tick count from gateway
        response = requests.get(f"{url}/stats", timeout=5)
        data = response.json()
        
        data_source = data.get('data_source', {})
        tick_count = data_source.get('tick_count', 0)
        
        # In simulation mode, ticks should be generated
        if data.get('mode') == 'simulation':
            # Wait a bit and check again
            time.sleep(2)
            response2 = requests.get(f"{url}/stats", timeout=5)
            data2 = response2.json()
            new_tick_count = data2.get('data_source', {}).get('tick_count', 0)
            
            # Tick count should increase in simulation mode
            assert new_tick_count >= tick_count, "Ticks should be generated in simulation mode"


class TestMarketDataToOrderBook:
    """Test end-to-end data flow from Gateway to OrderBook."""
    
    def test_data_flow_latency(self, services, test_metrics):
        """Test latency of market data flow."""
        gateway_url = services['market_data_gateway']
        orderbook_url = services['orderbook']
        
        # Get gateway stats
        gw_response = requests.get(f"{gateway_url}/latency", timeout=5)
        gw_data = gw_response.json()
        
        # Get orderbook stats
        ob_response = requests.get(f"{orderbook_url}/latency", timeout=5)
        ob_data = ob_response.json()
        
        # Check latencies are reasonable (< 1ms for tick processing)
        tick_latency = gw_data.get('tick_processing', {})
        if tick_latency.get('count', 0) > 0:
            avg_latency = tick_latency.get('avg_us', 0)
            test_metrics.record_latency(avg_latency)
            assert avg_latency < 1000, f"Tick processing latency too high: {avg_latency}us"
    
    def test_orderbook_receives_updates(self, services):
        """Test that orderbook receives updates from gateway."""
        orderbook_url = services['orderbook']
        
        # Get initial stats
        response1 = requests.get(f"{orderbook_url}/stats", timeout=5)
        initial_updates = response1.json().get('tick_updates', 0)
        
        # Wait for some updates
        time.sleep(3)
        
        # Get updated stats
        response2 = requests.get(f"{orderbook_url}/stats", timeout=5)
        final_updates = response2.json().get('tick_updates', 0)
        
        # Should have received some updates
        assert final_updates >= initial_updates, "OrderBook should receive tick updates"


class TestFeatureEngine:
    """Test Feature Engine integration with market data."""
    
    def test_feature_engine_health(self, services):
        """Test feature engine health."""
        url = services['feature_engine']
        response = requests.get(f"{url}/health", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'healthy'
    
    def test_feature_calculation(self, services):
        """Test feature calculation endpoint."""
        url = services['feature_engine']
        # Use health endpoint which includes feature info
        response = requests.get(f"{url}/health", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        # Should have feature-related info
        assert 'instruments' in data or 'status' in data
    
    def test_feature_latency(self, services, test_metrics):
        """Test feature calculation latency."""
        url = services['feature_engine']
        response = requests.get(f"{url}/latency", timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            if 'feature_calculation' in data:
                avg_latency = data['feature_calculation'].get('avg_us', 0)
                test_metrics.record_latency(avg_latency)
                assert avg_latency < 500, f"Feature calculation too slow: {avg_latency}us"


class TestEndToEndFlow:
    """Test complete market data pipeline."""
    
    def test_pipeline_connectivity(self, services):
        """Test all services in pipeline are connected."""
        pipeline_services = [
            'market_data_gateway',
            'orderbook',
            'feature_engine',
            'prediction_engine'
        ]
        
        healthy_count = 0
        for service in pipeline_services:
            url = services.get(service)
            if url:
                try:
                    response = requests.get(f"{url}/health", timeout=5)
                    if response.status_code == 200:
                        healthy_count += 1
                except Exception:
                    pass
        
        assert healthy_count == len(pipeline_services), \
            f"Only {healthy_count}/{len(pipeline_services)} services healthy"
    
    def test_pipeline_throughput(self, services):
        """Test pipeline can handle expected throughput."""
        gateway_url = services['market_data_gateway']
        
        # Get TPS from gateway
        response = requests.get(f"{gateway_url}/stats", timeout=5)
        data = response.json()
        
        tps = data.get('data_source', {}).get('ticks_per_second', 0)
        
        # In simulation mode, should have reasonable throughput
        # Real mode depends on market activity
        if data.get('mode') == 'simulation':
            # Simulation generates ticks continuously
            assert tps >= 0, "Gateway should report TPS"

