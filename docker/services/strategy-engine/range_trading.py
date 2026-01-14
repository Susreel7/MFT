"""
MFT Trading System - Range Trading Strategy
============================================

Sell credit spreads in range-bound, high IV environments.

Win rate target: 65%+
Risk:Reward: 2:1 (accept lower reward for higher probability)

Strategy Logic:
- Identify range-bound market regime from ML predictions
- Confirm elevated IV (more premium to collect)
- Validate low momentum and balanced sentiment
- Sell bear call spread (credit spread)
- Time decay (theta) works in our favor
- 70%+ of options expire worthless

Entry Conditions (ALL must be true):
1. Regime is RANGE_BOUND (not trending)
2. IV rank >= 40 (elevated IV for premium)
3. VIX between 14 and 22 (elevated but not extreme)
4. Low momentum (mom_5 <= 0.15, mom_10 <= 0.25)
5. Balanced PCR between 0.7 and 1.4

Exit Conditions:
1. Target hit (50% of credit collected)
2. Stop loss (100% loss - spread doubled against us)
3. Breakout detected (momentum spike > 0.4)
4. EOD profit take (near close with profit)

Author: MFT Trading System
"""

import time
import logging
from typing import Optional, Dict, List
from datetime import datetime

from base_strategy import (
    BaseStrategy, 
    TradeSetup, 
    SpreadLeg,
    Position,
    StrategyContext,
    create_bear_call_spread,
    create_bull_put_spread,
    create_iron_condor,
    calculate_spread_metrics
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class RangeTradingStrategy(BaseStrategy):
    """
    Sell credit spreads in range-bound, high IV environments.
    
    Win rate target: 65%+
    Risk:Reward: 2:1 (accept lower reward for higher probability)
    
    WHY THIS WORKS:
    - Sell premium when market is range-bound and IV is elevated
    - Time decay (theta) works in your favor
    - 70%+ of options expire worthless
    - High win rate compensates for lower risk/reward
    
    Credit spreads are chosen because:
    - Defined risk (max loss = spread width - credit)
    - Theta positive (time works for us)
    - High probability of profit when range-bound
    - Can profit even if market moves slightly
    """
    
    # Strategy-specific parameters
    DEFAULT_CONFIG = {
        'strategy_id': 'range_trading',
        'name': 'Range Trading (Credit Spread)',
        
        # Entry thresholds
        'min_iv_rank': 40,                  # IV must be above 40th percentile
        'min_vix': 14,                       # Minimum VIX for premium
        'max_vix': 22,                       # Maximum VIX (not extreme fear)
        'max_momentum_5': 0.15,              # Max 5-min momentum
        'max_momentum_10': 0.25,             # Max 10-min momentum
        'min_pcr': 0.7,                      # Min PCR (not too bullish)
        'max_pcr': 1.4,                      # Max PCR (not too bearish)
        
        # Position sizing
        'max_lots': 2,                       # Maximum lots per trade
        'max_loss_per_trade': 600,           # ₹ max loss per trade
        
        # Exit parameters
        'target_pct': 0.5,                   # Target 50% of credit
        'stop_loss_multiplier': 2.0,         # Stop at 2x credit (100% loss)
        'breakout_threshold': 0.4,           # Exit on momentum > 0.4
        'eod_exit_minutes': 30,              # Take profit before close
        
        # Spread parameters
        'otm_distance': 100,                 # Points OTM for short strike
        'spread_width': 50,                  # Spread width
        'default_instrument': 'NIFTY',
        
        # Risk controls
        'max_daily_trades': 2,
        'max_daily_loss': -2500,
        'no_trade_first_minutes': 15,
        'no_trade_last_minutes': 30,
    }
    
    def __init__(self, config: Dict = None, context: StrategyContext = None):
        # Merge default config with provided config
        merged_config = {**self.DEFAULT_CONFIG, **(config or {})}
        super().__init__(merged_config)
        
        self.context = context or StrategyContext()
        
        # Strategy-specific state
        self.entry_timestamp = None
        
        logger.info(
            f"Initialized {self.name} with IV rank threshold={merged_config['min_iv_rank']}, "
            f"VIX range={merged_config['min_vix']}-{merged_config['max_vix']}"
        )
    
    def check_entry(self, features: Dict, prediction: Dict) -> Optional[TradeSetup]:
        """
        Check if entry conditions are met for range trading.
        
        Args:
            features: Current market features from Feature Engine
                Required keys: iv_rank, vix_level, momentum_5, momentum_10,
                pcr_oi, spot_price
            prediction: ML predictions from Prediction Engine
                Required keys: regime
        
        Returns:
            TradeSetup if all entry conditions met, else None
        """
        # =====================================================================
        # PRE-FLIGHT CHECKS (from BaseStrategy)
        # =====================================================================
        can_trade, reason = self.can_trade(features)
        if not can_trade:
            logger.debug(f"[{self.name}] Cannot trade: {reason}")
            return None
        
        # =====================================================================
        # ENTRY CONDITION 1: Range-bound regime (NOT trending)
        # =====================================================================
        regime = prediction.get('regime', '')
        
        if regime not in ['RANGE_BOUND']:
            logger.debug(f"[{self.name}] Not range-bound regime: {regime}")
            return None
        
        # =====================================================================
        # ENTRY CONDITION 2: Elevated IV (more premium to collect)
        # =====================================================================
        iv_rank = features.get('iv_rank', 50)
        min_iv_rank = self.config.get('min_iv_rank', 40)
        
        if iv_rank < min_iv_rank:
            logger.debug(
                f"[{self.name}] IV rank too low: "
                f"{iv_rank:.1f}% < {min_iv_rank}%"
            )
            return None
        
        # =====================================================================
        # ENTRY CONDITION 3: VIX elevated but not extreme
        # =====================================================================
        vix = features.get('vix_level', 15)
        min_vix = self.config.get('min_vix', 14)
        max_vix = self.config.get('max_vix', 22)
        
        if vix < min_vix:
            logger.debug(f"[{self.name}] VIX too low: {vix} < {min_vix}")
            return None
        
        if vix > max_vix:
            logger.debug(f"[{self.name}] VIX too high: {vix} > {max_vix}")
            return None
        
        # =====================================================================
        # ENTRY CONDITION 4: Low momentum (market not moving)
        # =====================================================================
        mom_5 = abs(features.get('momentum_5', 0))
        mom_10 = abs(features.get('momentum_10', 0))
        max_mom_5 = self.config.get('max_momentum_5', 0.15)
        max_mom_10 = self.config.get('max_momentum_10', 0.25)
        
        if mom_5 > max_mom_5:
            logger.debug(
                f"[{self.name}] 5-min momentum too high: "
                f"{mom_5:.3f} > {max_mom_5}"
            )
            return None
        
        if mom_10 > max_mom_10:
            logger.debug(
                f"[{self.name}] 10-min momentum too high: "
                f"{mom_10:.3f} > {max_mom_10}"
            )
            return None
        
        # =====================================================================
        # ENTRY CONDITION 5: Balanced PCR (no extreme sentiment)
        # =====================================================================
        pcr = features.get('pcr_oi', 1.0)
        min_pcr = self.config.get('min_pcr', 0.7)
        max_pcr = self.config.get('max_pcr', 1.4)
        
        if pcr < min_pcr:
            logger.debug(
                f"[{self.name}] PCR too low (too bullish): "
                f"{pcr:.2f} < {min_pcr}"
            )
            return None
        
        if pcr > max_pcr:
            logger.debug(
                f"[{self.name}] PCR too high (too bearish): "
                f"{pcr:.2f} > {max_pcr}"
            )
            return None
        
        # =====================================================================
        # ALL CONDITIONS MET - CREATE TRADE SETUP
        # =====================================================================
        logger.info(
            f"[{self.name}] All entry conditions met! "
            f"Regime={regime}, IV Rank={iv_rank:.1f}%, VIX={vix:.1f}, "
            f"Mom5={mom_5:.3f}, Mom10={mom_10:.3f}, PCR={pcr:.2f}"
        )
        
        return self.create_credit_spread(features, prediction)
    
    def create_credit_spread(
        self, 
        features: Dict,
        prediction: Dict
    ) -> TradeSetup:
        """
        Create a credit spread (bear call spread) trade setup.
        
        Args:
            features: Market features for context
            prediction: ML prediction data
        
        Returns:
            TradeSetup with complete trade configuration
        """
        instrument = self.config.get('default_instrument', 'NIFTY')
        lot_size = self.get_lot_size(instrument)
        otm_distance = self.config.get('otm_distance', 100)
        spread_width = self.config.get('spread_width', 50)
        
        spot = features.get('spot_price', features.get('last_price', 0))
        if spot <= 0:
            logger.error(f"[{self.name}] Invalid spot price: {spot}")
            return None
        
        # Find ATM strike
        atm_strike = self.find_atm_strike(spot, instrument)
        
        # Get option chain from context
        chain = self.context.get_option_chain(instrument)
        
        # Sell OTM Call Spread (bear call spread)
        # Short CE at ATM + otm_distance
        # Long CE at ATM + otm_distance + spread_width
        sell_ce_strike = atm_strike + otm_distance
        buy_ce_strike = sell_ce_strike + spread_width
        
        # Get prices from option chain
        sell_ce_key = f'{sell_ce_strike}CE'
        buy_ce_key = f'{buy_ce_strike}CE'
        
        sell_ce_price = 0.0
        buy_ce_price = 0.0
        
        if chain:
            if sell_ce_key in chain:
                sell_ce_price = chain[sell_ce_key].get('ltp', 0)
            if buy_ce_key in chain:
                buy_ce_price = chain[buy_ce_key].get('ltp', 0)
        
        # If no chain data, estimate prices
        if sell_ce_price == 0:
            # Rough estimate: OTM premium decays with distance
            # ATM is ~1.5% of spot, OTM at 100 points is ~0.8%
            sell_ce_price = spot * 0.008
        if buy_ce_price == 0:
            # Further OTM is cheaper
            buy_ce_price = spot * 0.005
        
        # Calculate spread economics
        credit = sell_ce_price - buy_ce_price
        max_loss = spread_width - credit  # Spread width - credit received
        max_profit = credit
        
        # Validate credit spread economics
        if credit <= 0:
            logger.warning(f"[{self.name}] Invalid spread: no credit received")
            credit = max(credit, 5)  # Minimum ₹5 credit
        
        # Position sizing
        max_loss_target = self.config.get('max_loss_per_trade', 600)
        max_lots = self.config.get('max_lots', 2)
        
        # Calculate lots: max_loss_target / (max_loss * lot_size)
        lots = min(
            int(max_loss_target / (max_loss * lot_size)),
            max_lots
        )
        lots = max(lots, 1)  # At least 1 lot
        
        # Create leg structures
        legs = [
            {
                'strike': sell_ce_strike, 
                'type': 'CE', 
                'action': 'SELL', 
                'qty': lot_size * lots
            },
            {
                'strike': buy_ce_strike, 
                'type': 'CE', 
                'action': 'BUY', 
                'qty': lot_size * lots
            }
        ]
        
        # Calculate actual max loss/profit in rupees
        total_max_loss = max_loss * lot_size * lots
        total_max_profit = credit * lot_size * lots
        
        # Target and stop loss
        target_pct = self.config.get('target_pct', 0.5)
        stop_loss_multiplier = self.config.get('stop_loss_multiplier', 2.0)
        
        target = credit * target_pct  # 50% of credit
        stop_loss = credit * stop_loss_multiplier  # Stop at 2x credit (100% loss)
        
        # Build reason string
        iv_rank = features.get('iv_rank', 50)
        reason = (
            f"Range-bound market, IV rank {iv_rank:.0f}%, "
            f"selling {sell_ce_strike}/{buy_ce_strike} CE spread for ₹{credit:.1f} credit"
        )
        
        trade_setup = TradeSetup(
            strategy_id=self.strategy_id,
            instrument=instrument,
            direction='NEUTRAL',
            structure='CREDIT_SPREAD',
            legs=legs,
            entry_price=credit,  # Credit received
            stop_loss=stop_loss,
            target=target,
            max_loss=total_max_loss,
            max_profit=total_max_profit,
            confidence=0.65,  # Fixed confidence for credit spreads
            reason=reason,
            spot_price=spot,
            vix_at_entry=features.get('vix_level', 15),
            regime=prediction.get('regime', 'RANGE_BOUND')
        )
        
        # Validate trade setup
        is_valid, validation_reason = trade_setup.validate()
        if not is_valid:
            logger.warning(f"[{self.name}] Invalid trade setup: {validation_reason}")
            return None
        
        logger.info(
            f"[{self.name}] Trade setup created: "
            f"SELL {sell_ce_strike} CE / BUY {buy_ce_strike} CE, "
            f"credit=₹{credit:.2f}, max_loss=₹{total_max_loss:.2f}, "
            f"max_profit=₹{total_max_profit:.2f}"
        )
        
        return trade_setup
    
    def create_iron_condor(
        self, 
        features: Dict,
        prediction: Dict
    ) -> TradeSetup:
        """
        Create an Iron Condor trade setup (alternative to single credit spread).
        
        Iron Condor = Bear Call Spread + Bull Put Spread
        - Collects premium on both sides
        - Profits from range-bound market
        - Wider profit zone but higher margin
        
        Args:
            features: Market features
            prediction: ML prediction
        
        Returns:
            TradeSetup with Iron Condor configuration
        """
        instrument = self.config.get('default_instrument', 'NIFTY')
        lot_size = self.get_lot_size(instrument)
        otm_distance = self.config.get('otm_distance', 100)
        spread_width = self.config.get('spread_width', 50)
        
        spot = features.get('spot_price', features.get('last_price', 0))
        atm_strike = self.find_atm_strike(spot, instrument)
        
        chain = self.context.get_option_chain(instrument)
        
        # Call side (upper wing)
        sell_ce_strike = atm_strike + otm_distance
        buy_ce_strike = sell_ce_strike + spread_width
        
        # Put side (lower wing)
        sell_pe_strike = atm_strike - otm_distance
        buy_pe_strike = sell_pe_strike - spread_width
        
        # Get prices
        def get_price(strike, opt_type, default_pct):
            key = f'{strike}{opt_type}'
            if chain and key in chain:
                return chain[key].get('ltp', spot * default_pct)
            return spot * default_pct
        
        sell_ce_price = get_price(sell_ce_strike, 'CE', 0.008)
        buy_ce_price = get_price(buy_ce_strike, 'CE', 0.005)
        sell_pe_price = get_price(sell_pe_strike, 'PE', 0.008)
        buy_pe_price = get_price(buy_pe_strike, 'PE', 0.005)
        
        # Total credit from both sides
        call_credit = sell_ce_price - buy_ce_price
        put_credit = sell_pe_price - buy_pe_price
        total_credit = call_credit + put_credit
        
        # Max loss is spread width - total credit (only one side can be breached)
        max_loss = spread_width - total_credit
        
        # Position sizing
        max_loss_target = self.config.get('max_loss_per_trade', 600)
        max_lots = self.config.get('max_lots', 2)
        lots = min(int(max_loss_target / (max_loss * lot_size)), max_lots)
        lots = max(lots, 1)
        
        legs = [
            {'strike': sell_ce_strike, 'type': 'CE', 'action': 'SELL', 'qty': lot_size * lots},
            {'strike': buy_ce_strike, 'type': 'CE', 'action': 'BUY', 'qty': lot_size * lots},
            {'strike': sell_pe_strike, 'type': 'PE', 'action': 'SELL', 'qty': lot_size * lots},
            {'strike': buy_pe_strike, 'type': 'PE', 'action': 'BUY', 'qty': lot_size * lots}
        ]
        
        total_max_loss = max_loss * lot_size * lots
        total_max_profit = total_credit * lot_size * lots
        
        iv_rank = features.get('iv_rank', 50)
        reason = (
            f"Range-bound Iron Condor, IV rank {iv_rank:.0f}%, "
            f"credit=₹{total_credit:.1f}"
        )
        
        return TradeSetup(
            strategy_id=self.strategy_id + '_ic',
            instrument=instrument,
            direction='NEUTRAL',
            structure='IRON_CONDOR',
            legs=legs,
            entry_price=total_credit,
            stop_loss=total_credit * 2,
            target=total_credit * 0.5,
            max_loss=total_max_loss,
            max_profit=total_max_profit,
            confidence=0.65,
            reason=reason,
            spot_price=spot,
            vix_at_entry=features.get('vix_level', 15),
            regime='RANGE_BOUND'
        )
    
    def check_exit(self, features: Dict, position: Dict) -> Optional[str]:
        """
        Check if exit conditions are met for an open credit spread position.
        
        Args:
            features: Current market features
            position: Current position details with keys:
                - entry_price: Initial credit received
                - entry_time: Entry timestamp
                - legs: List of leg details
        
        Returns:
            Exit reason string if should exit, else None
        """
        if not position:
            return None
        
        # Get current spread value from option chain
        instrument = position.get('instrument', 'NIFTY')
        chain = self.context.get_option_chain(instrument)
        
        current_value = self._calculate_spread_value(position, chain)
        entry_credit = position.get('entry_price', 0)
        
        if entry_credit <= 0:
            logger.warning(f"[{self.name}] Invalid entry_credit: {entry_credit}")
            return None
        
        # Calculate P&L (credit spread: profit = entry - current)
        pnl = entry_credit - current_value
        pnl_pct = pnl / entry_credit if entry_credit > 0 else 0
        
        logger.debug(
            f"[{self.name}] Position P&L: {pnl_pct:.1%}, "
            f"entry_credit={entry_credit:.2f}, current_value={current_value:.2f}"
        )
        
        # =====================================================================
        # EXIT CONDITION 1: Target hit (50% of credit collected)
        # =====================================================================
        target_pct = self.config.get('target_pct', 0.5)
        if pnl_pct >= target_pct:
            logger.info(f"[{self.name}] Target hit: {pnl_pct:.1%} >= {target_pct:.1%}")
            return 'TARGET_HIT'
        
        # =====================================================================
        # EXIT CONDITION 2: Stop loss (100% loss - spread doubled)
        # =====================================================================
        stop_loss_pct = 1.0  # 100% loss
        if pnl_pct <= -stop_loss_pct:
            logger.info(f"[{self.name}] Stop loss hit: {pnl_pct:.1%} <= -{stop_loss_pct:.1%}")
            return 'STOP_LOSS'
        
        # =====================================================================
        # EXIT CONDITION 3: Breakout detected - exit immediately
        # =====================================================================
        mom_5 = features.get('momentum_5', 0)
        breakout_threshold = self.config.get('breakout_threshold', 0.4)
        
        if abs(mom_5) > breakout_threshold:
            logger.info(
                f"[{self.name}] Breakout detected: "
                f"|mom_5|={abs(mom_5):.3f} > {breakout_threshold}"
            )
            return 'BREAKOUT_EXIT'
        
        # =====================================================================
        # EXIT CONDITION 4: EOD profit take (near close with profit)
        # =====================================================================
        minutes_to_close = features.get('minutes_to_close', 375)
        eod_exit_minutes = self.config.get('eod_exit_minutes', 30)
        
        if minutes_to_close < eod_exit_minutes and pnl > 0:
            logger.info(
                f"[{self.name}] EOD profit take: "
                f"{minutes_to_close} min to close, P&L={pnl:.2f}"
            )
            return 'EOD_PROFIT_TAKE'
        
        # No exit condition met - hold position
        return None
    
    def _calculate_spread_value(self, position: Dict, chain: Dict) -> float:
        """
        Calculate current value of a credit spread position.
        
        For credit spreads:
        - Entry value is credit received (positive)
        - Current value is cost to close (buy back short, sell long)
        - Profit = Entry credit - Current value to close
        
        Args:
            position: Position with 'legs' list
            chain: Current option chain prices
        
        Returns:
            Current spread value (cost to close)
        """
        if not chain:
            # If no chain data, assume no change
            return position.get('entry_price', 0)
        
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
        
        return total_value
    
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
        current_value = self._calculate_spread_value(position, chain)
        lot_size = position.get('lot_size', 25)
        lots = position.get('lots', 1)
        
        pnl_points = entry_credit - current_value
        pnl_rupees = pnl_points * lot_size * lots
        pnl_pct = (pnl_points / entry_credit * 100) if entry_credit > 0 else 0
        
        entry_time = position.get('entry_time', 0)
        hold_time = (time.time() - entry_time) / 60 if entry_time else 0
        
        return {
            'entry_credit': entry_credit,
            'current_value': current_value,
            'pnl_points': pnl_points,
            'pnl_rupees': pnl_rupees,
            'pnl_pct': pnl_pct,
            'hold_time_minutes': hold_time,
            'lots': lots,
            'lot_size': lot_size,
            'max_loss': position.get('max_loss', 0),
            'max_profit': position.get('max_profit', 0),
            'theta_benefit': self._estimate_theta_decay(position, hold_time)
        }
    
    def _estimate_theta_decay(self, position: Dict, hold_time_minutes: float) -> float:
        """
        Estimate theta decay benefit for the position.
        
        Args:
            position: Current position
            hold_time_minutes: Minutes held
        
        Returns:
            Estimated theta decay in rupees
        """
        # Rough theta estimate: credit spreads decay ~0.1-0.3% per hour
        # depending on DTE and moneyness
        entry_credit = position.get('entry_price', 0)
        lot_size = position.get('lot_size', 25)
        lots = position.get('lots', 1)
        
        # Assume ~0.15% per hour average theta
        hours_held = hold_time_minutes / 60
        theta_pct = 0.0015 * hours_held
        
        return theta_pct * entry_credit * lot_size * lots


# =============================================================================
# STRATEGY INSTANCE FACTORY
# =============================================================================

def create_range_trading_strategy(
    config: Dict = None,
    context: StrategyContext = None
) -> RangeTradingStrategy:
    """
    Factory function to create configured RangeTradingStrategy.
    
    Args:
        config: Strategy configuration overrides
        context: Strategy context with Redis client
    
    Returns:
        Configured RangeTradingStrategy instance
    """
    return RangeTradingStrategy(config=config, context=context)


# =============================================================================
# TESTING / CLI
# =============================================================================

if __name__ == '__main__':
    import json
    
    # Create strategy instance
    strategy = RangeTradingStrategy()
    
    # Test entry conditions with sample data
    sample_features = {
        'spot_price': 24500,
        'iv_rank': 55,               # Above 40th percentile
        'vix_level': 17,             # In range (14-22)
        'momentum_5': 0.05,          # Low momentum
        'momentum_10': 0.08,         # Low momentum
        'pcr_oi': 1.05,              # Balanced PCR
        'minutes_since_open': 60,
        'minutes_to_close': 315,
    }
    
    sample_prediction = {
        'regime': 'RANGE_BOUND',
        'confidence': 0.68,
    }
    
    print("=" * 60)
    print("Range Trading Strategy - Entry Test")
    print("=" * 60)
    print(f"\nFeatures: {json.dumps(sample_features, indent=2)}")
    print(f"\nPrediction: {json.dumps(sample_prediction, indent=2)}")
    
    # Test entry
    trade_setup = strategy.check_entry(sample_features, sample_prediction)
    
    if trade_setup:
        print(f"\n--- TRADE SETUP GENERATED ---")
        print(json.dumps(trade_setup.to_dict(), indent=2))
    else:
        print("\nNo trade setup generated (conditions not met)")
    
    # Test with non-range regime
    print("\n" + "=" * 60)
    print("Test with TRENDING_UP regime (should not trade)")
    print("=" * 60)
    
    sample_prediction['regime'] = 'TRENDING_UP'
    trade_setup = strategy.check_entry(sample_features, sample_prediction)
    print(f"Trade setup: {trade_setup}")
    
    # Test exit conditions
    print("\n" + "=" * 60)
    print("Exit Condition Test")
    print("=" * 60)
    
    sample_prediction['regime'] = 'RANGE_BOUND'
    
    sample_position = {
        'instrument': 'NIFTY',
        'entry_price': 25,           # ₹25 credit received
        'entry_time': time.time() - 600,  # 10 minutes ago
        'lot_size': 25,
        'lots': 1,
        'max_loss': 625,             # (50 - 25) * 25
        'max_profit': 625,           # 25 * 25
        'legs': [
            {'strike': 24600, 'type': 'CE', 'action': 'SELL', 'qty': 25},
            {'strike': 24650, 'type': 'CE', 'action': 'BUY', 'qty': 25}
        ]
    }
    
    # Scenario 1: Normal conditions
    print("\nScenario 1: Normal conditions (hold)")
    sample_features['momentum_5'] = 0.1
    exit_reason = strategy.check_exit(sample_features, sample_position)
    print(f"Exit reason: {exit_reason}")
    
    # Scenario 2: Breakout
    print("\nScenario 2: Breakout detected")
    sample_features['momentum_5'] = 0.5
    exit_reason = strategy.check_exit(sample_features, sample_position)
    print(f"Exit reason: {exit_reason}")
    
    # Scenario 3: EOD with profit
    print("\nScenario 3: Near EOD with profit")
    sample_features['momentum_5'] = 0.1
    sample_features['minutes_to_close'] = 20
    exit_reason = strategy.check_exit(sample_features, sample_position)
    print(f"Exit reason: {exit_reason}")
    
    print("\n" + "=" * 60)
    print("Strategy testing complete!")
    print("=" * 60)

