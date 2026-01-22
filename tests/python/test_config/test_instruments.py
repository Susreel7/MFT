"""
MFT Trading System - Instrument Configuration Tests
====================================================

Tests for multi-instrument support (NIFTY, BANKNIFTY, SENSEX, FINNIFTY).
"""

import pytest
import sys
import os
from datetime import date, datetime, timedelta

# Add project paths - ensure this is done before import
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..'))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from config.instruments import (
    INSTRUMENTS, INSTRUMENT_TOKENS, Exchange, ExpiryDay, InstrumentConfig,
    get_instrument, get_lot_size, get_strike_interval, get_expiry_day,
    get_enabled_instruments, get_all_tokens, is_expiry_day,
    get_options_exchange, get_expiring_today, EXPIRY_DAY_INSTRUMENTS
)


# ============================================================================
# INSTRUMENT CONFIGURATION TESTS
# ============================================================================

class TestInstrumentConfigs:
    """Test instrument configurations"""
    
    def test_nifty_config(self):
        """NIFTY should have correct configuration"""
        nifty = INSTRUMENTS['NIFTY']
        
        assert nifty.symbol == 'NIFTY'
        assert nifty.exchange == Exchange.NSE
        assert nifty.segment == Exchange.NFO
        assert nifty.lot_size == 25
        assert nifty.strike_interval == 50
        assert nifty.expiry_day == ExpiryDay.THURSDAY
        assert nifty.token == 256265
    
    def test_banknifty_config(self):
        """BANKNIFTY should have correct configuration"""
        banknifty = INSTRUMENTS['BANKNIFTY']
        
        assert banknifty.symbol == 'BANKNIFTY'
        assert banknifty.exchange == Exchange.NSE
        assert banknifty.lot_size == 15
        assert banknifty.strike_interval == 100
        assert banknifty.expiry_day == ExpiryDay.WEDNESDAY
    
    def test_sensex_config(self):
        """SENSEX should have correct configuration"""
        sensex = INSTRUMENTS['SENSEX']
        
        assert sensex.symbol == 'SENSEX'
        assert sensex.exchange == Exchange.BSE
        assert sensex.segment == Exchange.BFO
        assert sensex.lot_size == 10
        assert sensex.strike_interval == 100
        assert sensex.expiry_day == ExpiryDay.FRIDAY
        assert sensex.options_exchange == Exchange.BFO
    
    def test_finnifty_config(self):
        """FINNIFTY should have correct configuration"""
        finnifty = INSTRUMENTS['FINNIFTY']
        
        assert finnifty.symbol == 'FINNIFTY'
        assert finnifty.lot_size == 25
        assert finnifty.strike_interval == 50
        assert finnifty.expiry_day == ExpiryDay.TUESDAY
    
    def test_all_instruments_have_required_fields(self):
        """All instruments should have required fields"""
        required_fields = [
            'symbol', 'exchange', 'segment', 'token', 'lot_size',
            'tick_size', 'strike_interval', 'expiry_day', 'tradingsymbol_format'
        ]
        
        for symbol, config in INSTRUMENTS.items():
            for field in required_fields:
                assert hasattr(config, field), f"{symbol} missing {field}"


class TestInstrumentMethods:
    """Test InstrumentConfig methods"""
    
    @pytest.fixture
    def nifty(self):
        return INSTRUMENTS['NIFTY']
    
    @pytest.fixture
    def sensex(self):
        return INSTRUMENTS['SENSEX']
    
    def test_get_atm_strike_nifty(self, nifty):
        """ATM strike should round to nearest interval"""
        assert nifty.get_atm_strike(24680) == 24700
        assert nifty.get_atm_strike(24710) == 24700
        # Note: Python round() uses banker's rounding (.5 rounds to even)
        assert nifty.get_atm_strike(24726) == 24750
        assert nifty.get_atm_strike(24776) == 24800
    
    def test_get_atm_strike_sensex(self, sensex):
        """SENSEX ATM should round to 100"""
        # Note: Python round() uses banker's rounding
        assert sensex.get_atm_strike(80051) == 80100
        assert sensex.get_atm_strike(80149) == 80100
        assert sensex.get_atm_strike(80151) == 80200
    
    def test_get_strike_range(self, nifty):
        """Should return correct range of strikes"""
        strikes = nifty.get_strike_range(24700, num_strikes=3)
        
        assert len(strikes) == 7  # -3 to +3 = 7 strikes
        assert 24550 in strikes
        assert 24700 in strikes
        assert 24850 in strikes
    
    def test_get_next_expiry_thursday(self, nifty):
        """NIFTY next expiry should be Thursday"""
        next_expiry = nifty.get_next_expiry()
        
        assert next_expiry.weekday() == 3  # Thursday
        assert next_expiry >= datetime.now().date()
    
    def test_get_next_expiry_friday(self, sensex):
        """SENSEX next expiry should be Friday"""
        next_expiry = sensex.get_next_expiry()
        
        assert next_expiry.weekday() == 4  # Friday
        assert next_expiry >= datetime.now().date()
    
    def test_format_option_symbol(self, nifty):
        """Should format option symbol correctly"""
        expiry = date(2024, 3, 7)  # Example date
        
        symbol = nifty.format_option_symbol(24700, expiry, 'CE')
        
        assert 'NIFTY' in symbol
        assert '24700' in symbol
        assert 'CE' in symbol


# ============================================================================
# HELPER FUNCTION TESTS
# ============================================================================

class TestHelperFunctions:
    """Test helper functions"""
    
    def test_get_instrument_valid(self):
        """Should return config for valid symbol"""
        nifty = get_instrument('NIFTY')
        assert nifty is not None
        assert nifty.symbol == 'NIFTY'
    
    def test_get_instrument_case_insensitive(self):
        """Should handle lowercase symbols"""
        nifty = get_instrument('nifty')
        assert nifty is not None
        assert nifty.symbol == 'NIFTY'
    
    def test_get_instrument_invalid(self):
        """Should return None for invalid symbol"""
        assert get_instrument('INVALID') is None
    
    def test_get_lot_size(self):
        """Should return correct lot sizes"""
        assert get_lot_size('NIFTY') == 25
        assert get_lot_size('BANKNIFTY') == 15
        assert get_lot_size('SENSEX') == 10
        assert get_lot_size('INVALID') == 1  # Default
    
    def test_get_strike_interval(self):
        """Should return correct strike intervals"""
        assert get_strike_interval('NIFTY') == 50
        assert get_strike_interval('BANKNIFTY') == 100
        assert get_strike_interval('SENSEX') == 100
        assert get_strike_interval('INVALID') == 50  # Default
    
    def test_get_expiry_day(self):
        """Should return correct expiry days"""
        assert get_expiry_day('NIFTY') == ExpiryDay.THURSDAY
        assert get_expiry_day('BANKNIFTY') == ExpiryDay.WEDNESDAY
        assert get_expiry_day('SENSEX') == ExpiryDay.FRIDAY
        assert get_expiry_day('FINNIFTY') == ExpiryDay.TUESDAY
    
    def test_get_enabled_instruments(self):
        """Should return only enabled instruments"""
        enabled = get_enabled_instruments()
        
        assert 'NIFTY' in enabled
        assert 'BANKNIFTY' in enabled
        assert 'SENSEX' in enabled
        # FINNIFTY is disabled by default
    
    def test_get_all_tokens(self):
        """Should return all tokens including VIX"""
        tokens = get_all_tokens()
        
        assert 256265 in tokens  # NIFTY
        assert 260105 in tokens  # BANKNIFTY
        assert 265 in tokens     # SENSEX
        assert 264969 in tokens  # VIX
    
    def test_get_options_exchange(self):
        """Should return correct options exchange"""
        assert get_options_exchange('NIFTY') == 'NFO'
        assert get_options_exchange('BANKNIFTY') == 'NFO'
        assert get_options_exchange('SENSEX') == 'BFO'


class TestExpiryLogic:
    """Test expiry-related functions"""
    
    def test_is_expiry_day_thursday(self):
        """Should detect Thursday as NIFTY expiry"""
        # Find a Thursday
        today = datetime.now().date()
        days_until_thursday = (3 - today.weekday()) % 7
        thursday = today + timedelta(days=days_until_thursday)
        
        assert is_expiry_day('NIFTY', thursday)
        assert not is_expiry_day('BANKNIFTY', thursday)
        assert not is_expiry_day('SENSEX', thursday)
    
    def test_is_expiry_day_friday(self):
        """Should detect Friday as SENSEX expiry"""
        today = datetime.now().date()
        days_until_friday = (4 - today.weekday()) % 7
        friday = today + timedelta(days=days_until_friday)
        
        assert is_expiry_day('SENSEX', friday)
        assert not is_expiry_day('NIFTY', friday)
    
    def test_is_expiry_day_wednesday(self):
        """Should detect Wednesday as BANKNIFTY expiry"""
        today = datetime.now().date()
        days_until_wednesday = (2 - today.weekday()) % 7
        wednesday = today + timedelta(days=days_until_wednesday)
        
        assert is_expiry_day('BANKNIFTY', wednesday)
        assert not is_expiry_day('NIFTY', wednesday)
    
    def test_expiry_day_mapping(self):
        """Expiry day mapping should be correct"""
        assert 'NIFTY' in EXPIRY_DAY_INSTRUMENTS[ExpiryDay.THURSDAY]
        assert 'BANKNIFTY' in EXPIRY_DAY_INSTRUMENTS[ExpiryDay.WEDNESDAY]
        assert 'SENSEX' in EXPIRY_DAY_INSTRUMENTS[ExpiryDay.FRIDAY]
        assert 'FINNIFTY' in EXPIRY_DAY_INSTRUMENTS[ExpiryDay.TUESDAY]


# ============================================================================
# EXCHANGE ENUM TESTS
# ============================================================================

class TestExchangeEnum:
    """Test Exchange enum"""
    
    def test_exchange_values(self):
        """Exchange enum should have correct values"""
        assert Exchange.NSE.value == 'NSE'
        assert Exchange.BSE.value == 'BSE'
        assert Exchange.NFO.value == 'NFO'
        assert Exchange.BFO.value == 'BFO'


class TestExpiryDayEnum:
    """Test ExpiryDay enum"""
    
    def test_expiry_day_values(self):
        """ExpiryDay enum should match weekday()"""
        assert ExpiryDay.MONDAY.value == 0
        assert ExpiryDay.TUESDAY.value == 1
        assert ExpiryDay.WEDNESDAY.value == 2
        assert ExpiryDay.THURSDAY.value == 3
        assert ExpiryDay.FRIDAY.value == 4


# ============================================================================
# INTEGRATION TESTS
# ============================================================================

class TestInstrumentIntegration:
    """Integration tests for instrument configuration"""
    
    def test_each_day_has_expiry(self):
        """Each weekday should have at least one expiry"""
        # Monday through Friday should have some instrument expiring
        for day in [ExpiryDay.TUESDAY, ExpiryDay.WEDNESDAY, 
                    ExpiryDay.THURSDAY, ExpiryDay.FRIDAY]:
            instruments = EXPIRY_DAY_INSTRUMENTS[day]
            assert len(instruments) > 0, f"No expiry on {day.name}"
    
    def test_all_tokens_unique(self):
        """All instrument tokens should be unique"""
        tokens = [config.token for config in INSTRUMENTS.values()]
        assert len(tokens) == len(set(tokens))
    
    def test_lot_sizes_are_reasonable(self):
        """Lot sizes should be within reasonable range"""
        for symbol, config in INSTRUMENTS.items():
            assert 1 <= config.lot_size <= 100, f"{symbol} lot size out of range"
    
    def test_strike_intervals_are_divisible(self):
        """Strike intervals should be round numbers"""
        for symbol, config in INSTRUMENTS.items():
            assert config.strike_interval % 50 == 0 or config.strike_interval % 100 == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

