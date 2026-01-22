"""
MFT Trading System - Metrics Validation Tests
==============================================

Validate that all metrics are calculated correctly using
manual calculations and known formulas.
"""

import pytest
import sys
import os
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta

# Add project paths
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..')))

from ml.backtest.metrics import MetricsCalculator, PerformanceMetrics


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture
def calculator():
    """Fresh metrics calculator"""
    return MetricsCalculator()


@pytest.fixture
def sample_equity_curve():
    """Sample equity curve for testing"""
    return [100000, 100500, 101000, 100200, 101500, 102000, 101000, 102500, 103000, 102000]


@pytest.fixture
def sample_trades():
    """Sample trades for testing"""
    return [
        {'pnl': 500},
        {'pnl': -200},
        {'pnl': 800},
        {'pnl': -100},
        {'pnl': 600},
        {'pnl': -300},
        {'pnl': 400},
        {'pnl': 200},
    ]


# ============================================================================
# SHARPE RATIO FORMULA VALIDATION
# ============================================================================

class TestSharpeRatioFormula:
    """Verify Sharpe ratio uses correct formula"""
    
    def test_sharpe_manual_calculation(self, calculator):
        """
        Sharpe should match manual calculation.
        
        Formula: Sharpe = (Annualized Return - Risk Free Rate) / Annualized Volatility
        """
        # Known equity curve
        equity = [100000, 100500, 101000, 100800, 101500, 102000, 101700, 102500]
        
        # Manual calculation
        returns = np.diff(equity) / equity[:-1]
        
        # Daily risk-free rate (6% annual / 252 trading days)
        risk_free_daily = 0.06 / 252
        excess_returns = returns - risk_free_daily
        
        # Annualized
        annual_return = np.mean(returns) * 252
        annual_vol = np.std(returns) * np.sqrt(252)
        
        expected_sharpe = (annual_return - 0.06) / annual_vol if annual_vol > 0 else 0
        
        # Use calculator's internal method
        actual_sharpe = calculator._sharpe_ratio(np.array(equity))
        
        # Should match within tolerance
        assert abs(actual_sharpe - expected_sharpe) < 0.1
    
    def test_sharpe_with_known_returns(self, calculator):
        """
        Test with known daily returns.
        """
        # Create equity from known returns
        returns = np.array([0.01, 0.02, -0.01, 0.015, -0.005])
        equity = [100000]
        for r in returns:
            equity.append(equity[-1] * (1 + r))
        
        sharpe = calculator._sharpe_ratio(np.array(equity))
        
        # With mostly positive returns, Sharpe should be positive
        assert sharpe > 0
    
    def test_negative_sharpe_for_losing_strategy(self, calculator):
        """
        Strategy with losses should have negative Sharpe.
        """
        # Steadily declining equity
        equity = np.array([100000, 99000, 98000, 97000, 96000, 95000])
        
        sharpe = calculator._sharpe_ratio(equity)
        
        assert sharpe < 0, "Losing strategy should have negative Sharpe"
    
    def test_sharpe_volatility_matters(self, calculator):
        """
        Higher volatility should reduce Sharpe ratio.
        """
        # Same average return, different volatility
        
        # Low volatility: steady 0.1% daily gains
        low_vol_returns = [0.001] * 50
        low_vol_equity = [100000]
        for r in low_vol_returns:
            low_vol_equity.append(low_vol_equity[-1] * (1 + r))
        
        # High volatility: same average but big swings
        np.random.seed(42)
        high_vol_returns = np.random.choice([0.02, -0.018], 50)  # Similar average
        high_vol_equity = [100000]
        for r in high_vol_returns:
            high_vol_equity.append(high_vol_equity[-1] * (1 + r))
        
        low_vol_sharpe = calculator._sharpe_ratio(np.array(low_vol_equity))
        high_vol_sharpe = calculator._sharpe_ratio(np.array(high_vol_equity))
        
        # Low volatility should have higher Sharpe
        assert low_vol_sharpe > high_vol_sharpe


# ============================================================================
# MAX DRAWDOWN VALIDATION
# ============================================================================

class TestMaxDrawdownFormula:
    """Verify max drawdown is peak-to-trough"""
    
    def test_max_drawdown_manual(self, calculator):
        """
        Max drawdown should be correct peak-to-trough.
        """
        # Known equity with clear drawdown
        equity = [100, 110, 105, 120, 100, 115]
        #              ^peak=120  ^trough=100 = 20/120 = 16.67%
        
        expected_dd_pct = 16.67
        
        dd_pct, dd_amount = calculator._max_drawdown(np.array(equity))
        
        assert abs(dd_pct - expected_dd_pct) < 0.1
        assert abs(dd_amount - 20) < 0.1
    
    def test_multiple_drawdowns(self, calculator):
        """
        Should find the maximum of multiple drawdowns.
        """
        # Multiple drawdowns
        equity = [100, 110, 100, 115, 90, 120]
        #              ^DD1: 10/110=9%     ^DD2: 25/115=22%
        
        dd_pct, _ = calculator._max_drawdown(np.array(equity))
        
        # Should find the larger drawdown (22%)
        assert dd_pct > 20
    
    def test_no_drawdown_ever(self, calculator):
        """
        Steadily increasing equity should have near-zero drawdown.
        """
        equity = np.array([100, 101, 102, 103, 104, 105])
        
        dd_pct, dd_amount = calculator._max_drawdown(equity)
        
        assert dd_pct < 0.01
        assert dd_amount < 0.01
    
    def test_all_time_low(self, calculator):
        """
        Complete collapse should show 100% drawdown.
        """
        equity = np.array([100, 110, 50, 20, 10])
        
        dd_pct, _ = calculator._max_drawdown(equity)
        
        # 100 to 10 = 90% drawdown from peak of 110
        expected = (110 - 10) / 110 * 100
        assert abs(dd_pct - expected) < 1


# ============================================================================
# WIN RATE CALCULATION
# ============================================================================

class TestWinRateCalculation:
    """Verify win rate calculation"""
    
    def test_win_rate_simple(self, calculator):
        """
        Win rate should be correct percentage.
        """
        trades = [
            {'pnl': 100},   # Win
            {'pnl': 200},   # Win
            {'pnl': -50},   # Loss
            {'pnl': 150},   # Win
            {'pnl': -100},  # Loss
        ]
        
        # 3 wins / 5 trades = 60%
        expected_win_rate = 60.0
        
        stats = calculator._trade_statistics(trades)
        
        assert abs(stats['win_rate'] - expected_win_rate) < 0.1
        assert stats['winning_trades'] == 3
        assert stats['losing_trades'] == 2
    
    def test_all_wins(self, calculator):
        """
        100% win rate scenario.
        """
        trades = [{'pnl': 100} for _ in range(10)]
        
        stats = calculator._trade_statistics(trades)
        
        assert stats['win_rate'] == 100.0
        assert stats['losing_trades'] == 0
    
    def test_all_losses(self, calculator):
        """
        0% win rate scenario.
        """
        trades = [{'pnl': -100} for _ in range(10)]
        
        stats = calculator._trade_statistics(trades)
        
        assert stats['win_rate'] == 0.0
        assert stats['winning_trades'] == 0


# ============================================================================
# PROFIT FACTOR CALCULATION
# ============================================================================

class TestProfitFactorCalculation:
    """Verify profit factor calculation"""
    
    def test_profit_factor_simple(self, calculator):
        """
        Profit factor = Gross Profit / Gross Loss
        """
        trades = [
            {'pnl': 300},   # Profit
            {'pnl': -100},  # Loss
            {'pnl': 200},   # Profit
            {'pnl': -100},  # Loss
        ]
        
        # Gross Profit = 500, Gross Loss = 200
        # Profit Factor = 500 / 200 = 2.5
        expected_pf = 2.5
        
        stats = calculator._trade_statistics(trades)
        
        assert abs(stats['profit_factor'] - expected_pf) < 0.01
    
    def test_profit_factor_below_one(self, calculator):
        """
        Losing system should have PF < 1.
        """
        trades = [
            {'pnl': 100},
            {'pnl': -200},
            {'pnl': 50},
            {'pnl': -150},
        ]
        
        # Gross Profit = 150, Gross Loss = 350
        # PF = 150 / 350 = 0.43
        
        stats = calculator._trade_statistics(trades)
        
        assert stats['profit_factor'] < 1.0
    
    def test_profit_factor_infinite_no_losses(self, calculator):
        """
        No losses should result in infinite profit factor.
        """
        trades = [{'pnl': 100}, {'pnl': 200}]
        
        stats = calculator._trade_statistics(trades)
        
        assert stats['profit_factor'] == float('inf')


# ============================================================================
# AVERAGE WIN/LOSS CALCULATION
# ============================================================================

class TestAverageWinLoss:
    """Verify average win and loss calculations"""
    
    def test_average_win(self, calculator):
        """
        Average win should be mean of winning trades.
        """
        trades = [
            {'pnl': 100},
            {'pnl': 200},
            {'pnl': -50},
            {'pnl': 300},
        ]
        
        # Winning trades: 100, 200, 300 -> avg = 200
        
        stats = calculator._trade_statistics(trades)
        
        assert abs(stats['avg_win'] - 200) < 0.01
    
    def test_average_loss(self, calculator):
        """
        Average loss should be positive absolute mean.
        """
        trades = [
            {'pnl': 100},
            {'pnl': -50},
            {'pnl': -150},
        ]
        
        # Losing trades: -50, -150 -> avg = 100 (absolute)
        
        stats = calculator._trade_statistics(trades)
        
        assert abs(stats['avg_loss'] - 100) < 0.01
    
    def test_avg_win_loss_ratio(self, calculator):
        """
        Win/Loss ratio should be correct.
        """
        trades = [
            {'pnl': 200},
            {'pnl': -100},
            {'pnl': 200},
            {'pnl': -100},
        ]
        
        # Avg Win = 200, Avg Loss = 100
        # Ratio = 2.0
        
        stats = calculator._trade_statistics(trades)
        
        assert abs(stats['avg_win_loss_ratio'] - 2.0) < 0.01


# ============================================================================
# CONSECUTIVE STREAKS
# ============================================================================

class TestConsecutiveStreaks:
    """Verify consecutive win/loss streak calculations"""
    
    def test_consecutive_wins(self, calculator):
        """
        Should find maximum consecutive wins.
        """
        trades = [
            {'pnl': 100},   # Win 1
            {'pnl': 100},   # Win 2
            {'pnl': 100},   # Win 3
            {'pnl': -50},   # Loss - breaks streak
            {'pnl': 100},   # Win 1
        ]
        
        max_wins, max_losses = calculator._consecutive_streaks([t['pnl'] for t in trades])
        
        assert max_wins == 3
    
    def test_consecutive_losses(self, calculator):
        """
        Should find maximum consecutive losses.
        """
        trades = [
            {'pnl': 100},
            {'pnl': -50},   # Loss 1
            {'pnl': -50},   # Loss 2
            {'pnl': -50},   # Loss 3
            {'pnl': -50},   # Loss 4
            {'pnl': 100},
        ]
        
        max_wins, max_losses = calculator._consecutive_streaks([t['pnl'] for t in trades])
        
        assert max_losses == 4
    
    def test_alternating_wins_losses(self, calculator):
        """
        Alternating trades should have streak of 1.
        """
        trades = [
            {'pnl': 100},
            {'pnl': -50},
            {'pnl': 100},
            {'pnl': -50},
            {'pnl': 100},
        ]
        
        max_wins, max_losses = calculator._consecutive_streaks([t['pnl'] for t in trades])
        
        assert max_wins == 1
        assert max_losses == 1


# ============================================================================
# EXPECTANCY CALCULATION
# ============================================================================

class TestExpectancy:
    """Verify expectancy calculation"""
    
    def test_expectancy_formula(self, calculator):
        """
        Expectancy = (Win% * Avg Win) - (Loss% * Avg Loss)
        """
        trades = [
            {'pnl': 200},
            {'pnl': -100},
            {'pnl': 200},
            {'pnl': -100},
            {'pnl': 200},
        ]
        
        # Win% = 60%, Avg Win = 200, Avg Loss = 100
        # Expectancy = 0.6 * 200 - 0.4 * 100 = 120 - 40 = 80
        expected_expectancy = 80
        
        stats = calculator._trade_statistics(trades)
        
        assert abs(stats['expectancy'] - expected_expectancy) < 1
    
    def test_negative_expectancy(self, calculator):
        """
        Losing system should have negative expectancy.
        """
        trades = [
            {'pnl': 50},
            {'pnl': -200},
            {'pnl': 50},
            {'pnl': -200},
        ]
        
        # Win% = 50%, Avg Win = 50, Avg Loss = 200
        # Expectancy = 0.5 * 50 - 0.5 * 200 = 25 - 100 = -75
        
        stats = calculator._trade_statistics(trades)
        
        assert stats['expectancy'] < 0


# ============================================================================
# SORTINO RATIO
# ============================================================================

class TestSortinoRatio:
    """Verify Sortino ratio calculation"""
    
    def test_sortino_uses_downside_deviation(self, calculator):
        """
        Sortino should only consider downside volatility.
        """
        # Equity with only upside variance
        up_only_returns = [0.01, 0.02, 0.015, 0.025, 0.01]
        up_equity = [100000]
        for r in up_only_returns:
            up_equity.append(up_equity[-1] * (1 + r))
        
        sortino = calculator._sortino_ratio(np.array(up_equity))
        
        # With no downside moves, Sortino should be very high or infinite
        assert sortino > calculator._sharpe_ratio(np.array(up_equity))
    
    def test_sortino_higher_than_sharpe_with_upside_vol(self, calculator):
        """
        Strategy with more upside than downside vol should have higher Sortino than Sharpe.
        """
        # Returns with big ups, small downs
        returns = [0.03, -0.01, 0.04, -0.005, 0.02, -0.01, 0.03]
        equity = [100000]
        for r in returns:
            equity.append(equity[-1] * (1 + r))
        
        sharpe = calculator._sharpe_ratio(np.array(equity))
        sortino = calculator._sortino_ratio(np.array(equity))
        
        # Sortino should be higher when upside vol > downside vol
        assert sortino > sharpe


# ============================================================================
# CALMAR RATIO
# ============================================================================

class TestCalmarRatio:
    """Verify Calmar ratio calculation"""
    
    def test_calmar_formula(self, calculator):
        """
        Calmar = CAGR / Max Drawdown
        """
        cagr = 20.0  # 20% annual return
        max_dd = 10.0  # 10% max drawdown
        
        expected_calmar = 2.0
        actual_calmar = calculator._calmar_ratio(cagr, max_dd)
        
        assert abs(actual_calmar - expected_calmar) < 0.01
    
    def test_calmar_zero_drawdown(self, calculator):
        """
        Zero drawdown should return 0 Calmar (undefined).
        """
        calmar = calculator._calmar_ratio(20.0, 0.0)
        
        assert calmar == 0


# ============================================================================
# FULL METRICS CALCULATION
# ============================================================================

class TestFullMetricsIntegration:
    """Test full metrics calculation pipeline"""
    
    def test_calculate_all_metrics(self, calculator, sample_equity_curve, sample_trades):
        """
        Calculate method should return all metrics.
        """
        start_date = datetime(2025, 1, 1)
        end_date = datetime(2025, 6, 30)
        initial_capital = 100000
        
        metrics = calculator.calculate(
            equity_curve=sample_equity_curve,
            trades=sample_trades,
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital
        )
        
        # Check all metrics are populated
        assert isinstance(metrics, PerformanceMetrics)
        assert metrics.total_return_pct != 0
        assert metrics.total_trades == len(sample_trades)
        assert metrics.winning_trades > 0
        assert metrics.losing_trades > 0
    
    def test_monthly_returns_calculation(self, calculator):
        """
        Monthly returns should be calculated correctly.
        """
        # Create equity curve spanning 3 months
        dates = [
            datetime(2025, 1, 1),
            datetime(2025, 1, 15),
            datetime(2025, 2, 1),
            datetime(2025, 2, 15),
            datetime(2025, 3, 1),
            datetime(2025, 3, 15),
        ]
        equity = [100000, 101000, 102000, 101500, 103000, 104000]
        
        monthly = calculator.get_monthly_returns(equity, dates)
        
        assert '2025' in monthly
        assert 'Jan' in monthly['2025']
        assert 'Feb' in monthly['2025']
    
    def test_drawdown_series(self, calculator):
        """
        Drawdown series should have correct length.
        """
        equity = np.array([100, 110, 105, 120, 100, 115])
        
        dd_series = calculator.get_drawdown_series(equity)
        
        assert len(dd_series) == len(equity)
        assert dd_series[0] == 0  # No drawdown at start


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

