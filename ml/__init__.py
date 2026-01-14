"""
MFT Trading System - Machine Learning Module
============================================

Contains backtesting framework, feature engineering, 
and ML models for trading.

Submodules:
- backtest: Backtesting framework
- reports: Generated backtest reports (output)
- models: Trained ML models (output)
- train_regime_classifier: Train market regime model
- train_direction_model: Train direction prediction model

Usage:
    # Train regime classifier
    python -m ml.train_regime_classifier --symbol NIFTY --months 6 --validate

    # Train direction model
    python -m ml.train_direction_model --symbol NIFTY --months 6 --validate

    # Run options backtest
    python -m ml.backtest.options_backtest --symbol NIFTY --start 2025-08-01 --end 2025-12-31
"""
