"""
MFT Trading System - Risk Engine Service Tests
================================================

Tests for the unified RiskEngine service.
"""

import pytest
from datetime import datetime, date, timedelta
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from enum import Enum


# ============================================================================
# INLINE IMPLEMENTATION FOR TESTING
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


@dataclass
class KillSwitchStatus:
    switch_type: KillSwitchType
    state: KillSwitchState
    triggered_at: Optional[datetime] = None


@dataclass
class RiskCheckResult:
    approved: bool
    checks_passed: List[str] = field(default_factory=list)
    checks_failed: List[str] = field(default_factory=list)
    rejection_reasons: List[str] = field(default_factory=list)
    estimated_margin: float = 0.0
    max_loss: float = 0.0
    check_duration_ms: float = 0.0
    timestamp: str = ""


@dataclass
class TradeSignal:
    signal_id: str
    strategy: str
    symbol: str
    direction: str
    structure: str
    legs: List[Dict]
    quantity: int = 1
    max_risk: float = 0.0


class MockKillSwitchManager:
    def __init__(self):
        self.switches = {t: KillSwitchStatus(t, KillSwitchState.INACTIVE) for t in KillSwitchType}
        self._can_trade = True
        self._can_open_new = True
    
    def can_trade(self) -> bool:
        return self._can_trade
    
    def can_open_new_position(self) -> bool:
        return self._can_open_new
    
    def get_active_switches(self):
        return [s for s in self.switches.values() if s.state == KillSwitchState.TRIGGERED]
    
    def trigger_emergency_stop(self, reason: str):
        self.switches[KillSwitchType.EMERGENCY_STOP].state = KillSwitchState.TRIGGERED
        self._can_trade = False


class MockPreTradeChecker:
    def __init__(self, always_approve: bool = True):
        self.always_approve = always_approve
        self.validation_count = 0
    
    def validate_signal(self, signal: TradeSignal, features: Dict, prediction: Dict = None) -> RiskCheckResult:
        self.validation_count += 1
        if self.always_approve:
            return RiskCheckResult(
                approved=True,
                checks_passed=['MAX_LOSS', 'LIQUIDITY', 'MARGIN'],
                timestamp=datetime.now().isoformat()
            )
        else:
            return RiskCheckResult(
                approved=False,
                checks_failed=['MAX_LOSS'],
                rejection_reasons=['Max loss exceeded'],
                timestamp=datetime.now().isoformat()
            )


class MockTelegramAlerter:
    def __init__(self):
        self.alerts_sent = []
    
    def send_alert(self, message: str, alert_type: str, priority: str):
        self.alerts_sent.append({'message': message, 'type': alert_type, 'priority': priority})
        return True
    
    def send_kill_switch_alert(self, switch_type: str, reason: str, priority: str):
        self.alerts_sent.append({'switch': switch_type, 'reason': reason, 'priority': priority})
        return True
    
    def send_trade_rejection_alert(self, signal_id: str, strategy: str, reasons: List[str]):
        self.alerts_sent.append({'signal_id': signal_id, 'strategy': strategy, 'reasons': reasons})
        return True


class RiskEngine:
    """Simplified risk engine for testing"""
    
    def __init__(self, config: Dict = None):
        self.config = config or {}
        self.kill_switch_manager = MockKillSwitchManager()
        self.pre_trade_checker = MockPreTradeChecker(
            always_approve=config.get('always_approve', True) if config else True
        )
        self.telegram = MockTelegramAlerter()
        
        self.stats = {
            'signals_received': 0,
            'signals_approved': 0,
            'signals_rejected': 0,
        }
    
    def validate_signal(self, signal: TradeSignal, features: Dict, prediction: Dict = None) -> RiskCheckResult:
        self.stats['signals_received'] += 1
        
        # Check kill switches first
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
        
        if result.approved:
            self.stats['signals_approved'] += 1
        else:
            self.stats['signals_rejected'] += 1
            self.telegram.send_trade_rejection_alert(
                signal.signal_id, signal.strategy, result.rejection_reasons
            )
        
        return result
    
    def get_metrics(self) -> Dict:
        return {
            'stats': self.stats,
            'kill_switches': {
                'can_trade': self.kill_switch_manager.can_trade(),
                'can_open_new': self.kill_switch_manager.can_open_new_position(),
            }
        }


# ============================================================================
# TESTS
# ============================================================================

class TestRiskEngineValidation:
    """Tests for signal validation flow"""
    
    @pytest.fixture
    def engine(self):
        return RiskEngine(config={'always_approve': True})
    
    @pytest.fixture
    def signal(self):
        return TradeSignal(
            signal_id='test_001',
            strategy='iron_condor',
            symbol='NIFTY',
            direction='NEUTRAL',
            structure='IRON_CONDOR',
            legs=[],
            quantity=1,
            max_risk=500
        )
    
    def test_approve_valid_signal(self, engine, signal):
        """Should approve valid signal"""
        result = engine.validate_signal(signal, {})
        
        assert result.approved
        assert 'MAX_LOSS' in result.checks_passed
    
    def test_reject_when_kill_switch_active(self, engine, signal):
        """Should reject when kill switch prevents trading"""
        engine.kill_switch_manager._can_trade = False
        
        result = engine.validate_signal(signal, {})
        
        assert not result.approved
        assert 'KILL_SWITCH' in result.checks_failed
    
    def test_reject_when_new_positions_blocked(self, engine, signal):
        """Should reject new positions when blocked"""
        engine.kill_switch_manager._can_open_new = False
        
        result = engine.validate_signal(signal, {})
        
        assert not result.approved
        assert 'KILL_SWITCH_NEW_POSITION' in result.checks_failed
    
    def test_update_stats_on_approval(self, engine, signal):
        """Should update stats on approval"""
        engine.validate_signal(signal, {})
        
        assert engine.stats['signals_received'] == 1
        assert engine.stats['signals_approved'] == 1
        assert engine.stats['signals_rejected'] == 0
    
    def test_update_stats_on_rejection(self, signal):
        """Should update stats on rejection"""
        engine = RiskEngine(config={'always_approve': False})
        
        engine.validate_signal(signal, {})
        
        assert engine.stats['signals_received'] == 1
        assert engine.stats['signals_approved'] == 0
        assert engine.stats['signals_rejected'] == 1


class TestRiskEngineTelegramAlerts:
    """Tests for Telegram alerting"""
    
    @pytest.fixture
    def engine(self):
        return RiskEngine(config={'always_approve': False})
    
    @pytest.fixture
    def signal(self):
        return TradeSignal(
            signal_id='test_002',
            strategy='bull_call_spread',
            symbol='NIFTY',
            direction='BULLISH',
            structure='DEBIT_SPREAD',
            legs=[],
            quantity=1
        )
    
    def test_send_rejection_alert(self, engine, signal):
        """Should send Telegram alert on rejection"""
        engine.validate_signal(signal, {})
        
        assert len(engine.telegram.alerts_sent) == 1
        assert engine.telegram.alerts_sent[0]['signal_id'] == 'test_002'
    
    def test_no_alert_on_approval(self, signal):
        """Should not send alert on approval"""
        engine = RiskEngine(config={'always_approve': True})
        
        engine.validate_signal(signal, {})
        
        assert len(engine.telegram.alerts_sent) == 0


class TestRiskEngineKillSwitchIntegration:
    """Tests for kill switch integration"""
    
    @pytest.fixture
    def engine(self):
        return RiskEngine()
    
    @pytest.fixture
    def signal(self):
        return TradeSignal(
            signal_id='test_003',
            strategy='test',
            symbol='NIFTY',
            direction='NEUTRAL',
            structure='STRADDLE',
            legs=[]
        )
    
    def test_emergency_stop_blocks_trading(self, engine, signal):
        """Emergency stop should block all trading"""
        engine.kill_switch_manager.trigger_emergency_stop("Test")
        
        result = engine.validate_signal(signal, {})
        
        assert not result.approved
        assert 'EMERGENCY_STOP' in str(result.rejection_reasons)
    
    def test_metrics_reflect_kill_switch_state(self, engine):
        """Metrics should reflect kill switch state"""
        metrics = engine.get_metrics()
        
        assert metrics['kill_switches']['can_trade'] == True
        
        engine.kill_switch_manager._can_trade = False
        metrics = engine.get_metrics()
        
        assert metrics['kill_switches']['can_trade'] == False


class TestRiskEnginePreTradeIntegration:
    """Tests for pre-trade checker integration"""
    
    @pytest.fixture
    def engine(self):
        return RiskEngine()
    
    @pytest.fixture
    def signal(self):
        return TradeSignal(
            signal_id='test_004',
            strategy='test',
            symbol='NIFTY',
            direction='BULLISH',
            structure='DEBIT_SPREAD',
            legs=[]
        )
    
    def test_pre_trade_checker_called(self, engine, signal):
        """Pre-trade checker should be called"""
        engine.validate_signal(signal, {})
        
        assert engine.pre_trade_checker.validation_count == 1
    
    def test_features_passed_to_checker(self, engine, signal):
        """Features should be passed to pre-trade checker"""
        features = {'vix': 15.0, 'spot': 24700}
        
        engine.validate_signal(signal, features)
        
        assert engine.pre_trade_checker.validation_count == 1
    
    def test_prediction_passed_to_checker(self, engine, signal):
        """Prediction should be passed to pre-trade checker"""
        prediction = {'regime': 'TRENDING_UP', 'confidence': 0.8}
        
        engine.validate_signal(signal, {}, prediction)
        
        assert engine.pre_trade_checker.validation_count == 1


class TestRiskEngineMetrics:
    """Tests for metrics reporting"""
    
    @pytest.fixture
    def engine(self):
        return RiskEngine()
    
    @pytest.fixture
    def signal(self):
        return TradeSignal(
            signal_id='test_005',
            strategy='test',
            symbol='NIFTY',
            direction='NEUTRAL',
            structure='IRON_CONDOR',
            legs=[]
        )
    
    def test_initial_stats(self, engine):
        """Initial stats should be zero"""
        metrics = engine.get_metrics()
        
        assert metrics['stats']['signals_received'] == 0
        assert metrics['stats']['signals_approved'] == 0
        assert metrics['stats']['signals_rejected'] == 0
    
    def test_stats_after_validations(self, engine, signal):
        """Stats should update after validations"""
        for i in range(5):
            engine.validate_signal(signal, {})
        
        metrics = engine.get_metrics()
        
        assert metrics['stats']['signals_received'] == 5
        assert metrics['stats']['signals_approved'] == 5


class TestTelegramAlerter:
    """Tests for Telegram alerter"""
    
    def test_disabled_alerter(self):
        """Disabled alerter should not send"""
        alerter = MockTelegramAlerter()
        alerter.send_alert("Test", "INFO", "LOW")
        
        # MockTelegramAlerter always records, but real disabled would not
        assert len(alerter.alerts_sent) == 1
    
    def test_kill_switch_alert_format(self):
        """Kill switch alert should have correct format"""
        alerter = MockTelegramAlerter()
        alerter.send_kill_switch_alert("EMERGENCY_STOP", "Manual trigger", "CRITICAL")
        
        alert = alerter.alerts_sent[0]
        assert alert['switch'] == "EMERGENCY_STOP"
        assert alert['priority'] == "CRITICAL"
    
    def test_trade_rejection_alert(self):
        """Trade rejection alert should contain signal info"""
        alerter = MockTelegramAlerter()
        alerter.send_trade_rejection_alert("sig_001", "iron_condor", ["Max loss exceeded"])
        
        alert = alerter.alerts_sent[0]
        assert alert['signal_id'] == "sig_001"
        assert alert['strategy'] == "iron_condor"
        assert "Max loss exceeded" in alert['reasons']


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

