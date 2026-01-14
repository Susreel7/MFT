#!/usr/bin/env python3
"""
MFT Trading System - Simulator Engine Service
==============================================

REST API service for running backtests/simulations.

Endpoints:
- GET /health - Health check
- POST /simulate - Run simulation with parameters
- GET /status/{run_id} - Get simulation status
- GET /results/{run_id} - Get simulation results
- GET /reports - List available reports
"""

import os
import sys
import json
import yaml
import asyncio
import logging
from pathlib import Path
from datetime import datetime, timedelta, date
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict
import numpy as np
import pandas as pd
import psycopg2

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse, HTMLResponse
import uvicorn

# Import strategies
from strategies import (
    get_all_strategies, STRATEGY_REGISTRY,
    TradeSetup, OptionLeg, OptionType, OrderSide, BaseStrategy
)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = FastAPI(title="MFT Simulator Engine", version="1.0.0")


# =============================================================================
# DATA STRUCTURES
# =============================================================================

@dataclass
class CompletedTrade:
    trade_id: int
    strategy: str
    structure: str
    direction: str
    entry_reason: str
    entry_time: str
    exit_time: str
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


class SimulationRun:
    def __init__(self, run_id: str, config: Dict):
        self.run_id = run_id
        self.config = config
        self.status = "PENDING"
        self.progress = 0
        self.trades: List[CompletedTrade] = []
        self.equity_curve: List[float] = []
        self.metrics: Dict = {}
        self.error: Optional[str] = None
        self.started_at: Optional[datetime] = None
        self.completed_at: Optional[datetime] = None


# =============================================================================
# DATABASE
# =============================================================================

class DatabaseReader:
    def __init__(self):
        self.conn = None
        self._connect()
    
    def _connect(self):
        # Read from environment or defaults
        host = os.getenv('TIMESCALE_HOST', 'timescale-primary')
        port = int(os.getenv('TIMESCALE_PORT', 5432))
        database = os.getenv('TIMESCALE_DB', 'mft_timeseries')
        user = os.getenv('TIMESCALE_USER', 'mft_admin')
        password = os.getenv('TIMESCALE_PASSWORD', 'change_this_timescale_password')
        
        try:
            self.conn = psycopg2.connect(
                host=host, port=port, database=database,
                user=user, password=password
            )
            logger.info(f"Connected to TimescaleDB at {host}:{port}")
        except Exception as e:
            logger.error(f"Database connection failed: {e}")
            raise
    
    def get_date_range(self, symbol: str = 'NIFTY') -> tuple:
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT MIN(timestamp), MAX(timestamp) 
                FROM mft_spot_ohlcv WHERE symbol = %s
            """, (symbol,))
            row = cur.fetchone()
            return row[0], row[1]
    
    def get_spot_bars(self, symbol: str, start: datetime, end: datetime) -> pd.DataFrame:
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
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT close FROM mft_vix WHERE timestamp <= %s
                ORDER BY timestamp DESC LIMIT 1
            """, (timestamp,))
            row = cur.fetchone()
            return row[0] if row else 15.0
    
    def get_nearest_expiry(self, timestamp: datetime) -> Optional[date]:
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT DISTINCT expiry FROM mft_options_ohlcv
                WHERE expiry >= %s ORDER BY expiry LIMIT 1
            """, (timestamp.date(),))
            row = cur.fetchone()
            return row[0] if row else None
    
    def close(self):
        if self.conn:
            self.conn.close()


# =============================================================================
# FEATURE ENGINE
# =============================================================================

class FeatureEngine:
    def __init__(self, lookback: int = 50):
        self.lookback = lookback
        self.history = []
        self.orb_high = 0
        self.orb_low = 0
        self.orb_set = False
    
    def reset_orb(self):
        self.orb_high = 0
        self.orb_low = 0
        self.orb_set = False
    
    def update(self, bar: Dict) -> Dict[str, float]:
        self.history.append(bar)
        if len(self.history) > self.lookback:
            self.history = self.history[-self.lookback:]
        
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
            
            if len(highs) >= 25:
                old_trs = []
                for i in range(len(highs)-24, len(highs)-14):
                    tr = max(highs[i] - lows[i], abs(highs[i] - closes[i-1]), abs(lows[i] - closes[i-1]))
                    old_trs.append(tr)
                old_atr = sum(old_trs) / len(old_trs)
                features['atr_compression'] = features['atr'] / old_atr if old_atr > 0 else 1.0
        
        features['range'] = self.history[-1]['high'] - self.history[-1]['low']
        features['range_pct'] = features['range'] / current
        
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
        
        features['pcr_oi'] = 1.0
        
        return features


# =============================================================================
# SIMULATION ENGINE
# =============================================================================

class SimulationEngine:
    def __init__(self, db: DatabaseReader, strategies: Dict, config: Dict):
        self.db = db
        self.strategies = strategies
        self.config = config
        self.feature_engine = FeatureEngine()
        
        self.current_trade = None
        self.completed_trades: List[CompletedTrade] = []
        self.equity_curve = []
        
        self.initial_capital = config.get('initial_capital', 200000)
        self.capital = self.initial_capital
        
        self.daily_trades = 0
        self.daily_pnl = 0.0
        self.max_daily_trades = config.get('max_daily_trades', 5)
        self.max_daily_loss = config.get('max_daily_loss', -8000)
        self.current_date = None
        self.trade_id = 0
        
        self.progress = 0
        self.status = "RUNNING"
    
    def reset_daily(self, current_date):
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
    
    def run(self, symbol: str = 'NIFTY') -> Dict:
        start_date, end_date = self.db.get_date_range(symbol)
        if not start_date:
            self.status = "ERROR"
            return {"error": "No data found"}
        
        bars_df = self.db.get_spot_bars(symbol, start_date, end_date)
        if bars_df.empty:
            self.status = "ERROR"
            return {"error": "No bars found"}
        
        total_bars = len(bars_df)
        
        for idx, (timestamp, row) in enumerate(bars_df.iterrows()):
            self.progress = int((idx / total_bars) * 100)
            
            if isinstance(timestamp, pd.Timestamp):
                timestamp = timestamp.to_pydatetime()
            
            if timestamp.hour < 9 or timestamp.hour > 15:
                continue
            
            self.reset_daily(timestamp.date())
            
            bar = {
                'timestamp': timestamp,
                'open': float(row['open']),
                'high': float(row['high']),
                'low': float(row['low']),
                'close': float(row['close']),
                'volume': int(row['volume'])
            }
            
            features = self.feature_engine.update(bar)
            if not features:
                continue
            
            vix = self.db.get_vix(timestamp)
            expiry = self.db.get_nearest_expiry(timestamp)
            if not expiry:
                continue
            
            spot = float(row['close'])
            
            if self.current_trade:
                exit_reason = self._check_exit(timestamp, spot, features)
                if exit_reason:
                    self._execute_exit(timestamp, spot, exit_reason, vix)
            
            if self.can_trade(timestamp):
                setup = self._check_entry(timestamp, features, spot, vix, expiry)
                if setup:
                    self._execute_entry(timestamp, spot, vix, setup)
            
            self.equity_curve.append(self.capital)
        
        if self.current_trade:
            final = bars_df.iloc[-1]
            ts = bars_df.index[-1]
            if isinstance(ts, pd.Timestamp):
                ts = ts.to_pydatetime()
            self._execute_exit(ts, float(final['close']), 'BACKTEST_END', 15.0)
        
        self.status = "COMPLETED"
        self.progress = 100
        
        return self._calculate_metrics()
    
    def _check_entry(self, timestamp, features, spot, vix, expiry):
        for name, strategy in self.strategies.items():
            try:
                setup = strategy.check_entry(timestamp, features, spot, vix, expiry)
                if setup:
                    return setup
            except Exception as e:
                logger.debug(f"Strategy {name} error: {e}")
        return None
    
    def _check_exit(self, timestamp, spot, features):
        trade = self.current_trade
        hold_minutes = (timestamp - trade['entry_time']).total_seconds() / 60
        spot_change = spot - trade['spot_at_entry']
        spot_change_pct = abs(spot_change / trade['spot_at_entry'])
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
        
        net_debit = sum(l.entry_price * l.quantity * l.lot_size for l in setup.legs if l.side == OrderSide.BUY)
        net_credit = sum(l.entry_price * l.quantity * l.lot_size for l in setup.legs if l.side == OrderSide.SELL)
        
        max_profit = net_credit if setup.structure in ['IRON_CONDOR', 'IRON_BUTTERFLY', 'SHORT_STRANGLE', 'CREDIT_SPREAD'] else 2500
        max_loss = net_debit if setup.structure in ['DEBIT_SPREAD', 'NAKED_LONG'] else 2000
        
        target = max_profit * setup.target_pct
        stop_loss = -max_loss * setup.stop_loss_pct
        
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
        
        if setup.direction == 'BULLISH' and features.get('momentum_5', 0) < -0.002:
            return 'MOMENTUM_REVERSAL'
        if setup.direction == 'BEARISH' and features.get('momentum_5', 0) > 0.002:
            return 'MOMENTUM_REVERSAL'
        
        return None
    
    def _execute_entry(self, timestamp, spot, vix, setup):
        self.trade_id += 1
        self.current_trade = {
            'trade_id': self.trade_id,
            'entry_time': timestamp,
            'spot_at_entry': spot,
            'vix_at_entry': vix,
            'setup': setup
        }
        self.daily_trades += 1
    
    def _execute_exit(self, timestamp, spot, exit_reason, vix):
        trade = self.current_trade
        setup = trade['setup']
        hold_minutes = (timestamp - trade['entry_time']).total_seconds() / 60
        spot_change = spot - trade['spot_at_entry']
        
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
        
        num_legs = len(setup.legs)
        costs = 40 * num_legs * 2 + abs(gross_pnl) * 0.002
        net_pnl = gross_pnl - costs
        
        ce_bought = sum(1 for l in setup.legs if l.option_type == OptionType.CE and l.side == OrderSide.BUY)
        ce_sold = sum(1 for l in setup.legs if l.option_type == OptionType.CE and l.side == OrderSide.SELL)
        pe_bought = sum(1 for l in setup.legs if l.option_type == OptionType.PE and l.side == OrderSide.BUY)
        pe_sold = sum(1 for l in setup.legs if l.option_type == OptionType.PE and l.side == OrderSide.SELL)
        
        completed = CompletedTrade(
            trade_id=trade['trade_id'],
            strategy=setup.strategy_name,
            structure=setup.structure,
            direction=setup.direction,
            entry_reason=setup.entry_reason,
            entry_time=trade['entry_time'].isoformat(),
            exit_time=timestamp.isoformat(),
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
    
    def _calculate_metrics(self) -> Dict:
        if not self.completed_trades:
            return {'total_trades': 0, 'final_capital': self.initial_capital}
        
        pnls = [t.net_pnl for t in self.completed_trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        
        return {
            'total_trades': len(self.completed_trades),
            'winning_trades': len(wins),
            'losing_trades': len(losses),
            'win_rate': len(wins) / len(self.completed_trades) * 100,
            'total_pnl': sum(pnls),
            'return_pct': sum(pnls) / self.initial_capital * 100,
            'final_capital': self.capital,
            'avg_win': np.mean(wins) if wins else 0,
            'avg_loss': np.mean(losses) if losses else 0,
            'total_costs': sum(t.costs for t in self.completed_trades),
        }


# =============================================================================
# GLOBAL STATE
# =============================================================================

simulation_runs: Dict[str, SimulationRun] = {}
db_reader: Optional[DatabaseReader] = None


# =============================================================================
# API ENDPOINTS
# =============================================================================

@app.on_event("startup")
async def startup():
    global db_reader
    try:
        db_reader = DatabaseReader()
        logger.info("Simulator Engine started")
    except Exception as e:
        logger.error(f"Startup failed: {e}")


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "simulator-engine",
        "timestamp": datetime.now().isoformat(),
        "active_simulations": len([r for r in simulation_runs.values() if r.status == "RUNNING"])
    }


@app.post("/simulate")
async def start_simulation(background_tasks: BackgroundTasks, config: Dict = None):
    config = config or {}
    run_id = datetime.now().strftime('%Y%m%d_%H%M%S')
    
    sim_run = SimulationRun(run_id, config)
    simulation_runs[run_id] = sim_run
    
    background_tasks.add_task(run_simulation_task, run_id, config)
    
    return {"run_id": run_id, "status": "STARTED"}


async def run_simulation_task(run_id: str, config: Dict):
    sim_run = simulation_runs[run_id]
    sim_run.status = "RUNNING"
    sim_run.started_at = datetime.now()
    
    try:
        # Get strategies
        strategy_names = config.get('strategies', 'long_straddle,iron_condor').split(',')
        strategies = {k: v({}) for k, v in STRATEGY_REGISTRY.items() if k in strategy_names}
        
        if not strategies:
            strategies = get_all_strategies()
        
        engine = SimulationEngine(db_reader, strategies, config)
        metrics = engine.run(config.get('symbol', 'NIFTY'))
        
        sim_run.trades = engine.completed_trades
        sim_run.equity_curve = engine.equity_curve
        sim_run.metrics = metrics
        sim_run.status = "COMPLETED"
        sim_run.progress = 100
        
    except Exception as e:
        logger.error(f"Simulation failed: {e}")
        sim_run.status = "ERROR"
        sim_run.error = str(e)
    
    sim_run.completed_at = datetime.now()


@app.get("/status/{run_id}")
async def get_status(run_id: str):
    if run_id not in simulation_runs:
        raise HTTPException(status_code=404, detail="Simulation not found")
    
    sim_run = simulation_runs[run_id]
    return {
        "run_id": run_id,
        "status": sim_run.status,
        "progress": sim_run.progress,
        "error": sim_run.error,
        "started_at": sim_run.started_at.isoformat() if sim_run.started_at else None,
        "completed_at": sim_run.completed_at.isoformat() if sim_run.completed_at else None
    }


@app.get("/results/{run_id}")
async def get_results(run_id: str):
    if run_id not in simulation_runs:
        raise HTTPException(status_code=404, detail="Simulation not found")
    
    sim_run = simulation_runs[run_id]
    if sim_run.status != "COMPLETED":
        return {"status": sim_run.status, "progress": sim_run.progress}
    
    return {
        "run_id": run_id,
        "metrics": sim_run.metrics,
        "trades": [asdict(t) for t in sim_run.trades],
        "equity_curve_length": len(sim_run.equity_curve)
    }


@app.get("/reports")
async def list_reports():
    return {"runs": [
        {
            "run_id": run_id,
            "status": run.status,
            "trades": len(run.trades) if run.trades else 0,
            "pnl": run.metrics.get('total_pnl', 0) if run.metrics else 0
        }
        for run_id, run in simulation_runs.items()
    ]}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8006)

