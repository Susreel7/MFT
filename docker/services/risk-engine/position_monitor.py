"""
MFT Trading System - Real-Time Position Monitor
=================================================

Tracks all open positions and calculates real-time P&L.

Features:
- Real-time P&L calculation (MTM)
- Portfolio Greeks aggregation
- Exposure monitoring
- Greek limits enforcement

Author: MFT System
"""

import os
import sys
import json
import time
import math
import yaml
import redis
import logging
import asyncio
from datetime import datetime, date, timedelta
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Tuple
from enum import Enum
from collections import defaultdict

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ============================================================================
# DATA CLASSES
# ============================================================================

@dataclass
class OptionGreeks:
    """Greeks for a single option position"""
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    vega: float = 0.0
    
    def __add__(self, other: 'OptionGreeks') -> 'OptionGreeks':
        return OptionGreeks(
            delta=self.delta + other.delta,
            gamma=self.gamma + other.gamma,
            theta=self.theta + other.theta,
            vega=self.vega + other.vega,
        )
    
    def __mul__(self, factor: float) -> 'OptionGreeks':
        return OptionGreeks(
            delta=self.delta * factor,
            gamma=self.gamma * factor,
            theta=self.theta * factor,
            vega=self.vega * factor,
        )


@dataclass
class PositionLeg:
    """Single leg of a position"""
    leg_id: str
    symbol: str
    option_type: str  # CE or PE
    strike: float
    expiry: date
    side: str  # BUY or SELL
    quantity: int
    lot_size: int
    entry_price: float
    current_price: float = 0.0
    greeks: OptionGreeks = field(default_factory=OptionGreeks)


@dataclass
class Position:
    """Full position with multiple legs"""
    position_id: str
    symbol: str
    strategy: str
    structure: str
    legs: List[PositionLeg] = field(default_factory=list)
    entry_time: datetime = None
    entry_spot: float = 0.0
    current_spot: float = 0.0
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    margin_used: float = 0.0
    
    @property
    def total_pnl(self) -> float:
        return self.realized_pnl + self.unrealized_pnl
    
    def get_aggregate_greeks(self) -> OptionGreeks:
        """Calculate aggregate Greeks for entire position"""
        total = OptionGreeks()
        for leg in self.legs:
            sign = 1 if leg.side == 'BUY' else -1
            total = total + (leg.greeks * sign * leg.quantity * leg.lot_size)
        return total


@dataclass
class PortfolioRiskMetrics:
    """Portfolio-level risk metrics"""
    total_positions: int = 0
    total_notional: float = 0.0
    gross_exposure: float = 0.0
    net_exposure: float = 0.0
    margin_used: float = 0.0
    margin_available: float = 0.0
    margin_utilization: float = 0.0
    
    # Aggregate Greeks
    net_delta: float = 0.0
    net_gamma: float = 0.0
    net_theta: float = 0.0
    net_vega: float = 0.0
    
    # P&L
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    total_pnl: float = 0.0
    daily_pnl: float = 0.0
    
    # Risk status
    delta_limit_usage: float = 0.0
    gamma_limit_usage: float = 0.0
    vega_limit_usage: float = 0.0
    
    timestamp: str = ""


# ============================================================================
# GREEKS CALCULATOR
# ============================================================================

class GreeksCalculator:
    """
    Calculate option Greeks using Black-Scholes model.
    
    Optimized for speed with pre-computed constants.
    """
    
    SQRT_2PI = math.sqrt(2 * math.pi)
    
    @staticmethod
    def norm_cdf(x: float) -> float:
        """Standard normal CDF approximation"""
        return 0.5 * (1 + math.erf(x / math.sqrt(2)))
    
    @staticmethod
    def norm_pdf(x: float) -> float:
        """Standard normal PDF"""
        return math.exp(-0.5 * x * x) / GreeksCalculator.SQRT_2PI
    
    @classmethod
    def calculate(
        cls,
        spot: float,
        strike: float,
        tte: float,  # Time to expiry in years
        iv: float,   # Implied volatility (annualized)
        r: float = 0.07,  # Risk-free rate
        is_call: bool = True
    ) -> OptionGreeks:
        """
        Calculate all Greeks for an option.
        
        Args:
            spot: Current spot price
            strike: Strike price
            tte: Time to expiry in years
            iv: Implied volatility (e.g., 0.15 for 15%)
            r: Risk-free rate
            is_call: True for CE, False for PE
            
        Returns:
            OptionGreeks dataclass
        """
        if tte <= 0 or iv <= 0:
            # At/past expiry - return intrinsic value delta
            if is_call:
                delta = 1.0 if spot > strike else 0.0
            else:
                delta = -1.0 if spot < strike else 0.0
            return OptionGreeks(delta=delta)
        
        sqrt_tte = math.sqrt(tte)
        
        # d1 and d2
        d1 = (math.log(spot / strike) + (r + 0.5 * iv * iv) * tte) / (iv * sqrt_tte)
        d2 = d1 - iv * sqrt_tte
        
        # Delta
        if is_call:
            delta = cls.norm_cdf(d1)
        else:
            delta = cls.norm_cdf(d1) - 1
        
        # Gamma (same for calls and puts)
        gamma = cls.norm_pdf(d1) / (spot * iv * sqrt_tte)
        
        # Theta (per day)
        theta_component = -(spot * cls.norm_pdf(d1) * iv) / (2 * sqrt_tte)
        if is_call:
            theta = theta_component - r * strike * math.exp(-r * tte) * cls.norm_cdf(d2)
        else:
            theta = theta_component + r * strike * math.exp(-r * tte) * cls.norm_cdf(-d2)
        theta = theta / 365  # Convert to per day
        
        # Vega (per 1% move in IV)
        vega = spot * sqrt_tte * cls.norm_pdf(d1) / 100
        
        return OptionGreeks(
            delta=delta,
            gamma=gamma,
            theta=theta,
            vega=vega
        )


# ============================================================================
# POSITION MONITOR
# ============================================================================

class PositionMonitor:
    """
    Real-time position monitoring and risk tracking.
    
    Tracks:
    - All open positions
    - Real-time P&L (MTM)
    - Portfolio Greeks
    - Exposure metrics
    - Greek limit breaches
    """
    
    def __init__(
        self,
        risk_config_path: str = None,
        trading_config_path: str = None,
        redis_host: str = 'localhost',
        redis_port: int = 6379
    ):
        """Initialize position monitor"""
        self.risk_config = self._load_config(risk_config_path, 'risk_config.yaml')
        self.trading_config = self._load_config(trading_config_path, 'trading_config.yaml')
        
        # Initialize Redis
        try:
            self.redis = redis.Redis(
                host=redis_host,
                port=redis_port,
                decode_responses=True
            )
            self.redis.ping()
            logger.info(f"Connected to Redis at {redis_host}:{redis_port}")
        except Exception as e:
            logger.warning(f"Redis connection failed: {e}")
            self.redis = None
        
        # Position storage
        self.positions: Dict[str, Position] = {}
        
        # Greeks calculator
        self.greeks_calc = GreeksCalculator()
        
        # Configuration
        self.capital = self.trading_config.get('capital', {}).get('total_capital', 200000)
        self.greek_limits = self.risk_config.get('greek_limits', {})
        
        # P&L tracking
        self.daily_pnl_curve: List[Tuple[datetime, float]] = []
        self.realized_pnl = 0.0
        self.last_reset_date = datetime.now().date()
        
        # Risk-free rate for Greeks
        self.risk_free_rate = 0.07
    
    def _load_config(self, config_path: str, default_name: str) -> Dict:
        """Load configuration from yaml file"""
        if config_path is None:
            config_path = os.path.join(
                os.path.dirname(__file__), '..', '..', '..', 'config', default_name
            )
        
        try:
            with open(config_path, 'r') as f:
                return yaml.safe_load(f) or {}
        except Exception as e:
            logger.warning(f"Failed to load {default_name}: {e}")
            return {}
    
    def add_position(self, position: Position):
        """Add a new position to monitor"""
        self.positions[position.position_id] = position
        self._save_positions_to_redis()
        logger.info(f"Added position {position.position_id}: {position.strategy}")
    
    def remove_position(self, position_id: str, exit_pnl: float = 0.0):
        """Remove a closed position"""
        if position_id in self.positions:
            position = self.positions.pop(position_id)
            self.realized_pnl += exit_pnl
            self._save_positions_to_redis()
            logger.info(f"Removed position {position_id}. Exit P&L: {exit_pnl:.2f}")
    
    def update_prices(self, spot: float, option_prices: Dict[str, float], iv: float = 0.15):
        """
        Update current prices and recalculate Greeks.
        
        Args:
            spot: Current spot price
            option_prices: Dict mapping leg_id to current price
            iv: Current implied volatility
        """
        for position in self.positions.values():
            position.current_spot = spot
            
            for leg in position.legs:
                # Update current price
                if leg.leg_id in option_prices:
                    leg.current_price = option_prices[leg.leg_id]
                
                # Calculate time to expiry
                tte = self._calculate_tte(leg.expiry)
                
                # Update Greeks
                leg.greeks = self.greeks_calc.calculate(
                    spot=spot,
                    strike=leg.strike,
                    tte=tte,
                    iv=iv,
                    r=self.risk_free_rate,
                    is_call=(leg.option_type == 'CE')
                )
            
            # Calculate unrealized P&L
            position.unrealized_pnl = self._calculate_position_pnl(position)
        
        # Record to P&L curve
        total_pnl = self.get_total_pnl()
        self.daily_pnl_curve.append((datetime.now(), total_pnl))
        
        # Publish metrics
        self._publish_metrics()
    
    def _calculate_tte(self, expiry: date) -> float:
        """Calculate time to expiry in years"""
        now = datetime.now()
        expiry_dt = datetime.combine(expiry, datetime.min.time().replace(hour=15, minute=30))
        
        # Days to expiry
        delta = expiry_dt - now
        days = max(delta.total_seconds() / 86400, 0)
        
        return days / 365
    
    def _calculate_position_pnl(self, position: Position) -> float:
        """Calculate unrealized P&L for a position"""
        pnl = 0.0
        for leg in position.legs:
            sign = 1 if leg.side == 'BUY' else -1
            leg_pnl = (leg.current_price - leg.entry_price) * sign * leg.quantity * leg.lot_size
            pnl += leg_pnl
        return pnl
    
    def get_portfolio_greeks(self) -> OptionGreeks:
        """Get aggregate portfolio Greeks"""
        total = OptionGreeks()
        for position in self.positions.values():
            total = total + position.get_aggregate_greeks()
        return total
    
    def get_total_pnl(self) -> float:
        """Get total P&L (realized + unrealized)"""
        unrealized = sum(p.unrealized_pnl for p in self.positions.values())
        return self.realized_pnl + unrealized
    
    def get_risk_metrics(self) -> PortfolioRiskMetrics:
        """
        Calculate comprehensive portfolio risk metrics.
        
        Returns:
            PortfolioRiskMetrics with all risk data
        """
        metrics = PortfolioRiskMetrics(timestamp=datetime.now().isoformat())
        
        # Position counts
        metrics.total_positions = len(self.positions)
        
        # Calculate Greeks
        portfolio_greeks = self.get_portfolio_greeks()
        metrics.net_delta = portfolio_greeks.delta
        metrics.net_gamma = portfolio_greeks.gamma
        metrics.net_theta = portfolio_greeks.theta
        metrics.net_vega = portfolio_greeks.vega
        
        # Calculate exposures
        for position in self.positions.values():
            notional = position.current_spot * sum(
                leg.quantity * leg.lot_size for leg in position.legs
            )
            metrics.total_notional += notional
            metrics.gross_exposure += abs(notional)
            metrics.margin_used += position.margin_used
        
        # Net exposure based on delta
        metrics.net_exposure = abs(metrics.net_delta) * (
            next(iter(self.positions.values())).current_spot 
            if self.positions else 24000
        )
        
        # Margin utilization
        metrics.margin_available = self.capital - metrics.margin_used
        metrics.margin_utilization = metrics.margin_used / self.capital if self.capital > 0 else 0
        
        # P&L
        metrics.unrealized_pnl = sum(p.unrealized_pnl for p in self.positions.values())
        metrics.realized_pnl = self.realized_pnl
        metrics.total_pnl = metrics.realized_pnl + metrics.unrealized_pnl
        metrics.daily_pnl = metrics.total_pnl
        
        # Greek limit usage
        delta_limit = self.greek_limits.get('delta', {}).get('max_positive', 50)
        gamma_limit = self.greek_limits.get('gamma', {}).get('max_positive', 10)
        vega_limit = self.greek_limits.get('vega', {}).get('max_positive', 100)
        
        metrics.delta_limit_usage = abs(metrics.net_delta) / delta_limit if delta_limit > 0 else 0
        metrics.gamma_limit_usage = abs(metrics.net_gamma) / gamma_limit if gamma_limit > 0 else 0
        metrics.vega_limit_usage = abs(metrics.net_vega) / vega_limit if vega_limit > 0 else 0
        
        return metrics
    
    def check_greek_limits(self) -> List[Dict]:
        """
        Check if any Greek limits are breached.
        
        Returns:
            List of breached limits with details
        """
        breaches = []
        greeks = self.get_portfolio_greeks()
        
        # Check Delta
        delta_config = self.greek_limits.get('delta', {})
        if delta_config.get('enabled', True):
            max_delta = delta_config.get('max_positive', 50)
            min_delta = delta_config.get('max_negative', -50)
            
            if greeks.delta > max_delta:
                breaches.append({
                    'greek': 'DELTA',
                    'current': greeks.delta,
                    'limit': max_delta,
                    'breach_type': 'EXCEEDED_MAX',
                    'action': delta_config.get('action_on_breach', 'no_new_trades')
                })
            elif greeks.delta < min_delta:
                breaches.append({
                    'greek': 'DELTA',
                    'current': greeks.delta,
                    'limit': min_delta,
                    'breach_type': 'EXCEEDED_MIN',
                    'action': delta_config.get('action_on_breach', 'no_new_trades')
                })
        
        # Check Gamma
        gamma_config = self.greek_limits.get('gamma', {})
        if gamma_config.get('enabled', True):
            max_gamma = gamma_config.get('max_positive', 10)
            min_gamma = gamma_config.get('max_negative', -10)
            
            if greeks.gamma > max_gamma:
                breaches.append({
                    'greek': 'GAMMA',
                    'current': greeks.gamma,
                    'limit': max_gamma,
                    'breach_type': 'EXCEEDED_MAX',
                    'action': gamma_config.get('action_on_breach', 'no_new_trades')
                })
            elif greeks.gamma < min_gamma:
                breaches.append({
                    'greek': 'GAMMA',
                    'current': greeks.gamma,
                    'limit': min_gamma,
                    'breach_type': 'EXCEEDED_MIN',
                    'action': gamma_config.get('action_on_breach', 'no_new_trades')
                })
        
        # Check Vega
        vega_config = self.greek_limits.get('vega', {})
        if vega_config.get('enabled', True):
            max_vega = vega_config.get('max_positive', 100)
            min_vega = vega_config.get('max_negative', -100)
            
            if greeks.vega > max_vega:
                breaches.append({
                    'greek': 'VEGA',
                    'current': greeks.vega,
                    'limit': max_vega,
                    'breach_type': 'EXCEEDED_MAX',
                    'action': vega_config.get('action_on_breach', 'no_new_trades')
                })
            elif greeks.vega < min_vega:
                breaches.append({
                    'greek': 'VEGA',
                    'current': greeks.vega,
                    'limit': min_vega,
                    'breach_type': 'EXCEEDED_MIN',
                    'action': vega_config.get('action_on_breach', 'no_new_trades')
                })
        
        return breaches
    
    def _save_positions_to_redis(self):
        """Save positions to Redis"""
        if not self.redis:
            return
        
        try:
            positions_data = []
            for pos in self.positions.values():
                pos_dict = {
                    'position_id': pos.position_id,
                    'symbol': pos.symbol,
                    'strategy': pos.strategy,
                    'structure': pos.structure,
                    'entry_spot': pos.entry_spot,
                    'current_spot': pos.current_spot,
                    'unrealized_pnl': pos.unrealized_pnl,
                    'margin_used': pos.margin_used,
                }
                positions_data.append(pos_dict)
            
            self.redis.set('mft:positions', json.dumps(positions_data))
            self.redis.set('mft:margin:used', str(sum(p.margin_used for p in self.positions.values())))
        except Exception as e:
            logger.error(f"Failed to save positions to Redis: {e}")
    
    def _publish_metrics(self):
        """Publish risk metrics to Redis for dashboard"""
        if not self.redis:
            return
        
        try:
            metrics = self.get_risk_metrics()
            
            # Publish as hash
            metrics_dict = {
                'total_positions': str(metrics.total_positions),
                'net_delta': f"{metrics.net_delta:.2f}",
                'net_gamma': f"{metrics.net_gamma:.4f}",
                'net_theta': f"{metrics.net_theta:.2f}",
                'net_vega': f"{metrics.net_vega:.2f}",
                'total_pnl': f"{metrics.total_pnl:.2f}",
                'margin_utilization': f"{metrics.margin_utilization:.2%}",
                'timestamp': metrics.timestamp,
            }
            
            self.redis.hset('mft:risk:metrics', mapping=metrics_dict)
            
            # Publish to stream for real-time updates
            self.redis.xadd('mft:risk:updates', metrics_dict, maxlen=1000)
            
        except Exception as e:
            logger.error(f"Failed to publish metrics: {e}")


# ============================================================================
# PNL TRACKER
# ============================================================================

class PnLTracker:
    """
    Track and analyze P&L across positions and time.
    
    Provides:
    - Real-time P&L
    - Per-position P&L breakdown
    - Daily P&L curve
    - Performance statistics
    """
    
    def __init__(self, position_monitor: PositionMonitor):
        """Initialize P&L tracker"""
        self.monitor = position_monitor
        self.trade_history: List[Dict] = []
        self.daily_stats: Dict[str, Dict] = {}
    
    def record_trade(self, position_id: str, entry_price: float, exit_price: float,
                    quantity: int, lot_size: int = 25, side: str = 'BUY'):
        """Record a completed trade"""
        sign = 1 if side == 'BUY' else -1
        pnl = (exit_price - entry_price) * sign * quantity * lot_size
        
        trade = {
            'position_id': position_id,
            'entry_price': entry_price,
            'exit_price': exit_price,
            'quantity': quantity,
            'lot_size': lot_size,
            'side': side,
            'pnl': pnl,
            'timestamp': datetime.now().isoformat(),
        }
        
        self.trade_history.append(trade)
        
        # Update daily stats
        today = datetime.now().strftime('%Y-%m-%d')
        if today not in self.daily_stats:
            self.daily_stats[today] = {'trades': 0, 'wins': 0, 'pnl': 0.0}
        
        self.daily_stats[today]['trades'] += 1
        self.daily_stats[today]['pnl'] += pnl
        if pnl > 0:
            self.daily_stats[today]['wins'] += 1
        
        return pnl
    
    def get_daily_pnl_curve(self) -> List[Tuple[str, float]]:
        """Get P&L curve for today"""
        return [
            (ts.isoformat(), pnl) 
            for ts, pnl in self.monitor.daily_pnl_curve
        ]
    
    def get_position_pnl_breakdown(self) -> List[Dict]:
        """Get P&L breakdown by position"""
        breakdown = []
        for pos in self.monitor.positions.values():
            breakdown.append({
                'position_id': pos.position_id,
                'strategy': pos.strategy,
                'entry_spot': pos.entry_spot,
                'current_spot': pos.current_spot,
                'unrealized_pnl': pos.unrealized_pnl,
                'realized_pnl': pos.realized_pnl,
                'total_pnl': pos.total_pnl,
            })
        return breakdown
    
    def get_statistics(self) -> Dict:
        """Get P&L statistics"""
        if not self.trade_history:
            return {'total_trades': 0}
        
        pnls = [t['pnl'] for t in self.trade_history]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        
        return {
            'total_trades': len(self.trade_history),
            'winning_trades': len(wins),
            'losing_trades': len(losses),
            'win_rate': len(wins) / len(self.trade_history) if self.trade_history else 0,
            'total_pnl': sum(pnls),
            'avg_win': sum(wins) / len(wins) if wins else 0,
            'avg_loss': sum(losses) / len(losses) if losses else 0,
            'profit_factor': abs(sum(wins) / sum(losses)) if losses and sum(losses) != 0 else 0,
            'max_win': max(pnls) if pnls else 0,
            'max_loss': min(pnls) if pnls else 0,
        }


# ============================================================================
# EXPOSURE MONITOR
# ============================================================================

class ExposureMonitor:
    """
    Monitor and track portfolio exposure.
    
    Tracks:
    - Gross notional exposure
    - Net exposure by underlying
    - Margin utilization
    """
    
    def __init__(
        self,
        position_monitor: PositionMonitor,
        risk_config: Dict
    ):
        """Initialize exposure monitor"""
        self.monitor = position_monitor
        self.risk_config = risk_config
        self.exposure_limits = risk_config.get('exposure_limits', {})
    
    def get_exposure_by_underlying(self) -> Dict[str, Dict]:
        """Get exposure breakdown by underlying"""
        exposure = defaultdict(lambda: {
            'gross': 0.0,
            'net': 0.0,
            'positions': 0,
            'lots': 0
        })
        
        for pos in self.monitor.positions.values():
            total_lots = sum(leg.quantity * leg.lot_size for leg in pos.legs)
            notional = pos.current_spot * total_lots
            
            exposure[pos.symbol]['gross'] += abs(notional)
            exposure[pos.symbol]['positions'] += 1
            exposure[pos.symbol]['lots'] += total_lots
            
            # Net based on delta
            greeks = pos.get_aggregate_greeks()
            exposure[pos.symbol]['net'] += greeks.delta * pos.current_spot
        
        return dict(exposure)
    
    def check_exposure_limits(self) -> List[Dict]:
        """Check if any exposure limits are breached"""
        breaches = []
        
        exposure_by_symbol = self.get_exposure_by_underlying()
        
        # Per-underlying limits
        per_underlying_config = self.exposure_limits.get('per_underlying', {})
        max_notional = per_underlying_config.get('max_notional', 500000)
        max_lots = per_underlying_config.get('max_lots', 10)
        
        for symbol, exp in exposure_by_symbol.items():
            if exp['gross'] > max_notional:
                breaches.append({
                    'type': 'PER_UNDERLYING_NOTIONAL',
                    'symbol': symbol,
                    'current': exp['gross'],
                    'limit': max_notional,
                })
            
            if exp['lots'] > max_lots:
                breaches.append({
                    'type': 'PER_UNDERLYING_LOTS',
                    'symbol': symbol,
                    'current': exp['lots'],
                    'limit': max_lots,
                })
        
        # Gross exposure limit
        gross_config = self.exposure_limits.get('gross_exposure', {})
        max_gross = gross_config.get('max_notional', 1000000)
        total_gross = sum(exp['gross'] for exp in exposure_by_symbol.values())
        
        if total_gross > max_gross:
            breaches.append({
                'type': 'GROSS_EXPOSURE',
                'current': total_gross,
                'limit': max_gross,
            })
        
        return breaches


# ============================================================================
# FASTAPI SERVICE EXTENSION
# ============================================================================

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Optional
import uvicorn

# Extend the risk engine app
risk_app = FastAPI(
    title="MFT Risk Monitor",
    description="Real-time risk monitoring service",
    version="1.0.0"
)

# Global instances
position_monitor = None
pnl_tracker = None
exposure_monitor = None


class PositionRequest(BaseModel):
    position_id: str
    symbol: str
    strategy: str
    structure: str
    legs: List[Dict]
    entry_spot: float
    margin_used: float = 0.0


class PriceUpdate(BaseModel):
    spot: float
    option_prices: Dict[str, float]
    iv: float = 0.15


@risk_app.on_event("startup")
async def startup():
    global position_monitor, pnl_tracker, exposure_monitor
    
    redis_host = os.getenv('REDIS_HOST', 'localhost')
    redis_port = int(os.getenv('REDIS_PORT', 6379))
    
    position_monitor = PositionMonitor(
        redis_host=redis_host,
        redis_port=redis_port
    )
    pnl_tracker = PnLTracker(position_monitor)
    exposure_monitor = ExposureMonitor(position_monitor, position_monitor.risk_config)
    
    logger.info("Position Monitor started")


@risk_app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "risk-monitor",
        "positions": len(position_monitor.positions) if position_monitor else 0,
    }


@risk_app.post("/positions")
async def add_position(request: PositionRequest):
    """Add a new position to monitor"""
    if not position_monitor:
        raise HTTPException(status_code=503, detail="Monitor not initialized")
    
    legs = []
    for leg_data in request.legs:
        leg = PositionLeg(
            leg_id=leg_data['leg_id'],
            symbol=request.symbol,
            option_type=leg_data['option_type'],
            strike=leg_data['strike'],
            expiry=datetime.strptime(leg_data['expiry'], '%Y-%m-%d').date(),
            side=leg_data['side'],
            quantity=leg_data.get('quantity', 1),
            lot_size=leg_data.get('lot_size', 25),
            entry_price=leg_data['entry_price'],
            current_price=leg_data['entry_price'],
        )
        legs.append(leg)
    
    position = Position(
        position_id=request.position_id,
        symbol=request.symbol,
        strategy=request.strategy,
        structure=request.structure,
        legs=legs,
        entry_time=datetime.now(),
        entry_spot=request.entry_spot,
        current_spot=request.entry_spot,
        margin_used=request.margin_used,
    )
    
    position_monitor.add_position(position)
    return {"status": "added", "position_id": request.position_id}


@risk_app.delete("/positions/{position_id}")
async def remove_position(position_id: str, exit_pnl: float = 0.0):
    """Remove a closed position"""
    if not position_monitor:
        raise HTTPException(status_code=503, detail="Monitor not initialized")
    
    position_monitor.remove_position(position_id, exit_pnl)
    return {"status": "removed", "position_id": position_id}


@risk_app.post("/prices/update")
async def update_prices(request: PriceUpdate):
    """Update current prices and recalculate"""
    if not position_monitor:
        raise HTTPException(status_code=503, detail="Monitor not initialized")
    
    position_monitor.update_prices(
        spot=request.spot,
        option_prices=request.option_prices,
        iv=request.iv
    )
    return {"status": "updated"}


@risk_app.get("/metrics")
async def get_metrics():
    """Get current risk metrics"""
    if not position_monitor:
        raise HTTPException(status_code=503, detail="Monitor not initialized")
    
    metrics = position_monitor.get_risk_metrics()
    return asdict(metrics)


@risk_app.get("/greeks")
async def get_greeks():
    """Get portfolio Greeks"""
    if not position_monitor:
        raise HTTPException(status_code=503, detail="Monitor not initialized")
    
    greeks = position_monitor.get_portfolio_greeks()
    return asdict(greeks)


@risk_app.get("/greek-limits/check")
async def check_greek_limits():
    """Check if any Greek limits are breached"""
    if not position_monitor:
        raise HTTPException(status_code=503, detail="Monitor not initialized")
    
    breaches = position_monitor.check_greek_limits()
    return {"breaches": breaches, "count": len(breaches)}


@risk_app.get("/exposure")
async def get_exposure():
    """Get exposure breakdown"""
    if not exposure_monitor:
        raise HTTPException(status_code=503, detail="Monitor not initialized")
    
    return exposure_monitor.get_exposure_by_underlying()


@risk_app.get("/exposure/check")
async def check_exposure_limits():
    """Check exposure limits"""
    if not exposure_monitor:
        raise HTTPException(status_code=503, detail="Monitor not initialized")
    
    breaches = exposure_monitor.check_exposure_limits()
    return {"breaches": breaches, "count": len(breaches)}


@risk_app.get("/pnl")
async def get_pnl():
    """Get P&L summary"""
    if not position_monitor or not pnl_tracker:
        raise HTTPException(status_code=503, detail="Monitor not initialized")
    
    return {
        "realized": position_monitor.realized_pnl,
        "unrealized": sum(p.unrealized_pnl for p in position_monitor.positions.values()),
        "total": position_monitor.get_total_pnl(),
        "statistics": pnl_tracker.get_statistics(),
    }


@risk_app.get("/pnl/curve")
async def get_pnl_curve():
    """Get daily P&L curve"""
    if not pnl_tracker:
        raise HTTPException(status_code=503, detail="Monitor not initialized")
    
    return {"curve": pnl_tracker.get_daily_pnl_curve()}


@risk_app.get("/pnl/breakdown")
async def get_pnl_breakdown():
    """Get P&L breakdown by position"""
    if not pnl_tracker:
        raise HTTPException(status_code=503, detail="Monitor not initialized")
    
    return {"breakdown": pnl_tracker.get_position_pnl_breakdown()}


if __name__ == "__main__":
    uvicorn.run(
        risk_app,
        host="0.0.0.0",
        port=int(os.getenv('MONITOR_PORT', 8012)),
        log_level="info"
    )

