"""
MFT Trading System - Event-Driven Strategies
=============================================

Strategies triggered by specific market events:
- Earnings announcements
- RBI monetary policy
- Expiry day gamma effects
- Weekly vs Monthly premium arbitrage

Author: MFT System
"""

from datetime import datetime, date, timedelta
from typing import Dict, List, Optional
import calendar

from .base import (
    BaseStrategy, TradeSetup, OptionLeg, OptionType, OrderSide
)


# ============================================================================
# RBI POLICY DATES (Updated annually - 2024-2026)
# ============================================================================

RBI_MPC_DATES_2024 = [
    date(2024, 2, 8),   # Feb 8, 2024
    date(2024, 4, 5),   # Apr 5, 2024
    date(2024, 6, 7),   # Jun 7, 2024
    date(2024, 8, 8),   # Aug 8, 2024
    date(2024, 10, 9),  # Oct 9, 2024
    date(2024, 12, 6),  # Dec 6, 2024
]

RBI_MPC_DATES_2025 = [
    date(2025, 2, 7),
    date(2025, 4, 9),
    date(2025, 6, 6),
    date(2025, 8, 8),
    date(2025, 10, 8),
    date(2025, 12, 5),
]

RBI_MPC_DATES_2026 = [
    date(2026, 2, 6),
    date(2026, 4, 8),
    date(2026, 6, 5),
    date(2026, 8, 7),
    date(2026, 10, 7),
    date(2026, 12, 4),
]

ALL_RBI_MPC_DATES = RBI_MPC_DATES_2024 + RBI_MPC_DATES_2025 + RBI_MPC_DATES_2026


# ============================================================================
# EARNINGS STRADDLE STRATEGY
# ============================================================================

class EarningsStraddleStrategy(BaseStrategy):
    """
    Earnings Straddle Strategy
    
    Buy straddle before major earnings announcements, sell after.
    Target high-weight index components (Reliance, HDFC, TCS, Infosys, etc.)
    
    Entry Conditions:
    - Major index component earnings within 1-2 days
    - IV rank not already elevated (< 80)
    - Sufficient time value in options
    
    Exit Conditions:
    - Earnings announced (exit same day or next morning)
    - Target profit hit
    - IV crush happens regardless
    """
    
    # High-weight NIFTY components with volatile earnings
    EARNINGS_STOCKS = {
        'RELIANCE': {'weight': 10.5, 'avg_move': 3.5},
        'HDFCBANK': {'weight': 8.2, 'avg_move': 2.8},
        'INFY': {'weight': 7.1, 'avg_move': 4.2},
        'TCS': {'weight': 4.8, 'avg_move': 3.0},
        'ICICIBANK': {'weight': 6.5, 'avg_move': 2.5},
        'KOTAKBANK': {'weight': 3.2, 'avg_move': 2.2},
        'LT': {'weight': 3.5, 'avg_move': 2.8},
        'AXISBANK': {'weight': 2.8, 'avg_move': 3.0},
        'BHARTIARTL': {'weight': 3.8, 'avg_move': 2.5},
        'SBIN': {'weight': 2.5, 'avg_move': 3.2},
    }
    
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "EarningsStraddleStrategy"
        
        # Strategy parameters
        self.max_iv_rank = config.get('max_iv_rank', 80) if config else 80
        self.min_expected_move = config.get('min_expected_move', 2.0) if config else 2.0
        self.entry_days_before = config.get('entry_days_before', 2) if config else 2
        self.target_pct = config.get('target_pct', 0.5) if config else 0.5
        self.max_hold_minutes = config.get('max_hold_minutes', 480) if config else 480
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        """Check earnings straddle entry conditions"""
        if not self.can_trade(timestamp):
            return None
        
        # Check if any major earnings upcoming
        upcoming_earnings = features.get('upcoming_earnings', [])
        if not upcoming_earnings:
            return None
        
        # Filter for high-impact earnings
        target_stock = None
        for stock in upcoming_earnings:
            if stock in self.EARNINGS_STOCKS:
                stock_info = self.EARNINGS_STOCKS[stock]
                if stock_info['avg_move'] >= self.min_expected_move:
                    target_stock = stock
                    break
        
        if not target_stock:
            return None
        
        # Condition: IV not already too elevated
        iv_rank = features.get('iv_rank', 0)
        if iv_rank > self.max_iv_rank:
            return None
        
        # Condition: VIX moderate (not too cheap, not too expensive)
        if vix < 12 or vix > 28:
            return None
        
        # Create earnings straddle
        return self._create_earnings_straddle(spot, vix, expiry, features, target_stock)
    
    def _create_earnings_straddle(self, spot: float, vix: float,
                                  expiry: date, features: Dict,
                                  target_stock: str) -> TradeSetup:
        """Create long straddle for earnings play"""
        atm_strike = self.get_atm_strike(spot, step=50)
        
        # Estimate premiums (slightly elevated due to event)
        event_premium_mult = 1.2  # 20% premium for event
        ce_premium = self.estimate_premium(spot, vix, moneyness=1.0) * event_premium_mult
        pe_premium = self.estimate_premium(spot, vix, moneyness=1.0) * event_premium_mult
        
        legs = [
            OptionLeg(
                option_type=OptionType.CE,
                strike=atm_strike,
                expiry=expiry,
                side=OrderSide.BUY,
                quantity=1,
                entry_price=ce_premium
            ),
            OptionLeg(
                option_type=OptionType.PE,
                strike=atm_strike,
                expiry=expiry,
                side=OrderSide.BUY,
                quantity=1,
                entry_price=pe_premium
            ),
        ]
        
        stock_info = self.EARNINGS_STOCKS.get(target_stock, {})
        expected_move = stock_info.get('avg_move', 2.0)
        
        entry_reason = (
            f"Earnings_Straddle: {target_stock} earnings, "
            f"Expected_Move={expected_move:.1f}%, ATM={atm_strike}"
        )
        
        return TradeSetup(
            strategy_name=self.name,
            direction='NEUTRAL',
            structure='LONG_STRADDLE',
            entry_reason=entry_reason,
            legs=legs,
            target_pct=self.target_pct,
            stop_loss_pct=0.4,
            max_hold_minutes=self.max_hold_minutes,
            confidence=0.6
        )
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        """Check earnings exit conditions"""
        setup = position.get('setup')
        if not setup:
            return None
        
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        entry_spot = position.get('spot_at_entry', spot)
        
        # Exit: Earnings announced (IV crush expected)
        if features.get('earnings_announced', False):
            return 'EARNINGS_ANNOUNCED'
        
        # Exit: Large move captured
        spot_move_pct = abs(spot - entry_spot) / entry_spot * 100
        expected_move = 2.5  # Average expected
        if spot_move_pct > expected_move * 1.5:
            return 'TARGET_HIT'
        
        # Exit: Time stop (hold through earnings window)
        if hold_minutes >= self.max_hold_minutes:
            return 'TIME_STOP'
        
        # Exit: EOD
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        
        return None


# ============================================================================
# RBI POLICY STRATEGY
# ============================================================================

class RBIPolicyStrategy(BaseStrategy):
    """
    RBI Monetary Policy Strategy
    
    Position before RBI MPC announcements. Banking stocks move 2-3% on rate decisions.
    Trade BANKNIFTY options around policy days.
    
    Entry Conditions:
    - RBI MPC day (announcement typically at 10:00 AM)
    - Entry before 9:45 AM
    - IV not already too elevated
    
    Exit Conditions:
    - Post-announcement (after 10:30 AM)
    - Large move captured
    - EOD mandatory
    """
    
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "RBIPolicyStrategy"
        
        # Strategy parameters
        self.entry_before_hour = config.get('entry_before_hour', 9) if config else 9
        self.entry_before_minute = config.get('entry_before_minute', 45) if config else 45
        self.exit_after_hour = config.get('exit_after_hour', 10) if config else 10
        self.exit_after_minute = config.get('exit_after_minute', 30) if config else 30
        self.max_iv_rank = config.get('max_iv_rank', 75) if config else 75
        self.target_move_pct = config.get('target_move_pct', 1.5) if config else 1.5
    
    def is_rbi_policy_day(self, check_date: date = None) -> bool:
        """Check if given date is an RBI MPC day"""
        if check_date is None:
            check_date = datetime.now().date()
        
        return check_date in ALL_RBI_MPC_DATES
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        """Check RBI policy entry conditions"""
        if not self.can_trade(timestamp):
            return None
        
        # Condition: Must be RBI policy day
        if not self.is_rbi_policy_day(timestamp.date()):
            return None
        
        # Condition: Entry before announcement (10 AM typically)
        if timestamp.hour > self.entry_before_hour:
            return None
        if timestamp.hour == self.entry_before_hour and timestamp.minute > self.entry_before_minute:
            return None
        
        # Condition: IV not too elevated
        iv_rank = features.get('iv_rank', 0)
        if iv_rank > self.max_iv_rank:
            return None
        
        # Create BANKNIFTY straddle
        return self._create_banknifty_straddle(spot, vix, expiry, features)
    
    def _create_banknifty_straddle(self, spot: float, vix: float,
                                   expiry: date, features: Dict) -> TradeSetup:
        """Create BANKNIFTY straddle for RBI policy"""
        # BANKNIFTY uses 100 strike intervals
        atm_strike = round(spot / 100) * 100
        
        # Estimate premiums
        ce_premium = self.estimate_premium(spot, vix, moneyness=1.0)
        pe_premium = self.estimate_premium(spot, vix, moneyness=1.0)
        
        legs = [
            OptionLeg(
                option_type=OptionType.CE,
                strike=atm_strike,
                expiry=expiry,
                side=OrderSide.BUY,
                quantity=1,
                lot_size=15,  # BANKNIFTY lot size
                entry_price=ce_premium
            ),
            OptionLeg(
                option_type=OptionType.PE,
                strike=atm_strike,
                expiry=expiry,
                side=OrderSide.BUY,
                quantity=1,
                lot_size=15,
                entry_price=pe_premium
            ),
        ]
        
        entry_reason = (
            f"RBI_Policy: MPC_Day, BANKNIFTY_ATM={atm_strike}, "
            f"Expected_Move=2-3%"
        )
        
        return TradeSetup(
            strategy_name=self.name,
            direction='NEUTRAL',
            structure='LONG_STRADDLE',
            entry_reason=entry_reason,
            legs=legs,
            target_pct=0.4,
            stop_loss_pct=0.3,
            max_hold_minutes=120,  # Exit by 11:30 AM
            confidence=0.65
        )
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        """Check RBI policy exit conditions"""
        setup = position.get('setup')
        if not setup:
            return None
        
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        entry_spot = position.get('spot_at_entry', spot)
        
        # Exit: Post-announcement time window
        if timestamp.hour > self.exit_after_hour:
            return 'POST_ANNOUNCEMENT'
        if timestamp.hour == self.exit_after_hour and timestamp.minute >= self.exit_after_minute:
            return 'POST_ANNOUNCEMENT'
        
        # Exit: Large move captured
        spot_move_pct = abs(spot - entry_spot) / entry_spot * 100
        if spot_move_pct > self.target_move_pct:
            return 'TARGET_HIT'
        
        # Exit: Max hold time
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        
        # Exit: EOD
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        
        return None


# ============================================================================
# EXPIRY GAMMA STRATEGY
# ============================================================================

class ExpiryGammaStrategy(BaseStrategy):
    """
    Expiry Day Gamma Exploitation Strategy
    
    Exploit gamma acceleration on expiry day. Market makers delta-hedge
    creates directional moves (positive GEX = pinning, negative GEX = acceleration).
    
    Entry Conditions:
    - Must be expiry day
    - Analyze gamma exposure (GEX) at current price
    - Entry in first half of session (before 12 PM)
    
    Trade Logic:
    - Positive GEX: Sell premium (iron butterfly) - price will pin
    - Negative GEX: Buy gamma (long straddle) - price will accelerate
    """
    
    # Expiry days by instrument
    EXPIRY_DAYS = {
        'NIFTY': 3,      # Thursday
        'BANKNIFTY': 2,  # Wednesday
        'FINNIFTY': 1,   # Tuesday
        'SENSEX': 4,     # Friday
    }
    
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "ExpiryGammaStrategy"
        
        # Strategy parameters
        self.gex_threshold = config.get('gex_threshold', 0) if config else 0
        self.entry_before_hour = config.get('entry_before_hour', 12) if config else 12
        self.target_pct = config.get('target_pct', 0.5) if config else 0.5
        self.max_hold_minutes = config.get('max_hold_minutes', 180) if config else 180
    
    def is_expiry_day(self, timestamp: datetime, instrument: str = 'NIFTY') -> bool:
        """Check if today is expiry day for instrument"""
        expiry_weekday = self.EXPIRY_DAYS.get(instrument, 3)
        return timestamp.weekday() == expiry_weekday
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        """Check expiry gamma entry conditions"""
        if not self.can_trade(timestamp):
            return None
        
        # Condition: Must be expiry day
        is_expiry = features.get('is_expiry_day', False)
        if not is_expiry and not self.is_expiry_day(timestamp):
            return None
        
        # Condition: Entry before noon (gamma effects most pronounced)
        if timestamp.hour >= self.entry_before_hour:
            return None
        
        # Get gamma exposure
        gex = features.get('gamma_exposure', 0)
        
        # Choose strategy based on GEX
        if gex > self.gex_threshold:
            # Positive GEX = price will pin = sell premium
            return self._create_iron_butterfly(spot, vix, expiry, features, gex)
        else:
            # Negative GEX = price will accelerate = buy gamma
            return self._create_long_straddle(spot, vix, expiry, features, gex)
    
    def _create_iron_butterfly(self, spot: float, vix: float,
                               expiry: date, features: Dict,
                               gex: float) -> TradeSetup:
        """Create iron butterfly for positive GEX (pinning expected)"""
        atm_strike = self.get_atm_strike(spot, step=50)
        wing_width = 100  # 100 points wings
        
        # Estimate premiums
        atm_premium = self.estimate_premium(spot, vix, moneyness=1.0)
        otm_premium = self.estimate_premium(spot, vix, moneyness=0.3)
        
        legs = [
            # Sell ATM CE
            OptionLeg(OptionType.CE, atm_strike, expiry, OrderSide.SELL, 1, 25, atm_premium),
            # Sell ATM PE
            OptionLeg(OptionType.PE, atm_strike, expiry, OrderSide.SELL, 1, 25, atm_premium),
            # Buy OTM CE for protection
            OptionLeg(OptionType.CE, atm_strike + wing_width, expiry, OrderSide.BUY, 1, 25, otm_premium),
            # Buy OTM PE for protection
            OptionLeg(OptionType.PE, atm_strike - wing_width, expiry, OrderSide.BUY, 1, 25, otm_premium),
        ]
        
        entry_reason = (
            f"Expiry_Gamma: Positive_GEX={gex:.0f}, Pinning_Expected, "
            f"Iron_Butterfly_ATM={atm_strike}"
        )
        
        return TradeSetup(
            strategy_name=self.name,
            direction='NEUTRAL',
            structure='IRON_BUTTERFLY',
            entry_reason=entry_reason,
            legs=legs,
            target_pct=self.target_pct,
            stop_loss_pct=0.5,
            max_hold_minutes=self.max_hold_minutes,
            confidence=0.6
        )
    
    def _create_long_straddle(self, spot: float, vix: float,
                              expiry: date, features: Dict,
                              gex: float) -> TradeSetup:
        """Create long straddle for negative GEX (acceleration expected)"""
        atm_strike = self.get_atm_strike(spot, step=50)
        
        # Expiry day premiums are cheap
        ce_premium = self.estimate_premium(spot, vix, moneyness=0.8)
        pe_premium = self.estimate_premium(spot, vix, moneyness=0.8)
        
        legs = [
            OptionLeg(OptionType.CE, atm_strike, expiry, OrderSide.BUY, 1, 25, ce_premium),
            OptionLeg(OptionType.PE, atm_strike, expiry, OrderSide.BUY, 1, 25, pe_premium),
        ]
        
        entry_reason = (
            f"Expiry_Gamma: Negative_GEX={gex:.0f}, Acceleration_Expected, "
            f"Long_Straddle_ATM={atm_strike}"
        )
        
        return TradeSetup(
            strategy_name=self.name,
            direction='NEUTRAL',
            structure='LONG_STRADDLE',
            entry_reason=entry_reason,
            legs=legs,
            target_pct=self.target_pct,
            stop_loss_pct=0.5,
            max_hold_minutes=self.max_hold_minutes,
            confidence=0.55
        )
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        """Check expiry gamma exit conditions"""
        setup = position.get('setup')
        if not setup:
            return None
        
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        entry_spot = position.get('spot_at_entry', spot)
        
        # Exit: Spot moved significantly
        spot_move_pct = abs(spot - entry_spot) / entry_spot
        if setup.structure == 'LONG_STRADDLE' and spot_move_pct > 0.01:
            return 'TARGET_HIT'
        
        # Exit: Iron butterfly - spot broke wings
        if setup.structure == 'IRON_BUTTERFLY' and spot_move_pct > 0.015:
            return 'BREAKOUT_EXIT'
        
        # Exit: Time stop
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        
        # Exit: Mandatory EOD for expiry day
        if timestamp.hour >= 15 and timestamp.minute >= 10:
            return 'EXPIRY_EOD'
        
        return None


# ============================================================================
# WEEKLY VS MONTHLY STRATEGY
# ============================================================================

class WeeklyVsMonthlyStrategy(BaseStrategy):
    """
    Weekly vs Monthly Premium Arbitrage Strategy
    
    Exploit premium difference between weekly and monthly options.
    Sell overpriced weekly options, buy underpriced monthly for protection.
    
    Entry Conditions:
    - Weekly premium significantly higher than monthly (adjusted for time)
    - Range-bound regime expected
    - At least 2-3 days to weekly expiry
    
    Trade Structure:
    - Sell weekly ATM straddle/strangle
    - Buy monthly OTM wings for protection (calendar-like spread)
    """
    
    def __init__(self, config: Dict = None, context=None):
        super().__init__(config, context)
        self.name = "WeeklyVsMonthlyStrategy"
        
        # Strategy parameters
        self.premium_ratio_threshold = config.get('premium_ratio_threshold', 1.5) if config else 1.5
        self.min_days_to_weekly = config.get('min_days_to_weekly', 2) if config else 2
        self.target_pct = config.get('target_pct', 0.4) if config else 0.4
        self.max_hold_minutes = config.get('max_hold_minutes', 480) if config else 480
    
    def check_entry(self, timestamp: datetime, features: Dict,
                   spot: float, vix: float, expiry: date) -> Optional[TradeSetup]:
        """Check weekly vs monthly entry conditions"""
        if not self.can_trade(timestamp):
            return None
        
        # Condition: Sufficient days to weekly expiry
        days_to_expiry = (expiry - timestamp.date()).days
        if days_to_expiry < self.min_days_to_weekly:
            return None
        
        # Get premium ratio
        weekly_premium = features.get('weekly_atm_premium', 0)
        monthly_premium = features.get('monthly_atm_premium', 0)
        
        if monthly_premium == 0:
            return None
        
        # Adjust for time (weekly should be ~1/4 of monthly value)
        # If weekly is > 1.5x the adjusted value, it's overpriced
        days_to_monthly = features.get('days_to_monthly', 30)
        time_adjustment = days_to_expiry / days_to_monthly
        expected_weekly = monthly_premium * time_adjustment
        
        if weekly_premium < expected_weekly * self.premium_ratio_threshold:
            return None
        
        # Condition: Range-bound regime
        regime = features.get('regime', '')
        if regime not in ['RANGE_BOUND', 'RANGE_BOUND_NEUTRAL']:
            return None
        
        # Create weekly vs monthly spread
        return self._create_calendar_arbitrage(spot, vix, expiry, features,
                                               weekly_premium, monthly_premium)
    
    def _create_calendar_arbitrage(self, spot: float, vix: float,
                                   expiry: date, features: Dict,
                                   weekly_premium: float,
                                   monthly_premium: float) -> TradeSetup:
        """Create weekly sell / monthly buy spread"""
        atm_strike = self.get_atm_strike(spot, step=50)
        
        # Calculate monthly expiry (last Thursday of month)
        monthly_expiry = self._get_monthly_expiry(expiry)
        
        # Use provided premiums or estimate
        if weekly_premium == 0:
            weekly_premium = self.estimate_premium(spot, vix, moneyness=1.0)
        if monthly_premium == 0:
            monthly_premium = self.estimate_premium(spot, vix, moneyness=1.0) * 2
        
        legs = [
            # Sell weekly ATM CE
            OptionLeg(OptionType.CE, atm_strike, expiry, OrderSide.SELL, 1, 25, weekly_premium),
            # Sell weekly ATM PE
            OptionLeg(OptionType.PE, atm_strike, expiry, OrderSide.SELL, 1, 25, weekly_premium),
            # Buy monthly ATM CE for protection
            OptionLeg(OptionType.CE, atm_strike, monthly_expiry, OrderSide.BUY, 1, 25, monthly_premium),
            # Buy monthly ATM PE for protection
            OptionLeg(OptionType.PE, atm_strike, monthly_expiry, OrderSide.BUY, 1, 25, monthly_premium),
        ]
        
        premium_ratio = weekly_premium / (monthly_premium * 0.25) if monthly_premium > 0 else 0
        
        entry_reason = (
            f"Weekly_vs_Monthly: Premium_Ratio={premium_ratio:.2f}, "
            f"Weekly_Sell_ATM={atm_strike}"
        )
        
        return TradeSetup(
            strategy_name=self.name,
            direction='NEUTRAL',
            structure='CALENDAR_ARBITRAGE',
            entry_reason=entry_reason,
            legs=legs,
            target_pct=self.target_pct,
            stop_loss_pct=0.4,
            max_hold_minutes=self.max_hold_minutes,
            confidence=0.55
        )
    
    def _get_monthly_expiry(self, weekly_expiry: date) -> date:
        """Get monthly expiry date (last Thursday of month)"""
        year = weekly_expiry.year
        month = weekly_expiry.month
        
        # Get last day of month
        _, last_day = calendar.monthrange(year, month)
        last_date = date(year, month, last_day)
        
        # Find last Thursday
        days_to_subtract = (last_date.weekday() - 3) % 7
        monthly_expiry = last_date - timedelta(days=days_to_subtract)
        
        # If weekly is after monthly, go to next month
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
    
    def check_exit(self, position: Dict, timestamp: datetime,
                  features: Dict, spot: float) -> Optional[str]:
        """Check weekly vs monthly exit conditions"""
        setup = position.get('setup')
        if not setup:
            return None
        
        hold_minutes = (timestamp - position['entry_time']).total_seconds() / 60
        entry_spot = position.get('spot_at_entry', spot)
        
        # Exit: Weekly expired worthless (best case)
        if features.get('weekly_expired', False):
            return 'WEEKLY_EXPIRED'
        
        # Exit: Spot broke range
        spot_move_pct = abs(spot - entry_spot) / entry_spot
        if spot_move_pct > 0.015:
            return 'BREAKOUT_EXIT'
        
        # Exit: Time stop
        if hold_minutes >= setup.max_hold_minutes:
            return 'TIME_STOP'
        
        # Exit: EOD
        if timestamp.hour == 15 and timestamp.minute >= 15:
            return 'EOD_EXIT'
        
        return None


# Helper function to get next RBI MPC date
def get_next_rbi_mpc_date(from_date: date = None) -> Optional[date]:
    """Get the next RBI MPC date from given date"""
    if from_date is None:
        from_date = datetime.now().date()
    
    for mpc_date in ALL_RBI_MPC_DATES:
        if mpc_date >= from_date:
            return mpc_date
    
    return None


def is_rbi_mpc_day(check_date: date = None) -> bool:
    """Check if given date is an RBI MPC day"""
    if check_date is None:
        check_date = datetime.now().date()
    return check_date in ALL_RBI_MPC_DATES

