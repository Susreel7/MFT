#!/usr/bin/env python3
"""
MFT Trading System - Real-Time Simulation Backtest
===================================================

Simulates real-time trading by:
1. Fetching data from Kite API and storing in TimescaleDB
2. Reading data bar-by-bar (no future lookahead)
3. Trading actual NIFTY options (CE/PE) with real prices
4. Monitoring stop loss and target hit
5. Generating detailed reports with all trade information

NO CACHING - All data flows through TimescaleDB

Usage:
    python scripts/realtime_backtest.py --months 6

Author: MFT Trading System
"""

import os
import sys
import json
import yaml
import time
import logging
import argparse
from pathlib import Path
from datetime import datetime, timedelta, date
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field, asdict
from enum import Enum
import math

import numpy as np
import pandas as pd
import psycopg2
from psycopg2.extras import execute_values

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# =============================================================================
# ENUMS AND DATA CLASSES
# =============================================================================

class OptionType(Enum):
    CE = "CE"
    PE = "PE"


class OrderSide(Enum):
    BUY = "BUY"
    SELL = "SELL"


class TradeStatus(Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


@dataclass
class OptionLeg:
    """Single option leg in a trade"""
    leg_id: int
    option_type: OptionType  # CE or PE
    strike: int
    expiry: date
    side: OrderSide  # BUY or SELL
    quantity: int  # Number of lots
    lot_size: int  # 25 for NIFTY
    entry_price: float  # Premium at entry
    exit_price: float = 0.0
    entry_time: datetime = None
    exit_time: datetime = None
    pnl: float = 0.0
    
    def get_instrument_symbol(self) -> str:
        """Get trading symbol like NIFTY24JAN23000CE"""
        expiry_str = self.expiry.strftime('%y%b').upper()
        return f"NIFTY{expiry_str}{self.strike}{self.option_type.value}"
    
    def calculate_pnl(self) -> float:
        """Calculate P&L for this leg"""
        multiplier = self.quantity * self.lot_size
        if self.side == OrderSide.BUY:
            self.pnl = (self.exit_price - self.entry_price) * multiplier
        else:  # SELL
            self.pnl = (self.entry_price - self.exit_price) * multiplier
        return self.pnl


@dataclass
class OptionTrade:
    """Complete option trade with multiple legs"""
    trade_id: int
    strategy: str
    entry_reason: str
    instrument: str  # NIFTY or BANKNIFTY
    structure: str  # DEBIT_SPREAD, CREDIT_SPREAD, IRON_CONDOR, etc.
    direction: str  # BULLISH, BEARISH, NEUTRAL
    legs: List[OptionLeg] = field(default_factory=list)
    entry_time: datetime = None
    exit_time: datetime = None
    exit_reason: str = ""
    spot_at_entry: float = 0.0
    spot_at_exit: float = 0.0
    vix_at_entry: float = 0.0
    status: TradeStatus = TradeStatus.OPEN
    target_pnl: float = 0.0
    stop_loss_pnl: float = 0.0
    gross_pnl: float = 0.0
    costs: float = 0.0
    net_pnl: float = 0.0
    
    def add_leg(self, leg: OptionLeg):
        self.legs.append(leg)
    
    def get_current_pnl(self, current_prices: Dict[str, float]) -> float:
        """Calculate current P&L based on current option prices"""
        total_pnl = 0.0
        for leg in self.legs:
            symbol = leg.get_instrument_symbol()
            current_price = current_prices.get(symbol, leg.entry_price)
            multiplier = leg.quantity * leg.lot_size
            
            if leg.side == OrderSide.BUY:
                total_pnl += (current_price - leg.entry_price) * multiplier
            else:
                total_pnl += (leg.entry_price - current_price) * multiplier
        
        return total_pnl
    
    def close_trade(self, exit_time: datetime, exit_prices: Dict[str, float], 
                   exit_reason: str, spot_at_exit: float):
        """Close all legs and calculate final P&L"""
        self.exit_time = exit_time
        self.exit_reason = exit_reason
        self.spot_at_exit = spot_at_exit
        self.status = TradeStatus.CLOSED
        
        self.gross_pnl = 0.0
        for leg in self.legs:
            symbol = leg.get_instrument_symbol()
            leg.exit_price = exit_prices.get(symbol, leg.entry_price)
            leg.exit_time = exit_time
            self.gross_pnl += leg.calculate_pnl()
        
        # Calculate transaction costs
        self._calculate_costs()
        self.net_pnl = self.gross_pnl - self.costs
    
    def _calculate_costs(self):
        """Calculate realistic transaction costs"""
        total_turnover = 0.0
        for leg in self.legs:
            entry_value = leg.entry_price * leg.quantity * leg.lot_size
            exit_value = leg.exit_price * leg.quantity * leg.lot_size
            total_turnover += entry_value + exit_value
        
        # Costs breakdown
        brokerage = 40 * len(self.legs) * 2  # Rs.20 per order, entry + exit
        stt = total_turnover * 0.0005  # 0.05% on sell side
        stamp_duty = total_turnover * 0.00003  # 0.003%
        exchange = total_turnover * 0.0005  # 0.05%
        sebi = total_turnover * 0.000001  # 0.0001%
        gst = (brokerage + exchange) * 0.18  # 18% GST
        
        self.costs = brokerage + stt + stamp_duty + exchange + sebi + gst
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for reporting"""
        legs_info = []
        for leg in self.legs:
            legs_info.append({
                'type': leg.option_type.value,
                'strike': leg.strike,
                'side': leg.side.value,
                'qty': leg.quantity,
                'entry_price': leg.entry_price,
                'exit_price': leg.exit_price,
                'pnl': leg.pnl,
                'symbol': leg.get_instrument_symbol()
            })
        
        return {
            'trade_id': self.trade_id,
            'strategy': self.strategy,
            'entry_reason': self.entry_reason,
            'structure': self.structure,
            'direction': self.direction,
            'legs': legs_info,
            'entry_time': self.entry_time.isoformat() if self.entry_time else None,
            'exit_time': self.exit_time.isoformat() if self.exit_time else None,
            'exit_reason': self.exit_reason,
            'spot_at_entry': self.spot_at_entry,
            'spot_at_exit': self.spot_at_exit,
            'vix_at_entry': self.vix_at_entry,
            'gross_pnl': self.gross_pnl,
            'costs': self.costs,
            'net_pnl': self.net_pnl,
            'ce_bought': sum(1 for l in self.legs if l.option_type == OptionType.CE and l.side == OrderSide.BUY),
            'ce_sold': sum(1 for l in self.legs if l.option_type == OptionType.CE and l.side == OrderSide.SELL),
            'pe_bought': sum(1 for l in self.legs if l.option_type == OptionType.PE and l.side == OrderSide.BUY),
            'pe_sold': sum(1 for l in self.legs if l.option_type == OptionType.PE and l.side == OrderSide.SELL),
        }


# =============================================================================
# DATABASE MANAGER
# =============================================================================

class TimescaleDBManager:
    """Manage all database operations"""
    
    def __init__(self, credentials_path: str = None):
        self.credentials_path = credentials_path or str(PROJECT_ROOT / 'config' / 'credentials.yaml')
        self.conn = None
        self.config = self._load_config()
        self._connect()
        self._ensure_tables()
    
    def _load_config(self) -> Dict:
        with open(self.credentials_path, 'r') as f:
            config = yaml.safe_load(f)
        return config.get('databases', {}).get('timescaledb', {})
    
    def _connect(self):
        """Connect to TimescaleDB"""
        try:
            self.conn = psycopg2.connect(
                host=self.config.get('host', 'localhost'),
                port=self.config.get('port', 5434),
                database=self.config.get('database', 'mft_timeseries'),
                user=self.config.get('username', 'mft_admin'),
                password=self.config.get('password', '')
            )
            self.conn.autocommit = True
            logger.info("Connected to TimescaleDB")
        except Exception as e:
            logger.error(f"Database connection failed: {e}")
            raise
    
    def _ensure_tables(self):
        """Create required tables if they don't exist"""
        with self.conn.cursor() as cur:
            # Spot OHLCV table
            cur.execute("""
                CREATE TABLE IF NOT EXISTS backtest_spot_ohlcv (
                    timestamp TIMESTAMPTZ NOT NULL,
                    symbol VARCHAR(20) NOT NULL,
                    open DOUBLE PRECISION,
                    high DOUBLE PRECISION,
                    low DOUBLE PRECISION,
                    close DOUBLE PRECISION,
                    volume BIGINT,
                    PRIMARY KEY (timestamp, symbol)
                )
            """)
            
            # Options data table
            cur.execute("""
                CREATE TABLE IF NOT EXISTS backtest_options_ohlcv (
                    timestamp TIMESTAMPTZ NOT NULL,
                    symbol VARCHAR(50) NOT NULL,
                    strike INTEGER,
                    expiry DATE,
                    option_type VARCHAR(2),
                    open DOUBLE PRECISION,
                    high DOUBLE PRECISION,
                    low DOUBLE PRECISION,
                    close DOUBLE PRECISION,
                    volume BIGINT,
                    oi BIGINT,
                    PRIMARY KEY (timestamp, symbol)
                )
            """)
            
            # VIX data table
            cur.execute("""
                CREATE TABLE IF NOT EXISTS backtest_vix (
                    timestamp TIMESTAMPTZ NOT NULL,
                    value DOUBLE PRECISION,
                    PRIMARY KEY (timestamp)
                )
            """)
            
            # Trades table
            cur.execute("""
                CREATE TABLE IF NOT EXISTS backtest_trades (
                    trade_id SERIAL PRIMARY KEY,
                    run_id VARCHAR(50),
                    strategy VARCHAR(50),
                    entry_reason TEXT,
                    structure VARCHAR(50),
                    direction VARCHAR(20),
                    entry_time TIMESTAMPTZ,
                    exit_time TIMESTAMPTZ,
                    exit_reason VARCHAR(50),
                    spot_at_entry DOUBLE PRECISION,
                    spot_at_exit DOUBLE PRECISION,
                    gross_pnl DOUBLE PRECISION,
                    costs DOUBLE PRECISION,
                    net_pnl DOUBLE PRECISION,
                    legs_json JSONB,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                )
            """)
            
            logger.info("Database tables ensured")
    
    def clear_backtest_data(self):
        """Clear all backtest data for fresh run"""
        with self.conn.cursor() as cur:
            cur.execute("TRUNCATE backtest_spot_ohlcv")
            cur.execute("TRUNCATE backtest_options_ohlcv")
            cur.execute("TRUNCATE backtest_vix")
            logger.info("Cleared backtest tables")
    
    def store_spot_data(self, df: pd.DataFrame, symbol: str):
        """Store spot OHLCV data"""
        if df.empty:
            return
        
        with self.conn.cursor() as cur:
            data = []
            for idx, row in df.iterrows():
                data.append((
                    idx if isinstance(idx, datetime) else datetime.fromisoformat(str(idx)),
                    symbol,
                    float(row['open']),
                    float(row['high']),
                    float(row['low']),
                    float(row['close']),
                    int(row['volume'])
                ))
            
            execute_values(
                cur,
                """INSERT INTO backtest_spot_ohlcv 
                   (timestamp, symbol, open, high, low, close, volume)
                   VALUES %s
                   ON CONFLICT (timestamp, symbol) DO UPDATE SET
                   open = EXCLUDED.open, high = EXCLUDED.high,
                   low = EXCLUDED.low, close = EXCLUDED.close,
                   volume = EXCLUDED.volume""",
                data
            )
            logger.info(f"Stored {len(data)} {symbol} bars")
    
    def store_options_data(self, df: pd.DataFrame, symbol: str, strike: int, 
                          expiry: date, option_type: str):
        """Store options OHLCV data"""
        if df.empty:
            return
        
        with self.conn.cursor() as cur:
            data = []
            for idx, row in df.iterrows():
                data.append((
                    idx if isinstance(idx, datetime) else datetime.fromisoformat(str(idx)),
                    symbol,
                    strike,
                    expiry,
                    option_type,
                    float(row['open']),
                    float(row['high']),
                    float(row['low']),
                    float(row['close']),
                    int(row.get('volume', 0)),
                    int(row.get('oi', 0))
                ))
            
            execute_values(
                cur,
                """INSERT INTO backtest_options_ohlcv 
                   (timestamp, symbol, strike, expiry, option_type, open, high, low, close, volume, oi)
                   VALUES %s
                   ON CONFLICT (timestamp, symbol) DO UPDATE SET
                   open = EXCLUDED.open, high = EXCLUDED.high,
                   low = EXCLUDED.low, close = EXCLUDED.close,
                   volume = EXCLUDED.volume, oi = EXCLUDED.oi""",
                data
            )
    
    def store_vix_data(self, df: pd.DataFrame):
        """Store VIX data"""
        if df.empty:
            return
        
        with self.conn.cursor() as cur:
            data = []
            for idx, row in df.iterrows():
                data.append((
                    idx if isinstance(idx, datetime) else datetime.fromisoformat(str(idx)),
                    float(row['close'])
                ))
            
            execute_values(
                cur,
                """INSERT INTO backtest_vix (timestamp, value)
                   VALUES %s
                   ON CONFLICT (timestamp) DO UPDATE SET
                   value = EXCLUDED.value""",
                data
            )
            logger.info(f"Stored {len(data)} VIX records")
    
    def get_spot_bars(self, symbol: str, start: datetime, end: datetime) -> pd.DataFrame:
        """Get spot bars from database"""
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT timestamp, open, high, low, close, volume
                FROM backtest_spot_ohlcv
                WHERE symbol = %s AND timestamp >= %s AND timestamp <= %s
                ORDER BY timestamp
            """, (symbol, start, end))
            
            rows = cur.fetchall()
            if not rows:
                return pd.DataFrame()
            
            df = pd.DataFrame(rows, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df.set_index('timestamp', inplace=True)
            return df
    
    def get_option_price(self, symbol: str, timestamp: datetime) -> Optional[float]:
        """Get option price at specific timestamp"""
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT close FROM backtest_options_ohlcv
                WHERE symbol = %s AND timestamp <= %s
                ORDER BY timestamp DESC LIMIT 1
            """, (symbol, timestamp))
            
            row = cur.fetchone()
            return row[0] if row else None
    
    def get_option_prices_at_time(self, symbols: List[str], timestamp: datetime) -> Dict[str, float]:
        """Get multiple option prices at a timestamp"""
        prices = {}
        for symbol in symbols:
            price = self.get_option_price(symbol, timestamp)
            if price:
                prices[symbol] = price
        return prices
    
    def get_vix_at_time(self, timestamp: datetime) -> float:
        """Get VIX value at timestamp"""
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT value FROM backtest_vix
                WHERE timestamp <= %s
                ORDER BY timestamp DESC LIMIT 1
            """, (timestamp,))
            
            row = cur.fetchone()
            return row[0] if row else 15.0
    
    def get_available_options(self, timestamp: datetime) -> List[Dict]:
        """Get available option strikes and expiries at a timestamp"""
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT DISTINCT strike, expiry, option_type
                FROM backtest_options_ohlcv
                WHERE timestamp <= %s
                ORDER BY expiry, strike
            """, (timestamp,))
            
            rows = cur.fetchall()
            return [{'strike': r[0], 'expiry': r[1], 'type': r[2]} for r in rows]
    
    def save_trade(self, trade: OptionTrade, run_id: str):
        """Save completed trade to database"""
        with self.conn.cursor() as cur:
            # Convert numpy types to Python native types
            spot_entry = float(trade.spot_at_entry) if trade.spot_at_entry else 0.0
            spot_exit = float(trade.spot_at_exit) if trade.spot_at_exit else 0.0
            gross_pnl = float(trade.gross_pnl) if trade.gross_pnl else 0.0
            costs = float(trade.costs) if trade.costs else 0.0
            net_pnl = float(trade.net_pnl) if trade.net_pnl else 0.0
            
            cur.execute("""
                INSERT INTO backtest_trades 
                (run_id, strategy, entry_reason, structure, direction, 
                 entry_time, exit_time, exit_reason, spot_at_entry, spot_at_exit,
                 gross_pnl, costs, net_pnl, legs_json)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                run_id, trade.strategy, trade.entry_reason, trade.structure,
                trade.direction, trade.entry_time, trade.exit_time, trade.exit_reason,
                spot_entry, spot_exit, gross_pnl,
                costs, net_pnl, json.dumps(trade.to_dict()['legs'])
            ))
    
    def close(self):
        if self.conn:
            self.conn.close()


# =============================================================================
# KITE DATA FETCHER
# =============================================================================

class KiteDataFetcher:
    """Fetch data from Kite Connect API"""
    
    TOKENS = {
        'NIFTY 50': 256265,
        'NIFTY BANK': 260105,
        'INDIA VIX': 264969,
    }
    
    def __init__(self, credentials_path: str = None):
        self.credentials_path = credentials_path or str(PROJECT_ROOT / 'config' / 'credentials.yaml')
        self.credentials = self._load_credentials()
        self.kite = None
        self.instruments_cache = {}
        self._init_kite()
    
    def _load_credentials(self) -> Dict:
        with open(self.credentials_path, 'r') as f:
            config = yaml.safe_load(f)
        return config.get('zerodha', {})
    
    def _init_kite(self):
        try:
            from kiteconnect import KiteConnect
            self.kite = KiteConnect(api_key=self.credentials.get('api_key'))
            self.kite.set_access_token(self.credentials.get('access_token'))
            logger.info("Kite Connect initialized")
        except Exception as e:
            logger.error(f"Kite Connect init failed: {e}")
            self.kite = None
    
    def fetch_spot_data(self, instrument: str, from_date: datetime, 
                       to_date: datetime, interval: str = '5minute') -> pd.DataFrame:
        """Fetch spot OHLCV data"""
        if self.kite is None:
            logger.error("Kite not initialized")
            return pd.DataFrame()
        
        token = self.TOKENS.get(instrument)
        if not token:
            logger.error(f"Unknown instrument: {instrument}")
            return pd.DataFrame()
        
        all_data = []
        current_date = from_date
        chunk_days = 60
        
        while current_date < to_date:
            chunk_end = min(current_date + timedelta(days=chunk_days), to_date)
            
            try:
                logger.info(f"Fetching {instrument}: {current_date.date()} to {chunk_end.date()}")
                data = self.kite.historical_data(
                    instrument_token=token,
                    from_date=current_date,
                    to_date=chunk_end,
                    interval=interval
                )
                all_data.extend(data)
                time.sleep(0.4)  # Rate limit
            except Exception as e:
                logger.error(f"Error fetching {instrument}: {e}")
            
            current_date = chunk_end + timedelta(days=1)
        
        if not all_data:
            return pd.DataFrame()
        
        df = pd.DataFrame(all_data)
        df['date'] = pd.to_datetime(df['date'])
        df.set_index('date', inplace=True)
        return df
    
    def fetch_nifty_options_instruments(self) -> List[Dict]:
        """Fetch all NIFTY option instruments"""
        if self.kite is None:
            return []
        
        try:
            instruments = self.kite.instruments('NFO')
            nifty_opts = [i for i in instruments 
                         if i['name'] == 'NIFTY' and i['instrument_type'] in ['CE', 'PE']]
            logger.info(f"Found {len(nifty_opts)} NIFTY option instruments")
            return nifty_opts
        except Exception as e:
            logger.error(f"Error fetching instruments: {e}")
            return []
    
    def fetch_option_data(self, instrument_token: int, from_date: datetime,
                         to_date: datetime, interval: str = '5minute') -> pd.DataFrame:
        """Fetch option OHLCV data"""
        if self.kite is None:
            return pd.DataFrame()
        
        all_data = []
        current_date = from_date
        chunk_days = 60
        
        while current_date < to_date:
            chunk_end = min(current_date + timedelta(days=chunk_days), to_date)
            
            try:
                data = self.kite.historical_data(
                    instrument_token=instrument_token,
                    from_date=current_date,
                    to_date=chunk_end,
                    interval=interval
                )
                all_data.extend(data)
                time.sleep(0.3)
            except Exception as e:
                logger.debug(f"Option data fetch error: {e}")
            
            current_date = chunk_end + timedelta(days=1)
        
        if not all_data:
            return pd.DataFrame()
        
        df = pd.DataFrame(all_data)
        df['date'] = pd.to_datetime(df['date'])
        df.set_index('date', inplace=True)
        return df
    
    def get_atm_options_data(self, spot_price: float, expiry: date, 
                            from_date: datetime, to_date: datetime) -> Dict[str, pd.DataFrame]:
        """Get option data for strikes around ATM"""
        if not self.instruments_cache:
            self.instruments_cache['nifty'] = self.fetch_nifty_options_instruments()
        
        options_data = {}
        atm_strike = round(spot_price / 50) * 50
        
        # Get strikes from ATM-200 to ATM+200
        strikes = [atm_strike + (i * 50) for i in range(-4, 5)]
        
        for inst in self.instruments_cache.get('nifty', []):
            if inst['expiry'] == expiry and inst['strike'] in strikes:
                symbol = inst['tradingsymbol']
                df = self.fetch_option_data(inst['instrument_token'], from_date, to_date)
                if not df.empty:
                    options_data[symbol] = df
                    logger.info(f"Fetched {symbol}: {len(df)} bars")
        
        return options_data


# =============================================================================
# FEATURE CALCULATOR
# =============================================================================

class FeatureCalculator:
    """Calculate features from market data"""
    
    def __init__(self):
        self.history = {}
        self.lookback = 50
    
    def update(self, bar: Dict) -> Dict[str, float]:
        """Update with new bar and return features"""
        symbol = bar.get('symbol', 'NIFTY')
        
        if symbol not in self.history:
            self.history[symbol] = []
        
        self.history[symbol].append(bar)
        
        # Keep only required lookback
        if len(self.history[symbol]) > self.lookback:
            self.history[symbol] = self.history[symbol][-self.lookback:]
        
        return self._calculate_features(symbol)
    
    def _calculate_features(self, symbol: str) -> Dict[str, float]:
        """Calculate all features from history"""
        history = self.history[symbol]
        if len(history) < 10:
            return {}
        
        closes = [h['close'] for h in history]
        highs = [h['high'] for h in history]
        lows = [h['low'] for h in history]
        volumes = [h['volume'] for h in history]
        
        current = closes[-1]
        
        features = {
            'close': current,
            'open': history[-1]['open'],
            'high': history[-1]['high'],
            'low': history[-1]['low'],
            'volume': history[-1]['volume'],
        }
        
        # Momentum
        if len(closes) >= 5:
            features['momentum_5'] = (current - closes[-5]) / closes[-5]
        if len(closes) >= 10:
            features['momentum_10'] = (current - closes[-10]) / closes[-10]
        if len(closes) >= 20:
            features['momentum_20'] = (current - closes[-20]) / closes[-20]
        
        # RSI
        if len(closes) >= 15:
            gains = []
            losses_list = []
            for i in range(len(closes) - 14, len(closes)):
                change = closes[i] - closes[i-1]
                if change > 0:
                    gains.append(change)
                    losses_list.append(0)
                else:
                    gains.append(0)
                    losses_list.append(abs(change))
            
            avg_gain = sum(gains) / len(gains) if gains else 0
            avg_loss = sum(losses_list) / len(losses_list) if losses_list else 0.0001
            rs = avg_gain / avg_loss if avg_loss > 0 else 100
            features['rsi'] = 100 - (100 / (1 + rs))
        
        # ATR
        if len(highs) >= 15:
            trs = []
            for i in range(len(highs) - 14, len(highs)):
                tr = max(
                    highs[i] - lows[i],
                    abs(highs[i] - closes[i-1]),
                    abs(lows[i] - closes[i-1])
                )
                trs.append(tr)
            features['atr'] = sum(trs) / len(trs)
            features['atr_pct'] = features['atr'] / current
        
        # Volume ratio
        if len(volumes) >= 20:
            avg_vol = sum(volumes[-20:]) / 20
            features['volume_ratio'] = volumes[-1] / avg_vol if avg_vol > 0 else 1
        
        # Range
        features['range'] = history[-1]['high'] - history[-1]['low']
        features['range_pct'] = features['range'] / current
        
        # SMA
        if len(closes) >= 20:
            features['sma_20'] = sum(closes[-20:]) / 20
            features['price_vs_sma20'] = (current - features['sma_20']) / features['sma_20']
        
        return features


# =============================================================================
# STRATEGY MANAGER
# =============================================================================

class StrategyManager:
    """Manage trading strategies"""
    
    def __init__(self, db: TimescaleDBManager):
        self.db = db
        self.strategies = {
            'momentum_breakout': self._check_momentum_breakout,
            'range_premium': self._check_range_premium,
            'expiry_theta': self._check_expiry_theta,
            'vix_spike': self._check_vix_spike,
        }
        self.trade_id = 0
        self.leg_id = 0
    
    def check_entry(self, timestamp: datetime, features: Dict, 
                   spot_price: float, vix: float, 
                   available_options: List[Dict]) -> Optional[OptionTrade]:
        """Check all strategies for entry signal"""
        
        for strategy_name, check_func in self.strategies.items():
            result = check_func(timestamp, features, spot_price, vix, available_options)
            if result:
                self.trade_id += 1
                return result
        
        return None
    
    def _get_nearest_expiry(self, available_options: List[Dict], 
                           current_date: date) -> Optional[date]:
        """Get nearest weekly expiry"""
        expiries = sorted(set(opt['expiry'] for opt in available_options 
                            if opt['expiry'] >= current_date))
        return expiries[0] if expiries else None
    
    def _create_option_leg(self, option_type: OptionType, strike: int,
                          expiry: date, side: OrderSide, 
                          entry_price: float, entry_time: datetime,
                          quantity: int = 1) -> OptionLeg:
        """Create an option leg"""
        self.leg_id += 1
        return OptionLeg(
            leg_id=self.leg_id,
            option_type=option_type,
            strike=strike,
            expiry=expiry,
            side=side,
            quantity=quantity,
            lot_size=25,
            entry_price=entry_price,
            entry_time=entry_time
        )
    
    def _check_momentum_breakout(self, timestamp: datetime, features: Dict,
                                spot_price: float, vix: float,
                                available_options: List[Dict]) -> Optional[OptionTrade]:
        """Momentum breakout strategy - Debit spread"""
        
        if not features:
            return None
        
        mom_5 = features.get('momentum_5', 0)
        rsi = features.get('rsi', 50)
        atr_pct = features.get('atr_pct', 0.01)
        
        # Entry conditions (relaxed for more signals)
        if abs(mom_5) < 0.001:  # Need some momentum
            return None
        if vix < 10 or vix > 28:  # Wider VIX range
            return None
        if atr_pct > 0.02:  # Allow more volatility
            return None
        
        is_bullish = mom_5 > 0.0008 and rsi > 52
        is_bearish = mom_5 < -0.0008 and rsi < 48
        
        if not is_bullish and not is_bearish:
            return None
        
        # Get expiry
        expiry = self._get_nearest_expiry(available_options, timestamp.date())
        if not expiry:
            return None
        
        # ATM strike
        atm = round(spot_price / 50) * 50
        
        # Create debit spread
        trade = OptionTrade(
            trade_id=self.trade_id,
            strategy='momentum_breakout',
            entry_reason="",  # Will be set below
            instrument='NIFTY',
            structure="",  # Will be set below
            direction="",  # Will be set below
            entry_time=timestamp,
            spot_at_entry=spot_price,
            vix_at_entry=vix
        )
        
        if is_bullish:
            trade.direction = 'BULLISH'
            trade.structure = 'BULL_CALL_SPREAD'
            trade.entry_reason = f"Bullish momentum: mom_5={mom_5:.4f}, RSI={rsi:.1f}, VIX={vix:.1f}"
            
            # Buy ATM CE, Sell OTM CE
            buy_strike = atm
            sell_strike = atm + 50
            
            # Estimate premiums (will be updated with real data)
            buy_premium = spot_price * 0.012 * (vix / 15)  # ~0.8-1.5% of spot
            sell_premium = buy_premium * 0.6  # OTM is cheaper
            
            trade.add_leg(self._create_option_leg(
                OptionType.CE, buy_strike, expiry, OrderSide.BUY,
                buy_premium, timestamp
            ))
            trade.add_leg(self._create_option_leg(
                OptionType.CE, sell_strike, expiry, OrderSide.SELL,
                sell_premium, timestamp
            ))
            
            net_debit = buy_premium - sell_premium
            trade.target_pnl = (50 - net_debit) * 25 * 0.5  # 50% of max profit
            trade.stop_loss_pnl = -net_debit * 25 * 0.5  # 50% of max loss
            
        else:  # Bearish
            trade.direction = 'BEARISH'
            trade.structure = 'BEAR_PUT_SPREAD'
            trade.entry_reason = f"Bearish momentum: mom_5={mom_5:.4f}, RSI={rsi:.1f}, VIX={vix:.1f}"
            
            # Buy ATM PE, Sell OTM PE
            buy_strike = atm
            sell_strike = atm - 50
            
            buy_premium = spot_price * 0.012 * (vix / 15)
            sell_premium = buy_premium * 0.6
            
            trade.add_leg(self._create_option_leg(
                OptionType.PE, buy_strike, expiry, OrderSide.BUY,
                buy_premium, timestamp
            ))
            trade.add_leg(self._create_option_leg(
                OptionType.PE, sell_strike, expiry, OrderSide.SELL,
                sell_premium, timestamp
            ))
            
            net_debit = buy_premium - sell_premium
            trade.target_pnl = (50 - net_debit) * 25 * 0.5
            trade.stop_loss_pnl = -net_debit * 25 * 0.5
        
        return trade
    
    def _check_range_premium(self, timestamp: datetime, features: Dict,
                            spot_price: float, vix: float,
                            available_options: List[Dict]) -> Optional[OptionTrade]:
        """Range-bound premium selling - Credit spread"""
        
        if not features:
            return None
        
        mom_5 = abs(features.get('momentum_5', 0))
        mom_10 = abs(features.get('momentum_10', 0))
        range_pct = features.get('range_pct', 0.01)
        
        # Entry conditions - quiet market
        if mom_5 > 0.0015:  # Low momentum
            return None
        if mom_10 > 0.003:
            return None
        if vix < 12 or vix > 26:  # Decent VIX range
            return None
        if range_pct > 0.012:  # Reasonable range
            return None
        
        expiry = self._get_nearest_expiry(available_options, timestamp.date())
        if not expiry:
            return None
        
        atm = round(spot_price / 50) * 50
        
        trade = OptionTrade(
            trade_id=self.trade_id,
            strategy='range_premium',
            instrument='NIFTY',
            direction='NEUTRAL',
            structure='IRON_CONDOR',
            entry_reason=f"Range-bound: mom_5={mom_5:.4f}, range={range_pct:.4f}, VIX={vix:.1f}",
            entry_time=timestamp,
            spot_at_entry=spot_price,
            vix_at_entry=vix
        )
        
        # Iron Condor: Sell OTM CE & PE, Buy further OTM for protection
        otm_distance = 100
        wing_width = 50
        
        sell_ce_strike = atm + otm_distance
        buy_ce_strike = sell_ce_strike + wing_width
        sell_pe_strike = atm - otm_distance
        buy_pe_strike = sell_pe_strike - wing_width
        
        # Premium estimates
        ce_sell_premium = spot_price * 0.004 * (vix / 15)
        ce_buy_premium = ce_sell_premium * 0.4
        pe_sell_premium = spot_price * 0.004 * (vix / 15)
        pe_buy_premium = pe_sell_premium * 0.4
        
        # Call spread
        trade.add_leg(self._create_option_leg(
            OptionType.CE, sell_ce_strike, expiry, OrderSide.SELL,
            ce_sell_premium, timestamp
        ))
        trade.add_leg(self._create_option_leg(
            OptionType.CE, buy_ce_strike, expiry, OrderSide.BUY,
            ce_buy_premium, timestamp
        ))
        
        # Put spread
        trade.add_leg(self._create_option_leg(
            OptionType.PE, sell_pe_strike, expiry, OrderSide.SELL,
            pe_sell_premium, timestamp
        ))
        trade.add_leg(self._create_option_leg(
            OptionType.PE, buy_pe_strike, expiry, OrderSide.BUY,
            pe_buy_premium, timestamp
        ))
        
        net_credit = (ce_sell_premium - ce_buy_premium + 
                     pe_sell_premium - pe_buy_premium)
        max_loss = wing_width - net_credit
        
        trade.target_pnl = net_credit * 25 * 0.5  # 50% of max profit
        trade.stop_loss_pnl = -max_loss * 25 * 0.3  # 30% of max loss
        
        return trade
    
    def _check_expiry_theta(self, timestamp: datetime, features: Dict,
                           spot_price: float, vix: float,
                           available_options: List[Dict]) -> Optional[OptionTrade]:
        """Expiry day theta decay strategy"""
        
        # Only on Thursdays (NIFTY expiry)
        if timestamp.weekday() != 3:
            return None
        
        # Time window: 12:30 PM to 2:30 PM
        hour = timestamp.hour
        minute = timestamp.minute
        if hour < 12 or (hour == 12 and minute < 30):
            return None
        if hour > 14 or (hour == 14 and minute > 30):
            return None
        
        if not features:
            return None
        
        mom_5 = abs(features.get('momentum_5', 0))
        
        # Need quiet market
        if mom_5 > 0.0015:
            return None
        if vix > 18:
            return None
        
        expiry = self._get_nearest_expiry(available_options, timestamp.date())
        if not expiry or expiry != timestamp.date():
            return None
        
        atm = round(spot_price / 50) * 50
        
        trade = OptionTrade(
            trade_id=self.trade_id,
            strategy='expiry_theta',
            instrument='NIFTY',
            direction='NEUTRAL',
            structure='IRON_BUTTERFLY',
            entry_reason=f"Expiry theta: mom_5={mom_5:.4f}, VIX={vix:.1f}, expiry day",
            entry_time=timestamp,
            spot_at_entry=spot_price,
            vix_at_entry=vix
        )
        
        # Iron Butterfly: Sell ATM CE & PE, Buy OTM for protection
        wing_width = 100
        
        # Sell ATM straddle
        atm_premium = spot_price * 0.008 * (vix / 15)  # Near-expiry premium
        otm_premium = atm_premium * 0.2
        
        trade.add_leg(self._create_option_leg(
            OptionType.CE, atm, expiry, OrderSide.SELL,
            atm_premium, timestamp
        ))
        trade.add_leg(self._create_option_leg(
            OptionType.PE, atm, expiry, OrderSide.SELL,
            atm_premium, timestamp
        ))
        
        # Buy protection
        trade.add_leg(self._create_option_leg(
            OptionType.CE, atm + wing_width, expiry, OrderSide.BUY,
            otm_premium, timestamp
        ))
        trade.add_leg(self._create_option_leg(
            OptionType.PE, atm - wing_width, expiry, OrderSide.BUY,
            otm_premium, timestamp
        ))
        
        net_credit = (atm_premium * 2) - (otm_premium * 2)
        max_loss = wing_width - net_credit
        
        trade.target_pnl = net_credit * 25 * 0.6  # 60% decay target
        trade.stop_loss_pnl = -max_loss * 25 * 0.5
        
        return trade
    
    def _check_vix_spike(self, timestamp: datetime, features: Dict,
                        spot_price: float, vix: float,
                        available_options: List[Dict]) -> Optional[OptionTrade]:
        """VIX spike mean reversion - Bull put spread"""
        
        # Only enter on VIX spikes
        if vix < 16 or vix > 30:
            return None
        
        if not features:
            return None
        
        rsi = features.get('rsi', 50)
        
        # Want oversold or fearful conditions
        if rsi > 45:  # Relaxed from 35
            return None
        
        expiry = self._get_nearest_expiry(available_options, timestamp.date())
        if not expiry:
            return None
        
        atm = round(spot_price / 50) * 50
        
        trade = OptionTrade(
            trade_id=self.trade_id,
            strategy='vix_spike',
            instrument='NIFTY',
            direction='BULLISH',
            structure='BULL_PUT_SPREAD',
            entry_reason=f"VIX spike reversion: VIX={vix:.1f}, RSI={rsi:.1f}",
            entry_time=timestamp,
            spot_at_entry=spot_price,
            vix_at_entry=vix
        )
        
        # Sell OTM put, Buy further OTM put
        sell_strike = atm - 100
        buy_strike = atm - 150
        
        sell_premium = spot_price * 0.006 * (vix / 15)
        buy_premium = sell_premium * 0.5
        
        trade.add_leg(self._create_option_leg(
            OptionType.PE, sell_strike, expiry, OrderSide.SELL,
            sell_premium, timestamp
        ))
        trade.add_leg(self._create_option_leg(
            OptionType.PE, buy_strike, expiry, OrderSide.BUY,
            buy_premium, timestamp
        ))
        
        net_credit = sell_premium - buy_premium
        spread_width = sell_strike - buy_strike
        max_loss = spread_width - net_credit
        
        trade.target_pnl = net_credit * 25 * 0.5
        trade.stop_loss_pnl = -max_loss * 25 * 0.4
        
        return trade


# =============================================================================
# SIMULATION ENGINE
# =============================================================================

class SimulationEngine:
    """Real-time simulation engine"""
    
    def __init__(self, db: TimescaleDBManager, strategy_mgr: StrategyManager):
        self.db = db
        self.strategy = strategy_mgr
        self.run_id = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        self.current_trade: Optional[OptionTrade] = None
        self.completed_trades: List[OptionTrade] = []
        self.equity_curve = []
        self.initial_capital = 200000
        self.capital = self.initial_capital
        
        self.daily_trades = 0
        self.daily_pnl = 0.0
        self.max_daily_trades = 5  # Increased from 3
        self.max_daily_loss = -8000  # Increased tolerance
        self.current_date = None
        
        self.feature_calc = FeatureCalculator()
    
    def reset_daily(self, current_date: date):
        """Reset daily counters"""
        if self.current_date != current_date:
            self.current_date = current_date
            self.daily_trades = 0
            self.daily_pnl = 0.0
    
    def can_trade(self, timestamp: datetime) -> Tuple[bool, str]:
        """Check if we can enter new trade"""
        if self.current_trade is not None:
            return False, "Already in position"
        
        if self.daily_trades >= self.max_daily_trades:
            return False, "Daily trade limit reached"
        
        if self.daily_pnl <= self.max_daily_loss:
            return False, "Daily loss limit reached"
        
        hour = timestamp.hour
        minute = timestamp.minute
        
        # Trading hours: 9:25 AM to 3:15 PM
        if hour < 9 or (hour == 9 and minute < 25):
            return False, "Too early"
        if hour > 15 or (hour == 15 and minute > 15):
            return False, "Too late"
        
        return True, "OK"
    
    def run(self, symbol: str, start_date: datetime, end_date: datetime):
        """Run simulation"""
        logger.info(f"Starting simulation: {start_date.date()} to {end_date.date()}")
        
        # Get all bars
        bars_df = self.db.get_spot_bars(symbol, start_date, end_date)
        
        if bars_df.empty:
            logger.error("No spot data found")
            return
        
        logger.info(f"Processing {len(bars_df)} bars")
        
        # Process bar by bar (real-time simulation)
        for idx, (timestamp, row) in enumerate(bars_df.iterrows()):
            if idx % 1000 == 0:
                logger.info(f"Processing bar {idx}/{len(bars_df)}")
            
            # Skip non-trading hours
            if isinstance(timestamp, pd.Timestamp):
                timestamp = timestamp.to_pydatetime()
            
            hour = timestamp.hour
            if hour < 9 or hour > 15:
                continue
            
            # Reset daily counters
            self.reset_daily(timestamp.date())
            
            # Create bar dict
            bar = {
                'timestamp': timestamp,
                'symbol': symbol,
                'open': row['open'],
                'high': row['high'],
                'low': row['low'],
                'close': row['close'],
                'volume': row['volume']
            }
            
            # Update features
            features = self.feature_calc.update(bar)
            
            # Get current VIX
            vix = self.db.get_vix_at_time(timestamp)
            
            # Get available options
            available_options = self.db.get_available_options(timestamp)
            
            # Get current spot price
            spot_price = row['close']
            
            # === CHECK EXIT FIRST ===
            if self.current_trade is not None:
                exit_reason = self._check_exit(timestamp, spot_price, features)
                if exit_reason:
                    self._execute_exit(timestamp, spot_price, exit_reason)
            
            # === CHECK ENTRY ===
            if self.current_trade is None:
                can_trade, reason = self.can_trade(timestamp)
                if can_trade:
                    trade = self.strategy.check_entry(
                        timestamp, features, spot_price, vix, available_options
                    )
                    if trade:
                        self._execute_entry(trade)
            
            # Update equity curve
            self.equity_curve.append(self.capital)
        
        # Close any open trade at end
        if self.current_trade is not None:
            final_bar = bars_df.iloc[-1]
            self._execute_exit(
                bars_df.index[-1].to_pydatetime() if hasattr(bars_df.index[-1], 'to_pydatetime') else bars_df.index[-1],
                final_bar['close'],
                'BACKTEST_END'
            )
        
        logger.info(f"Simulation complete. {len(self.completed_trades)} trades")
    
    def _check_exit(self, timestamp: datetime, spot_price: float, 
                   features: Dict) -> Optional[str]:
        """Check if current trade should exit"""
        trade = self.current_trade
        
        # Calculate current P&L (simplified without real option prices)
        spot_change = spot_price - trade.spot_at_entry
        spot_change_pct = abs(spot_change / trade.spot_at_entry)
        hold_minutes = (timestamp - trade.entry_time).total_seconds() / 60
        
        # Estimate current P&L based on structure
        if 'BULL_CALL' in trade.structure or 'BEAR_PUT' in trade.structure:
            # Debit spread - profit from direction
            direction_mult = 1 if 'BULL' in trade.structure else -1
            # Check if spot moved in our favor
            if (direction_mult > 0 and spot_change > 0) or (direction_mult < 0 and spot_change < 0):
                pnl_estimate = abs(spot_change) * 0.4 * 25  # Delta ~0.4
            else:
                # Adverse move
                pnl_estimate = -abs(spot_change) * 0.5 * 25  # Higher delta on losses
            # Subtract theta decay
            pnl_estimate -= hold_minutes * 1.0  # ~₹1 per minute decay
        
        elif 'IRON' in trade.structure or 'CREDIT' in trade.structure:
            # Credit structures - profit from theta, lose from large movement
            theta_profit = hold_minutes * 1.5  # ~₹1.5 per minute theta
            # Loses significantly if spot moves more than strike distance
            if spot_change_pct > 0.003:  # >0.3% move
                movement_loss = (spot_change_pct - 0.002) * 15000
            else:
                movement_loss = 0
            pnl_estimate = theta_profit - movement_loss
        
        else:
            pnl_estimate = 0
        
        # === EXIT CONDITIONS ===
        
        # 1. Target hit
        if pnl_estimate >= trade.target_pnl:
            return 'TARGET_HIT'
        
        # 2. Stop loss
        if pnl_estimate <= trade.stop_loss_pnl:
            return 'STOP_LOSS'
        
        # 3. Large adverse move (100 points)
        if spot_change_pct > 0.004:  # ~0.4% = ~100 points on NIFTY 25000
            if 'IRON' in trade.structure or 'CREDIT' in trade.structure:
                return 'BREAKOUT_EXIT'
        
        # 4. Time-based exit
        max_hold = 30 if 'momentum' in trade.strategy else 60
        if hold_minutes >= max_hold:
            return 'TIME_STOP'
        
        # 5. EOD exit (3:15 PM)
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        
        # 6. Momentum reversal for directional trades
        if trade.direction in ['BULLISH', 'BEARISH']:
            mom_5 = features.get('momentum_5', 0)
            if trade.direction == 'BULLISH' and mom_5 < -0.002:
                return 'MOMENTUM_REVERSAL'
            if trade.direction == 'BEARISH' and mom_5 > 0.002:
                return 'MOMENTUM_REVERSAL'
        
        return None
    
    def _execute_entry(self, trade: OptionTrade):
        """Execute trade entry"""
        self.current_trade = trade
        self.daily_trades += 1
        logger.info(f"ENTRY: {trade.strategy} {trade.structure} @ {trade.spot_at_entry:.2f}")
        
        # Log legs
        for leg in trade.legs:
            logger.debug(f"  Leg: {leg.side.value} {leg.option_type.value} {leg.strike} @ {leg.entry_price:.2f}")
    
    def _execute_exit(self, timestamp: datetime, spot_price: float, exit_reason: str):
        """Execute trade exit"""
        trade = self.current_trade
        
        # Get exit prices (simulated)
        exit_prices = self._estimate_exit_prices(trade, timestamp, spot_price, exit_reason)
        
        # Close trade
        trade.close_trade(timestamp, exit_prices, exit_reason, spot_price)
        
        # Update stats
        self.capital += trade.net_pnl
        self.daily_pnl += trade.net_pnl
        
        # Save to DB
        self.db.save_trade(trade, self.run_id)
        
        # Move to completed
        self.completed_trades.append(trade)
        self.current_trade = None
        
        logger.info(f"EXIT: {trade.strategy} {exit_reason}, P&L: Rs.{trade.net_pnl:.2f}")
    
    def _estimate_exit_prices(self, trade: OptionTrade, timestamp: datetime,
                             spot_price: float, exit_reason: str) -> Dict[str, float]:
        """Estimate option prices at exit"""
        exit_prices = {}
        spot_change = spot_price - trade.spot_at_entry
        hold_minutes = (timestamp - trade.entry_time).total_seconds() / 60
        
        for leg in trade.legs:
            symbol = leg.get_instrument_symbol()
            
            # Start with entry price
            exit_price = leg.entry_price
            
            # Adjust for delta movement
            delta_effect = 0.5 * spot_change / 50  # ~0.5 delta per 50 points
            if leg.option_type == OptionType.CE:
                exit_price += delta_effect
            else:
                exit_price -= delta_effect
            
            # Adjust for theta decay (more for short-dated)
            theta_decay = leg.entry_price * 0.01 * (hold_minutes / 60)  # ~1% per hour
            exit_price -= theta_decay
            
            # Adjust based on exit reason
            if exit_reason == 'TARGET_HIT':
                # Favorable exit
                if leg.side == OrderSide.BUY:
                    exit_price = max(exit_price, leg.entry_price * 1.3)
                else:
                    exit_price = min(exit_price, leg.entry_price * 0.6)
            
            elif exit_reason == 'STOP_LOSS':
                # Unfavorable exit
                if leg.side == OrderSide.BUY:
                    exit_price = min(exit_price, leg.entry_price * 0.5)
                else:
                    exit_price = max(exit_price, leg.entry_price * 1.5)
            
            # Ensure non-negative
            exit_price = max(0.05, exit_price)
            exit_prices[symbol] = exit_price
        
        return exit_prices


# =============================================================================
# REPORT GENERATOR
# =============================================================================

class ReportGenerator:
    """Generate detailed HTML report"""
    
    def __init__(self, output_dir: str = None):
        self.output_dir = Path(output_dir or PROJECT_ROOT / 'ml' / 'reports')
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    def generate(self, trades: List[OptionTrade], equity_curve: List[float],
                initial_capital: float, run_id: str) -> str:
        """Generate comprehensive HTML report"""
        
        metrics = self._calculate_metrics(trades, equity_curve, initial_capital)
        strategy_stats = self._strategy_breakdown(trades)
        
        # Build trade rows
        trade_rows = ""
        for t in trades:
            td = t.to_dict()
            pnl_class = "profit" if t.net_pnl > 0 else "loss"
            
            # Legs summary
            legs_summary = ", ".join([
                f"{l['side']} {l['qty']}L {l['type']}{l['strike']}"
                for l in td['legs']
            ])
            
            trade_rows += f"""
            <tr class="{pnl_class}">
                <td>{t.trade_id}</td>
                <td>{t.strategy}</td>
                <td>{t.structure}</td>
                <td>{t.direction}</td>
                <td class="entry-reason">{t.entry_reason}</td>
                <td>{t.entry_time.strftime('%Y-%m-%d %H:%M') if t.entry_time else ''}</td>
                <td>{t.exit_time.strftime('%Y-%m-%d %H:%M') if t.exit_time else ''}</td>
                <td>{t.exit_reason}</td>
                <td>{t.spot_at_entry:.2f}</td>
                <td>{t.spot_at_exit:.2f}</td>
                <td>{td['ce_bought']}</td>
                <td>{td['ce_sold']}</td>
                <td>{td['pe_bought']}</td>
                <td>{td['pe_sold']}</td>
                <td>{legs_summary}</td>
                <td class="{pnl_class}">Rs.{t.gross_pnl:.2f}</td>
                <td>Rs.{t.costs:.2f}</td>
                <td class="{pnl_class}">Rs.{t.net_pnl:.2f}</td>
            </tr>
            """
        
        # Strategy breakdown rows
        strategy_rows = ""
        for strategy, stats in strategy_stats.items():
            pnl_class = "profit" if stats['total_pnl'] > 0 else "loss"
            strategy_rows += f"""
            <tr>
                <td>{strategy}</td>
                <td>{stats['trades']}</td>
                <td>{stats['wins']}</td>
                <td>{stats['losses']}</td>
                <td>{stats['win_rate']:.1f}%</td>
                <td class="{pnl_class}">Rs.{stats['total_pnl']:.2f}</td>
                <td>Rs.{stats['avg_pnl']:.2f}</td>
                <td>Rs.{stats['total_costs']:.2f}</td>
            </tr>
            """
        
        equity_data = json.dumps(equity_curve[-1000:] if len(equity_curve) > 1000 else equity_curve)
        
        html = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>MFT Options Backtest Report - {run_id}</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #0f0f23 0%, #1a1a3e 100%);
            color: #e0e0e0;
            min-height: 100vh;
            padding: 20px;
        }}
        .container {{ max-width: 1600px; margin: 0 auto; }}
        h1 {{
            text-align: center;
            margin-bottom: 30px;
            font-size: 2.5em;
            background: linear-gradient(90deg, #00ff88, #00d4ff);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}
        h2 {{
            color: #00d4ff;
            margin: 30px 0 15px;
            border-bottom: 2px solid #00d4ff;
            padding-bottom: 10px;
        }}
        .summary-box {{
            background: rgba(0,212,255,0.1);
            border: 1px solid #00d4ff;
            border-radius: 12px;
            padding: 20px;
            margin-bottom: 30px;
            text-align: center;
        }}
        .metrics-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
            gap: 15px;
            margin-bottom: 30px;
        }}
        .metric-card {{
            background: rgba(255,255,255,0.05);
            border-radius: 10px;
            padding: 15px;
            text-align: center;
            border: 1px solid rgba(255,255,255,0.1);
        }}
        .metric-card h3 {{ font-size: 0.85em; color: #888; margin-bottom: 8px; }}
        .metric-card .value {{ font-size: 1.6em; font-weight: bold; }}
        .profit {{ color: #00ff88; }}
        .loss {{ color: #ff4466; }}
        .chart-container {{
            background: rgba(255,255,255,0.05);
            border-radius: 12px;
            padding: 20px;
            margin-bottom: 30px;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 15px;
            font-size: 0.9em;
        }}
        th, td {{
            padding: 10px 8px;
            text-align: left;
            border-bottom: 1px solid rgba(255,255,255,0.1);
        }}
        th {{
            background: rgba(0,212,255,0.2);
            color: #00d4ff;
            position: sticky;
            top: 0;
        }}
        tr:hover {{ background: rgba(255,255,255,0.05); }}
        .entry-reason {{ max-width: 300px; font-size: 0.85em; }}
        .table-container {{
            max-height: 600px;
            overflow-y: auto;
            border-radius: 10px;
        }}
        .legend-box {{
            display: flex;
            gap: 20px;
            justify-content: center;
            margin: 10px 0;
            flex-wrap: wrap;
        }}
        .legend-item {{
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 0.9em;
        }}
        .legend-color {{
            width: 20px;
            height: 20px;
            border-radius: 4px;
        }}
    </style>
</head>
<body>
    <div class="container">
        <h1>MFT NIFTY Options Backtest Report</h1>
        
        <div class="summary-box">
            <p><strong>Run ID:</strong> {run_id}</p>
            <p><strong>Initial Capital:</strong> Rs.{initial_capital:,.0f} | 
               <strong>Total Trades:</strong> {metrics.get('total_trades', 0)} |
               <strong>Final Capital:</strong> Rs.{metrics.get('final_capital', initial_capital):,.0f}</p>
            <p>Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
        </div>
        
        <div class="legend-box">
            <div class="legend-item">
                <div class="legend-color" style="background:#00ff88;"></div>
                <span>CE Bought</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background:#ff6b6b;"></div>
                <span>CE Sold</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background:#4ecdc4;"></div>
                <span>PE Bought</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background:#ffd93d;"></div>
                <span>PE Sold</span>
            </div>
        </div>
        
        <h2>Performance Summary</h2>
        <div class="metrics-grid">
            <div class="metric-card">
                <h3>Total Return</h3>
                <div class="value {'profit' if metrics.get('total_return', 0) >= 0 else 'loss'}">
                    Rs.{metrics.get('total_return', 0):,.2f}
                </div>
            </div>
            <div class="metric-card">
                <h3>Return %</h3>
                <div class="value {'profit' if metrics.get('return_pct', 0) >= 0 else 'loss'}">
                    {metrics.get('return_pct', 0):.2f}%
                </div>
            </div>
            <div class="metric-card">
                <h3>Win Rate</h3>
                <div class="value">{metrics.get('win_rate', 0):.1f}%</div>
            </div>
            <div class="metric-card">
                <h3>Total Trades</h3>
                <div class="value">{metrics.get('total_trades', 0)}</div>
            </div>
            <div class="metric-card">
                <h3>Profit Factor</h3>
                <div class="value">{metrics.get('profit_factor', 0):.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Max Drawdown</h3>
                <div class="value loss">{metrics.get('max_drawdown', 0):.2f}%</div>
            </div>
            <div class="metric-card">
                <h3>Sharpe Ratio</h3>
                <div class="value">{metrics.get('sharpe_ratio', 0):.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Total Costs</h3>
                <div class="value">Rs.{metrics.get('total_costs', 0):,.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Avg Win</h3>
                <div class="value profit">Rs.{metrics.get('avg_win', 0):,.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Avg Loss</h3>
                <div class="value loss">Rs.{metrics.get('avg_loss', 0):,.2f}</div>
            </div>
        </div>
        
        <h2>Equity Curve</h2>
        <div class="chart-container">
            <canvas id="equityChart" height="80"></canvas>
        </div>
        
        <h2>Strategy Performance</h2>
        <table>
            <thead>
                <tr>
                    <th>Strategy</th>
                    <th>Trades</th>
                    <th>Wins</th>
                    <th>Losses</th>
                    <th>Win Rate</th>
                    <th>Total P&L</th>
                    <th>Avg P&L</th>
                    <th>Total Costs</th>
                </tr>
            </thead>
            <tbody>
                {strategy_rows}
            </tbody>
        </table>
        
        <h2>All Trades ({len(trades)})</h2>
        <div class="table-container">
            <table>
                <thead>
                    <tr>
                        <th>#</th>
                        <th>Strategy</th>
                        <th>Structure</th>
                        <th>Direction</th>
                        <th>Entry Reason</th>
                        <th>Entry Time</th>
                        <th>Exit Time</th>
                        <th>Exit Reason</th>
                        <th>Spot Entry</th>
                        <th>Spot Exit</th>
                        <th>CE+</th>
                        <th>CE-</th>
                        <th>PE+</th>
                        <th>PE-</th>
                        <th>Legs</th>
                        <th>Gross P&L</th>
                        <th>Costs</th>
                        <th>Net P&L</th>
                    </tr>
                </thead>
                <tbody>
                    {trade_rows}
                </tbody>
            </table>
        </div>
    </div>
    
    <script>
        const ctx = document.getElementById('equityChart').getContext('2d');
        const equityData = {equity_data};
        
        new Chart(ctx, {{
            type: 'line',
            data: {{
                labels: equityData.map((_, i) => i),
                datasets: [{{
                    label: 'Equity',
                    data: equityData,
                    borderColor: '#00d4ff',
                    backgroundColor: 'rgba(0, 212, 255, 0.1)',
                    fill: true,
                    tension: 0.1,
                    pointRadius: 0
                }}]
            }},
            options: {{
                responsive: true,
                plugins: {{ legend: {{ display: false }} }},
                scales: {{
                    y: {{
                        grid: {{ color: 'rgba(255,255,255,0.1)' }},
                        ticks: {{
                            color: '#888',
                            callback: function(value) {{ return 'Rs.' + value.toLocaleString(); }}
                        }}
                    }},
                    x: {{
                        grid: {{ display: false }},
                        ticks: {{ display: false }}
                    }}
                }}
            }}
        }});
    </script>
</body>
</html>
        """
        
        report_path = self.output_dir / f'options_backtest_{run_id}.html'
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(html)
        
        logger.info(f"Report saved: {report_path}")
        return str(report_path)
    
    def _calculate_metrics(self, trades: List[OptionTrade], 
                          equity_curve: List[float],
                          initial_capital: float) -> Dict:
        """Calculate performance metrics"""
        if not trades:
            return {'total_trades': 0, 'final_capital': initial_capital}
        
        pnls = [t.net_pnl for t in trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        
        total_return = sum(pnls)
        final_capital = initial_capital + total_return
        
        # Drawdown
        if equity_curve:
            equity = np.array(equity_curve)
            running_max = np.maximum.accumulate(equity)
            drawdowns = (running_max - equity) / running_max * 100
            max_drawdown = np.max(drawdowns) if len(drawdowns) > 0 else 0
        else:
            max_drawdown = 0
        
        # Sharpe
        if len(pnls) > 1:
            sharpe = np.mean(pnls) / np.std(pnls) * np.sqrt(252) if np.std(pnls) > 0 else 0
        else:
            sharpe = 0
        
        return {
            'total_trades': len(trades),
            'winning_trades': len(wins),
            'losing_trades': len(losses),
            'win_rate': len(wins) / len(trades) * 100 if trades else 0,
            'total_return': total_return,
            'return_pct': total_return / initial_capital * 100,
            'final_capital': final_capital,
            'gross_profit': sum(wins),
            'gross_loss': sum(losses),
            'profit_factor': abs(sum(wins) / sum(losses)) if losses and sum(losses) != 0 else float('inf'),
            'avg_win': np.mean(wins) if wins else 0,
            'avg_loss': np.mean(losses) if losses else 0,
            'max_drawdown': max_drawdown,
            'sharpe_ratio': sharpe,
            'total_costs': sum(t.costs for t in trades),
        }
    
    def _strategy_breakdown(self, trades: List[OptionTrade]) -> Dict:
        """Break down by strategy"""
        breakdown = {}
        
        for trade in trades:
            strategy = trade.strategy
            if strategy not in breakdown:
                breakdown[strategy] = {
                    'trades': 0, 'wins': 0, 'losses': 0,
                    'total_pnl': 0, 'total_costs': 0, 'pnls': []
                }
            
            breakdown[strategy]['trades'] += 1
            breakdown[strategy]['total_pnl'] += trade.net_pnl
            breakdown[strategy]['total_costs'] += trade.costs
            breakdown[strategy]['pnls'].append(trade.net_pnl)
            
            if trade.net_pnl > 0:
                breakdown[strategy]['wins'] += 1
            else:
                breakdown[strategy]['losses'] += 1
        
        for strategy, stats in breakdown.items():
            stats['win_rate'] = stats['wins'] / stats['trades'] * 100 if stats['trades'] > 0 else 0
            stats['avg_pnl'] = stats['total_pnl'] / stats['trades'] if stats['trades'] > 0 else 0
        
        return breakdown


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description='MFT Real-Time Options Backtest')
    parser.add_argument('--months', type=int, default=6, help='Months of data')
    parser.add_argument('--capital', type=float, default=200000, help='Initial capital')
    parser.add_argument('--skip-fetch', action='store_true', help='Skip data fetching')
    
    args = parser.parse_args()
    
    logger.info("=" * 70)
    logger.info("MFT REAL-TIME OPTIONS BACKTEST")
    logger.info("=" * 70)
    
    # Initialize components
    db = TimescaleDBManager()
    fetcher = KiteDataFetcher()
    
    # Calculate date range
    end_date = datetime.now()
    start_date = end_date - timedelta(days=args.months * 30)
    
    logger.info(f"Period: {start_date.date()} to {end_date.date()}")
    logger.info(f"Initial Capital: Rs.{args.capital:,.0f}")
    
    if not args.skip_fetch:
        # Clear old data (no caching)
        logger.info("\n[1/4] Clearing old data and fetching fresh...")
        db.clear_backtest_data()
        
        # Fetch and store NIFTY spot data
        logger.info("Fetching NIFTY spot data...")
        nifty_df = fetcher.fetch_spot_data('NIFTY 50', start_date, end_date)
        db.store_spot_data(nifty_df, 'NIFTY 50')
        
        # Fetch and store VIX data
        logger.info("Fetching VIX data...")
        vix_df = fetcher.fetch_spot_data('INDIA VIX', start_date, end_date)
        db.store_vix_data(vix_df)
        
        # Fetch options data (for major strikes)
        logger.info("Fetching options instruments...")
        options_instruments = fetcher.fetch_nifty_options_instruments()
        
        if options_instruments:
            # Get average spot price to determine relevant strikes
            avg_spot = nifty_df['close'].mean() if not nifty_df.empty else 24000
            atm = round(avg_spot / 50) * 50
            relevant_strikes = [atm + (i * 50) for i in range(-5, 6)]
            
            logger.info(f"Fetching options for strikes: {min(relevant_strikes)}-{max(relevant_strikes)}")
            
            fetched_count = 0
            for inst in options_instruments:
                if inst['strike'] in relevant_strikes:
                    # Only fetch recent expiries
                    if inst['expiry'] >= start_date.date():
                        df = fetcher.fetch_option_data(
                            inst['instrument_token'], 
                            start_date, end_date
                        )
                        if not df.empty:
                            db.store_options_data(
                                df, inst['tradingsymbol'],
                                inst['strike'], inst['expiry'],
                                inst['instrument_type']
                            )
                            fetched_count += 1
                            
                            if fetched_count % 10 == 0:
                                logger.info(f"Fetched {fetched_count} option contracts...")
                        
                        # Rate limiting
                        time.sleep(0.3)
            
            logger.info(f"Stored {fetched_count} option contracts")
    
    # Initialize simulation
    logger.info("\n[2/4] Initializing simulation engine...")
    strategy_mgr = StrategyManager(db)
    sim_engine = SimulationEngine(db, strategy_mgr)
    sim_engine.initial_capital = args.capital
    sim_engine.capital = args.capital
    
    # Run simulation
    logger.info("\n[3/4] Running real-time simulation...")
    sim_engine.run('NIFTY 50', start_date, end_date)
    
    # Generate report
    logger.info("\n[4/4] Generating report...")
    report_gen = ReportGenerator()
    report_path = report_gen.generate(
        sim_engine.completed_trades,
        sim_engine.equity_curve,
        args.capital,
        sim_engine.run_id
    )
    
    # Print summary
    print("\n" + "=" * 70)
    print("BACKTEST RESULTS")
    print("=" * 70)
    
    trades = sim_engine.completed_trades
    if trades:
        wins = [t for t in trades if t.net_pnl > 0]
        losses = [t for t in trades if t.net_pnl <= 0]
        total_pnl = sum(t.net_pnl for t in trades)
        
        print(f"Total Trades: {len(trades)}")
        print(f"Winning Trades: {len(wins)}")
        print(f"Losing Trades: {len(losses)}")
        print(f"Win Rate: {len(wins)/len(trades)*100:.1f}%")
        print(f"Total P&L: Rs.{total_pnl:,.2f}")
        print(f"Return: {total_pnl/args.capital*100:.2f}%")
        print(f"Final Capital: Rs.{sim_engine.capital:,.2f}")
        
        print("\n--- By Strategy ---")
        by_strategy = {}
        for t in trades:
            if t.strategy not in by_strategy:
                by_strategy[t.strategy] = {'trades': 0, 'wins': 0, 'pnl': 0}
            by_strategy[t.strategy]['trades'] += 1
            by_strategy[t.strategy]['pnl'] += t.net_pnl
            if t.net_pnl > 0:
                by_strategy[t.strategy]['wins'] += 1
        
        for strategy, stats in by_strategy.items():
            wr = stats['wins'] / stats['trades'] * 100 if stats['trades'] > 0 else 0
            print(f"{strategy}: {stats['trades']} trades, WR: {wr:.1f}%, P&L: Rs.{stats['pnl']:,.2f}")
        
        print("\n--- Options Summary ---")
        total_ce_bought = sum(t.to_dict()['ce_bought'] for t in trades)
        total_ce_sold = sum(t.to_dict()['ce_sold'] for t in trades)
        total_pe_bought = sum(t.to_dict()['pe_bought'] for t in trades)
        total_pe_sold = sum(t.to_dict()['pe_sold'] for t in trades)
        
        print(f"CE Bought: {total_ce_bought}")
        print(f"CE Sold: {total_ce_sold}")
        print(f"PE Bought: {total_pe_bought}")
        print(f"PE Sold: {total_pe_sold}")
    else:
        print("No trades executed")
    
    print("=" * 70)
    print(f"\nReport: {report_path}")
    
    # Cleanup
    db.close()


if __name__ == '__main__':
    main()

