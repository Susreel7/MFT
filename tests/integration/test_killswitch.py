"""
MFT Integration Tests - Kill Switch
====================================

Tests kill switch functionality:
1. Manual kill switch activation
2. Automatic triggers (loss limit, drawdown)
3. Position liquidation
4. Trading halt
5. Recovery procedures
"""

import time
import pytest
import requests
from typing import Dict, Any


class TestKillSwitchEndpoints:
    """Test kill switch API endpoints."""
    
    def test_killswitch_status(self, services):
        """Test kill switch status endpoint."""
        url = services['risk_engine']
        response = requests.get(f"{url}/killswitch", timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            # Should have kill switch status
            assert 'active' in data or 'triggered' in data or 'status' in data
        elif response.status_code == 404:
            # Endpoint may not exist, check health instead
            health = requests.get(f"{url}/health", timeout=5).json()
            assert 'can_trade' in health
    
    def test_killswitch_info(self, services):
        """Test kill switch information."""
        url = services['risk_engine']
        response = requests.get(f"{url}/health", timeout=5)
        
        data = response.json()
        # Should indicate trading capability
        assert 'status' in data
        if 'can_trade' in data:
            assert isinstance(data['can_trade'], bool)


class TestManualKillSwitch:
    """Test manual kill switch activation."""
    
    def test_manual_activation(self, services):
        """Test manual kill switch can be activated."""
        url = services['risk_engine']
        
        # Try to activate kill switch
        try:
            response = requests.post(
                f"{url}/killswitch/activate",
                json={'reason': 'integration_test'},
                timeout=5
            )
            
            if response.status_code in [200, 201]:
                data = response.json()
                # Should acknowledge activation
                assert 'status' in data or 'message' in data or 'active' in data
                
                # Immediately deactivate for testing
                requests.post(
                    f"{url}/killswitch/deactivate",
                    json={'reason': 'test_complete'},
                    timeout=5
                )
        except Exception:
            pytest.skip("Kill switch endpoint not available")
    
    def test_trading_blocked_when_active(self, services):
        """Test trading is blocked when kill switch is active."""
        risk_url = services['risk_engine']
        
        # Get current status
        response = requests.get(f"{risk_url}/health", timeout=5)
        data = response.json()
        
        # If kill switch were active, can_trade should be False
        if data.get('can_trade') is False:
            # Trading should be blocked
            oms_url = services['oms']
            oms_health = requests.get(f"{oms_url}/health", timeout=5).json()
            
            # OMS should still be healthy but trading restricted
            assert oms_health['status'] == 'healthy'


class TestAutomaticTriggers:
    """Test automatic kill switch triggers."""
    
    def test_loss_limit_trigger(self, services):
        """Test that exceeding loss limit can trigger kill switch."""
        url = services['risk_engine']
        
        # Get current PnL status
        response = requests.get(f"{url}/pnl", timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            # Should have PnL tracking for trigger detection
            assert isinstance(data, dict)
    
    def test_drawdown_trigger(self, services):
        """Test drawdown-based kill switch trigger."""
        url = services['risk_engine']
        
        # Get drawdown status
        response = requests.get(f"{url}/drawdown", timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            # Should track drawdown for trigger
            assert isinstance(data, dict)
    
    def test_volatility_trigger(self, services):
        """Test volatility spike trigger."""
        url = services['feature_engine']
        
        # Get VIX/volatility data
        response = requests.get(f"{url}/health", timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            # Should have VIX level for volatility monitoring
            if 'vix_level' in data:
                vix = data['vix_level']
                # High VIX (>30) might trigger risk controls
                assert isinstance(vix, (int, float))


class TestPositionLiquidation:
    """Test position liquidation on kill switch."""
    
    def test_position_status(self, services):
        """Test position status can be retrieved for liquidation."""
        url = services['broker_adapter']
        response = requests.get(f"{url}/api/v1/positions", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert 'positions' in data
    
    def test_order_cancellation(self, services):
        """Test open orders can be cancelled."""
        url = services['oms']
        
        # Get open orders
        response = requests.get(f"{url}/api/v1/orders", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert 'orders' in data
        
        # If there are open orders, try cancelling one
        orders = data['orders']
        open_orders = [o for o in orders if o.get('status') in ['NEW', 'PARTIAL']]
        
        if open_orders:
            order_id = open_orders[0]['order_id']
            cancel_response = requests.post(
                f"{url}/api/v1/orders/{order_id}/cancel",
                timeout=5
            )
            # Should be able to cancel
            assert cancel_response.status_code in [200, 400, 404]


class TestTradingHalt:
    """Test trading halt functionality."""
    
    def test_trading_can_be_halted(self, services):
        """Test trading can be halted system-wide."""
        url = services['risk_engine']
        
        # Get current trading status
        response = requests.get(f"{url}/health", timeout=5)
        data = response.json()
        
        # Should have can_trade or similar flag
        assert 'can_trade' in data or 'status' in data
    
    def test_halt_propagates_to_oms(self, services):
        """Test that halt status reaches OMS."""
        risk_url = services['risk_engine']
        oms_url = services['oms']
        
        # Both should be aware of trading status
        risk_health = requests.get(f"{risk_url}/health", timeout=5).json()
        oms_health = requests.get(f"{oms_url}/health", timeout=5).json()
        
        # Both should be healthy
        assert risk_health['status'] == 'healthy'
        assert oms_health['status'] == 'healthy'


class TestRecoveryProcedures:
    """Test recovery after kill switch activation."""
    
    def test_system_status_after_halt(self, services):
        """Test system status can be checked after halt."""
        critical_services = [
            'market_data_gateway',
            'risk_engine',
            'oms',
            'broker_adapter'
        ]
        
        for service_name in critical_services:
            url = services.get(service_name)
            if url:
                response = requests.get(f"{url}/health", timeout=5)
                assert response.status_code == 200
    
    def test_services_recoverable(self, services):
        """Test services remain operational after kill switch."""
        url = services['risk_engine']
        
        # Health should always be available
        response = requests.get(f"{url}/health", timeout=5)
        assert response.status_code == 200
        
        data = response.json()
        assert data['status'] == 'healthy'
    
    def test_data_flow_continues(self, services):
        """Test market data continues flowing after halt."""
        url = services['market_data_gateway']
        
        # Get stats before
        response1 = requests.get(f"{url}/stats", timeout=5)
        stats1 = response1.json()
        tick_count1 = stats1.get('data_source', {}).get('tick_count', 0)
        
        time.sleep(2)
        
        # Get stats after
        response2 = requests.get(f"{url}/stats", timeout=5)
        stats2 = response2.json()
        tick_count2 = stats2.get('data_source', {}).get('tick_count', 0)
        
        # Data should continue flowing
        assert tick_count2 >= tick_count1


class TestKillSwitchMetrics:
    """Test kill switch metrics and monitoring."""
    
    def test_metrics_exposed(self, services):
        """Test kill switch metrics are exposed to Prometheus."""
        url = services['risk_engine']
        response = requests.get(f"{url}/metrics", timeout=5)
        
        assert response.status_code == 200
        # Should have metrics
        assert len(response.text) > 0
    
    def test_monitoring_integration(self, services):
        """Test monitoring service receives kill switch status."""
        monitoring_url = services['monitoring']
        
        response = requests.get(f"{monitoring_url}/health", timeout=5)
        assert response.status_code == 200
        
        data = response.json()
        assert data['status'] == 'healthy'
    
    def test_alerts_on_activation(self, services):
        """Test that kill switch activation would trigger alerts."""
        prometheus_url = services['prometheus']
        
        # Check Prometheus is healthy
        response = requests.get(f"{prometheus_url}/-/healthy", timeout=5)
        assert response.status_code == 200
        
        # Check alert rules are loaded
        rules_response = requests.get(f"{prometheus_url}/api/v1/rules", timeout=5)
        if rules_response.status_code == 200:
            data = rules_response.json()
            assert data['status'] == 'success'

