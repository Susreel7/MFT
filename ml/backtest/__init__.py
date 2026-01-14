"""
MFT Trading System - Backtesting Framework
==========================================

Complete backtesting framework for validating trading strategies
before live deployment.

Components:
- BacktestEngine: Main backtesting orchestrator
- OptionsBacktestEngine: Options-specific backtest engine
- DataLoader: Load historical data from TimescaleDB
- TradeSimulator: Simulate trades with realistic costs
- Metrics: Calculate performance metrics
- ReportGenerator: Generate HTML reports

Usage:
    # Options backtest (recommended)
    python -m ml.backtest.options_backtest --symbol NIFTY --start 2025-08-01 --end 2025-12-31

    # Generic backtest
    python -m ml.backtest.run --strategy debit_spread --start 2024-01-01 --end 2024-12-31
"""

from .backtest_engine import BacktestEngine
from .options_backtest import OptionsBacktestEngine
from .data_loader import DataLoader
from .trade_simulator import TradeSimulator
from .metrics import MetricsCalculator
from .report_generator import ReportGenerator

__all__ = [
    'BacktestEngine',
    'OptionsBacktestEngine',
    'DataLoader', 
    'TradeSimulator',
    'MetricsCalculator',
    'ReportGenerator'
]

