"""
MFT Trading System - Kill Switch Tests
=======================================

Tests for KillSwitchManager and all trigger conditions.
"""

import pytest
from datetime import datetime, date, timedelta
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Callable
from enum import Enum
from threading import Lock


# ============================================================================
# INLINE IMPLEMENTATION
# ============================================================================

class KillSwitchType(Enum):
    DAILY_LOSS_LIMIT = "DAILY_LOSS_LIMIT"
    CONSECUTIVE_LOSS = "CONSECUTIVE_LOSS"
    API_HEALTH = "API_HEALTH"
    IV_SPIKE = "IV_SPIKE"
    END_OF_DAY = "END_OF_DAY"
    EMERGENCY_STOP = "EMERGENCY_STOP"


class KillSwitchState(Enum):
    INACTIVE = "INACTIVE"
    TRIGGERED = "TRIGGERED"
    RECOVERING = "RECOVERING"
    DISABLED = "DISABLED"


class AlertPriority(Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


@dataclass
class KillSwitchStatus:
    switch_type: KillSwitchType
    state: KillSwitchState
    triggered_at: Optional[datetime] = None
    trigger_reason: str = ""
    recovery_at: Optional[datetime] = None
    trigger_count: int = 0
    last_check: Optional[datetime] = None


@dataclass
class KillSwitchEvent:
    event_id: str
    switch_type: KillSwitchType
    event_type: str
    reason: str
    actions_taken: List[str]
    timestamp: datetime
    alert_priority: AlertPriority


class KillSwitchManager:
    """Simplified kill switch manager for testing"""
    
    def __init__(self, config: Dict = None):
        self.config = config or {}
        self.capital = config.get('capital', 200000)
        self.kill_switch_config = config.get('kill_switches', {})
        
        self._lock = Lock()
        self.switches: Dict[KillSwitchType, KillSwitchStatus] = {}
        self._initialize_switches()
        
        # Trading state
        self.daily_pnl = 0.0
        self.consecutive_losses = 0
        self.api_latency_ms = 0.0
        self.api_connected = True
        self.current_iv = 0.0
        self.iv_5min_ago = 0.0
        self.position_size_multiplier = 1.0
        self.trading_enabled = True
        self.trading_paused_until: Optional[datetime] = None
        
        # Callbacks
        self.flatten_called = False
        self.force_exit_called = False
        
        self.event_log: List[KillSwitchEvent] = []
    
    def _initialize_switches(self):
        for switch_type in KillSwitchType:
            self.switches[switch_type] = KillSwitchStatus(
                switch_type=switch_type,
                state=KillSwitchState.INACTIVE
            )
    
    def can_trade(self) -> bool:
        if not self.trading_enabled:
            return False
        if self.trading_paused_until and datetime.now() < self.trading_paused_until:
            return False
        critical = [KillSwitchType.DAILY_LOSS_LIMIT, KillSwitchType.END_OF_DAY, KillSwitchType.EMERGENCY_STOP]
        for st in critical:
            if self.switches[st].state == KillSwitchState.TRIGGERED:
                return False
        return True
    
    def can_open_new_position(self) -> bool:
        if not self.can_trade():
            return False
        blocking = [KillSwitchType.API_HEALTH, KillSwitchType.IV_SPIKE, KillSwitchType.CONSECUTIVE_LOSS]
        for st in blocking:
            if self.switches[st].state == KillSwitchState.TRIGGERED:
                return False
        return True
    
    def get_position_size_multiplier(self) -> float:
        return self.position_size_multiplier
    
    def get_active_switches(self) -> List[KillSwitchStatus]:
        return [s for s in self.switches.values() if s.state == KillSwitchState.TRIGGERED]
    
    def check_daily_loss_limit(self) -> bool:
        config = self.kill_switch_config.get('daily_loss_limit', {})
        if not config.get('enabled', True):
            return False
        threshold = config.get('threshold', 0.015) * self.capital
        if self.daily_pnl < -threshold:
            self._trigger_switch(KillSwitchType.DAILY_LOSS_LIMIT, f"Daily loss exceeds {threshold:.0f}", AlertPriority.HIGH, ['flatten_and_disable'])
            return True
        return False
    
    def check_consecutive_loss(self) -> bool:
        config = self.kill_switch_config.get('consecutive_loss', {})
        if not config.get('enabled', True):
            return False
        threshold = config.get('threshold', 3)
        if self.consecutive_losses >= threshold:
            pause = config.get('pause_duration_minutes', 30)
            reduction = config.get('size_reduction_factor', 0.5)
            self._trigger_switch(KillSwitchType.CONSECUTIVE_LOSS, f"{self.consecutive_losses} consecutive losses", AlertPriority.MEDIUM, ['pause_and_reduce'], {'pause_minutes': pause, 'size_reduction': reduction})
            return True
        return False
    
    def check_api_health(self) -> bool:
        config = self.kill_switch_config.get('api_health', {})
        if not config.get('enabled', True):
            return False
        latency_threshold = config.get('latency_threshold_ms', 500)
        if not self.api_connected:
            self._trigger_switch(KillSwitchType.API_HEALTH, "API disconnected", AlertPriority.HIGH, ['no_new_trades'])
            return True
        if self.api_latency_ms > latency_threshold:
            self._trigger_switch(KillSwitchType.API_HEALTH, f"API latency {self.api_latency_ms:.0f}ms", AlertPriority.HIGH, ['no_new_trades'])
            return True
        return False
    
    def check_iv_spike(self) -> bool:
        config = self.kill_switch_config.get('iv_spike', {})
        if not config.get('enabled', True):
            return False
        threshold = config.get('threshold_percent', 0.20)
        if self.iv_5min_ago > 0:
            change = abs(self.current_iv - self.iv_5min_ago) / self.iv_5min_ago
            if change > threshold:
                self._trigger_switch(KillSwitchType.IV_SPIKE, f"IV changed {change:.1%}", AlertPriority.MEDIUM, ['no_new_trades'])
                return True
        return False
    
    def check_end_of_day(self, trigger_hour: int = 15, trigger_minute: int = 15) -> bool:
        config = self.kill_switch_config.get('end_of_day', {})
        if not config.get('enabled', True):
            return False
        now = datetime.now()
        if now.hour > trigger_hour or (now.hour == trigger_hour and now.minute >= trigger_minute):
            switch = self.switches[KillSwitchType.END_OF_DAY]
            if switch.triggered_at is None or switch.triggered_at.date() < now.date():
                self._trigger_switch(KillSwitchType.END_OF_DAY, "End of day", AlertPriority.HIGH, ['force_exit_all'])
                return True
        return False
    
    def trigger_emergency_stop(self, reason: str = "Manual"):
        self._trigger_switch(KillSwitchType.EMERGENCY_STOP, reason, AlertPriority.CRITICAL, ['flatten_and_disable'])
    
    def _trigger_switch(self, switch_type: KillSwitchType, reason: str, priority: AlertPriority, actions: List[str], params: Dict = None):
        with self._lock:
            switch = self.switches[switch_type]
            if switch.state == KillSwitchState.TRIGGERED:
                return
            switch.state = KillSwitchState.TRIGGERED
            switch.triggered_at = datetime.now()
            switch.trigger_reason = reason
            switch.trigger_count += 1
            
            params = params or {}
            for action in actions:
                self._execute_action(action, params)
            
            self.event_log.append(KillSwitchEvent(
                event_id=f"{switch_type.value}_{len(self.event_log)}",
                switch_type=switch_type,
                event_type="TRIGGERED",
                reason=reason,
                actions_taken=actions,
                timestamp=datetime.now(),
                alert_priority=priority
            ))
    
    def _execute_action(self, action: str, params: Dict):
        if action == 'flatten_and_disable':
            self.trading_enabled = False
            self.flatten_called = True
        elif action == 'force_exit_all':
            self.force_exit_called = True
            self.trading_enabled = False
        elif action == 'pause_and_reduce':
            self.trading_paused_until = datetime.now() + timedelta(minutes=params.get('pause_minutes', 30))
            self.position_size_multiplier = params.get('size_reduction', 0.5)
        elif action == 'no_new_trades':
            pass
    
    def reset_switch(self, switch_type: KillSwitchType, force: bool = False) -> bool:
        with self._lock:
            switch = self.switches[switch_type]
            if switch.state != KillSwitchState.TRIGGERED:
                return True
            if not force and switch_type == KillSwitchType.EMERGENCY_STOP:
                return False
            switch.state = KillSwitchState.INACTIVE
            switch.recovery_at = datetime.now()
            
            # Recovery
            if switch_type == KillSwitchType.DAILY_LOSS_LIMIT:
                self.trading_enabled = True
                self.position_size_multiplier = 0.5
            elif switch_type == KillSwitchType.CONSECUTIVE_LOSS:
                self.trading_paused_until = None
                self.position_size_multiplier = 0.5
                self.consecutive_losses = 0
            elif switch_type == KillSwitchType.END_OF_DAY:
                self.trading_enabled = True
                self.daily_pnl = 0.0
                self.consecutive_losses = 0
                self.position_size_multiplier = 1.0
            
            return True
    
    def update_pnl(self, pnl: float):
        self.daily_pnl = pnl
        self.check_daily_loss_limit()
    
    def record_trade_result(self, is_win: bool):
        if is_win:
            self.consecutive_losses = 0
            if self.position_size_multiplier < 1.0:
                self.position_size_multiplier = min(1.0, self.position_size_multiplier + 0.25)
        else:
            self.consecutive_losses += 1
            self.check_consecutive_loss()
    
    def update_api_health(self, connected: bool, latency_ms: float = 0.0):
        self.api_connected = connected
        self.api_latency_ms = latency_ms
        self.check_api_health()
    
    def update_iv(self, current_iv: float):
        self.iv_5min_ago = self.current_iv
        self.current_iv = current_iv
        self.check_iv_spike()


# ============================================================================
# TESTS
# ============================================================================

class TestDailyLossLimit:
    """Tests for daily loss limit kill switch"""
    
    @pytest.fixture
    def manager(self):
        return KillSwitchManager(config={
            'capital': 200000,
            'kill_switches': {
                'daily_loss_limit': {'enabled': True, 'threshold': 0.015}  # 1.5% = 3000
            }
        })
    
    def test_no_trigger_within_limit(self, manager):
        """Should not trigger when loss within limit"""
        manager.update_pnl(-2000)  # Within 3000 limit
        
        assert manager.switches[KillSwitchType.DAILY_LOSS_LIMIT].state == KillSwitchState.INACTIVE
        assert manager.can_trade()
    
    def test_trigger_on_breach(self, manager):
        """Should trigger when loss exceeds limit"""
        manager.update_pnl(-3500)  # Exceeds 3000 limit
        
        assert manager.switches[KillSwitchType.DAILY_LOSS_LIMIT].state == KillSwitchState.TRIGGERED
        assert not manager.can_trade()
        assert manager.flatten_called
    
    def test_disable_trading(self, manager):
        """Should disable trading when triggered"""
        manager.update_pnl(-4000)
        
        assert manager.trading_enabled == False
        assert not manager.can_trade()


class TestConsecutiveLoss:
    """Tests for consecutive loss kill switch"""
    
    @pytest.fixture
    def manager(self):
        return KillSwitchManager(config={
            'capital': 200000,
            'kill_switches': {
                'consecutive_loss': {
                    'enabled': True,
                    'threshold': 3,
                    'pause_duration_minutes': 30,
                    'size_reduction_factor': 0.5
                }
            }
        })
    
    def test_no_trigger_under_threshold(self, manager):
        """Should not trigger with fewer than threshold losses"""
        manager.record_trade_result(False)  # 1 loss
        manager.record_trade_result(False)  # 2 losses
        
        assert manager.consecutive_losses == 2
        assert manager.switches[KillSwitchType.CONSECUTIVE_LOSS].state == KillSwitchState.INACTIVE
    
    def test_trigger_at_threshold(self, manager):
        """Should trigger at threshold consecutive losses"""
        manager.record_trade_result(False)  # 1
        manager.record_trade_result(False)  # 2
        manager.record_trade_result(False)  # 3 - trigger
        
        assert manager.switches[KillSwitchType.CONSECUTIVE_LOSS].state == KillSwitchState.TRIGGERED
        assert not manager.can_open_new_position()
    
    def test_reduce_position_size(self, manager):
        """Should reduce position size by 50%"""
        for _ in range(3):
            manager.record_trade_result(False)
        
        assert manager.position_size_multiplier == 0.5
    
    def test_pause_trading(self, manager):
        """Should pause trading for configured duration"""
        for _ in range(3):
            manager.record_trade_result(False)
        
        assert manager.trading_paused_until is not None
        assert manager.trading_paused_until > datetime.now()
    
    def test_reset_on_win(self, manager):
        """Win should reset consecutive loss counter"""
        manager.record_trade_result(False)  # 1
        manager.record_trade_result(False)  # 2
        manager.record_trade_result(True)   # Reset
        
        assert manager.consecutive_losses == 0
    
    def test_gradual_size_recovery(self, manager):
        """Size should recover gradually after wins"""
        for _ in range(3):
            manager.record_trade_result(False)
        
        assert manager.position_size_multiplier == 0.5
        
        # Reset and win
        manager.reset_switch(KillSwitchType.CONSECUTIVE_LOSS)
        manager.record_trade_result(True)
        
        assert manager.position_size_multiplier == 0.75


class TestAPIHealth:
    """Tests for API health kill switch"""
    
    @pytest.fixture
    def manager(self):
        return KillSwitchManager(config={
            'kill_switches': {
                'api_health': {'enabled': True, 'latency_threshold_ms': 500}
            }
        })
    
    def test_no_trigger_healthy_api(self, manager):
        """Should not trigger with healthy API"""
        manager.update_api_health(connected=True, latency_ms=100)
        
        assert manager.switches[KillSwitchType.API_HEALTH].state == KillSwitchState.INACTIVE
    
    def test_trigger_on_disconnect(self, manager):
        """Should trigger when API disconnected"""
        manager.update_api_health(connected=False)
        
        assert manager.switches[KillSwitchType.API_HEALTH].state == KillSwitchState.TRIGGERED
        assert not manager.can_open_new_position()
    
    def test_trigger_on_high_latency(self, manager):
        """Should trigger on high latency"""
        manager.update_api_health(connected=True, latency_ms=600)
        
        assert manager.switches[KillSwitchType.API_HEALTH].state == KillSwitchState.TRIGGERED
    
    def test_can_still_monitor_positions(self, manager):
        """Should allow monitoring existing positions"""
        manager.update_api_health(connected=False)
        
        # can_trade may be True (for monitoring), but can_open_new is False
        assert not manager.can_open_new_position()


class TestIVSpike:
    """Tests for IV spike kill switch"""
    
    @pytest.fixture
    def manager(self):
        return KillSwitchManager(config={
            'kill_switches': {
                'iv_spike': {'enabled': True, 'threshold_percent': 0.20}
            }
        })
    
    def test_no_trigger_stable_iv(self, manager):
        """Should not trigger with stable IV"""
        manager.update_iv(15.0)  # Initial
        manager.update_iv(16.0)  # 6.7% change
        
        assert manager.switches[KillSwitchType.IV_SPIKE].state == KillSwitchState.INACTIVE
    
    def test_trigger_on_spike(self, manager):
        """Should trigger on >20% IV change"""
        manager.update_iv(15.0)  # Initial
        manager.update_iv(19.0)  # 26.7% change
        
        assert manager.switches[KillSwitchType.IV_SPIKE].state == KillSwitchState.TRIGGERED
    
    def test_block_new_positions(self, manager):
        """Should block new positions on IV spike"""
        manager.update_iv(15.0)
        manager.update_iv(20.0)  # 33% spike
        
        assert not manager.can_open_new_position()


class TestEmergencyStop:
    """Tests for emergency stop kill switch"""
    
    @pytest.fixture
    def manager(self):
        return KillSwitchManager(config={})
    
    def test_trigger_emergency(self, manager):
        """Should trigger emergency stop"""
        manager.trigger_emergency_stop("Test emergency")
        
        assert manager.switches[KillSwitchType.EMERGENCY_STOP].state == KillSwitchState.TRIGGERED
        assert not manager.can_trade()
    
    def test_flatten_all_positions(self, manager):
        """Should flatten all positions"""
        manager.trigger_emergency_stop("Test")
        
        assert manager.flatten_called
        assert manager.trading_enabled == False
    
    def test_cannot_reset_without_force(self, manager):
        """Emergency stop requires force reset"""
        manager.trigger_emergency_stop("Test")
        
        result = manager.reset_switch(KillSwitchType.EMERGENCY_STOP, force=False)
        
        assert result == False
        assert manager.switches[KillSwitchType.EMERGENCY_STOP].state == KillSwitchState.TRIGGERED
    
    def test_can_force_reset(self, manager):
        """Can force reset emergency stop"""
        manager.trigger_emergency_stop("Test")
        
        result = manager.reset_switch(KillSwitchType.EMERGENCY_STOP, force=True)
        
        assert result == True
        assert manager.switches[KillSwitchType.EMERGENCY_STOP].state == KillSwitchState.INACTIVE


class TestKillSwitchReset:
    """Tests for kill switch reset functionality"""
    
    @pytest.fixture
    def manager(self):
        return KillSwitchManager(config={
            'capital': 200000,
            'kill_switches': {
                'daily_loss_limit': {'enabled': True, 'threshold': 0.015},
                'consecutive_loss': {'enabled': True, 'threshold': 3}
            }
        })
    
    def test_reset_daily_loss(self, manager):
        """Should reset daily loss limit"""
        manager.update_pnl(-5000)  # Trigger
        
        assert not manager.can_trade()
        
        manager.reset_switch(KillSwitchType.DAILY_LOSS_LIMIT, force=True)
        
        assert manager.can_trade()
        assert manager.position_size_multiplier == 0.5  # Reduced on recovery
    
    def test_reset_consecutive_loss(self, manager):
        """Should reset consecutive loss"""
        for _ in range(3):
            manager.record_trade_result(False)
        
        manager.reset_switch(KillSwitchType.CONSECUTIVE_LOSS)
        
        assert manager.consecutive_losses == 0
        assert manager.trading_paused_until is None


class TestMultipleSwitches:
    """Tests for multiple active kill switches"""
    
    @pytest.fixture
    def manager(self):
        return KillSwitchManager(config={
            'capital': 200000,
            'kill_switches': {
                'daily_loss_limit': {'enabled': True, 'threshold': 0.015},
                'api_health': {'enabled': True, 'latency_threshold_ms': 500},
                'iv_spike': {'enabled': True, 'threshold_percent': 0.20}
            }
        })
    
    def test_multiple_triggers(self, manager):
        """Multiple switches can be triggered"""
        manager.update_api_health(connected=False)
        manager.update_iv(15.0)
        manager.update_iv(20.0)
        
        active = manager.get_active_switches()
        
        assert len(active) == 2
        assert KillSwitchType.API_HEALTH in [s.switch_type for s in active]
        assert KillSwitchType.IV_SPIKE in [s.switch_type for s in active]
    
    def test_most_restrictive_applies(self, manager):
        """Most restrictive switch should apply"""
        manager.update_api_health(connected=False)  # Blocks new positions
        
        assert not manager.can_open_new_position()
        assert manager.can_trade()  # Can still monitor
        
        manager.update_pnl(-5000)  # Blocks all trading
        
        assert not manager.can_trade()


class TestEventLog:
    """Tests for kill switch event logging"""
    
    @pytest.fixture
    def manager(self):
        return KillSwitchManager(config={})
    
    def test_log_trigger_event(self, manager):
        """Should log trigger events"""
        manager.trigger_emergency_stop("Test")
        
        assert len(manager.event_log) == 1
        assert manager.event_log[0].event_type == "TRIGGERED"
        assert manager.event_log[0].switch_type == KillSwitchType.EMERGENCY_STOP
    
    def test_log_contains_reason(self, manager):
        """Event should contain trigger reason"""
        manager.trigger_emergency_stop("Market crash")
        
        assert "Market crash" in manager.event_log[0].reason
    
    def test_log_contains_actions(self, manager):
        """Event should contain actions taken"""
        manager.trigger_emergency_stop("Test")
        
        assert 'flatten_and_disable' in manager.event_log[0].actions_taken


class TestDisabledSwitches:
    """Tests for disabled kill switches"""
    
    def test_disabled_daily_loss(self):
        """Disabled switch should not trigger"""
        manager = KillSwitchManager(config={
            'capital': 200000,
            'kill_switches': {
                'daily_loss_limit': {'enabled': False, 'threshold': 0.015}
            }
        })
        
        manager.update_pnl(-5000)
        
        assert manager.switches[KillSwitchType.DAILY_LOSS_LIMIT].state == KillSwitchState.INACTIVE
        assert manager.can_trade()


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

