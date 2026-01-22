#!/usr/bin/env python3
"""
MFT Trading System - Backtest Engine
=====================================

Event-driven backtesting framework:
- Load historical data from TimescaleDB
- Run strategies on historical data
- Simulate execution with slippage
- Generate performance reports

Features:
- Event-driven architecture
- Realistic slippage and fees
- Position sizing
- Risk management
- Performance metrics (Sharpe, Sortino, Max DD, etc.)
"""

import os
import sys
import json
import uuid
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass, field, asdict
from enum import Enum
import asyncio

import numpy as np
import pandas as pd

# Add project root
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, PROJECT_ROOT)

try:
    import psycopg2
    import yaml
except ImportError as e:
    print(f"Missing dependency: {e}")
    sys.exit(1)

logger = logging.getLogger(__name__)


# =============================================================================
# Data Structures
# =============================================================================

class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class OrderStatus(str, Enum):
    PENDING = "PENDING"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


@dataclass
class BacktestOrder:
    """Order in backtest."""
    order_id: str
    timestamp: datetime
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: int
    price: float = 0.0  # For limit orders
    
    status: OrderStatus = OrderStatus.PENDING
    filled_price: float = 0.0
    filled_quantity: int = 0
    slippage: float = 0.0
    fees: float = 0.0
    
    def to_dict(self) -> Dict:
        return {
            'order_id': self.order_id,
            'timestamp': self.timestamp.isoformat(),
            'symbol': self.symbol,
            'side': self.side.value,
            'order_type': self.order_type.value,
            'quantity': self.quantity,
            'price': self.price,
            'status': self.status.value,
            'filled_price': self.filled_price,
            'filled_quantity': self.filled_quantity,
            'slippage': self.slippage,
            'fees': self.fees
        }


@dataclass
class BacktestPosition:
    """Position in backtest."""
    symbol: str
    quantity: int = 0
    average_price: float = 0.0
    current_price: float = 0.0
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0
    
    def market_value(self) -> float:
        return self.quantity * self.current_price
    
    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class BacktestTrade:
    """Trade record."""
    trade_id: str
    order_id: str
    timestamp: datetime
    symbol: str
    side: OrderSide
    quantity: int
    price: float
    fees: float
    pnl: float = 0.0
    
    def to_dict(self) -> Dict:
        return {
            'trade_id': self.trade_id,
            'order_id': self.order_id,
            'timestamp': self.timestamp.isoformat(),
            'symbol': self.symbol,
            'side': self.side.value,
            'quantity': self.quantity,
            'price': self.price,
            'fees': self.fees,
            'pnl': self.pnl
        }


@dataclass
class Bar:
    """OHLCV bar."""
    timestamp: datetime
    symbol: str
    open: float
    high: float
    low: float
    close: float
    volume: int
    vix: float = 0.0


@dataclass
class EquityPoint:
    """Equity curve point."""
    timestamp: datetime
    equity: float
    cash: float
    positions_value: float
    unrealized_pnl: float
    realized_pnl: float


# =============================================================================
# Performance Metrics
# =============================================================================

@dataclass
class PerformanceMetrics:
    """Backtest performance metrics."""
    # Basic returns
    total_return: float = 0.0
    total_return_pct: float = 0.0
    annualized_return: float = 0.0
    
    # Risk metrics
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    calmar_ratio: float = 0.0
    
    # Drawdown
    max_drawdown: float = 0.0
    max_drawdown_duration_days: int = 0
    
    # Win/Loss
    win_rate: float = 0.0
    profit_factor: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    largest_win: float = 0.0
    largest_loss: float = 0.0
    
    # Activity
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    avg_trade_duration_hours: float = 0.0
    
    # Other
    volatility: float = 0.0
    beta: float = 0.0
    alpha: float = 0.0
    
    def to_dict(self) -> Dict:
        return asdict(self)


def calculate_metrics(
    trades: List[BacktestTrade],
    equity_curve: List[EquityPoint],
    initial_capital: float,
    risk_free_rate: float = 0.05
) -> PerformanceMetrics:
    """Calculate performance metrics from backtest results."""
    metrics = PerformanceMetrics()
    
    if not equity_curve:
        return metrics
    
    # Total return
    final_equity = equity_curve[-1].equity
    metrics.total_return = final_equity - initial_capital
    metrics.total_return_pct = (metrics.total_return / initial_capital) * 100
    
    # Days in backtest
    days = (equity_curve[-1].timestamp - equity_curve[0].timestamp).days
    if days > 0:
        metrics.annualized_return = ((final_equity / initial_capital) ** (365 / days) - 1) * 100
    
    # Daily returns
    equity_values = [p.equity for p in equity_curve]
    returns = []
    for i in range(1, len(equity_values)):
        if equity_values[i-1] > 0:
            returns.append((equity_values[i] - equity_values[i-1]) / equity_values[i-1])
    
    if returns:
        # Sharpe ratio
        mean_return = np.mean(returns)
        std_return = np.std(returns)
        if std_return > 0:
            daily_rf = risk_free_rate / 252
            metrics.sharpe_ratio = (mean_return - daily_rf) / std_return * np.sqrt(252)
        
        # Sortino ratio
        downside_returns = [r for r in returns if r < 0]
        if downside_returns:
            downside_std = np.std(downside_returns)
            if downside_std > 0:
                metrics.sortino_ratio = (mean_return - daily_rf) / downside_std * np.sqrt(252)
        
        # Volatility
        metrics.volatility = std_return * np.sqrt(252) * 100
    
    # Max drawdown
    peak = equity_values[0]
    max_dd = 0
    for value in equity_values:
        if value > peak:
            peak = value
        dd = (peak - value) / peak if peak > 0 else 0
        max_dd = max(max_dd, dd)
    metrics.max_drawdown = max_dd * 100
    
    # Calmar ratio
    if metrics.max_drawdown > 0:
        metrics.calmar_ratio = metrics.annualized_return / metrics.max_drawdown
    
    # Trade statistics
    if trades:
        metrics.total_trades = len(trades)
        
        wins = [t.pnl for t in trades if t.pnl > 0]
        losses = [t.pnl for t in trades if t.pnl < 0]
        
        metrics.winning_trades = len(wins)
        metrics.losing_trades = len(losses)
        
        if metrics.total_trades > 0:
            metrics.win_rate = metrics.winning_trades / metrics.total_trades * 100
        
        if wins:
            metrics.avg_win = np.mean(wins)
            metrics.largest_win = max(wins)
        
        if losses:
            metrics.avg_loss = np.mean(losses)
            metrics.largest_loss = min(losses)
        
        # Profit factor
        gross_profit = sum(wins) if wins else 0
        gross_loss = abs(sum(losses)) if losses else 0
        if gross_loss > 0:
            metrics.profit_factor = gross_profit / gross_loss
    
    return metrics


# =============================================================================
# Backtest Configuration
# =============================================================================

@dataclass
class BacktestConfig:
    """Backtest configuration."""
    # Data
    start_date: datetime = None
    end_date: datetime = None
    symbols: List[str] = field(default_factory=lambda: ['NIFTY', 'BANKNIFTY'])
    interval: str = '5minute'
    
    # Capital
    initial_capital: float = 1000000.0
    
    # Execution
    slippage_bps: float = 2.0       # Slippage in basis points
    commission_per_trade: float = 20.0
    commission_pct: float = 0.0003  # 0.03%
    
    # Risk
    max_position_size: float = 0.20  # 20% of capital
    stop_loss_pct: float = 0.02      # 2% stop loss
    
    # Strategy parameters
    strategy_params: Dict[str, Any] = field(default_factory=dict)


# =============================================================================
# Backtest Engine
# =============================================================================

class BacktestEngine:
    """Event-driven backtest engine."""
    
    def __init__(self, config: BacktestConfig):
        self.config = config
        self.backtest_id = str(uuid.uuid4())[:8]
        
        # State
        self.cash = config.initial_capital
        self.positions: Dict[str, BacktestPosition] = {}
        self.orders: List[BacktestOrder] = []
        self.trades: List[BacktestTrade] = []
        self.equity_curve: List[EquityPoint] = []
        
        # Data
        self.data: Dict[str, pd.DataFrame] = {}
        self.current_bar: Dict[str, Bar] = {}
        self.bar_index = 0
        
        # Strategy callback
        self.strategy_func: Optional[Callable] = None
        
        # Database connection
        self.db_config = self._load_db_config()
        
    def _load_db_config(self) -> Dict:
        """Load database configuration."""
        config = {
            'host': 'localhost',
            'port': 5434,
            'dbname': 'mft_timeseries',
            'user': 'mft_admin',
            'password': ''
        }
        
        creds_path = os.path.join(PROJECT_ROOT, 'config', 'credentials.yaml')
        if os.path.exists(creds_path):
            try:
                with open(creds_path) as f:
                    creds = yaml.safe_load(f)
                    ts_creds = creds.get('databases', {}).get('timescaledb', {})
                    if ts_creds:
                        config['host'] = ts_creds.get('host', config['host'])
                        if config['host'] in ['timescale-primary', 'timescale-pgpool']:
                            config['host'] = 'localhost'
                        config['port'] = ts_creds.get('port', config['port'])
                        config['dbname'] = ts_creds.get('database', config['dbname'])
                        config['user'] = ts_creds.get('username', config['user'])
                        config['password'] = ts_creds.get('password', config['password'])
            except Exception as e:
                logger.warning(f"Could not load db config: {e}")
        
        return config
    
    def load_data(self) -> bool:
        """Load historical data from TimescaleDB."""
        try:
            conn = psycopg2.connect(**self.db_config)
            
            # Instrument tokens
            TOKENS = {
                'NIFTY': 256265,
                'BANKNIFTY': 260105,
                'VIX': 264969
            }
            
            for symbol in self.config.symbols:
                token = TOKENS.get(symbol)
                if not token:
                    continue
                
                query = """
                    SELECT timestamp, open, high, low, close, volume
                    FROM spot_ohlcv
                    WHERE instrument_token = %s
                      AND timestamp >= %s
                      AND timestamp <= %s
                    ORDER BY timestamp
                """
                
                df = pd.read_sql_query(
                    query, conn,
                    params=(token, self.config.start_date, self.config.end_date),
                    parse_dates=['timestamp']
                )
                
                if not df.empty:
                    df.set_index('timestamp', inplace=True)
                    self.data[symbol] = df
                    logger.info(f"Loaded {len(df)} bars for {symbol}")
            
            conn.close()
            return len(self.data) > 0
            
        except Exception as e:
            logger.error(f"Error loading data: {e}")
            return False
    
    def set_strategy(self, strategy_func: Callable):
        """Set strategy function to be called on each bar."""
        self.strategy_func = strategy_func
    
    def run(self) -> PerformanceMetrics:
        """Run backtest."""
        if not self.data:
            if not self.load_data():
                raise ValueError("No data loaded for backtest")
        
        # Get all timestamps
        all_timestamps = set()
        for df in self.data.values():
            all_timestamps.update(df.index.tolist())
        timestamps = sorted(all_timestamps)
        
        logger.info(f"Running backtest: {len(timestamps)} bars")
        
        # Initialize equity
        self._record_equity(timestamps[0] if timestamps else datetime.now())
        
        # Process each bar
        for ts in timestamps:
            # Update current bars
            for symbol, df in self.data.items():
                if ts in df.index:
                    row = df.loc[ts]
                    self.current_bar[symbol] = Bar(
                        timestamp=ts,
                        symbol=symbol,
                        open=row['open'],
                        high=row['high'],
                        low=row['low'],
                        close=row['close'],
                        volume=row['volume']
                    )
            
            # Update positions with current prices
            self._update_positions()
            
            # Process pending orders
            self._process_orders()
            
            # Call strategy
            if self.strategy_func:
                self.strategy_func(self, ts)
            
            # Record equity
            self._record_equity(ts)
            
            self.bar_index += 1
        
        # Calculate metrics
        metrics = calculate_metrics(
            self.trades,
            self.equity_curve,
            self.config.initial_capital
        )
        
        logger.info(f"Backtest complete: Return={metrics.total_return_pct:.2f}%, "
                   f"Sharpe={metrics.sharpe_ratio:.2f}, MaxDD={metrics.max_drawdown:.2f}%")
        
        return metrics
    
    # =========================================================================
    # Order Management
    # =========================================================================
    
    def place_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: int,
        order_type: OrderType = OrderType.MARKET,
        price: float = 0.0
    ) -> str:
        """Place an order."""
        order = BacktestOrder(
            order_id=f"{self.backtest_id}-{len(self.orders)+1:04d}",
            timestamp=self.current_bar.get(symbol, Bar(datetime.now(), symbol, 0, 0, 0, 0, 0)).timestamp,
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            price=price
        )
        
        self.orders.append(order)
        return order.order_id
    
    def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order."""
        for order in self.orders:
            if order.order_id == order_id and order.status == OrderStatus.PENDING:
                order.status = OrderStatus.CANCELLED
                return True
        return False
    
    def _process_orders(self):
        """Process pending orders."""
        for order in self.orders:
            if order.status != OrderStatus.PENDING:
                continue
            
            bar = self.current_bar.get(order.symbol)
            if not bar:
                continue
            
            # Determine fill price
            fill_price = 0.0
            
            if order.order_type == OrderType.MARKET:
                # Market order fills at close with slippage
                slippage_mult = self.config.slippage_bps / 10000
                if order.side == OrderSide.BUY:
                    fill_price = bar.close * (1 + slippage_mult)
                else:
                    fill_price = bar.close * (1 - slippage_mult)
                    
            elif order.order_type == OrderType.LIMIT:
                # Limit order fills if price crosses
                if order.side == OrderSide.BUY and bar.low <= order.price:
                    fill_price = min(order.price, bar.close)
                elif order.side == OrderSide.SELL and bar.high >= order.price:
                    fill_price = max(order.price, bar.close)
            
            if fill_price > 0:
                self._fill_order(order, fill_price)
    
    def _fill_order(self, order: BacktestOrder, fill_price: float):
        """Fill an order."""
        # Calculate costs
        turnover = order.quantity * fill_price
        fees = max(self.config.commission_per_trade, turnover * self.config.commission_pct)
        slippage = abs(fill_price - self.current_bar[order.symbol].close)
        
        # Check cash for buys
        if order.side == OrderSide.BUY:
            total_cost = turnover + fees
            if total_cost > self.cash:
                order.status = OrderStatus.REJECTED
                return
        
        # Update order
        order.status = OrderStatus.FILLED
        order.filled_price = fill_price
        order.filled_quantity = order.quantity
        order.slippage = slippage
        order.fees = fees
        
        # Update cash
        if order.side == OrderSide.BUY:
            self.cash -= (turnover + fees)
        else:
            self.cash += (turnover - fees)
        
        # Update position
        pos = self.positions.get(order.symbol, BacktestPosition(symbol=order.symbol))
        
        pnl = 0.0
        if order.side == OrderSide.BUY:
            if pos.quantity >= 0:
                # Adding to long
                total_cost = pos.quantity * pos.average_price + order.quantity * fill_price
                pos.quantity += order.quantity
                pos.average_price = total_cost / pos.quantity if pos.quantity > 0 else 0
            else:
                # Covering short
                cover_qty = min(order.quantity, -pos.quantity)
                pnl = cover_qty * (pos.average_price - fill_price)
                pos.realized_pnl += pnl
                pos.quantity += order.quantity
                if pos.quantity > 0:
                    pos.average_price = fill_price
        else:
            if pos.quantity <= 0:
                # Adding to short
                total_cost = abs(pos.quantity) * pos.average_price + order.quantity * fill_price
                pos.quantity -= order.quantity
                pos.average_price = total_cost / abs(pos.quantity) if pos.quantity != 0 else 0
            else:
                # Closing long
                close_qty = min(order.quantity, pos.quantity)
                pnl = close_qty * (fill_price - pos.average_price)
                pos.realized_pnl += pnl
                pos.quantity -= order.quantity
                if pos.quantity < 0:
                    pos.average_price = fill_price
        
        # Store or remove position
        if pos.quantity != 0:
            self.positions[order.symbol] = pos
        elif order.symbol in self.positions:
            del self.positions[order.symbol]
        
        # Record trade
        trade = BacktestTrade(
            trade_id=f"T{len(self.trades)+1:06d}",
            order_id=order.order_id,
            timestamp=order.timestamp,
            symbol=order.symbol,
            side=order.side,
            quantity=order.quantity,
            price=fill_price,
            fees=fees,
            pnl=pnl
        )
        self.trades.append(trade)
    
    def _update_positions(self):
        """Update position prices and P&L."""
        for symbol, pos in self.positions.items():
            bar = self.current_bar.get(symbol)
            if bar:
                pos.current_price = bar.close
                pos.unrealized_pnl = pos.quantity * (bar.close - pos.average_price)
    
    def _record_equity(self, timestamp: datetime):
        """Record equity curve point."""
        positions_value = sum(p.market_value() for p in self.positions.values())
        unrealized_pnl = sum(p.unrealized_pnl for p in self.positions.values())
        realized_pnl = sum(p.realized_pnl for p in self.positions.values())
        
        point = EquityPoint(
            timestamp=timestamp,
            equity=self.cash + positions_value,
            cash=self.cash,
            positions_value=positions_value,
            unrealized_pnl=unrealized_pnl,
            realized_pnl=realized_pnl
        )
        self.equity_curve.append(point)
    
    # =========================================================================
    # Query Methods
    # =========================================================================
    
    def get_position(self, symbol: str) -> Optional[BacktestPosition]:
        """Get current position."""
        return self.positions.get(symbol)
    
    def get_bar(self, symbol: str) -> Optional[Bar]:
        """Get current bar."""
        return self.current_bar.get(symbol)
    
    def get_equity(self) -> float:
        """Get current equity."""
        positions_value = sum(p.market_value() for p in self.positions.values())
        return self.cash + positions_value
    
    def get_results(self) -> Dict:
        """Get backtest results."""
        metrics = calculate_metrics(
            self.trades,
            self.equity_curve,
            self.config.initial_capital
        )
        
        return {
            'backtest_id': self.backtest_id,
            'config': {
                'start_date': self.config.start_date.isoformat() if self.config.start_date else None,
                'end_date': self.config.end_date.isoformat() if self.config.end_date else None,
                'symbols': self.config.symbols,
                'initial_capital': self.config.initial_capital
            },
            'metrics': metrics.to_dict(),
            'summary': {
                'total_trades': len(self.trades),
                'final_equity': self.equity_curve[-1].equity if self.equity_curve else self.config.initial_capital,
                'total_pnl': metrics.total_return,
                'total_return_pct': metrics.total_return_pct
            },
            'trades': [t.to_dict() for t in self.trades[-100:]],  # Last 100 trades
            'equity_curve': [
                {'timestamp': p.timestamp.isoformat(), 'equity': p.equity}
                for p in self.equity_curve[::max(1, len(self.equity_curve)//100)]  # Sample 100 points
            ]
        }


# =============================================================================
# Example Strategy
# =============================================================================

def simple_ma_strategy(engine: BacktestEngine, timestamp: datetime):
    """Simple moving average crossover strategy."""
    for symbol in engine.config.symbols:
        if symbol not in engine.data:
            continue
        
        df = engine.data[symbol]
        idx = df.index.get_loc(timestamp) if timestamp in df.index else -1
        
        if idx < 20:  # Need at least 20 bars
            continue
        
        # Calculate MAs
        close_prices = df['close'].iloc[idx-20:idx+1]
        ma_fast = close_prices.iloc[-5:].mean()
        ma_slow = close_prices.iloc[-20:].mean()
        
        pos = engine.get_position(symbol)
        current_qty = pos.quantity if pos else 0
        
        # Trading logic
        if ma_fast > ma_slow and current_qty <= 0:
            # Buy signal
            engine.place_order(symbol, OrderSide.BUY, 50, OrderType.MARKET)
            
        elif ma_fast < ma_slow and current_qty >= 0:
            # Sell signal
            if current_qty > 0:
                engine.place_order(symbol, OrderSide.SELL, current_qty, OrderType.MARKET)

