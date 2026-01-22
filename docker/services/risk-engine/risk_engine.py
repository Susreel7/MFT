"""
MFT Trading System - Unified Risk Engine Service
==================================================

Main Risk Engine microservice that orchestrates:
- Pre-trade validation
- Real-time position monitoring
- Kill switch management
- Telegram alerts

Subscribes to trade signals from Redis and validates before execution.

Author: MFT System
Port: 8007
"""

import os
import sys
import json
import time
import asyncio
import logging
import threading
from datetime import datetime, date, timedelta
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional
from contextlib import asynccontextmanager

import yaml
import redis
import requests
from fastapi import FastAPI, HTTPException, Depends, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel
import uvicorn

# Import our risk components
from pre_trade_checks import PreTradeRiskChecker, TradeSignal, RiskCheckResult
from position_monitor import PositionMonitor, Position, PositionLeg, OptionGreeks, PnLTracker, ExposureMonitor
from kill_switch import KillSwitchManager, KillSwitchType, KillSwitchState

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ============================================================================
# CONFIGURATION - loaded from config files with env var overrides
# ============================================================================

# Add common module to path
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'common'))

try:
    from config_loader import ConfigLoader
    _config = ConfigLoader()
    logger.info("Loaded configuration from YAML files")
except ImportError:
    logger.warning("Common config_loader not found, using fallback")
    _config = None

def _load_yaml_fallback(filename: str, default_path: str = '/app/config') -> Dict:
    """Fallback YAML loader if common module unavailable"""
    paths = [
        os.path.join(default_path, filename),
        os.path.join(os.path.dirname(__file__), '..', '..', '..', 'config', filename),
        os.path.join('config', filename),
    ]
    for path in paths:
        if os.path.exists(path):
            try:
                with open(path, 'r') as f:
                    return yaml.safe_load(f) or {}
            except Exception as e:
                logger.warning(f"Failed to load {path}: {e}")
    return {}

# Load configs using common loader or fallback
if _config:
    # Use common config loader
    REDIS_HOST = _config.get_redis_host('localhost')
    REDIS_PORT = _config.get_redis_port(6379)
    REDIS_PASSWORD = _config.get_redis_password()
    PORT = _config.get_service_port('risk_engine', env_var='PORT', default=8007)
    SIGNAL_STREAM = _config.get_redis_stream('signals', 'mft:signals')
    FEATURE_STREAM = _config.get_redis_stream('features', 'mft:features')
    
    # Telegram config
    TELEGRAM_ENABLED = _config.is_telegram_enabled()
    TELEGRAM_BOT_TOKEN = _config.get_telegram_bot_token()
    TELEGRAM_CHAT_ID = _config.get_telegram_chat_id('high')
    
    # Admin auth
    _service_auth = _config.get('service_auth.admin', {}, 'credentials')
    ADMIN_USERNAME = os.getenv('ADMIN_USERNAME', _service_auth.get('username', 'admin'))
    ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', _service_auth.get('password', ''))
else:
    # Fallback to direct YAML loading
    _services_config = _load_yaml_fallback('services_config.yaml')
    _risk_config = _load_yaml_fallback('risk_config.yaml')
    _credentials = _load_yaml_fallback('credentials.yaml')
    
    _redis_config = _services_config.get('redis', {})
    REDIS_HOST = os.getenv('REDIS_HOST', _redis_config.get('host', 'localhost'))
    REDIS_PORT = int(os.getenv('REDIS_PORT', _redis_config.get('port', 6379)))
    REDIS_PASSWORD = os.getenv('REDIS_PASSWORD', '')
    
    _streams = _redis_config.get('streams', {})
    SIGNAL_STREAM = os.getenv('SIGNAL_STREAM', _streams.get('signals', 'mft:signals'))
    FEATURE_STREAM = os.getenv('FEATURE_STREAM', _streams.get('features', 'mft:features'))
    
    _risk_service_config = _services_config.get('services', {}).get('risk_engine', {})
    PORT = int(os.getenv('PORT', _risk_service_config.get('port', 8007)))
    
    _alerting_config = _risk_config.get('alerting', {}).get('telegram', {})
    _telegram_creds = _credentials.get('telegram', {})
    TELEGRAM_ENABLED = os.getenv('TELEGRAM_ENABLED', str(_alerting_config.get('enabled', False))).lower() == 'true'
    TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', _telegram_creds.get('bot_token', ''))
    TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID', _telegram_creds.get('chat_ids', {}).get('high', ''))
    
    _service_auth = _credentials.get('service_auth', {}).get('admin', {})
    ADMIN_USERNAME = os.getenv('ADMIN_USERNAME', _service_auth.get('username', 'admin'))
    ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', _service_auth.get('password', ''))


# ============================================================================
# TELEGRAM ALERTING
# ============================================================================

class TelegramAlerter:
    """Send alerts via Telegram bot"""
    
    def __init__(self, bot_token: str, chat_id: str, enabled: bool = True, throttle_seconds: int = 60):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.enabled = enabled and bot_token and chat_id
        self.base_url = f"https://api.telegram.org/bot{bot_token}"
        self.last_alert_time: Dict[str, datetime] = {}
        self.throttle_seconds = throttle_seconds  # Min time between same alert type (from config)
    
    def send_alert(self, message: str, alert_type: str = "INFO", priority: str = "MEDIUM"):
        """Send alert message to Telegram"""
        if not self.enabled:
            logger.info(f"[TELEGRAM DISABLED] {alert_type}: {message}")
            return False
        
        # Throttle similar alerts
        now = datetime.now()
        last_time = self.last_alert_time.get(alert_type)
        if last_time and (now - last_time).total_seconds() < self.throttle_seconds:
            logger.debug(f"Alert throttled: {alert_type}")
            return False
        
        try:
            # Format message with emoji based on priority
            emoji = {
                "LOW": "ℹ️",
                "MEDIUM": "⚠️",
                "HIGH": "🚨",
                "CRITICAL": "🔴"
            }.get(priority, "📢")
            
            formatted = f"{emoji} *MFT Risk Alert*\n\n*Type:* {alert_type}\n*Priority:* {priority}\n\n{message}"
            
            url = f"{self.base_url}/sendMessage"
            payload = {
                "chat_id": self.chat_id,
                "text": formatted,
                "parse_mode": "Markdown"
            }
            
            response = requests.post(url, json=payload, timeout=10)
            if response.status_code == 200:
                self.last_alert_time[alert_type] = now
                logger.info(f"Telegram alert sent: {alert_type}")
                return True
            else:
                logger.error(f"Telegram API error: {response.status_code}")
                return False
                
        except Exception as e:
            logger.error(f"Failed to send Telegram alert: {e}")
            return False
    
    def send_kill_switch_alert(self, switch_type: str, reason: str, priority: str):
        """Send kill switch activation alert"""
        message = f"*Kill Switch Activated!*\n\n" \
                  f"*Switch:* `{switch_type}`\n" \
                  f"*Reason:* {reason}\n" \
                  f"*Time:* {datetime.now().strftime('%H:%M:%S')}"
        
        return self.send_alert(message, f"KILL_SWITCH_{switch_type}", priority)
    
    def send_trade_rejection_alert(self, signal_id: str, strategy: str, reasons: List[str]):
        """Send trade rejection alert"""
        message = f"*Trade Rejected*\n\n" \
                  f"*Signal:* `{signal_id}`\n" \
                  f"*Strategy:* {strategy}\n" \
                  f"*Reasons:*\n" + "\n".join([f"• {r}" for r in reasons])
        
        return self.send_alert(message, "TRADE_REJECTION", "LOW")
    
    def send_daily_summary(self, pnl: float, trades: int, win_rate: float):
        """Send end-of-day summary"""
        emoji = "📈" if pnl >= 0 else "📉"
        message = f"*Daily Trading Summary* {emoji}\n\n" \
                  f"*P&L:* ₹{pnl:,.0f}\n" \
                  f"*Trades:* {trades}\n" \
                  f"*Win Rate:* {win_rate:.1%}"
        
        return self.send_alert(message, "DAILY_SUMMARY", "LOW")


# ============================================================================
# UNIFIED RISK ENGINE
# ============================================================================

class RiskEngine:
    """
    Unified Risk Engine that orchestrates all risk management.
    
    Components:
    - PreTradeRiskChecker: Validate signals before execution
    - PositionMonitor: Track positions and Greeks in real-time
    - KillSwitchManager: Safety controls and emergency stops
    - TelegramAlerter: Send alerts for important events
    """
    
    def __init__(self):
        """Initialize the Risk Engine"""
        logger.info("Initializing Risk Engine...")
        
        # Load configurations
        self.risk_config = self._load_config('risk_config.yaml')
        self.trading_config = self._load_config('trading_config.yaml')
        
        # Initialize Redis
        self.redis = self._connect_redis()
        
        # Initialize components
        self.pre_trade_checker = PreTradeRiskChecker(
            redis_host=REDIS_HOST,
            redis_port=REDIS_PORT
        )
        
        self.position_monitor = PositionMonitor(
            redis_host=REDIS_HOST,
            redis_port=REDIS_PORT
        )
        
        self.kill_switch_manager = KillSwitchManager(
            redis_host=REDIS_HOST,
            redis_port=REDIS_PORT,
            on_flatten_all=self._flatten_all_positions,
            on_force_exit=self._force_exit_positions
        )
        
        self.pnl_tracker = PnLTracker(self.position_monitor)
        self.exposure_monitor = ExposureMonitor(self.position_monitor, self.risk_config)
        
        # Initialize Telegram alerter
        # Load throttle from config (alerting.telegram.throttle_seconds)
        telegram_throttle = self.risk_config.get('alerting', {}).get('telegram', {}).get('throttle_seconds', 60)
        self.telegram = TelegramAlerter(
            bot_token=TELEGRAM_BOT_TOKEN,
            chat_id=TELEGRAM_CHAT_ID,
            enabled=TELEGRAM_ENABLED,
            throttle_seconds=telegram_throttle
        )
        
        # Signal processing state
        self._running = False
        self._signal_thread: Optional[threading.Thread] = None
        self._last_signal_id = '0'
        
        # Statistics
        self.stats = {
            'signals_received': 0,
            'signals_approved': 0,
            'signals_rejected': 0,
            'start_time': datetime.now().isoformat()
        }
        
        logger.info("Risk Engine initialized successfully")
    
    def _load_config(self, filename: str) -> Dict:
        """Load configuration file"""
        paths = [
            os.path.join(os.path.dirname(__file__), '..', '..', '..', 'config', filename),
            os.path.join('/app/config', filename),
            os.path.join('.', 'config', filename),
        ]
        
        for path in paths:
            try:
                with open(path, 'r') as f:
                    return yaml.safe_load(f) or {}
            except:
                continue
        
        logger.warning(f"Could not load {filename}, using defaults")
        return {}
    
    def _connect_redis(self) -> Optional[redis.Redis]:
        """Connect to Redis"""
        try:
            r = redis.Redis(
                host=REDIS_HOST,
                port=REDIS_PORT,
                password=REDIS_PASSWORD if REDIS_PASSWORD else None,
                decode_responses=True
            )
            r.ping()
            logger.info(f"Connected to Redis at {REDIS_HOST}:{REDIS_PORT}")
            return r
        except Exception as e:
            logger.error(f"Redis connection failed: {e}")
            return None
    
    # ========================================================================
    # SIGNAL PROCESSING
    # ========================================================================
    
    def start(self):
        """Start the Risk Engine"""
        logger.info("Starting Risk Engine...")
        
        self._running = True
        
        # Start kill switch monitoring
        self.kill_switch_manager.start_monitoring()
        
        # Start signal processing thread
        self._signal_thread = threading.Thread(target=self._process_signals, daemon=True)
        self._signal_thread.start()
        
        logger.info("Risk Engine started")
    
    def stop(self):
        """Stop the Risk Engine"""
        logger.info("Stopping Risk Engine...")
        
        self._running = False
        self.kill_switch_manager.stop_monitoring()
        
        if self._signal_thread:
            self._signal_thread.join(timeout=5)
        
        logger.info("Risk Engine stopped")
    
    def _process_signals(self):
        """Process incoming trade signals from Redis stream"""
        if not self.redis:
            logger.error("Redis not connected, signal processing disabled")
            return
        
        logger.info(f"Listening for signals on {SIGNAL_STREAM}...")
        
        while self._running:
            try:
                # Read from stream
                messages = self.redis.xread(
                    {SIGNAL_STREAM: self._last_signal_id},
                    count=10,
                    block=1000  # 1 second timeout
                )
                
                if not messages:
                    continue
                
                for stream_name, stream_messages in messages:
                    for message_id, data in stream_messages:
                        self._last_signal_id = message_id
                        self._handle_signal(data)
                        
            except Exception as e:
                logger.error(f"Signal processing error: {e}")
                time.sleep(1)
    
    def _handle_signal(self, data: Dict):
        """Handle a single trade signal"""
        self.stats['signals_received'] += 1
        
        try:
            # Parse signal
            signal = TradeSignal(
                signal_id=data.get('signal_id', ''),
                strategy=data.get('strategy', ''),
                symbol=data.get('symbol', ''),
                direction=data.get('direction', ''),
                structure=data.get('structure', ''),
                legs=json.loads(data.get('legs', '[]')),
                quantity=int(data.get('quantity', 1)),
                max_risk=float(data.get('max_risk', 0)),
            )
            
            # Get features and prediction
            features = self._get_current_features()
            prediction = self._get_current_prediction()
            
            # Validate signal
            result = self.validate_signal(signal, features, prediction)
            
            # Publish result
            self._publish_validation_result(signal, result)
            
        except Exception as e:
            logger.error(f"Error handling signal: {e}")
    
    def _get_current_features(self) -> Dict:
        """Get current features from Redis"""
        if not self.redis:
            return {}
        
        try:
            features_json = self.redis.get('mft:features:current')
            return json.loads(features_json) if features_json else {}
        except:
            return {}
    
    def _get_current_prediction(self) -> Dict:
        """Get current prediction from Redis"""
        if not self.redis:
            return {}
        
        try:
            pred_json = self.redis.get('mft:prediction:current')
            return json.loads(pred_json) if pred_json else {}
        except:
            return {}
    
    # ========================================================================
    # VALIDATION
    # ========================================================================
    
    def validate_signal(self, signal: TradeSignal, features: Dict, 
                       prediction: Dict = None) -> RiskCheckResult:
        """
        Validate a trade signal through all risk checks.
        
        Args:
            signal: Trade signal to validate
            features: Current market features
            prediction: ML prediction (optional)
            
        Returns:
            RiskCheckResult with approval status
        """
        # First check kill switches
        if not self.kill_switch_manager.can_trade():
            active = self.kill_switch_manager.get_active_switches()
            return RiskCheckResult(
                approved=False,
                checks_failed=['KILL_SWITCH'],
                rejection_reasons=[f"Kill switch active: {[s.switch_type.value for s in active]}"],
                timestamp=datetime.now().isoformat()
            )
        
        if not self.kill_switch_manager.can_open_new_position():
            return RiskCheckResult(
                approved=False,
                checks_failed=['KILL_SWITCH_NEW_POSITION'],
                rejection_reasons=["Kill switch blocks new positions"],
                timestamp=datetime.now().isoformat()
            )
        
        # Run pre-trade validation
        result = self.pre_trade_checker.validate_signal(signal, features, prediction)
        
        # Update statistics
        if result.approved:
            self.stats['signals_approved'] += 1
            logger.info(f"Signal APPROVED: {signal.signal_id} ({signal.strategy})")
        else:
            self.stats['signals_rejected'] += 1
            logger.warning(f"Signal REJECTED: {signal.signal_id} - {result.rejection_reasons}")
            
            # Send Telegram alert for rejections
            self.telegram.send_trade_rejection_alert(
                signal.signal_id, signal.strategy, result.rejection_reasons
            )
        
        return result
    
    def _publish_validation_result(self, signal: TradeSignal, result: RiskCheckResult):
        """Publish validation result to Redis"""
        if not self.redis:
            return
        
        try:
            result_data = {
                'signal_id': signal.signal_id,
                'approved': str(result.approved),
                'checks_passed': ','.join(result.checks_passed),
                'checks_failed': ','.join(result.checks_failed),
                'rejection_reasons': '|'.join(result.rejection_reasons),
                'max_loss': str(result.max_loss),
                'estimated_margin': str(result.estimated_margin),
                'timestamp': result.timestamp,
            }
            
            self.redis.xadd('mft:risk:validations', result_data, maxlen=10000)
            
            # Also set the result for this specific signal
            self.redis.setex(
                f"mft:risk:result:{signal.signal_id}",
                300,  # 5 minute TTL
                json.dumps(result_data)
            )
        except Exception as e:
            logger.error(f"Failed to publish validation result: {e}")
    
    # ========================================================================
    # KILL SWITCH CALLBACKS
    # ========================================================================
    
    def _flatten_all_positions(self):
        """Flatten all open positions (callback from kill switch)"""
        logger.warning("FLATTENING ALL POSITIONS!")
        
        # In live trading, this would call the order execution service
        # For now, just log and clear local positions
        positions = list(self.position_monitor.positions.values())
        
        for pos in positions:
            logger.warning(f"Would flatten position: {pos.position_id}")
            # TODO: Call order execution service to close position
        
        # Send Telegram alert
        self.telegram.send_alert(
            f"Flattening all positions ({len(positions)} total)",
            "FLATTEN_ALL",
            "CRITICAL"
        )
    
    def _force_exit_positions(self):
        """Force exit all positions at EOD"""
        logger.warning("FORCE EXITING ALL POSITIONS (EOD)")
        self._flatten_all_positions()
    
    # ========================================================================
    # STATE QUERIES
    # ========================================================================
    
    def get_metrics(self) -> Dict:
        """Get current risk metrics"""
        metrics = self.position_monitor.get_risk_metrics()
        
        return {
            'portfolio': asdict(metrics),
            'kill_switches': self.kill_switch_manager.get_status(),
            'exposure': self.exposure_monitor.get_exposure_by_underlying(),
            'pnl': {
                'realized': self.position_monitor.realized_pnl,
                'unrealized': sum(p.unrealized_pnl for p in self.position_monitor.positions.values()),
                'total': self.position_monitor.get_total_pnl(),
            },
            'stats': self.stats,
            'timestamp': datetime.now().isoformat()
        }
    
    def get_positions(self) -> List[Dict]:
        """Get all monitored positions"""
        return [
            {
                'position_id': p.position_id,
                'symbol': p.symbol,
                'strategy': p.strategy,
                'structure': p.structure,
                'entry_spot': p.entry_spot,
                'current_spot': p.current_spot,
                'unrealized_pnl': p.unrealized_pnl,
                'margin_used': p.margin_used,
                'legs': len(p.legs)
            }
            for p in self.position_monitor.positions.values()
        ]


# ============================================================================
# FASTAPI APPLICATION
# ============================================================================

# Security
security = HTTPBasic()


def verify_admin(credentials: HTTPBasicCredentials = Depends(security)):
    """Verify admin credentials for sensitive endpoints"""
    if credentials.username != ADMIN_USERNAME or credentials.password != ADMIN_PASSWORD:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return credentials.username


# Global risk engine instance
risk_engine: Optional[RiskEngine] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan management"""
    global risk_engine
    
    # Startup
    risk_engine = RiskEngine()
    risk_engine.start()
    logger.info("Risk Engine API started")
    
    yield
    
    # Shutdown
    if risk_engine:
        risk_engine.stop()
    logger.info("Risk Engine API stopped")


app = FastAPI(
    title="MFT Risk Engine",
    description="Unified risk management service for MFT Trading System",
    version="1.0.0",
    lifespan=lifespan
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================================
# REQUEST/RESPONSE MODELS
# ============================================================================

class ValidateRequest(BaseModel):
    signal_id: str
    strategy: str
    symbol: str
    direction: str
    structure: str
    legs: List[Dict] = []
    quantity: int = 1
    max_risk: float = 0.0
    features: Dict = {}
    prediction: Dict = {}


class ValidateResponse(BaseModel):
    approved: bool
    checks_passed: List[str]
    checks_failed: List[str]
    rejection_reasons: List[str]
    estimated_margin: float
    max_loss: float
    check_duration_ms: float


class KillSwitchActivateRequest(BaseModel):
    reason: str = "Manual activation"


class KillSwitchResetRequest(BaseModel):
    switch_type: str
    force: bool = False


# ============================================================================
# API ENDPOINTS
# ============================================================================

@app.get("/health")
async def health():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "risk-engine",
        "can_trade": risk_engine.kill_switch_manager.can_trade() if risk_engine else False,
        "timestamp": datetime.now().isoformat()
    }


@app.post("/validate", response_model=ValidateResponse)
async def validate_trade(request: ValidateRequest):
    """
    Validate a trade signal.
    
    Returns approval status with details on checks passed/failed.
    """
    if not risk_engine:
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
    
    result = risk_engine.validate_signal(signal, request.features, request.prediction)
    
    return ValidateResponse(
        approved=result.approved,
        checks_passed=result.checks_passed,
        checks_failed=result.checks_failed,
        rejection_reasons=result.rejection_reasons,
        estimated_margin=result.estimated_margin,
        max_loss=result.max_loss,
        check_duration_ms=result.check_duration_ms
    )


@app.get("/metrics")
async def get_metrics():
    """Get current risk metrics"""
    if not risk_engine:
        raise HTTPException(status_code=503, detail="Risk engine not initialized")
    
    return risk_engine.get_metrics()


@app.get("/positions")
async def get_positions():
    """Get all monitored positions"""
    if not risk_engine:
        raise HTTPException(status_code=503, detail="Risk engine not initialized")
    
    return {"positions": risk_engine.get_positions()}


@app.post("/killswitch/activate")
async def activate_kill_switch(request: KillSwitchActivateRequest,
                               username: str = Depends(verify_admin)):
    """
    Manually activate emergency kill switch.
    
    Requires admin authentication.
    """
    if not risk_engine:
        raise HTTPException(status_code=503, detail="Risk engine not initialized")
    
    risk_engine.kill_switch_manager.trigger_emergency_stop(request.reason)
    
    # Send Telegram alert
    risk_engine.telegram.send_kill_switch_alert(
        "EMERGENCY_STOP",
        f"Manual activation by {username}: {request.reason}",
        "CRITICAL"
    )
    
    return {
        "status": "activated",
        "switch": "EMERGENCY_STOP",
        "reason": request.reason,
        "activated_by": username
    }


@app.post("/killswitch/reset")
async def reset_kill_switch(request: KillSwitchResetRequest,
                            username: str = Depends(verify_admin)):
    """
    Reset a triggered kill switch.
    
    Requires admin authentication.
    Some switches require force=True.
    """
    if not risk_engine:
        raise HTTPException(status_code=503, detail="Risk engine not initialized")
    
    try:
        switch_type = KillSwitchType[request.switch_type]
    except KeyError:
        raise HTTPException(status_code=400, detail=f"Invalid switch type: {request.switch_type}")
    
    success = risk_engine.kill_switch_manager.reset_switch(switch_type, request.force)
    
    if success:
        logger.info(f"Kill switch {request.switch_type} reset by {username}")
    
    return {
        "status": "reset" if success else "failed",
        "switch": request.switch_type,
        "reset_by": username
    }


@app.get("/killswitch/status")
async def get_kill_switch_status():
    """Get current kill switch states"""
    if not risk_engine:
        raise HTTPException(status_code=503, detail="Risk engine not initialized")
    
    return risk_engine.kill_switch_manager.get_status()


@app.get("/killswitch/events")
async def get_kill_switch_events(limit: int = 100):
    """Get kill switch event history"""
    if not risk_engine:
        raise HTTPException(status_code=503, detail="Risk engine not initialized")
    
    return {"events": risk_engine.kill_switch_manager.get_event_log(limit)}


@app.get("/greeks")
async def get_portfolio_greeks():
    """Get aggregate portfolio Greeks"""
    if not risk_engine:
        raise HTTPException(status_code=503, detail="Risk engine not initialized")
    
    greeks = risk_engine.position_monitor.get_portfolio_greeks()
    limits_breaches = risk_engine.position_monitor.check_greek_limits()
    
    return {
        "greeks": asdict(greeks),
        "breaches": limits_breaches,
        "breach_count": len(limits_breaches)
    }


@app.get("/exposure")
async def get_exposure():
    """Get exposure breakdown"""
    if not risk_engine:
        raise HTTPException(status_code=503, detail="Risk engine not initialized")
    
    exposure = risk_engine.exposure_monitor.get_exposure_by_underlying()
    breaches = risk_engine.exposure_monitor.check_exposure_limits()
    
    return {
        "exposure": exposure,
        "breaches": breaches
    }


@app.get("/pnl")
async def get_pnl():
    """Get P&L summary"""
    if not risk_engine:
        raise HTTPException(status_code=503, detail="Risk engine not initialized")
    
    return {
        "realized": risk_engine.position_monitor.realized_pnl,
        "unrealized": sum(p.unrealized_pnl for p in risk_engine.position_monitor.positions.values()),
        "total": risk_engine.position_monitor.get_total_pnl(),
        "statistics": risk_engine.pnl_tracker.get_statistics()
    }


@app.get("/stats")
async def get_stats():
    """Get engine statistics"""
    if not risk_engine:
        raise HTTPException(status_code=503, detail="Risk engine not initialized")
    
    return risk_engine.stats


# ============================================================================
# MAIN
# ============================================================================

if __name__ == "__main__":
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=PORT,
        log_level="info"
    )

