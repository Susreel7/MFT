"""
MFT Trading System - Expiry Day Strategy
=========================================

Sell ATM straddle/strangle on expiry day afternoon with hedging.

Win rate target: 60%+
Time decay accelerates exponentially in last 2-3 hours.

Strategy Logic:
- NIFTY expires Thursday, BANKNIFTY expires Wednesday
- On expiry day, time value decays rapidly
- ATM options lose 50%+ of value in last 2 hours
- Sell premium and let it decay
- Use Iron Butterfly for defined risk

Entry Conditions:
1. Must be expiry day
2. Time window: 12:30 PM to 2:30 PM (post-lunch, before close)
3. Range-bound / low momentum (|mom_5| <= 0.2)
4. VIX not spiking (< 18)
5. ATM straddle premium >= 30 points (worth trading)

Exit Conditions:
1. Target hit (60% decay)
2. Stop loss (150% of credit)
3. Time exit: 3:15 PM mandatory
4. Breakout detected (|mom_5| > 0.4)

Author: MFT Trading System
"""

import time
import logging
from typing import Optional, Dict, List
from datetime import datetime, date
import calendar

from base_strategy import (
    BaseStrategy, 
    TradeSetup, 
    SpreadLeg,
    Position,
    StrategyContext,
    calculate_spread_metrics
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ExpiryDayStrategy(BaseStrategy):
    """
    Sell ATM straddle/strangle on expiry day afternoon with hedging.
    
    Win rate target: 60%+
    Time decay accelerates exponentially in last 2-3 hours.
    Must be hedged with OTM options!
    
    WHY THIS WORKS:
    - On expiry day, time value decays rapidly
    - ATM options lose 50%+ of value in last 2 hours
    - Theta decay is exponential, not linear near expiry
    - Sell premium and let it decay to zero
    - Iron Butterfly provides defined risk protection
    
    RISK MANAGEMENT:
    - Max 1 lot on expiry day (high gamma risk)
    - Mandatory exit by 3:15 PM
    - Strict stop loss at 150% of credit
    - Exit immediately on any breakout
    """
    
    # Strategy-specific parameters
    DEFAULT_CONFIG = {
        'strategy_id': 'expiry_day',
        'name': 'Expiry Day Theta Decay',
        
        # Expiry day configuration
        'nifty_expiry_day': 3,       # Thursday (0=Monday, 3=Thursday)
        'banknifty_expiry_day': 2,   # Wednesday (0=Monday, 2=Wednesday)
        
        # Time window (minutes since market open at 9:15)
        'entry_start_minutes': 195,  # 12:30 PM = 9:15 + 195 min
        'entry_end_minutes': 315,    # 2:30 PM = 9:15 + 315 min
        'mandatory_exit_minutes': 15, # Exit 15 min before close (3:15 PM)
        
        # Entry thresholds
        'max_momentum_5': 0.2,       # Max momentum for entry
        'max_vix': 18,               # Max VIX for entry
        'min_premium': 30,           # Minimum ATM straddle premium
        
        # Exit parameters
        'target_decay_pct': 0.6,     # Target 60% decay
        'stop_loss_multiplier': 1.5, # Stop at 150% of credit
        'breakout_threshold': 0.4,   # Exit on momentum > 0.4
        
        # Structure parameters
        'wing_width': 100,           # 100 points for wings
        
        # Risk controls - conservative for expiry
        'max_lots': 1,               # Max 1 lot on expiry day
        'max_daily_trades': 1,       # Only 1 trade per expiry
        'max_daily_loss': -1500,     # Strict daily loss limit
        
        # Trading windows - adjusted for expiry day
        'no_trade_first_minutes': 195,  # Don't trade before 12:30
        'no_trade_last_minutes': 15,    # Exit by 3:15
    }
    
    # Indian market holidays (add more as needed)
    HOLIDAYS_2024 = [
        date(2024, 1, 26),   # Republic Day
        date(2024, 3, 8),    # Maha Shivaratri
        date(2024, 3, 25),   # Holi
        date(2024, 3, 29),   # Good Friday
        date(2024, 4, 11),   # Id-ul-Fitr
        date(2024, 4, 14),   # Dr. Ambedkar Jayanti
        date(2024, 4, 17),   # Ram Navami
        date(2024, 4, 21),   # Mahavir Jayanti
        date(2024, 5, 1),    # Maharashtra Day
        date(2024, 5, 23),   # Buddha Purnima
        date(2024, 6, 17),   # Id-ul-Zuha (Bakrid)
        date(2024, 7, 17),   # Muharram
        date(2024, 8, 15),   # Independence Day
        date(2024, 10, 2),   # Gandhi Jayanti
        date(2024, 11, 1),   # Diwali
        date(2024, 11, 15),  # Gurunanak Jayanti
        date(2024, 12, 25),  # Christmas
    ]
    
    HOLIDAYS_2025 = [
        date(2025, 1, 26),   # Republic Day
        date(2025, 2, 26),   # Maha Shivaratri
        date(2025, 3, 14),   # Holi
        date(2025, 3, 31),   # Id-ul-Fitr
        date(2025, 4, 10),   # Mahavir Jayanti
        date(2025, 4, 14),   # Dr. Ambedkar Jayanti
        date(2025, 4, 18),   # Good Friday
        date(2025, 5, 1),    # Maharashtra Day
        date(2025, 8, 15),   # Independence Day
        date(2025, 10, 2),   # Gandhi Jayanti
        date(2025, 10, 21),  # Diwali
        date(2025, 11, 5),   # Gurunanak Jayanti
        date(2025, 12, 25),  # Christmas
    ]
    
    HOLIDAYS_2026 = [
        date(2026, 1, 26),   # Republic Day
        date(2026, 2, 17),   # Maha Shivaratri
        date(2026, 3, 3),    # Holi
        date(2026, 3, 20),   # Id-ul-Fitr
        date(2026, 4, 2),    # Ram Navami
        date(2026, 4, 3),    # Good Friday
        date(2026, 4, 6),    # Mahavir Jayanti
        date(2026, 4, 14),   # Dr. Ambedkar Jayanti
        date(2026, 5, 1),    # Maharashtra Day
        date(2026, 5, 14),   # Buddha Purnima
        date(2026, 5, 27),   # Id-ul-Zuha (Bakrid)
        date(2026, 6, 26),   # Muharram
        date(2026, 8, 15),   # Independence Day
        date(2026, 8, 25),   # Milad-un-Nabi
        date(2026, 10, 2),   # Gandhi Jayanti
        date(2026, 10, 9),   # Diwali
        date(2026, 10, 26),  # Gurunanak Jayanti
        date(2026, 12, 25),  # Christmas
    ]
    
    def __init__(self, config: Dict = None, context: StrategyContext = None):
        # Merge default config with provided config
        merged_config = {**self.DEFAULT_CONFIG, **(config or {})}
        super().__init__(merged_config)
        
        self.context = context or StrategyContext()
        
        # Combine all holidays
        self.holidays = set(self.HOLIDAYS_2024 + self.HOLIDAYS_2025 + self.HOLIDAYS_2026)
        
        logger.info(
            f"Initialized {self.name} with wing_width={merged_config['wing_width']}, "
            f"target_decay={merged_config['target_decay_pct']:.0%}"
        )
    
    def is_expiry_day(self, instrument: str = 'NIFTY') -> bool:
        """
        Check if today is an expiry day for the given instrument.
        
        NIFTY: Thursday (weekday=3)
        BANKNIFTY: Wednesday (weekday=2)
        
        Also checks for holidays - if expiry falls on holiday, 
        it typically shifts to previous trading day.
        
        Args:
            instrument: NIFTY or BANKNIFTY
        
        Returns:
            True if today is expiry day
        """
        today = datetime.now().date()
        
        # Check if holiday
        if today in self.holidays:
            return False
        
        # Get expected expiry day
        if instrument.upper() == 'BANKNIFTY':
            expiry_weekday = self.config.get('banknifty_expiry_day', 2)  # Wednesday
        else:
            expiry_weekday = self.config.get('nifty_expiry_day', 3)  # Thursday
        
        # Check if today is the expected expiry day
        if today.weekday() != expiry_weekday:
            return False
        
        # Additional check: if regular expiry day was a holiday,
        # today might be the shifted expiry day
        # (For simplicity, we just check if today matches expected day)
        
        return True
    
    def get_expiry_instrument(self) -> Optional[str]:
        """
        Get which instrument is expiring today (if any).
        
        Returns:
            'NIFTY', 'BANKNIFTY', or None
        """
        if self.is_expiry_day('NIFTY'):
            return 'NIFTY'
        elif self.is_expiry_day('BANKNIFTY'):
            return 'BANKNIFTY'
        return None
    
    def check_entry(self, features: Dict, prediction: Dict) -> Optional[TradeSetup]:
        """
        Check if entry conditions are met for expiry day trading.
        
        Args:
            features: Current market features
            prediction: ML predictions
        
        Returns:
            TradeSetup if all entry conditions met, else None
        """
        # =====================================================================
        # CHECK IF EXPIRY DAY
        # =====================================================================
        expiry_instrument = self.get_expiry_instrument()
        if not expiry_instrument:
            logger.debug(f"[{self.name}] Not an expiry day")
            return None
        
        logger.debug(f"[{self.name}] Expiry day for {expiry_instrument}")
        
        # =====================================================================
        # PRE-FLIGHT CHECKS (from BaseStrategy)
        # =====================================================================
        can_trade, reason = self.can_trade(features)
        if not can_trade:
            logger.debug(f"[{self.name}] Cannot trade: {reason}")
            return None
        
        # =====================================================================
        # ENTRY CONDITION 1: Time window (12:30 PM to 2:30 PM)
        # =====================================================================
        mins_since_open = features.get('minutes_since_open', 0)
        entry_start = self.config.get('entry_start_minutes', 195)
        entry_end = self.config.get('entry_end_minutes', 315)
        
        if mins_since_open < entry_start:
            logger.debug(
                f"[{self.name}] Too early: {mins_since_open} min < {entry_start} min"
            )
            return None
        
        if mins_since_open > entry_end:
            logger.debug(
                f"[{self.name}] Too late: {mins_since_open} min > {entry_end} min"
            )
            return None
        
        # =====================================================================
        # ENTRY CONDITION 2: Range-bound / low momentum
        # =====================================================================
        mom_5 = abs(features.get('momentum_5', 0))
        max_mom = self.config.get('max_momentum_5', 0.2)
        
        if mom_5 > max_mom:
            logger.debug(
                f"[{self.name}] Momentum too high: {mom_5:.3f} > {max_mom}"
            )
            return None
        
        # =====================================================================
        # ENTRY CONDITION 3: VIX not spiking
        # =====================================================================
        vix = features.get('vix_level', 15)
        max_vix = self.config.get('max_vix', 18)
        
        if vix > max_vix:
            logger.debug(f"[{self.name}] VIX too high: {vix} > {max_vix}")
            return None
        
        # =====================================================================
        # ENTRY CONDITION 4: ATM straddle premium worth trading
        # =====================================================================
        spot = features.get('spot_price', features.get('last_price', 0))
        if spot <= 0:
            logger.error(f"[{self.name}] Invalid spot price: {spot}")
            return None
        
        chain = self.context.get_option_chain(expiry_instrument)
        
        # Find ATM strike
        atm_strike = self.find_atm_strike(spot, expiry_instrument)
        
        # Get ATM CE and PE prices
        ce_key = f'{atm_strike}CE'
        pe_key = f'{atm_strike}PE'
        
        ce_price = 0.0
        pe_price = 0.0
        
        if chain:
            if ce_key in chain:
                ce_price = chain[ce_key].get('ltp', 0)
            if pe_key in chain:
                pe_price = chain[pe_key].get('ltp', 0)
        
        # Estimate if no chain data
        if ce_price == 0:
            # Near expiry, ATM premium is ~0.5-1% of spot
            ce_price = spot * 0.008
        if pe_price == 0:
            pe_price = spot * 0.008
        
        total_premium = ce_price + pe_price
        min_premium = self.config.get('min_premium', 30)
        
        if total_premium < min_premium:
            logger.debug(
                f"[{self.name}] Premium too low: {total_premium:.1f} < {min_premium}"
            )
            return None
        
        # =====================================================================
        # ALL CONDITIONS MET - CREATE TRADE SETUP
        # =====================================================================
        logger.info(
            f"[{self.name}] All entry conditions met! "
            f"Expiry={expiry_instrument}, ATM={atm_strike}, "
            f"Premium={total_premium:.1f}, VIX={vix:.1f}"
        )
        
        return self.create_iron_butterfly(
            spot=spot,
            atm_strike=atm_strike,
            chain=chain,
            total_premium=total_premium,
            instrument=expiry_instrument,
            features=features
        )
    
    def create_iron_butterfly(
        self, 
        spot: float,
        atm_strike: int,
        chain: Dict,
        total_premium: float,
        instrument: str,
        features: Dict
    ) -> TradeSetup:
        """
        Create an Iron Butterfly trade setup.
        
        Iron Butterfly = Sell ATM CE + PE, Buy OTM CE + PE for protection
        Max profit = premium collected - hedge cost
        Max loss = wing width - net credit
        
        Args:
            spot: Current spot price
            atm_strike: ATM strike price
            chain: Option chain data
            total_premium: Total ATM straddle premium
            instrument: NIFTY or BANKNIFTY
            features: Market features
        
        Returns:
            TradeSetup with Iron Butterfly configuration
        """
        lot_size = self.get_lot_size(instrument)
        wing_width = self.config.get('wing_width', 100)
        
        # Define strikes
        sell_ce_strike = atm_strike
        sell_pe_strike = atm_strike
        buy_ce_strike = atm_strike + wing_width
        buy_pe_strike = atm_strike - wing_width
        
        # Get prices
        def get_price(strike: int, opt_type: str) -> float:
            key = f'{strike}{opt_type}'
            if chain and key in chain:
                return chain[key].get('ltp', 0)
            # Estimate based on distance from ATM
            distance = abs(strike - atm_strike)
            # OTM premium decays with distance
            return max(5, total_premium / 2 * (1 - distance / (2 * wing_width)))
        
        sell_ce_price = get_price(sell_ce_strike, 'CE')
        sell_pe_price = get_price(sell_pe_strike, 'PE')
        buy_ce_price = get_price(buy_ce_strike, 'CE')
        buy_pe_price = get_price(buy_pe_strike, 'PE')
        
        # Calculate net credit
        gross_credit = sell_ce_price + sell_pe_price
        hedge_cost = buy_ce_price + buy_pe_price
        net_credit = gross_credit - hedge_cost
        
        # Ensure positive credit
        if net_credit <= 0:
            logger.warning(f"[{self.name}] Invalid spread: no net credit")
            # Estimate reasonable credit
            net_credit = total_premium * 0.6  # ~60% of ATM straddle
        
        # Max loss = wing width - net credit
        max_loss = wing_width - net_credit
        
        # Position sizing: max 1 lot on expiry day
        lots = self.config.get('max_lots', 1)
        
        # Create leg structures
        legs = [
            {
                'strike': sell_ce_strike, 
                'type': 'CE', 
                'action': 'SELL', 
                'qty': lot_size * lots
            },
            {
                'strike': sell_pe_strike, 
                'type': 'PE', 
                'action': 'SELL', 
                'qty': lot_size * lots
            },
            {
                'strike': buy_ce_strike, 
                'type': 'CE', 
                'action': 'BUY', 
                'qty': lot_size * lots
            },
            {
                'strike': buy_pe_strike, 
                'type': 'PE', 
                'action': 'BUY', 
                'qty': lot_size * lots
            }
        ]
        
        # Calculate totals in rupees
        total_max_loss = max_loss * lot_size * lots
        total_max_profit = net_credit * lot_size * lots
        
        # Target and stop loss
        target_decay_pct = self.config.get('target_decay_pct', 0.6)
        stop_loss_multiplier = self.config.get('stop_loss_multiplier', 1.5)
        
        target = net_credit * target_decay_pct  # 60% of credit (40% remains)
        stop_loss = net_credit * stop_loss_multiplier  # 150% of credit
        
        # Build reason string
        reason = (
            f"Expiry day theta decay, {instrument} {atm_strike} Iron Butterfly, "
            f"{net_credit:.0f} credit collected"
        )
        
        trade_setup = TradeSetup(
            strategy_id=self.strategy_id,
            instrument=instrument,
            direction='NEUTRAL',
            structure='IRON_BUTTERFLY',
            legs=legs,
            entry_price=net_credit,
            stop_loss=stop_loss,
            target=target,
            max_loss=total_max_loss,
            max_profit=total_max_profit,
            confidence=0.60,  # Conservative confidence for expiry day
            reason=reason,
            spot_price=spot,
            vix_at_entry=features.get('vix_level', 15),
            regime='EXPIRY_DAY'
        )
        
        # Validate trade setup
        is_valid, validation_reason = trade_setup.validate()
        if not is_valid:
            logger.warning(f"[{self.name}] Invalid trade setup: {validation_reason}")
            return None
        
        logger.info(
            f"[{self.name}] Trade setup created: {instrument} Iron Butterfly "
            f"at {atm_strike}, credit=₹{net_credit:.2f}, "
            f"max_loss=₹{total_max_loss:.2f}, max_profit=₹{total_max_profit:.2f}"
        )
        
        return trade_setup
    
    def check_exit(self, features: Dict, position: Dict) -> Optional[str]:
        """
        Check if exit conditions are met for an open Iron Butterfly position.
        
        Args:
            features: Current market features
            position: Current position details
        
        Returns:
            Exit reason string if should exit, else None
        """
        if not position:
            return None
        
        # Get current position value
        instrument = position.get('instrument', 'NIFTY')
        chain = self.context.get_option_chain(instrument)
        
        current_value = self._calculate_position_value(position, chain)
        entry_credit = position.get('entry_price', 0)
        
        if entry_credit <= 0:
            logger.warning(f"[{self.name}] Invalid entry_credit: {entry_credit}")
            return None
        
        # Calculate decay percentage
        # Target: current_value <= entry_credit * (1 - target_decay_pct)
        # i.e., if target_decay_pct = 0.6, we want current_value <= 40% of entry
        decay_pct = 1 - (current_value / entry_credit) if entry_credit > 0 else 0
        
        logger.debug(
            f"[{self.name}] Position status: "
            f"entry={entry_credit:.2f}, current={current_value:.2f}, "
            f"decay={decay_pct:.1%}"
        )
        
        # =====================================================================
        # EXIT CONDITION 1: Target hit (60% decay)
        # =====================================================================
        target_decay = self.config.get('target_decay_pct', 0.6)
        if decay_pct >= target_decay:
            logger.info(
                f"[{self.name}] Target hit: {decay_pct:.1%} decay >= {target_decay:.1%}"
            )
            return 'TARGET_HIT'
        
        # =====================================================================
        # EXIT CONDITION 2: Stop loss (150% of credit)
        # =====================================================================
        stop_loss_mult = self.config.get('stop_loss_multiplier', 1.5)
        if current_value >= entry_credit * stop_loss_mult:
            logger.info(
                f"[{self.name}] Stop loss hit: current={current_value:.2f} >= "
                f"{entry_credit * stop_loss_mult:.2f}"
            )
            return 'STOP_LOSS'
        
        # =====================================================================
        # EXIT CONDITION 3: Time exit (mandatory by 3:15 PM)
        # =====================================================================
        minutes_to_close = features.get('minutes_to_close', 60)
        mandatory_exit = self.config.get('mandatory_exit_minutes', 15)
        
        if minutes_to_close <= mandatory_exit:
            logger.info(
                f"[{self.name}] Mandatory EOD exit: "
                f"{minutes_to_close} min <= {mandatory_exit} min to close"
            )
            return 'EOD_EXIT'
        
        # =====================================================================
        # EXIT CONDITION 4: Breakout detected
        # =====================================================================
        mom_5 = abs(features.get('momentum_5', 0))
        breakout_threshold = self.config.get('breakout_threshold', 0.4)
        
        if mom_5 > breakout_threshold:
            logger.info(
                f"[{self.name}] Breakout detected: "
                f"|mom_5|={mom_5:.3f} > {breakout_threshold}"
            )
            return 'BREAKOUT_EXIT'
        
        # No exit condition met - hold position
        return None
    
    def _calculate_position_value(self, position: Dict, chain: Dict) -> float:
        """
        Calculate current value of Iron Butterfly position.
        
        For Iron Butterfly (net credit position):
        - Current value = cost to close all legs
        - Profit = Entry credit - Current value
        
        Args:
            position: Position with 'legs' list
            chain: Current option chain prices
        
        Returns:
            Current position value (cost to close)
        """
        if not chain:
            # If no chain data, assume some decay
            entry_credit = position.get('entry_price', 0)
            entry_time = position.get('entry_time', 0)
            
            if entry_time:
                # Estimate decay: ~10% per 30 minutes on expiry day
                minutes_held = (time.time() - entry_time) / 60
                decay_factor = 0.1 * (minutes_held / 30)
                return entry_credit * (1 - min(decay_factor, 0.6))
            
            return entry_credit
        
        legs = position.get('legs', [])
        if not legs:
            return position.get('entry_price', 0)
        
        total_value = 0.0
        
        for leg in legs:
            strike = leg.get('strike', 0)
            opt_type = leg.get('type', '')
            action = leg.get('action', '')
            
            key = f'{strike}{opt_type}'
            current_price = 0.0
            
            if key in chain:
                current_price = chain[key].get('ltp', 0)
            
            # For closing:
            # - Short legs need to be bought back (cost)
            # - Long legs can be sold (credit)
            if action == 'SELL':
                total_value += current_price  # Cost to buy back
            elif action == 'BUY':
                total_value -= current_price  # Credit from selling
        
        return max(total_value, 0)  # Can't be negative
    
    def get_trade_metrics(self, position: Dict, chain: Dict) -> Dict:
        """
        Get detailed metrics for an open position.
        
        Args:
            position: Current position
            chain: Option chain prices
        
        Returns:
            Dict with detailed trade metrics
        """
        entry_credit = position.get('entry_price', 0)
        current_value = self._calculate_position_value(position, chain)
        lot_size = position.get('lot_size', 25)
        lots = position.get('lots', 1)
        
        pnl_points = entry_credit - current_value
        pnl_rupees = pnl_points * lot_size * lots
        decay_pct = 1 - (current_value / entry_credit) if entry_credit > 0 else 0
        
        entry_time = position.get('entry_time', 0)
        hold_time = (time.time() - entry_time) / 60 if entry_time else 0
        
        return {
            'entry_credit': entry_credit,
            'current_value': current_value,
            'pnl_points': pnl_points,
            'pnl_rupees': pnl_rupees,
            'decay_pct': decay_pct,
            'hold_time_minutes': hold_time,
            'lots': lots,
            'lot_size': lot_size,
            'max_loss': position.get('max_loss', 0),
            'max_profit': position.get('max_profit', 0),
            'is_expiry_day': True,
            'instrument': position.get('instrument', 'NIFTY')
        }


# =============================================================================
# STRATEGY INSTANCE FACTORY
# =============================================================================

def create_expiry_day_strategy(
    config: Dict = None,
    context: StrategyContext = None
) -> ExpiryDayStrategy:
    """
    Factory function to create configured ExpiryDayStrategy.
    
    Args:
        config: Strategy configuration overrides
        context: Strategy context with Redis client
    
    Returns:
        Configured ExpiryDayStrategy instance
    """
    return ExpiryDayStrategy(config=config, context=context)


# =============================================================================
# TESTING / CLI
# =============================================================================

if __name__ == '__main__':
    import json
    
    # Create strategy instance
    strategy = ExpiryDayStrategy()
    
    # Check if today is expiry day
    today = datetime.now()
    print("=" * 60)
    print("Expiry Day Strategy - Configuration Test")
    print("=" * 60)
    print(f"\nToday: {today.strftime('%A, %B %d, %Y')}")
    print(f"Weekday: {today.weekday()} (0=Mon, 3=Thu)")
    print(f"Is NIFTY expiry: {strategy.is_expiry_day('NIFTY')}")
    print(f"Is BANKNIFTY expiry: {strategy.is_expiry_day('BANKNIFTY')}")
    print(f"Expiry instrument: {strategy.get_expiry_instrument()}")
    
    # Test entry conditions with sample data
    sample_features = {
        'spot_price': 24500,
        'minutes_since_open': 210,   # 12:45 PM (within window)
        'minutes_to_close': 165,     # 2:45 PM
        'momentum_5': 0.08,          # Low momentum
        'vix_level': 14,             # Normal VIX
    }
    
    sample_prediction = {
        'regime': 'RANGE_BOUND',
        'confidence': 0.65,
    }
    
    print("\n" + "=" * 60)
    print("Entry Test (simulating expiry day)")
    print("=" * 60)
    print(f"\nFeatures: {json.dumps(sample_features, indent=2)}")
    
    # Force expiry day for testing
    original_is_expiry = strategy.is_expiry_day
    strategy.is_expiry_day = lambda x='NIFTY': True
    
    # Test entry
    trade_setup = strategy.check_entry(sample_features, sample_prediction)
    
    if trade_setup:
        print(f"\n--- TRADE SETUP GENERATED ---")
        print(json.dumps(trade_setup.to_dict(), indent=2))
    else:
        print("\nNo trade setup generated")
    
    # Restore original method
    strategy.is_expiry_day = original_is_expiry
    
    # Test exit conditions
    print("\n" + "=" * 60)
    print("Exit Condition Test")
    print("=" * 60)
    
    sample_position = {
        'instrument': 'NIFTY',
        'entry_price': 80,           # ₹80 credit received
        'entry_time': time.time() - 1800,  # 30 minutes ago
        'lot_size': 25,
        'lots': 1,
        'max_loss': 500,             # (100 - 80) * 25
        'max_profit': 2000,          # 80 * 25
        'legs': [
            {'strike': 24500, 'type': 'CE', 'action': 'SELL', 'qty': 25},
            {'strike': 24500, 'type': 'PE', 'action': 'SELL', 'qty': 25},
            {'strike': 24600, 'type': 'CE', 'action': 'BUY', 'qty': 25},
            {'strike': 24400, 'type': 'PE', 'action': 'BUY', 'qty': 25}
        ]
    }
    
    # Scenario 1: Normal conditions
    print("\nScenario 1: Normal conditions (hold)")
    sample_features['momentum_5'] = 0.1
    sample_features['minutes_to_close'] = 120
    exit_reason = strategy.check_exit(sample_features, sample_position)
    print(f"Exit reason: {exit_reason}")
    
    # Scenario 2: Breakout
    print("\nScenario 2: Breakout detected")
    sample_features['momentum_5'] = 0.5
    exit_reason = strategy.check_exit(sample_features, sample_position)
    print(f"Exit reason: {exit_reason}")
    
    # Scenario 3: EOD mandatory exit
    print("\nScenario 3: Mandatory EOD exit (3:15 PM)")
    sample_features['momentum_5'] = 0.1
    sample_features['minutes_to_close'] = 10
    exit_reason = strategy.check_exit(sample_features, sample_position)
    print(f"Exit reason: {exit_reason}")
    
    print("\n" + "=" * 60)
    print("Strategy testing complete!")
    print("=" * 60)

