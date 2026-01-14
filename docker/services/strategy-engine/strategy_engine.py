"""
MFT Trading System - Strategy Engine Service
=============================================

Main service that runs trading strategies and generates trade signals.

Features:
- Runs multiple strategies concurrently
- Subscribes to feature and prediction streams
- Generates trade setups based on ML predictions
- Publishes trade signals to Redis
- REST API for monitoring and control
- Daily P&L tracking and statistics

Endpoints:
- GET /health - Health check
- GET /stats - Daily P&L, trades, win rate
- GET /strategies - List strategies with enabled status
- POST /strategy/{name}/enable - Enable strategy
- POST /strategy/{name}/disable - Disable strategy
- GET /position - Current position details
- GET /signals - Recent trade signals
- GET /signals/history - Full signal history
"""

import asyncio
import json
import time
import os
import logging
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import asdict

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
import uvicorn

# Redis
try:
    import redis.asyncio as redis
except ImportError:
    import redis

from base_strategy import (
    BaseStrategy, TradeSetup, SpreadLeg, Position, StrategyContext,
    Direction, StructureType,
    create_bull_call_spread, create_bear_put_spread,
    create_bull_put_spread, create_bear_call_spread,
    create_iron_condor, create_straddle, create_strangle,
    calculate_spread_metrics
)

# Import concrete strategies (legacy)
from momentum_breakout import MomentumBreakoutStrategy
from range_trading import RangeTradingStrategy
from expiry_day import ExpiryDayStrategy

# Import new strategy collection
try:
    from strategies import (
        BullCallSpreadStrategy,
        BearPutSpreadStrategy,
        JadeLizardStrategy,
        RatioSpreadStrategy,
        IronCondorStrategy,
        IronButterflyStrategy,
        ShortStrangleStrategy,
        EODThetaStrategy,
        LongStraddleStrategy,
        VIXSpikeReversionStrategy,
        OpeningRangeBreakoutStrategy,
        MomentumScalpStrategy,
        PCRExtremeStrategy,
        STRATEGY_REGISTRY,
    )
    NEW_STRATEGIES_AVAILABLE = True
except ImportError as e:
    logger.warning(f"New strategies not available: {e}")
    NEW_STRATEGIES_AVAILABLE = False

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# =============================================================================
# CONCRETE STRATEGIES
# =============================================================================

class TrendFollowingStrategy(BaseStrategy):
    """
    Trend-following debit spread strategy.
    
    Entry: When regime is TRENDING and confidence > 0.65
    - TRENDING_UP → Bull Call Spread
    - TRENDING_DOWN → Bear Put Spread
    
    Exit: Target hit, stop loss, or time-based
    """
    
    def __init__(self, config: Dict = None):
        super().__init__(config or {})
        self.strategy_id = "TREND_FOLLOW"
        self.name = "Trend Following Debit Spread"
        
        # Strategy parameters
        self.min_confidence = self.config.get('min_confidence', 0.65)
        self.spread_width = self.config.get('spread_width', 50)
        self.target_pct = self.config.get('target_pct', 0.5)  # 50% of max profit
        self.stop_loss_pct = self.config.get('stop_loss_pct', 0.5)  # 50% of premium
    
    def check_entry(self, features: Dict, prediction: Dict) -> Optional[TradeSetup]:
        """Check for trend-following entry"""
        
        # Pre-flight checks
        can_trade, reason = self.can_trade(features)
        if not can_trade:
            return None
        
        # Check prediction
        regime = prediction.get('regime', '')
        direction = prediction.get('direction', '')
        confidence = prediction.get('confidence', 0)
        tradeable = prediction.get('tradeable', False)
        
        if not tradeable:
            return None
        
        if confidence < self.min_confidence:
            return None
        
        # Get market data
        spot = features.get('last_price', features.get('close', 0))
        if spot == 0:
            return None
        
        instrument = features.get('instrument', self.default_instrument)
        lot_size = self.get_lot_size(instrument)
        
        # Get option chain (from features or context)
        option_prices = features.get('option_prices', {})
        
        # Create spread based on direction
        if regime == 'TRENDING_UP' or direction == 'UP':
            legs = self._create_bull_spread(spot, option_prices, lot_size)
            trade_direction = Direction.BULLISH.value
            structure = StructureType.DEBIT_SPREAD.value
            reason_text = f"Bullish trend detected (confidence: {confidence:.2f})"
        
        elif regime == 'TRENDING_DOWN' or direction == 'DOWN':
            legs = self._create_bear_spread(spot, option_prices, lot_size)
            trade_direction = Direction.BEARISH.value
            structure = StructureType.DEBIT_SPREAD.value
            reason_text = f"Bearish trend detected (confidence: {confidence:.2f})"
        
        else:
            return None
        
        if not legs:
            return None
        
        # Calculate metrics
        metrics = calculate_spread_metrics(legs)
        
        # Create trade setup
        trade_setup = TradeSetup(
            strategy_id=self.strategy_id,
            instrument=instrument,
            direction=trade_direction,
            structure=structure,
            legs=[leg.to_dict() for leg in legs],
            entry_price=abs(metrics['net_premium']),
            stop_loss=abs(metrics['net_premium']) * self.stop_loss_pct,
            target=metrics['max_profit'] * self.target_pct,
            max_loss=metrics['max_loss'],
            max_profit=metrics['max_profit'],
            confidence=confidence,
            reason=reason_text,
            spot_price=spot,
            vix_at_entry=features.get('vix_level', 15),
            regime=regime
        )
        
        return trade_setup
    
    def check_exit(self, features: Dict, position: Dict) -> Optional[str]:
        """Check for exit conditions"""
        
        if not position:
            return None
        
        current_pnl = position.get('unrealized_pnl', 0)
        entry_price = position.get('entry_price', 0)
        max_profit = position.get('max_profit', 0)
        
        # Target hit
        if current_pnl >= max_profit * self.target_pct:
            return "TARGET_HIT"
        
        # Stop loss hit
        if current_pnl <= -entry_price * self.stop_loss_pct:
            return "STOP_LOSS"
        
        # Time-based exit (near close)
        minutes_to_close = features.get('minutes_to_close', 375)
        if minutes_to_close < 15:
            return "TIME_EXIT"
        
        return None
    
    def _create_bull_spread(self, spot: float, prices: Dict, lot_size: int) -> List[SpreadLeg]:
        """Create bull call spread"""
        atm = self.find_atm_strike(spot)
        otm = atm + self.spread_width
        
        atm_price = prices.get(f'{atm}CE', 150)  # Default price if not available
        otm_price = prices.get(f'{otm}CE', 100)
        
        return [
            SpreadLeg(atm, 'CE', 'BUY', lot_size, atm_price),
            SpreadLeg(otm, 'CE', 'SELL', lot_size, otm_price)
        ]
    
    def _create_bear_spread(self, spot: float, prices: Dict, lot_size: int) -> List[SpreadLeg]:
        """Create bear put spread"""
        atm = self.find_atm_strike(spot)
        otm = atm - self.spread_width
        
        atm_price = prices.get(f'{atm}PE', 150)
        otm_price = prices.get(f'{otm}PE', 100)
        
        return [
            SpreadLeg(atm, 'PE', 'BUY', lot_size, atm_price),
            SpreadLeg(otm, 'PE', 'SELL', lot_size, otm_price)
        ]


class RangeBoundStrategy(BaseStrategy):
    """
    Range-bound credit spread strategy.
    
    Entry: When regime is RANGE_BOUND with high confidence
    - Sell Iron Condor or Short Strangle
    
    Best when VIX is elevated (high premiums)
    """
    
    def __init__(self, config: Dict = None):
        super().__init__(config or {})
        self.strategy_id = "RANGE_BOUND"
        self.name = "Range Bound Credit Strategy"
        
        self.min_confidence = self.config.get('min_confidence', 0.60)
        self.min_vix = self.config.get('min_vix', 12)  # Need some volatility for premium
        self.otm_distance = self.config.get('otm_distance', 300)
        self.target_pct = self.config.get('target_pct', 0.4)  # 40% of premium
        self.stop_loss_pct = self.config.get('stop_loss_pct', 0.6)  # 60% of premium
    
    def check_entry(self, features: Dict, prediction: Dict) -> Optional[TradeSetup]:
        """Check for range-bound entry"""
        
        can_trade, reason = self.can_trade(features)
        if not can_trade:
            return None
        
        regime = prediction.get('regime', '')
        confidence = prediction.get('confidence', 0)
        
        # Only trade range-bound regime
        if regime != 'RANGE_BOUND':
            return None
        
        if confidence < self.min_confidence:
            return None
        
        # VIX check - need some volatility for good premiums
        vix = features.get('vix_level', 15)
        if vix < self.min_vix:
            return None  # Premiums too low
        
        spot = features.get('last_price', features.get('close', 0))
        if spot == 0:
            return None
        
        instrument = features.get('instrument', self.default_instrument)
        lot_size = self.get_lot_size(instrument)
        option_prices = features.get('option_prices', {})
        
        # Create short strangle
        legs = self._create_short_strangle(spot, option_prices, lot_size)
        
        if not legs:
            return None
        
        metrics = calculate_spread_metrics(legs)
        
        trade_setup = TradeSetup(
            strategy_id=self.strategy_id,
            instrument=instrument,
            direction=Direction.NEUTRAL.value,
            structure=StructureType.STRANGLE.value,
            legs=[leg.to_dict() for leg in legs],
            entry_price=metrics['net_premium'],  # Credit received
            stop_loss=metrics['net_premium'] * self.stop_loss_pct,
            target=metrics['net_premium'] * self.target_pct,
            max_loss=float('inf'),  # Undefined for naked strangle
            max_profit=metrics['net_premium'],
            confidence=confidence,
            reason=f"Range-bound market, VIX={vix:.1f}, selling premium",
            spot_price=spot,
            vix_at_entry=vix,
            regime=regime
        )
        
        return trade_setup
    
    def check_exit(self, features: Dict, position: Dict) -> Optional[str]:
        """Check exit for range-bound strategy"""
        
        if not position:
            return None
        
        current_pnl = position.get('unrealized_pnl', 0)
        max_profit = position.get('max_profit', 0)
        
        # Target hit (premium decay)
        if current_pnl >= max_profit * self.target_pct:
            return "TARGET_HIT"
        
        # Stop loss
        if current_pnl <= -max_profit * self.stop_loss_pct:
            return "STOP_LOSS"
        
        # Regime change - exit if no longer range-bound
        regime = features.get('current_regime', '')
        if regime in ['TRENDING_UP', 'TRENDING_DOWN', 'VOLATILE_CHOPPY']:
            return "REGIME_CHANGE"
        
        return None
    
    def _create_short_strangle(self, spot: float, prices: Dict, lot_size: int) -> List[SpreadLeg]:
        """Create short strangle"""
        atm = self.find_atm_strike(spot)
        ce_strike = atm + self.otm_distance
        pe_strike = atm - self.otm_distance
        
        ce_price = prices.get(f'{ce_strike}CE', 80)
        pe_price = prices.get(f'{pe_strike}PE', 80)
        
        return [
            SpreadLeg(ce_strike, 'CE', 'SELL', lot_size, ce_price),
            SpreadLeg(pe_strike, 'PE', 'SELL', lot_size, pe_price)
        ]


class VIXMeanReversionStrategy(BaseStrategy):
    """
    VIX Mean Reversion Strategy.
    
    Entry: When VIX spikes above threshold (fear = opportunity)
    Exit: When VIX normalizes
    
    Uses bull put spreads for defined risk.
    """
    
    def __init__(self, config: Dict = None):
        super().__init__(config or {})
        self.strategy_id = "VIX_REVERSION"
        self.name = "VIX Mean Reversion"
        
        self.vix_entry_threshold = self.config.get('vix_entry_threshold', 20)
        self.vix_exit_threshold = self.config.get('vix_exit_threshold', 15)
        self.spread_width = self.config.get('spread_width', 100)
        self.otm_distance = self.config.get('otm_distance', 200)
    
    def check_entry(self, features: Dict, prediction: Dict) -> Optional[TradeSetup]:
        """Check for VIX spike entry"""
        
        can_trade, reason = self.can_trade(features)
        if not can_trade:
            return None
        
        vix = features.get('vix_level', 15)
        
        # Only enter when VIX is elevated
        if vix < self.vix_entry_threshold:
            return None
        
        spot = features.get('last_price', features.get('close', 0))
        if spot == 0:
            return None
        
        instrument = features.get('instrument', self.default_instrument)
        lot_size = self.get_lot_size(instrument)
        option_prices = features.get('option_prices', {})
        
        # Bull put spread (bullish, credit)
        legs = self._create_bull_put_spread(spot, option_prices, lot_size)
        
        if not legs:
            return None
        
        metrics = calculate_spread_metrics(legs)
        
        trade_setup = TradeSetup(
            strategy_id=self.strategy_id,
            instrument=instrument,
            direction=Direction.BULLISH.value,
            structure=StructureType.CREDIT_SPREAD.value,
            legs=[leg.to_dict() for leg in legs],
            entry_price=metrics['net_premium'],
            stop_loss=metrics['max_loss'] * 0.5,
            target=metrics['net_premium'] * 0.5,
            max_loss=metrics['max_loss'],
            max_profit=metrics['max_profit'],
            confidence=0.7,
            reason=f"VIX spike to {vix:.1f}, expecting mean reversion",
            spot_price=spot,
            vix_at_entry=vix,
            regime='VIX_SPIKE'
        )
        
        return trade_setup
    
    def check_exit(self, features: Dict, position: Dict) -> Optional[str]:
        """Check exit for VIX reversion"""
        
        if not position:
            return None
        
        vix = features.get('vix_level', 15)
        
        # VIX normalized
        if vix < self.vix_exit_threshold:
            return "VIX_NORMALIZED"
        
        current_pnl = position.get('unrealized_pnl', 0)
        max_profit = position.get('max_profit', 0)
        max_loss = position.get('max_loss', 0)
        
        if current_pnl >= max_profit * 0.5:
            return "TARGET_HIT"
        
        if current_pnl <= -max_loss * 0.5:
            return "STOP_LOSS"
        
        return None
    
    def _create_bull_put_spread(self, spot: float, prices: Dict, lot_size: int) -> List[SpreadLeg]:
        """Create bull put spread"""
        atm = self.find_atm_strike(spot)
        short_strike = atm - self.otm_distance
        long_strike = short_strike - self.spread_width
        
        short_price = prices.get(f'{short_strike}PE', 100)
        long_price = prices.get(f'{long_strike}PE', 60)
        
        return [
            SpreadLeg(short_strike, 'PE', 'SELL', lot_size, short_price),
            SpreadLeg(long_strike, 'PE', 'BUY', lot_size, long_price)
        ]


# =============================================================================
# STRATEGY ENGINE SERVICE
# =============================================================================

class StrategyEngine:
    """Main strategy engine that manages multiple strategies"""
    
    def __init__(self):
        self.strategies: Dict[str, BaseStrategy] = {}
        self.enabled_strategies: set = set()
        self.redis_client = None
        self.context: Optional[StrategyContext] = None
        
        # Signal tracking
        self.signals: List[Dict] = []
        self.max_signals = 100
        self.signal_history: List[Dict] = []
        self.max_history = 1000
        
        # Current position tracking
        self.current_position: Optional[Dict] = None
        
        # Daily statistics
        self.daily_stats = {
            'trades': 0,
            'pnl': 0.0,
            'wins': 0,
            'losses': 0,
            'max_drawdown': 0.0,
            'peak_pnl': 0.0,
            'fees_paid': 0.0,
            'date': datetime.now().strftime('%Y-%m-%d')
        }
        
        self.running = False
        self.start_time = time.time()
    
    async def initialize(self):
        """Initialize the engine"""
        logger.info("Initializing Strategy Engine...")
        
        # Connect to Redis
        await self._connect_redis()
        
        # Initialize context (before registering strategies)
        self.context = StrategyContext(self.redis_client)
        
        # Register strategies (after context is initialized)
        self._register_strategies()
        
        # Update context for strategies that need it
        self._update_strategy_contexts()
        
        # Load any persisted state from Redis
        await self._load_state()
        
        logger.info(f"Strategy Engine initialized with {len(self.strategies)} strategies")
    
    async def _load_state(self):
        """Load persisted state from Redis"""
        if self.redis_client is None:
            return
        
        try:
            # Load current position
            position_data = await self.redis_client.get('mft:position:current')
            if position_data:
                self.current_position = json.loads(position_data)
                logger.info(f"Loaded current position: {self.current_position.get('strategy_id')}")
            
            # Load daily stats
            stats_data = await self.redis_client.get('mft:daily_stats')
            if stats_data:
                saved_stats = json.loads(stats_data)
                # Only load if same day
                if saved_stats.get('date') == datetime.now().strftime('%Y-%m-%d'):
                    self.daily_stats = saved_stats
                    logger.info(f"Loaded daily stats: {self.daily_stats['trades']} trades, ₹{self.daily_stats['pnl']:.2f} P&L")
        except Exception as e:
            logger.warning(f"Failed to load state: {e}")
    
    async def _save_state(self):
        """Save state to Redis for persistence"""
        if self.redis_client is None:
            return
        
        try:
            # Save daily stats
            await self.redis_client.set(
                'mft:daily_stats',
                json.dumps(self.daily_stats)
            )
            
            # Save current position
            if self.current_position:
                await self.redis_client.set(
                    'mft:position:current',
                    json.dumps(self.current_position)
                )
            else:
                await self.redis_client.delete('mft:position:current')
        except Exception as e:
            logger.warning(f"Failed to save state: {e}")
    
    def _check_daily_reset(self):
        """Check if we need to reset daily stats (new trading day)"""
        today = datetime.now().strftime('%Y-%m-%d')
        if self.daily_stats.get('date') != today:
            logger.info(f"New trading day: {today}, resetting daily stats")
            self.daily_stats = {
                'trades': 0,
                'pnl': 0.0,
                'wins': 0,
                'losses': 0,
                'max_drawdown': 0.0,
                'peak_pnl': 0.0,
                'fees_paid': 0.0,
                'date': today
            }
            # Reset all strategies
            for strategy in self.strategies.values():
                strategy.reset_daily()
    
    def _update_strategy_contexts(self):
        """Update context reference for all strategies"""
        for strategy in self.strategies.values():
            if hasattr(strategy, 'context'):
                strategy.context = self.context
    
    async def _connect_redis(self):
        """Connect to Redis"""
        redis_host = os.getenv('REDIS_HOST', 'localhost')
        redis_port = int(os.getenv('REDIS_PORT', '6379'))
        redis_password = os.getenv('REDIS_PASSWORD', '')
        
        try:
            self.redis_client = redis.Redis(
                host=redis_host,
                port=redis_port,
                password=redis_password or None,
                decode_responses=True
            )
            await self.redis_client.ping()
            logger.info(f"Connected to Redis at {redis_host}:{redis_port}")
        except Exception as e:
            logger.warning(f"Redis connection failed: {e}")
            self.redis_client = None
    
    def _register_strategies(self):
        """Register available strategies"""
        
        # ============ LEGACY STRATEGIES ============
        
        # Trend Following
        self.strategies['trend_follow'] = TrendFollowingStrategy({
            'min_confidence': 0.65,
            'spread_width': 50,
            'max_daily_trades': 2
        })
        
        # Range Bound
        self.strategies['range_bound'] = RangeBoundStrategy({
            'min_confidence': 0.60,
            'otm_distance': 300,
            'max_daily_trades': 2
        })
        
        # VIX Mean Reversion
        self.strategies['vix_reversion'] = VIXMeanReversionStrategy({
            'vix_entry_threshold': 20,
            'vix_exit_threshold': 15
        })
        
        # Momentum Breakout (Debit Spread)
        self.strategies['momentum_breakout'] = MomentumBreakoutStrategy(
            config={
                'atr_compression_threshold': 0.7,
                'confidence_threshold': 0.65,
                'min_momentum': 0.1,
                'spread_width': 50,
                'target_pct': 0.5,
                'stop_loss_pct': 0.5,
                'max_hold_minutes': 15,
                'max_daily_trades': 3,
            },
            context=None
        )
        
        # Range Trading (Credit Spread)
        self.strategies['range_trading'] = RangeTradingStrategy(
            config={
                'min_iv_rank': 40,
                'min_vix': 14,
                'max_vix': 22,
                'max_momentum_5': 0.15,
                'max_momentum_10': 0.25,
                'min_pcr': 0.7,
                'max_pcr': 1.4,
                'otm_distance': 100,
                'spread_width': 50,
                'target_pct': 0.5,
                'max_daily_trades': 2,
            },
            context=None
        )
        
        # Expiry Day (Iron Butterfly)
        self.strategies['expiry_day'] = ExpiryDayStrategy(
            config={
                'entry_start_minutes': 195,
                'entry_end_minutes': 315,
                'mandatory_exit_minutes': 15,
                'max_momentum_5': 0.2,
                'max_vix': 18,
                'min_premium': 30,
                'wing_width': 100,
                'target_decay_pct': 0.6,
                'stop_loss_multiplier': 1.5,
                'max_lots': 1,
                'max_daily_trades': 1,
            },
            context=None
        )
        
        # ============ NEW STRATEGIES ============
        if NEW_STRATEGIES_AVAILABLE:
            # Bull Call Spread
            self.strategies['bull_call_spread'] = BullCallSpreadStrategy({
                'min_momentum': 0.001,
                'min_rsi': 52,
                'spread_width': 50,
                'target_pct': 0.5,
                'stop_loss_pct': 0.5,
                'max_hold_minutes': 45,
                'max_daily_trades': 2,
            })
            
            # Bear Put Spread
            self.strategies['bear_put_spread'] = BearPutSpreadStrategy({
                'min_momentum': 0.001,
                'max_rsi': 48,
                'spread_width': 50,
                'target_pct': 0.5,
                'stop_loss_pct': 0.5,
                'max_hold_minutes': 45,
                'max_daily_trades': 2,
            })
            
            # Iron Condor
            self.strategies['iron_condor'] = IronCondorStrategy({
                'max_momentum_5': 0.001,
                'max_momentum_10': 0.002,
                'min_vix': 13,
                'max_vix': 24,
                'max_range_pct': 0.008,
                'otm_distance': 100,
                'wing_width': 50,
                'target_pct': 0.4,
                'stop_loss_pct': 0.6,
                'max_hold_minutes': 60,
                'max_daily_trades': 2,
            })
            
            # Iron Butterfly
            self.strategies['iron_butterfly'] = IronButterflyStrategy({
                'wing_width': 100,
                'max_daily_trades': 1,
            })
            
            # Long Straddle
            self.strategies['long_straddle'] = LongStraddleStrategy({
                'max_atr_compression': 0.7,
                'max_bb_width': 0.015,
                'max_vix': 16,
                'target_pct': 0.3,
                'stop_loss_pct': 0.4,
                'max_hold_minutes': 60,
                'max_daily_trades': 2,
            })
            
            # Short Strangle
            self.strategies['short_strangle'] = ShortStrangleStrategy({
                'otm_distance': 150,
                'max_daily_trades': 1,
            })
            
            # Jade Lizard
            self.strategies['jade_lizard'] = JadeLizardStrategy({
                'max_daily_trades': 2,
            })
            
            # VIX Spike Reversion
            self.strategies['vix_spike'] = VIXSpikeReversionStrategy({
                'min_vix': 18,
                'max_vix': 30,
                'max_rsi': 40,
                'max_daily_trades': 1,
            })
            
            # Opening Range Breakout
            self.strategies['orb_breakout'] = OpeningRangeBreakoutStrategy({
                'breakout_buffer': 0.1,
                'spread_width': 50,
                'max_daily_trades': 2,
            })
            
            # Momentum Scalp
            self.strategies['momentum_scalp'] = MomentumScalpStrategy({
                'min_momentum': 0.002,
                'min_volume_ratio': 1.3,
                'max_vix': 22,
                'target_pct': 0.3,
                'stop_loss_pct': 0.3,
                'max_hold_minutes': 15,
                'max_daily_trades': 3,
            })
            
            # PCR Extreme
            self.strategies['pcr_extreme'] = PCRExtremeStrategy({
                'low_pcr': 0.7,
                'high_pcr': 1.4,
                'spread_width': 50,
                'target_pct': 0.4,
                'stop_loss_pct': 0.5,
                'max_hold_minutes': 60,
                'max_daily_trades': 1,
            })
            
            # EOD Theta
            self.strategies['eod_theta'] = EODThetaStrategy({
                'otm_distance': 100,
                'max_daily_trades': 1,
            })
            
            # Ratio Spread
            self.strategies['ratio_spread'] = RatioSpreadStrategy({
                'max_daily_trades': 2,
            })
            
            logger.info(f"Registered {len([k for k in self.strategies.keys() if k not in ['trend_follow', 'range_bound', 'vix_reversion', 'momentum_breakout', 'range_trading', 'expiry_day']])} new strategies")
        
        # Enable default strategies
        self.enabled_strategies = {
            'trend_follow', 
            'range_bound', 
            'momentum_breakout', 
            'range_trading',
            'expiry_day',
            # New strategies - enable selectively
            'bull_call_spread',
            'bear_put_spread',
            'iron_condor',
            'long_straddle',
            'orb_breakout',
        }
    
    async def run(self):
        """Main run loop"""
        self.running = True
        logger.info("Strategy Engine running...")
        
        while self.running:
            try:
                await self._process_cycle()
                await asyncio.sleep(1)  # Check every second
            except Exception as e:
                logger.error(f"Error in strategy cycle: {e}")
                await asyncio.sleep(5)
    
    async def _process_cycle(self):
        """Single processing cycle"""
        
        # Check if market is open
        if self.context and not self.context.is_market_open():
            return
        
        # Check for daily reset
        self._check_daily_reset()
        
        # Get latest data
        for instrument in ['NIFTY', 'BANKNIFTY']:
            features = self.context.get_features(instrument) if self.context else {}
            prediction = self.context.get_prediction(instrument) if self.context else {}
            
            if not features:
                continue
            
            # Add time context
            if self.context:
                features['minutes_since_open'] = self.context.get_minutes_since_open()
                features['minutes_to_close'] = self.context.get_minutes_to_close()
                features['instrument'] = instrument
            
            # Check for exit first if we have a position
            if self.current_position:
                position_instrument = self.current_position.get('instrument', '')
                if position_instrument == instrument:
                    strategy_id = self.current_position.get('strategy_id')
                    # Find the strategy that owns this position
                    for strategy_name, strategy in self.strategies.items():
                        if strategy.strategy_id == strategy_id:
                            exit_reason = strategy.check_exit(features, self.current_position)
                            if exit_reason:
                                await self._handle_exit(strategy, exit_reason, features)
                            break
                continue  # Don't check entries if we have a position
            
            # Check for new entry (only if no position)
            for strategy_name in self.enabled_strategies:
                strategy = self.strategies.get(strategy_name)
                if not strategy:
                    continue
                
                # Check for entry
                trade_setup = strategy.check_entry(features, prediction)
                if trade_setup:
                    await self._handle_entry(strategy, trade_setup, features)
                    break  # Only enter one position at a time
    
    async def _handle_entry(self, strategy: BaseStrategy, trade_setup: TradeSetup, features: Dict = None):
        """Handle trade entry signal"""
        
        # Validate trade setup
        is_valid, reason = trade_setup.validate()
        if not is_valid:
            logger.warning(f"Invalid trade setup: {reason}")
            return
        
        # Create position record
        self.current_position = {
            'strategy_id': strategy.strategy_id,
            'strategy_name': strategy.name,
            'instrument': trade_setup.instrument,
            'direction': trade_setup.direction,
            'structure': trade_setup.structure,
            'legs': trade_setup.legs,
            'entry_price': trade_setup.entry_price,
            'entry_time': time.time(),
            'stop_loss': trade_setup.stop_loss,
            'target': trade_setup.target,
            'max_loss': trade_setup.max_loss,
            'max_profit': trade_setup.max_profit,
            'spot_at_entry': trade_setup.spot_price,
            'vix_at_entry': trade_setup.vix_at_entry,
            'reason': trade_setup.reason,
            'status': 'OPEN',
            'unrealized_pnl': 0.0,
            'lot_size': strategy.get_lot_size(trade_setup.instrument),
            'lots': 1  # Default, can be calculated from legs
        }
        
        # Store signal
        signal = {
            'type': 'ENTRY',
            'timestamp': time.time(),
            'strategy': strategy.strategy_id,
            'strategy_name': strategy.name,
            'instrument': trade_setup.instrument,
            'direction': trade_setup.direction,
            'structure': trade_setup.structure,
            'entry_price': trade_setup.entry_price,
            'max_loss': trade_setup.max_loss,
            'max_profit': trade_setup.max_profit,
            'reason': trade_setup.reason,
            'setup': trade_setup.to_dict()
        }
        
        self.signals.append(signal)
        if len(self.signals) > self.max_signals:
            self.signals.pop(0)
        
        # Add to history
        self.signal_history.append(signal)
        if len(self.signal_history) > self.max_history:
            self.signal_history.pop(0)
        
        # Publish to Redis
        await self._publish_signal(signal)
        
        # Save state
        await self._save_state()
        
        # Update strategy state
        strategy.on_trade_entry(trade_setup)
        
        logger.info(f"ENTRY: {strategy.name} - {trade_setup.reason}")
    
    async def _handle_exit(self, strategy: BaseStrategy, reason: str, features: Dict = None):
        """Handle trade exit signal"""
        
        if not self.current_position:
            logger.warning("Exit signal but no current position")
            return
        
        # Calculate P&L (simplified - in production this would come from execution)
        entry_price = self.current_position.get('entry_price', 0)
        lot_size = self.current_position.get('lot_size', 25)
        lots = self.current_position.get('lots', 1)
        structure = self.current_position.get('structure', '')
        
        # Estimate exit P&L based on exit reason
        # In production, this would come from actual execution prices
        if reason == 'TARGET_HIT':
            # Assume we hit target
            target = self.current_position.get('target', 0)
            pnl = target * lot_size * lots
        elif reason == 'STOP_LOSS':
            # Assume we hit stop loss
            stop_loss = self.current_position.get('stop_loss', 0)
            if 'CREDIT' in structure:
                pnl = -(stop_loss - entry_price) * lot_size * lots
            else:
                pnl = -stop_loss * lot_size * lots
        else:
            # Other exits - estimate based on partial move
            max_profit = self.current_position.get('max_profit', 0)
            max_loss = self.current_position.get('max_loss', 0)
            # Assume neutral exit
            pnl = 0
        
        # Estimate transaction costs
        # Brokerage: ~₹40/trade, STT: ~0.05% on sell
        fees = 80 + (entry_price * lot_size * lots * 0.001)
        pnl_after_fees = pnl - fees
        
        # Update daily stats
        self.daily_stats['trades'] += 1
        self.daily_stats['pnl'] += pnl_after_fees
        self.daily_stats['fees_paid'] += fees
        
        if pnl_after_fees > 0:
            self.daily_stats['wins'] += 1
        else:
            self.daily_stats['losses'] += 1
        
        # Track peak and drawdown
        if self.daily_stats['pnl'] > self.daily_stats['peak_pnl']:
            self.daily_stats['peak_pnl'] = self.daily_stats['pnl']
        
        drawdown = self.daily_stats['peak_pnl'] - self.daily_stats['pnl']
        if drawdown > self.daily_stats['max_drawdown']:
            self.daily_stats['max_drawdown'] = drawdown
        
        # Create exit signal
        signal = {
            'type': 'EXIT',
            'timestamp': time.time(),
            'strategy': strategy.strategy_id,
            'strategy_name': strategy.name,
            'instrument': self.current_position.get('instrument'),
            'reason': reason,
            'entry_price': entry_price,
            'pnl': pnl,
            'pnl_after_fees': pnl_after_fees,
            'fees': fees,
            'hold_time_minutes': (time.time() - self.current_position.get('entry_time', 0)) / 60,
            'daily_pnl': self.daily_stats['pnl']
        }
        
        self.signals.append(signal)
        if len(self.signals) > self.max_signals:
            self.signals.pop(0)
        
        # Add to history
        self.signal_history.append(signal)
        if len(self.signal_history) > self.max_history:
            self.signal_history.pop(0)
        
        await self._publish_signal(signal)
        
        # Clear current position
        self.current_position = None
        
        # Save state
        await self._save_state()
        
        # Update strategy state
        strategy.on_trade_exit(reason, pnl_after_fees)
        
        logger.info(f"EXIT: {strategy.name} - {reason}, P&L: ₹{pnl_after_fees:.2f}, Daily: ₹{self.daily_stats['pnl']:.2f}")
    
    async def _publish_signal(self, signal: Dict):
        """Publish signal to Redis stream"""
        if self.redis_client is None:
            return
        
        try:
            await self.redis_client.xadd(
                'mft:signals',
                {k: json.dumps(v) if isinstance(v, dict) else str(v) for k, v in signal.items()},
                maxlen=1000
            )
        except Exception as e:
            logger.warning(f"Failed to publish signal: {e}")
    
    def enable_strategy(self, name: str) -> bool:
        """Enable a strategy"""
        if name in self.strategies:
            self.enabled_strategies.add(name)
            logger.info(f"Enabled strategy: {name}")
            return True
        return False
    
    def disable_strategy(self, name: str) -> bool:
        """Disable a strategy"""
        if name in self.enabled_strategies:
            self.enabled_strategies.discard(name)
            logger.info(f"Disabled strategy: {name}")
            return True
        return False
    
    def get_strategies_status(self) -> Dict:
        """Get status of all strategies"""
        status = {}
        for name, strategy in self.strategies.items():
            status[name] = {
                'name': strategy.name,
                'enabled': name in self.enabled_strategies,
                'daily_trades': strategy.daily_trades,
                'daily_pnl': strategy.daily_pnl,
                'in_position': strategy.position is not None
            }
        return status
    
    def stop(self):
        """Stop the engine"""
        self.running = False
        logger.info("Strategy Engine stopped")


# =============================================================================
# FASTAPI APPLICATION
# =============================================================================

app = FastAPI(title="MFT Strategy Engine", version="1.0.0")
engine = StrategyEngine()


@app.on_event("startup")
async def startup():
    await engine.initialize()
    # Start strategy loop in background
    asyncio.create_task(engine.run())


@app.on_event("shutdown")
async def shutdown():
    engine.stop()


@app.get("/health")
async def health():
    """Health check"""
    return {
        "status": "healthy",
        "uptime": time.time() - engine.start_time,
        "strategies": len(engine.strategies),
        "enabled": len(engine.enabled_strategies),
        "running": engine.running,
        "in_position": engine.current_position is not None,
        "daily_trades": engine.daily_stats.get('trades', 0)
    }


@app.get("/stats")
async def get_stats():
    """Get daily P&L, trades, win rate statistics"""
    stats = engine.daily_stats.copy()
    
    # Calculate win rate
    total_trades = stats.get('wins', 0) + stats.get('losses', 0)
    stats['win_rate'] = (stats.get('wins', 0) / total_trades * 100) if total_trades > 0 else 0.0
    stats['win_rate_formatted'] = f"{stats['win_rate']:.1f}%"
    
    # Calculate average P&L per trade
    stats['avg_pnl_per_trade'] = stats.get('pnl', 0) / stats.get('trades', 1) if stats.get('trades', 0) > 0 else 0
    
    # Add strategy-level stats
    strategy_stats = {}
    for name, strategy in engine.strategies.items():
        strategy_stats[name] = {
            'daily_trades': strategy.daily_trades,
            'daily_pnl': strategy.daily_pnl,
            'in_position': strategy.position is not None
        }
    stats['by_strategy'] = strategy_stats
    
    return stats


@app.get("/strategies")
async def get_strategies():
    """List all strategies and their status"""
    return engine.get_strategies_status()


@app.get("/position")
async def get_position():
    """Get current position details"""
    if engine.current_position is None:
        return {
            "status": "NO_POSITION",
            "message": "No active position"
        }
    
    position = engine.current_position.copy()
    
    # Add calculated fields
    entry_time = position.get('entry_time', 0)
    if entry_time:
        position['hold_time_minutes'] = (time.time() - entry_time) / 60
        position['hold_time_formatted'] = f"{position['hold_time_minutes']:.1f} min"
    
    position['status'] = 'OPEN'
    
    return position


@app.get("/signals")
async def get_signals(limit: int = 10):
    """Get recent trade signals"""
    return engine.signals[-limit:]


@app.get("/signals/history")
async def get_signals_history(limit: int = 100, signal_type: str = None):
    """Get full signal history with optional filtering"""
    history = engine.signal_history
    
    # Filter by type if specified
    if signal_type:
        history = [s for s in history if s.get('type') == signal_type.upper()]
    
    # Return limited results
    return {
        "total": len(engine.signal_history),
        "filtered": len(history),
        "limit": limit,
        "signals": history[-limit:]
    }


@app.post("/strategy/{name}/enable")
async def enable_strategy(name: str):
    """Enable a strategy"""
    if engine.enable_strategy(name):
        return {"status": "enabled", "strategy": name}
    raise HTTPException(status_code=404, detail=f"Strategy not found: {name}")


@app.post("/strategy/{name}/disable")
async def disable_strategy(name: str):
    """Disable a strategy"""
    if engine.disable_strategy(name):
        return {"status": "disabled", "strategy": name}
    raise HTTPException(status_code=404, detail=f"Strategy not found: {name}")


@app.post("/reset-daily")
async def reset_daily():
    """Reset daily counters for all strategies"""
    for strategy in engine.strategies.values():
        strategy.reset_daily()
    return {"status": "reset"}


def main():
    """Run the strategy engine server"""
    port = int(os.getenv('PORT', '8005'))
    host = os.getenv('HOST', '0.0.0.0')
    
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == '__main__':
    main()

