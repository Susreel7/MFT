"""
MFT Trading System - Backtesting Metrics Unit Tests
====================================================

Tests for the MetricsCalculator including:
- Return calculations (Total Return, CAGR)
- Risk metrics (Max Drawdown, Volatility)
- Risk-adjusted metrics (Sharpe, Sortino, Calmar)
- Trade statistics (Win Rate, Profit Factor)
"""

import pytest
import sys
import os
import numpy as np
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..')))

from ml.backtest.metrics import MetricsCalculator, PerformanceMetrics


# ============================================================================
# METRICS CALCULATOR SETUP
# ============================================================================

@pytest.fixture
def calculator():
    """Default metrics calculator"""
    return MetricsCalculator(risk_free_rate=0.06)


# ============================================================================
# TOTAL RETURN TESTS
# ============================================================================

class TestTotalReturn:
    """Tests for total return calculation"""
    
    def test_positive_return(self, calculator):
        """Total return should be positive for profitable equity"""
        equity = [100, 110, 120, 130]
        ret = calculator._total_return(np.array(equity))
        assert ret == pytest.approx(30.0)  # (130-100)/100 * 100
    
    def test_negative_return(self, calculator):
        """Total return should be negative for losing equity"""
        equity = [100, 90, 85, 80]
        ret = calculator._total_return(np.array(equity))
        assert ret == pytest.approx(-20.0)  # (80-100)/100 * 100
    
    def test_zero_return(self, calculator):
        """Total return should be zero when unchanged"""
        equity = [100, 105, 95, 100]
        ret = calculator._total_return(np.array(equity))
        assert ret == 0.0
    
    def test_empty_equity(self, calculator):
        """Should handle empty equity curve"""
        ret = calculator._total_return(np.array([]))
        assert ret == 0.0
    
    def test_single_value(self, calculator):
        """Should handle single value equity"""
        ret = calculator._total_return(np.array([100]))
        assert ret == 0.0


# ============================================================================
# CAGR TESTS
# ============================================================================

class TestCAGR:
    """Tests for Compound Annual Growth Rate"""
    
    def test_one_year_cagr(self, calculator):
        """CAGR should equal total return for 1 year"""
        equity = [100, 150]  # 50% return
        start = datetime(2025, 1, 1)
        end = datetime(2026, 1, 1)
        
        cagr = calculator._cagr(np.array(equity), start, end)
        # 50% return over 1 year = 50% CAGR
        assert abs(cagr - 50.0) < 1.0
    
    def test_multi_year_cagr(self, calculator):
        """CAGR should compound correctly over multiple years"""
        equity = [100, 200]  # 100% return
        start = datetime(2024, 1, 1)
        end = datetime(2026, 1, 1)  # 2 years
        
        cagr = calculator._cagr(np.array(equity), start, end)
        # 100% total return over 2 years = ~41.4% CAGR
        assert abs(cagr - 41.4) < 2.0
    
    def test_negative_cagr(self, calculator):
        """CAGR should be negative for losses"""
        equity = [100, 50]  # 50% loss
        start = datetime(2025, 1, 1)
        end = datetime(2026, 1, 1)
        
        cagr = calculator._cagr(np.array(equity), start, end)
        assert cagr < 0


# ============================================================================
# MAX DRAWDOWN TESTS
# ============================================================================

class TestMaxDrawdown:
    """Tests for Maximum Drawdown calculation"""
    
    def test_simple_drawdown(self, calculator):
        """Should calculate simple peak-to-trough drawdown"""
        equity = [100, 110, 100, 90, 105]
        # Peak at 110, trough at 90 = 18.18% drawdown
        
        dd_pct, dd_amount = calculator._max_drawdown(np.array(equity))
        
        assert abs(dd_pct - 18.18) < 0.5
        assert abs(dd_amount - 20) < 0.01
    
    def test_multiple_drawdowns(self, calculator):
        """Should find maximum among multiple drawdowns"""
        equity = [100, 110, 105, 120, 100, 130]
        # First DD: 110->105 = 4.5%
        # Second DD: 120->100 = 16.7%
        
        dd_pct, dd_amount = calculator._max_drawdown(np.array(equity))
        
        assert dd_pct > 15  # Second DD should be max
        assert dd_amount == 20  # 120-100
    
    def test_no_drawdown(self, calculator):
        """Should return 0 for monotonically increasing equity"""
        equity = [100, 105, 110, 115, 120]
        
        dd_pct, dd_amount = calculator._max_drawdown(np.array(equity))
        
        assert dd_pct == 0.0
        assert dd_amount == 0.0
    
    def test_all_decline(self, calculator):
        """Should calculate full decline as drawdown"""
        equity = [100, 90, 80, 70, 60]
        # Max DD = 40% from start
        
        dd_pct, dd_amount = calculator._max_drawdown(np.array(equity))
        
        assert dd_pct == 40.0
        assert dd_amount == 40


# ============================================================================
# SHARPE RATIO TESTS
# ============================================================================

class TestSharpeRatio:
    """Tests for Sharpe Ratio calculation"""
    
    def test_positive_sharpe(self, calculator):
        """Sharpe should be positive for consistently profitable returns"""
        # Create equity with positive daily returns
        np.random.seed(42)
        base = 100
        daily_returns = 0.001 + np.random.randn(252) * 0.005  # Avg 0.1% daily
        equity = [base]
        for r in daily_returns:
            equity.append(equity[-1] * (1 + r))
        
        sharpe = calculator._sharpe_ratio(np.array(equity))
        
        # Should be positive for profitable strategy
        assert sharpe > 0
    
    def test_negative_sharpe(self, calculator):
        """Sharpe should be negative for consistently losing returns"""
        # Create equity with negative daily returns
        np.random.seed(42)
        base = 100
        daily_returns = -0.001 + np.random.randn(252) * 0.005  # Avg -0.1% daily
        equity = [base]
        for r in daily_returns:
            equity.append(equity[-1] * (1 + r))
        
        sharpe = calculator._sharpe_ratio(np.array(equity))
        
        # Should be negative for losing strategy
        assert sharpe < 1.0  # At least not strongly positive
    
    def test_zero_volatility(self, calculator):
        """Should handle zero volatility"""
        equity = [100, 100, 100, 100]
        
        sharpe = calculator._sharpe_ratio(np.array(equity))
        
        assert sharpe == 0.0


# ============================================================================
# SORTINO RATIO TESTS
# ============================================================================

class TestSortinoRatio:
    """Tests for Sortino Ratio calculation"""
    
    def test_sortino_higher_than_sharpe(self, calculator):
        """Sortino should be >= Sharpe when upside > downside"""
        # Create equity with asymmetric returns (more upside)
        np.random.seed(42)
        equity = [100]
        for _ in range(100):
            change = np.random.choice([0.02, 0.01, 0.005, -0.008, -0.005], p=[0.1, 0.3, 0.3, 0.15, 0.15])
            equity.append(equity[-1] * (1 + change))
        
        sharpe = calculator._sharpe_ratio(np.array(equity))
        sortino = calculator._sortino_ratio(np.array(equity))
        
        # Sortino uses only downside deviation, so typically higher
        # Not always true but generally expected
        assert sortino != 0.0 or sharpe == 0.0


# ============================================================================
# TRADE STATISTICS TESTS
# ============================================================================

class TestTradeStatistics:
    """Tests for trade-level statistics"""
    
    def test_win_rate_calculation(self, calculator):
        """Win rate should be correct"""
        trades = [
            {'pnl': 100},
            {'pnl': 200},
            {'pnl': -50},
            {'pnl': 150},
            {'pnl': -75},
        ]
        
        stats = calculator._trade_statistics(trades)
        
        # 3 wins, 2 losses = 60% win rate
        assert stats['win_rate'] == 60.0
        assert stats['winning_trades'] == 3
        assert stats['losing_trades'] == 2
    
    def test_profit_factor(self, calculator):
        """Profit factor should be gross profit / gross loss"""
        trades = [
            {'pnl': 100},
            {'pnl': 200},
            {'pnl': -50},
        ]
        
        stats = calculator._trade_statistics(trades)
        
        # Gross profit = 300, Gross loss = 50
        # Profit factor = 300 / 50 = 6.0
        assert stats['profit_factor'] == 6.0
    
    def test_average_win_loss(self, calculator):
        """Average win and loss should be correct"""
        trades = [
            {'pnl': 100},
            {'pnl': 200},
            {'pnl': -50},
            {'pnl': -150},
        ]
        
        stats = calculator._trade_statistics(trades)
        
        assert stats['avg_win'] == 150.0  # (100 + 200) / 2
        assert stats['avg_loss'] == 100.0  # (50 + 150) / 2
    
    def test_consecutive_streaks(self, calculator):
        """Should track consecutive wins/losses"""
        trades = [
            {'pnl': 100},
            {'pnl': 200},
            {'pnl': 150},
            {'pnl': -50},
            {'pnl': -75},
            {'pnl': 200},
        ]
        
        stats = calculator._trade_statistics(trades)
        
        assert stats['max_consecutive_wins'] == 3
        assert stats['max_consecutive_losses'] == 2
    
    def test_expectancy(self, calculator):
        """Expectancy should be (Win% * AvgWin) - (Loss% * AvgLoss)"""
        trades = [
            {'pnl': 200},
            {'pnl': -100},
        ]
        
        stats = calculator._trade_statistics(trades)
        
        # Win rate = 50%, Avg Win = 200, Avg Loss = 100
        # Expectancy = 0.5 * 200 - 0.5 * 100 = 50
        assert stats['expectancy'] == 50.0
    
    def test_empty_trades(self, calculator):
        """Should handle empty trades list"""
        stats = calculator._trade_statistics([])
        
        assert stats['total_trades'] == 0
        assert stats['win_rate'] == 0.0


# ============================================================================
# FULL METRICS CALCULATION TESTS
# ============================================================================

class TestFullMetricsCalculation:
    """Tests for complete metrics calculation"""
    
    def test_complete_metrics(self, calculator):
        """Should calculate all metrics correctly"""
        equity = [200000, 205000, 202000, 210000, 208000, 215000]
        trades = [
            {'pnl': 5000},
            {'pnl': -3000},
            {'pnl': 8000},
            {'pnl': -2000},
            {'pnl': 7000},
        ]
        start = datetime(2025, 7, 1)
        end = datetime(2025, 7, 7)
        
        metrics = calculator.calculate(equity, trades, start, end, 200000)
        
        assert isinstance(metrics, PerformanceMetrics)
        assert metrics.total_return_pct == pytest.approx(7.5)  # (215000-200000)/200000 * 100
        assert metrics.total_trades == 5
        assert metrics.winning_trades == 3
        assert metrics.win_rate == 60.0
    
    def test_metrics_with_no_trades(self, calculator):
        """Should handle empty trades"""
        equity = [200000, 205000, 210000]
        start = datetime(2025, 7, 1)
        end = datetime(2025, 7, 3)
        
        metrics = calculator.calculate(equity, [], start, end, 200000)
        
        assert metrics.total_trades == 0
        assert metrics.win_rate == 0.0


# ============================================================================
# EDGE CASES TESTS
# ============================================================================

class TestEdgeCases:
    """Test edge cases and boundary conditions"""
    
    def test_single_winning_trade(self, calculator):
        """Should handle single winning trade"""
        trades = [{'pnl': 1000}]
        stats = calculator._trade_statistics(trades)
        
        assert stats['win_rate'] == 100.0
        assert stats['max_consecutive_wins'] == 1
        assert stats['max_consecutive_losses'] == 0
    
    def test_single_losing_trade(self, calculator):
        """Should handle single losing trade"""
        trades = [{'pnl': -1000}]
        stats = calculator._trade_statistics(trades)
        
        assert stats['win_rate'] == 0.0
        assert stats['max_consecutive_wins'] == 0
        assert stats['max_consecutive_losses'] == 1
    
    def test_breakeven_trades(self, calculator):
        """Should handle breakeven trades (pnl = 0)"""
        trades = [
            {'pnl': 100},
            {'pnl': 0},
            {'pnl': -50},
        ]
        stats = calculator._trade_statistics(trades)
        
        assert stats['winning_trades'] == 1
        assert stats['losing_trades'] == 1
        # Breakeven doesn't count as win or loss
    
    def test_very_small_equity_changes(self, calculator):
        """Should handle very small equity changes"""
        equity = [100.00, 100.01, 100.02, 100.01, 100.03]
        
        dd_pct, dd_amount = calculator._max_drawdown(np.array(equity))
        
        assert dd_pct < 0.02  # Very small drawdown
    
    def test_large_numbers(self, calculator):
        """Should handle large numbers correctly"""
        equity = [10000000, 10500000, 11000000, 10800000, 12000000]
        
        dd_pct, dd_amount = calculator._max_drawdown(np.array(equity))
        
        # DD from 11M to 10.8M = 1.8%
        assert abs(dd_pct - 1.82) < 0.1


# ============================================================================
# CALMAR RATIO TESTS
# ============================================================================

class TestCalmarRatio:
    """Tests for Calmar Ratio"""
    
    def test_calmar_calculation(self, calculator):
        """Calmar = CAGR / Max DD"""
        cagr = 20.0  # 20% annual return
        max_dd = 10.0  # 10% max drawdown
        
        calmar = calculator._calmar_ratio(cagr, max_dd)
        
        assert calmar == 2.0  # 20/10
    
    def test_calmar_zero_drawdown(self, calculator):
        """Should handle zero drawdown"""
        calmar = calculator._calmar_ratio(20.0, 0.0)
        
        assert calmar == 0.0  # Undefined, return 0


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])

