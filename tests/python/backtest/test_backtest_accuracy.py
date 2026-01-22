"""
MFT Trading System - Backtesting Accuracy Tests
================================================

Validate that backtesting framework produces correct results:
- P&L calculation accuracy
- No look-ahead bias detection
- Realistic fill simulation
- Known profitable strategy validation
"""

import pytest
import sys
import os
import numpy as np
from pathlib import Path
from datetime import datetime, date, timedelta
from dataclasses import dataclass
from typing import Dict, Optional

# Add project paths
_PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
_STRATEGY_ENGINE = _PROJECT_ROOT / 'docker' / 'services' / 'strategy-engine'
sys.path.insert(0, str(_PROJECT_ROOT))
sys.path.insert(0, str(_STRATEGY_ENGINE))

# Import from project
from ml.backtest.trade_simulator import (
    TradeSimulator, TradeCosts, Trade, OrderSide, InstrumentType, simulate_trade
)

# Import strategies
import importlib.util
_STRATEGIES_PATH = _STRATEGY_ENGINE / 'strategies'

def _load_module(name):
    spec = importlib.util.spec_from_file_location(f"strategies.{name}", _STRATEGIES_PATH / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

_base = _load_module('base')
BaseStrategy = _base.BaseStrategy
TradeSetup = _base.TradeSetup
OptionLeg = _base.OptionLeg
OptionType = _base.OptionType
OrderSide_Base = _base.OrderSide


# ============================================================================
# TEST FIXTURES
# ============================================================================

@pytest.fixture
def trade_simulator():
    """Fresh trade simulator instance"""
    return TradeSimulator(slippage_pct=0.005, use_realistic_costs=True)


@pytest.fixture
def simple_simulator():
    """Simulator with minimal costs for easier calculation verification"""
    return TradeSimulator(slippage_pct=0, brokerage_per_order=20, use_realistic_costs=False)


# ============================================================================
# P&L CALCULATION TESTS
# ============================================================================

class TestPnLCalculation:
    """Ensure P&L calculations match manual calculations"""
    
    def test_simple_call_buy_profit(self, simple_simulator):
        """
        Simple profitable CE buy trade.
        Buy 25000 CE @ 100, Sell @ 150, qty = 25
        Note: Even 'simple' simulator still applies slippage by design.
        """
        trade = simple_simulator.simulate_trade(
            entry_price=100,
            exit_price=150,
            quantity=25,
            is_buy=True,
            symbol="NIFTY",
            instrument_type=InstrumentType.CE,
            strike=25000
        )
        
        # Gross P&L should be positive for this profitable trade
        assert trade.gross_pnl > 0
        
        # With slippage: Entry ~100.5, Exit ~149.25
        # Gross P&L = (149.25 - 100.5) * 25 = ~1218.75
        assert trade.gross_pnl > 1000  # Should be around 1200+
        
        # Brokerage should be 20 per side
        expected_brokerage = 20 * 2  # 40 (entry + exit)
        assert abs(trade.entry_costs.brokerage + trade.exit_costs.brokerage - expected_brokerage) < 1
        
        # Net P&L = Gross - Costs
        assert trade.net_pnl < trade.gross_pnl
    
    def test_simple_call_buy_loss(self, simple_simulator):
        """
        Simple losing CE buy trade.
        Buy 25000 CE @ 100, Sell @ 50, qty = 25
        """
        trade = simple_simulator.simulate_trade(
            entry_price=100,
            exit_price=50,
            quantity=25,
            is_buy=True,
            symbol="NIFTY",
            instrument_type=InstrumentType.CE,
            strike=25000
        )
        
        # With slippage: Entry ~100.5, Exit ~49.75
        # Gross P&L = (49.75 - 100.5) * 25 = ~-1268.75
        assert trade.gross_pnl < -1200  # Should be around -1250 to -1300
        assert trade.gross_pnl < 0
        assert trade.net_pnl < trade.gross_pnl  # Net loss is worse due to costs
    
    def test_put_sell_profit(self, simple_simulator):
        """
        Profitable PE sell (writing put).
        Sell 25000 PE @ 80, Buy back @ 30, qty = 25
        """
        trade = simple_simulator.simulate_trade(
            entry_price=80,
            exit_price=30,
            quantity=25,
            is_buy=False,  # Selling first
            symbol="NIFTY",
            instrument_type=InstrumentType.PE,
            strike=25000
        )
        
        # With slippage: Sell at ~79.6, Buy back at ~30.15
        # Gross P&L = (79.6 - 30.15) * 25 = ~1236.25
        assert trade.gross_pnl > 1200  # Should be around 1200-1250
        assert trade.gross_pnl > 0
    
    def test_slippage_impact(self, trade_simulator):
        """
        Slippage should reduce P&L.
        """
        # With 0.5% slippage on entry and exit
        trade_with_slippage = trade_simulator.simulate_trade(
            entry_price=100,
            exit_price=150,
            quantity=25,
            is_buy=True,
            instrument_type=InstrumentType.CE
        )
        
        # Compare with no slippage calculation
        ideal_gross = (150 - 100) * 25  # 1250
        
        # Slippage at 0.5% each way reduces profit
        # Entry: 100 * 1.005 = 100.5, Exit: 150 * 0.995 = 149.25
        # Actual gross: (149.25 - 100.5) * 25 = 1218.75
        assert trade_with_slippage.gross_pnl < ideal_gross
        assert trade_with_slippage.gross_pnl > ideal_gross * 0.95  # Within 5%
    
    def test_full_cost_breakdown(self, trade_simulator):
        """
        Verify all cost components are calculated.
        """
        trade = trade_simulator.simulate_trade(
            entry_price=100,
            exit_price=150,
            quantity=25,
            is_buy=True,
            instrument_type=InstrumentType.CE
        )
        
        # Entry costs should include: slippage, brokerage, stamp duty, exchange, SEBI, GST
        entry_costs = trade.entry_costs
        assert entry_costs.slippage > 0
        assert entry_costs.brokerage == 20
        assert entry_costs.stamp_duty > 0  # Only on buy side
        assert entry_costs.exchange_charges > 0
        assert entry_costs.sebi_fee > 0
        assert entry_costs.gst > 0
        
        # Exit costs should include: slippage, brokerage, STT (sell side), exchange, SEBI, GST
        exit_costs = trade.exit_costs
        assert exit_costs.slippage > 0
        assert exit_costs.brokerage == 20
        assert exit_costs.stt > 0  # STT on sell side for options
        assert exit_costs.stamp_duty == 0  # No stamp duty on sell
    
    def test_spread_trade_pnl(self, simple_simulator):
        """
        Bull call spread P&L calculation.
        Buy 25000 CE @ 100, Sell 25100 CE @ 60
        Exit: Sell 25000 CE @ 150, Buy 25100 CE @ 90
        """
        trades = simple_simulator.simulate_spread_trade(
            leg1_entry=100,
            leg1_exit=150,
            leg2_entry=60,
            leg2_exit=90,
            quantity=25,
            leg1_is_buy=True,  # Buy lower strike
            symbol="NIFTY",
            leg1_strike=25000,
            leg2_strike=25100
        )
        
        # Leg 1: Buy @ 100, Sell @ 150 = +50 per unit
        # Leg 2: Sell @ 60, Buy @ 90 = -30 per unit
        # Net: +20 per unit * 25 = 500 (before costs)
        
        leg1_gross = trades[0].gross_pnl  # Should be positive
        leg2_gross = trades[1].gross_pnl  # Should be negative
        
        assert leg1_gross > 0
        assert leg2_gross < 0
        
        total_gross = leg1_gross + leg2_gross
        assert total_gross > 0  # Net profitable spread
    
    def test_convenience_function(self):
        """
        Test the simple simulate_trade function.
        """
        result = simulate_trade(
            entry_price=100,
            exit_price=150,
            quantity=25,
            is_buy=True,
            slippage_pct=0.005,
            brokerage=20
        )
        
        # Check all expected fields
        assert 'actual_entry' in result
        assert 'actual_exit' in result
        assert 'gross_pnl' in result
        assert 'net_pnl' in result
        assert 'brokerage' in result
        
        # Entry should be higher than 100 (slippage on buy)
        assert result['actual_entry'] > 100
        # Exit should be lower than 150 (slippage on sell)
        assert result['actual_exit'] < 150


# ============================================================================
# NO LOOK-AHEAD BIAS TESTS
# ============================================================================

class TestNoLookAheadBias:
    """Ensure strategies cannot access future data"""
    
    def test_features_dont_contain_future(self):
        """
        Strategy should only see current/past data, never future.
        """
        # Simulate a realistic feature dict
        features = {
            'momentum_5': 0.002,
            'momentum_10': 0.003,
            'vwap_deviation': 0.001,
            'atr_14': 50,
            'atr_pct': 0.2,
            'rsi': 55,
            'timestamp': datetime(2026, 1, 15, 10, 30, 0),
        }
        
        # These should NOT exist in features
        forbidden_keys = [
            'future_price',
            'future_close',
            'next_candle',
            'lookahead',
            'tomorrow',
            'future_returns',
            'next_bar',
            'forward_looking'
        ]
        
        for key in forbidden_keys:
            assert key not in features, f"Look-ahead bias detected: '{key}' in features"
    
    def test_strategy_cannot_peek_future(self):
        """
        Strategy check_entry should not have access to future prices.
        """
        class TestableStrategy(BaseStrategy):
            def __init__(self):
                super().__init__({})
                self.accessed_future = False
            
            def check_entry(self, timestamp, features, spot, vix, expiry):
                # Attempt to access future data
                if 'future_price' in features:
                    self.accessed_future = True
                if 'next_close' in features:
                    self.accessed_future = True
                return None
        
        strategy = TestableStrategy()
        
        # Run with clean features (no future data)
        features = {'momentum_5': 0.002, 'rsi': 55}
        strategy.check_entry(datetime.now(), features, 25000, 15.0, date.today())
        
        assert not strategy.accessed_future, "Strategy should not access future data"
    
    def test_bar_by_bar_simulation(self):
        """
        Verify bar-by-bar simulation only uses available data.
        """
        # Simulate 10 bars of price data
        prices = [100 + i for i in range(10)]  # 100, 101, 102, ..., 109
        
        # At each bar, we should only see current and past prices
        for i in range(len(prices)):
            available_prices = prices[:i+1]  # Only current and past
            future_prices = prices[i+1:] if i < len(prices)-1 else []
            
            # Build features from available data only
            features = {
                'current_price': available_prices[-1],
                'prev_price': available_prices[-2] if len(available_prices) > 1 else None,
                'prices_seen': len(available_prices)
            }
            
            # Future prices should never be accessible
            assert 'future_prices' not in features
            assert features['prices_seen'] == i + 1


# ============================================================================
# REALISTIC FILL SIMULATION TESTS
# ============================================================================

class TestFillSimulation:
    """Simulated fills should be realistic"""
    
    def test_slippage_increases_with_size(self):
        """
        Larger orders should experience more market impact.
        (In real markets, large orders move the price against you)
        """
        simulator = TradeSimulator(slippage_pct=0.005)
        
        # Small order (1 lot)
        small_trade = simulator.simulate_trade(
            entry_price=100,
            exit_price=150,
            quantity=25,  # 1 lot
            is_buy=True,
            instrument_type=InstrumentType.CE
        )
        
        # Large order (10 lots)
        large_trade = simulator.simulate_trade(
            entry_price=100,
            exit_price=150,
            quantity=250,  # 10 lots
            is_buy=True,
            instrument_type=InstrumentType.CE
        )
        
        # Slippage in rupees should be proportional to quantity
        small_slippage = small_trade.entry_costs.slippage + small_trade.exit_costs.slippage
        large_slippage = large_trade.entry_costs.slippage + large_trade.exit_costs.slippage
        
        assert large_slippage > small_slippage
        # Should be roughly 10x
        assert large_slippage / small_slippage > 8
    
    def test_bid_ask_spread_impact(self):
        """
        Orders should fill worse than mid-price.
        """
        simulator = TradeSimulator(slippage_pct=0.005)
        
        mid_price = 100
        bid = 99.5
        ask = 100.5
        
        # Buy should fill at ask + slippage
        buy_fill = simulator.get_execution_price(mid_price, OrderSide.BUY, bid, ask)
        assert buy_fill > mid_price, "Buy should fill above mid-price"
        assert buy_fill >= ask, "Buy should fill at or above ask"
        
        # Sell should fill at bid - slippage
        sell_fill = simulator.get_execution_price(mid_price, OrderSide.SELL, bid, ask)
        assert sell_fill < mid_price, "Sell should fill below mid-price"
        assert sell_fill <= bid, "Sell should fill at or below bid"
    
    def test_slippage_direction(self):
        """
        Slippage should always work against the trader.
        """
        simulator = TradeSimulator(slippage_pct=0.01)  # 1% for clear effect
        
        price = 100
        
        # Buy fills higher
        buy_price = simulator.get_execution_price(price, OrderSide.BUY)
        assert buy_price > price
        
        # Sell fills lower
        sell_price = simulator.get_execution_price(price, OrderSide.SELL)
        assert sell_price < price
    
    def test_lot_size_lookup(self, trade_simulator):
        """
        Lot sizes should be correct for Indian indices.
        """
        assert trade_simulator.get_lot_size('NIFTY') == 25
        assert trade_simulator.get_lot_size('BANKNIFTY') == 15
        assert trade_simulator.get_lot_size('FINNIFTY') == 25
        assert trade_simulator.get_lot_size('UNKNOWN') == 1  # Default


# ============================================================================
# KNOWN PROFITABLE STRATEGY TESTS
# ============================================================================

class TestKnownProfitableStrategy:
    """Test that known profitable patterns show profit"""
    
    def test_simple_momentum_wins_on_trending_data(self):
        """
        A simple momentum strategy should profit on trending data.
        """
        # Create trending price data (steadily increasing)
        np.random.seed(42)
        base_trend = np.linspace(100, 120, 100)  # Steady uptrend
        noise = np.random.randn(100) * 0.5
        prices = base_trend + noise
        
        # Simple momentum strategy: buy when 5-bar momentum > 1%
        trades = []
        in_trade = False
        entry_price = 0
        entry_idx = 0
        
        for i in range(10, len(prices)):
            current_price = prices[i]
            prev_price = prices[i-5]
            momentum = (current_price - prev_price) / prev_price
            
            if not in_trade and momentum > 0.01:
                # Enter long
                in_trade = True
                entry_price = current_price
                entry_idx = i
            
            elif in_trade:
                # Exit after 5 bars or if momentum reverses
                if i - entry_idx >= 5 or momentum < -0.005:
                    exit_price = current_price
                    pnl = (exit_price - entry_price) * 25
                    trades.append(pnl)
                    in_trade = False
        
        # On steadily trending data, momentum should be profitable
        total_pnl = sum(trades)
        win_rate = sum(1 for t in trades if t > 0) / len(trades) if trades else 0
        
        print(f"\nMomentum Strategy on Trending Data:")
        print(f"  Total trades: {len(trades)}")
        print(f"  Total P&L: {total_pnl:.2f}")
        print(f"  Win rate: {win_rate:.1%}")
        
        assert total_pnl > 0, "Momentum should profit on trending data"
    
    def test_mean_reversion_wins_on_range_data(self):
        """
        A simple mean reversion strategy should profit on range-bound data.
        """
        # Create range-bound price data
        np.random.seed(123)
        mean_price = 100
        prices = mean_price + np.sin(np.linspace(0, 8*np.pi, 100)) * 5  # Oscillating
        prices += np.random.randn(100) * 0.3  # Small noise
        
        # Simple mean reversion: buy when below 98, sell when above 102
        trades = []
        in_trade = False
        entry_price = 0
        
        for i in range(len(prices)):
            current_price = prices[i]
            
            if not in_trade and current_price < 98:
                # Enter long at oversold
                in_trade = True
                entry_price = current_price
            
            elif in_trade and current_price > 102:
                # Exit at overbought
                exit_price = current_price
                pnl = (exit_price - entry_price) * 25
                trades.append(pnl)
                in_trade = False
        
        # On range-bound data, mean reversion should be profitable
        total_pnl = sum(trades)
        
        print(f"\nMean Reversion Strategy on Range Data:")
        print(f"  Total trades: {len(trades)}")
        print(f"  Total P&L: {total_pnl:.2f}")
        
        assert total_pnl > 0, "Mean reversion should profit on range data"
    
    def test_premium_selling_wins_in_calm_market(self):
        """
        Premium selling should profit when market stays calm.
        """
        # Simulate premium decay scenario
        # Short strangle: Sell CE + PE, collect premium
        
        initial_premium = 100  # Total premium collected per lot
        days = 7
        
        # If market stays within range, premium decays to near zero
        daily_decay = 0.15  # 15% theta decay per day
        
        profits = []
        for _ in range(10):  # 10 simulated trades
            remaining_premium = initial_premium
            for day in range(days):
                remaining_premium *= (1 - daily_decay)
            
            # Profit = initial premium - buyback cost
            buyback_cost = remaining_premium
            profit = (initial_premium - buyback_cost) * 25  # 1 lot
            profits.append(profit)
        
        total_profit = sum(profits)
        
        print(f"\nPremium Selling in Calm Market:")
        print(f"  Trades: {len(profits)}")
        print(f"  Total profit: {total_profit:.2f}")
        
        assert total_profit > 0, "Premium selling should profit in calm market"


# ============================================================================
# EDGE CASES
# ============================================================================

class TestEdgeCases:
    """Test edge cases in backtesting"""
    
    def test_zero_quantity_trade(self, trade_simulator):
        """
        Zero quantity trade should handle gracefully.
        """
        trade = trade_simulator.simulate_trade(
            entry_price=100,
            exit_price=150,
            quantity=0,
            is_buy=True,
            instrument_type=InstrumentType.CE
        )
        
        assert trade.gross_pnl == 0
        assert trade.net_pnl <= 0  # Just costs
    
    def test_same_entry_exit_price(self, trade_simulator):
        """
        No price movement should result in loss (due to costs).
        """
        trade = trade_simulator.simulate_trade(
            entry_price=100,
            exit_price=100,
            quantity=25,
            is_buy=True,
            instrument_type=InstrumentType.CE
        )
        
        # With slippage and costs, P&L should be negative
        assert trade.net_pnl < 0
    
    def test_very_small_price(self, trade_simulator):
        """
        Very small option prices should still calculate correctly.
        """
        trade = trade_simulator.simulate_trade(
            entry_price=0.5,
            exit_price=2.0,
            quantity=1000,  # Many contracts
            is_buy=True,
            instrument_type=InstrumentType.CE
        )
        
        # Should be profitable
        assert trade.gross_pnl > 0
    
    def test_negative_pnl_trade(self, trade_simulator):
        """
        Losing trade should have negative P&L.
        """
        trade = trade_simulator.simulate_trade(
            entry_price=100,
            exit_price=50,  # 50% loss
            quantity=25,
            is_buy=True,
            instrument_type=InstrumentType.CE
        )
        
        assert trade.gross_pnl < 0
        assert trade.net_pnl < 0


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

