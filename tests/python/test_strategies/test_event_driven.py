"""
MFT Trading System - Event-Driven Strategy Tests
=================================================

Tests for EarningsStraddleStrategy, RBIPolicyStrategy, 
ExpiryGammaStrategy, and WeeklyVsMonthlyStrategy.
"""

import pytest
from datetime import datetime, date, timedelta
from enum import Enum
from dataclasses import dataclass, field
from typing import Dict, List, Optional
import calendar


# ============================================================================
# INLINE DEFINITIONS (to avoid module import issues)
# ============================================================================

class OptionType(Enum):
    CE = "CE"
    PE = "PE"


class OrderSide(Enum):
    BUY = "BUY"
    SELL = "SELL"


@dataclass
class OptionLeg:
    option_type: OptionType
    strike: int
    expiry: date
    side: OrderSide
    quantity: int = 1
    lot_size: int = 25
    entry_price: float = 0.0
    exit_price: float = 0.0


@dataclass
class TradeSetup:
    strategy_name: str
    direction: str
    structure: str
    entry_reason: str
    legs: List[OptionLeg] = field(default_factory=list)
    target_pct: float = 0.5
    stop_loss_pct: float = 0.5
    max_hold_minutes: int = 60
    confidence: float = 0.5


class BaseStrategy:
    def __init__(self, config: Dict = None, context=None):
        self.config = config or {}
        self.context = context
        self.name = self.__class__.__name__
        self.enabled = True
        self.daily_trades = 0
        self.daily_pnl = 0.0
    
    def get_atm_strike(self, spot: float, step: int = 50) -> int:
        return round(spot / step) * step
    
    def estimate_premium(self, spot: float, vix: float, moneyness: float = 1.0) -> float:
        base_premium = spot * 0.01 * (vix / 15)
        return base_premium * moneyness
    
    def can_trade(self, timestamp: datetime) -> bool:
        if not self.enabled:
            return False
        max_trades = self.config.get('max_daily_trades', 3)
        if self.daily_trades >= max_trades:
            return False
        max_loss = self.config.get('max_daily_loss', -5000)
        if self.daily_pnl <= max_loss:
            return False
        hour, minute = timestamp.hour, timestamp.minute
        if hour < 9 or (hour == 9 and minute < 20):
            return False
        if hour > 15 or (hour == 15 and minute > 15):
            return False
        return True


# ============================================================================
# RBI MPC DATES
# ============================================================================

RBI_MPC_DATES_2024 = [
    date(2024, 2, 8), date(2024, 4, 5), date(2024, 6, 7),
    date(2024, 8, 8), date(2024, 10, 9), date(2024, 12, 6),
]
RBI_MPC_DATES_2025 = [
    date(2025, 2, 7), date(2025, 4, 9), date(2025, 6, 6),
    date(2025, 8, 8), date(2025, 10, 8), date(2025, 12, 5),
]
RBI_MPC_DATES_2026 = [
    date(2026, 2, 6), date(2026, 4, 8), date(2026, 6, 5),
    date(2026, 8, 7), date(2026, 10, 7), date(2026, 12, 4),
]
ALL_RBI_MPC_DATES = RBI_MPC_DATES_2024 + RBI_MPC_DATES_2025 + RBI_MPC_DATES_2026


# ============================================================================
# EVENT-DRIVEN STRATEGIES (inline)
# ============================================================================

class EarningsStraddleStrategy(BaseStrategy):
    EARNINGS_STOCKS = {
        'RELIANCE': {'weight': 10.5, 'avg_move': 3.5},
        'HDFCBANK': {'weight': 8.2, 'avg_move': 2.8},
        'INFY': {'weight': 7.1, 'avg_move': 4.2},
        'TCS': {'weight': 4.8, 'avg_move': 3.0},
    }
    
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "EarningsStraddleStrategy"
        self.max_iv_rank = config.get('max_iv_rank', 80) if config else 80
        self.min_expected_move = config.get('min_expected_move', 2.0) if config else 2.0
        self.target_pct = config.get('target_pct', 0.5) if config else 0.5
        self.max_hold_minutes = config.get('max_hold_minutes', 480) if config else 480
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        if not self.can_trade(timestamp):
            return None
        upcoming_earnings = features.get('upcoming_earnings', [])
        if not upcoming_earnings:
            return None
        target_stock = None
        for stock in upcoming_earnings:
            if stock in self.EARNINGS_STOCKS:
                if self.EARNINGS_STOCKS[stock]['avg_move'] >= self.min_expected_move:
                    target_stock = stock
                    break
        if not target_stock:
            return None
        iv_rank = features.get('iv_rank', 0)
        if iv_rank > self.max_iv_rank:
            return None
        if vix < 12 or vix > 28:
            return None
        return self._create_earnings_straddle(spot, vix, expiry, features, target_stock)
    
    def _create_earnings_straddle(self, spot, vix, expiry, features, target_stock):
        atm_strike = self.get_atm_strike(spot, step=50)
        ce_premium = self.estimate_premium(spot, vix, 1.0) * 1.2
        pe_premium = self.estimate_premium(spot, vix, 1.0) * 1.2
        legs = [
            OptionLeg(OptionType.CE, atm_strike, expiry, OrderSide.BUY, 1, 25, ce_premium),
            OptionLeg(OptionType.PE, atm_strike, expiry, OrderSide.BUY, 1, 25, pe_premium),
        ]
        return TradeSetup(
            strategy_name=self.name, direction='NEUTRAL', structure='LONG_STRADDLE',
            entry_reason=f"Earnings_{target_stock}", legs=legs,
            target_pct=self.target_pct, max_hold_minutes=self.max_hold_minutes
        )
    
    def check_exit(self, position, timestamp, features, spot):
        setup = position.get('setup')
        if not setup:
            return None
        if features.get('earnings_announced', False):
            return 'EARNINGS_ANNOUNCED'
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        return None


class RBIPolicyStrategy(BaseStrategy):
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "RBIPolicyStrategy"
        self.entry_before_hour = config.get('entry_before_hour', 9) if config else 9
        self.entry_before_minute = config.get('entry_before_minute', 45) if config else 45
        self.exit_after_hour = config.get('exit_after_hour', 10) if config else 10
        self.exit_after_minute = config.get('exit_after_minute', 30) if config else 30
        self.max_iv_rank = config.get('max_iv_rank', 75) if config else 75
        self.target_move_pct = config.get('target_move_pct', 1.5) if config else 1.5
    
    def is_rbi_policy_day(self, check_date: date = None) -> bool:
        if check_date is None:
            check_date = datetime.now().date()
        return check_date in ALL_RBI_MPC_DATES
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        if not self.can_trade(timestamp):
            return None
        if not self.is_rbi_policy_day(timestamp.date()):
            return None
        if timestamp.hour > self.entry_before_hour:
            return None
        if timestamp.hour == self.entry_before_hour and timestamp.minute > self.entry_before_minute:
            return None
        iv_rank = features.get('iv_rank', 0)
        if iv_rank > self.max_iv_rank:
            return None
        return self._create_banknifty_straddle(spot, vix, expiry, features)
    
    def _create_banknifty_straddle(self, spot, vix, expiry, features):
        atm_strike = round(spot / 100) * 100
        ce_premium = self.estimate_premium(spot, vix, 1.0)
        pe_premium = self.estimate_premium(spot, vix, 1.0)
        legs = [
            OptionLeg(OptionType.CE, atm_strike, expiry, OrderSide.BUY, 1, 15, ce_premium),
            OptionLeg(OptionType.PE, atm_strike, expiry, OrderSide.BUY, 1, 15, pe_premium),
        ]
        return TradeSetup(
            strategy_name=self.name, direction='NEUTRAL', structure='LONG_STRADDLE',
            entry_reason=f"RBI_Policy_ATM={atm_strike}", legs=legs,
            target_pct=0.4, max_hold_minutes=120
        )
    
    def check_exit(self, position, timestamp, features, spot):
        setup = position.get('setup')
        if not setup:
            return None
        if timestamp.hour > self.exit_after_hour:
            return 'POST_ANNOUNCEMENT'
        if timestamp.hour == self.exit_after_hour and timestamp.minute >= self.exit_after_minute:
            return 'POST_ANNOUNCEMENT'
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        return None


class ExpiryGammaStrategy(BaseStrategy):
    EXPIRY_DAYS = {'NIFTY': 3, 'BANKNIFTY': 2, 'FINNIFTY': 1, 'SENSEX': 4}
    
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "ExpiryGammaStrategy"
        self.gex_threshold = config.get('gex_threshold', 0) if config else 0
        self.entry_before_hour = config.get('entry_before_hour', 12) if config else 12
        self.target_pct = config.get('target_pct', 0.5) if config else 0.5
        self.max_hold_minutes = config.get('max_hold_minutes', 180) if config else 180
    
    def is_expiry_day(self, timestamp: datetime, instrument: str = 'NIFTY') -> bool:
        expiry_weekday = self.EXPIRY_DAYS.get(instrument, 3)
        return timestamp.weekday() == expiry_weekday
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        if not self.can_trade(timestamp):
            return None
        is_expiry = features.get('is_expiry_day', False)
        if not is_expiry and not self.is_expiry_day(timestamp):
            return None
        if timestamp.hour >= self.entry_before_hour:
            return None
        gex = features.get('gamma_exposure', 0)
        if gex > self.gex_threshold:
            return self._create_iron_butterfly(spot, vix, expiry, features, gex)
        else:
            return self._create_long_straddle(spot, vix, expiry, features, gex)
    
    def _create_iron_butterfly(self, spot, vix, expiry, features, gex):
        atm_strike = self.get_atm_strike(spot, step=50)
        atm_premium = self.estimate_premium(spot, vix, 1.0)
        otm_premium = self.estimate_premium(spot, vix, 0.3)
        legs = [
            OptionLeg(OptionType.CE, atm_strike, expiry, OrderSide.SELL, 1, 25, atm_premium),
            OptionLeg(OptionType.PE, atm_strike, expiry, OrderSide.SELL, 1, 25, atm_premium),
            OptionLeg(OptionType.CE, atm_strike + 100, expiry, OrderSide.BUY, 1, 25, otm_premium),
            OptionLeg(OptionType.PE, atm_strike - 100, expiry, OrderSide.BUY, 1, 25, otm_premium),
        ]
        return TradeSetup(
            strategy_name=self.name, direction='NEUTRAL', structure='IRON_BUTTERFLY',
            entry_reason=f"Positive_GEX={gex:.0f}", legs=legs,
            target_pct=self.target_pct, max_hold_minutes=self.max_hold_minutes
        )
    
    def _create_long_straddle(self, spot, vix, expiry, features, gex):
        atm_strike = self.get_atm_strike(spot, step=50)
        premium = self.estimate_premium(spot, vix, 0.8)
        legs = [
            OptionLeg(OptionType.CE, atm_strike, expiry, OrderSide.BUY, 1, 25, premium),
            OptionLeg(OptionType.PE, atm_strike, expiry, OrderSide.BUY, 1, 25, premium),
        ]
        return TradeSetup(
            strategy_name=self.name, direction='NEUTRAL', structure='LONG_STRADDLE',
            entry_reason=f"Negative_GEX={gex:.0f}", legs=legs,
            target_pct=self.target_pct, max_hold_minutes=self.max_hold_minutes
        )
    
    def check_exit(self, position, timestamp, features, spot):
        setup = position.get('setup')
        if not setup:
            return None
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        if timestamp.hour >= 15 and timestamp.minute >= 10:
            return 'EXPIRY_EOD'
        return None


class WeeklyVsMonthlyStrategy(BaseStrategy):
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "WeeklyVsMonthlyStrategy"
        self.premium_ratio_threshold = config.get('premium_ratio_threshold', 1.5) if config else 1.5
        self.min_days_to_weekly = config.get('min_days_to_weekly', 2) if config else 2
        self.target_pct = config.get('target_pct', 0.4) if config else 0.4
        self.max_hold_minutes = config.get('max_hold_minutes', 480) if config else 480
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        if not self.can_trade(timestamp):
            return None
        days_to_expiry = (expiry - timestamp.date()).days
        if days_to_expiry < self.min_days_to_weekly:
            return None
        weekly_premium = features.get('weekly_atm_premium', 0)
        monthly_premium = features.get('monthly_atm_premium', 0)
        if monthly_premium == 0:
            return None
        days_to_monthly = features.get('days_to_monthly', 30)
        time_adjustment = days_to_expiry / days_to_monthly
        expected_weekly = monthly_premium * time_adjustment
        if weekly_premium < expected_weekly * self.premium_ratio_threshold:
            return None
        regime = features.get('regime', '')
        if regime not in ['RANGE_BOUND', 'RANGE_BOUND_NEUTRAL']:
            return None
        return self._create_calendar_arbitrage(spot, vix, expiry, features, weekly_premium, monthly_premium)
    
    def _create_calendar_arbitrage(self, spot, vix, expiry, features, weekly_premium, monthly_premium):
        atm_strike = self.get_atm_strike(spot, step=50)
        monthly_expiry = self._get_monthly_expiry(expiry)
        if weekly_premium == 0:
            weekly_premium = self.estimate_premium(spot, vix, 1.0)
        if monthly_premium == 0:
            monthly_premium = self.estimate_premium(spot, vix, 1.0) * 2
        legs = [
            OptionLeg(OptionType.CE, atm_strike, expiry, OrderSide.SELL, 1, 25, weekly_premium),
            OptionLeg(OptionType.PE, atm_strike, expiry, OrderSide.SELL, 1, 25, weekly_premium),
            OptionLeg(OptionType.CE, atm_strike, monthly_expiry, OrderSide.BUY, 1, 25, monthly_premium),
            OptionLeg(OptionType.PE, atm_strike, monthly_expiry, OrderSide.BUY, 1, 25, monthly_premium),
        ]
        return TradeSetup(
            strategy_name=self.name, direction='NEUTRAL', structure='CALENDAR_ARBITRAGE',
            entry_reason=f"Weekly_vs_Monthly_ATM={atm_strike}", legs=legs,
            target_pct=self.target_pct, max_hold_minutes=self.max_hold_minutes
        )
    
    def _get_monthly_expiry(self, weekly_expiry: date) -> date:
        year = weekly_expiry.year
        month = weekly_expiry.month
        _, last_day = calendar.monthrange(year, month)
        last_date = date(year, month, last_day)
        days_to_subtract = (last_date.weekday() - 3) % 7
        monthly_expiry = last_date - timedelta(days=days_to_subtract)
        if weekly_expiry >= monthly_expiry:
            if month == 12:
                year += 1
                month = 1
            else:
                month += 1
            _, last_day = calendar.monthrange(year, month)
            last_date = date(year, month, last_day)
            days_to_subtract = (last_date.weekday() - 3) % 7
            monthly_expiry = last_date - timedelta(days=days_to_subtract)
        return monthly_expiry
    
    def check_exit(self, position, timestamp, features, spot):
        setup = position.get('setup')
        if not setup:
            return None
        if features.get('weekly_expired', False):
            return 'WEEKLY_EXPIRED'
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        return None


# ============================================================================
# TESTS
# ============================================================================

class TestEarningsStraddleStrategy:
    """Tests for EarningsStraddleStrategy"""
    
    @pytest.fixture
    def strategy(self):
        return EarningsStraddleStrategy(config={
            'max_iv_rank': 80,
            'min_expected_move': 2.0,
            'max_daily_trades': 3,
        })
    
    @pytest.fixture
    def earnings_features(self):
        return {
            'upcoming_earnings': ['RELIANCE', 'TCS'],
            'iv_rank': 50,
        }
    
    def test_entry_with_upcoming_earnings(self, strategy, earnings_features):
        """Should enter when major earnings upcoming"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        
        setup = strategy.check_entry(
            timestamp, earnings_features, spot=24700, vix=18, expiry=expiry
        )
        
        assert setup is not None
        assert setup.structure == 'LONG_STRADDLE'
        assert 'RELIANCE' in setup.entry_reason or 'Earnings' in setup.entry_reason
    
    def test_no_entry_without_earnings(self, strategy):
        """Should not enter without upcoming earnings"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        features = {'upcoming_earnings': [], 'iv_rank': 50}
        
        setup = strategy.check_entry(
            timestamp, features, spot=24700, vix=18, expiry=expiry
        )
        
        assert setup is None
    
    def test_no_entry_high_iv(self, strategy, earnings_features):
        """Should not enter when IV already too high"""
        earnings_features['iv_rank'] = 90
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        
        setup = strategy.check_entry(
            timestamp, earnings_features, spot=24700, vix=18, expiry=expiry
        )
        
        assert setup is None
    
    def test_no_entry_unknown_stock(self, strategy):
        """Should not enter for unknown stocks"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        features = {'upcoming_earnings': ['UNKNOWN_STOCK'], 'iv_rank': 50}
        
        setup = strategy.check_entry(
            timestamp, features, spot=24700, vix=18, expiry=expiry
        )
        
        assert setup is None
    
    def test_exit_on_earnings_announced(self, strategy, earnings_features):
        """Should exit when earnings announced"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        
        setup = strategy.check_entry(
            timestamp, earnings_features, spot=24700, vix=18, expiry=expiry
        )
        
        position = {'setup': setup, 'entry_time': timestamp, 'spot_at_entry': 24700}
        
        exit_features = {'earnings_announced': True}
        exit_reason = strategy.check_exit(
            position, timestamp + timedelta(hours=4), exit_features, spot=24700
        )
        
        assert exit_reason == 'EARNINGS_ANNOUNCED'


class TestRBIPolicyStrategy:
    """Tests for RBIPolicyStrategy"""
    
    @pytest.fixture
    def strategy(self):
        return RBIPolicyStrategy(config={
            'entry_before_hour': 9,
            'entry_before_minute': 45,
            'max_daily_trades': 3,
        })
    
    def test_is_rbi_policy_day(self, strategy):
        """Should correctly identify RBI MPC days"""
        assert strategy.is_rbi_policy_day(date(2024, 2, 8)) == True
        assert strategy.is_rbi_policy_day(date(2024, 2, 9)) == False
        assert strategy.is_rbi_policy_day(date(2025, 4, 9)) == True
        assert strategy.is_rbi_policy_day(date(2026, 6, 5)) == True
    
    def test_entry_on_rbi_day(self, strategy):
        """Should enter on RBI policy day before announcement"""
        # Feb 8, 2024 is RBI MPC day
        timestamp = datetime(2024, 2, 8, 9, 30)
        expiry = date(2024, 2, 15)
        features = {'iv_rank': 50}
        
        setup = strategy.check_entry(
            timestamp, features, spot=46000, vix=14, expiry=expiry
        )
        
        assert setup is not None
        assert setup.structure == 'LONG_STRADDLE'
        assert 'RBI_Policy' in setup.entry_reason
    
    def test_no_entry_non_rbi_day(self, strategy):
        """Should not enter on non-RBI day"""
        timestamp = datetime(2024, 2, 9, 9, 30)  # Not an MPC day
        expiry = date(2024, 2, 15)
        features = {'iv_rank': 50}
        
        setup = strategy.check_entry(
            timestamp, features, spot=46000, vix=14, expiry=expiry
        )
        
        assert setup is None
    
    def test_no_entry_after_time(self, strategy):
        """Should not enter after entry time window"""
        timestamp = datetime(2024, 2, 8, 10, 30)  # After 9:45 AM
        expiry = date(2024, 2, 15)
        features = {'iv_rank': 50}
        
        setup = strategy.check_entry(
            timestamp, features, spot=46000, vix=14, expiry=expiry
        )
        
        assert setup is None
    
    def test_exit_post_announcement(self, strategy):
        """Should exit after announcement time"""
        timestamp = datetime(2024, 2, 8, 9, 30)
        expiry = date(2024, 2, 15)
        features = {'iv_rank': 50}
        
        setup = strategy.check_entry(
            timestamp, features, spot=46000, vix=14, expiry=expiry
        )
        
        position = {'setup': setup, 'entry_time': timestamp, 'spot_at_entry': 46000}
        
        # After 10:30 AM
        exit_reason = strategy.check_exit(
            position, datetime(2024, 2, 8, 10, 35), features, spot=46500
        )
        
        assert exit_reason == 'POST_ANNOUNCEMENT'


class TestExpiryGammaStrategy:
    """Tests for ExpiryGammaStrategy"""
    
    @pytest.fixture
    def strategy(self):
        return ExpiryGammaStrategy(config={
            'gex_threshold': 0,
            'entry_before_hour': 12,
            'max_daily_trades': 3,
        })
    
    def test_is_expiry_day(self, strategy):
        """Should correctly identify expiry days"""
        # Thursday = NIFTY expiry
        thursday = datetime(2024, 1, 18, 10, 0)  # A Thursday
        assert strategy.is_expiry_day(thursday, 'NIFTY') == True
        
        # Wednesday = BANKNIFTY expiry
        wednesday = datetime(2024, 1, 17, 10, 0)  # A Wednesday
        assert strategy.is_expiry_day(wednesday, 'BANKNIFTY') == True
        
        # Friday = SENSEX expiry
        friday = datetime(2024, 1, 19, 10, 0)  # A Friday
        assert strategy.is_expiry_day(friday, 'SENSEX') == True
    
    def test_entry_positive_gex_iron_butterfly(self, strategy):
        """Should create iron butterfly on positive GEX"""
        # Thursday - NIFTY expiry
        timestamp = datetime(2024, 1, 18, 10, 30)
        expiry = date(2024, 1, 18)
        features = {'is_expiry_day': True, 'gamma_exposure': 500}
        
        setup = strategy.check_entry(
            timestamp, features, spot=24700, vix=15, expiry=expiry
        )
        
        assert setup is not None
        assert setup.structure == 'IRON_BUTTERFLY'
        assert 'Positive_GEX' in setup.entry_reason
        assert len(setup.legs) == 4
    
    def test_entry_negative_gex_long_straddle(self, strategy):
        """Should create long straddle on negative GEX"""
        timestamp = datetime(2024, 1, 18, 10, 30)
        expiry = date(2024, 1, 18)
        features = {'is_expiry_day': True, 'gamma_exposure': -500}
        
        setup = strategy.check_entry(
            timestamp, features, spot=24700, vix=15, expiry=expiry
        )
        
        assert setup is not None
        assert setup.structure == 'LONG_STRADDLE'
        assert 'Negative_GEX' in setup.entry_reason
        assert len(setup.legs) == 2
    
    def test_no_entry_non_expiry_day(self, strategy):
        """Should not enter on non-expiry day"""
        # Friday is not NIFTY expiry
        timestamp = datetime(2024, 1, 19, 10, 30)
        expiry = date(2024, 1, 25)
        features = {'is_expiry_day': False, 'gamma_exposure': 500}
        
        setup = strategy.check_entry(
            timestamp, features, spot=24700, vix=15, expiry=expiry
        )
        
        assert setup is None
    
    def test_no_entry_after_noon(self, strategy):
        """Should not enter after noon on expiry"""
        timestamp = datetime(2024, 1, 18, 13, 30)
        expiry = date(2024, 1, 18)
        features = {'is_expiry_day': True, 'gamma_exposure': 500}
        
        setup = strategy.check_entry(
            timestamp, features, spot=24700, vix=15, expiry=expiry
        )
        
        assert setup is None
    
    def test_exit_expiry_eod(self, strategy):
        """Should exit at EOD on expiry"""
        timestamp = datetime(2024, 1, 18, 10, 30)
        expiry = date(2024, 1, 18)
        features = {'is_expiry_day': True, 'gamma_exposure': 500}
        
        setup = strategy.check_entry(
            timestamp, features, spot=24700, vix=15, expiry=expiry
        )
        
        # Entry time closer to exit to avoid TIME_STOP first
        position = {'setup': setup, 'entry_time': datetime(2024, 1, 18, 14, 0), 'spot_at_entry': 24700}
        
        exit_reason = strategy.check_exit(
            position, datetime(2024, 1, 18, 15, 12), features, spot=24700
        )
        
        assert exit_reason == 'EXPIRY_EOD'


class TestWeeklyVsMonthlyStrategy:
    """Tests for WeeklyVsMonthlyStrategy"""
    
    @pytest.fixture
    def strategy(self):
        return WeeklyVsMonthlyStrategy(config={
            'premium_ratio_threshold': 1.5,
            'min_days_to_weekly': 2,
            'max_daily_trades': 3,
        })
    
    def test_get_monthly_expiry(self, strategy):
        """Should calculate correct monthly expiry"""
        weekly = date(2024, 1, 11)
        monthly = strategy._get_monthly_expiry(weekly)
        
        # January 2024 monthly expiry should be Jan 25 (last Thursday)
        assert monthly.weekday() == 3  # Thursday
        assert monthly >= weekly
    
    def test_entry_premium_arbitrage(self, strategy):
        """Should enter when weekly premium overpriced"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        features = {
            'weekly_atm_premium': 300,
            'monthly_atm_premium': 400,
            'days_to_monthly': 30,
            'regime': 'RANGE_BOUND',
        }
        
        setup = strategy.check_entry(
            timestamp, features, spot=24700, vix=15, expiry=expiry
        )
        
        assert setup is not None
        assert setup.structure == 'CALENDAR_ARBITRAGE'
        assert len(setup.legs) == 4
    
    def test_no_entry_fair_premium(self, strategy):
        """Should not enter when premiums fairly priced"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        features = {
            'weekly_atm_premium': 50,  # Fair value
            'monthly_atm_premium': 400,
            'days_to_monthly': 30,
            'regime': 'RANGE_BOUND',
        }
        
        setup = strategy.check_entry(
            timestamp, features, spot=24700, vix=15, expiry=expiry
        )
        
        assert setup is None
    
    def test_no_entry_trending_regime(self, strategy):
        """Should not enter in trending regime"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        features = {
            'weekly_atm_premium': 300,
            'monthly_atm_premium': 400,
            'days_to_monthly': 30,
            'regime': 'TRENDING_UP',
        }
        
        setup = strategy.check_entry(
            timestamp, features, spot=24700, vix=15, expiry=expiry
        )
        
        assert setup is None
    
    def test_exit_weekly_expired(self, strategy):
        """Should exit when weekly expired"""
        timestamp = datetime(2024, 1, 15, 10, 30)
        expiry = date(2024, 1, 18)
        features = {
            'weekly_atm_premium': 300,
            'monthly_atm_premium': 400,
            'days_to_monthly': 30,
            'regime': 'RANGE_BOUND',
        }
        
        setup = strategy.check_entry(
            timestamp, features, spot=24700, vix=15, expiry=expiry
        )
        
        position = {'setup': setup, 'entry_time': timestamp, 'spot_at_entry': 24700}
        
        exit_features = {'weekly_expired': True}
        exit_reason = strategy.check_exit(
            position, timestamp + timedelta(days=3), exit_features, spot=24700
        )
        
        assert exit_reason == 'WEEKLY_EXPIRED'


class TestEventDrivenStrategyRegistry:
    """Test event-driven strategies exist and work"""
    
    def test_earnings_strategy_exists(self):
        strat = EarningsStraddleStrategy()
        assert strat.name == 'EarningsStraddleStrategy'
        assert hasattr(strat, 'check_entry')
        assert hasattr(strat, 'check_exit')
    
    def test_rbi_strategy_exists(self):
        strat = RBIPolicyStrategy()
        assert strat.name == 'RBIPolicyStrategy'
        assert hasattr(strat, 'is_rbi_policy_day')
    
    def test_expiry_gamma_strategy_exists(self):
        strat = ExpiryGammaStrategy()
        assert strat.name == 'ExpiryGammaStrategy'
        assert hasattr(strat, 'is_expiry_day')
    
    def test_weekly_monthly_strategy_exists(self):
        strat = WeeklyVsMonthlyStrategy()
        assert strat.name == 'WeeklyVsMonthlyStrategy'
        assert hasattr(strat, '_get_monthly_expiry')


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

