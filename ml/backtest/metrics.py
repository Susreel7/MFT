"""
MFT Trading System - Backtesting Metrics
=========================================

Calculate comprehensive performance metrics for backtests.

Metrics Included:
- Total Return %
- CAGR (Compound Annual Growth Rate)
- Max Drawdown
- Sharpe Ratio
- Sortino Ratio
- Win Rate
- Profit Factor
- Average Win / Average Loss
- Max Consecutive Losses
- Recovery Factor
"""

import numpy as np
from typing import List, Dict, Optional
from dataclasses import dataclass
from datetime import datetime


@dataclass
class PerformanceMetrics:
    """Container for all performance metrics"""
    # Returns
    total_return_pct: float = 0.0
    cagr: float = 0.0
    
    # Risk
    max_drawdown_pct: float = 0.0
    max_drawdown_amount: float = 0.0
    volatility_annual: float = 0.0
    
    # Risk-adjusted returns
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    calmar_ratio: float = 0.0
    
    # Trade statistics
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0.0
    
    # Profit/Loss analysis
    gross_profit: float = 0.0
    gross_loss: float = 0.0
    net_profit: float = 0.0
    profit_factor: float = 0.0
    
    # Trade sizing
    avg_win: float = 0.0
    avg_loss: float = 0.0
    avg_win_loss_ratio: float = 0.0
    largest_win: float = 0.0
    largest_loss: float = 0.0
    
    # Streaks
    max_consecutive_wins: int = 0
    max_consecutive_losses: int = 0
    current_streak: int = 0
    
    # Other
    recovery_factor: float = 0.0
    expectancy: float = 0.0
    trading_days: int = 0
    avg_trades_per_day: float = 0.0


class MetricsCalculator:
    """Calculate all backtesting metrics"""
    
    # Risk-free rate for Sharpe/Sortino (India 10Y govt bond ~ 6-7%)
    RISK_FREE_RATE = 0.06
    TRADING_DAYS_PER_YEAR = 252
    
    def __init__(self, risk_free_rate: float = None):
        self.risk_free_rate = risk_free_rate or self.RISK_FREE_RATE
    
    def calculate(
        self,
        equity_curve: List[float],
        trades: List[Dict],
        start_date: datetime,
        end_date: datetime,
        initial_capital: float
    ) -> PerformanceMetrics:
        """
        Calculate all performance metrics.
        
        Args:
            equity_curve: List of portfolio values over time
            trades: List of trade dictionaries with 'pnl' key
            start_date: Backtest start date
            end_date: Backtest end date
            initial_capital: Starting capital
        
        Returns:
            PerformanceMetrics object with all metrics
        """
        metrics = PerformanceMetrics()
        
        if not equity_curve or len(equity_curve) < 2:
            return metrics
        
        equity = np.array(equity_curve)
        
        # Basic return metrics
        metrics.total_return_pct = self._total_return(equity)
        metrics.cagr = self._cagr(equity, start_date, end_date)
        
        # Drawdown metrics
        dd_pct, dd_amount = self._max_drawdown(equity)
        metrics.max_drawdown_pct = dd_pct
        metrics.max_drawdown_amount = dd_amount
        
        # Volatility
        metrics.volatility_annual = self._annual_volatility(equity)
        
        # Risk-adjusted returns
        metrics.sharpe_ratio = self._sharpe_ratio(equity)
        metrics.sortino_ratio = self._sortino_ratio(equity)
        metrics.calmar_ratio = self._calmar_ratio(metrics.cagr, dd_pct)
        
        # Trade statistics
        if trades:
            trade_metrics = self._trade_statistics(trades)
            metrics.total_trades = trade_metrics['total_trades']
            metrics.winning_trades = trade_metrics['winning_trades']
            metrics.losing_trades = trade_metrics['losing_trades']
            metrics.win_rate = trade_metrics['win_rate']
            metrics.gross_profit = trade_metrics['gross_profit']
            metrics.gross_loss = trade_metrics['gross_loss']
            metrics.net_profit = trade_metrics['net_profit']
            metrics.profit_factor = trade_metrics['profit_factor']
            metrics.avg_win = trade_metrics['avg_win']
            metrics.avg_loss = trade_metrics['avg_loss']
            metrics.avg_win_loss_ratio = trade_metrics['avg_win_loss_ratio']
            metrics.largest_win = trade_metrics['largest_win']
            metrics.largest_loss = trade_metrics['largest_loss']
            metrics.max_consecutive_wins = trade_metrics['max_consecutive_wins']
            metrics.max_consecutive_losses = trade_metrics['max_consecutive_losses']
            metrics.expectancy = trade_metrics['expectancy']
        
        # Recovery factor
        if metrics.max_drawdown_amount > 0:
            metrics.recovery_factor = metrics.net_profit / metrics.max_drawdown_amount
        
        # Trading days
        metrics.trading_days = len(equity_curve)
        if metrics.trading_days > 0:
            metrics.avg_trades_per_day = metrics.total_trades / metrics.trading_days
        
        return metrics
    
    def _total_return(self, equity: np.ndarray) -> float:
        """Calculate total return percentage"""
        if len(equity) < 2 or equity[0] == 0:
            return 0.0
        return ((equity[-1] / equity[0]) - 1) * 100
    
    def _cagr(self, equity: np.ndarray, start: datetime, end: datetime) -> float:
        """Calculate Compound Annual Growth Rate"""
        if len(equity) < 2 or equity[0] == 0:
            return 0.0
        
        years = (end - start).days / 365.25
        if years <= 0:
            return 0.0
        
        total_return = equity[-1] / equity[0]
        if total_return <= 0:
            return -100.0
        
        cagr = (total_return ** (1 / years) - 1) * 100
        return cagr
    
    def _max_drawdown(self, equity: np.ndarray) -> tuple:
        """
        Calculate maximum drawdown.
        
        Returns:
            Tuple of (max_drawdown_pct, max_drawdown_amount)
        """
        if len(equity) < 2:
            return 0.0, 0.0
        
        # Running maximum
        running_max = np.maximum.accumulate(equity)
        
        # Drawdown in absolute and percentage terms
        drawdown = running_max - equity
        drawdown_pct = drawdown / running_max * 100
        
        max_dd_pct = np.max(drawdown_pct)
        max_dd_amount = np.max(drawdown)
        
        return float(max_dd_pct), float(max_dd_amount)
    
    def _annual_volatility(self, equity: np.ndarray) -> float:
        """Calculate annualized volatility of returns"""
        if len(equity) < 3:
            return 0.0
        
        returns = np.diff(equity) / equity[:-1]
        daily_vol = np.std(returns)
        annual_vol = daily_vol * np.sqrt(self.TRADING_DAYS_PER_YEAR) * 100
        
        return float(annual_vol)
    
    def _sharpe_ratio(self, equity: np.ndarray) -> float:
        """
        Calculate Sharpe Ratio.
        
        Sharpe = (Return - Risk_Free) / Volatility
        """
        if len(equity) < 3:
            return 0.0
        
        returns = np.diff(equity) / equity[:-1]
        
        # Annualize
        annual_return = np.mean(returns) * self.TRADING_DAYS_PER_YEAR
        annual_vol = np.std(returns) * np.sqrt(self.TRADING_DAYS_PER_YEAR)
        
        if annual_vol == 0:
            return 0.0
        
        sharpe = (annual_return - self.risk_free_rate) / annual_vol
        return float(sharpe)
    
    def _sortino_ratio(self, equity: np.ndarray) -> float:
        """
        Calculate Sortino Ratio.
        
        Like Sharpe but only considers downside volatility.
        """
        if len(equity) < 3:
            return 0.0
        
        returns = np.diff(equity) / equity[:-1]
        
        # Annualize
        annual_return = np.mean(returns) * self.TRADING_DAYS_PER_YEAR
        
        # Downside deviation (only negative returns)
        negative_returns = returns[returns < 0]
        if len(negative_returns) == 0:
            return float('inf') if annual_return > self.risk_free_rate else 0.0
        
        downside_dev = np.std(negative_returns) * np.sqrt(self.TRADING_DAYS_PER_YEAR)
        
        if downside_dev == 0:
            return 0.0
        
        sortino = (annual_return - self.risk_free_rate) / downside_dev
        return float(sortino)
    
    def _calmar_ratio(self, cagr: float, max_dd: float) -> float:
        """Calculate Calmar Ratio = CAGR / Max Drawdown"""
        if max_dd == 0:
            return 0.0
        return cagr / max_dd
    
    def _trade_statistics(self, trades: List[Dict]) -> Dict:
        """Calculate trade-level statistics"""
        if not trades:
            return {
                'total_trades': 0,
                'winning_trades': 0,
                'losing_trades': 0,
                'win_rate': 0.0,
                'gross_profit': 0.0,
                'gross_loss': 0.0,
                'net_profit': 0.0,
                'profit_factor': 0.0,
                'avg_win': 0.0,
                'avg_loss': 0.0,
                'avg_win_loss_ratio': 0.0,
                'largest_win': 0.0,
                'largest_loss': 0.0,
                'max_consecutive_wins': 0,
                'max_consecutive_losses': 0,
                'expectancy': 0.0
            }
        
        pnls = [t.get('pnl', 0) for t in trades]
        
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]
        
        total_trades = len(pnls)
        winning_trades = len(wins)
        losing_trades = len(losses)
        
        gross_profit = sum(wins)
        gross_loss = abs(sum(losses))
        net_profit = gross_profit - gross_loss
        
        win_rate = winning_trades / total_trades * 100 if total_trades > 0 else 0
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')
        
        avg_win = np.mean(wins) if wins else 0
        avg_loss = abs(np.mean(losses)) if losses else 0
        avg_win_loss_ratio = avg_win / avg_loss if avg_loss > 0 else float('inf')
        
        largest_win = max(wins) if wins else 0
        largest_loss = min(losses) if losses else 0  # Most negative
        
        # Consecutive wins/losses
        max_cons_wins, max_cons_losses = self._consecutive_streaks(pnls)
        
        # Expectancy = (Win% * Avg Win) - (Loss% * Avg Loss)
        expectancy = (win_rate / 100 * avg_win) - ((1 - win_rate / 100) * avg_loss)
        
        return {
            'total_trades': total_trades,
            'winning_trades': winning_trades,
            'losing_trades': losing_trades,
            'win_rate': win_rate,
            'gross_profit': gross_profit,
            'gross_loss': gross_loss,
            'net_profit': net_profit,
            'profit_factor': profit_factor,
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'avg_win_loss_ratio': avg_win_loss_ratio,
            'largest_win': largest_win,
            'largest_loss': largest_loss,
            'max_consecutive_wins': max_cons_wins,
            'max_consecutive_losses': max_cons_losses,
            'expectancy': expectancy
        }
    
    def _consecutive_streaks(self, pnls: List[float]) -> tuple:
        """Calculate max consecutive wins and losses"""
        if not pnls:
            return 0, 0
        
        max_wins = 0
        max_losses = 0
        current_wins = 0
        current_losses = 0
        
        for pnl in pnls:
            if pnl > 0:
                current_wins += 1
                current_losses = 0
                max_wins = max(max_wins, current_wins)
            elif pnl < 0:
                current_losses += 1
                current_wins = 0
                max_losses = max(max_losses, current_losses)
            else:
                # Breakeven - reset both
                current_wins = 0
                current_losses = 0
        
        return max_wins, max_losses
    
    def get_drawdown_series(self, equity: np.ndarray) -> np.ndarray:
        """Get drawdown series for charting"""
        if len(equity) < 2:
            return np.array([])
        
        running_max = np.maximum.accumulate(equity)
        drawdown_pct = (running_max - equity) / running_max * 100
        
        return drawdown_pct
    
    def get_daily_returns(self, equity: np.ndarray) -> np.ndarray:
        """Get daily returns series"""
        if len(equity) < 2:
            return np.array([])
        
        returns = np.diff(equity) / equity[:-1] * 100
        return returns
    
    def get_monthly_returns(
        self,
        equity_curve: List[float],
        dates: List[datetime]
    ) -> Dict[str, Dict[str, float]]:
        """
        Calculate monthly returns for heatmap.
        
        Returns:
            Dict with year -> month -> return%
        """
        if not equity_curve or not dates or len(equity_curve) != len(dates):
            return {}
        
        monthly = {}
        
        # Group by year-month
        prev_val = equity_curve[0]
        current_month = None
        month_start_val = equity_curve[0]
        
        for i, (val, date) in enumerate(zip(equity_curve, dates)):
            year_month = (date.year, date.month)
            
            if year_month != current_month:
                if current_month is not None:
                    # Record previous month's return
                    year, month = current_month
                    year_str = str(year)
                    month_name = datetime(year, month, 1).strftime('%b')
                    
                    if year_str not in monthly:
                        monthly[year_str] = {}
                    
                    ret = ((prev_val / month_start_val) - 1) * 100
                    monthly[year_str][month_name] = round(ret, 2)
                
                current_month = year_month
                month_start_val = val
            
            prev_val = val
        
        # Last month
        if current_month:
            year, month = current_month
            year_str = str(year)
            month_name = datetime(year, month, 1).strftime('%b')
            
            if year_str not in monthly:
                monthly[year_str] = {}
            
            ret = ((prev_val / month_start_val) - 1) * 100
            monthly[year_str][month_name] = round(ret, 2)
        
        return monthly

