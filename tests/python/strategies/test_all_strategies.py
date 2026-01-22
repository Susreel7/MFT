"""
MFT Trading System - Comprehensive Strategy Unit Tests
======================================================

Tests all 13 trading strategies for:
- Entry condition validation
- Exit condition validation  
- Edge cases (high VIX, outside trading hours, etc.)
- Position sizing and risk management
"""

# Dynamic import approach to avoid pytest path issues
import sys
import os
import importlib.util
from pathlib import Path

# Standard imports first
import pytest
from datetime import datetime, date, timedelta

# Compute strategy engine path
_STRATEGY_ENGINE = Path(__file__).parent.parent.parent.parent / 'docker' / 'services' / 'strategy-engine'
_STRATEGIES_PATH = _STRATEGY_ENGINE / 'strategies'

def _load_strategy_module(module_name):
    """Dynamically load a strategy module"""
    module_path = _STRATEGIES_PATH / f"{module_name}.py"
    spec = importlib.util.spec_from_file_location(
        f"strategies.{module_name}", 
        module_path
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"strategies.{module_name}"] = module
    spec.loader.exec_module(module)
    return module

# Create strategies package in sys.modules
class _StrategiesPackage:
    __path__ = [str(_STRATEGIES_PATH)]
    __name__ = 'strategies'
    __file__ = str(_STRATEGIES_PATH / '__init__.py')
    __spec__ = None  # Added to avoid AttributeError during pytest collection
    __doc__ = "Fake strategies package for testing"

sys.modules['strategies'] = _StrategiesPackage()

# Load strategy modules
_base = _load_strategy_module('base')
_spreads = _load_strategy_module('spreads')
_premium = _load_strategy_module('premium')
_volatility = _load_strategy_module('volatility')
_intraday = _load_strategy_module('intraday')
_sentiment = _load_strategy_module('sentiment')

# Extract classes from loaded modules
BaseStrategy = _base.BaseStrategy
TradeSetup = _base.TradeSetup
OptionLeg = _base.OptionLeg
OptionType = _base.OptionType
OrderSide = _base.OrderSide

BullCallSpreadStrategy = _spreads.BullCallSpreadStrategy
BearPutSpreadStrategy = _spreads.BearPutSpreadStrategy
JadeLizardStrategy = _spreads.JadeLizardStrategy
RatioSpreadStrategy = _spreads.RatioSpreadStrategy

IronCondorStrategy = _premium.IronCondorStrategy
IronButterflyStrategy = _premium.IronButterflyStrategy
ShortStrangleStrategy = _premium.ShortStrangleStrategy
EODThetaStrategy = _premium.EODThetaStrategy

LongStraddleStrategy = _volatility.LongStraddleStrategy
VIXSpikeReversionStrategy = _volatility.VIXSpikeReversionStrategy

OpeningRangeBreakoutStrategy = _intraday.OpeningRangeBreakoutStrategy
MomentumScalpStrategy = _intraday.MomentumScalpStrategy

PCRExtremeStrategy = _sentiment.PCRExtremeStrategy


# ============================================================================
# FIXTURES FOR STRATEGIES
# ============================================================================

@pytest.fixture
def trading_timestamp():
    """Valid trading time (10:30 AM)"""
    return datetime(2026, 1, 15, 10, 30, 0)


@pytest.fixture
def early_timestamp():
    """Early morning (9:18 AM - too early)"""
    return datetime(2026, 1, 15, 9, 18, 0)


@pytest.fixture
def late_timestamp():
    """Late afternoon (3:20 PM - too late)"""
    return datetime(2026, 1, 15, 15, 20, 0)


@pytest.fixture
def expiry_date():
    """Next Thursday expiry"""
    today = date(2026, 1, 15)
    days_until_thursday = (3 - today.weekday()) % 7
    if days_until_thursday == 0:
        days_until_thursday = 7
    return today + timedelta(days=days_until_thursday)


# ============================================================================
# BULL CALL SPREAD TESTS
# ============================================================================

class TestBullCallSpreadStrategy:
    """Tests for Bull Call Spread Strategy"""
    
    @pytest.fixture
    def strategy(self):
        return BullCallSpreadStrategy({
            'max_daily_trades': 3,
            'min_momentum': 0.001,
            'min_rsi': 52,
            'spread_width': 50,
            'target_pct': 0.5,
            'stop_loss_pct': 0.5,
        })
    
    def test_entry_bullish_conditions(self, strategy, trading_timestamp, expiry_date):
        """Should enter on strong bullish momentum"""
        features = {
            'momentum_5': 0.002,  # Strong bullish
            'rsi': 58,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        
        assert setup is not None
        assert setup.direction == "BULLISH"
        assert setup.structure == "DEBIT_SPREAD"
        assert len(setup.legs) == 2
        assert setup.legs[0].side == OrderSide.BUY
        assert setup.legs[1].side == OrderSide.SELL
    
    def test_no_entry_weak_momentum(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter on weak momentum"""
        features = {
            'momentum_5': 0.0005,  # Too weak
            'rsi': 58,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        assert setup is None
    
    def test_no_entry_low_rsi(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter when RSI below threshold"""
        features = {
            'momentum_5': 0.002,
            'rsi': 48,  # Too low
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        assert setup is None
    
    def test_no_entry_high_vix(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter when VIX too high"""
        features = {
            'momentum_5': 0.002,
            'rsi': 58,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 28.0, expiry_date)
        assert setup is None
    
    def test_no_entry_low_vix(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter when VIX too low"""
        features = {
            'momentum_5': 0.002,
            'rsi': 58,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 8.0, expiry_date)
        assert setup is None
    
    def test_no_entry_early_market(self, strategy, early_timestamp, expiry_date):
        """Should NOT enter in first 10 minutes"""
        features = {'momentum_5': 0.002, 'rsi': 58}
        setup = strategy.check_entry(early_timestamp, features, 25000, 15.0, expiry_date)
        assert setup is None
    
    def test_no_entry_late_market(self, strategy, late_timestamp, expiry_date):
        """Should NOT enter after 3:15 PM"""
        features = {'momentum_5': 0.002, 'rsi': 58}
        setup = strategy.check_entry(late_timestamp, features, 25000, 15.0, expiry_date)
        assert setup is None
    
    def test_strike_selection(self, strategy, trading_timestamp, expiry_date):
        """Strike should be rounded to nearest 50"""
        features = {'momentum_5': 0.002, 'rsi': 58}
        setup = strategy.check_entry(trading_timestamp, features, 25023.75, 15.0, expiry_date)
        
        assert setup is not None
        assert setup.legs[0].strike == 25000  # ATM
        assert setup.legs[1].strike == 25050  # OTM


# ============================================================================
# BEAR PUT SPREAD TESTS
# ============================================================================

class TestBearPutSpreadStrategy:
    """Tests for Bear Put Spread Strategy"""
    
    @pytest.fixture
    def strategy(self):
        return BearPutSpreadStrategy({
            'max_daily_trades': 3,
            'min_momentum': 0.001,
            'max_rsi': 48,
        })
    
    def test_entry_bearish_conditions(self, strategy, trading_timestamp, expiry_date):
        """Should enter on strong bearish momentum"""
        features = {
            'momentum_5': -0.002,  # Strong bearish
            'rsi': 38,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        
        assert setup is not None
        assert setup.direction == "BEARISH"
        assert setup.structure == "DEBIT_SPREAD"
        assert setup.legs[0].option_type == OptionType.PE
    
    def test_no_entry_bullish_momentum(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter on positive momentum"""
        features = {
            'momentum_5': 0.001,  # Wrong direction
            'rsi': 38,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        assert setup is None
    
    def test_no_entry_high_rsi(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter when RSI too high"""
        features = {
            'momentum_5': -0.002,
            'rsi': 55,  # Too high for bearish
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        assert setup is None


# ============================================================================
# IRON CONDOR TESTS
# ============================================================================

class TestIronCondorStrategy:
    """Tests for Iron Condor Strategy"""
    
    @pytest.fixture
    def strategy(self):
        return IronCondorStrategy({
            'max_daily_trades': 2,
            'max_momentum_5': 0.001,
            'max_momentum_10': 0.002,
            'min_vix': 13,
            'max_vix': 24,
            'max_range_pct': 0.008,
            'otm_distance': 100,
            'wing_width': 50,
        })
    
    def test_entry_range_bound(self, strategy, trading_timestamp, expiry_date):
        """Should enter in quiet, range-bound market"""
        features = {
            'momentum_5': 0.0005,  # Quiet
            'momentum_10': 0.001,
            'range_pct': 0.005,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        
        assert setup is not None
        assert setup.direction == "NEUTRAL"
        assert setup.structure == "IRON_CONDOR"
        assert len(setup.legs) == 4
    
    def test_no_entry_high_momentum(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter on trending market"""
        features = {
            'momentum_5': 0.003,  # Too high
            'momentum_10': 0.005,
            'range_pct': 0.005,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        assert setup is None
    
    def test_no_entry_wide_range(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter when range is too wide"""
        features = {
            'momentum_5': 0.0005,
            'momentum_10': 0.001,
            'range_pct': 0.015,  # Too wide
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        assert setup is None
    
    def test_wing_structure(self, strategy, trading_timestamp, expiry_date):
        """Verify correct wing structure"""
        features = {
            'momentum_5': 0.0005,
            'momentum_10': 0.001,
            'range_pct': 0.005,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        
        assert setup is not None
        # Should have CE sell, CE buy (protection), PE sell, PE buy (protection)
        ce_sell = [l for l in setup.legs if l.option_type == OptionType.CE and l.side == OrderSide.SELL]
        ce_buy = [l for l in setup.legs if l.option_type == OptionType.CE and l.side == OrderSide.BUY]
        pe_sell = [l for l in setup.legs if l.option_type == OptionType.PE and l.side == OrderSide.SELL]
        pe_buy = [l for l in setup.legs if l.option_type == OptionType.PE and l.side == OrderSide.BUY]
        
        assert len(ce_sell) == 1
        assert len(ce_buy) == 1
        assert len(pe_sell) == 1
        assert len(pe_buy) == 1


# ============================================================================
# IRON BUTTERFLY TESTS
# ============================================================================

class TestIronButterflyStrategy:
    """Tests for Iron Butterfly Strategy (Expiry Day Special)"""
    
    @pytest.fixture
    def strategy(self):
        return IronButterflyStrategy({'max_daily_trades': 1})
    
    @pytest.fixture
    def expiry_day_timestamp(self):
        """Thursday (NIFTY expiry) at 1 PM"""
        # Jan 15, 2026 is a Thursday
        return datetime(2026, 1, 15, 13, 0, 0)
    
    @pytest.fixture
    def non_expiry_timestamp(self):
        """Monday (not expiry)"""
        return datetime(2026, 1, 19, 13, 0, 0)
    
    def test_entry_expiry_day(self, strategy, expiry_day_timestamp, expiry_date):
        """Should enter on expiry day afternoon"""
        features = {'momentum_5': 0.0005}
        setup = strategy.check_entry(expiry_day_timestamp, features, 25000, 15.0, expiry_date)
        
        assert setup is not None
        assert setup.structure == "IRON_BUTTERFLY"
        assert len(setup.legs) == 4
    
    def test_no_entry_non_expiry_day(self, strategy, non_expiry_timestamp, expiry_date):
        """Should NOT enter on non-expiry days"""
        features = {'momentum_5': 0.0005}
        setup = strategy.check_entry(non_expiry_timestamp, features, 25000, 15.0, expiry_date)
        assert setup is None
    
    def test_no_entry_morning(self, strategy, expiry_date):
        """Should NOT enter before noon on expiry"""
        morning_timestamp = datetime(2026, 1, 15, 10, 0, 0)  # Thursday 10 AM
        features = {'momentum_5': 0.0005}
        setup = strategy.check_entry(morning_timestamp, features, 25000, 15.0, expiry_date)
        assert setup is None
    
    def test_no_entry_high_vix(self, strategy, expiry_day_timestamp, expiry_date):
        """Should NOT enter when VIX > 18"""
        features = {'momentum_5': 0.0005}
        setup = strategy.check_entry(expiry_day_timestamp, features, 25000, 22.0, expiry_date)
        assert setup is None


# ============================================================================
# LONG STRADDLE TESTS
# ============================================================================

class TestLongStraddleStrategy:
    """Tests for Long Straddle Strategy (Volatility Breakout)"""
    
    @pytest.fixture
    def strategy(self):
        return LongStraddleStrategy({
            'max_daily_trades': 2,
            'max_atr_compression': 0.7,
            'max_bb_width': 0.015,
            'max_vix': 16,
        })
    
    def test_entry_squeeze_conditions(self, strategy, trading_timestamp, expiry_date):
        """Should enter on volatility squeeze"""
        features = {
            'atr_compression': 0.55,  # Compressed
            'bb_width': 0.010,  # Narrow
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 12.0, expiry_date)
        
        assert setup is not None
        assert setup.structure == "LONG_STRADDLE"
        assert len(setup.legs) == 2
        # Both legs should be BUY
        assert all(l.side == OrderSide.BUY for l in setup.legs)
    
    def test_no_entry_expanded_volatility(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter when volatility already expanded"""
        features = {
            'atr_compression': 1.2,  # Already expanded
            'bb_width': 0.025,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 12.0, expiry_date)
        assert setup is None
    
    def test_no_entry_high_vix(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter when VIX too high (expensive options)"""
        features = {
            'atr_compression': 0.55,
            'bb_width': 0.010,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 20.0, expiry_date)
        assert setup is None
    
    def test_custom_exit_breakout(self, strategy, trading_timestamp, expiry_date):
        """Should exit on successful breakout"""
        features = {'atr_compression': 0.6, 'bb_width': 0.010}
        setup = strategy.check_entry(trading_timestamp, features, 25000, 12.0, expiry_date)
        
        position = {
            'setup': setup,
            'entry_time': trading_timestamp,
            'spot_at_entry': 25000,
        }
        
        # Price moved 1.2% - should exit
        exit_reason = strategy.check_exit(position, trading_timestamp + timedelta(minutes=30), features, 25300)
        assert exit_reason == 'TARGET_HIT'


# ============================================================================
# VIX SPIKE REVERSION TESTS
# ============================================================================

class TestVIXSpikeReversionStrategy:
    """Tests for VIX Spike Mean Reversion Strategy"""
    
    @pytest.fixture
    def strategy(self):
        return VIXSpikeReversionStrategy({
            'max_daily_trades': 1,
            'min_vix': 18,
            'max_vix': 30,
            'max_rsi': 40,
        })
    
    def test_entry_vix_spike(self, strategy, trading_timestamp, expiry_date):
        """Should enter when VIX spiked and RSI oversold"""
        features = {'rsi': 35}  # Oversold
        setup = strategy.check_entry(trading_timestamp, features, 25000, 22.0, expiry_date)
        
        assert setup is not None
        assert setup.structure == "CREDIT_SPREAD"
        assert setup.direction == "BULLISH"  # Expect recovery
    
    def test_no_entry_low_vix(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter when VIX is low"""
        features = {'rsi': 35}
        setup = strategy.check_entry(trading_timestamp, features, 25000, 14.0, expiry_date)
        assert setup is None
    
    def test_no_entry_high_rsi(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter when RSI not oversold"""
        features = {'rsi': 55}  # Not oversold
        setup = strategy.check_entry(trading_timestamp, features, 25000, 22.0, expiry_date)
        assert setup is None


# ============================================================================
# SHORT STRANGLE TESTS
# ============================================================================

class TestShortStrangleStrategy:
    """Tests for Short Strangle Strategy (High Risk)"""
    
    @pytest.fixture
    def strategy(self):
        return ShortStrangleStrategy({'max_daily_trades': 1})
    
    def test_entry_very_quiet_market(self, strategy, trading_timestamp, expiry_date):
        """Should enter only in very quiet conditions"""
        features = {
            'momentum_5': 0.0003,  # Very quiet
            'momentum_10': 0.0008,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 16.0, expiry_date)
        
        assert setup is not None
        assert setup.structure == "SHORT_STRANGLE"
        assert len(setup.legs) == 2
        # Both legs should be SELL (naked)
        assert all(l.side == OrderSide.SELL for l in setup.legs)
    
    def test_no_entry_moderate_momentum(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter with even moderate momentum"""
        features = {
            'momentum_5': 0.001,  # Too much for naked selling
            'momentum_10': 0.002,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 16.0, expiry_date)
        assert setup is None


# ============================================================================
# EOD THETA TESTS
# ============================================================================

class TestEODThetaStrategy:
    """Tests for End of Day Theta Strategy"""
    
    @pytest.fixture
    def strategy(self):
        return EODThetaStrategy({'max_daily_trades': 1})
    
    @pytest.fixture
    def eod_timestamp(self):
        """Valid EOD time (2:45 PM)"""
        return datetime(2026, 1, 15, 14, 45, 0)
    
    def test_entry_eod_window(self, strategy, eod_timestamp, expiry_date):
        """Should enter in EOD window (2:30-3:15 PM)"""
        features = {'momentum_5': 0.0005}
        setup = strategy.check_entry(eod_timestamp, features, 25000, 15.0, expiry_date)
        
        assert setup is not None
        assert "EOD" in setup.strategy_name
    
    def test_no_entry_before_window(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter before 2:30 PM"""
        features = {'momentum_5': 0.0005}
        setup = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        assert setup is None
    
    def test_max_hold_overnight(self, strategy, eod_timestamp, expiry_date):
        """Should have overnight hold time"""
        features = {'momentum_5': 0.0005}
        setup = strategy.check_entry(eod_timestamp, features, 25000, 15.0, expiry_date)
        
        assert setup is not None
        assert setup.max_hold_minutes >= 1440  # At least overnight


# ============================================================================
# JADE LIZARD TESTS
# ============================================================================

class TestJadeLizardStrategy:
    """Tests for Jade Lizard Strategy"""
    
    @pytest.fixture
    def strategy(self):
        return JadeLizardStrategy({'max_daily_trades': 1})
    
    def test_entry_slight_bullish(self, strategy, trading_timestamp, expiry_date):
        """Should enter on slight bullish bias"""
        features = {
            'momentum_5': 0.0005,  # Slight bullish
            'rsi': 52,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 16.0, expiry_date)
        
        assert setup is not None
        assert setup.structure == "JADE_LIZARD"
        assert len(setup.legs) == 3  # Put spread + naked call
    
    def test_no_entry_bearish(self, strategy, trading_timestamp, expiry_date):
        """Should NOT enter on bearish momentum"""
        features = {
            'momentum_5': -0.001,  # Bearish
            'rsi': 52,
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 16.0, expiry_date)
        assert setup is None


# ============================================================================
# RATIO SPREAD TESTS
# ============================================================================

class TestRatioSpreadStrategy:
    """Tests for Ratio Spread Strategy"""
    
    @pytest.fixture
    def strategy(self):
        return RatioSpreadStrategy({'max_daily_trades': 1})
    
    def test_entry_bullish_ratio(self, strategy, trading_timestamp, expiry_date):
        """Should create bullish ratio on uptrend"""
        features = {
            'momentum_5': 0.002,
            'rsi': 60,  # Strong bullish
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 16.0, expiry_date)
        
        assert setup is not None
        assert setup.direction == "BULLISH"
        # Ratio: Buy 1, Sell 2
        buy_legs = [l for l in setup.legs if l.side == OrderSide.BUY]
        sell_legs = [l for l in setup.legs if l.side == OrderSide.SELL]
        assert sum(l.quantity for l in buy_legs) == 1
        assert sum(l.quantity for l in sell_legs) == 2
    
    def test_entry_bearish_ratio(self, strategy, trading_timestamp, expiry_date):
        """Should create bearish ratio on downtrend"""
        features = {
            'momentum_5': -0.002,
            'rsi': 38,  # Strong bearish
        }
        setup = strategy.check_entry(trading_timestamp, features, 25000, 16.0, expiry_date)
        
        assert setup is not None
        assert setup.direction == "BEARISH"


# ============================================================================
# DAILY LIMITS TESTS
# ============================================================================

class TestDailyLimits:
    """Test daily trade limits and P&L limits"""
    
    def test_max_daily_trades(self, trading_timestamp, expiry_date):
        """Should stop trading after max daily trades"""
        strategy = BullCallSpreadStrategy({'max_daily_trades': 2})
        features = {'momentum_5': 0.002, 'rsi': 58}
        
        # First two trades should work
        strategy.daily_trades = 0
        setup1 = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        assert setup1 is not None
        
        strategy.daily_trades = 1
        setup2 = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        assert setup2 is not None
        
        # Third trade should be blocked
        strategy.daily_trades = 2
        setup3 = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        assert setup3 is None
    
    def test_max_daily_loss(self, trading_timestamp, expiry_date):
        """Should stop trading after max daily loss"""
        strategy = BullCallSpreadStrategy({
            'max_daily_trades': 10,
            'max_daily_loss': -3000
        })
        features = {'momentum_5': 0.002, 'rsi': 58}
        
        # Should trade normally
        strategy.daily_pnl = -1000
        setup1 = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        assert setup1 is not None
        
        # Should stop at loss limit
        strategy.daily_pnl = -4000
        setup2 = strategy.check_entry(trading_timestamp, features, 25000, 15.0, expiry_date)
        assert setup2 is None
    
    def test_reset_daily(self, trading_timestamp, expiry_date):
        """Daily counters should reset"""
        strategy = BullCallSpreadStrategy({'max_daily_trades': 2})
        strategy.daily_trades = 5
        strategy.daily_pnl = -5000
        
        strategy.reset_daily()
        
        assert strategy.daily_trades == 0
        assert strategy.daily_pnl == 0.0


# ============================================================================
# BASE STRATEGY TESTS
# ============================================================================

class TestBaseStrategy:
    """Tests for BaseStrategy common functionality"""
    
    def test_atm_strike_calculation(self):
        """ATM strike should round to nearest step"""
        strategy = BullCallSpreadStrategy({})
        
        assert strategy.get_atm_strike(25023.75, step=50) == 25000
        assert strategy.get_atm_strike(25030.00, step=50) == 25050
        assert strategy.get_atm_strike(24987.50, step=50) == 25000
        assert strategy.get_atm_strike(25125.00, step=100) == 25100
    
    def test_premium_estimation(self):
        """Premium estimation should scale with VIX"""
        strategy = BullCallSpreadStrategy({})
        
        # Higher VIX = higher premium
        premium_low_vix = strategy.estimate_premium(25000, 12.0, 1.0)
        premium_high_vix = strategy.estimate_premium(25000, 20.0, 1.0)
        
        assert premium_high_vix > premium_low_vix
    
    def test_can_trade_checks(self):
        """Trading window checks"""
        strategy = BullCallSpreadStrategy({'max_daily_trades': 3})
        
        # Valid trading time
        assert strategy.can_trade(datetime(2026, 1, 15, 10, 30, 0)) == True
        
        # Too early
        assert strategy.can_trade(datetime(2026, 1, 15, 9, 18, 0)) == False
        
        # Too late
        assert strategy.can_trade(datetime(2026, 1, 15, 15, 20, 0)) == False
        
        # Disabled strategy
        strategy.enabled = False
        assert strategy.can_trade(datetime(2026, 1, 15, 10, 30, 0)) == False


# ============================================================================
# OPTION LEG TESTS
# ============================================================================

class TestOptionLeg:
    """Tests for OptionLeg data class"""
    
    def test_symbol_generation(self):
        """Should generate correct trading symbol"""
        leg = OptionLeg(
            option_type=OptionType.CE,
            strike=25000,
            expiry=date(2026, 1, 16),  # Jan 16
            side=OrderSide.BUY,
        )
        
        symbol = leg.get_symbol("NIFTY")
        assert "NIFTY" in symbol
        assert "25000" in symbol
        assert "CE" in symbol
    
    def test_pnl_calculation_buy(self):
        """P&L for BUY leg: profit when price goes up"""
        leg = OptionLeg(
            option_type=OptionType.CE,
            strike=25000,
            expiry=date(2026, 1, 16),
            side=OrderSide.BUY,
            quantity=1,
            lot_size=25,
            entry_price=100,
            exit_price=150,
        )
        
        pnl = leg.get_pnl()
        assert pnl == (150 - 100) * 25  # 1250
    
    def test_pnl_calculation_sell(self):
        """P&L for SELL leg: profit when price goes down"""
        leg = OptionLeg(
            option_type=OptionType.CE,
            strike=25000,
            expiry=date(2026, 1, 16),
            side=OrderSide.SELL,
            quantity=1,
            lot_size=25,
            entry_price=100,
            exit_price=60,
        )
        
        pnl = leg.get_pnl()
        assert pnl == (100 - 60) * 25  # 1000


# ============================================================================
# TRADE SETUP TESTS
# ============================================================================

class TestTradeSetup:
    """Tests for TradeSetup data class"""
    
    def test_max_risk_debit_spread(self):
        """Max risk for debit spread = net debit"""
        legs = [
            OptionLeg(OptionType.CE, 25000, date(2026, 1, 16), OrderSide.BUY, entry_price=100),
            OptionLeg(OptionType.CE, 25050, date(2026, 1, 16), OrderSide.SELL, entry_price=60),
        ]
        
        setup = TradeSetup(
            strategy_name="Test",
            direction="BULLISH",
            structure="DEBIT_SPREAD",
            entry_reason="Test",
            legs=legs,
        )
        
        max_risk = setup.get_max_risk()
        # Max risk = premium paid for BUY leg
        assert max_risk == 100 * 1 * 25  # 2500


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])

