"""
MFT Trading System - Momentum Breakout Strategy
================================================

Trade breakouts from range-bound conditions using debit spreads.

Win rate target: 45%+
Risk:Reward: 1:2 minimum

Strategy Logic:
- Detect ATR compression (range squeeze about to expand)
- Confirm breakout direction with ML prediction
- Validate momentum and order flow alignment
- Enter bull call spread (bullish) or bear put spread (bearish)
- Exit at target (50% of max profit), stop loss (50%), or time stop (15 min)

Entry Conditions (ALL must be true):
1. ATR compression < 0.7 (range squeeze detected)
2. VIX between 11 and 20 (normal market conditions)
3. ML prediction confidence >= 0.65
4. Direction signal: TRENDING_UP or TRENDING_DOWN
5. Momentum confirmation (mom_5 aligned with direction)
6. Order flow confirmation (cumulative_delta aligned)

Exit Conditions:
1. Target hit (50% of max profit)
2. Stop loss hit (50% of premium lost)
3. Time stop (15 minutes max hold)
4. Momentum reversal detected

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
    create_bull_call_spread,
    create_bear_put_spread,
    calculate_spread_metrics
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class MomentumBreakoutStrategy(BaseStrategy):
    """
    Trade breakouts from range-bound conditions using debit spreads.
    
    Win rate target: 45%+
    Risk:Reward: 1:2 minimum
    
    This strategy identifies when the market is in a compressed range
    (low ATR) and is about to break out. It uses ML predictions and
    momentum confirmation to determine the direction, then enters
    a debit spread to capture the move.
    
    Debit spreads are chosen because:
    - Limited and defined risk (max loss = premium paid)
    - No margin requirement
    - Lower capital requirement than directional futures
    - Profitable even with moderate directional moves
    """
    
    # Strategy-specific parameters
    DEFAULT_CONFIG = {
        'strategy_id': 'momentum_breakout',
        'name': 'Momentum Breakout (Debit Spread)',
        
        # Entry thresholds
        'atr_compression_threshold': 0.7,   # ATR must be below this
        'min_vix': 11,                       # Minimum VIX
        'max_vix': 20,                       # Maximum VIX
        'confidence_threshold': 0.65,        # Minimum ML confidence
        'min_momentum': 0.1,                 # Minimum momentum for confirmation
        
        # Position sizing
        'max_lots': 2,                       # Maximum lots per trade
        'max_loss_per_trade': 600,           # ₹ max loss per trade
        'capital_per_trade_pct': 0.003,      # 0.3% of capital
        
        # Exit parameters
        'target_pct': 0.5,                   # Target 50% of max profit
        'stop_loss_pct': 0.5,                # Stop at 50% of premium lost
        'max_hold_minutes': 15,              # Maximum hold time
        'momentum_reversal_threshold': 0.2,  # Exit on momentum flip
        
        # Spread parameters
        'spread_width': 50,                  # NIFTY: 50 point spread width
        'default_instrument': 'NIFTY',
        
        # Risk controls (inherited from BaseStrategy)
        'max_daily_trades': 3,
        'max_daily_loss': -3000,
        'no_trade_first_minutes': 10,
        'no_trade_last_minutes': 45,
    }
    
    def __init__(self, config: Dict = None, context: StrategyContext = None):
        # Merge default config with provided config
        merged_config = {**self.DEFAULT_CONFIG, **(config or {})}
        super().__init__(merged_config)
        
        self.context = context or StrategyContext()
        
        # Strategy-specific state
        self.entry_timestamp = None
        
        logger.info(
            f"Initialized {self.name} with ATR threshold={merged_config['atr_compression_threshold']}, "
            f"confidence threshold={merged_config['confidence_threshold']}"
        )
    
    def check_entry(self, features: Dict, prediction: Dict) -> Optional[TradeSetup]:
        """
        Check if entry conditions are met for momentum breakout.
        
        Args:
            features: Current market features from Feature Engine
                Required keys: atr_compression, vix_level, momentum_5, 
                cumulative_delta, spot_price
            prediction: ML predictions from Prediction Engine
                Required keys: confidence, direction (or regime)
        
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
        # ENTRY CONDITION 1: Range squeeze detected (low ATR)
        # =====================================================================
        atr_compression = features.get('atr_compression', 1.0)
        atr_threshold = self.config.get('atr_compression_threshold', 0.7)
        
        if atr_compression > atr_threshold:
            logger.debug(
                f"[{self.name}] ATR not compressed enough: "
                f"{atr_compression:.2f} > {atr_threshold}"
            )
            return None
        
        # =====================================================================
        # ENTRY CONDITION 2: VIX in normal range
        # =====================================================================
        vix = features.get('vix_level', 15)
        min_vix = self.config.get('min_vix', 11)
        max_vix = self.config.get('max_vix', 20)
        
        if vix < min_vix:
            logger.debug(f"[{self.name}] VIX too low (complacent): {vix} < {min_vix}")
            return None
        
        if vix > max_vix:
            logger.debug(f"[{self.name}] VIX too high (fearful): {vix} > {max_vix}")
            return None
        
        # =====================================================================
        # ENTRY CONDITION 3: Clear direction signal from ML
        # =====================================================================
        confidence = prediction.get('confidence', 0)
        confidence_threshold = self.config.get('confidence_threshold', 0.65)
        
        if confidence < confidence_threshold:
            logger.debug(
                f"[{self.name}] Low ML confidence: "
                f"{confidence:.2f} < {confidence_threshold}"
            )
            return None
        
        # =====================================================================
        # ENTRY CONDITION 4: Direction must be trending
        # =====================================================================
        # Support both 'direction' and 'regime' keys
        direction = prediction.get('direction') or prediction.get('regime')
        
        if direction not in ['TRENDING_UP', 'TRENDING_DOWN']:
            logger.debug(f"[{self.name}] No trending direction: {direction}")
            return None
        
        is_bullish = direction == 'TRENDING_UP'
        
        # =====================================================================
        # ENTRY CONDITION 5: Momentum confirmation
        # =====================================================================
        mom_5 = features.get('momentum_5', 0)
        min_momentum = self.config.get('min_momentum', 0.1)
        
        if is_bullish and mom_5 < min_momentum:
            logger.debug(
                f"[{self.name}] Bullish but weak momentum: "
                f"{mom_5:.3f} < {min_momentum}"
            )
            return None
        
        if not is_bullish and mom_5 > -min_momentum:
            logger.debug(
                f"[{self.name}] Bearish but weak momentum: "
                f"{mom_5:.3f} > {-min_momentum}"
            )
            return None
        
        # =====================================================================
        # ENTRY CONDITION 6: Order flow confirmation
        # =====================================================================
        delta = features.get('cumulative_delta', 0)
        
        if is_bullish and delta < 0:
            logger.debug(f"[{self.name}] Bullish but negative delta: {delta}")
            return None
        
        if not is_bullish and delta > 0:
            logger.debug(f"[{self.name}] Bearish but positive delta: {delta}")
            return None
        
        # =====================================================================
        # ALL CONDITIONS MET - CREATE TRADE SETUP
        # =====================================================================
        logger.info(
            f"[{self.name}] All entry conditions met! "
            f"ATR={atr_compression:.2f}, VIX={vix:.1f}, "
            f"Confidence={confidence:.2f}, Direction={direction}"
        )
        
        spot = features.get('spot_price', features.get('last_price', 0))
        if spot <= 0:
            logger.error(f"[{self.name}] Invalid spot price: {spot}")
            return None
        
        return self.create_debit_spread(spot, is_bullish, features, prediction)
    
    def create_debit_spread(
        self, 
        spot: float, 
        is_bullish: bool, 
        features: Dict,
        prediction: Dict
    ) -> TradeSetup:
        """
        Create a debit spread trade setup.
        
        Args:
            spot: Current spot price
            is_bullish: True for bull call spread, False for bear put spread
            features: Market features for context
            prediction: ML prediction data
        
        Returns:
            TradeSetup with complete trade configuration
        """
        instrument = self.config.get('default_instrument', 'NIFTY')
        lot_size = self.get_lot_size(instrument)
        spread_width = self.config.get('spread_width', 50)
        
        # Find ATM strike (round to nearest strike interval)
        atm_strike = self.find_atm_strike(spot, instrument)
        
        # Get option chain from context
        chain = self.context.get_option_chain(instrument)
        
        if is_bullish:
            # Bull Call Spread: Buy ATM CE, Sell OTM CE
            buy_strike = atm_strike
            sell_strike = atm_strike + spread_width
            option_type = 'CE'
            direction = 'BULLISH'
        else:
            # Bear Put Spread: Buy ATM PE, Sell OTM PE
            buy_strike = atm_strike
            sell_strike = atm_strike - spread_width
            option_type = 'PE'
            direction = 'BEARISH'
        
        # Get prices from option chain
        buy_key = f'{buy_strike}{option_type}'
        sell_key = f'{sell_strike}{option_type}'
        
        buy_price = 0.0
        sell_price = 0.0
        
        if chain:
            # Try to get prices from chain
            if buy_key in chain:
                buy_price = chain[buy_key].get('ltp', 0)
            if sell_key in chain:
                sell_price = chain[sell_key].get('ltp', 0)
        
        # If no chain data, estimate prices based on typical premiums
        if buy_price == 0:
            # Rough estimate: ATM premium is ~1.5% of spot for weekly options
            buy_price = spot * 0.015 if is_bullish else spot * 0.012
        if sell_price == 0:
            # OTM premium is roughly 50-70% of ATM
            sell_price = buy_price * 0.6
        
        # Calculate spread economics
        net_debit = buy_price - sell_price
        max_profit = spread_width - net_debit
        max_loss = net_debit
        
        # Validate spread economics
        if net_debit <= 0:
            logger.warning(f"[{self.name}] Invalid spread: net_debit={net_debit}")
            net_debit = max(net_debit, 5)  # Minimum ₹5 debit
        
        # Position sizing
        # Max loss per trade should be 0.3% of capital = ₹600 (for ₹2L capital)
        max_loss_target = self.config.get('max_loss_per_trade', 600)
        max_lots = self.config.get('max_lots', 2)
        
        # Calculate lots: max_loss_target / (net_debit * lot_size)
        lots = min(
            int(max_loss_target / (net_debit * lot_size)),
            max_lots
        )
        lots = max(lots, 1)  # At least 1 lot
        
        # Create leg structures
        legs = [
            {
                'strike': buy_strike, 
                'type': option_type, 
                'action': 'BUY', 
                'qty': lot_size * lots
            },
            {
                'strike': sell_strike, 
                'type': option_type, 
                'action': 'SELL', 
                'qty': lot_size * lots
            }
        ]
        
        # Calculate actual max loss/profit in rupees
        total_max_loss = net_debit * lot_size * lots
        total_max_profit = max_profit * lot_size * lots
        
        # Target and stop loss based on percentages
        target_pct = self.config.get('target_pct', 0.5)
        stop_loss_pct = self.config.get('stop_loss_pct', 0.5)
        
        target = max_profit * target_pct
        stop_loss = net_debit * stop_loss_pct
        
        # Build reason string
        reason = (
            f"Momentum breakout {'bullish' if is_bullish else 'bearish'}, "
            f"ATR compressed ({features.get('atr_compression', 0):.2f}), "
            f"Mom5={features.get('momentum_5', 0):.3f}, "
            f"Delta={'positive' if features.get('cumulative_delta', 0) > 0 else 'negative'}"
        )
        
        trade_setup = TradeSetup(
            strategy_id=self.strategy_id,
            instrument=instrument,
            direction=direction,
            structure='DEBIT_SPREAD',
            legs=legs,
            entry_price=net_debit,
            stop_loss=stop_loss,
            target=target,
            max_loss=total_max_loss,
            max_profit=total_max_profit,
            confidence=prediction.get('confidence', 0.65),
            reason=reason,
            spot_price=spot,
            vix_at_entry=features.get('vix_level', 15),
            regime=prediction.get('direction', prediction.get('regime', ''))
        )
        
        # Validate trade setup
        is_valid, validation_reason = trade_setup.validate()
        if not is_valid:
            logger.warning(f"[{self.name}] Invalid trade setup: {validation_reason}")
            return None
        
        logger.info(
            f"[{self.name}] Trade setup created: {direction} "
            f"{buy_strike}/{sell_strike} {option_type} spread, "
            f"debit=₹{net_debit:.2f}, max_loss=₹{total_max_loss:.2f}, "
            f"max_profit=₹{total_max_profit:.2f}"
        )
        
        return trade_setup
    
    def check_exit(self, features: Dict, position: Dict) -> Optional[str]:
        """
        Check if exit conditions are met for an open position.
        
        Args:
            features: Current market features
            position: Current position details with keys:
                - entry_price: Initial spread debit
                - entry_time: Entry timestamp (epoch seconds)
                - direction: BULLISH or BEARISH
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
        entry_value = position.get('entry_price', 0)
        
        if entry_value <= 0:
            logger.warning(f"[{self.name}] Invalid entry_value: {entry_value}")
            return None
        
        # Calculate P&L percentage
        pnl_pct = (current_value - entry_value) / entry_value
        pnl_rupees = (current_value - entry_value) * position.get('lot_size', 25) * position.get('lots', 1)
        
        logger.debug(
            f"[{self.name}] Position P&L: {pnl_pct:.1%} (₹{pnl_rupees:.2f}), "
            f"current_value={current_value:.2f}, entry_value={entry_value:.2f}"
        )
        
        # =====================================================================
        # EXIT CONDITION 1: Target hit (50% of max profit)
        # =====================================================================
        target_pct = self.config.get('target_pct', 0.5)
        if pnl_pct >= target_pct:
            logger.info(f"[{self.name}] Target hit: {pnl_pct:.1%} >= {target_pct:.1%}")
            return 'TARGET_HIT'
        
        # =====================================================================
        # EXIT CONDITION 2: Stop loss hit (50% of entry premium lost)
        # =====================================================================
        stop_loss_pct = self.config.get('stop_loss_pct', 0.5)
        if pnl_pct <= -stop_loss_pct:
            logger.info(f"[{self.name}] Stop loss hit: {pnl_pct:.1%} <= -{stop_loss_pct:.1%}")
            return 'STOP_LOSS'
        
        # =====================================================================
        # EXIT CONDITION 3: Time stop (max hold minutes)
        # =====================================================================
        entry_time = position.get('entry_time', 0)
        if entry_time:
            hold_time_minutes = (time.time() - entry_time) / 60
            max_hold_minutes = self.config.get('max_hold_minutes', 15)
            
            if hold_time_minutes >= max_hold_minutes:
                logger.info(
                    f"[{self.name}] Time stop: held for "
                    f"{hold_time_minutes:.1f} >= {max_hold_minutes} minutes"
                )
                return 'TIME_STOP'
        
        # =====================================================================
        # EXIT CONDITION 4: Momentum reversal
        # =====================================================================
        mom_5 = features.get('momentum_5', 0)
        reversal_threshold = self.config.get('momentum_reversal_threshold', 0.2)
        direction = position.get('direction', '')
        
        if direction == 'BULLISH' and mom_5 < -reversal_threshold:
            logger.info(
                f"[{self.name}] Momentum reversal (bullish position, "
                f"mom_5={mom_5:.3f} < -{reversal_threshold})"
            )
            return 'MOMENTUM_REVERSAL'
        
        if direction == 'BEARISH' and mom_5 > reversal_threshold:
            logger.info(
                f"[{self.name}] Momentum reversal (bearish position, "
                f"mom_5={mom_5:.3f} > {reversal_threshold})"
            )
            return 'MOMENTUM_REVERSAL'
        
        # No exit condition met - hold position
        return None
    
    def _calculate_spread_value(self, position: Dict, chain: Dict) -> float:
        """
        Calculate current value of a spread position.
        
        Args:
            position: Position with 'legs' list
            chain: Current option chain prices
        
        Returns:
            Current spread value (for comparison with entry_price)
        """
        if not chain:
            # If no chain data, return entry price (no change)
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
            
            if action == 'BUY':
                total_value += current_price
            elif action == 'SELL':
                total_value -= current_price
        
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
        entry_price = position.get('entry_price', 0)
        current_value = self._calculate_spread_value(position, chain)
        lot_size = position.get('lot_size', 25)
        lots = position.get('lots', 1)
        
        pnl_points = current_value - entry_price
        pnl_rupees = pnl_points * lot_size * lots
        pnl_pct = (pnl_points / entry_price * 100) if entry_price > 0 else 0
        
        entry_time = position.get('entry_time', 0)
        hold_time = (time.time() - entry_time) / 60 if entry_time else 0
        
        return {
            'entry_price': entry_price,
            'current_value': current_value,
            'pnl_points': pnl_points,
            'pnl_rupees': pnl_rupees,
            'pnl_pct': pnl_pct,
            'hold_time_minutes': hold_time,
            'direction': position.get('direction', ''),
            'lots': lots,
            'lot_size': lot_size,
            'max_loss': position.get('max_loss', 0),
            'max_profit': position.get('max_profit', 0)
        }


# =============================================================================
# STRATEGY INSTANCE FACTORY
# =============================================================================

def create_momentum_breakout_strategy(
    config: Dict = None,
    context: StrategyContext = None
) -> MomentumBreakoutStrategy:
    """
    Factory function to create configured MomentumBreakoutStrategy.
    
    Args:
        config: Strategy configuration overrides
        context: Strategy context with Redis client
    
    Returns:
        Configured MomentumBreakoutStrategy instance
    """
    return MomentumBreakoutStrategy(config=config, context=context)


# =============================================================================
# TESTING / CLI
# =============================================================================

if __name__ == '__main__':
    import json
    
    # Create strategy instance
    strategy = MomentumBreakoutStrategy()
    
    # Test entry conditions with sample data
    sample_features = {
        'spot_price': 24500,
        'atr_compression': 0.5,      # Compressed (below 0.7)
        'vix_level': 14,             # Normal range
        'momentum_5': 0.15,          # Positive momentum
        'cumulative_delta': 1000,    # Positive order flow
        'minutes_since_open': 60,    # 1 hour into trading
        'minutes_to_close': 315,     # 5+ hours left
    }
    
    sample_prediction = {
        'direction': 'TRENDING_UP',
        'confidence': 0.72,
        'regime': 'TRENDING_UP'
    }
    
    print("=" * 60)
    print("Momentum Breakout Strategy - Entry Test")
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
    
    # Test exit conditions
    print("\n" + "=" * 60)
    print("Exit Condition Test")
    print("=" * 60)
    
    sample_position = {
        'instrument': 'NIFTY',
        'direction': 'BULLISH',
        'entry_price': 35,           # ₹35 net debit
        'entry_time': time.time() - 600,  # 10 minutes ago
        'lot_size': 25,
        'lots': 1,
        'max_loss': 875,
        'max_profit': 375,
        'legs': [
            {'strike': 24500, 'type': 'CE', 'action': 'BUY', 'qty': 25},
            {'strike': 24550, 'type': 'CE', 'action': 'SELL', 'qty': 25}
        ]
    }
    
    # Scenario 1: Target hit
    print("\nScenario 1: Position at target")
    sample_features['momentum_5'] = 0.2
    exit_reason = strategy.check_exit(sample_features, sample_position)
    print(f"Exit reason: {exit_reason}")
    
    # Scenario 2: Momentum reversal
    print("\nScenario 2: Momentum reversal")
    sample_features['momentum_5'] = -0.3
    exit_reason = strategy.check_exit(sample_features, sample_position)
    print(f"Exit reason: {exit_reason}")
    
    # Scenario 3: Time stop
    print("\nScenario 3: Time stop (16 minutes)")
    sample_position['entry_time'] = time.time() - 960  # 16 minutes
    sample_features['momentum_5'] = 0.1
    exit_reason = strategy.check_exit(sample_features, sample_position)
    print(f"Exit reason: {exit_reason}")
    
    print("\n" + "=" * 60)
    print("Strategy testing complete!")
    print("=" * 60)

