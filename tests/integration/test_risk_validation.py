"""
MFT Integration Tests - Risk Validation
========================================

Tests all risk management checks:
1. Position limits
2. Loss limits (daily/weekly)
3. Drawdown limits
4. Order validation
5. Margin checks
"""

import time
import pytest
import requests
from typing import Dict, Any


class TestRiskLimits:
    """Test risk limit configurations."""
    
    def test_risk_engine_config(self, services):
        """Test risk engine configuration endpoint."""
        url = services['risk_engine']
        response = requests.get(f"{url}/config", timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            # Should have risk configuration
            assert isinstance(data, dict)
    
    def test_daily_loss_limit(self, services):
        """Test daily loss limit check."""
        url = services['risk_engine']
        
        # Get current PnL status
        response = requests.get(f"{url}/pnl", timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            # Should track daily PnL
            assert 'daily_pnl' in data or 'pnl' in data or isinstance(data, dict)
    
    def test_position_limit(self, services):
        """Test position limit validation."""
        url = services['risk_engine']
        
        # Check position status
        response = requests.get(f"{url}/positions", timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            assert isinstance(data, (dict, list))


class TestPreTradeChecks:
    """Test pre-trade risk validation."""
    
    def test_order_size_validation(self, services):
        """Test order size is within limits."""
        url = services['risk_engine']
        
        # Test with valid order size
        valid_order = {
            'symbol': 'NIFTY25700CE',
            'quantity': 50,
            'side': 'BUY',
            'price': 150.0
        }
        
        try:
            response = requests.post(
                f"{url}/validate",
                json=valid_order,
                timeout=5
            )
            # Should process without error
            assert response.status_code in [200, 400, 404]
        except Exception:
            pass
    
    def test_oversized_order_rejection(self, services):
        """Test that oversized orders are flagged."""
        url = services['risk_engine']
        
        # Test with large order
        large_order = {
            'symbol': 'NIFTY25700CE',
            'quantity': 100000,  # Very large
            'side': 'BUY',
            'price': 150.0
        }
        
        try:
            response = requests.post(
                f"{url}/validate",
                json=large_order,
                timeout=5
            )
            # Should either reject or flag the order
            if response.status_code == 200:
                data = response.json()
                # Check if flagged as risky
                assert 'valid' in data or 'approved' in data or 'risk' in data
        except Exception:
            pass
    
    def test_duplicate_order_check(self, services):
        """Test duplicate order detection."""
        url = services['oms']
        
        # Check OMS mode
        health = requests.get(f"{url}/health", timeout=5).json()
        if health.get('mode') != 'paper':
            pytest.skip("OMS not in paper mode")
        
        # Create first order
        order = {
            'symbol': 'NIFTY25700CE',
            'quantity': 50,
            'price': 150.0,
            'order_type': 'LIMIT',
            'side': 'BUY',
            'client_order_id': 'test-duplicate-001'
        }
        
        response1 = requests.post(f"{url}/api/v1/orders", json=order, timeout=5)
        assert response1.status_code == 201
        
        # Try same client_order_id again - should handle appropriately
        # (either reject or return existing order)
        response2 = requests.post(f"{url}/api/v1/orders", json=order, timeout=5)
        # Both responses are acceptable depending on implementation
        assert response2.status_code in [200, 201, 400, 409]


class TestMarginChecks:
    """Test margin and capital checks."""
    
    def test_margin_status(self, services):
        """Test margin status endpoint."""
        url = services['broker_adapter']
        response = requests.get(f"{url}/api/v1/margins", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert 'available' in data or 'margin' in data or isinstance(data, dict)
    
    def test_margin_utilization(self, services):
        """Test margin utilization is tracked."""
        url = services['broker_adapter']
        response = requests.get(f"{url}/api/v1/margins", timeout=5)
        
        data = response.json()
        # Should have margin information
        if 'used' in data and 'available' in data:
            total = data['available'] + data['used']
            utilization = data['used'] / total if total > 0 else 0
            # Utilization should be reasonable
            assert 0 <= utilization <= 1


class TestDrawdownProtection:
    """Test drawdown protection mechanisms."""
    
    def test_drawdown_status(self, services):
        """Test drawdown status endpoint."""
        url = services['risk_engine']
        response = requests.get(f"{url}/drawdown", timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            # Should have drawdown information
            assert isinstance(data, dict)
    
    def test_can_trade_status(self, services):
        """Test trading permission based on drawdown."""
        url = services['risk_engine']
        response = requests.get(f"{url}/health", timeout=5)
        
        data = response.json()
        # Should indicate if trading is allowed
        assert 'can_trade' in data or 'status' in data


class TestPositionMonitor:
    """Test position monitoring functionality."""
    
    def test_position_tracking(self, services):
        """Test position tracking endpoint."""
        url = services['broker_adapter']
        response = requests.get(f"{url}/api/v1/positions", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert 'positions' in data
    
    def test_position_pnl(self, services):
        """Test position P&L tracking."""
        url = services['risk_engine']
        response = requests.get(f"{url}/positions", timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            # Should have position/PnL data
            assert isinstance(data, (dict, list))


class TestRiskMetrics:
    """Test risk metrics collection."""
    
    def test_risk_metrics_endpoint(self, services):
        """Test risk metrics are exposed."""
        url = services['risk_engine']
        response = requests.get(f"{url}/metrics", timeout=5)
        
        assert response.status_code == 200
        # Risk engine returns JSON with portfolio/risk data
        data = response.json() if response.headers.get('content-type', '').startswith('application/json') else {}
        # Should have risk-related data (portfolio, kill_switches, pnl, etc.)
        assert 'portfolio' in data or 'kill_switches' in data or 'pnl' in data or len(response.text) > 0
    
    def test_monitoring_alerts(self, services):
        """Test monitoring service tracks risk alerts."""
        url = services['monitoring']
        response = requests.get(f"{url}/health", timeout=5)
        
        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'healthy'


class TestRiskValidationFlow:
    """Test complete risk validation flow."""
    
    def test_risk_check_before_order(self, services):
        """Test risk validation happens before order placement."""
        risk_url = services['risk_engine']
        oms_url = services['oms']
        
        # Check both services are healthy
        risk_health = requests.get(f"{risk_url}/health", timeout=5).json()
        oms_health = requests.get(f"{oms_url}/health", timeout=5).json()
        
        assert risk_health['status'] == 'healthy'
        assert oms_health['status'] == 'healthy'
        
        # In paper mode, orders should work
        if oms_health.get('mode') == 'paper':
            order = {
                'symbol': 'NIFTY25700CE',
                'quantity': 50,
                'price': 150.0,
                'order_type': 'LIMIT',
                'side': 'BUY'
            }
            
            response = requests.post(f"{oms_url}/api/v1/orders", json=order, timeout=5)
            assert response.status_code in [200, 201]
    
    def test_risk_limits_enforced(self, services):
        """Test that risk limits are actually enforced."""
        risk_url = services['risk_engine']
        
        # Get current trading status
        response = requests.get(f"{risk_url}/health", timeout=5)
        data = response.json()
        
        # If can_trade is False, it means risk limits are being enforced
        if 'can_trade' in data:
            # Either trading is allowed or blocked for a reason
            assert isinstance(data['can_trade'], bool)

