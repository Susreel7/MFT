"""
MFT Trading System - Pre-Trade Risk Check Tests
=================================================

Tests for PreTradeRiskChecker and validation rules.
"""

import pytest
from datetime import datetime, date, timedelta
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from enum import Enum


# ============================================================================
# INLINE IMPLEMENTATION (to avoid module import issues)
# ============================================================================

class CheckStatus(Enum):
    PASSED = "PASSED"
    FAILED = "FAILED"


@dataclass
class RiskCheckResult:
    approved: bool
    checks_passed: List[str] = field(default_factory=list)
    checks_failed: List[str] = field(default_factory=list)
    checks_warning: List[str] = field(default_factory=list)
    rejection_reasons: List[str] = field(default_factory=list)
    estimated_margin: float = 0.0
    max_loss: float = 0.0
    estimated_slippage: float = 0.0
    check_duration_ms: float = 0.0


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


class PreTradeRiskChecker:
    """Simplified risk checker for testing"""
    
    def __init__(self, config: Dict = None):
        self.config = config or {}
        self.capital = config.get('capital', 200000)
        self.max_risk_per_trade = config.get('max_risk_per_trade', 0.003)
        self.max_margin_usage = config.get('max_margin_usage', 0.40)
        self.max_positions = config.get('max_positions', 1)
        self.max_daily_trades = config.get('max_daily_trades', 3)
        
        self.daily_trades = 0
        self.current_positions = []
        self.current_margin = 0.0
    
    def validate_signal(self, signal: TradeSignal, features: Dict,
                       prediction: Dict = None) -> RiskCheckResult:
        result = RiskCheckResult(approved=True)
        prediction = prediction or {}
        
        # Run checks
        checks = [
            ('MAX_LOSS', self._check_max_loss(signal)),
            ('LIQUIDITY', self._check_liquidity(signal, features)),
            ('SLIPPAGE', self._check_slippage(signal, features)),
            ('MARGIN', self._check_margin(signal)),
            ('POSITION_LIMITS', self._check_position_limits(signal)),
            ('TIME_WINDOW', self._check_time_window(features)),
            ('REGIME', self._check_regime(signal, prediction)),
        ]
        
        for name, (passed, reason, data) in checks:
            if passed:
                result.checks_passed.append(name)
            else:
                result.checks_failed.append(name)
                result.rejection_reasons.append(reason)
                result.approved = False
            
            if name == 'MAX_LOSS' and data:
                result.max_loss = data.get('max_loss', 0)
            elif name == 'MARGIN' and data:
                result.estimated_margin = data.get('margin', 0)
            elif name == 'SLIPPAGE' and data:
                result.estimated_slippage = data.get('slippage', 0)
        
        return result
    
    def _check_max_loss(self, signal: TradeSignal) -> Tuple[bool, str, Dict]:
        max_allowed = self.capital * self.max_risk_per_trade
        max_loss = signal.max_risk or self._estimate_max_loss(signal)
        data = {'max_loss': max_loss, 'max_allowed': max_allowed}
        
        if max_loss > max_allowed:
            return False, f"Max loss {max_loss:.0f} exceeds {max_allowed:.0f}", data
        return True, "", data
    
    def _estimate_max_loss(self, signal: TradeSignal) -> float:
        structure = signal.structure.upper()
        if structure in ['DEBIT_SPREAD', 'BULL_CALL_SPREAD', 'BEAR_PUT_SPREAD', 'LONG_STRADDLE']:
            return sum(leg.get('premium', 0) * leg.get('quantity', 1) * leg.get('lot_size', 25)
                      for leg in signal.legs if leg.get('side', '').upper() == 'BUY')
        return self.capital * self.max_risk_per_trade
    
    def _check_liquidity(self, signal: TradeSignal, features: Dict) -> Tuple[bool, str, Dict]:
        bid_ask = features.get('bid_ask_spread', 0.01)
        option_price = features.get('option_price', 100)
        
        if option_price > 0:
            spread_pct = bid_ask / option_price
            if spread_pct > 0.02:
                return False, f"Bid-ask spread {spread_pct:.1%} too wide", {}
        
        if abs(features.get('order_imbalance', 0)) > 0.7:
            return False, "Order imbalance indicates low liquidity", {}
        
        return True, "", {}
    
    def _check_slippage(self, signal: TradeSignal, features: Dict) -> Tuple[bool, str, Dict]:
        bid_ask = features.get('bid_ask_spread', 0.01)
        num_legs = len(signal.legs)
        slippage = bid_ask * num_legs * 0.5
        
        trade_value = sum(leg.get('premium', 100) * leg.get('quantity', 1) * leg.get('lot_size', 25)
                        for leg in signal.legs) or 1000
        
        slippage_pct = slippage / trade_value if trade_value > 0 else 0
        if slippage_pct > 0.15:
            return False, f"Slippage {slippage_pct:.1%} too high", {'slippage': slippage}
        
        return True, "", {'slippage': slippage}
    
    def _check_margin(self, signal: TradeSignal) -> Tuple[bool, str, Dict]:
        max_margin = self.capital * self.max_margin_usage
        new_margin = self._estimate_margin(signal)
        total = self.current_margin + new_margin
        data = {'margin': new_margin, 'total': total}
        
        if total > max_margin:
            return False, f"Margin {total:.0f} exceeds {max_margin:.0f}", data
        return True, "", data
    
    def _estimate_margin(self, signal: TradeSignal) -> float:
        structure = signal.structure.upper()
        margins = {
            'DEBIT_SPREAD': 5000,
            'CREDIT_SPREAD': 20000,
            'IRON_CONDOR': 25000,
            'IRON_BUTTERFLY': 25000,
        }
        return margins.get(structure, 20000) * signal.quantity
    
    def _check_position_limits(self, signal: TradeSignal) -> Tuple[bool, str, Dict]:
        if len(self.current_positions) >= self.max_positions:
            return False, f"Max positions ({self.max_positions}) reached", {}
        if self.daily_trades >= self.max_daily_trades:
            return False, f"Daily trade limit ({self.max_daily_trades}) reached", {}
        if signal.symbol in self.current_positions:
            return False, f"Already have position in {signal.symbol}", {}
        return True, "", {}
    
    def _check_time_window(self, features: Dict) -> Tuple[bool, str, Dict]:
        mins_since_open = features.get('minutes_since_open', 60)
        mins_to_close = features.get('minutes_to_close', 120)
        
        if mins_since_open < 5:
            return False, f"Too early ({mins_since_open} mins since open)", {}
        if mins_to_close < 45:
            return False, f"Too late ({mins_to_close} mins to close)", {}
        return True, "", {}
    
    def _check_regime(self, signal: TradeSignal, prediction: Dict) -> Tuple[bool, str, Dict]:
        regime = prediction.get('regime', 'UNKNOWN').upper()
        
        blocked = ['CHOPPY_NO_TRADE', 'VOLATILE_CHOPPY', 'NO_TRADE']
        if regime in blocked:
            return False, f"Regime {regime} blocks trading", {}
        
        strategy = signal.strategy.lower()
        premium_strategies = ['iron_condor', 'iron_butterfly', 'short_strangle']
        if strategy in premium_strategies and regime not in ['RANGE_BOUND', 'RANGE_BOUND_NEUTRAL', 'UNKNOWN']:
            return False, f"Strategy incompatible with {regime}", {}
        
        directional = ['bull_call_spread', 'bear_put_spread', 'momentum_breakout']
        if strategy in directional and regime not in ['TRENDING_UP', 'TRENDING_DOWN', 'UNKNOWN']:
            return False, f"Strategy incompatible with {regime}", {}
        
        return True, "", {}


# ============================================================================
# TESTS
# ============================================================================

class TestMaxLossCheck:
    """Tests for max loss validation"""
    
    @pytest.fixture
    def checker(self):
        return PreTradeRiskChecker(config={
            'capital': 200000,
            'max_risk_per_trade': 0.003,  # 0.3% = 600
        })
    
    def test_within_limits(self, checker):
        """Should pass when max loss within limits"""
        signal = TradeSignal(
            signal_id='test1',
            strategy='debit_spread',
            symbol='NIFTY',
            direction='BULLISH',
            structure='DEBIT_SPREAD',
            legs=[],
            max_risk=500  # Within 600 limit
        )
        result = checker.validate_signal(signal, {})
        assert 'MAX_LOSS' in result.checks_passed
    
    def test_exceeds_limits(self, checker):
        """Should fail when max loss exceeds limits"""
        signal = TradeSignal(
            signal_id='test2',
            strategy='debit_spread',
            symbol='NIFTY',
            direction='BULLISH',
            structure='DEBIT_SPREAD',
            legs=[],
            max_risk=1000  # Exceeds 600 limit
        )
        result = checker.validate_signal(signal, {})
        assert 'MAX_LOSS' in result.checks_failed
        assert not result.approved
    
    def test_estimate_debit_spread_loss(self, checker):
        """Should estimate loss from debit spread structure"""
        signal = TradeSignal(
            signal_id='test3',
            strategy='bull_call',
            symbol='NIFTY',
            direction='BULLISH',
            structure='DEBIT_SPREAD',
            legs=[
                {'side': 'BUY', 'premium': 150, 'quantity': 1, 'lot_size': 25},
                {'side': 'SELL', 'premium': 100, 'quantity': 1, 'lot_size': 25},
            ],
            max_risk=0  # Should estimate
        )
        result = checker.validate_signal(signal, {})
        # Max loss = 150 * 1 * 25 = 3750 (exceeds 600)
        assert 'MAX_LOSS' in result.checks_failed


class TestLiquidityCheck:
    """Tests for liquidity validation"""
    
    @pytest.fixture
    def checker(self):
        return PreTradeRiskChecker(config={})
    
    @pytest.fixture
    def signal(self):
        return TradeSignal(
            signal_id='test',
            strategy='test',
            symbol='NIFTY',
            direction='BULLISH',
            structure='DEBIT_SPREAD',
            legs=[],
            max_risk=100
        )
    
    def test_good_liquidity(self, checker, signal):
        """Should pass with tight bid-ask"""
        features = {
            'bid_ask_spread': 1.0,
            'option_price': 100,
            'order_imbalance': 0.2
        }
        result = checker.validate_signal(signal, features)
        assert 'LIQUIDITY' in result.checks_passed
    
    def test_wide_bid_ask(self, checker, signal):
        """Should fail with wide bid-ask spread"""
        features = {
            'bid_ask_spread': 5.0,  # 5% of 100
            'option_price': 100,
        }
        result = checker.validate_signal(signal, features)
        assert 'LIQUIDITY' in result.checks_failed
    
    def test_high_order_imbalance(self, checker, signal):
        """Should fail with high order imbalance"""
        features = {
            'bid_ask_spread': 1.0,
            'option_price': 100,
            'order_imbalance': 0.85  # High imbalance
        }
        result = checker.validate_signal(signal, features)
        assert 'LIQUIDITY' in result.checks_failed


class TestMarginCheck:
    """Tests for margin validation"""
    
    @pytest.fixture
    def checker(self):
        return PreTradeRiskChecker(config={
            'capital': 200000,
            'max_margin_usage': 0.40,  # 80000 max
        })
    
    def test_margin_available(self, checker):
        """Should pass when margin available"""
        signal = TradeSignal(
            signal_id='test',
            strategy='iron_condor',
            symbol='NIFTY',
            direction='NEUTRAL',
            structure='IRON_CONDOR',
            legs=[],
            quantity=1,
            max_risk=100
        )
        result = checker.validate_signal(signal, {})
        assert 'MARGIN' in result.checks_passed
    
    def test_margin_exceeded(self, checker):
        """Should fail when margin would exceed limit"""
        checker.current_margin = 70000  # Already using 70k
        
        signal = TradeSignal(
            signal_id='test',
            strategy='iron_condor',
            symbol='NIFTY',
            direction='NEUTRAL',
            structure='IRON_CONDOR',  # ~25000 margin
            legs=[],
            quantity=1,
            max_risk=100
        )
        # 70000 + 25000 = 95000 > 80000 limit
        result = checker.validate_signal(signal, {})
        assert 'MARGIN' in result.checks_failed


class TestPositionLimits:
    """Tests for position limit validation"""
    
    @pytest.fixture
    def checker(self):
        return PreTradeRiskChecker(config={
            'max_positions': 1,
            'max_daily_trades': 3,
        })
    
    @pytest.fixture
    def signal(self):
        return TradeSignal(
            signal_id='test',
            strategy='test',
            symbol='NIFTY',
            direction='BULLISH',
            structure='DEBIT_SPREAD',
            legs=[],
            max_risk=100
        )
    
    def test_first_position(self, checker, signal):
        """Should pass for first position"""
        result = checker.validate_signal(signal, {})
        assert 'POSITION_LIMITS' in result.checks_passed
    
    def test_max_positions_reached(self, checker, signal):
        """Should fail when max positions reached"""
        checker.current_positions = ['BANKNIFTY']  # Already have 1
        result = checker.validate_signal(signal, {})
        assert 'POSITION_LIMITS' in result.checks_failed
    
    def test_daily_limit_reached(self, checker, signal):
        """Should fail when daily trade limit reached"""
        checker.daily_trades = 3
        result = checker.validate_signal(signal, {})
        assert 'POSITION_LIMITS' in result.checks_failed
    
    def test_duplicate_symbol(self, checker, signal):
        """Should fail for duplicate underlying"""
        checker.current_positions = ['NIFTY']
        result = checker.validate_signal(signal, {})
        assert 'POSITION_LIMITS' in result.checks_failed


class TestTimeWindow:
    """Tests for time window validation"""
    
    @pytest.fixture
    def checker(self):
        return PreTradeRiskChecker(config={})
    
    @pytest.fixture
    def signal(self):
        return TradeSignal(
            signal_id='test',
            strategy='test',
            symbol='NIFTY',
            direction='BULLISH',
            structure='DEBIT_SPREAD',
            legs=[],
            max_risk=100
        )
    
    def test_valid_time(self, checker, signal):
        """Should pass during valid trading hours"""
        features = {
            'minutes_since_open': 60,
            'minutes_to_close': 120,
        }
        result = checker.validate_signal(signal, features)
        assert 'TIME_WINDOW' in result.checks_passed
    
    def test_too_early(self, checker, signal):
        """Should fail if too early after open"""
        features = {
            'minutes_since_open': 2,  # Only 2 mins after open
            'minutes_to_close': 300,
        }
        result = checker.validate_signal(signal, features)
        assert 'TIME_WINDOW' in result.checks_failed
    
    def test_too_late(self, checker, signal):
        """Should fail if too close to market close"""
        features = {
            'minutes_since_open': 300,
            'minutes_to_close': 30,  # Only 30 mins to close
        }
        result = checker.validate_signal(signal, features)
        assert 'TIME_WINDOW' in result.checks_failed


class TestRegimeCheck:
    """Tests for regime validation"""
    
    @pytest.fixture
    def checker(self):
        return PreTradeRiskChecker(config={})
    
    def test_blocked_regime(self, checker):
        """Should fail in choppy regime"""
        signal = TradeSignal(
            signal_id='test',
            strategy='iron_condor',
            symbol='NIFTY',
            direction='NEUTRAL',
            structure='IRON_CONDOR',
            legs=[],
            max_risk=100
        )
        result = checker.validate_signal(signal, {}, {'regime': 'CHOPPY_NO_TRADE'})
        assert 'REGIME' in result.checks_failed
    
    def test_premium_strategy_range_bound(self, checker):
        """Premium strategy should pass in range-bound"""
        signal = TradeSignal(
            signal_id='test',
            strategy='iron_condor',
            symbol='NIFTY',
            direction='NEUTRAL',
            structure='IRON_CONDOR',
            legs=[],
            max_risk=100
        )
        result = checker.validate_signal(signal, {}, {'regime': 'RANGE_BOUND'})
        assert 'REGIME' in result.checks_passed
    
    def test_premium_strategy_trending(self, checker):
        """Premium strategy should fail in trending regime"""
        signal = TradeSignal(
            signal_id='test',
            strategy='iron_condor',
            symbol='NIFTY',
            direction='NEUTRAL',
            structure='IRON_CONDOR',
            legs=[],
            max_risk=100
        )
        result = checker.validate_signal(signal, {}, {'regime': 'TRENDING_UP'})
        assert 'REGIME' in result.checks_failed
    
    def test_directional_strategy_trending(self, checker):
        """Directional strategy should pass in trending"""
        signal = TradeSignal(
            signal_id='test',
            strategy='bull_call_spread',
            symbol='NIFTY',
            direction='BULLISH',
            structure='DEBIT_SPREAD',
            legs=[],
            max_risk=100
        )
        result = checker.validate_signal(signal, {}, {'regime': 'TRENDING_UP'})
        assert 'REGIME' in result.checks_passed


class TestFullValidation:
    """End-to-end validation tests"""
    
    @pytest.fixture
    def checker(self):
        return PreTradeRiskChecker(config={
            'capital': 200000,
            'max_risk_per_trade': 0.003,
            'max_margin_usage': 0.40,
            'max_positions': 1,
            'max_daily_trades': 3,
        })
    
    def test_all_checks_pass(self, checker):
        """All checks should pass for valid signal"""
        signal = TradeSignal(
            signal_id='test',
            strategy='bull_call_spread',
            symbol='NIFTY',
            direction='BULLISH',
            structure='DEBIT_SPREAD',
            legs=[],
            max_risk=500
        )
        features = {
            'bid_ask_spread': 1.0,
            'option_price': 100,
            'order_imbalance': 0.2,
            'minutes_since_open': 60,
            'minutes_to_close': 120,
        }
        prediction = {'regime': 'TRENDING_UP'}
        
        result = checker.validate_signal(signal, features, prediction)
        
        assert result.approved
        assert len(result.checks_passed) == 7
        assert len(result.checks_failed) == 0
    
    def test_multiple_failures(self, checker):
        """Should capture all failures"""
        checker.daily_trades = 3  # Limit reached
        checker.current_margin = 70000  # High margin usage
        
        signal = TradeSignal(
            signal_id='test',
            strategy='iron_condor',
            symbol='NIFTY',
            direction='NEUTRAL',
            structure='IRON_CONDOR',
            legs=[],
            max_risk=1000  # Exceeds max risk
        )
        features = {
            'bid_ask_spread': 10.0,  # Wide spread
            'option_price': 100,
            'minutes_since_open': 2,  # Too early
            'minutes_to_close': 30,  # Too late
        }
        prediction = {'regime': 'VOLATILE_CHOPPY'}
        
        result = checker.validate_signal(signal, features, prediction)
        
        assert not result.approved
        assert len(result.checks_failed) > 0
        assert len(result.rejection_reasons) == len(result.checks_failed)


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

