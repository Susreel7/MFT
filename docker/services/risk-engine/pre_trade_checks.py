"""
MFT Trading System - Pre-Trade Risk Checks
============================================

Validates all trading signals before execution.
All checks must complete in <10ms for low-latency requirements.

Checks:
- Max Loss Check
- Liquidity Check
- Slippage Estimate
- Margin Check
- Position Limits
- Time Window Check
- Regime Validation

Author: MFT System
"""

import os
import sys
import time
import json
import yaml
import redis
import logging
from datetime import datetime, time as dtime
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Tuple
from enum import Enum

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ============================================================================
# DATA CLASSES
# ============================================================================

class CheckStatus(Enum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    WARNING = "WARNING"
    SKIPPED = "SKIPPED"


@dataclass
class RiskCheckResult:
    """Result of pre-trade risk validation"""
    approved: bool
    checks_passed: List[str] = field(default_factory=list)
    checks_failed: List[str] = field(default_factory=list)
    checks_warning: List[str] = field(default_factory=list)
    rejection_reasons: List[str] = field(default_factory=list)
    estimated_margin: float = 0.0
    max_loss: float = 0.0
    estimated_slippage: float = 0.0
    check_duration_ms: float = 0.0
    timestamp: str = ""
    
    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class TradeSignal:
    """Incoming trade signal to validate"""
    signal_id: str
    strategy: str
    symbol: str
    direction: str  # BULLISH, BEARISH, NEUTRAL
    structure: str  # DEBIT_SPREAD, IRON_CONDOR, etc.
    legs: List[Dict]
    quantity: int = 1
    max_risk: float = 0.0
    timestamp: str = ""


@dataclass
class PositionInfo:
    """Current position information"""
    symbol: str
    strategy: str
    entry_time: datetime
    quantity: int
    unrealized_pnl: float
    margin_used: float


# ============================================================================
# PRE-TRADE RISK CHECKER
# ============================================================================

class PreTradeRiskChecker:
    """
    Pre-trade risk validation engine.
    
    Validates all incoming signals against risk rules before execution.
    All checks are designed to complete in <10ms.
    """
    
    def __init__(
        self,
        risk_config_path: str = None,
        trading_config_path: str = None,
        redis_host: str = 'localhost',
        redis_port: int = 6379
    ):
        """
        Initialize risk checker.
        
        Args:
            risk_config_path: Path to risk_config.yaml
            trading_config_path: Path to trading_config.yaml
            redis_host: Redis host
            redis_port: Redis port
        """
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
        
        # Initialize Kite client (lazy loading)
        self.kite = None
        
        # Cache for frequently accessed data
        self._cache = {
            'capital': self.trading_config.get('capital', {}).get('total_capital', 200000),
            'max_positions': self.trading_config.get('position_limits', {}).get('max_open_positions', 1),
            'max_daily_trades': self.trading_config.get('position_limits', {}).get('max_trades_per_day', 3),
            'max_risk_per_trade': self.trading_config.get('risk_parameters', {}).get('max_risk_per_trade', 0.003),
            'max_margin_usage': self.trading_config.get('risk_parameters', {}).get('max_margin_usage', 0.40),
        }
        
        # Daily state
        self.daily_trades = 0
        self.daily_pnl = 0.0
        self.last_reset_date = datetime.now().date()
    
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
    
    def validate_signal(self, signal: TradeSignal, features: Dict,
                       prediction: Dict = None) -> RiskCheckResult:
        """
        Validate a trading signal against all risk rules.
        
        Args:
            signal: Trade signal to validate
            features: Current market features
            prediction: ML prediction (regime, direction)
        
        Returns:
            RiskCheckResult with approval status and details
        """
        start_time = time.perf_counter()
        
        # Reset daily counters if new day
        self._check_daily_reset()
        
        result = RiskCheckResult(
            approved=True,
            timestamp=datetime.now().isoformat()
        )
        
        prediction = prediction or {}
        
        # Run all checks
        checks = [
            ('MAX_LOSS', self._check_max_loss, (signal,)),
            ('LIQUIDITY', self._check_liquidity, (signal, features)),
            ('SLIPPAGE', self._check_slippage, (signal, features)),
            ('MARGIN', self._check_margin, (signal,)),
            ('POSITION_LIMITS', self._check_position_limits, (signal,)),
            ('TIME_WINDOW', self._check_time_window, (features,)),
            ('REGIME', self._check_regime, (signal, prediction)),
        ]
        
        for check_name, check_func, check_args in checks:
            try:
                passed, reason, data = check_func(*check_args)
                
                if passed:
                    result.checks_passed.append(check_name)
                else:
                    result.checks_failed.append(check_name)
                    result.rejection_reasons.append(reason)
                    result.approved = False
                
                # Collect additional data
                if check_name == 'MAX_LOSS' and data:
                    result.max_loss = data.get('max_loss', 0)
                elif check_name == 'MARGIN' and data:
                    result.estimated_margin = data.get('margin', 0)
                elif check_name == 'SLIPPAGE' and data:
                    result.estimated_slippage = data.get('slippage', 0)
                    
            except Exception as e:
                logger.error(f"Check {check_name} failed: {e}")
                result.checks_failed.append(check_name)
                result.rejection_reasons.append(f"{check_name}: Error - {str(e)}")
                result.approved = False
        
        # Calculate duration
        result.check_duration_ms = (time.perf_counter() - start_time) * 1000
        
        # Log result
        self._log_result(signal, result)
        
        return result
    
    def _check_daily_reset(self):
        """Reset daily counters if new trading day"""
        today = datetime.now().date()
        if today > self.last_reset_date:
            self.daily_trades = 0
            self.daily_pnl = 0.0
            self.last_reset_date = today
            logger.info("Daily counters reset")
    
    # ========================================================================
    # INDIVIDUAL CHECKS
    # ========================================================================
    
    def _check_max_loss(self, signal: TradeSignal) -> Tuple[bool, str, Dict]:
        """
        Check if potential max loss is within limits.
        
        Max loss per trade < 0.3% of capital
        """
        capital = self._cache['capital']
        max_risk_pct = self._cache['max_risk_per_trade']
        max_allowed_loss = capital * max_risk_pct
        
        # Calculate max loss from signal
        max_loss = signal.max_risk
        if max_loss == 0:
            # Estimate from spread structure
            max_loss = self._estimate_max_loss(signal)
        
        data = {'max_loss': max_loss, 'max_allowed': max_allowed_loss}
        
        if max_loss > max_allowed_loss:
            return False, f"Max loss {max_loss:.0f} exceeds limit {max_allowed_loss:.0f}", data
        
        return True, "", data
    
    def _estimate_max_loss(self, signal: TradeSignal) -> float:
        """Estimate maximum loss from trade structure"""
        structure = signal.structure.upper()
        
        # Debit spreads: max loss = debit paid
        if structure in ['DEBIT_SPREAD', 'BULL_CALL_SPREAD', 'BEAR_PUT_SPREAD', 'LONG_STRADDLE']:
            total_debit = sum(
                leg.get('premium', 0) * leg.get('quantity', 1) * leg.get('lot_size', 25)
                for leg in signal.legs if leg.get('side', '').upper() == 'BUY'
            )
            return total_debit
        
        # Credit spreads: max loss = spread width - credit received
        if structure in ['CREDIT_SPREAD', 'IRON_CONDOR', 'IRON_BUTTERFLY', 'SHORT_STRANGLE']:
            # Conservative estimate
            lot_size = signal.legs[0].get('lot_size', 25) if signal.legs else 25
            return 2000 * signal.quantity * lot_size / 25  # Assume ~2000 max loss per lot
        
        # Default conservative estimate
        return self._cache['capital'] * self._cache['max_risk_per_trade']
    
    def _check_liquidity(self, signal: TradeSignal, features: Dict) -> Tuple[bool, str, Dict]:
        """
        Check if sufficient liquidity exists.
        
        - Bid-ask spread < 2% of option price
        - Order size < 10% of estimated liquidity
        """
        liquidity_config = self.risk_config.get('liquidity_requirements', {})
        max_spread_pct = liquidity_config.get('max_bid_ask_spread_percent', 0.02)
        max_order_size_pct = liquidity_config.get('max_order_size_percent', 0.10)
        
        # Get bid-ask spread from features
        bid_ask_spread = features.get('bid_ask_spread', 0.01)
        option_price = features.get('option_price', 100)
        
        if option_price > 0:
            spread_pct = bid_ask_spread / option_price
            if spread_pct > max_spread_pct:
                return False, f"Bid-ask spread {spread_pct:.1%} exceeds {max_spread_pct:.0%}", {}
        
        # Check order size vs liquidity
        order_imbalance = features.get('order_imbalance', 0)
        if abs(order_imbalance) > 0.7:  # High imbalance = low liquidity
            return False, f"Order imbalance {order_imbalance:.2f} indicates low liquidity", {}
        
        return True, "", {}
    
    def _check_slippage(self, signal: TradeSignal, features: Dict) -> Tuple[bool, str, Dict]:
        """
        Check if expected slippage is acceptable.
        
        Expected slippage < 10% of spread value
        """
        slippage_config = self.risk_config.get('slippage_limits', {})
        max_slippage_pct = slippage_config.get('per_trade', {}).get('max_percent', 0.15)
        
        # Estimate slippage from bid-ask spread
        bid_ask_spread = features.get('bid_ask_spread', 0.01)
        num_legs = len(signal.legs)
        
        # Each leg incurs half the spread as slippage
        estimated_slippage = bid_ask_spread * num_legs * 0.5
        
        # As percentage of trade value
        trade_value = self._estimate_trade_value(signal)
        if trade_value > 0:
            slippage_pct = estimated_slippage / trade_value
            if slippage_pct > max_slippage_pct:
                return False, f"Expected slippage {slippage_pct:.1%} exceeds {max_slippage_pct:.0%}", {'slippage': estimated_slippage}
        
        return True, "", {'slippage': estimated_slippage}
    
    def _estimate_trade_value(self, signal: TradeSignal) -> float:
        """Estimate total trade value"""
        total = 0
        for leg in signal.legs:
            premium = leg.get('premium', 100)
            qty = leg.get('quantity', 1)
            lot_size = leg.get('lot_size', 25)
            total += premium * qty * lot_size
        return total if total > 0 else 1000  # Default
    
    def _check_margin(self, signal: TradeSignal) -> Tuple[bool, str, Dict]:
        """
        Check if sufficient margin available.
        
        Total margin usage < 40% of capital
        """
        capital = self._cache['capital']
        max_margin_pct = self._cache['max_margin_usage']
        max_margin = capital * max_margin_pct
        
        # Get current margin usage from Redis or estimate
        current_margin = self._get_current_margin_usage()
        
        # Estimate margin for new trade
        new_trade_margin = self._estimate_margin(signal)
        
        total_margin = current_margin + new_trade_margin
        data = {'margin': new_trade_margin, 'current': current_margin, 'total': total_margin}
        
        if total_margin > max_margin:
            return False, f"Total margin {total_margin:.0f} would exceed limit {max_margin:.0f}", data
        
        return True, "", data
    
    def _get_current_margin_usage(self) -> float:
        """Get current margin usage from Redis or Kite"""
        if self.redis:
            try:
                margin_str = self.redis.get('mft:margin:used')
                if margin_str:
                    return float(margin_str)
            except:
                pass
        
        # Default to 0 if not available
        return 0.0
    
    def _estimate_margin(self, signal: TradeSignal) -> float:
        """Estimate margin requirement for trade"""
        structure = signal.structure.upper()
        lot_size = signal.legs[0].get('lot_size', 25) if signal.legs else 25
        qty = signal.quantity
        
        # Rough margin estimates per lot
        margin_per_lot = {
            'DEBIT_SPREAD': 5000,
            'CREDIT_SPREAD': 20000,
            'IRON_CONDOR': 25000,
            'IRON_BUTTERFLY': 25000,
            'LONG_STRADDLE': 30000,
            'SHORT_STRANGLE': 40000,
        }
        
        base_margin = margin_per_lot.get(structure, 20000)
        return base_margin * qty * lot_size / 25
    
    def _check_position_limits(self, signal: TradeSignal) -> Tuple[bool, str, Dict]:
        """
        Check position limits.
        
        - Max open positions: 1
        - Max trades per day: 3
        - No duplicate underlying positions
        """
        max_positions = self._cache['max_positions']
        max_daily_trades = self._cache['max_daily_trades']
        
        # Get current positions from Redis
        current_positions = self._get_current_positions()
        
        # Check max positions
        if len(current_positions) >= max_positions:
            return False, f"Already at max positions ({max_positions})", {}
        
        # Check daily trade limit
        if self.daily_trades >= max_daily_trades:
            return False, f"Daily trade limit reached ({max_daily_trades})", {}
        
        # Check for duplicate underlying
        for pos in current_positions:
            if pos.get('symbol') == signal.symbol:
                return False, f"Already have position in {signal.symbol}", {}
        
        return True, "", {}
    
    def _get_current_positions(self) -> List[Dict]:
        """Get current open positions from Redis"""
        if self.redis:
            try:
                positions_json = self.redis.get('mft:positions')
                if positions_json:
                    return json.loads(positions_json)
            except:
                pass
        return []
    
    def _check_time_window(self, features: Dict) -> Tuple[bool, str, Dict]:
        """
        Check if within valid trading time window.
        
        - After 09:20 (skip opening volatility)
        - Before 14:45 (no new entries)
        """
        now = datetime.now()
        
        # Get from features or use current time
        minutes_since_open = features.get('minutes_since_open', 
                                          (now.hour - 9) * 60 + now.minute - 15)
        minutes_to_close = features.get('minutes_to_close',
                                        (15 - now.hour) * 60 + (30 - now.minute))
        
        # Must be at least 5 minutes after open (09:20)
        if minutes_since_open < 5:
            return False, f"Too early: {minutes_since_open} mins since open (need 5+)", {}
        
        # Must be at least 45 minutes before close (14:45)
        if minutes_to_close < 45:
            return False, f"Too late: {minutes_to_close} mins to close (need 45+)", {}
        
        return True, "", {}
    
    def _check_regime(self, signal: TradeSignal, prediction: Dict) -> Tuple[bool, str, Dict]:
        """
        Check if regime allows the strategy.
        
        - Regime != 'CHOPPY_NO_TRADE' or 'VOLATILE_CHOPPY'
        - Strategy matches regime
        """
        regime = prediction.get('regime', 'UNKNOWN')
        
        # Blocked regimes
        blocked_regimes = ['CHOPPY_NO_TRADE', 'VOLATILE_CHOPPY', 'NO_TRADE']
        if regime.upper() in blocked_regimes:
            return False, f"Regime {regime} blocks trading", {}
        
        # Strategy-regime compatibility
        strategy = signal.strategy.lower()
        
        # Premium selling strategies need range-bound
        premium_strategies = ['iron_condor', 'iron_butterfly', 'short_strangle', 'eod_theta']
        if strategy in premium_strategies:
            if regime.upper() not in ['RANGE_BOUND', 'RANGE_BOUND_NEUTRAL', 'UNKNOWN']:
                return False, f"Premium strategy {strategy} incompatible with {regime}", {}
        
        # Directional strategies need trending regime
        directional_strategies = ['bull_call_spread', 'bear_put_spread', 'momentum_breakout']
        if strategy in directional_strategies:
            if regime.upper() not in ['TRENDING_UP', 'TRENDING_DOWN', 'UNKNOWN']:
                return False, f"Directional strategy {strategy} incompatible with {regime}", {}
        
        return True, "", {}
    
    # ========================================================================
    # LOGGING
    # ========================================================================
    
    def _log_result(self, signal: TradeSignal, result: RiskCheckResult):
        """Log risk check result to Redis stream"""
        log_entry = {
            'signal_id': signal.signal_id,
            'strategy': signal.strategy,
            'symbol': signal.symbol,
            'approved': str(result.approved),
            'checks_passed': ','.join(result.checks_passed),
            'checks_failed': ','.join(result.checks_failed),
            'rejection_reasons': '|'.join(result.rejection_reasons),
            'max_loss': str(result.max_loss),
            'estimated_margin': str(result.estimated_margin),
            'duration_ms': f"{result.check_duration_ms:.2f}",
            'timestamp': result.timestamp,
        }
        
        if self.redis:
            try:
                self.redis.xadd('mft:risk:logs', log_entry, maxlen=10000)
            except Exception as e:
                logger.error(f"Failed to log to Redis: {e}")
        
        # Also log locally
        status = "APPROVED" if result.approved else "REJECTED"
        logger.info(
            f"Risk Check {status}: {signal.signal_id} ({signal.strategy}) "
            f"in {result.check_duration_ms:.2f}ms"
        )
        if not result.approved:
            logger.warning(f"Rejection reasons: {result.rejection_reasons}")
    
    def record_trade(self, signal: TradeSignal, executed: bool = True):
        """Record that a trade was executed (for daily counting)"""
        if executed:
            self.daily_trades += 1
            logger.info(f"Trade recorded. Daily count: {self.daily_trades}")
    
    def update_pnl(self, pnl: float):
        """Update daily P&L"""
        self.daily_pnl += pnl
        logger.info(f"P&L updated. Daily P&L: {self.daily_pnl:.2f}")


# ============================================================================
# FASTAPI SERVICE
# ============================================================================

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Optional
import uvicorn

app = FastAPI(
    title="MFT Risk Engine",
    description="Pre-trade risk validation service",
    version="1.0.0"
)

# Initialize risk checker
risk_checker = None


class SignalRequest(BaseModel):
    signal_id: str
    strategy: str
    symbol: str
    direction: str
    structure: str
    legs: List[Dict]
    quantity: int = 1
    max_risk: float = 0.0
    features: Dict = {}
    prediction: Dict = {}


class RiskResponse(BaseModel):
    approved: bool
    checks_passed: List[str]
    checks_failed: List[str]
    rejection_reasons: List[str]
    estimated_margin: float
    max_loss: float
    estimated_slippage: float
    check_duration_ms: float


@app.on_event("startup")
async def startup():
    global risk_checker
    redis_host = os.getenv('REDIS_HOST', 'localhost')
    redis_port = int(os.getenv('REDIS_PORT', 6379))
    risk_checker = PreTradeRiskChecker(
        redis_host=redis_host,
        redis_port=redis_port
    )
    logger.info("Risk Engine started")


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "risk-engine",
        "daily_trades": risk_checker.daily_trades if risk_checker else 0,
        "daily_pnl": risk_checker.daily_pnl if risk_checker else 0.0,
    }


@app.post("/validate", response_model=RiskResponse)
async def validate_signal(request: SignalRequest):
    """Validate a trading signal"""
    if not risk_checker:
        raise HTTPException(status_code=503, detail="Risk engine not initialized")
    
    signal = TradeSignal(
        signal_id=request.signal_id,
        strategy=request.strategy,
        symbol=request.symbol,
        direction=request.direction,
        structure=request.structure,
        legs=request.legs,
        quantity=request.quantity,
        max_risk=request.max_risk,
    )
    
    result = risk_checker.validate_signal(
        signal, request.features, request.prediction
    )
    
    return RiskResponse(
        approved=result.approved,
        checks_passed=result.checks_passed,
        checks_failed=result.checks_failed,
        rejection_reasons=result.rejection_reasons,
        estimated_margin=result.estimated_margin,
        max_loss=result.max_loss,
        estimated_slippage=result.estimated_slippage,
        check_duration_ms=result.check_duration_ms,
    )


@app.post("/record-trade")
async def record_trade(signal_id: str):
    """Record that a trade was executed"""
    if risk_checker:
        risk_checker.daily_trades += 1
    return {"status": "recorded", "daily_trades": risk_checker.daily_trades}


@app.post("/update-pnl")
async def update_pnl(pnl: float):
    """Update daily P&L"""
    if risk_checker:
        risk_checker.daily_pnl += pnl
    return {"status": "updated", "daily_pnl": risk_checker.daily_pnl}


@app.get("/stats")
async def get_stats():
    """Get current risk stats"""
    if not risk_checker:
        raise HTTPException(status_code=503, detail="Risk engine not initialized")
    
    return {
        "daily_trades": risk_checker.daily_trades,
        "daily_pnl": risk_checker.daily_pnl,
        "max_daily_trades": risk_checker._cache['max_daily_trades'],
        "max_positions": risk_checker._cache['max_positions'],
        "capital": risk_checker._cache['capital'],
    }


if __name__ == "__main__":
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=int(os.getenv('PORT', 8011)),
        log_level="info"
    )

