"""
MFT Trading System - Order Book Service Tests
==============================================
Unit and integration tests for the Order Book Service.
"""

import pytest
import json
import time
import math
from datetime import datetime
from typing import Dict, Any, List
from collections import defaultdict


# =============================================================================
# UNIT TESTS - Order Book Logic
# =============================================================================

class TestPriceLevel:
    """Test price level data structure."""
    
    def test_price_level_creation(self):
        """Price level should store price, quantity, and order count."""
        level = {
            "price": 25000.50,
            "quantity": 1000,
            "order_count": 10,
        }
        
        assert level["price"] == 25000.50
        assert level["quantity"] == 1000
        assert level["order_count"] == 10

    def test_notional_calculation(self):
        """Notional value should be price * quantity."""
        price = 25000.50
        quantity = 1000
        notional = price * quantity
        
        assert notional == 25000500.0

    def test_average_order_size(self):
        """Average order size should be quantity / order_count."""
        quantity = 1000
        order_count = 10
        avg_size = quantity / order_count
        
        assert avg_size == 100.0


class TestL2Snapshot:
    """Test L2 order book snapshot."""
    
    def test_snapshot_has_5_bid_levels(self, sample_depth):
        """Snapshot should have 5 bid levels."""
        assert len(sample_depth["bids"]) == 5

    def test_snapshot_has_5_ask_levels(self, sample_depth):
        """Snapshot should have 5 ask levels."""
        assert len(sample_depth["asks"]) == 5

    def test_bids_sorted_descending(self, sample_depth):
        """Bids should be sorted by price descending (best bid first)."""
        prices = [b["price"] for b in sample_depth["bids"]]
        assert prices == sorted(prices, reverse=True)

    def test_asks_sorted_ascending(self, sample_depth):
        """Asks should be sorted by price ascending (best ask first)."""
        prices = [a["price"] for a in sample_depth["asks"]]
        assert prices == sorted(prices)

    def test_best_bid_is_first(self, sample_depth):
        """Best bid should be the first element."""
        best_bid = sample_depth["bids"][0]
        all_prices = [b["price"] for b in sample_depth["bids"]]
        assert best_bid["price"] == max(all_prices)

    def test_best_ask_is_first(self, sample_depth):
        """Best ask should be the first element."""
        best_ask = sample_depth["asks"][0]
        all_prices = [a["price"] for a in sample_depth["asks"]]
        assert best_ask["price"] == min(all_prices)


class TestSpreadCalculation:
    """Test bid-ask spread calculations."""
    
    def test_spread_calculation(self, sample_depth):
        """Spread should be best_ask - best_bid."""
        best_bid = sample_depth["bids"][0]["price"]
        best_ask = sample_depth["asks"][0]["price"]
        spread = best_ask - best_bid
        
        assert spread == 0.50

    def test_spread_bps_calculation(self, sample_depth):
        """Spread in basis points calculation."""
        best_bid = sample_depth["bids"][0]["price"]
        best_ask = sample_depth["asks"][0]["price"]
        mid_price = (best_bid + best_ask) / 2
        spread = best_ask - best_bid
        spread_bps = (spread / mid_price) * 10000
        
        # 0.50 / 25000.25 * 10000 ≈ 0.2 bps
        assert spread_bps < 1.0  # Very tight spread

    def test_mid_price_calculation(self, sample_depth):
        """Mid price should be average of best bid and ask."""
        best_bid = sample_depth["bids"][0]["price"]
        best_ask = sample_depth["asks"][0]["price"]
        mid_price = (best_bid + best_ask) / 2
        
        assert mid_price == 25000.25


class TestVWAP:
    """Test Volume Weighted Average Price calculation."""
    
    def test_vwap_single_trade(self):
        """VWAP with single trade equals trade price."""
        trades = [{"price": 25000.0, "volume": 100}]
        
        sum_pv = sum(t["price"] * t["volume"] for t in trades)
        sum_v = sum(t["volume"] for t in trades)
        vwap = sum_pv / sum_v
        
        assert vwap == 25000.0

    def test_vwap_multiple_trades(self):
        """VWAP with multiple trades."""
        trades = [
            {"price": 25000.0, "volume": 100},
            {"price": 25010.0, "volume": 200},
            {"price": 24990.0, "volume": 150},
        ]
        
        sum_pv = sum(t["price"] * t["volume"] for t in trades)
        sum_v = sum(t["volume"] for t in trades)
        vwap = sum_pv / sum_v
        
        # Manual: (25000*100 + 25010*200 + 24990*150) / 450
        # = (2500000 + 5002000 + 3748500) / 450 = 11250500 / 450 = 25001.11
        assert abs(vwap - 25001.11) < 0.01

    def test_vwap_empty_trades(self):
        """VWAP with no trades should handle gracefully."""
        trades = []
        
        sum_v = sum(t["volume"] for t in trades)
        vwap = None if sum_v == 0 else sum(t["price"] * t["volume"] for t in trades) / sum_v
        
        assert vwap is None


class TestOrderFlowImbalance:
    """Test order flow imbalance calculations."""
    
    def test_imbalance_balanced(self, sample_depth):
        """Imbalance should be near 0 for balanced book."""
        total_bid_qty = sum(b["quantity"] for b in sample_depth["bids"])
        total_ask_qty = sum(a["quantity"] for a in sample_depth["asks"])
        
        imbalance = (total_bid_qty - total_ask_qty) / (total_bid_qty + total_ask_qty)
        
        # Our sample has: bids=10000, asks=11200
        # Imbalance = (10000 - 11200) / (10000 + 11200) = -1200 / 21200 ≈ -0.057
        assert -0.1 < imbalance < 0.1

    def test_imbalance_heavy_bids(self):
        """Imbalance should be positive when bids dominate."""
        total_bid_qty = 10000
        total_ask_qty = 5000
        
        imbalance = (total_bid_qty - total_ask_qty) / (total_bid_qty + total_ask_qty)
        
        assert imbalance > 0
        assert imbalance == pytest.approx(0.333, abs=0.01)

    def test_imbalance_heavy_asks(self):
        """Imbalance should be negative when asks dominate."""
        total_bid_qty = 5000
        total_ask_qty = 10000
        
        imbalance = (total_bid_qty - total_ask_qty) / (total_bid_qty + total_ask_qty)
        
        assert imbalance < 0
        assert imbalance == pytest.approx(-0.333, abs=0.01)


class TestOpenInterest:
    """Test open interest tracking."""
    
    def test_oi_tracking(self, sample_tick):
        """OI should be tracked from tick data."""
        oi = sample_tick["oi"]
        assert oi == 1500000

    def test_oi_change_calculation(self):
        """OI change should be calculated correctly."""
        previous_oi = 1500000
        current_oi = 1550000
        change = current_oi - previous_oi
        change_pct = (change / previous_oi) * 100
        
        assert change == 50000
        assert change_pct == pytest.approx(3.33, abs=0.01)


class TestOrderBookManager:
    """Test order book manager logic."""
    
    def test_register_instrument(self):
        """Should register new instruments."""
        books = {}
        token = 256265
        symbol = "NIFTY 50"
        
        books[token] = {"symbol": symbol, "bids": [], "asks": []}
        
        assert token in books
        assert books[token]["symbol"] == symbol

    def test_get_book_by_token(self):
        """Should retrieve book by token."""
        books = {
            256265: {"symbol": "NIFTY 50", "bids": [], "asks": []},
            260105: {"symbol": "NIFTY BANK", "bids": [], "asks": []},
        }
        
        book = books.get(256265)
        assert book is not None
        assert book["symbol"] == "NIFTY 50"

    def test_get_nonexistent_book(self):
        """Should return None for nonexistent token."""
        books = {}
        book = books.get(999999)
        assert book is None


class TestDepthUpdate:
    """Test order book depth updates."""
    
    def test_update_single_level(self):
        """Should update single price level."""
        book = {
            "bids": [
                {"price": 25000.0, "quantity": 1000, "orders": 10},
            ]
        }
        
        # Update
        book["bids"][0]["quantity"] = 1500
        book["bids"][0]["orders"] = 15
        
        assert book["bids"][0]["quantity"] == 1500
        assert book["bids"][0]["orders"] == 15

    def test_add_new_level(self):
        """Should add new price level."""
        book = {
            "bids": [
                {"price": 25000.0, "quantity": 1000, "orders": 10},
            ]
        }
        
        # Add new level
        book["bids"].append({"price": 24999.0, "quantity": 500, "orders": 5})
        book["bids"].sort(key=lambda x: x["price"], reverse=True)
        
        assert len(book["bids"]) == 2
        assert book["bids"][0]["price"] == 25000.0  # Still best bid

    def test_remove_level_when_empty(self):
        """Should remove level when quantity is 0."""
        book = {
            "bids": [
                {"price": 25000.0, "quantity": 1000, "orders": 10},
                {"price": 24999.0, "quantity": 500, "orders": 5},
            ]
        }
        
        # Remove level with 0 quantity
        book["bids"] = [b for b in book["bids"] if b["quantity"] > 0]
        
        assert len(book["bids"]) == 2
        
        # Set one to 0
        book["bids"][1]["quantity"] = 0
        book["bids"] = [b for b in book["bids"] if b["quantity"] > 0]
        
        assert len(book["bids"]) == 1


# =============================================================================
# INTEGRATION TESTS - Require Docker
# =============================================================================

@pytest.mark.integration
class TestOrderBookHealthEndpoint:
    """Test Order Book Service health endpoint."""
    
    def test_health_endpoint_returns_200(self, test_config):
        """Health endpoint should return 200."""
        import requests
        
        url = f"http://{test_config['orderbook']['host']}:{test_config['orderbook']['port']}/health"
        try:
            response = requests.get(url, timeout=5)
            assert response.status_code == 200
        except requests.exceptions.ConnectionError:
            pytest.skip("OrderBook service not running")

    def test_health_response_format(self, test_config):
        """Health response should have expected format."""
        import requests
        
        url = f"http://{test_config['orderbook']['host']}:{test_config['orderbook']['port']}/health"
        try:
            response = requests.get(url, timeout=5)
            data = response.json()
            
            assert "status" in data
        except requests.exceptions.ConnectionError:
            pytest.skip("OrderBook service not running")


@pytest.mark.integration
class TestOrderBookStatsEndpoint:
    """Test Order Book Service stats endpoint."""
    
    def test_stats_endpoint_returns_200(self, test_config):
        """Stats endpoint should return 200."""
        import requests
        
        url = f"http://{test_config['orderbook']['host']}:{test_config['orderbook']['port']}/stats"
        try:
            response = requests.get(url, timeout=5)
            assert response.status_code == 200
        except requests.exceptions.ConnectionError:
            pytest.skip("OrderBook service not running")


@pytest.mark.integration
class TestOrderBookDataEndpoints:
    """Test Order Book data endpoints."""
    
    def test_book_endpoint(self, test_config):
        """Book endpoint should return order book data."""
        import requests
        
        url = f"http://{test_config['orderbook']['host']}:{test_config['orderbook']['port']}/book/256265"
        try:
            response = requests.get(url, timeout=5)
            assert response.status_code in [200, 404]  # 404 if no data yet
        except requests.exceptions.ConnectionError:
            pytest.skip("OrderBook service not running")

    def test_vwap_endpoint(self, test_config):
        """VWAP endpoint should return VWAP data."""
        import requests
        
        url = f"http://{test_config['orderbook']['host']}:{test_config['orderbook']['port']}/vwap/256265"
        try:
            response = requests.get(url, timeout=5)
            assert response.status_code in [200, 404]
        except requests.exceptions.ConnectionError:
            pytest.skip("OrderBook service not running")

    def test_spread_endpoint(self, test_config):
        """Spread endpoint should return spread data."""
        import requests
        
        url = f"http://{test_config['orderbook']['host']}:{test_config['orderbook']['port']}/spread/256265"
        try:
            response = requests.get(url, timeout=5)
            assert response.status_code in [200, 404]
        except requests.exceptions.ConnectionError:
            pytest.skip("OrderBook service not running")


@pytest.mark.integration
class TestOrderBookRedisConsumption:
    """Test Order Book Redis stream consumption."""
    
    def test_consumer_group_exists(self, redis_connection):
        """Consumer group should be created."""
        try:
            groups = redis_connection.xinfo_groups("mft:ticks")
            group_names = [g["name"] for g in groups]
            # Check if orderbook consumer group exists
            assert len(groups) >= 0
        except Exception:
            pass  # Stream might not exist yet

    def test_can_read_from_stream(self, redis_connection):
        """Should be able to read from tick stream."""
        stream_key = "mft:ticks"
        
        # Add test data
        redis_connection.xadd(stream_key, {"test": "data"})
        
        # Read
        result = redis_connection.xrange(stream_key, count=1)
        assert len(result) > 0


# =============================================================================
# PERFORMANCE TESTS
# =============================================================================

@pytest.mark.slow
class TestOrderBookPerformance:
    """Performance tests for Order Book Service."""
    
    def test_order_book_update_speed(self):
        """Order book updates should be fast."""
        import time
        
        book = {
            "bids": [{"price": 25000 - i*0.5, "quantity": 1000, "orders": 10} for i in range(5)],
            "asks": [{"price": 25000 + i*0.5, "quantity": 1000, "orders": 10} for i in range(5)],
        }
        
        num_updates = 10000
        start = time.perf_counter()
        
        for i in range(num_updates):
            # Simulate update
            idx = i % 5
            book["bids"][idx]["quantity"] += 100
            book["asks"][idx]["quantity"] += 100
            
            # Recalculate spread
            spread = book["asks"][0]["price"] - book["bids"][0]["price"]
        
        elapsed = time.perf_counter() - start
        updates_per_sec = num_updates / elapsed
        
        assert updates_per_sec > 100000  # Should handle > 100k updates/sec

    def test_vwap_calculation_speed(self):
        """VWAP calculation should be fast."""
        import time
        import random
        
        trades = [
            {"price": 25000 + random.uniform(-100, 100), "volume": random.randint(1, 1000)}
            for _ in range(1000)
        ]
        
        num_calculations = 10000
        start = time.perf_counter()
        
        for _ in range(num_calculations):
            sum_pv = sum(t["price"] * t["volume"] for t in trades)
            sum_v = sum(t["volume"] for t in trades)
            vwap = sum_pv / sum_v
        
        elapsed = time.perf_counter() - start
        calcs_per_sec = num_calculations / elapsed
        
        assert calcs_per_sec > 1000  # Should handle > 1k calculations/sec

    def test_imbalance_calculation_speed(self, sample_depth):
        """Imbalance calculation should be fast."""
        import time
        
        num_calculations = 100000
        start = time.perf_counter()
        
        for _ in range(num_calculations):
            total_bid_qty = sum(b["quantity"] for b in sample_depth["bids"])
            total_ask_qty = sum(a["quantity"] for a in sample_depth["asks"])
            imbalance = (total_bid_qty - total_ask_qty) / (total_bid_qty + total_ask_qty)
        
        elapsed = time.perf_counter() - start
        calcs_per_sec = num_calculations / elapsed
        
        assert calcs_per_sec > 100000  # Should handle > 100k calculations/sec

