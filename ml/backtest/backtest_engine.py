"""
MFT Trading System - Backtest Engine
=====================================

Main backtesting engine that orchestrates:
- Data loading
- Strategy execution
- Trade simulation
- Performance metrics calculation
- Report generation

Usage:
    engine = BacktestEngine(start_date, end_date, capital=200000)
    results = engine.run(strategy, data)
"""

import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Callable, Any
from dataclasses import dataclass, field
from enum import Enum
import logging

from .data_loader import DataLoader, DataSlice, Bar
from .trade_simulator import TradeSimulator, Trade, InstrumentType, OrderSide
from .metrics import MetricsCalculator, PerformanceMetrics
from .report_generator import ReportGenerator

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class SignalType(Enum):
    """Trading signal types"""
    NONE = "NONE"
    LONG = "LONG"
    SHORT = "SHORT"
    EXIT_LONG = "EXIT_LONG"
    EXIT_SHORT = "EXIT_SHORT"


@dataclass
class Signal:
    """Trading signal from strategy"""
    signal_type: SignalType
    price: float
    timestamp: datetime
    strike: float = None
    expiry: datetime = None
    quantity: int = 0
    target: float = None
    stoploss: float = None
    metadata: Dict = field(default_factory=dict)


@dataclass 
class PositionState:
    """Current position state"""
    is_long: bool = False
    is_short: bool = False
    entry_price: float = 0.0
    entry_time: datetime = None
    quantity: int = 0
    strike: float = None
    expiry: datetime = None
    target: float = None
    stoploss: float = None
    unrealized_pnl: float = 0.0


class Strategy:
    """
    Base strategy class.
    
    Subclass and implement:
    - on_bar(bar, features, position) -> Signal
    """
    
    def __init__(self, name: str = "BaseStrategy", params: Dict = None):
        self.name = name
        self.params = params or {}
    
    def on_bar(
        self,
        bar: Bar,
        features: Dict[str, float],
        position: PositionState,
        data_slice: DataSlice = None
    ) -> Signal:
        """
        Called on each bar. Return trading signal.
        
        Args:
            bar: Current OHLCV bar
            features: Calculated features
            position: Current position state
            data_slice: Full data slice with options data
        
        Returns:
            Signal object
        """
        return Signal(
            signal_type=SignalType.NONE,
            price=bar.close,
            timestamp=bar.timestamp
        )
    
    def on_trade(self, trade: Trade):
        """Called after trade execution (for logging/tracking)"""
        pass


class BacktestEngine:
    """
    Main backtesting engine.
    
    Usage:
        engine = BacktestEngine(
            start_date=datetime(2024, 1, 1),
            end_date=datetime(2024, 12, 31),
            capital=200000
        )
        results = engine.run(strategy, 'NIFTY')
    """
    
    def __init__(
        self,
        start_date: datetime,
        end_date: datetime,
        capital: float = 200000,
        lot_size: int = None
    ):
        """
        Initialize backtest engine.
        
        Args:
            start_date: Backtest start date
            end_date: Backtest end date
            capital: Initial capital in ₹
            lot_size: Lot size for trading (auto-detected if None)
        """
        self.start_date = start_date
        self.end_date = end_date
        self.initial_capital = capital
        self.capital = capital
        self.lot_size = lot_size
        
        # Components
        self.data_loader = DataLoader()
        self.simulator = TradeSimulator()
        self.metrics_calc = MetricsCalculator()
        self.report_gen = ReportGenerator()
        
        # State
        self.position = PositionState()
        self.positions: List[PositionState] = []
        self.trades: List[Trade] = []
        self.equity_curve: List[float] = []
        self.equity_dates: List[datetime] = []
        
        # Feature history for lookback
        self.feature_history: List[Dict] = []
        self.max_history = 100
    
    def run(
        self,
        strategy: Strategy,
        symbol: str = 'NIFTY',
        interval: str = '5minute',
        include_options: bool = True
    ) -> Dict:
        """
        Run backtest.
        
        Args:
            strategy: Strategy instance
            symbol: Underlying symbol
            interval: Data interval
            include_options: Include options data
        
        Returns:
            Dictionary with backtest results
        """
        logger.info(f"Starting backtest for {strategy.name}")
        logger.info(f"Period: {self.start_date} to {self.end_date}")
        logger.info(f"Capital: ₹{self.initial_capital:,.0f}")
        
        # Reset state
        self._reset()
        
        # Set lot size
        if self.lot_size is None:
            self.lot_size = self.simulator.get_lot_size(symbol)
        
        # Load data
        logger.info(f"Loading data for {symbol}...")
        data = self.data_loader.load_data(
            symbol=symbol,
            start_date=self.start_date,
            end_date=self.end_date,
            interval=interval,
            include_options=include_options
        )
        
        if not data:
            logger.error("No data loaded")
            return self._generate_empty_result()
        
        # Filter to trading hours
        data = self.data_loader.filter_trading_hours(data)
        data = self.data_loader.filter_holidays(data)
        
        logger.info(f"Processing {len(data)} bars...")
        
        # Process each bar
        for i, slice in enumerate(data):
            self._process_bar(slice, strategy, symbol)
        
        # Close any open positions at end
        if self.position.is_long or self.position.is_short:
            self._close_position(data[-1], symbol, "End of backtest")
        
        # Calculate metrics
        logger.info("Calculating metrics...")
        metrics = self.metrics_calc.calculate(
            equity_curve=self.equity_curve,
            trades=[t.to_dict() for t in self.trades],
            start_date=self.start_date,
            end_date=self.end_date,
            initial_capital=self.initial_capital
        )
        
        # Generate result
        result = self._generate_result(strategy, symbol, metrics, data)
        
        logger.info(f"Backtest complete. Net P&L: ₹{metrics.net_profit:,.2f}")
        
        return result
    
    def _reset(self):
        """Reset engine state"""
        self.capital = self.initial_capital
        self.position = PositionState()
        self.positions = []
        self.trades = []
        self.equity_curve = [self.initial_capital]
        self.equity_dates = []
        self.feature_history = []
        self.simulator.reset()
    
    def _process_bar(
        self,
        slice: DataSlice,
        strategy: Strategy,
        symbol: str
    ):
        """Process a single bar"""
        bar = slice.bar
        features = slice.features
        
        # Update feature history
        self.feature_history.append(features)
        if len(self.feature_history) > self.max_history:
            self.feature_history.pop(0)
        
        # Add lookback features
        features_with_history = self._add_lookback_features(features)
        
        # Update unrealized P&L
        if self.position.is_long:
            self.position.unrealized_pnl = (bar.close - self.position.entry_price) * self.position.quantity
        elif self.position.is_short:
            self.position.unrealized_pnl = (self.position.entry_price - bar.close) * self.position.quantity
        
        # Check exits first (stop loss, target)
        if self._check_exits(bar, symbol):
            pass  # Position was closed
        else:
            # Get signal from strategy
            signal = strategy.on_bar(bar, features_with_history, self.position, slice)
            
            # Process signal
            self._process_signal(signal, bar, symbol, slice)
        
        # Update equity curve
        current_equity = self.capital + self.position.unrealized_pnl
        self.equity_curve.append(current_equity)
        self.equity_dates.append(bar.timestamp)
    
    def _add_lookback_features(self, features: Dict) -> Dict:
        """Add lookback features from history"""
        features_with_history = features.copy()
        
        if len(self.feature_history) > 1:
            # Previous bar features
            prev = self.feature_history[-2]
            features_with_history['prev_close'] = prev.get('price', 0)
            features_with_history['price_change'] = features.get('price', 0) - prev.get('price', 0)
            
            # Moving averages (if enough history)
            if len(self.feature_history) >= 20:
                closes = [f.get('price', 0) for f in self.feature_history[-20:]]
                features_with_history['sma_20'] = np.mean(closes)
            
            if len(self.feature_history) >= 50:
                closes = [f.get('price', 0) for f in self.feature_history[-50:]]
                features_with_history['sma_50'] = np.mean(closes)
        
        return features_with_history
    
    def _check_exits(self, bar: Bar, symbol: str) -> bool:
        """Check stop loss and target exits"""
        if not (self.position.is_long or self.position.is_short):
            return False
        
        # Check stop loss
        if self.position.stoploss:
            if self.position.is_long and bar.low <= self.position.stoploss:
                self._close_position_at_price(
                    self.position.stoploss,
                    bar.timestamp,
                    symbol,
                    "Stop Loss Hit"
                )
                return True
            elif self.position.is_short and bar.high >= self.position.stoploss:
                self._close_position_at_price(
                    self.position.stoploss,
                    bar.timestamp,
                    symbol,
                    "Stop Loss Hit"
                )
                return True
        
        # Check target
        if self.position.target:
            if self.position.is_long and bar.high >= self.position.target:
                self._close_position_at_price(
                    self.position.target,
                    bar.timestamp,
                    symbol,
                    "Target Hit"
                )
                return True
            elif self.position.is_short and bar.low <= self.position.target:
                self._close_position_at_price(
                    self.position.target,
                    bar.timestamp,
                    symbol,
                    "Target Hit"
                )
                return True
        
        return False
    
    def _process_signal(
        self,
        signal: Signal,
        bar: Bar,
        symbol: str,
        slice: DataSlice
    ):
        """Process trading signal"""
        if signal.signal_type == SignalType.NONE:
            return
        
        # Exit signals
        if signal.signal_type == SignalType.EXIT_LONG and self.position.is_long:
            self._close_position(slice, symbol, "Exit Signal")
            return
        
        if signal.signal_type == SignalType.EXIT_SHORT and self.position.is_short:
            self._close_position(slice, symbol, "Exit Signal")
            return
        
        # Entry signals (only if no position)
        if self.position.is_long or self.position.is_short:
            return
        
        quantity = signal.quantity or self.lot_size
        
        if signal.signal_type == SignalType.LONG:
            self._open_position(
                slice=slice,
                symbol=symbol,
                is_long=True,
                quantity=quantity,
                target=signal.target,
                stoploss=signal.stoploss,
                strike=signal.strike,
                expiry=signal.expiry
            )
        
        elif signal.signal_type == SignalType.SHORT:
            self._open_position(
                slice=slice,
                symbol=symbol,
                is_long=False,
                quantity=quantity,
                target=signal.target,
                stoploss=signal.stoploss,
                strike=signal.strike,
                expiry=signal.expiry
            )
    
    def _open_position(
        self,
        slice: DataSlice,
        symbol: str,
        is_long: bool,
        quantity: int,
        target: float = None,
        stoploss: float = None,
        strike: float = None,
        expiry: datetime = None
    ):
        """Open a new position"""
        bar = slice.bar
        
        self.position = PositionState(
            is_long=is_long,
            is_short=not is_long,
            entry_price=bar.close,
            entry_time=bar.timestamp,
            quantity=quantity,
            strike=strike,
            expiry=expiry,
            target=target,
            stoploss=stoploss,
            unrealized_pnl=0.0
        )
        
        logger.debug(
            f"{'LONG' if is_long else 'SHORT'} Entry: "
            f"{bar.timestamp} @ {bar.close:.2f}, qty={quantity}"
        )
    
    def _close_position(
        self,
        slice: DataSlice,
        symbol: str,
        reason: str = ""
    ):
        """Close current position at market"""
        self._close_position_at_price(
            slice.bar.close,
            slice.bar.timestamp,
            symbol,
            reason
        )
    
    def _close_position_at_price(
        self,
        exit_price: float,
        exit_time: datetime,
        symbol: str,
        reason: str = ""
    ):
        """Close position at specific price"""
        if not (self.position.is_long or self.position.is_short):
            return
        
        # Simulate trade
        trade = self.simulator.simulate_trade(
            entry_price=self.position.entry_price,
            exit_price=exit_price,
            quantity=self.position.quantity,
            is_buy=self.position.is_long,
            symbol=symbol,
            instrument_type=InstrumentType.CE if self.position.is_long else InstrumentType.PE,
            strike=self.position.strike,
            expiry=self.position.expiry,
            entry_timestamp=self.position.entry_time,
            exit_timestamp=exit_time
        )
        
        self.trades.append(trade)
        
        # Update capital
        self.capital += trade.net_pnl
        
        logger.debug(
            f"{'LONG' if self.position.is_long else 'SHORT'} Exit ({reason}): "
            f"{exit_time} @ {exit_price:.2f}, P&L={trade.net_pnl:,.2f}"
        )
        
        # Reset position
        self.positions.append(self.position)
        self.position = PositionState()
    
    def _generate_result(
        self,
        strategy: Strategy,
        symbol: str,
        metrics: PerformanceMetrics,
        data: List[DataSlice]
    ) -> Dict:
        """Generate backtest result dictionary"""
        
        # Monthly returns for heatmap
        monthly_returns = self.metrics_calc.get_monthly_returns(
            self.equity_curve,
            self.equity_dates
        )
        
        # Drawdown series
        drawdown_series = self.metrics_calc.get_drawdown_series(
            np.array(self.equity_curve)
        )
        
        return {
            'strategy': strategy.name,
            'symbol': symbol,
            'start_date': self.start_date.isoformat(),
            'end_date': self.end_date.isoformat(),
            'initial_capital': self.initial_capital,
            'final_capital': self.capital,
            
            # Metrics
            'metrics': {
                'total_return_pct': metrics.total_return_pct,
                'cagr': metrics.cagr,
                'max_drawdown_pct': metrics.max_drawdown_pct,
                'max_drawdown_amount': metrics.max_drawdown_amount,
                'sharpe_ratio': metrics.sharpe_ratio,
                'sortino_ratio': metrics.sortino_ratio,
                'calmar_ratio': metrics.calmar_ratio,
                'total_trades': metrics.total_trades,
                'winning_trades': metrics.winning_trades,
                'losing_trades': metrics.losing_trades,
                'win_rate': metrics.win_rate,
                'profit_factor': metrics.profit_factor,
                'avg_win': metrics.avg_win,
                'avg_loss': metrics.avg_loss,
                'avg_win_loss_ratio': metrics.avg_win_loss_ratio,
                'largest_win': metrics.largest_win,
                'largest_loss': metrics.largest_loss,
                'max_consecutive_wins': metrics.max_consecutive_wins,
                'max_consecutive_losses': metrics.max_consecutive_losses,
                'recovery_factor': metrics.recovery_factor,
                'expectancy': metrics.expectancy,
                'gross_profit': metrics.gross_profit,
                'gross_loss': metrics.gross_loss,
                'net_profit': metrics.net_profit,
            },
            
            # Charts data
            'equity_curve': self.equity_curve,
            'equity_dates': [d.isoformat() for d in self.equity_dates],
            'drawdown_series': drawdown_series.tolist() if len(drawdown_series) > 0 else [],
            'monthly_returns': monthly_returns,
            
            # Trades
            'trades': [t.to_dict() for t in self.trades],
            
            # Summary
            'summary': {
                'total_bars': len(data),
                'trading_days': metrics.trading_days,
                'avg_trades_per_day': metrics.avg_trades_per_day,
            }
        }
    
    def _generate_empty_result(self) -> Dict:
        """Generate empty result when no data"""
        return {
            'strategy': 'N/A',
            'symbol': 'N/A',
            'start_date': self.start_date.isoformat(),
            'end_date': self.end_date.isoformat(),
            'initial_capital': self.initial_capital,
            'final_capital': self.initial_capital,
            'metrics': {},
            'equity_curve': [],
            'equity_dates': [],
            'drawdown_series': [],
            'monthly_returns': {},
            'trades': [],
            'summary': {}
        }
    
    def generate_report(
        self,
        result: Dict,
        output_path: str = None
    ) -> str:
        """
        Generate HTML report from backtest result.
        
        Args:
            result: Backtest result dictionary
            output_path: Output path (optional)
        
        Returns:
            Path to generated report
        """
        return self.report_gen.generate(result, output_path)


# Example strategies
class DebitSpreadStrategy(Strategy):
    """
    Simple debit spread strategy for backtesting.
    
    Entry: Buy when VIX < 15 and price above SMA
    Exit: Target 50% profit or 25% stop loss
    """
    
    def __init__(self, params: Dict = None):
        super().__init__("DebitSpread", params)
        self.params = params or {
            'vix_threshold': 15,
            'target_pct': 0.5,
            'stoploss_pct': 0.25
        }
    
    def on_bar(
        self,
        bar: Bar,
        features: Dict,
        position: PositionState,
        data_slice: DataSlice = None
    ) -> Signal:
        
        # Exit logic handled by engine (target/stoploss)
        if position.is_long:
            return Signal(SignalType.NONE, bar.close, bar.timestamp)
        
        # Entry conditions
        vix = features.get('vix', 20)
        sma_20 = features.get('sma_20', bar.close)
        
        # Simple entry: Low VIX + price above SMA
        if vix < self.params['vix_threshold'] and bar.close > sma_20:
            target = bar.close * (1 + self.params['target_pct'])
            stoploss = bar.close * (1 - self.params['stoploss_pct'])
            
            return Signal(
                signal_type=SignalType.LONG,
                price=bar.close,
                timestamp=bar.timestamp,
                target=target,
                stoploss=stoploss
            )
        
        return Signal(SignalType.NONE, bar.close, bar.timestamp)


class MomentumStrategy(Strategy):
    """
    Momentum-based strategy.
    
    Entry: Price breaks above previous high
    Exit: Trailing stop or time-based exit
    """
    
    def __init__(self, params: Dict = None):
        super().__init__("Momentum", params)
        self.params = params or {
            'lookback': 20,
            'trailing_stop_pct': 0.02,
            'max_hold_bars': 60
        }
        self.bars_in_trade = 0
        self.highest_since_entry = 0
    
    def on_bar(
        self,
        bar: Bar,
        features: Dict,
        position: PositionState,
        data_slice: DataSlice = None
    ) -> Signal:
        
        if position.is_long:
            self.bars_in_trade += 1
            self.highest_since_entry = max(self.highest_since_entry, bar.high)
            
            # Time-based exit
            if self.bars_in_trade >= self.params['max_hold_bars']:
                return Signal(SignalType.EXIT_LONG, bar.close, bar.timestamp)
            
            # Trailing stop
            trailing_stop = self.highest_since_entry * (1 - self.params['trailing_stop_pct'])
            if bar.close < trailing_stop:
                return Signal(SignalType.EXIT_LONG, bar.close, bar.timestamp)
        
        else:
            # Entry: Price makes new high (simple momentum)
            sma_50 = features.get('sma_50', bar.close)
            
            if bar.close > sma_50 and features.get('price_change', 0) > 0:
                self.bars_in_trade = 0
                self.highest_since_entry = bar.high
                
                return Signal(
                    signal_type=SignalType.LONG,
                    price=bar.close,
                    timestamp=bar.timestamp
                )
        
        return Signal(SignalType.NONE, bar.close, bar.timestamp)

