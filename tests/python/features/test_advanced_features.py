"""
MFT Trading System - Advanced Features Tests
=============================================

Tests for the new feature engineering modules:
- Microstructure features
- Options flow features
- Technical patterns
"""

import pytest
import sys
import os
import numpy as np
from pathlib import Path
from datetime import date

# Add project paths
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..')))

from ml.features.microstructure_features import (
    MicrostructureFeatures, Trade, Quote,
    create_trade_from_tick, create_quote_from_tick
)
from ml.features.options_flow_features import OptionsFlowFeatures
from ml.features.technical_patterns import TechnicalPatterns


# ============================================================================
# MICROSTRUCTURE FEATURES TESTS
# ============================================================================

class TestMicrostructureFeatures:
    """Test microstructure feature calculations"""
    
    @pytest.fixture
    def calculator(self):
        return MicrostructureFeatures(lookback=100)
    
    @pytest.fixture
    def sample_trades(self):
        """Generate sample trades"""
        trades = []
        for i in range(50):
            trades.append(Trade(
                timestamp=float(i),
                price=100 + np.random.randn() * 0.5,
                qty=np.random.randint(10, 100),
                is_buy=np.random.random() > 0.5,
                price_change=np.random.randn() * 0.1
            ))
        return trades
    
    @pytest.fixture
    def sample_quotes(self):
        """Generate sample quotes"""
        quotes = []
        for i in range(50):
            mid = 100 + np.random.randn() * 0.5
            spread = 0.05 + np.random.random() * 0.05
            quotes.append(Quote(
                timestamp=float(i),
                bid=mid - spread/2,
                ask=mid + spread/2,
                bid_qty=np.random.randint(100, 1000),
                ask_qty=np.random.randint(100, 1000)
            ))
        return quotes
    
    def test_order_flow_imbalance_balanced(self, calculator):
        """Balanced buy/sell should have OFI near 0"""
        trades = [
            Trade(0, 100, 100, True, 0),
            Trade(1, 100, 100, False, 0),
        ]
        
        ofi = calculator.calc_order_flow_imbalance(trades)
        assert abs(ofi) < 0.01
    
    def test_order_flow_imbalance_bullish(self, calculator):
        """All buys should have OFI = 1"""
        trades = [
            Trade(0, 100, 100, True, 0),
            Trade(1, 100, 100, True, 0),
        ]
        
        ofi = calculator.calc_order_flow_imbalance(trades)
        assert ofi == 1.0
    
    def test_order_flow_imbalance_bearish(self, calculator):
        """All sells should have OFI = -1"""
        trades = [
            Trade(0, 100, 100, False, 0),
            Trade(1, 100, 100, False, 0),
        ]
        
        ofi = calculator.calc_order_flow_imbalance(trades)
        assert ofi == -1.0
    
    def test_trade_flow_toxicity(self, calculator, sample_trades):
        """Toxicity should be between 0 and 1"""
        toxicity = calculator.calc_trade_flow_toxicity(sample_trades)
        assert 0 <= toxicity <= 1
    
    def test_price_impact(self, calculator, sample_trades):
        """Price impact should be non-negative"""
        impact = calculator.calc_price_impact(sample_trades)
        assert impact >= 0
    
    def test_spread_dynamics(self, calculator, sample_quotes):
        """Spread stats should be calculated"""
        stats = calculator.calc_spread_dynamics(sample_quotes)
        
        assert 'spread_mean' in stats
        assert 'spread_std' in stats
        assert 'spread_trend' in stats
        assert 'spread_zscore' in stats
        
        assert stats['spread_mean'] > 0
    
    def test_quote_imbalance_range(self, calculator, sample_quotes):
        """Quote imbalance should be in [-1, 1]"""
        imb = calculator.calc_quote_imbalance(sample_quotes)
        assert -1 <= imb <= 1
    
    def test_calc_all_features(self, calculator, sample_trades, sample_quotes):
        """All features should be calculated"""
        features = calculator.calc_all_features(sample_trades, sample_quotes)
        
        expected_features = [
            'ofi', 'ofi_weighted', 'trade_toxicity', 'kyle_lambda',
            'price_impact', 'quote_imbalance', 'depth_imbalance',
            'spread_zscore', 'spread_trend', 'trade_arrival_rate'
        ]
        
        for f in expected_features:
            assert f in features, f"Missing feature: {f}"
    
    def test_empty_data_handling(self, calculator):
        """Should handle empty data gracefully"""
        ofi = calculator.calc_order_flow_imbalance([])
        toxicity = calculator.calc_trade_flow_toxicity([])
        spread = calculator.calc_spread_dynamics([])
        
        assert ofi == 0.0
        assert toxicity == 0.0
        assert spread['spread_mean'] == 0.0


# ============================================================================
# OPTIONS FLOW FEATURES TESTS
# ============================================================================

class TestOptionsFlowFeatures:
    """Test options flow feature calculations"""
    
    @pytest.fixture
    def calculator(self):
        calc = OptionsFlowFeatures(spot=25000)
        calc.avg_call_volume = 1000
        calc.avg_put_volume = 1000
        return calc
    
    @pytest.fixture
    def sample_chain(self):
        """Generate sample option chain"""
        chain = {}
        spot = 25000
        strikes = [spot - 200, spot - 100, spot, spot + 100, spot + 200]
        
        for strike in strikes:
            chain[strike] = {
                'ce': {
                    'ltp': max(0, spot - strike + np.random.randn() * 10),
                    'volume': np.random.randint(500, 2000),
                    'oi': np.random.randint(10000, 50000),
                    'iv': 0.15 + np.random.random() * 0.05,
                    'gamma': 0.001 * np.exp(-((strike - spot) / 100) ** 2),
                },
                'pe': {
                    'ltp': max(0, strike - spot + np.random.randn() * 10),
                    'volume': np.random.randint(500, 2000),
                    'oi': np.random.randint(10000, 50000),
                    'iv': 0.15 + np.random.random() * 0.05,
                    'gamma': 0.001 * np.exp(-((strike - spot) / 100) ** 2),
                }
            }
        
        return chain
    
    def test_unusual_activity(self, calculator, sample_chain):
        """UOA should detect unusual volume"""
        calculator.update_chain(sample_chain)
        uoa = calculator.calc_unusual_options_activity()
        
        assert 'call_vol_ratio' in uoa
        assert 'put_vol_ratio' in uoa
        assert 'call_dominance' in uoa
        assert 0 <= uoa['call_dominance'] <= 1
    
    def test_gamma_exposure(self, calculator, sample_chain):
        """GEX should be calculated"""
        calculator.update_chain(sample_chain)
        gex = calculator.calc_gamma_exposure(25000)
        
        # GEX can be positive or negative
        assert isinstance(gex, float)
    
    def test_max_pain(self, calculator, sample_chain):
        """Max pain should be within strike range"""
        calculator.update_chain(sample_chain)
        max_pain = calculator.calc_max_pain()
        
        strikes = [float(s) for s in sample_chain.keys()]
        assert min(strikes) <= max_pain <= max(strikes)
    
    def test_max_pain_distance(self, calculator, sample_chain):
        """Max pain distance should be calculated"""
        calculator.update_chain(sample_chain)
        distance = calculator.calc_max_pain_distance()
        
        # Distance is percentage, should be relatively small
        assert -0.1 <= distance <= 0.1
    
    def test_iv_surface(self, calculator, sample_chain):
        """IV surface should be calculated"""
        calculator.update_chain(sample_chain)
        iv = calculator.calc_iv_surface_slope()
        
        assert 'put_skew' in iv
        assert 'call_skew' in iv
        assert 'atm_iv' in iv
        assert iv['atm_iv'] > 0
    
    def test_pcr(self, calculator, sample_chain):
        """PCR should be positive"""
        calculator.update_chain(sample_chain)
        pcr = calculator.calc_pcr()
        
        assert 'pcr_oi' in pcr
        assert 'pcr_volume' in pcr
        assert pcr['pcr_oi'] > 0
        assert pcr['pcr_volume'] > 0
    
    def test_calc_all_features(self, calculator, sample_chain):
        """All features should be calculated"""
        calculator.update_chain(sample_chain)
        features = calculator.calc_all_features(25000)
        
        expected_features = [
            'uoa_score', 'call_dominance', 'gex', 'max_pain_distance',
            'put_skew', 'call_skew', 'atm_iv', 'pcr'
        ]
        
        for f in expected_features:
            assert f in features, f"Missing feature: {f}"
    
    def test_empty_chain(self, calculator):
        """Should handle empty chain"""
        calculator.update_chain({})
        
        gex = calculator.calc_gamma_exposure()
        max_pain = calculator.calc_max_pain()
        pcr = calculator.calc_pcr()
        
        assert gex == 0.0
        assert pcr['pcr_oi'] == 1.0


# ============================================================================
# TECHNICAL PATTERNS TESTS
# ============================================================================

class TestTechnicalPatterns:
    """Test technical pattern detection"""
    
    @pytest.fixture
    def calculator(self):
        return TechnicalPatterns(lookback=100)
    
    @pytest.fixture
    def trending_prices(self):
        """Generate trending price data"""
        base = 100
        trend = np.linspace(0, 10, 50)
        noise = np.random.randn(50) * 0.5
        return list(base + trend + noise)
    
    @pytest.fixture
    def ranging_prices(self):
        """Generate ranging price data"""
        base = 100
        oscillation = np.sin(np.linspace(0, 4 * np.pi, 50)) * 2
        noise = np.random.randn(50) * 0.3
        return list(base + oscillation + noise)
    
    @pytest.fixture
    def sample_volumes(self):
        """Generate sample volumes"""
        return [np.random.randint(1000, 5000) for _ in range(50)]
    
    def test_orb_breakout_up(self, calculator, trending_prices):
        """Should detect upward breakout"""
        orb = calculator.detect_opening_range_breakout(trending_prices)
        
        assert 'orb_high' in orb
        assert 'orb_low' in orb
        assert 'breakout_up' in orb
        assert 'range_position' in orb
        
        # Trending up should have breakout_up or high range_position
        assert orb['breakout_up'] or orb['range_position'] > 0.5
    
    def test_orb_range_bound(self, calculator, ranging_prices):
        """Range-bound should not show breakout"""
        orb = calculator.detect_opening_range_breakout(ranging_prices)
        
        # Range position should be moderate
        assert 0.2 <= orb['range_position'] <= 0.8
    
    def test_support_resistance(self, calculator, ranging_prices):
        """Should detect S/R levels"""
        sr = calculator.detect_support_resistance(ranging_prices)
        
        assert 'nearest_support' in sr
        assert 'nearest_resistance' in sr
        assert sr['support_distance_pct'] >= 0
        assert sr['resistance_distance_pct'] >= 0
    
    def test_volume_profile(self, calculator, ranging_prices, sample_volumes):
        """Should calculate volume profile"""
        vp = calculator.detect_volume_profile(ranging_prices, sample_volumes)
        
        assert 'poc' in vp
        assert 'vah' in vp
        assert 'val' in vp
        assert vp['val'] <= vp['poc'] <= vp['vah']
    
    def test_vwap_bands(self, calculator):
        """Should calculate VWAP bands"""
        # Update with some bars
        for i in range(20):
            price = 100 + np.random.randn() * 0.5
            calculator.update_bar(price, price + 0.1, price - 0.1, price, 1000)
        
        vwap = calculator.calc_vwap_bands()
        
        assert 'vwap' in vwap
        assert 'vwap_zscore' in vwap
        assert vwap['vwap'] > 0
    
    def test_trend_exhaustion(self, calculator, trending_prices):
        """Should detect exhaustion signals"""
        exhaust = calculator.detect_trend_exhaustion(trending_prices)
        
        assert 'momentum_decay' in exhaust
        assert 'distribution_signal' in exhaust
        assert 'exhaustion_score' in exhaust
    
    def test_calc_all_features(self, calculator, ranging_prices, sample_volumes):
        """All features should be calculated"""
        features = calculator.calc_all_features(ranging_prices, sample_volumes)
        
        expected_features = [
            'orb_breakout_up', 'orb_breakout_down', 'orb_range_position',
            'sr_support_distance', 'sr_resistance_distance',
            'vwap_zscore', 'poc_distance'
        ]
        
        for f in expected_features:
            assert f in features, f"Missing feature: {f}"
    
    def test_reset_day(self, calculator):
        """Day reset should clear VWAP and ORB"""
        calculator.vwap = 100
        calculator.orb_high = 105
        calculator.orb_low = 95
        calculator.orb_set = True
        
        calculator.reset_day()
        
        assert calculator.vwap == 0.0
        assert calculator.orb_high == 0.0
        assert calculator.orb_low == 0.0
        assert calculator.orb_set == False
    
    def test_empty_data(self, calculator):
        """Should handle empty data"""
        orb = calculator.detect_opening_range_breakout([])
        sr = calculator.detect_support_resistance([])
        vp = calculator.detect_volume_profile([], [])
        
        assert orb['range_position'] == 0.5
        assert sr['sr_levels_count'] == 0
        assert vp['poc'] == 0.0


# ============================================================================
# INTEGRATION TESTS
# ============================================================================

class TestFeatureIntegration:
    """Test integration of all feature modules"""
    
    def test_feature_count(self):
        """Should produce expected number of features"""
        # Microstructure: 10 features
        micro = MicrostructureFeatures()
        micro_features = micro.calc_all_features([], [])
        assert len(micro_features) == 10
        
        # Options Flow: 8 features
        options = OptionsFlowFeatures(spot=25000)
        options_features = options.calc_all_features()
        assert len(options_features) == 8
        
        # Technical Patterns: 7 features
        tech = TechnicalPatterns()
        tech_features = tech.calc_all_features()
        assert len(tech_features) == 7
        
        # Total: 25 new features
        total = len(micro_features) + len(options_features) + len(tech_features)
        assert total == 25
    
    def test_features_are_numeric(self):
        """All features should be numeric"""
        micro = MicrostructureFeatures()
        options = OptionsFlowFeatures(spot=25000)
        tech = TechnicalPatterns()
        
        all_features = {
            **micro.calc_all_features([], []),
            **options.calc_all_features(),
            **tech.calc_all_features()
        }
        
        for name, value in all_features.items():
            assert isinstance(value, (int, float)), f"Feature {name} is not numeric: {type(value)}"
    
    def test_features_no_nan(self):
        """Features should not contain NaN"""
        micro = MicrostructureFeatures()
        options = OptionsFlowFeatures(spot=25000)
        tech = TechnicalPatterns()
        
        all_features = {
            **micro.calc_all_features([], []),
            **options.calc_all_features(),
            **tech.calc_all_features()
        }
        
        for name, value in all_features.items():
            assert not np.isnan(value), f"Feature {name} is NaN"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

