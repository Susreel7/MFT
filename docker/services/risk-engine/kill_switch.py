"""
MFT Trading System - Kill Switch Manager
==========================================

Critical safety system that monitors trading activity and automatically
triggers protective actions when risk thresholds are breached.

Kill Switch Types:
- DAILY_LOSS_LIMIT: Flatten all + disable trading
- CONSECUTIVE_LOSS: Pause + reduce size
- API_HEALTH: No new trades
- IV_SPIKE: No new trades + review positions
- END_OF_DAY: Force exit all positions
- EMERGENCY_STOP: Manual trigger

Author: MFT System
"""

import os
import sys
import json
import time
import yaml
import redis
import asyncio
import logging
from datetime import datetime, date, timedelta
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Callable
from enum import Enum
from threading import Lock, Thread

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ============================================================================
# ENUMS AND DATA CLASSES
# ============================================================================

class KillSwitchType(Enum):
    """Types of kill switches"""
    DAILY_LOSS_LIMIT = "DAILY_LOSS_LIMIT"
    CONSECUTIVE_LOSS = "CONSECUTIVE_LOSS"
    API_HEALTH = "API_HEALTH"
    IV_SPIKE = "IV_SPIKE"
    END_OF_DAY = "END_OF_DAY"
    EMERGENCY_STOP = "EMERGENCY_STOP"


class KillSwitchState(Enum):
    """State of a kill switch"""
    INACTIVE = "INACTIVE"
    TRIGGERED = "TRIGGERED"
    RECOVERING = "RECOVERING"
    DISABLED = "DISABLED"


class AlertPriority(Enum):
    """Alert priority levels"""
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


@dataclass
class KillSwitchStatus:
    """Status of a single kill switch"""
    switch_type: KillSwitchType
    state: KillSwitchState
    triggered_at: Optional[datetime] = None
    trigger_reason: str = ""
    recovery_at: Optional[datetime] = None
    trigger_count: int = 0
    last_check: Optional[datetime] = None


@dataclass
class KillSwitchAction:
    """Action to take when kill switch triggers"""
    action_type: str  # flatten_all, no_new_trades, reduce_size, pause, force_exit
    parameters: Dict = field(default_factory=dict)
    executed: bool = False
    executed_at: Optional[datetime] = None


@dataclass
class KillSwitchEvent:
    """Event log for kill switch activation"""
    event_id: str
    switch_type: KillSwitchType
    event_type: str  # TRIGGERED, RECOVERED, MANUAL_RESET
    reason: str
    actions_taken: List[str]
    timestamp: datetime
    alert_priority: AlertPriority


# ============================================================================
# KILL SWITCH MANAGER
# ============================================================================

class KillSwitchManager:
    """
    Manages all kill switches for the trading system.
    
    Responsibilities:
    - Monitor trigger conditions
    - Execute protective actions
    - Manage state transitions
    - Handle recovery procedures
    - Log all activations
    """
    
    def __init__(
        self,
        risk_config_path: str = None,
        trading_config_path: str = None,
        redis_host: str = 'localhost',
        redis_port: int = 6379,
        on_flatten_all: Callable = None,
        on_force_exit: Callable = None
    ):
        """
        Initialize kill switch manager.
        
        Args:
            risk_config_path: Path to risk_config.yaml
            trading_config_path: Path to trading_config.yaml
            redis_host: Redis host
            redis_port: Redis port
            on_flatten_all: Callback to flatten all positions
            on_force_exit: Callback to force exit positions
        """
        self.risk_config = self._load_config(risk_config_path, 'risk_config.yaml')
        self.trading_config = self._load_config(trading_config_path, 'trading_config.yaml')
        
        # Redis connection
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
        
        # Callbacks for actions
        self.on_flatten_all = on_flatten_all
        self.on_force_exit = on_force_exit
        
        # Kill switch states
        self._lock = Lock()
        self.switches: Dict[KillSwitchType, KillSwitchStatus] = {}
        self._initialize_switches()
        
        # Configuration from risk_config.yaml
        self.kill_switch_config = self.risk_config.get('kill_switches', {})
        self.capital = self.trading_config.get('capital', {}).get('total_capital', 200000)
        
        # Trading state
        self.daily_pnl = 0.0
        self.consecutive_losses = 0
        self.last_trade_result: Optional[bool] = None  # True = win, False = loss
        self.api_latency_ms = 0.0
        self.api_connected = True
        self.current_iv = 0.0
        self.iv_5min_ago = 0.0
        self.position_size_multiplier = 1.0
        self.trading_enabled = True
        self.trading_paused_until: Optional[datetime] = None
        
        # Event log
        self.event_log: List[KillSwitchEvent] = []
        
        # Monitoring thread
        self._monitoring = False
        self._monitor_thread: Optional[Thread] = None
    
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
    
    def _initialize_switches(self):
        """Initialize all kill switch statuses"""
        for switch_type in KillSwitchType:
            self.switches[switch_type] = KillSwitchStatus(
                switch_type=switch_type,
                state=KillSwitchState.INACTIVE
            )
    
    # ========================================================================
    # STATE QUERIES
    # ========================================================================
    
    def can_trade(self) -> bool:
        """Check if trading is currently allowed"""
        if not self.trading_enabled:
            return False
        
        if self.trading_paused_until and datetime.now() < self.trading_paused_until:
            return False
        
        # Check critical kill switches
        critical_switches = [
            KillSwitchType.DAILY_LOSS_LIMIT,
            KillSwitchType.END_OF_DAY,
            KillSwitchType.EMERGENCY_STOP
        ]
        
        for switch_type in critical_switches:
            if self.switches[switch_type].state == KillSwitchState.TRIGGERED:
                return False
        
        return True
    
    def can_open_new_position(self) -> bool:
        """Check if new positions can be opened"""
        if not self.can_trade():
            return False
        
        # Check switches that block new positions
        blocking_switches = [
            KillSwitchType.API_HEALTH,
            KillSwitchType.IV_SPIKE,
            KillSwitchType.CONSECUTIVE_LOSS
        ]
        
        for switch_type in blocking_switches:
            if self.switches[switch_type].state == KillSwitchState.TRIGGERED:
                return False
        
        return True
    
    def get_position_size_multiplier(self) -> float:
        """Get current position size multiplier"""
        return self.position_size_multiplier
    
    def get_active_switches(self) -> List[KillSwitchStatus]:
        """Get all currently active kill switches"""
        return [s for s in self.switches.values() 
                if s.state == KillSwitchState.TRIGGERED]
    
    # ========================================================================
    # TRIGGER CONDITIONS
    # ========================================================================
    
    def check_daily_loss_limit(self) -> bool:
        """
        Check if daily loss limit is breached.
        
        Trigger: daily_loss > 1.5% of capital
        Action: Flatten all positions, disable trading for day
        """
        config = self.kill_switch_config.get('daily_loss_limit', {})
        if not config.get('enabled', True):
            return False
        
        threshold_pct = config.get('threshold', 0.015)
        threshold_amount = self.capital * threshold_pct
        
        if self.daily_pnl < -threshold_amount:
            self._trigger_switch(
                KillSwitchType.DAILY_LOSS_LIMIT,
                f"Daily loss {self.daily_pnl:.0f} exceeds {threshold_amount:.0f} ({threshold_pct:.1%})",
                AlertPriority.HIGH,
                actions=['flatten_and_disable']
            )
            return True
        
        return False
    
    def check_consecutive_loss(self) -> bool:
        """
        Check if consecutive loss limit is breached.
        
        Trigger: 3 or more consecutive losses
        Action: Pause trading for 30 minutes, reduce position size by 50%
        """
        config = self.kill_switch_config.get('consecutive_loss', {})
        if not config.get('enabled', True):
            return False
        
        threshold = config.get('threshold', 3)
        
        if self.consecutive_losses >= threshold:
            pause_minutes = config.get('pause_duration_minutes', 30)
            size_reduction = config.get('size_reduction_factor', 0.5)
            
            self._trigger_switch(
                KillSwitchType.CONSECUTIVE_LOSS,
                f"{self.consecutive_losses} consecutive losses",
                AlertPriority.MEDIUM,
                actions=['pause_and_reduce'],
                parameters={
                    'pause_minutes': pause_minutes,
                    'size_reduction': size_reduction
                }
            )
            return True
        
        return False
    
    def check_api_health(self) -> bool:
        """
        Check API health.
        
        Trigger: API latency > 500ms OR disconnected
        Action: No new trades, monitor existing only
        """
        config = self.kill_switch_config.get('api_health', {})
        if not config.get('enabled', True):
            return False
        
        latency_threshold = config.get('latency_threshold_ms', 500)
        
        if not self.api_connected:
            self._trigger_switch(
                KillSwitchType.API_HEALTH,
                "API disconnected",
                AlertPriority.HIGH,
                actions=['no_new_trades']
            )
            return True
        
        if self.api_latency_ms > latency_threshold:
            self._trigger_switch(
                KillSwitchType.API_HEALTH,
                f"API latency {self.api_latency_ms:.0f}ms > {latency_threshold}ms",
                AlertPriority.HIGH,
                actions=['no_new_trades']
            )
            return True
        
        return False
    
    def check_iv_spike(self) -> bool:
        """
        Check for IV spike.
        
        Trigger: IV change > 20% in 5 minutes
        Action: No new trades, review existing positions
        """
        config = self.kill_switch_config.get('iv_spike', {})
        if not config.get('enabled', True):
            return False
        
        threshold_pct = config.get('threshold_percent', 0.20)
        
        if self.iv_5min_ago > 0:
            iv_change = (self.current_iv - self.iv_5min_ago) / self.iv_5min_ago
            
            if abs(iv_change) > threshold_pct:
                self._trigger_switch(
                    KillSwitchType.IV_SPIKE,
                    f"IV changed {iv_change:.1%} in 5 minutes",
                    AlertPriority.MEDIUM,
                    actions=['no_new_trades']
                )
                return True
        
        return False
    
    def check_end_of_day(self) -> bool:
        """
        Check for end of day.
        
        Trigger: Time = 15:15 (or configured time)
        Action: Force exit all positions
        """
        config = self.kill_switch_config.get('end_of_day', {})
        if not config.get('enabled', True):
            return False
        
        trigger_time_str = config.get('trigger_time', '15:15')
        trigger_hour, trigger_minute = map(int, trigger_time_str.split(':'))
        
        now = datetime.now()
        
        if now.hour > trigger_hour or (now.hour == trigger_hour and now.minute >= trigger_minute):
            # Only trigger once per day
            switch = self.switches[KillSwitchType.END_OF_DAY]
            if switch.triggered_at is None or switch.triggered_at.date() < now.date():
                self._trigger_switch(
                    KillSwitchType.END_OF_DAY,
                    f"End of day ({trigger_time_str})",
                    AlertPriority.HIGH,
                    actions=['force_exit_all']
                )
                return True
        
        return False
    
    def trigger_emergency_stop(self, reason: str = "Manual trigger"):
        """
        Manually trigger emergency stop.
        
        Action: Flatten all positions immediately, disable trading
        """
        self._trigger_switch(
            KillSwitchType.EMERGENCY_STOP,
            reason,
            AlertPriority.CRITICAL,
            actions=['flatten_and_disable']
        )
    
    # ========================================================================
    # TRIGGER EXECUTION
    # ========================================================================
    
    def _trigger_switch(
        self,
        switch_type: KillSwitchType,
        reason: str,
        priority: AlertPriority,
        actions: List[str],
        parameters: Dict = None
    ):
        """Trigger a kill switch and execute actions"""
        with self._lock:
            switch = self.switches[switch_type]
            
            # Already triggered?
            if switch.state == KillSwitchState.TRIGGERED:
                return
            
            # Update state
            switch.state = KillSwitchState.TRIGGERED
            switch.triggered_at = datetime.now()
            switch.trigger_reason = reason
            switch.trigger_count += 1
            switch.last_check = datetime.now()
            
            logger.warning(f"KILL SWITCH TRIGGERED: {switch_type.value} - {reason}")
            
            # Execute actions
            executed_actions = []
            for action in actions:
                self._execute_action(action, parameters or {})
                executed_actions.append(action)
            
            # Log event
            event = KillSwitchEvent(
                event_id=f"{switch_type.value}_{int(time.time()*1000)}",
                switch_type=switch_type,
                event_type="TRIGGERED",
                reason=reason,
                actions_taken=executed_actions,
                timestamp=datetime.now(),
                alert_priority=priority
            )
            self.event_log.append(event)
            
            # Publish to Redis
            self._publish_event(event)
            
            # Send alert
            self._send_alert(switch_type, reason, priority)
    
    def _execute_action(self, action: str, parameters: Dict):
        """Execute a kill switch action"""
        logger.info(f"Executing kill switch action: {action}")
        
        if action == 'flatten_and_disable':
            self.trading_enabled = False
            if self.on_flatten_all:
                try:
                    self.on_flatten_all()
                except Exception as e:
                    logger.error(f"Failed to flatten positions: {e}")
        
        elif action == 'no_new_trades':
            # Handled by can_open_new_position() check
            pass
        
        elif action == 'pause_and_reduce':
            pause_minutes = parameters.get('pause_minutes', 30)
            size_reduction = parameters.get('size_reduction', 0.5)
            
            self.trading_paused_until = datetime.now() + timedelta(minutes=pause_minutes)
            self.position_size_multiplier = size_reduction
            logger.info(f"Trading paused until {self.trading_paused_until}, size reduced to {size_reduction:.0%}")
        
        elif action == 'force_exit_all':
            if self.on_force_exit:
                try:
                    self.on_force_exit()
                except Exception as e:
                    logger.error(f"Failed to force exit: {e}")
            self.trading_enabled = False
    
    def _publish_event(self, event: KillSwitchEvent):
        """Publish kill switch event to Redis"""
        if not self.redis:
            return
        
        try:
            event_data = {
                'event_id': event.event_id,
                'switch_type': event.switch_type.value,
                'event_type': event.event_type,
                'reason': event.reason,
                'actions_taken': ','.join(event.actions_taken),
                'timestamp': event.timestamp.isoformat(),
                'alert_priority': event.alert_priority.value,
            }
            
            self.redis.xadd('mft:killswitch:events', event_data, maxlen=1000)
            self.redis.hset('mft:killswitch:status', 
                          event.switch_type.value, 
                          json.dumps({
                              'state': 'TRIGGERED',
                              'reason': event.reason,
                              'timestamp': event.timestamp.isoformat()
                          }))
        except Exception as e:
            logger.error(f"Failed to publish event to Redis: {e}")
    
    def _send_alert(self, switch_type: KillSwitchType, reason: str, priority: AlertPriority):
        """Send alert notification"""
        alert_config = self.risk_config.get('alerting', {})
        
        # Log alert
        if alert_config.get('logging', {}).get('enabled', True):
            logger.warning(f"[ALERT:{priority.value}] {switch_type.value}: {reason}")
        
        # Telegram alert (if configured)
        if alert_config.get('telegram', {}).get('enabled', False):
            telegram_levels = alert_config.get('telegram', {}).get('alert_levels', ['HIGH', 'CRITICAL'])
            if priority.value in telegram_levels:
                # Would send Telegram message here
                logger.info(f"Would send Telegram alert: {switch_type.value} - {reason}")
    
    # ========================================================================
    # RECOVERY PROCEDURES
    # ========================================================================
    
    def reset_switch(self, switch_type: KillSwitchType, force: bool = False) -> bool:
        """
        Reset a triggered kill switch.
        
        Args:
            switch_type: Type of switch to reset
            force: Force reset even if conditions not met
            
        Returns:
            True if reset successful
        """
        with self._lock:
            switch = self.switches[switch_type]
            
            if switch.state != KillSwitchState.TRIGGERED:
                return True  # Already inactive
            
            # Check if recovery is allowed
            if not force and not self._can_recover(switch_type):
                logger.warning(f"Cannot reset {switch_type.value} - recovery conditions not met")
                return False
            
            # Reset state
            switch.state = KillSwitchState.INACTIVE
            switch.recovery_at = datetime.now()
            
            logger.info(f"KILL SWITCH RESET: {switch_type.value}")
            
            # Log event
            event = KillSwitchEvent(
                event_id=f"{switch_type.value}_reset_{int(time.time()*1000)}",
                switch_type=switch_type,
                event_type="RECOVERED" if not force else "MANUAL_RESET",
                reason="Recovery conditions met" if not force else "Manual reset",
                actions_taken=['reset'],
                timestamp=datetime.now(),
                alert_priority=AlertPriority.LOW
            )
            self.event_log.append(event)
            self._publish_event(event)
            
            # Apply recovery procedures
            self._apply_recovery(switch_type)
            
            return True
    
    def _can_recover(self, switch_type: KillSwitchType) -> bool:
        """Check if recovery conditions are met"""
        recovery_config = self.risk_config.get('recovery_procedures', {})
        
        if switch_type == KillSwitchType.DAILY_LOSS_LIMIT:
            # Can only recover next trading day
            config = recovery_config.get('daily_loss_recovery', {})
            if config.get('wait_period') == 'next_trading_day':
                switch = self.switches[switch_type]
                if switch.triggered_at and switch.triggered_at.date() >= datetime.now().date():
                    return False
            return True
        
        elif switch_type == KillSwitchType.CONSECUTIVE_LOSS:
            # Wait period elapsed?
            if self.trading_paused_until and datetime.now() < self.trading_paused_until:
                return False
            return True
        
        elif switch_type == KillSwitchType.API_HEALTH:
            # API must be healthy
            return self.api_connected and self.api_latency_ms < 500
        
        elif switch_type == KillSwitchType.IV_SPIKE:
            # IV must be stable
            if self.iv_5min_ago > 0:
                iv_change = abs(self.current_iv - self.iv_5min_ago) / self.iv_5min_ago
                return iv_change < 0.10  # < 10% change
            return True
        
        elif switch_type == KillSwitchType.END_OF_DAY:
            # Next trading day
            switch = self.switches[switch_type]
            if switch.triggered_at and switch.triggered_at.date() >= datetime.now().date():
                return False
            return True
        
        elif switch_type == KillSwitchType.EMERGENCY_STOP:
            # Manual reset only
            return False
        
        return True
    
    def _apply_recovery(self, switch_type: KillSwitchType):
        """Apply recovery procedures"""
        recovery_config = self.risk_config.get('recovery_procedures', {})
        
        if switch_type == KillSwitchType.DAILY_LOSS_LIMIT:
            config = recovery_config.get('daily_loss_recovery', {})
            self.trading_enabled = True
            self.position_size_multiplier = config.get('size_on_return', 0.5)
            logger.info(f"Recovered from daily loss - size at {self.position_size_multiplier:.0%}")
        
        elif switch_type == KillSwitchType.CONSECUTIVE_LOSS:
            config = recovery_config.get('consecutive_loss_recovery', {})
            self.trading_paused_until = None
            self.position_size_multiplier = config.get('size_on_return', 0.5)
            self.consecutive_losses = 0
            logger.info(f"Recovered from consecutive loss - size at {self.position_size_multiplier:.0%}")
        
        elif switch_type == KillSwitchType.END_OF_DAY:
            # New trading day
            self.trading_enabled = True
            self.daily_pnl = 0.0
            self.consecutive_losses = 0
            self.position_size_multiplier = 1.0
            logger.info("New trading day - all limits reset")
    
    # ========================================================================
    # UPDATE METHODS
    # ========================================================================
    
    def update_pnl(self, pnl: float):
        """Update daily P&L"""
        self.daily_pnl = pnl
        self.check_daily_loss_limit()
    
    def record_trade_result(self, is_win: bool):
        """Record trade result for consecutive loss tracking"""
        if is_win:
            self.consecutive_losses = 0
            # Check if we can increase size back
            if self.position_size_multiplier < 1.0:
                recovery_config = self.risk_config.get('recovery_procedures', {})
                wins_needed = recovery_config.get('daily_loss_recovery', {}).get('full_size_after_wins', 2)
                # Simplified: increase by 25% per win
                self.position_size_multiplier = min(1.0, self.position_size_multiplier + 0.25)
        else:
            self.consecutive_losses += 1
            self.check_consecutive_loss()
        
        self.last_trade_result = is_win
    
    def update_api_health(self, connected: bool, latency_ms: float = 0.0):
        """Update API health status"""
        self.api_connected = connected
        self.api_latency_ms = latency_ms
        
        if self.check_api_health():
            pass  # Already triggered
        elif self.switches[KillSwitchType.API_HEALTH].state == KillSwitchState.TRIGGERED:
            # Check if we can recover
            if self._can_recover(KillSwitchType.API_HEALTH):
                self.reset_switch(KillSwitchType.API_HEALTH)
    
    def update_iv(self, current_iv: float):
        """Update IV values for spike detection"""
        # Shift values
        self.iv_5min_ago = self.current_iv
        self.current_iv = current_iv
        
        if self.check_iv_spike():
            pass  # Already triggered
        elif self.switches[KillSwitchType.IV_SPIKE].state == KillSwitchState.TRIGGERED:
            # Check if we can recover
            if self._can_recover(KillSwitchType.IV_SPIKE):
                self.reset_switch(KillSwitchType.IV_SPIKE)
    
    # ========================================================================
    # MONITORING
    # ========================================================================
    
    def start_monitoring(self):
        """Start background monitoring thread"""
        if self._monitoring:
            return
        
        self._monitoring = True
        self._monitor_thread = Thread(target=self._monitor_loop, daemon=True)
        self._monitor_thread.start()
        logger.info("Kill switch monitoring started")
    
    def stop_monitoring(self):
        """Stop background monitoring"""
        self._monitoring = False
        if self._monitor_thread:
            self._monitor_thread.join(timeout=5)
    
    def _monitor_loop(self):
        """Background monitoring loop"""
        while self._monitoring:
            try:
                # Check end of day
                self.check_end_of_day()
                
                # Check for auto-recovery
                for switch_type in KillSwitchType:
                    switch = self.switches[switch_type]
                    if switch.state == KillSwitchState.TRIGGERED:
                        if self._can_recover(switch_type):
                            self.reset_switch(switch_type)
                
                # Publish current status
                self._publish_status()
                
            except Exception as e:
                logger.error(f"Monitor loop error: {e}")
            
            time.sleep(1)  # Check every second
    
    def _publish_status(self):
        """Publish current kill switch status to Redis"""
        if not self.redis:
            return
        
        try:
            status = {
                'trading_enabled': str(self.trading_enabled),
                'can_trade': str(self.can_trade()),
                'can_open_new': str(self.can_open_new_position()),
                'position_size_multiplier': f"{self.position_size_multiplier:.2f}",
                'daily_pnl': f"{self.daily_pnl:.2f}",
                'consecutive_losses': str(self.consecutive_losses),
                'active_switches': ','.join([s.switch_type.value for s in self.get_active_switches()]),
                'timestamp': datetime.now().isoformat(),
            }
            
            self.redis.hset('mft:killswitch:current', mapping=status)
        except Exception as e:
            logger.error(f"Failed to publish status: {e}")
    
    def get_status(self) -> Dict:
        """Get current kill switch status"""
        return {
            'trading_enabled': self.trading_enabled,
            'can_trade': self.can_trade(),
            'can_open_new_position': self.can_open_new_position(),
            'position_size_multiplier': self.position_size_multiplier,
            'daily_pnl': self.daily_pnl,
            'consecutive_losses': self.consecutive_losses,
            'api_connected': self.api_connected,
            'api_latency_ms': self.api_latency_ms,
            'switches': {
                k.value: {
                    'state': v.state.value,
                    'triggered_at': v.triggered_at.isoformat() if v.triggered_at else None,
                    'trigger_reason': v.trigger_reason,
                    'trigger_count': v.trigger_count
                }
                for k, v in self.switches.items()
            },
            'trading_paused_until': self.trading_paused_until.isoformat() if self.trading_paused_until else None,
        }
    
    def get_event_log(self, limit: int = 100) -> List[Dict]:
        """Get recent kill switch events"""
        events = self.event_log[-limit:]
        return [
            {
                'event_id': e.event_id,
                'switch_type': e.switch_type.value,
                'event_type': e.event_type,
                'reason': e.reason,
                'actions_taken': e.actions_taken,
                'timestamp': e.timestamp.isoformat(),
                'alert_priority': e.alert_priority.value,
            }
            for e in events
        ]


# ============================================================================
# FASTAPI SERVICE
# ============================================================================

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import uvicorn

app = FastAPI(
    title="MFT Kill Switch Manager",
    description="Kill switch management service",
    version="1.0.0"
)

# Global instance
kill_switch_manager: Optional[KillSwitchManager] = None


class TriggerRequest(BaseModel):
    reason: str = "Manual trigger"


class ResetRequest(BaseModel):
    switch_type: str
    force: bool = False


class PnLUpdate(BaseModel):
    pnl: float


class TradeResult(BaseModel):
    is_win: bool


class ApiHealthUpdate(BaseModel):
    connected: bool
    latency_ms: float = 0.0


class IVUpdate(BaseModel):
    iv: float


@app.on_event("startup")
async def startup():
    global kill_switch_manager
    redis_host = os.getenv('REDIS_HOST', 'localhost')
    redis_port = int(os.getenv('REDIS_PORT', 6379))
    
    kill_switch_manager = KillSwitchManager(
        redis_host=redis_host,
        redis_port=redis_port
    )
    kill_switch_manager.start_monitoring()
    logger.info("Kill Switch Manager started")


@app.on_event("shutdown")
async def shutdown():
    if kill_switch_manager:
        kill_switch_manager.stop_monitoring()


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "kill-switch-manager",
        "can_trade": kill_switch_manager.can_trade() if kill_switch_manager else False,
    }


@app.get("/status")
async def get_status():
    """Get current kill switch status"""
    if not kill_switch_manager:
        raise HTTPException(status_code=503, detail="Manager not initialized")
    return kill_switch_manager.get_status()


@app.post("/emergency-stop")
async def emergency_stop(request: TriggerRequest):
    """Trigger emergency stop"""
    if not kill_switch_manager:
        raise HTTPException(status_code=503, detail="Manager not initialized")
    
    kill_switch_manager.trigger_emergency_stop(request.reason)
    return {"status": "triggered", "switch": "EMERGENCY_STOP"}


@app.post("/reset")
async def reset_switch(request: ResetRequest):
    """Reset a triggered kill switch"""
    if not kill_switch_manager:
        raise HTTPException(status_code=503, detail="Manager not initialized")
    
    try:
        switch_type = KillSwitchType[request.switch_type]
    except KeyError:
        raise HTTPException(status_code=400, detail=f"Invalid switch type: {request.switch_type}")
    
    success = kill_switch_manager.reset_switch(switch_type, request.force)
    return {"status": "reset" if success else "failed", "switch": request.switch_type}


@app.get("/events")
async def get_events(limit: int = 100):
    """Get kill switch event log"""
    if not kill_switch_manager:
        raise HTTPException(status_code=503, detail="Manager not initialized")
    return {"events": kill_switch_manager.get_event_log(limit)}


@app.post("/update/pnl")
async def update_pnl(request: PnLUpdate):
    """Update daily P&L"""
    if kill_switch_manager:
        kill_switch_manager.update_pnl(request.pnl)
    return {"status": "updated", "pnl": request.pnl}


@app.post("/update/trade-result")
async def update_trade_result(request: TradeResult):
    """Record trade result"""
    if kill_switch_manager:
        kill_switch_manager.record_trade_result(request.is_win)
    return {"status": "recorded", "is_win": request.is_win}


@app.post("/update/api-health")
async def update_api_health(request: ApiHealthUpdate):
    """Update API health status"""
    if kill_switch_manager:
        kill_switch_manager.update_api_health(request.connected, request.latency_ms)
    return {"status": "updated"}


@app.post("/update/iv")
async def update_iv(request: IVUpdate):
    """Update IV for spike detection"""
    if kill_switch_manager:
        kill_switch_manager.update_iv(request.iv)
    return {"status": "updated", "iv": request.iv}


@app.get("/can-trade")
async def can_trade():
    """Check if trading is allowed"""
    if not kill_switch_manager:
        return {"can_trade": False, "reason": "Manager not initialized"}
    
    return {
        "can_trade": kill_switch_manager.can_trade(),
        "can_open_new": kill_switch_manager.can_open_new_position(),
        "size_multiplier": kill_switch_manager.get_position_size_multiplier(),
        "active_switches": [s.switch_type.value for s in kill_switch_manager.get_active_switches()]
    }


if __name__ == "__main__":
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=int(os.getenv('KILLSWITCH_PORT', 8013)),
        log_level="info"
    )

