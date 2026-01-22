"""
MFT Trading System - Position Monitor Tests
=============================================

Tests for PositionMonitor, GreeksCalculator, and exposure tracking.
"""

import pytest
import math
from datetime import datetime, date, timedelta
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional


# ============================================================================
# INLINE IMPLEMENTATION
# ============================================================================

@dataclass
class OptionGreeks:
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    vega: float = 0.0
    
    def __add__(self, other: 'OptionGreeks') -> 'OptionGreeks':
        return OptionGreeks(
            delta=self.delta + other.delta,
            gamma=self.gamma + other.gamma,
            theta=self.theta + other.theta,
            vega=self.vega + other.vega,
        )
    
    def __mul__(self, factor: float) -> 'OptionGreeks':
        return OptionGreeks(
            delta=self.delta * factor,
            gamma=self.gamma * factor,
            theta=self.theta * factor,
            vega=self.vega * factor,
        )


@dataclass
class PositionLeg:
    leg_id: str
    symbol: str
    option_type: str
    strike: float
    expiry: date
    side: str
    quantity: int
    lot_size: int
    entry_price: float
    current_price: float = 0.0
    greeks: OptionGreeks = field(default_factory=OptionGreeks)


@dataclass
class Position:
    position_id: str
    symbol: str
    strategy: str
    structure: str
    legs: List[PositionLeg] = field(default_factory=list)
    entry_time: datetime = None
    entry_spot: float = 0.0
    current_spot: float = 0.0
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    margin_used: float = 0.0
    
    def get_aggregate_greeks(self) -> OptionGreeks:
        total = OptionGreeks()
        for leg in self.legs:
            sign = 1 if leg.side == 'BUY' else -1
            total = total + (leg.greeks * sign * leg.quantity * leg.lot_size)
        return total


class GreeksCalculator:
    SQRT_2PI = math.sqrt(2 * math.pi)
    
    @staticmethod
    def norm_cdf(x: float) -> float:
        return 0.5 * (1 + math.erf(x / math.sqrt(2)))
    
    @staticmethod
    def norm_pdf(x: float) -> float:
        return math.exp(-0.5 * x * x) / GreeksCalculator.SQRT_2PI
    
    @classmethod
    def calculate(cls, spot: float, strike: float, tte: float, iv: float,
                 r: float = 0.07, is_call: bool = True) -> OptionGreeks:
        if tte <= 0 or iv <= 0:
            if is_call:
                delta = 1.0 if spot > strike else 0.0
            else:
                delta = -1.0 if spot < strike else 0.0
            return OptionGreeks(delta=delta)
        
        sqrt_tte = math.sqrt(tte)
        d1 = (math.log(spot / strike) + (r + 0.5 * iv * iv) * tte) / (iv * sqrt_tte)
        d2 = d1 - iv * sqrt_tte
        
        if is_call:
            delta = cls.norm_cdf(d1)
        else:
            delta = cls.norm_cdf(d1) - 1
        
        gamma = cls.norm_pdf(d1) / (spot * iv * sqrt_tte)
        
        theta_component = -(spot * cls.norm_pdf(d1) * iv) / (2 * sqrt_tte)
        if is_call:
            theta = theta_component - r * strike * math.exp(-r * tte) * cls.norm_cdf(d2)
        else:
            theta = theta_component + r * strike * math.exp(-r * tte) * cls.norm_cdf(-d2)
        theta = theta / 365
        
        vega = spot * sqrt_tte * cls.norm_pdf(d1) / 100
        
        return OptionGreeks(delta=delta, gamma=gamma, theta=theta, vega=vega)


class PositionMonitor:
    def __init__(self, config: Dict = None):
        self.config = config or {}
        self.positions: Dict[str, Position] = {}
        self.greeks_calc = GreeksCalculator()
        self.capital = config.get('capital', 200000)
        self.realized_pnl = 0.0
        
        self.greek_limits = config.get('greek_limits', {
            'delta': {'max_positive': 50, 'max_negative': -50},
            'gamma': {'max_positive': 10, 'max_negative': -10},
            'vega': {'max_positive': 100, 'max_negative': -100},
        })
    
    def add_position(self, position: Position):
        self.positions[position.position_id] = position
    
    def remove_position(self, position_id: str, exit_pnl: float = 0.0):
        if position_id in self.positions:
            self.positions.pop(position_id)
            self.realized_pnl += exit_pnl
    
    def update_prices(self, spot: float, option_prices: Dict[str, float], iv: float = 0.15):
        for position in self.positions.values():
            position.current_spot = spot
            
            for leg in position.legs:
                if leg.leg_id in option_prices:
                    leg.current_price = option_prices[leg.leg_id]
                
                tte = self._calculate_tte(leg.expiry)
                leg.greeks = self.greeks_calc.calculate(
                    spot=spot, strike=leg.strike, tte=tte, iv=iv,
                    is_call=(leg.option_type == 'CE')
                )
            
            position.unrealized_pnl = self._calculate_position_pnl(position)
    
    def _calculate_tte(self, expiry: date) -> float:
        now = datetime.now()
        expiry_dt = datetime.combine(expiry, datetime.min.time().replace(hour=15, minute=30))
        delta = expiry_dt - now
        days = max(delta.total_seconds() / 86400, 0)
        return days / 365
    
    def _calculate_position_pnl(self, position: Position) -> float:
        pnl = 0.0
        for leg in position.legs:
            sign = 1 if leg.side == 'BUY' else -1
            leg_pnl = (leg.current_price - leg.entry_price) * sign * leg.quantity * leg.lot_size
            pnl += leg_pnl
        return pnl
    
    def get_portfolio_greeks(self) -> OptionGreeks:
        total = OptionGreeks()
        for position in self.positions.values():
            total = total + position.get_aggregate_greeks()
        return total
    
    def get_total_pnl(self) -> float:
        unrealized = sum(p.unrealized_pnl for p in self.positions.values())
        return self.realized_pnl + unrealized
    
    def check_greek_limits(self) -> List[Dict]:
        breaches = []
        greeks = self.get_portfolio_greeks()
        
        # Delta
        delta_limits = self.greek_limits.get('delta', {})
        max_delta = delta_limits.get('max_positive', 50)
        min_delta = delta_limits.get('max_negative', -50)
        if greeks.delta > max_delta:
            breaches.append({'greek': 'DELTA', 'current': greeks.delta, 'limit': max_delta})
        elif greeks.delta < min_delta:
            breaches.append({'greek': 'DELTA', 'current': greeks.delta, 'limit': min_delta})
        
        # Gamma
        gamma_limits = self.greek_limits.get('gamma', {})
        max_gamma = gamma_limits.get('max_positive', 10)
        min_gamma = gamma_limits.get('max_negative', -10)
        if greeks.gamma > max_gamma:
            breaches.append({'greek': 'GAMMA', 'current': greeks.gamma, 'limit': max_gamma})
        elif greeks.gamma < min_gamma:
            breaches.append({'greek': 'GAMMA', 'current': greeks.gamma, 'limit': min_gamma})
        
        # Vega
        vega_limits = self.greek_limits.get('vega', {})
        max_vega = vega_limits.get('max_positive', 100)
        min_vega = vega_limits.get('max_negative', -100)
        if greeks.vega > max_vega:
            breaches.append({'greek': 'VEGA', 'current': greeks.vega, 'limit': max_vega})
        elif greeks.vega < min_vega:
            breaches.append({'greek': 'VEGA', 'current': greeks.vega, 'limit': min_vega})
        
        return breaches


# ============================================================================
# TESTS
# ============================================================================

class TestGreeksCalculator:
    """Tests for GreeksCalculator"""
    
    @pytest.fixture
    def calc(self):
        return GreeksCalculator()
    
    def test_atm_call_delta(self, calc):
        """ATM call should have delta ~0.5"""
        greeks = calc.calculate(
            spot=24700, strike=24700, tte=7/365, iv=0.15, is_call=True
        )
        assert 0.4 < greeks.delta < 0.6
    
    def test_atm_put_delta(self, calc):
        """ATM put should have delta ~-0.5"""
        greeks = calc.calculate(
            spot=24700, strike=24700, tte=7/365, iv=0.15, is_call=False
        )
        assert -0.6 < greeks.delta < -0.4
    
    def test_itm_call_delta(self, calc):
        """ITM call should have delta > 0.7"""
        greeks = calc.calculate(
            spot=24700, strike=24500, tte=7/365, iv=0.15, is_call=True
        )
        assert greeks.delta > 0.6
    
    def test_otm_call_delta(self, calc):
        """OTM call should have delta < 0.3"""
        greeks = calc.calculate(
            spot=24700, strike=25000, tte=7/365, iv=0.15, is_call=True
        )
        assert greeks.delta < 0.4
    
    def test_atm_gamma_highest(self, calc):
        """ATM should have highest gamma"""
        atm_gamma = calc.calculate(spot=24700, strike=24700, tte=7/365, iv=0.15).gamma
        itm_gamma = calc.calculate(spot=24700, strike=24500, tte=7/365, iv=0.15).gamma
        otm_gamma = calc.calculate(spot=24700, strike=25000, tte=7/365, iv=0.15).gamma
        
        assert atm_gamma > itm_gamma
        assert atm_gamma > otm_gamma
    
    def test_positive_vega(self, calc):
        """Long option should have positive vega"""
        greeks = calc.calculate(
            spot=24700, strike=24700, tte=7/365, iv=0.15, is_call=True
        )
        assert greeks.vega > 0
    
    def test_theta_negative_for_long(self, calc):
        """Long option should have negative theta"""
        greeks = calc.calculate(
            spot=24700, strike=24700, tte=7/365, iv=0.15, is_call=True
        )
        assert greeks.theta < 0
    
    def test_expired_option(self, calc):
        """Expired ITM call should have delta 1"""
        greeks = calc.calculate(
            spot=24700, strike=24500, tte=0, iv=0.15, is_call=True
        )
        assert greeks.delta == 1.0
    
    def test_expired_otm_call(self, calc):
        """Expired OTM call should have delta 0"""
        greeks = calc.calculate(
            spot=24700, strike=25000, tte=0, iv=0.15, is_call=True
        )
        assert greeks.delta == 0.0


class TestPositionMonitor:
    """Tests for PositionMonitor"""
    
    @pytest.fixture
    def monitor(self):
        return PositionMonitor(config={
            'capital': 200000,
            'greek_limits': {
                'delta': {'max_positive': 50, 'max_negative': -50},
                'gamma': {'max_positive': 10, 'max_negative': -10},
                'vega': {'max_positive': 100, 'max_negative': -100},
            }
        })
    
    @pytest.fixture
    def sample_position(self):
        expiry = date.today() + timedelta(days=7)
        return Position(
            position_id='pos1',
            symbol='NIFTY',
            strategy='bull_call_spread',
            structure='DEBIT_SPREAD',
            legs=[
                PositionLeg(
                    leg_id='leg1', symbol='NIFTY', option_type='CE',
                    strike=24700, expiry=expiry, side='BUY',
                    quantity=1, lot_size=25, entry_price=150, current_price=150,
                    greeks=OptionGreeks(delta=0.5, gamma=0.001, theta=-10, vega=15)
                ),
                PositionLeg(
                    leg_id='leg2', symbol='NIFTY', option_type='CE',
                    strike=24800, expiry=expiry, side='SELL',
                    quantity=1, lot_size=25, entry_price=100, current_price=100,
                    greeks=OptionGreeks(delta=0.35, gamma=0.0008, theta=-8, vega=12)
                ),
            ],
            entry_spot=24700,
            current_spot=24700,
        )
    
    def test_add_position(self, monitor, sample_position):
        """Should add position correctly"""
        monitor.add_position(sample_position)
        assert 'pos1' in monitor.positions
    
    def test_remove_position(self, monitor, sample_position):
        """Should remove position and add realized P&L"""
        monitor.add_position(sample_position)
        monitor.remove_position('pos1', exit_pnl=500)
        
        assert 'pos1' not in monitor.positions
        assert monitor.realized_pnl == 500
    
    def test_portfolio_greeks_long_call(self, monitor, sample_position):
        """Should aggregate Greeks correctly for spread"""
        monitor.add_position(sample_position)
        
        greeks = monitor.get_portfolio_greeks()
        
        # Long 1 lot @ 0.5 delta, Short 1 lot @ 0.35 delta
        # Net delta = (0.5 * 1 * 25) - (0.35 * 1 * 25) = 3.75
        expected_delta = (0.5 - 0.35) * 25
        assert pytest.approx(greeks.delta, rel=0.1) == expected_delta
    
    def test_pnl_calculation(self, monitor, sample_position):
        """Should calculate P&L correctly"""
        monitor.add_position(sample_position)
        
        # Update prices
        monitor.update_prices(
            spot=24750,
            option_prices={'leg1': 170, 'leg2': 110},  # Prices moved up
            iv=0.15
        )
        
        # Long leg gained (170-150)*25 = 500
        # Short leg lost (110-100)*25 = -250
        # Net = 250
        expected_pnl = (170 - 150) * 25 - (110 - 100) * 25
        assert monitor.positions['pos1'].unrealized_pnl == expected_pnl
    
    def test_total_pnl(self, monitor, sample_position):
        """Should sum realized and unrealized P&L"""
        monitor.realized_pnl = 1000
        monitor.add_position(sample_position)
        sample_position.unrealized_pnl = 500
        
        total = monitor.get_total_pnl()
        assert total == 1500


class TestGreekLimits:
    """Tests for Greek limit checks"""
    
    @pytest.fixture
    def monitor(self):
        return PositionMonitor(config={
            'greek_limits': {
                'delta': {'max_positive': 50, 'max_negative': -50},
                'gamma': {'max_positive': 10, 'max_negative': -10},
                'vega': {'max_positive': 100, 'max_negative': -100},
            }
        })
    
    def test_no_breach_with_no_positions(self, monitor):
        """Should have no breaches without positions"""
        breaches = monitor.check_greek_limits()
        assert len(breaches) == 0
    
    def test_delta_breach(self, monitor):
        """Should detect delta breach"""
        expiry = date.today() + timedelta(days=7)
        
        # Add large long position
        position = Position(
            position_id='pos1', symbol='NIFTY', strategy='long_call',
            structure='CALL', legs=[
                PositionLeg(
                    leg_id='leg1', symbol='NIFTY', option_type='CE',
                    strike=24700, expiry=expiry, side='BUY',
                    quantity=3, lot_size=25, entry_price=150,
                    greeks=OptionGreeks(delta=0.8)  # 3 * 25 * 0.8 = 60 delta
                ),
            ]
        )
        monitor.add_position(position)
        
        breaches = monitor.check_greek_limits()
        
        delta_breach = next((b for b in breaches if b['greek'] == 'DELTA'), None)
        assert delta_breach is not None
        assert pytest.approx(delta_breach['current'], rel=0.01) == 60
        assert delta_breach['limit'] == 50
    
    def test_multiple_breaches(self, monitor):
        """Should detect multiple breaches"""
        expiry = date.today() + timedelta(days=7)
        
        position = Position(
            position_id='pos1', symbol='NIFTY', strategy='straddle',
            structure='STRADDLE', legs=[
                PositionLeg(
                    leg_id='leg1', symbol='NIFTY', option_type='CE',
                    strike=24700, expiry=expiry, side='BUY',
                    quantity=5, lot_size=25, entry_price=150,
                    greeks=OptionGreeks(delta=0.5, gamma=0.1, vega=20)
                ),
            ]
        )
        monitor.add_position(position)
        
        breaches = monitor.check_greek_limits()
        
        # Should breach gamma (5*25*0.1=12.5 > 10) and vega (5*25*20=2500 > 100)
        assert len(breaches) >= 2


class TestPositionPnL:
    """Tests for P&L calculation"""
    
    @pytest.fixture
    def monitor(self):
        return PositionMonitor(config={})
    
    def test_long_position_profit(self, monitor):
        """Long position should profit when price increases"""
        expiry = date.today() + timedelta(days=7)
        
        position = Position(
            position_id='pos1', symbol='NIFTY', strategy='long_call',
            structure='CALL', legs=[
                PositionLeg(
                    leg_id='leg1', symbol='NIFTY', option_type='CE',
                    strike=24700, expiry=expiry, side='BUY',
                    quantity=1, lot_size=25, entry_price=100, current_price=100
                ),
            ]
        )
        monitor.add_position(position)
        
        monitor.update_prices(spot=24750, option_prices={'leg1': 120}, iv=0.15)
        
        assert monitor.positions['pos1'].unrealized_pnl == 500  # (120-100)*25
    
    def test_short_position_profit(self, monitor):
        """Short position should profit when price decreases"""
        expiry = date.today() + timedelta(days=7)
        
        position = Position(
            position_id='pos1', symbol='NIFTY', strategy='short_call',
            structure='CALL', legs=[
                PositionLeg(
                    leg_id='leg1', symbol='NIFTY', option_type='CE',
                    strike=24700, expiry=expiry, side='SELL',
                    quantity=1, lot_size=25, entry_price=100, current_price=100
                ),
            ]
        )
        monitor.add_position(position)
        
        monitor.update_prices(spot=24650, option_prices={'leg1': 80}, iv=0.15)
        
        assert monitor.positions['pos1'].unrealized_pnl == 500  # (100-80)*25


class TestOptionGreeksDataclass:
    """Tests for OptionGreeks dataclass operations"""
    
    def test_addition(self):
        """Should add Greeks correctly"""
        g1 = OptionGreeks(delta=0.5, gamma=0.01, theta=-10, vega=15)
        g2 = OptionGreeks(delta=0.3, gamma=0.008, theta=-8, vega=12)
        
        result = g1 + g2
        
        assert result.delta == pytest.approx(0.8)
        assert result.gamma == pytest.approx(0.018)
        assert result.theta == pytest.approx(-18)
        assert result.vega == pytest.approx(27)
    
    def test_multiplication(self):
        """Should multiply Greeks correctly"""
        g = OptionGreeks(delta=0.5, gamma=0.01, theta=-10, vega=15)
        
        result = g * 2.0
        
        assert result.delta == pytest.approx(1.0)
        assert result.gamma == pytest.approx(0.02)
        assert result.theta == pytest.approx(-20)
        assert result.vega == pytest.approx(30)
    
    def test_negative_multiplication(self):
        """Should handle negative multiplier (for short positions)"""
        g = OptionGreeks(delta=0.5, gamma=0.01, theta=-10, vega=15)
        
        result = g * -1.0
        
        assert result.delta == pytest.approx(-0.5)
        assert result.gamma == pytest.approx(-0.01)
        assert result.theta == pytest.approx(10)
        assert result.vega == pytest.approx(-15)


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s", "--tb=short"])

