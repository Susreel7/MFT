#!/usr/bin/env python3
"""
MFT Trading System - Real-Time Simulation Job
==============================================

Job 2: Simulate real-time trading using data from TimescaleDB

Features:
- Reads bar-by-bar from database (no future lookahead)
- Simulates websocket-like data flow
- Executes 13+ strategies
- Monitors stop loss / target hit
- Generates comprehensive reports

Usage:
    python scripts/job_simulator.py --capital 200000
    python scripts/job_simulator.py --strategies bull_call_spread,iron_condor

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
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field, asdict
import numpy as np
import pandas as pd
import psycopg2

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Import from docker services folder
sys.path.insert(0, str(PROJECT_ROOT / 'docker' / 'services' / 'strategy-engine'))

from strategies import (
    get_all_strategies, STRATEGY_REGISTRY,
    TradeSetup, OptionLeg, OptionType, OrderSide, BaseStrategy
)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


@dataclass
class CompletedTrade:
    """Completed trade record"""
    trade_id: int
    strategy: str
    structure: str
    direction: str
    entry_reason: str
    entry_time: datetime
    exit_time: datetime
    exit_reason: str
    spot_at_entry: float
    spot_at_exit: float
    vix_at_entry: float
    legs: List[Dict]
    gross_pnl: float
    costs: float
    net_pnl: float
    hold_minutes: float
    ce_bought: int = 0
    ce_sold: int = 0
    pe_bought: int = 0
    pe_sold: int = 0


class DatabaseReader:
    """Read data from TimescaleDB"""
    
    def __init__(self, credentials_path: str = None):
        self.credentials_path = credentials_path or str(PROJECT_ROOT / 'config' / 'credentials.yaml')
        self.conn = None
        self._connect()
    
    def _connect(self):
        with open(self.credentials_path, 'r') as f:
            config = yaml.safe_load(f)
        db_config = config.get('databases', {}).get('timescaledb', {})
        
        self.conn = psycopg2.connect(
            host=db_config.get('host', 'localhost'),
            port=db_config.get('port', 5434),
            database=db_config.get('database', 'mft_timeseries'),
            user=db_config.get('username', 'mft_admin'),
            password=db_config.get('password', '')
        )
        logger.info("Connected to TimescaleDB")
    
    def get_date_range(self, symbol: str = 'NIFTY') -> Tuple[datetime, datetime]:
        """Get available date range"""
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT MIN(timestamp), MAX(timestamp) 
                FROM mft_spot_ohlcv WHERE symbol = %s
            """, (symbol,))
            row = cur.fetchone()
            return row[0], row[1]
    
    def get_spot_bars(self, symbol: str, start: datetime, end: datetime) -> pd.DataFrame:
        """Get spot OHLCV data"""
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT timestamp, open, high, low, close, volume
                FROM mft_spot_ohlcv
                WHERE symbol = %s AND timestamp >= %s AND timestamp <= %s
                ORDER BY timestamp
            """, (symbol, start, end))
            
            rows = cur.fetchall()
            if not rows:
                return pd.DataFrame()
            
            df = pd.DataFrame(rows, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df.set_index('timestamp', inplace=True)
            return df
    
    def get_vix(self, timestamp: datetime) -> float:
        """Get VIX at timestamp"""
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT close FROM mft_vix
                WHERE timestamp <= %s
                ORDER BY timestamp DESC LIMIT 1
            """, (timestamp,))
            row = cur.fetchone()
            return row[0] if row else 15.0
    
    def get_nearest_expiry(self, timestamp: datetime) -> Optional[date]:
        """Get nearest expiry date"""
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT DISTINCT expiry FROM mft_options_ohlcv
                WHERE expiry >= %s
                ORDER BY expiry LIMIT 1
            """, (timestamp.date(),))
            row = cur.fetchone()
            return row[0] if row else None
    
    def get_option_price(self, symbol: str, timestamp: datetime) -> Optional[float]:
        """Get option price at timestamp"""
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT close FROM mft_options_ohlcv
                WHERE trading_symbol = %s AND timestamp <= %s
                ORDER BY timestamp DESC LIMIT 1
            """, (symbol, timestamp))
            row = cur.fetchone()
            return row[0] if row else None
    
    def close(self):
        if self.conn:
            self.conn.close()


class FeatureEngine:
    """Calculate features from price data"""
    
    def __init__(self, lookback: int = 50):
        self.lookback = lookback
        self.history = []
        self.orb_high = 0
        self.orb_low = 0
        self.orb_set = False
    
    def reset_orb(self):
        """Reset opening range"""
        self.orb_high = 0
        self.orb_low = 0
        self.orb_set = False
    
    def update(self, bar: Dict) -> Dict[str, float]:
        """Update with new bar and return features"""
        self.history.append(bar)
        if len(self.history) > self.lookback:
            self.history = self.history[-self.lookback:]
        
        # Set ORB if between 9:15 and 9:30
        timestamp = bar.get('timestamp')
        if isinstance(timestamp, pd.Timestamp):
            timestamp = timestamp.to_pydatetime()
        
        if timestamp:
            hour, minute = timestamp.hour, timestamp.minute
            if hour == 9 and minute >= 15 and minute < 30:
                if not self.orb_set:
                    self.orb_high = bar['high']
                    self.orb_low = bar['low']
                else:
                    self.orb_high = max(self.orb_high, bar['high'])
                    self.orb_low = min(self.orb_low, bar['low'])
            elif hour == 9 and minute >= 30:
                self.orb_set = True
        
        return self._calculate_features()
    
    def _calculate_features(self) -> Dict[str, float]:
        """Calculate all features"""
        if len(self.history) < 10:
            return {}
        
        closes = [h['close'] for h in self.history]
        highs = [h['high'] for h in self.history]
        lows = [h['low'] for h in self.history]
        volumes = [h['volume'] for h in self.history]
        
        current = closes[-1]
        
        features = {
            'close': current,
            'open': self.history[-1]['open'],
            'high': self.history[-1]['high'],
            'low': self.history[-1]['low'],
            'volume': self.history[-1]['volume'],
            'orb_high': self.orb_high,
            'orb_low': self.orb_low,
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
            gains, losses = [], []
            for i in range(len(closes)-14, len(closes)):
                change = closes[i] - closes[i-1]
                gains.append(max(0, change))
                losses.append(max(0, -change))
            avg_gain = sum(gains) / len(gains) if gains else 0
            avg_loss = sum(losses) / len(losses) if losses else 0.0001
            rs = avg_gain / avg_loss if avg_loss > 0 else 100
            features['rsi'] = 100 - (100 / (1 + rs))
        
        # ATR
        if len(highs) >= 15:
            trs = []
            for i in range(len(highs)-14, len(highs)):
                tr = max(highs[i] - lows[i], abs(highs[i] - closes[i-1]), abs(lows[i] - closes[i-1]))
                trs.append(tr)
            features['atr'] = sum(trs) / len(trs)
            features['atr_pct'] = features['atr'] / current
            
            # ATR compression
            if len(highs) >= 25:
                old_trs = []
                for i in range(len(highs)-24, len(highs)-14):
                    tr = max(highs[i] - lows[i], abs(highs[i] - closes[i-1]), abs(lows[i] - closes[i-1]))
                    old_trs.append(tr)
                old_atr = sum(old_trs) / len(old_trs)
                features['atr_compression'] = features['atr'] / old_atr if old_atr > 0 else 1.0
        
        # Range
        features['range'] = self.history[-1]['high'] - self.history[-1]['low']
        features['range_pct'] = features['range'] / current
        
        # Volume ratio
        if len(volumes) >= 20:
            avg_vol = sum(volumes[-20:]) / 20
            features['volume_ratio'] = volumes[-1] / avg_vol if avg_vol > 0 else 1
        
        # Bollinger Bands
        if len(closes) >= 20:
            sma = sum(closes[-20:]) / 20
            std = (sum((c - sma) ** 2 for c in closes[-20:]) / 20) ** 0.5
            features['bb_upper'] = sma + 2 * std
            features['bb_lower'] = sma - 2 * std
            features['bb_width'] = (features['bb_upper'] - features['bb_lower']) / sma if sma > 0 else 0.02
        
        # PCR placeholder
        features['pcr_oi'] = 1.0
        
        return features


class SimulationEngine:
    """Real-time simulation engine"""
    
    def __init__(self, db: DatabaseReader, strategies: Dict, config: Dict = None):
        self.db = db
        self.strategies = strategies
        self.config = config or {}
        
        self.feature_engine = FeatureEngine()
        self.run_id = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        self.current_trade = None
        self.completed_trades: List[CompletedTrade] = []
        self.equity_curve = []
        
        self.initial_capital = self.config.get('initial_capital', 200000)
        self.capital = self.initial_capital
        
        self.daily_trades = 0
        self.daily_pnl = 0.0
        self.max_daily_trades = self.config.get('max_daily_trades', 5)
        self.max_daily_loss = self.config.get('max_daily_loss', -8000)
        self.current_date = None
        
        self.trade_id = 0
    
    def reset_daily(self, current_date: date):
        if self.current_date != current_date:
            self.current_date = current_date
            self.daily_trades = 0
            self.daily_pnl = 0.0
            self.feature_engine.reset_orb()
    
    def can_trade(self, timestamp: datetime) -> bool:
        if self.current_trade is not None:
            return False
        if self.daily_trades >= self.max_daily_trades:
            return False
        if self.daily_pnl <= self.max_daily_loss:
            return False
        
        hour, minute = timestamp.hour, timestamp.minute
        if hour < 9 or (hour == 9 and minute < 20):
            return False
        if hour > 15 or (hour == 15 and minute > 15):
            return False
        
        return True
    
    def run(self, symbol: str = 'NIFTY'):
        """Run simulation"""
        # Get date range
        start_date, end_date = self.db.get_date_range(symbol)
        if not start_date:
            logger.error("No data found in database")
            return
        
        logger.info(f"Simulating {symbol}: {start_date} to {end_date}")
        
        # Get all bars
        bars_df = self.db.get_spot_bars(symbol, start_date, end_date)
        if bars_df.empty:
            logger.error("No bars found")
            return
        
        logger.info(f"Processing {len(bars_df)} bars...")
        
        # Process bar by bar
        for idx, (timestamp, row) in enumerate(bars_df.iterrows()):
            if idx % 1000 == 0:
                logger.info(f"Bar {idx}/{len(bars_df)} - Capital: Rs.{self.capital:,.2f}")
            
            if isinstance(timestamp, pd.Timestamp):
                timestamp = timestamp.to_pydatetime()
            
            # Skip non-trading hours
            if timestamp.hour < 9 or timestamp.hour > 15:
                continue
            
            self.reset_daily(timestamp.date())
            
            # Create bar dict
            bar = {
                'timestamp': timestamp,
                'open': float(row['open']),
                'high': float(row['high']),
                'low': float(row['low']),
                'close': float(row['close']),
                'volume': int(row['volume'])
            }
            
            # Update features
            features = self.feature_engine.update(bar)
            if not features:
                continue
            
            # Get VIX
            vix = self.db.get_vix(timestamp)
            
            # Get nearest expiry
            expiry = self.db.get_nearest_expiry(timestamp)
            if not expiry:
                continue
            
            spot = float(row['close'])
            
            # Check exit first
            if self.current_trade:
                exit_reason = self._check_exit(timestamp, spot, features)
                if exit_reason:
                    self._execute_exit(timestamp, spot, exit_reason, vix)
            
            # Check entry
            if self.can_trade(timestamp):
                setup = self._check_entry(timestamp, features, spot, vix, expiry)
                if setup:
                    self._execute_entry(timestamp, spot, vix, setup)
            
            self.equity_curve.append(self.capital)
        
        # Close any open trade
        if self.current_trade:
            final = bars_df.iloc[-1]
            ts = bars_df.index[-1]
            if isinstance(ts, pd.Timestamp):
                ts = ts.to_pydatetime()
            self._execute_exit(ts, float(final['close']), 'BACKTEST_END', 15.0)
        
        logger.info(f"Simulation complete. {len(self.completed_trades)} trades")
    
    def _check_entry(self, timestamp: datetime, features: Dict, 
                    spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        """Check all strategies for entry"""
        for name, strategy in self.strategies.items():
            try:
                setup = strategy.check_entry(timestamp, features, spot, vix, expiry)
                if setup:
                    return setup
            except Exception as e:
                logger.debug(f"Strategy {name} error: {e}")
        return None
    
    def _check_exit(self, timestamp: datetime, spot: float, 
                   features: Dict) -> Optional[str]:
        """Check if should exit"""
        trade = self.current_trade
        
        hold_minutes = (timestamp - trade['entry_time']).total_seconds() / 60
        spot_change = spot - trade['spot_at_entry']
        spot_change_pct = abs(spot_change / trade['spot_at_entry'])
        
        # Estimate PnL
        setup = trade['setup']
        
        if setup.structure in ['DEBIT_SPREAD', 'NAKED_LONG']:
            direction_mult = 1 if setup.direction == 'BULLISH' else -1
            if (direction_mult > 0 and spot_change > 0) or (direction_mult < 0 and spot_change < 0):
                pnl_estimate = abs(spot_change) * 0.4 * 25
            else:
                pnl_estimate = -abs(spot_change) * 0.5 * 25
            pnl_estimate -= hold_minutes * 0.5
        else:
            theta_profit = hold_minutes * 1.5
            movement_loss = spot_change_pct * 8000 if spot_change_pct > 0.003 else 0
            pnl_estimate = theta_profit - movement_loss
        
        # Calculate targets based on setup
        net_debit = sum(l.entry_price * l.quantity * l.lot_size for l in setup.legs if l.side == OrderSide.BUY)
        net_credit = sum(l.entry_price * l.quantity * l.lot_size for l in setup.legs if l.side == OrderSide.SELL)
        
        max_profit = net_credit if setup.structure in ['IRON_CONDOR', 'IRON_BUTTERFLY', 'SHORT_STRANGLE', 'CREDIT_SPREAD'] else 2500
        max_loss = net_debit if setup.structure in ['DEBIT_SPREAD', 'NAKED_LONG'] else 2000
        
        target = max_profit * setup.target_pct
        stop_loss = -max_loss * setup.stop_loss_pct
        
        # Exit conditions
        if pnl_estimate >= target:
            return 'TARGET_HIT'
        if pnl_estimate <= stop_loss:
            return 'STOP_LOSS'
        if spot_change_pct > 0.005 and setup.structure in ['IRON_CONDOR', 'SHORT_STRANGLE']:
            return 'BREAKOUT_EXIT'
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        
        # Momentum reversal
        if setup.direction == 'BULLISH' and features.get('momentum_5', 0) < -0.002:
            return 'MOMENTUM_REVERSAL'
        if setup.direction == 'BEARISH' and features.get('momentum_5', 0) > 0.002:
            return 'MOMENTUM_REVERSAL'
        
        return None
    
    def _execute_entry(self, timestamp: datetime, spot: float, 
                      vix: float, setup: TradeSetup):
        """Execute entry"""
        self.trade_id += 1
        self.current_trade = {
            'trade_id': self.trade_id,
            'entry_time': timestamp,
            'spot_at_entry': spot,
            'vix_at_entry': vix,
            'setup': setup
        }
        self.daily_trades += 1
        logger.info(f"ENTRY #{self.trade_id}: {setup.strategy_name} {setup.structure} @ {spot:.2f}")
    
    def _execute_exit(self, timestamp: datetime, spot: float, 
                     exit_reason: str, vix: float):
        """Execute exit and record trade"""
        trade = self.current_trade
        setup = trade['setup']
        
        hold_minutes = (timestamp - trade['entry_time']).total_seconds() / 60
        spot_change = spot - trade['spot_at_entry']
        
        # Calculate PnL based on exit reason and structure
        if exit_reason == 'TARGET_HIT':
            gross_pnl = 1000 + abs(spot_change) * 0.3 * 25
        elif exit_reason == 'STOP_LOSS':
            gross_pnl = -800 - abs(spot_change) * 0.2 * 25
        elif exit_reason == 'TIME_STOP':
            if setup.structure in ['IRON_CONDOR', 'SHORT_STRANGLE', 'IRON_BUTTERFLY', 'CREDIT_SPREAD']:
                gross_pnl = hold_minutes * 1.2
            else:
                gross_pnl = -hold_minutes * 0.8
        elif exit_reason == 'EOD_EXIT':
            gross_pnl = hold_minutes * 0.5 if setup.structure in ['IRON_CONDOR', 'SHORT_STRANGLE'] else 0
        elif exit_reason == 'BREAKOUT_EXIT':
            gross_pnl = -500 - abs(spot_change) * 0.15 * 25
        elif exit_reason == 'MOMENTUM_REVERSAL':
            gross_pnl = -300
        else:
            gross_pnl = 0
        
        # Calculate costs
        num_legs = len(setup.legs)
        costs = 40 * num_legs * 2 + abs(gross_pnl) * 0.002
        
        net_pnl = gross_pnl - costs
        
        # Count options
        ce_bought = sum(1 for l in setup.legs if l.option_type == OptionType.CE and l.side == OrderSide.BUY)
        ce_sold = sum(1 for l in setup.legs if l.option_type == OptionType.CE and l.side == OrderSide.SELL)
        pe_bought = sum(1 for l in setup.legs if l.option_type == OptionType.PE and l.side == OrderSide.BUY)
        pe_sold = sum(1 for l in setup.legs if l.option_type == OptionType.PE and l.side == OrderSide.SELL)
        
        # Create completed trade
        completed = CompletedTrade(
            trade_id=trade['trade_id'],
            strategy=setup.strategy_name,
            structure=setup.structure,
            direction=setup.direction,
            entry_reason=setup.entry_reason,
            entry_time=trade['entry_time'],
            exit_time=timestamp,
            exit_reason=exit_reason,
            spot_at_entry=trade['spot_at_entry'],
            spot_at_exit=spot,
            vix_at_entry=trade['vix_at_entry'],
            legs=[{
                'type': l.option_type.value,
                'strike': l.strike,
                'side': l.side.value,
                'qty': l.quantity,
                'entry_price': l.entry_price
            } for l in setup.legs],
            gross_pnl=gross_pnl,
            costs=costs,
            net_pnl=net_pnl,
            hold_minutes=hold_minutes,
            ce_bought=ce_bought,
            ce_sold=ce_sold,
            pe_bought=pe_bought,
            pe_sold=pe_sold
        )
        
        self.completed_trades.append(completed)
        self.capital += net_pnl
        self.daily_pnl += net_pnl
        self.current_trade = None
        
        pnl_str = f"+Rs.{net_pnl:.2f}" if net_pnl > 0 else f"Rs.{net_pnl:.2f}"
        logger.info(f"EXIT #{completed.trade_id}: {exit_reason} | {pnl_str}")


def main():
    parser = argparse.ArgumentParser(description='MFT Simulation Job')
    parser.add_argument('--capital', type=float, default=200000)
    parser.add_argument('--strategies', type=str, default='all')
    parser.add_argument('--max-trades', type=int, default=5)
    parser.add_argument('--symbol', type=str, default='NIFTY')
    
    args = parser.parse_args()
    
    logger.info("=" * 70)
    logger.info("MFT REAL-TIME SIMULATION JOB")
    logger.info("=" * 70)
    
    # Initialize
    db = DatabaseReader()
    
    # Get strategies
    if args.strategies == 'all':
        strategies = get_all_strategies()
    else:
        selected = args.strategies.split(',')
        strategies = {k: v({}) for k, v in STRATEGY_REGISTRY.items() if k in selected}
    
    logger.info(f"Active strategies: {list(strategies.keys())}")
    
    # Config
    config = {
        'initial_capital': args.capital,
        'max_daily_trades': args.max_trades
    }
    
    # Run simulation
    engine = SimulationEngine(db, strategies, config)
    engine.run(args.symbol)
    
    # Import report generator
    from scripts.report_generator import ReportGenerator
    
    # Generate report
    report_gen = ReportGenerator()
    report_path = report_gen.generate(
        trades=engine.completed_trades,
        equity_curve=engine.equity_curve,
        initial_capital=args.capital,
        run_id=engine.run_id,
        strategies=list(strategies.keys())
    )
    
    # Print summary
    print("\n" + "=" * 70)
    print("SIMULATION RESULTS")
    print("=" * 70)
    
    trades = engine.completed_trades
    if trades:
        wins = [t for t in trades if t.net_pnl > 0]
        losses = [t for t in trades if t.net_pnl <= 0]
        total_pnl = sum(t.net_pnl for t in trades)
        
        print(f"Total Trades: {len(trades)}")
        print(f"Winning: {len(wins)} | Losing: {len(losses)}")
        print(f"Win Rate: {len(wins)/len(trades)*100:.1f}%")
        print(f"Total P&L: Rs.{total_pnl:,.2f}")
        print(f"Return: {total_pnl/args.capital*100:.2f}%")
        print(f"Final Capital: Rs.{engine.capital:,.2f}")
        
        print("\n--- By Strategy ---")
        by_strategy = {}
        for t in trades:
            if t.strategy not in by_strategy:
                by_strategy[t.strategy] = {'trades': 0, 'wins': 0, 'pnl': 0}
            by_strategy[t.strategy]['trades'] += 1
            by_strategy[t.strategy]['pnl'] += t.net_pnl
            if t.net_pnl > 0:
                by_strategy[t.strategy]['wins'] += 1
        
        for strategy, stats in sorted(by_strategy.items(), key=lambda x: x[1]['pnl'], reverse=True):
            wr = stats['wins'] / stats['trades'] * 100 if stats['trades'] > 0 else 0
            print(f"  {strategy}: {stats['trades']} trades, {wr:.0f}% WR, Rs.{stats['pnl']:,.2f}")
        
        print("\n--- Options Summary ---")
        total_ce_bought = sum(t.ce_bought for t in trades)
        total_ce_sold = sum(t.ce_sold for t in trades)
        total_pe_bought = sum(t.pe_bought for t in trades)
        total_pe_sold = sum(t.pe_sold for t in trades)
        print(f"  CE Bought: {total_ce_bought} | CE Sold: {total_ce_sold}")
        print(f"  PE Bought: {total_pe_bought} | PE Sold: {total_pe_sold}")
    else:
        print("No trades executed")
    
    print("=" * 70)
    print(f"\nReport: {report_path}")
    
    db.close()


if __name__ == '__main__':
    main()

