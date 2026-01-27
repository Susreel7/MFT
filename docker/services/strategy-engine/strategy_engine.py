"""
MFT Strategy Engine Service

Runs trading strategies, generates signals, and provides REST API for monitoring.

Endpoints: /health, /stats, /strategies, /position, /signals
"""

import asyncio
import json
import time
import os
import logging
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import asdict

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse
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
)

# Import scalping strategy (MFT mode with dynamic targets)
from scalping_strategy import (
    ScalpingEngine, NIFTY_LOT_SIZE, BANKNIFTY_LOT_SIZE,
    DEFAULT_TARGET_ATR_MULT, DEFAULT_SL_ATR_MULT,
    MIN_TARGET_POINTS, MAX_TARGET_POINTS,
    calculate_breakeven
)

from base_strategy import (
    create_iron_condor, create_straddle, create_strangle,
    calculate_spread_metrics
)
from option_subscription_manager import OptionSubscriptionManager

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


class TrendFollowingStrategy(BaseStrategy):
    """Trend-following debit spread: Bull Call on TRENDING_UP, Bear Put on TRENDING_DOWN"""
    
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
        self.otm_distance = self.config.get('otm_distance', 100)  # Keep close to ATM for available chain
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
        
        spot = features.get('spot_price', features.get('last_price', features.get('close', 0)))
        if spot == 0:
            return None
        
        instrument = features.get('instrument', self.default_instrument)
        lot_size = self.get_lot_size(instrument)
        option_chain = features.get('option_chain', {})
        
        # Create short strangle with tokens from option chain
        legs = self._create_short_strangle(spot, option_chain, lot_size)
        
        if not legs:
            return None
        
        metrics = calculate_spread_metrics(legs)
        
        # For credit strategies, net_premium is negative (money received)
        # Convert to positive for profit tracking
        credit_received = abs(metrics['net_premium'])
        
        trade_setup = TradeSetup(
            strategy_id=self.strategy_id,
            instrument=instrument,
            direction=Direction.NEUTRAL.value,
            structure=StructureType.STRANGLE.value,
            legs=[leg.to_dict() for leg in legs],
            entry_price=credit_received,  # Credit received (positive)
            stop_loss=credit_received * self.stop_loss_pct,
            target=credit_received * self.target_pct,
            max_loss=credit_received * 2,  # Define reasonable max loss for paper trading
            max_profit=credit_received,
            confidence=confidence,
            reason=f"Range-bound market, VIX={vix:.1f}, selling premium",
            spot_price=spot,
            vix_at_entry=vix,
            regime=regime
        )
        
        return trade_setup
    
    def check_exit(self, features: Dict, position: Dict) -> Optional[str]:
        """Check exit for range-bound strategy with real-time P&L tracking"""
        
        if not position:
            return None
        
        # Minimum hold time (5 minutes) to prevent immediate exit
        entry_time = position.get('entry_time', 0)
        hold_time_minutes = (time.time() - entry_time) / 60
        if hold_time_minutes < 5:
            return None
        
        # Calculate REAL P&L from option chain
        option_chain = features.get('option_chain', {})
        strikes = option_chain.get('strikes', {})
        legs = position.get('legs', [])
        lot_size = position.get('lot_size', 25)
        max_profit = position.get('max_profit', 0)
        
        unrealized_pnl = 0
        if strikes and legs:
            for leg in legs:
                leg_strike = str(leg.get('strike', 0))
                leg_type = leg.get('option_type', '')
                entry_price = leg.get('price', 0)
                action = leg.get('action', '')
                
                # Get current price from option chain
                strike_data = strikes.get(leg_strike, {})
                if leg_type == 'CE':
                    current_price = strike_data.get('ce_price', entry_price)
                else:
                    current_price = strike_data.get('pe_price', entry_price)
                
                # For SHORT (SELL): profit when price goes down
                # For LONG (BUY): profit when price goes up
                if action == 'SELL':
                    leg_pnl = (entry_price - current_price) * lot_size
                else:
                    leg_pnl = (current_price - entry_price) * lot_size
                
                unrealized_pnl += leg_pnl
            
            # Log P&L periodically (every ~30 seconds based on cycle)
            if int(time.time()) % 30 == 0:
                logger.info(f"[Range Bound] Unrealized P&L: ₹{unrealized_pnl:.2f} (Target: ₹{max_profit * self.target_pct:.2f})")
        
        # TARGET HIT: P&L >= 40% of max profit
        if max_profit > 0 and unrealized_pnl >= max_profit * self.target_pct:
            logger.info(f"TARGET HIT! P&L: ₹{unrealized_pnl:.2f} >= Target: ₹{max_profit * self.target_pct:.2f}")
            return "TARGET_HIT"
        
        # STOP LOSS: P&L <= -60% of max profit  
        if max_profit > 0 and unrealized_pnl <= -max_profit * self.stop_loss_pct:
            logger.info(f"STOP LOSS! P&L: ₹{unrealized_pnl:.2f} <= Stop: ₹{-max_profit * self.stop_loss_pct:.2f}")
            return "STOP_LOSS"
        
        # Check spot movement from entry (additional safety)
        entry_spot = position.get('spot_at_entry', 0)
        current_spot = features.get('spot_price', entry_spot)
        
        if entry_spot > 0:
            spot_move_pct = abs(current_spot - entry_spot) / entry_spot * 100
            if spot_move_pct > 0.8:  # Increased from 0.5% to 0.8%
                return "STOP_LOSS_BREAKOUT"
        
        # Time-based exit: after 2 hours, take profit if in range
        if hold_time_minutes >= 120:
            return "TIME_EXIT"
        
        # Regime change - exit if no longer range-bound
        regime = features.get('regime', features.get('current_regime', ''))
        if regime in ['TRENDING_UP', 'TRENDING_DOWN', 'VOLATILE_CHOPPY']:
            return "REGIME_CHANGE"
        
        # EOD exit: exit 30 minutes before close
        minutes_to_close = features.get('minutes_to_close', 375)
        if minutes_to_close <= 30:
            return "EOD_EXIT"
        
        return None
    
    def _create_short_strangle(self, spot: float, option_chain: Dict, lot_size: int) -> List[SpreadLeg]:
        """Create short strangle using available strikes from option chain with instrument tokens"""
        atm = self.find_atm_strike(spot)
        strikes_data = option_chain.get('strikes', {})
        
        # Get available strikes
        available_strikes = [int(s) for s in strikes_data.keys()]
        
        if not available_strikes:
            logger.warning("No strikes available in option chain")
            return []
        
        sorted_strikes = sorted(available_strikes)
        # Find nearest available strike above ATM for CE (1-2 strikes OTM)
        ce_candidates = [s for s in sorted_strikes if s > atm]
        ce_strike = ce_candidates[min(1, len(ce_candidates)-1)] if ce_candidates else atm + 50
        
        # Find nearest available strike below ATM for PE (1-2 strikes OTM)
        pe_candidates = [s for s in sorted_strikes if s < atm]
        pe_strike = pe_candidates[-min(2, len(pe_candidates))] if pe_candidates else atm - 50
        
        # Get prices and tokens from option chain
        ce_data = strikes_data.get(str(ce_strike), {})
        pe_data = strikes_data.get(str(pe_strike), {})
        
        ce_price = ce_data.get('ce_price', 0)
        pe_price = pe_data.get('pe_price', 0)
        ce_token = ce_data.get('ce_token', 0)
        pe_token = pe_data.get('pe_token', 0)
        
        # Skip if prices are not available
        if ce_price <= 0 or pe_price <= 0:
            logger.warning(f"Missing prices: CE {ce_strike}={ce_price}, PE {pe_strike}={pe_price}")
            return []
        
        logger.info(f"Creating strangle: SELL {ce_strike}CE@{ce_price} (token:{ce_token}), SELL {pe_strike}PE@{pe_price} (token:{pe_token})")
        
        legs = [
            SpreadLeg(ce_strike, 'CE', 'SELL', lot_size, ce_price, instrument_token=ce_token),
            SpreadLeg(pe_strike, 'PE', 'SELL', lot_size, pe_price, instrument_token=pe_token)
        ]
        return legs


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


class StrategyEngine:
    """Main strategy engine that manages multiple strategies and scalping mode"""
    
    def __init__(self):
        self.strategies: Dict[str, BaseStrategy] = {}
        self.enabled_strategies: set = set()
        self.redis_client = None
        self.context: Optional[StrategyContext] = None
        
        # KiteConnect client for option token resolution
        self.kite_client = None
        self.option_token_map: Dict[str, Dict] = {}  # token -> {index, strike, type}
        
        # Signal tracking
        self.signals: List[Dict] = []
        self.max_signals = 100
        self.signal_history: List[Dict] = []
        self.max_history = 1000
        
        # Current position tracking
        self.current_position: Optional[Dict] = None
        
        # Option subscription manager for real-time option price tracking
        gateway_url = os.getenv('MARKET_DATA_GATEWAY_URL', 'http://market-data-gateway:8000')
        self.option_subscription_manager: Optional[OptionSubscriptionManager] = None
        
        # ATM tracking - track subscribed ATM vs current ATM
        self.subscribed_atm = {'NIFTY': 0, 'BANKNIFTY': 0}  # ATM at subscription time
        self.current_atm = {'NIFTY': 0, 'BANKNIFTY': 0}     # Current ATM (updated with each tick)
        
        # Scalping engine for high-frequency small-target trading
        self.scalping_engine: Optional[ScalpingEngine] = None
        self.scalping_mode = os.getenv('SCALPING_MODE', 'false').lower() == 'true'
        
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
        
        # Exit signal consumer
        self.exit_signal_consumer_group = 'strategy_engine_exit_group'
        self.exit_signal_consumer_name = f'strategy_engine_{os.getpid()}'
        
        self.running = False
        self.start_time = time.time()
    
    async def initialize(self):
        """Initialize the engine"""
        logger.info("Initializing Strategy Engine...")
        
        # Connect to Redis
        await self._connect_redis()
        
        # Initialize context (before registering strategies)
        self.context = StrategyContext(self.redis_client)
        
        # Initialize option subscription manager
        gateway_url = os.getenv('MARKET_DATA_GATEWAY_URL', 'http://market-data-gateway:8000')
        kite_client = self._init_kite_client()
        self.option_subscription_manager = OptionSubscriptionManager(
            gateway_url=gateway_url,
            kite_client=kite_client
        )
        logger.info("Option subscription manager initialized")
        
        # Register strategies (after context is initialized)
        self._register_strategies()
        
        # Update context for strategies that need it
        self._update_strategy_contexts()
        
        # Load any persisted state from Redis
        await self._load_state()
        
        # Initialize exit signal consumer group
        await self._init_exit_signal_consumer()
        
        # Initialize scalping engine if enabled
        if self.scalping_mode:
            await self._init_scalping_engine()
            # Subscribe to ATM options for real-time option data
            await self._subscribe_atm_options()
        
        logger.info(f"Strategy Engine initialized with {len(self.strategies)} strategies")
        if self.scalping_mode:
            logger.info(f"SCALPING MODE ENABLED - MFT EVENT-DRIVEN (Dynamic volatility-based targets)")
    
    def _init_kite_client(self):
        """Initialize KiteConnect client for option token resolution"""
        try:
            from kiteconnect import KiteConnect
            import yaml
            
            paths = ['/app/config/credentials.yaml', 'config/credentials.yaml']
            for path in paths:
                if os.path.exists(path):
                    with open(path, 'r') as f:
                        creds = yaml.safe_load(f)
                    zerodha = creds.get('zerodha', {})
                    api_key = zerodha.get('api_key', '')
                    access_token = zerodha.get('access_token', '')
                    
                    if api_key and access_token:
                        kite = KiteConnect(api_key=api_key)
                        kite.set_access_token(access_token)
                        logger.info("Kite Connect initialized for option token resolution")
                        self.kite_client = kite  # Store for later use
                        return kite
            
            logger.warning("Kite credentials not found - option token resolution disabled")
            return None
        except ImportError:
            logger.warning("KiteConnect not available - option token resolution disabled")
            return None
        except Exception as e:
            logger.error(f"Failed to init Kite client: {e}")
            return None
    
    async def _subscribe_atm_options(self):
        """
        Subscribe to ATM option tokens for scalping - REDUCED SCOPE v3.0
        
        Why reduced subscription (ATM only):
        - Zerodha WS tick batching causes delays with many subscriptions
        - Redis queue delays increase with more instruments
        - We only trade 1 position at a time anyway
        - Decision quality improves when noise reduces
        
        Per index: ATM CE + ATM PE only (2 options per index, 4 total)
        """
        if not hasattr(self, 'kite_client') or self.kite_client is None:
            logger.warning("Kite client not available - cannot subscribe to options")
            return
        
        try:
            from datetime import datetime, timedelta
            
            # Get NFO instruments
            logger.info("Fetching NFO instruments for option token resolution...")
            instruments = self.kite_client.instruments("NFO")
            
            # Token to symbol mapping for tick processing
            self.option_token_map = {}
            tokens_to_subscribe = []
            today = datetime.now().date()
            
            for index_name in ['NIFTY', 'BANKNIFTY']:
                # Get current spot price - try multiple sources
                features = await self.context.get_features_async(index_name) if self.context else {}
                spot_price = features.get('spot_price', 0)
                
                # Fallback: Fetch directly from Kite if no spot price in Redis
                if spot_price <= 0 and self.kite_client:
                    try:
                        index_token = 256265 if index_name == 'NIFTY' else 260105
                        quote = self.kite_client.quote(f"NSE:{index_name} 50" if index_name == 'NIFTY' else f"NSE:{index_name}")
                        if quote:
                            key = f"NSE:{index_name} 50" if index_name == 'NIFTY' else f"NSE:{index_name}"
                            spot_price = quote.get(key, {}).get('last_price', 0)
                            logger.info(f"Fetched {index_name} spot price from Kite: {spot_price}")
                    except Exception as e:
                        logger.warning(f"Failed to fetch spot from Kite: {e}")
                
                if spot_price <= 0:
                    logger.warning(f"No spot price for {index_name}, skipping option subscription")
                    continue
                
                # Calculate ATM strike
                strike_interval = 50 if index_name == 'NIFTY' else 100
                atm_strike = round(spot_price / strike_interval) * strike_interval
                
                # v3.3.1: ATM + ATM±1 to handle ATM shift during the day
                # ATM can shift by 1 strike as market moves - subscribe to both
                # Still only 4-6 options total (vs 20 before), maintains low noise
                strikes_to_get = [
                    atm_strike - strike_interval,  # ATM-1 (in case market falls)
                    atm_strike,                     # ATM
                    atm_strike + strike_interval,  # ATM+1 (in case market rises)
                ]
                
                # Find the nearest expiry from actual instruments (more reliable)
                index_instruments = [
                    i for i in instruments 
                    if i['name'] == index_name 
                    and i['instrument_type'] in ['CE', 'PE']
                    and i['expiry'] >= today
                ]
                
                if not index_instruments:
                    logger.warning(f"No instruments found for {index_name}")
                    continue
                
                # Get unique expiries and find the nearest
                expiries = sorted(set(i['expiry'] for i in index_instruments))
                current_expiry = expiries[0] if expiries else None
                
                if not current_expiry:
                    logger.warning(f"No valid expiry found for {index_name}")
                    continue
                
                logger.info(f"{index_name}: Spot={spot_price}, ATM={atm_strike}, Expiry={current_expiry} (ATM±1 = {strikes_to_get})")
                
                # Track subscribed ATM for later comparison
                self.subscribed_atm[index_name] = atm_strike
                
                # Filter instruments for this index and nearest expiry - ATM CE + PE only
                option_count = 0
                for inst in index_instruments:
                    if inst['expiry'] != current_expiry:
                        continue
                    if inst['strike'] not in strikes_to_get:
                        continue
                    
                    token = inst['instrument_token']
                    strike = int(inst['strike'])
                    opt_type = inst['instrument_type']
                    
                    # Store mapping: token -> (index, strike, type)
                    self.option_token_map[str(token)] = {
                        'index': index_name,
                        'strike': strike,
                        'type': opt_type,
                        'symbol': inst['tradingsymbol']
                    }
                    tokens_to_subscribe.append(token)
                    logger.info(f"  {inst['tradingsymbol']} (token: {token})")
                    option_count += 1
                
                logger.info(f"  Found {option_count} options for {index_name} (ATM CE + PE)")
            
            if tokens_to_subscribe:
                # Subscribe via market data gateway
                gateway_url = os.getenv('MARKET_DATA_GATEWAY_URL', 'http://market-data-gateway:8001')
                import requests
                
                try:
                    response = requests.post(
                        f"{gateway_url}/subscribe",
                        json={'instruments': tokens_to_subscribe},
                        timeout=10
                    )
                    if response.status_code == 200:
                        result = response.json()
                        logger.info(f"✅ Subscribed to {len(tokens_to_subscribe)} option tokens via gateway")
                        logger.info(f"   Total subscriptions: {result.get('total', 'unknown')}")
                    else:
                        logger.error(f"Failed to subscribe: {response.status_code} - {response.text}")
                except Exception as e:
                    logger.error(f"Error subscribing to options: {e}")
            else:
                logger.warning("No option tokens found to subscribe")
                
        except Exception as e:
            logger.error(f"Failed to subscribe to ATM options: {e}")
            import traceback
            traceback.print_exc()
    
    async def _resubscribe_atm_options_for_index(self, index_name: str, new_atm: int):
        """
        Re-subscribe to ATM options when ATM shifts significantly (v3.4 FIX)
        
        This CRITICAL fix prevents trading OTM options when market moves.
        Called when ATM shifts more than 1 strike from subscribed ATM.
        
        Args:
            index_name: NIFTY or BANKNIFTY
            new_atm: New ATM strike to subscribe to
        """
        if not hasattr(self, 'kite_client') or self.kite_client is None:
            logger.warning(f"Cannot resubscribe {index_name} - Kite client not available")
            return
        
        try:
            from datetime import datetime
            
            # Calculate strike interval and valid strikes
            strike_interval = 50 if index_name == 'NIFTY' else 100
            valid_strikes = [
                new_atm - strike_interval,  # ATM-1
                new_atm,                     # ATM
                new_atm + strike_interval,  # ATM+1
            ]
            
            logger.info(f"🔄 ATM RESUBSCRIBE: {index_name} → ATM={new_atm}, strikes={valid_strikes}")
            
            # Step 1: Clear stale options from scalping engine
            if hasattr(self, 'scalping_engine') and self.scalping_engine:
                removed = self.scalping_engine.clear_stale_options(index_name, valid_strikes)
                if removed > 0:
                    logger.info(f"   Cleared {removed} stale options from {index_name} monitor")
            
            # Step 2: Get instruments for new strikes
            instruments = self.kite_client.instruments("NFO")
            today = datetime.now().date()
            
            # Find instruments for this index
            index_instruments = [
                i for i in instruments 
                if i['name'] == index_name 
                and i['instrument_type'] in ['CE', 'PE']
                and i['expiry'] >= today
            ]
            
            if not index_instruments:
                logger.warning(f"No instruments found for {index_name}")
                return
            
            # Get nearest expiry
            expiries = sorted(set(i['expiry'] for i in index_instruments))
            current_expiry = expiries[0] if expiries else None
            
            if not current_expiry:
                logger.warning(f"No valid expiry found for {index_name}")
                return
            
            # Step 3: Subscribe to new ATM options
            tokens_to_subscribe = []
            for inst in index_instruments:
                if inst['expiry'] != current_expiry:
                    continue
                if inst['strike'] not in valid_strikes:
                    continue
                
                token = inst['instrument_token']
                strike = int(inst['strike'])
                opt_type = inst['instrument_type']
                
                # Update token map
                self.option_token_map[str(token)] = {
                    'index': index_name,
                    'strike': strike,
                    'type': opt_type,
                    'symbol': inst['tradingsymbol']
                }
                tokens_to_subscribe.append(token)
                logger.info(f"   + {inst['tradingsymbol']} (token: {token})")
            
            if tokens_to_subscribe:
                gateway_url = os.getenv('MARKET_DATA_GATEWAY_URL', 'http://market-data-gateway:8001')
                import requests
                
                response = requests.post(
                    f"{gateway_url}/subscribe",
                    json={'instruments': tokens_to_subscribe},
                    timeout=10
                )
                if response.status_code == 200:
                    # Update subscribed ATM
                    self.subscribed_atm[index_name] = new_atm
                    logger.info(f"✅ Resubscribed {index_name} to {len(tokens_to_subscribe)} new ATM options")
                else:
                    logger.error(f"Resubscribe failed: {response.status_code} - {response.text}")
            
            # Step 4: Clean up old tokens from option_token_map
            old_tokens = []
            for token_str, info in list(self.option_token_map.items()):
                if info['index'] == index_name and info['strike'] not in valid_strikes:
                    old_tokens.append(token_str)
            
            for token_str in old_tokens:
                del self.option_token_map[token_str]
                logger.debug(f"   Removed old token mapping: {token_str}")
            
            logger.info(f"🔄 ATM RESUBSCRIBE COMPLETE: {index_name} now trading ATM={new_atm}")
                
        except Exception as e:
            logger.error(f"Failed to resubscribe {index_name}: {e}")
            import traceback
            traceback.print_exc()
    
    async def _get_option_chain_async(self, instrument: str) -> Dict:
        """Fetch option chain data from Redis"""
        if self.redis_client is None:
            return {}
        
        try:
            data = await self.redis_client.get(f'mft:optionchain:{instrument}')
            return json.loads(data) if data else {}
        except Exception as e:
            logger.debug(f"Failed to get option chain for {instrument}: {e}")
            return {}
    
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
    
    async def _init_scalping_engine(self):
        """Initialize scalping engine for high-frequency trading"""
        try:
            # Create multi-index scalping engine
            self.scalping_engine = ScalpingEngine(
                redis_client=self.redis_client
            )
            
            # Initialize each index with current spot prices
            indices_initialized = 0
            for index_name in ['NIFTY', 'BANKNIFTY']:
                features = await self.context.get_features_async(index_name) if self.context else {}
                spot_price = features.get('spot_price', 0)
                
                if spot_price > 0:
                    self.scalping_engine.update_index(index_name, spot_price)
                    indices_initialized += 1
                    logger.info(f"Scalping: {index_name} initialized @ {spot_price}")
            
            if indices_initialized == 0:
                logger.warning("No indices initialized for scalping - will retry on data arrival")
            
            logger.info(f"Multi-Index Scalping Engine: {indices_initialized}/2 indices, ADAPTIVE TARGETS (ATR x {DEFAULT_TARGET_ATR_MULT})")
            logger.info(f"Monitoring: NIFTY, BANKNIFTY | ATM CE+PE each | 4 options total (reduced scope v3.0)")
            
        except Exception as e:
            logger.error(f"Failed to init scalping engine: {e}")
            self.scalping_engine = None
    
    async def _run_scalping_cycle(self):
        """
        Run a single scalping cycle - consume ticks from Redis stream directly.
        
        Data Flow:
        Market Data Gateway → Redis Stream (mft:ticks) → Strategy Engine → Scalping Engine
        """
        if self.scalping_engine is None:
            return
        
        try:
            # Consume ticks directly from Redis stream (low latency path)
            await self._consume_ticks_from_redis()
            
            # Run scalping cycle (check entry/exit)
            await self.scalping_engine.run_cycle()
            
        except Exception as e:
            logger.error(f"Scalping cycle error: {e}")
    
    async def _consume_ticks_from_redis(self):
        """
        Consume ticks from Redis stream 'mft:ticks' and feed to scalping engine.
        This is the single source of truth for all tick data.
        """
        if self.redis_client is None:
            return
        
        # Token to Index mapping
        TOKEN_MAP = {
            '256265': 'NIFTY',      # NIFTY 50
            '260105': 'BANKNIFTY',  # BANK NIFTY
            '264969': 'VIX',        # INDIA VIX (for reference)
        }
        
        # Get option token map (populated by _subscribe_atm_options)
        option_token_map = getattr(self, 'option_token_map', {})
        
        try:
            # Read latest ticks from stream (last 100 entries)
            messages = await self.redis_client.xrevrange('mft:ticks', count=100)
            
            if not messages:
                return
            
            # Process ticks (oldest first)
            options_updated = 0
            for message_id, tick_data in reversed(messages):
                token = tick_data.get('instrument_token', '')
                price = float(tick_data.get('last_price', 0))
                volume = int(tick_data.get('volume', 0))
                
                if price <= 0:
                    continue
                
                # Map token to index name (for spot prices)
                index_name = TOKEN_MAP.get(token)
                
                if index_name and index_name in ['NIFTY', 'BANKNIFTY']:
                    # =================================================================
                    # FIX #2 (v3.3.1): Pass 1 for volume in scalping mode
                    # =================================================================
                    # Zerodha index "volume" is cumulative, delayed, not tick-accurate
                    # Scalping uses tick intensity as the only participation proxy
                    # Passing volume=1 (constant) prevents accidental influence on logic
                    # while still satisfying TechnicalEngine's add_tick(price, volume)
                    # =================================================================
                    if self.scalping_mode:
                        self.scalping_engine.update_index(index_name, price, volume=1)
                    else:
                        self.scalping_engine.update_index(index_name, price, volume)
                    
                    # Update current ATM tracking
                    strike_interval = 50 if index_name == 'NIFTY' else 100
                    new_atm = round(price / strike_interval) * strike_interval
                    old_atm = self.current_atm.get(index_name, 0)
                    
                    # Only log ATM shift ONCE (when it actually changes)
                    if new_atm != old_atm:
                        self.current_atm[index_name] = new_atm
                        
                        # v3.4 FIX: RESUBSCRIBE if ATM shifted by 1 or more strikes
                        # This CRITICAL fix prevents trading OTM options when market moves
                        subscribed_atm = self.subscribed_atm.get(index_name, 0)
                        atm_shift = abs(new_atm - subscribed_atm)
                        
                        # Trigger resubscription if ATM shifted by 1+ strikes
                        if subscribed_atm > 0 and atm_shift >= strike_interval:
                            logger.warning(f"⚠️ ATM SHIFT: {index_name} moved from {subscribed_atm} to {new_atm} (Δ={new_atm - subscribed_atm})")
                            
                            # Trigger re-subscription (only in scalping mode)
                            if self.scalping_mode:
                                # Check cooldown to avoid rapid resubscription (10 seconds)
                                last_resub_key = f'_last_resub_{index_name}'
                                last_resub = getattr(self, last_resub_key, 0)
                                now = time.time()
                                
                                # Cooldown: 10 seconds between resubscriptions
                                if now - last_resub > 10:
                                    setattr(self, last_resub_key, now)
                                    logger.info(f"🔄 TRIGGERING ATM RESUBSCRIPTION for {index_name}...")
                                    import asyncio
                                    asyncio.create_task(self._resubscribe_atm_options_for_index(index_name, new_atm))
                                else:
                                    logger.debug(f"Skipping resubscription for {index_name} - cooldown active ({10 - (now - last_resub):.0f}s remaining)")
                
                # Handle option ticks using our token map
                elif token in option_token_map:
                    opt_info = option_token_map[token]
                    index_name = opt_info['index']
                    strike = opt_info['strike']
                    opt_type = opt_info['type']
                    
                    # Get bid/ask from tick data if available
                    bid = float(tick_data.get('best_bid', price - 0.5))
                    ask = float(tick_data.get('best_ask', price + 0.5))
                    
                    self.scalping_engine.update_option(
                        index_name, strike, opt_type,
                        price=price,
                        bid=bid,
                        ask=ask,
                        volume=volume
                    )
                    options_updated += 1
            
            # =================================================================
            # FIX #1 (v3.3.1): DISABLE option chain fallback in scalping mode
            # =================================================================
            # Option chain data is slower than ticks - prices can be stale by seconds
            # In scalping mode, this can cause:
            # - Overwriting fresh tick prices with stale chain prices
            # - False impulse failures
            # - Wrong scratch exits
            # - Spread distortion
            #
            # Scalping must be TICK-ONLY, no slow data.
            # =================================================================
            if self.scalping_mode:
                pass  # DO NOT pull option_chain data - use ticks only
            else:
                # Fallback: Also fetch option chain data from Redis for option prices
                # (This is used by simulation mode or external-data service)
                for index_name in ['NIFTY', 'BANKNIFTY']:
                    chain_data = await self.redis_client.get(f'mft:optionchain:{index_name}')
                    if chain_data:
                        try:
                            chain = json.loads(chain_data)
                            strikes = chain.get('strikes', {})
                            
                            for strike_str, data in strikes.items():
                                if not isinstance(data, dict):
                                    continue
                                
                                # Extract strike number from key (may be like "58900" or "BANK58900")
                                try:
                                    strike = int(strike_str)
                                except ValueError:
                                    # Extract digits from end of string
                                    digits = ''.join(filter(str.isdigit, strike_str))
                                    if not digits:
                                        continue
                                    strike = int(digits[-5:])  # Last 5 digits for strike
                                
                                # Update CE option
                                ce_price = data.get('ce_price', 0)
                                if ce_price > 0:
                                    self.scalping_engine.update_option(
                                        index_name, strike, "CE",
                                        price=ce_price,
                                        bid=ce_price - 0.5,
                                        ask=ce_price + 0.5,
                                        volume=data.get('ce_volume', 1)
                                    )
                                
                                # Update PE option
                                pe_price = data.get('pe_price', 0)
                                if pe_price > 0:
                                    self.scalping_engine.update_option(
                                        index_name, strike, "PE",
                                        price=pe_price,
                                        bid=pe_price - 0.5,
                                        ask=pe_price + 0.5,
                                        volume=data.get('pe_volume', 1)
                                    )
                        except json.JSONDecodeError:
                            pass
                        
        except Exception as e:
            logger.warning(f"Error consuming ticks: {e}")
    
    async def _init_exit_signal_consumer(self):
        """Initialize Redis consumer group for exit signals from Position Monitor"""
        if self.redis_client is None:
            return
        
        try:
            # Create consumer group for exit signals stream
            try:
                await self.redis_client.xgroup_create(
                    'mft:position:exit_signals',
                    self.exit_signal_consumer_group,
                    id='0',
                    mkstream=True
                )
                logger.info(f"Created exit signal consumer group: {self.exit_signal_consumer_group}")
            except Exception as e:
                # Group may already exist
                if "BUSYGROUP" not in str(e):
                    logger.warning(f"Failed to create exit signal consumer group: {e}")
                else:
                    logger.debug(f"Exit signal consumer group already exists")
        except Exception as e:
            logger.warning(f"Failed to init exit signal consumer: {e}")
    
    async def _process_exit_signals(self):
        """
        Process exit signals from Position Monitor service.
        
        CRITICAL PATH: This is the sub-100ms exit path.
        Position Monitor detects exit conditions and publishes to mft:position:exit_signals.
        Strategy Engine consumes these signals and executes the exit.
        """
        if self.redis_client is None:
            return
        
        try:
            # Read from exit signals stream with 10ms block timeout
            # This ensures we respond to exit signals within ~10ms
            messages = await self.redis_client.xreadgroup(
                groupname=self.exit_signal_consumer_group,
                consumername=self.exit_signal_consumer_name,
                streams={'mft:position:exit_signals': '>'},
                count=10,
                block=10  # 10ms block - critical for low latency
            )
            
            if not messages:
                return
            
            for stream_name, stream_messages in messages:
                for message_id, message_data in stream_messages:
                    try:
                        await self._handle_external_exit_signal(message_data)
                        
                        # Acknowledge the message
                        await self.redis_client.xack(
                            'mft:position:exit_signals',
                            self.exit_signal_consumer_group,
                            message_id
                        )
                    except Exception as e:
                        logger.error(f"Error processing exit signal {message_id}: {e}")
                        
        except Exception as e:
            logger.warning(f"Error reading exit signals: {e}")
    
    async def _handle_external_exit_signal(self, signal_data: Dict):
        """
        Handle exit signal from Position Monitor.
        
        Signal format:
        {
            'position_id': str,
            'exit_reason': str,  # TARGET_HIT, STOP_LOSS, TIME_EXIT, TRAILING_STOP, REGIME_CHANGE
            'current_pnl': float,
            'current_spot': float,
            'timestamp': float
        }
        """
        position_id = signal_data.get('position_id', '')
        exit_reason = signal_data.get('exit_reason', 'EXTERNAL_EXIT')
        current_pnl = float(signal_data.get('current_pnl', 0))
        
        logger.info(f"Received external exit signal: position={position_id}, reason={exit_reason}, pnl={current_pnl}")
        
        # Validate that this is our current position
        if not self.current_position:
            logger.warning(f"Exit signal received but no current position: {position_id}")
            return
        
        current_position_id = self.current_position.get('position_id', '')
        if current_position_id != position_id:
            logger.warning(f"Exit signal position mismatch: signal={position_id}, current={current_position_id}")
            return
        
        # Find the strategy that owns this position
        strategy_id = self.current_position.get('strategy_id', '')
        strategy = None
        strategy_name = None
        
        for name, strat in self.strategies.items():
            if strat.strategy_id == strategy_id:
                strategy = strat
                strategy_name = name
                break
        
        if not strategy:
            logger.error(f"Strategy not found for position: {strategy_id}")
            # Still process the exit to clear position
            await self._handle_exit_with_pnl(exit_reason, current_pnl)
            return
        
        # Update position with real P&L from Position Monitor
        self.current_position['unrealized_pnl'] = current_pnl
        
        # Execute exit
        await self._handle_exit(strategy, exit_reason, {})
        
        logger.info(f"External exit processed: {strategy.name} - {exit_reason}, P&L: ₹{current_pnl:.2f}")
    
    async def _handle_exit_with_pnl(self, reason: str, pnl: float):
        """Handle exit when strategy is not found (fallback)"""
        if not self.current_position:
            return
        
        # Calculate fees
        entry_price = self.current_position.get('entry_price', 0)
        lot_size = self.current_position.get('lot_size', 25)
        lots = self.current_position.get('lots', 1)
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
            'strategy': self.current_position.get('strategy_id', 'UNKNOWN'),
            'strategy_name': self.current_position.get('strategy_name', 'Unknown'),
            'instrument': self.current_position.get('instrument'),
            'reason': reason,
            'entry_price': entry_price,
            'pnl': pnl,
            'pnl_after_fees': pnl_after_fees,
            'fees': fees,
            'hold_time_minutes': (time.time() - self.current_position.get('entry_time', 0)) / 60,
            'daily_pnl': self.daily_stats['pnl'],
            'source': 'POSITION_MONITOR'  # Indicate this came from Position Monitor
        }
        
        self.signals.append(signal)
        if len(self.signals) > self.max_signals:
            self.signals.pop(0)
        
        self.signal_history.append(signal)
        if len(self.signal_history) > self.max_history:
            self.signal_history.pop(0)
        
        # Unsubscribe from option tokens
        position_id = self.current_position.get('position_id')
        if position_id and self.option_subscription_manager:
            self.option_subscription_manager.unsubscribe_from_position(position_id)
        
        await self._publish_signal(signal)
        
        # Clear current position
        self.current_position = None
        
        await self._save_state()
        
        logger.info(f"EXIT (fallback): {reason}, P&L: ₹{pnl_after_fees:.2f}")
    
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
            'otm_distance': 100,  # Reduced to fit available option chain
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
        
        # =================================================================
        # FIX #4 (v3.3.1): Disable non-scalping strategies in scalping mode
        # =================================================================
        # When SCALPING_MODE=true, other strategies should NOT run because:
        # - Extra CPU load
        # - Confusing logs
        # - Edge-case entry races on restarts
        #
        # Let scalping be EXCLUSIVE.
        # =================================================================
        if self.scalping_mode:
            self.enabled_strategies = set()  # Disable all non-scalping strategies
            logger.info("Scalping mode: Disabled all non-scalping strategies")
    
    async def run(self):
        """Main run loop"""
        self.running = True
        logger.info("Strategy Engine running...")
        
        if self.scalping_mode:
            logger.info("=" * 50)
            logger.info("MFT EVENT-DRIVEN SCALPING MODE ACTIVE")
            logger.info(f"DYNAMIC TARGETS: ATR x {DEFAULT_TARGET_ATR_MULT} (range: {MIN_TARGET_POINTS}-{MAX_TARGET_POINTS} Rs)")
            logger.info(f"TRAILING STOPS: Breakeven at 25%, Trail at 40%")
            logger.info(f"Lot Size: NIFTY={NIFTY_LOT_SIZE}, BANKNIFTY={BANKNIFTY_LOT_SIZE}")
            logger.info("=" * 50)
        
        # Start exit signal consumer as concurrent task
        exit_signal_task = asyncio.create_task(self._exit_signal_consumer_loop())
        
        try:
            while self.running:
                try:
                    if self.scalping_mode and self.scalping_engine:
                        # Run scalping cycle (faster - every 500ms)
                        await self._run_scalping_cycle()
                        await asyncio.sleep(0.5)
                    else:
                        # Run regular strategy cycle
                        await self._process_cycle()
                        await asyncio.sleep(1)
                except Exception as e:
                    logger.error(f"Error in strategy cycle: {e}")
                    await asyncio.sleep(5)
        finally:
            exit_signal_task.cancel()
            try:
                await exit_signal_task
            except asyncio.CancelledError:
                pass
    
    async def _exit_signal_consumer_loop(self):
        """
        Dedicated loop for consuming exit signals from Position Monitor.
        
        CRITICAL: This runs independently with 10ms polling to ensure
        sub-100ms exit response times.
        """
        logger.info("Exit signal consumer started (10ms polling)")
        
        while self.running:
            try:
                await self._process_exit_signals()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in exit signal consumer: {e}")
                await asyncio.sleep(0.1)  # Brief pause on error
    
    async def _process_cycle(self):
        """Single processing cycle"""
        
        # Check if market is open
        if self.context and not self.context.is_market_open():
            return
        
        # Check for daily reset
        self._check_daily_reset()
        
        # Get latest data
        for instrument in ['NIFTY', 'BANKNIFTY']:
            # Use async methods to get fresh data from Redis
            features = await self.context.get_features_async(instrument) if self.context else {}
            prediction = await self.context.get_prediction_async(instrument) if self.context else {}
            
            if not features:
                continue
            
            # Add time context
            if self.context:
                features['minutes_since_open'] = self.context.get_minutes_since_open()
                features['minutes_to_close'] = self.context.get_minutes_to_close()
                features['instrument'] = instrument
                
                # Fetch and add option chain data
                option_chain = await self._get_option_chain_async(instrument)
                if option_chain:
                    # Convert option chain to option_prices format expected by strategies
                    option_prices = {}
                    strikes = option_chain.get('strikes', {})
                    for strike, data in strikes.items():
                        if isinstance(data, dict):
                            option_prices[f'{strike}CE'] = data.get('ce_price', 0)
                            option_prices[f'{strike}PE'] = data.get('pe_price', 0)
                    features['option_prices'] = option_prices
                    features['option_chain'] = option_chain
            
            # Check for exit first if we have a position
            if self.current_position:
                position_instrument = self.current_position.get('instrument', '')
                if position_instrument == instrument:
                    # =================================================================
                    # CRITICAL FIX (v3.3.1): SCALPING MODE EXIT AUTHORITY
                    # =================================================================
                    # For scalping mode: Position Monitor is the ONLY exit authority
                    # Do NOT call strategy.check_exit() - this causes double exits,
                    # wrong P&L attribution, and phantom SL/TARGET logs
                    #
                    # Rule (NON-NEGOTIABLE):
                    # - Scalping exits = Position Monitor ONLY
                    # - Strategy Engine exits = non-scalping strategies ONLY
                    # =================================================================
                    if self.scalping_mode:
                        # Scalping exits are handled by Position Monitor via _process_exit_signals()
                        # Do NOT check strategy-side exits
                        pass
                    else:
                        # Non-scalping strategies: use strategy-side exit logic
                        strategy_id = self.current_position.get('strategy_id')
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
                try:
                    trade_setup = strategy.check_entry(features, prediction)
                    if trade_setup:
                        logger.info(f"Strategy {strategy_name} generated trade setup: {trade_setup.structure}")
                        await self._handle_entry(strategy, trade_setup, features)
                        break  # Only enter one position at a time
                except Exception as e:
                    logger.error(f"Error in {strategy_name}.check_entry: {e}")
    
    async def _handle_entry(self, strategy: BaseStrategy, trade_setup: TradeSetup, features: Dict = None):
        """Handle trade entry signal"""
        
        # Validate trade setup
        is_valid, reason = trade_setup.validate()
        if not is_valid:
            logger.warning(f"Invalid trade setup: {reason}")
            return
        
        # Create position record
        position_id = f"{strategy.strategy_id}_{int(time.time())}"
        self.current_position = {
            'position_id': position_id,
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
        
        # Subscribe to option tokens for real-time price tracking
        if self.option_subscription_manager:
            legs_dict = [leg.to_dict() if hasattr(leg, 'to_dict') else leg for leg in trade_setup.legs]
            success = self.option_subscription_manager.subscribe_to_position(position_id, legs_dict)
            if success:
                logger.info(f"Subscribed to option tokens for position {position_id}")
            else:
                logger.warning(f"Failed to subscribe to option tokens for position {position_id}")
        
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
        
        # CRITICAL: Publish position to Position Monitor for real-time tracking
        # This enables sub-100ms exit detection
        await self._publish_position_to_monitor(self.current_position)
        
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
        
        # Calculate ACTUAL P&L from option chain prices
        entry_price = self.current_position.get('entry_price', 0)
        lot_size = self.current_position.get('lot_size', 25)
        lots = self.current_position.get('lots', 1)
        structure = self.current_position.get('structure', '')
        
        # =================================================================
        # CRITICAL FIX (v3.3.1): USE REAL P&L FOR SCALPING
        # =================================================================
        # For scalping: use real P&L from Position Monitor / ScalpingEngine
        # The estimated P&L below is WRONG for scalping because:
        # - Scalping has partial exits
        # - Scalping has scratches with micro P&L
        # - Scalping has real-time computed P&L
        #
        # For non-scalping: estimated P&L is OK for paper trading
        # =================================================================
        if self.scalping_mode:
            # Use real P&L from the position (set by Position Monitor)
            pnl = self.current_position.get('unrealized_pnl', 0)
            # Note: For scalping, fees are already calculated in ScalpingEngine
        else:
            # Estimate exit P&L based on exit reason (for non-scalping strategies)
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
        
        # =================================================================
        # FIX #3 (v3.3.1): Fees already included for scalping
        # =================================================================
        # ScalpingEngine already calculates and includes fees in its P&L
        # Position Monitor sends net P&L (after fees)
        # Double-counting fees causes under-reporting of scalping P&L
        # =================================================================
        if self.scalping_mode:
            fees = 0  # Already accounted upstream in ScalpingEngine
            pnl_after_fees = pnl  # pnl is already net-net
        else:
            # Estimate transaction costs for non-scalping strategies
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
        
        # Unsubscribe from option tokens
        position_id = self.current_position.get('position_id')
        if position_id and self.option_subscription_manager:
            success = self.option_subscription_manager.unsubscribe_from_position(position_id)
            if success:
                logger.info(f"Unsubscribed from option tokens for position {position_id}")
        
        await self._publish_signal(signal)
        
        # Notify Position Monitor that position is closed
        if position_id:
            await self._publish_position_closed_to_monitor(position_id)
        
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
    
    async def _publish_position_to_monitor(self, position: Dict):
        """
        Publish position to Position Monitor for real-time tracking.
        
        This is CRITICAL for sub-100ms exits:
        - Position Monitor receives the position details
        - Position Monitor subscribes to option ticks
        - Position Monitor tracks P&L and checks exit conditions
        """
        if self.redis_client is None:
            return
        
        try:
            # Prepare position data for Position Monitor
            position_data = {
                'position_id': position.get('position_id', ''),
                'strategy_id': position.get('strategy_id', ''),
                'strategy_name': position.get('strategy_name', ''),
                'instrument': position.get('instrument', ''),  # NIFTY or BANKNIFTY
                'direction': position.get('direction', ''),
                'structure': position.get('structure', ''),
                'legs': json.dumps(position.get('legs', [])),
                'entry_price': str(position.get('entry_price', 0)),
                'entry_time': str(position.get('entry_time', 0)),
                'stop_loss': str(position.get('stop_loss', 0)),
                'target': str(position.get('target', 0)),
                'max_loss': str(position.get('max_loss', 0)),
                'max_profit': str(position.get('max_profit', 0)),
                'spot_at_entry': str(position.get('spot_at_entry', 0)),
                'lot_size': str(position.get('lot_size', 25)),
                'lots': str(position.get('lots', 1)),
                'timestamp': str(time.time()),
            }
            
            # Publish to Position Monitor input stream
            await self.redis_client.xadd(
                'mft:position:new_positions',
                position_data,
                maxlen=1000
            )
            
            logger.info(f"Published position to Position Monitor: {position.get('position_id')}")
            
        except Exception as e:
            logger.error(f"Failed to publish position to monitor: {e}")
    
    async def _publish_position_closed_to_monitor(self, position_id: str):
        """Notify Position Monitor that position is closed"""
        if self.redis_client is None:
            return
        
        try:
            await self.redis_client.xadd(
                'mft:position:closed_positions',
                {
                    'position_id': position_id,
                    'timestamp': str(time.time()),
                },
                maxlen=1000
            )
            logger.info(f"Notified Position Monitor of closed position: {position_id}")
        except Exception as e:
            logger.warning(f"Failed to notify position closure: {e}")
    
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

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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
    
    # Add scalping stats if enabled
    if engine.scalping_mode and engine.scalping_engine:
        stats['scalping'] = engine.scalping_engine.get_stats()
        stats['scalping']['mode'] = 'MFT_EVENT_DRIVEN'
        stats['scalping']['target_atr_mult'] = DEFAULT_TARGET_ATR_MULT
        stats['scalping']['sl_atr_mult'] = DEFAULT_SL_ATR_MULT
        stats['scalping']['min_target'] = MIN_TARGET_POINTS
        stats['scalping']['max_target'] = MAX_TARGET_POINTS
        stats['scalping']['nifty_lot'] = NIFTY_LOT_SIZE
        stats['scalping']['banknifty_lot'] = BANKNIFTY_LOT_SIZE
        stats['scalping']['breakeven'] = calculate_breakeven()
    else:
        stats['scalping'] = {'mode': 'DISABLED'}
    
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


@app.get("/history/trades")
async def get_trade_history(limit: int = 50):
    """Get historical trades from database"""
    try:
        from trade_persistence import get_recent_trades
        trades = await get_recent_trades(limit)
        return {"trades": trades, "count": len(trades)}
    except Exception as e:
        return {"error": str(e), "trades": [], "count": 0}


@app.get("/history/stats")
async def get_historical_stats(days: int = 30):
    """Get historical daily stats from database"""
    try:
        from trade_persistence import get_historical_stats
        stats = await get_historical_stats(days)
        return {"daily_stats": stats, "days": len(stats)}
    except Exception as e:
        return {"error": str(e), "daily_stats": [], "days": 0}


@app.get("/history/today")
async def get_today_stats():
    """Get today's stats from database"""
    try:
        from trade_persistence import get_today_stats
        stats = await get_today_stats()
        return {"today": stats}
    except Exception as e:
        return {"error": str(e), "today": {}}


@app.get("/history/export")
async def export_session_data(date: str = None):
    """
    Export complete session data for diagnostic analysis.
    
    Returns:
    - trades: All trades with entry/exit snapshots
    - orders: All order executions
    - stats: Daily summary with regime breakdown
    
    Use ?date=2026-01-23 for specific date, otherwise today.
    """
    try:
        from trade_persistence import export_session_data
        from datetime import datetime, date as date_type
        
        if date:
            target_date = datetime.strptime(date, '%Y-%m-%d').date()
        else:
            target_date = date_type.today()
            
        data = await export_session_data(target_date)
        return data
    except Exception as e:
        return {"error": str(e), "trades": [], "orders": [], "stats": {}}


@app.post("/scalping/enable")
async def enable_scalping():
    """Enable scalping mode"""
    engine.scalping_mode = True
    if engine.scalping_engine is None:
        await engine._init_scalping_engine()
    return {"status": "enabled", "message": "Scalping mode enabled"}


@app.post("/scalping/disable")
async def disable_scalping():
    """Disable scalping mode"""
    engine.scalping_mode = False
    return {"status": "disabled", "message": "Scalping mode disabled"}


@app.get("/scalping/stats")
async def get_scalping_stats():
    """Get multi-index scalping statistics"""
    if engine.scalping_engine is None:
        return {"error": "Scalping engine not initialized"}
    
    stats = engine.scalping_engine.get_stats()
    technical = engine.scalping_engine.get_technical_summary()
    
    return {
        "mode": "MULTI-INDEX SCALPING",
        "indices": ["NIFTY", "BANKNIFTY"],
        "options_monitored": 20,
        "stats": stats,
        "technical": technical
    }


@app.get("/scalping/positions")
async def get_scalping_positions():
    """Get all open positions from OMS"""
    if engine.scalping_engine is None:
        return {"error": "Scalping engine not initialized"}
    
    return {
        "open_positions": engine.scalping_engine.get_open_positions(),
        "count": len(engine.scalping_engine.get_open_positions())
    }


@app.get("/scalping/trades")
async def get_trade_history(limit: int = 50):
    """Get trade history from OMS"""
    if engine.scalping_engine is None:
        return {"error": "Scalping engine not initialized"}
    
    return {
        "trades": engine.scalping_engine.get_trade_history(limit),
        "oms_analytics": engine.scalping_engine.oms.get_analytics()
    }


@app.get("/scalping/oms")
async def get_oms_status():
    """Get full OMS status"""
    if engine.scalping_engine is None:
        return {"error": "Scalping engine not initialized"}
    
    oms = engine.scalping_engine.oms
    return {
        "mode": "PAPER" if oms.paper_trading else "LIVE",
        "analytics": oms.get_analytics(),
        "open_positions": len(oms.positions),
        "total_orders": oms.total_orders,
        "total_fills": oms.total_fills,
        "pending_orders": len([o for o in oms.orders.values() if o.status.value == "PENDING"])
    }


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


@app.post("/scalping/reset")
async def reset_scalping_stats():
    """Reset scalping statistics and clear positions"""
    if engine.scalping_engine is None:
        return {"error": "Scalping engine not initialized"}
    
    # Reset OMS
    engine.scalping_engine.oms.orders.clear()
    engine.scalping_engine.oms.positions.clear()
    engine.scalping_engine.oms.closed_positions.clear()
    engine.scalping_engine.oms.total_orders = 0
    engine.scalping_engine.oms.total_fills = 0
    engine.scalping_engine.oms.total_trades = 0
    engine.scalping_engine.oms.winning_trades = 0
    engine.scalping_engine.oms.losing_trades = 0
    engine.scalping_engine.oms.total_pnl = 0.0
    
    # Reset risk management
    engine.scalping_engine.daily_loss = 0.0
    engine.scalping_engine.consecutive_losses = 0
    engine.scalping_engine.paused = False
    
    return {"status": "reset", "message": "Scalping stats cleared"}


@app.post("/scalping/refresh-atm")
async def refresh_atm_subscriptions():
    """
    Manually refresh ATM option subscriptions.
    
    Use this when options displayed are far from current ATM.
    Forces resubscription to current ATM±1 strikes.
    """
    if engine.scalping_engine is None:
        return {"error": "Scalping engine not initialized"}
    
    results = {}
    
    for index_name in ['NIFTY', 'BANKNIFTY']:
        try:
            # Get current ATM from scalping engine
            monitor = engine.scalping_engine.monitors.get(index_name)
            if not monitor or monitor.spot_price <= 0:
                results[index_name] = {"error": "No spot price available"}
                continue
            
            strike_interval = 50 if index_name == 'NIFTY' else 100
            new_atm = round(monitor.spot_price / strike_interval) * strike_interval
            old_atm = engine.subscribed_atm.get(index_name, 0)
            
            logger.info(f"🔄 Manual ATM refresh: {index_name} from {old_atm} to {new_atm}")
            
            # Force resubscription
            await engine._resubscribe_atm_options_for_index(index_name, new_atm)
            
            results[index_name] = {
                "status": "refreshed",
                "old_atm": old_atm,
                "new_atm": new_atm,
                "spot": monitor.spot_price
            }
            
        except Exception as e:
            results[index_name] = {"error": str(e)}
    
    return {"status": "ok", "results": results}


@app.get("/scalping/atm-status")
async def get_atm_status():
    """Get current ATM subscription status"""
    if engine.scalping_engine is None:
        return {"error": "Scalping engine not initialized"}
    
    status = {}
    
    for index_name in ['NIFTY', 'BANKNIFTY']:
        monitor = engine.scalping_engine.monitors.get(index_name)
        if monitor:
            strike_interval = 50 if index_name == 'NIFTY' else 100
            current_atm = round(monitor.spot_price / strike_interval) * strike_interval if monitor.spot_price > 0 else 0
            subscribed_atm = engine.subscribed_atm.get(index_name, 0)
            
            # Get subscribed option symbols
            subscribed_options = list(monitor.option_tas.keys())
            
            status[index_name] = {
                "spot_price": monitor.spot_price,
                "current_atm": current_atm,
                "subscribed_atm": subscribed_atm,
                "atm_drift": current_atm - subscribed_atm if subscribed_atm > 0 else 0,
                "subscribed_options": subscribed_options,
                "option_count": len(subscribed_options)
            }
    
    return status


# =============================================================================
# WebSocket Connections Manager
# =============================================================================

class ConnectionManager:
    """Manage WebSocket connections for live console"""
    
    def __init__(self):
        self.active_connections: List[WebSocket] = []
    
    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
    
    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
    
    async def broadcast(self, message: dict):
        """Send message to all connected clients"""
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except:
                pass


ws_manager = ConnectionManager()


# =============================================================================
# WebSocket Endpoints
# =============================================================================

@app.websocket("/ws/console")
async def websocket_console(websocket: WebSocket):
    """
    WebSocket endpoint for live trading console.
    
    TRUE REAL-TIME STREAMING - No artificial delays!
    Pushes data as fast as ticks arrive.
    """
    await ws_manager.connect(websocket)
    logger.info(f"WebSocket client connected. Total: {len(ws_manager.active_connections)}")
    
    import time
    last_send_time = 0
    tick_count = 0
    
    try:
        while True:
            start_time = time.perf_counter_ns()  # Nanosecond precision
            
            if engine.scalping_engine:
                # Calculate processing latency
                process_start = time.perf_counter_ns()
                
                # Helper to convert numpy types to Python types
                import numpy as np
                def to_python(obj):
                    if obj is None:
                        return None
                    # Check numpy bool FIRST (before dict/list)
                    if isinstance(obj, (np.bool_, np.bool8)):
                        return bool(obj)
                    if isinstance(obj, (np.integer, np.int8, np.int16, np.int32, np.int64)):
                        return int(obj)
                    if isinstance(obj, (np.floating, np.float16, np.float32, np.float64)):
                        return float(obj)
                    if isinstance(obj, np.ndarray):
                        return to_python(obj.tolist())
                    if isinstance(obj, dict):
                        return {k: to_python(v) for k, v in obj.items()}
                    if isinstance(obj, (list, tuple)):
                        return [to_python(v) for v in obj]
                    # Last resort: check for .item() method
                    if hasattr(obj, 'item') and callable(getattr(obj, 'item')):
                        try:
                            return obj.item()
                        except:
                            pass
                    return obj
                
                data = {
                    "type": "UPDATE",
                    "timestamp": datetime.now().isoformat(),
                    "server_time_ms": int(time.time() * 1000),  # Unix ms for latency calc
                    "indices": {},
                    "positions": to_python(engine.scalping_engine.get_open_positions()),
                    "stats": to_python(engine.scalping_engine.get_stats()),
                    "options": {},
                    "trades": to_python(engine.scalping_engine.get_trade_history(limit=20))
                }
                
                # Add index data with subscribed options and ENTRY CONDITIONS
                for name, monitor in engine.scalping_engine.monitors.items():
                    summary = to_python(monitor.get_summary())
                    data["indices"][name] = summary
                    
                    # ==============================================
                    # ENTRY CONDITIONS CHECKLIST (Per Index)
                    # ==============================================
                    from datetime import datetime as dt
                    now = dt.now()
                    hour, minute = now.hour, now.minute
                    current_mins = hour * 60 + minute
                    
                    # Check trading window (9:20-10:45 or 14:15-15:00)
                    in_morning = (9 * 60 + 20) <= current_mins <= (10 * 60 + 45)
                    in_afternoon = (14 * 60 + 15) <= current_mins <= (15 * 60 + 0)
                    in_trading_window = in_morning or in_afternoon
                    
                    # Get index technical data
                    idx_ta = monitor.index_ta
                    idx_price = idx_ta.last_price
                    idx_vwap = idx_ta.vwap
                    idx_ema9 = idx_ta.ema_9
                    idx_ema21 = idx_ta.ema_21
                    idx_range_exp = idx_ta.range_expansion
                    idx_vol_spike = idx_ta.volume_spike
                    idx_tick_count = idx_ta.tick_count
                    idx_warmup_complete = idx_ta.warmup_complete
                    idx_warmup_progress = idx_ta.warmup_progress
                    
                    # Calculate conditions
                    vwap_bullish = idx_price > idx_vwap if idx_vwap > 0 else False
                    vwap_bearish = idx_price < idx_vwap if idx_vwap > 0 else False
                    ema_bullish = idx_ema9 > idx_ema21 if idx_ema21 > 0 else False
                    ema_bearish = idx_ema9 < idx_ema21 if idx_ema21 > 0 else False
                    has_range_expansion = idx_range_exp >= 1.3
                    has_volume_spike = idx_vol_spike >= 2.0
                    
                    # Market regime
                    regime = "UNKNOWN"
                    if has_range_expansion and has_volume_spike:
                        regime = "VOL_EXPANSION ✅"
                    elif ema_bullish or ema_bearish:
                        regime = "TREND_CONT ✅"
                    elif not has_range_expansion:
                        regime = "LOW_VOL ❌"
                    else:
                        regime = "MEAN_REVERT ❌"
                    
                    # Build conditions list
                    # Convert to Python bool (numpy bool_ not JSON serializable)
                    entry_conditions = {
                        "warmup": {
                            "pass": bool(idx_warmup_complete),
                            "value": f"{int(idx_warmup_progress * 100)}% ({idx_tick_count} ticks)",
                            "required": "100 ticks minimum"
                        },
                        "trading_window": {
                            "pass": bool(in_trading_window),
                            "value": f"{hour:02d}:{minute:02d}",
                            "required": "9:20-10:45 or 14:15-15:00"
                        },
                        "range_expansion": {
                            "pass": bool(has_range_expansion),
                            "value": f"{idx_range_exp:.2f}x",
                            "required": "≥ 1.30x"
                        },
                        "volume_spike": {
                            "pass": bool(has_volume_spike),
                            "value": f"{idx_vol_spike:.2f}x",
                            "required": "≥ 2.00x"
                        },
                        "vwap_ce": {
                            "pass": bool(vwap_bullish),
                            "value": f"Price {'>' if vwap_bullish else '<'} VWAP",
                            "required": "Price > VWAP for CE"
                        },
                        "vwap_pe": {
                            "pass": bool(vwap_bearish),
                            "value": f"Price {'<' if vwap_bearish else '>'} VWAP",
                            "required": "Price < VWAP for PE"
                        },
                        "ema_ce": {
                            "pass": bool(ema_bullish),
                            "value": f"EMA9 {'>' if ema_bullish else '<'} EMA21",
                            "required": "EMA9 > EMA21 for CE"
                        },
                        "ema_pe": {
                            "pass": bool(ema_bearish),
                            "value": f"EMA9 {'<' if ema_bearish else '>'} EMA21",
                            "required": "EMA9 < EMA21 for PE"
                        },
                        "market_regime": {
                            "pass": bool("✅" in regime),
                            "value": regime,
                            "required": "VOL_EXPANSION or TREND_CONT"
                        },
                        "ema_9": round(idx_ema9, 2),
                        "ema_21": round(idx_ema21, 2),
                    }
                    
                    # Count passing conditions
                    ce_conditions_pass = sum([
                        in_trading_window, has_range_expansion, 
                        vwap_bullish, ema_bullish
                    ])
                    pe_conditions_pass = sum([
                        in_trading_window, has_range_expansion,
                        vwap_bearish, ema_bearish
                    ])
                    
                    entry_conditions["ce_score"] = f"{ce_conditions_pass}/4"
                    entry_conditions["pe_score"] = f"{pe_conditions_pass}/4"
                    entry_conditions["ready_ce"] = bool(ce_conditions_pass >= 3)
                    entry_conditions["ready_pe"] = bool(pe_conditions_pass >= 3)
                    
                    data["indices"][name]["entry_conditions"] = entry_conditions
                    
                    # Add option prices with bid/ask
                    options = {}
                    for symbol, opt_ta in monitor.option_tas.items():
                        spread = monitor.get_spread(symbol)
                        spread_pct = (spread / opt_ta.last_price * 100) if opt_ta.last_price > 0 else 0
                        options[symbol] = {
                            "price": opt_ta.last_price,
                            "bid": opt_ta.last_price - spread / 2,
                            "ask": opt_ta.last_price + spread / 2,
                            "vwap": opt_ta.vwap,
                            "rsi": opt_ta.rsi,
                            "momentum": opt_ta.momentum,
                            "support": opt_ta.support,
                            "resistance": opt_ta.resistance,
                            "spread": spread,
                            "spread_pct": round(float(spread_pct), 2),
                            "spread_ok": bool(spread_pct < 0.5)
                        }
                    data["options"][name] = options
                
                # Add processing time metrics
                process_time_us = (time.perf_counter_ns() - process_start) / 1000  # Microseconds
                data["metrics"] = {
                    "process_time_us": round(process_time_us, 2),
                    "tick_count": tick_count
                }
                tick_count += 1
                
                # Use json.dumps with custom encoder then send as text
                import json
                import numpy as np
                
                class NumpyEncoder(json.JSONEncoder):
                    def default(self, obj):
                        if isinstance(obj, np.bool_):
                            return bool(obj)
                        if isinstance(obj, np.integer):
                            return int(obj)
                        if isinstance(obj, np.floating):
                            return float(obj)
                        if isinstance(obj, np.ndarray):
                            return obj.tolist()
                        return super().default(obj)
                
                json_str = json.dumps(data, cls=NumpyEncoder)
                await websocket.send_text(json_str)
            
            # MINIMAL sleep - just yield to event loop (not blocking)
            await asyncio.sleep(0.01)  # 10ms = 100 updates/second MAX
            
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
        logger.info(f"WebSocket client disconnected. Total: {len(ws_manager.active_connections)}")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        ws_manager.disconnect(websocket)


@app.get("/console", response_class=HTMLResponse)
async def live_console():
    """Live trading console HTML page - Beautiful light theme"""
    # Import UI from separate file
    from console_ui import get_console_html
    return HTMLResponse(content=get_console_html())


# Old UI code removed - see console_ui.py
# Original dark theme preserved below for reference (commented out)
"""
OLD_DARK_THEME_HTML = '''
<!DOCTYPE html>
<html>
<head>
    <title>MFT Scalping Console</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'JetBrains Mono', 'Consolas', monospace;
            background: #0a0a0f;
            color: #e0e0e0;
            padding: 10px;
        }
        .header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 10px 20px;
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            border-radius: 8px;
            margin-bottom: 15px;
        }
        .header h1 { 
            font-size: 1.5rem; 
            background: linear-gradient(90deg, #00d4ff, #00ff88);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }
        .status { 
            display: flex; 
            gap: 20px;
        }
        .status-item {
            padding: 8px 15px;
            background: #1a1a2e;
            border-radius: 5px;
            border-left: 3px solid #00ff88;
        }
        .status-item.warning { border-left-color: #ffa500; }
        .status-item.danger { border-left-color: #ff4444; }
        
        .grid {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 15px;
        }
        .panel {
            background: #12121a;
            border: 1px solid #2a2a3e;
            border-radius: 8px;
            padding: 15px;
        }
        .panel h2 {
            font-size: 0.9rem;
            color: #888;
            margin-bottom: 10px;
            text-transform: uppercase;
            letter-spacing: 1px;
        }
        .index-card {
            background: #1a1a2e;
            padding: 12px;
            border-radius: 6px;
            margin-bottom: 10px;
        }
        .index-card h3 {
            font-size: 1rem;
            color: #00d4ff;
            margin-bottom: 8px;
        }
        .metric {
            display: flex;
            justify-content: space-between;
            padding: 4px 0;
            border-bottom: 1px solid #2a2a3e;
        }
        .metric:last-child { border-bottom: none; }
        .metric-label { color: #888; font-size: 0.8rem; }
        .metric-value { font-weight: bold; }
        .positive { color: #00ff88; }
        .negative { color: #ff4444; }
        .neutral { color: #ffa500; }
        
        .positions-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.85rem;
        }
        .positions-table th {
            text-align: left;
            padding: 8px;
            background: #1a1a2e;
            color: #888;
            text-transform: uppercase;
            font-size: 0.75rem;
        }
        .positions-table td {
            padding: 8px;
            border-bottom: 1px solid #2a2a3e;
        }
        
        .options-grid {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 8px;
        }
        .option-card {
            background: #1a1a2e;
            padding: 8px;
            border-radius: 4px;
            font-size: 0.8rem;
        }
        .option-card .symbol { color: #00d4ff; font-weight: bold; }
        .option-card .price { font-size: 1.1rem; font-weight: bold; }
        
        .log-container {
            max-height: 200px;
            overflow-y: auto;
            font-size: 0.8rem;
        }
        .log-entry {
            padding: 4px 8px;
            border-bottom: 1px solid #1a1a2e;
        }
        .log-entry.trade { background: rgba(0, 255, 136, 0.1); }
        .log-entry.exit { background: rgba(255, 68, 68, 0.1); }
        
        /* ENTRY CONDITIONS BOX */
        .conditions-box {
            background: linear-gradient(135deg, #1a1a2e 0%, #0f0f1a 100%);
            border: 1px solid #2a2a4e;
            border-radius: 8px;
            padding: 10px;
            margin: 10px 0;
        }
        .conditions-title {
            font-size: 0.9rem;
            font-weight: bold;
            color: #00d4ff;
            margin-bottom: 8px;
            border-bottom: 1px solid #2a2a4e;
            padding-bottom: 5px;
        }
        .conditions-grid {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 6px;
        }
        .cond-item {
            display: flex;
            align-items: center;
            gap: 6px;
            padding: 5px 8px;
            background: rgba(0,0,0,0.3);
            border-radius: 4px;
            font-size: 0.75rem;
        }
        .cond-item.pass {
            background: rgba(0, 255, 136, 0.15);
            border-left: 3px solid #00ff88;
        }
        .cond-item.fail {
            background: rgba(255, 68, 68, 0.15);
            border-left: 3px solid #ff4444;
        }
        .cond-icon { font-size: 0.9rem; }
        .cond-name { color: #888; flex: 1; }
        .cond-value { 
            font-weight: bold; 
            font-family: monospace;
        }
        .cond-item.pass .cond-value { color: #00ff88; }
        .cond-item.fail .cond-value { color: #ff4444; }
        
        .conditions-summary {
            display: flex;
            gap: 15px;
            margin-top: 8px;
            padding-top: 8px;
            border-top: 1px solid #2a2a4e;
        }
        .ce-status, .pe-status {
            padding: 4px 10px;
            border-radius: 4px;
            font-size: 0.8rem;
            font-weight: bold;
        }
        .ce-status { background: rgba(0, 255, 136, 0.2); color: #00ff88; }
        .pe-status { background: rgba(255, 100, 100, 0.2); color: #ff6464; }
        .ce-status.ready { background: #00ff88; color: #000; }
        .pe-status.ready { background: #ff6464; color: #000; }
        
        .conditions-detail {
            margin-top: 6px;
            color: #666;
            font-size: 0.7rem;
            text-align: center;
        }
        
        .connected { color: #00ff88; }
        .disconnected { color: #ff4444; }
    </style>
</head>
<body>
    <div class="header">
        <h1>⚡ MFT EVENT-DRIVEN SCALPING</h1>
        <div class="status">
            <div class="status-item" id="connection-status">
                <span class="disconnected">● CONNECTING...</span>
            </div>
            <div class="status-item">
                <span style="color:#888;">NET:</span> <span id="latency" style="color:#00ff88;">--</span>
            </div>
            <div class="status-item">
                <span style="color:#888;">UPS:</span> <span id="update-rate" style="color:#00d4ff;">0</span>/s
            </div>
            <div class="status-item">
                <span style="color:#888;">P&L:</span> <span id="total-pnl">₹0</span>
            </div>
            <div class="status-item">
                <span style="color:#888;">POS:</span> <span id="position-count">0</span>
            </div>
            <div class="status-item" id="time-display">
                <span id="current-time">--:--:--</span>
            </div>
        </div>
    </div>
    
    <div class="grid">
        <!-- Index Panels -->
        <div class="panel">
            <h2>📈 NIFTY</h2>
            <div class="index-card" id="nifty-card">
                <div class="metric"><span class="metric-label">Spot</span><span class="metric-value" id="nifty-spot">--</span></div>
                <div class="metric"><span class="metric-label">ATM</span><span class="metric-value" id="nifty-atm">--</span></div>
                <div class="metric"><span class="metric-label">RSI</span><span class="metric-value" id="nifty-rsi">--</span></div>
                <div class="metric"><span class="metric-label">VWAP</span><span class="metric-value" id="nifty-vwap">--</span></div>
                <div class="metric"><span class="metric-label">Support</span><span class="metric-value" id="nifty-support">--</span></div>
                <div class="metric"><span class="metric-label">Resistance</span><span class="metric-value" id="nifty-resistance">--</span></div>
                <div class="metric"><span class="metric-label">Momentum</span><span class="metric-value" id="nifty-momentum">--</span></div>
                <div class="metric"><span class="metric-label">Trend</span><span class="metric-value" id="nifty-trend">--</span></div>
            </div>
            
            <!-- ENTRY CONDITIONS CHECKLIST -->
            <div class="conditions-box" id="nifty-conditions">
                <div class="conditions-title">📋 ENTRY CONDITIONS</div>
                <div class="conditions-grid">
                    <div class="cond-item" id="nifty-cond-time">
                        <span class="cond-icon">⏰</span>
                        <span class="cond-name">Time Window</span>
                        <span class="cond-value" id="nifty-time-val">--</span>
                    </div>
                    <div class="cond-item" id="nifty-cond-range">
                        <span class="cond-icon">📊</span>
                        <span class="cond-name">Range Exp</span>
                        <span class="cond-value" id="nifty-range-val">--</span>
                    </div>
                    <div class="cond-item" id="nifty-cond-volume">
                        <span class="cond-icon">📈</span>
                        <span class="cond-name">Volume Spike</span>
                        <span class="cond-value" id="nifty-vol-val">--</span>
                    </div>
                    <div class="cond-item" id="nifty-cond-regime">
                        <span class="cond-icon">🎯</span>
                        <span class="cond-name">Regime</span>
                        <span class="cond-value" id="nifty-regime-val">--</span>
                    </div>
                </div>
                <div class="conditions-summary">
                    <span class="ce-status" id="nifty-ce-status">CE: 0/4</span>
                    <span class="pe-status" id="nifty-pe-status">PE: 0/4</span>
                </div>
                <div class="conditions-detail">
                    <small>CE: VWAP↑ + EMA9>21 | PE: VWAP↓ + EMA9<21</small>
                </div>
            </div>
            
            <h2>NIFTY OPTIONS</h2>
            <div class="options-grid" id="nifty-options"></div>
        </div>
        
        <div class="panel">
            <h2>📈 BANKNIFTY</h2>
            <div class="index-card" id="banknifty-card">
                <div class="metric"><span class="metric-label">Spot</span><span class="metric-value" id="banknifty-spot">--</span></div>
                <div class="metric"><span class="metric-label">ATM</span><span class="metric-value" id="banknifty-atm">--</span></div>
                <div class="metric"><span class="metric-label">RSI</span><span class="metric-value" id="banknifty-rsi">--</span></div>
                <div class="metric"><span class="metric-label">VWAP</span><span class="metric-value" id="banknifty-vwap">--</span></div>
                <div class="metric"><span class="metric-label">Support</span><span class="metric-value" id="banknifty-support">--</span></div>
                <div class="metric"><span class="metric-label">Resistance</span><span class="metric-value" id="banknifty-resistance">--</span></div>
                <div class="metric"><span class="metric-label">Momentum</span><span class="metric-value" id="banknifty-momentum">--</span></div>
                <div class="metric"><span class="metric-label">Trend</span><span class="metric-value" id="banknifty-trend">--</span></div>
            </div>
            
            <!-- ENTRY CONDITIONS CHECKLIST -->
            <div class="conditions-box" id="banknifty-conditions">
                <div class="conditions-title">📋 ENTRY CONDITIONS</div>
                <div class="conditions-grid">
                    <div class="cond-item" id="banknifty-cond-time">
                        <span class="cond-icon">⏰</span>
                        <span class="cond-name">Time Window</span>
                        <span class="cond-value" id="banknifty-time-val">--</span>
                    </div>
                    <div class="cond-item" id="banknifty-cond-range">
                        <span class="cond-icon">📊</span>
                        <span class="cond-name">Range Exp</span>
                        <span class="cond-value" id="banknifty-range-val">--</span>
                    </div>
                    <div class="cond-item" id="banknifty-cond-volume">
                        <span class="cond-icon">📈</span>
                        <span class="cond-name">Volume Spike</span>
                        <span class="cond-value" id="banknifty-vol-val">--</span>
                    </div>
                    <div class="cond-item" id="banknifty-cond-regime">
                        <span class="cond-icon">🎯</span>
                        <span class="cond-name">Regime</span>
                        <span class="cond-value" id="banknifty-regime-val">--</span>
                    </div>
                </div>
                <div class="conditions-summary">
                    <span class="ce-status" id="banknifty-ce-status">CE: 0/4</span>
                    <span class="pe-status" id="banknifty-pe-status">PE: 0/4</span>
                </div>
                <div class="conditions-detail">
                    <small>CE: VWAP↑ + EMA9>21 | PE: VWAP↓ + EMA9<21</small>
                </div>
            </div>
            
            <h2>BANKNIFTY OPTIONS</h2>
            <div class="options-grid" id="banknifty-options"></div>
        </div>
        
        <!-- Positions & Trades -->
        <div class="panel">
            <h2>💼 OPEN POSITIONS</h2>
            <table class="positions-table" id="positions-table">
                <thead>
                    <tr><th>Symbol</th><th>Qty</th><th>Entry</th><th>Current</th><th>Target</th><th>SL</th><th>P&L</th></tr>
                </thead>
                <tbody id="positions-body"></tbody>
            </table>
            
            <h2 style="margin-top: 15px;">📊 STATS</h2>
            <div id="stats-panel">
                <div class="metric"><span class="metric-label">Total Trades</span><span class="metric-value" id="total-trades">0</span></div>
                <div class="metric"><span class="metric-label">Win Rate</span><span class="metric-value" id="win-rate">0%</span></div>
                <div class="metric"><span class="metric-label">Daily Loss</span><span class="metric-value" id="daily-loss">₹0</span></div>
            </div>
            
            <h2 style="margin-top: 15px;">📜 TRADE LOG</h2>
            <div class="log-container" id="trade-log"></div>
        </div>
    </div>
    
    <script>
        const wsUrl = `ws://${window.location.host}/ws/console`;
        let ws = null;
        let reconnectInterval = null;
        
        // Real-time metrics
        let updateCount = 0;
        let lastSecondCount = 0;
        let minLatency = 9999;
        let maxLatency = 0;
        let avgLatency = 0;
        let latencySum = 0;
        let latencyCount = 0;
        let processTimeUs = 0;
        
        // Update metrics display every 500ms for responsiveness
        setInterval(() => {
            document.getElementById('update-rate').textContent = lastSecondCount * 2; // Extrapolate to /s
            lastSecondCount = updateCount;
            updateCount = 0;
            
            // Show latency
            if (latencyCount > 0) {
                avgLatency = latencySum / latencyCount;
                document.getElementById('latency').textContent = 
                    `${avgLatency.toFixed(0)}ms`;
                // Reset for next window
                latencySum = 0;
                latencyCount = 0;
                minLatency = 9999;
                maxLatency = 0;
            }
        }, 500);
        
        // Real-time clock with milliseconds
        setInterval(() => {
            const now = new Date();
            const timeStr = now.toLocaleTimeString('en-IN', {hour12: false}) + 
                '.' + String(now.getMilliseconds()).padStart(3, '0');
            document.getElementById('current-time').textContent = timeStr;
        }, 50);  // Update every 50ms for smooth clock
        
        function connect() {
            ws = new WebSocket(wsUrl);
            
            ws.onopen = () => {
                document.getElementById('connection-status').innerHTML = 
                    '<span class="connected">● STREAMING</span>';
                if (reconnectInterval) {
                    clearInterval(reconnectInterval);
                    reconnectInterval = null;
                }
            };
            
            ws.onclose = () => {
                document.getElementById('connection-status').innerHTML = 
                    '<span class="disconnected">● DISCONNECTED</span>';
                document.getElementById('latency').textContent = '--';
                document.getElementById('update-rate').textContent = '0';
                if (!reconnectInterval) {
                    reconnectInterval = setInterval(connect, 1000);
                }
            };
            
            ws.onerror = (error) => {
                console.error('WebSocket error:', error);
            };
            
            ws.onmessage = (event) => {
                const receiveTime = Date.now();
                const data = JSON.parse(event.data);
                
                // Calculate network latency from server Unix timestamp
                if (data.server_time_ms) {
                    const latency = receiveTime - data.server_time_ms;
                    // Accept reasonable latencies (even negative due to clock drift)
                    if (Math.abs(latency) < 10000) {
                        latencySum += Math.abs(latency);
                        latencyCount++;
                        minLatency = Math.min(minLatency, Math.abs(latency));
                        maxLatency = Math.max(maxLatency, Math.abs(latency));
                    }
                }
                
                // Update latency display immediately for responsiveness
                if (latencyCount > 0) {
                    const currentLatency = latencySum / latencyCount;
                    document.getElementById('latency').textContent = `${currentLatency.toFixed(0)}ms`;
                }
                
                // Show server processing time
                if (data.metrics && data.metrics.process_time_us) {
                    processTimeUs = data.metrics.process_time_us;
                }
                
                updateCount++;
                updateUI(data);
            };
        }
        
        function updateUI(data) {
            // Update indices
            for (const [name, idx] of Object.entries(data.indices || {})) {
                const prefix = name.toLowerCase();
                document.getElementById(`${prefix}-spot`).textContent = idx.spot?.toFixed(2) || '--';
                document.getElementById(`${prefix}-atm`).textContent = idx.atm || '--';
                document.getElementById(`${prefix}-rsi`).textContent = idx.rsi?.toFixed(1) || '--';
                document.getElementById(`${prefix}-vwap`).textContent = idx.vwap?.toFixed(2) || '--';
                document.getElementById(`${prefix}-support`).textContent = idx.support?.toFixed(2) || '--';
                document.getElementById(`${prefix}-resistance`).textContent = idx.resistance?.toFixed(2) || '--';
                document.getElementById(`${prefix}-momentum`).textContent = idx.momentum?.toFixed(2) || '--';
                document.getElementById(`${prefix}-trend`).textContent = idx.trend || '--';
                
                // Update ENTRY CONDITIONS
                if (idx.entry_conditions) {
                    const cond = idx.entry_conditions;
                    
                    // Time Window
                    const timeEl = document.getElementById(`${prefix}-cond-time`);
                    const timeValEl = document.getElementById(`${prefix}-time-val`);
                    if (timeEl && timeValEl) {
                        timeEl.className = 'cond-item ' + (cond.trading_window.pass ? 'pass' : 'fail');
                        timeValEl.textContent = cond.trading_window.value;
                    }
                    
                    // Range Expansion
                    const rangeEl = document.getElementById(`${prefix}-cond-range`);
                    const rangeValEl = document.getElementById(`${prefix}-range-val`);
                    if (rangeEl && rangeValEl) {
                        rangeEl.className = 'cond-item ' + (cond.range_expansion.pass ? 'pass' : 'fail');
                        rangeValEl.textContent = cond.range_expansion.value;
                    }
                    
                    // Volume Spike
                    const volEl = document.getElementById(`${prefix}-cond-volume`);
                    const volValEl = document.getElementById(`${prefix}-vol-val`);
                    if (volEl && volValEl) {
                        volEl.className = 'cond-item ' + (cond.volume_spike.pass ? 'pass' : 'fail');
                        volValEl.textContent = cond.volume_spike.value;
                    }
                    
                    // Market Regime
                    const regimeEl = document.getElementById(`${prefix}-cond-regime`);
                    const regimeValEl = document.getElementById(`${prefix}-regime-val`);
                    if (regimeEl && regimeValEl) {
                        regimeEl.className = 'cond-item ' + (cond.market_regime.pass ? 'pass' : 'fail');
                        regimeValEl.textContent = cond.market_regime.value;
                    }
                    
                    // CE/PE Scores
                    const ceStatus = document.getElementById(`${prefix}-ce-status`);
                    const peStatus = document.getElementById(`${prefix}-pe-status`);
                    if (ceStatus) {
                        ceStatus.textContent = 'CE: ' + cond.ce_score;
                        ceStatus.className = 'ce-status' + (cond.ready_ce ? ' ready' : '');
                    }
                    if (peStatus) {
                        peStatus.textContent = 'PE: ' + cond.pe_score;
                        peStatus.className = 'pe-status' + (cond.ready_pe ? ' ready' : '');
                    }
                }
            }
            
            // Update options - CE on LEFT, PE on RIGHT
            for (const [index, options] of Object.entries(data.options || {})) {
                const container = document.getElementById(`${index.toLowerCase()}-options`);
                if (container && options) {
                    // Separate CE and PE options
                    const ceOptions = [];
                    const peOptions = [];
                    
                    for (const [symbol, opt] of Object.entries(options)) {
                        const shortSymbol = symbol.replace(index, '');
                        const optData = { symbol, shortSymbol, ...opt };
                        if (symbol.includes('CE')) {
                            ceOptions.push(optData);
                        } else if (symbol.includes('PE')) {
                            peOptions.push(optData);
                        }
                    }
                    
                    // Sort by strike (extract number from symbol)
                    const getStrike = (s) => parseInt(s.shortSymbol.replace(/[^0-9]/g, '')) || 0;
                    ceOptions.sort((a, b) => getStrike(a) - getStrike(b));
                    peOptions.sort((a, b) => getStrike(a) - getStrike(b));
                    
                    // Build HTML with CE on left, PE on right
                    let html = '<div style="display:grid;grid-template-columns:1fr 1fr;gap:5px;">';
                    html += '<div style="text-align:center;color:#00ff88;font-weight:bold;padding:5px;">CALLS (CE)</div>';
                    html += '<div style="text-align:center;color:#ff4444;font-weight:bold;padding:5px;">PUTS (PE)</div>';
                    
                    const maxLen = Math.max(ceOptions.length, peOptions.length);
                    for (let i = 0; i < maxLen; i++) {
                        // CE option (left)
                        if (ceOptions[i]) {
                            const opt = ceOptions[i];
                            const pnlClass = opt.momentum > 0 ? 'positive' : opt.momentum < 0 ? 'negative' : '';
                            html += `<div class="option-card" style="border-left:3px solid #00ff88;">
                                <div class="symbol">${opt.shortSymbol}</div>
                                <div class="price ${pnlClass}">₹${opt.price?.toFixed(2) || '--'}</div>
                                <div style="font-size:0.65rem;color:#666;">M: ${opt.momentum?.toFixed(1) || '0'} | RSI: ${opt.rsi?.toFixed(0) || '50'}</div>
                            </div>`;
                        } else {
                            html += '<div></div>';
                        }
                        
                        // PE option (right)
                        if (peOptions[i]) {
                            const opt = peOptions[i];
                            const pnlClass = opt.momentum > 0 ? 'positive' : opt.momentum < 0 ? 'negative' : '';
                            html += `<div class="option-card" style="border-left:3px solid #ff4444;">
                                <div class="symbol">${opt.shortSymbol}</div>
                                <div class="price ${pnlClass}">₹${opt.price?.toFixed(2) || '--'}</div>
                                <div style="font-size:0.65rem;color:#666;">M: ${opt.momentum?.toFixed(1) || '0'} | RSI: ${opt.rsi?.toFixed(0) || '50'}</div>
                            </div>`;
                        } else {
                            html += '<div></div>';
                        }
                    }
                    html += '</div>';
                    container.innerHTML = html || '<div style="color:#666;text-align:center;">No options data</div>';
                }
            }
            
            // Update trade log
            const tradeLog = document.getElementById('trade-log');
            if (data.trades && data.trades.length > 0) {
                tradeLog.innerHTML = data.trades.map(t => {
                    const pnlClass = t.net_pnl > 0 ? 'positive' : t.net_pnl < 0 ? 'negative' : '';
                    const exitTime = t.entry_time ? new Date(t.entry_time).toLocaleTimeString('en-IN') : '';
                    const icon = t.net_pnl > 0 ? '✅' : '❌';
                    return `<div class="log-entry ${t.net_pnl > 0 ? 'trade' : 'exit'}">
                        ${icon} <strong>${t.symbol}</strong> | 
                        Entry: ₹${t.entry_price?.toFixed(1)} → Exit: ₹${t.exit_price?.toFixed(1)} | 
                        Qty: ${t.quantity} | 
                        <span class="${pnlClass}">P&L: ₹${t.net_pnl?.toFixed(0)}</span> | 
                        ${t.exit_reason}
                    </div>`;
                }).join('');
            } else {
                tradeLog.innerHTML = '<div style="color:#666;text-align:center;padding:10px;">No trades yet</div>';
            }
            
            // Update positions
            const posBody = document.getElementById('positions-body');
            if (data.positions && data.positions.length > 0) {
                posBody.innerHTML = data.positions.map(p => {
                    const pnl = p.unrealized_pnl || 0;
                    const pnlClass = pnl > 0 ? 'positive' : pnl < 0 ? 'negative' : '';
                    const qtyDisplay = `${p.quantity} (${p.num_lots || 1}L)`;
                    return `<tr>
                        <td>${p.symbol?.replace(p.index, '') || p.symbol}</td>
                        <td>${qtyDisplay}</td>
                        <td>₹${p.entry_price?.toFixed(1)}</td>
                        <td>₹${p.current_price?.toFixed(1)}</td>
                        <td class="positive">₹${p.target_price?.toFixed(1)}</td>
                        <td class="negative">₹${p.stop_loss_price?.toFixed(1)}</td>
                        <td class="${pnlClass}">₹${pnl.toFixed(0)}</td>
                    </tr>`;
                }).join('');
            } else {
                posBody.innerHTML = '<tr><td colspan="7" style="text-align:center;color:#666;">No open positions</td></tr>';
            }
            
            // Update stats
            if (data.stats) {
                document.getElementById('position-count').textContent = data.stats.open_positions || 0;
                document.getElementById('total-pnl').textContent = `₹${(data.stats.total_pnl || 0).toFixed(0)}`;
                document.getElementById('total-trades').textContent = data.stats.total_trades || 0;
                document.getElementById('win-rate').textContent = `${(data.stats.win_rate || 0).toFixed(1)}%`;
                document.getElementById('daily-loss').textContent = `₹${(data.stats.daily_loss || 0).toFixed(0)}`;
                
                // Color P&L
                const pnlEl = document.getElementById('total-pnl');
                const pnl = data.stats.total_pnl || 0;
                pnlEl.className = pnl > 0 ? 'positive' : pnl < 0 ? 'negative' : '';
            }
        }
        
        connect();
    </script>
</body>
</html>
'''
"""
# End of old dark theme reference


def main():
    """Run the strategy engine server"""
    port = int(os.getenv('PORT', '8005'))
    host = os.getenv('HOST', '0.0.0.0')
    
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == '__main__':
    main()

