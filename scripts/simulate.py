#!/usr/bin/env python3
"""
MFT Trading System - Market Data Simulator
============================================

Generate synthetic market data for testing:
- Price models: GBM (Geometric Brownian Motion) with jumps
- Scenarios: normal, volatile, trending_up, trending_down, crash
- Options chain generation with Greeks
- Realistic volume patterns and OI changes

Usage:
    python simulate.py --symbol NIFTY --scenario normal --duration 60
    python simulate.py --symbol BANKNIFTY --scenario volatile --speed 10
    python simulate.py --scenario crash --duration 30 --output data/crash_sim.csv
"""

import os
import sys
import json
import time
import math
import random
import argparse
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field, asdict
from enum import Enum
import numpy as np

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

try:
    import redis
    import yaml
except ImportError as e:
    print(f"Missing dependency: {e}")
    print("Run: pip install redis pyyaml numpy")
    sys.exit(1)


# =============================================================================
# CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)


class Scenario(str, Enum):
    """Market scenario types."""
    NORMAL = "normal"
    VOLATILE = "volatile"
    TRENDING_UP = "trending_up"
    TRENDING_DOWN = "trending_down"
    RANGE_BOUND = "range_bound"
    CRASH = "crash"
    SPIKE = "spike"
    EXPIRY_DAY = "expiry_day"


@dataclass
class ScenarioParams:
    """Parameters for each scenario."""
    # GBM parameters
    annual_drift: float = 0.10        # Annual drift (mu)
    annual_volatility: float = 0.15   # Annual volatility (sigma)
    
    # Jump parameters
    jump_intensity: float = 0.01      # Lambda - jump probability per tick
    jump_mean: float = 0.0            # Mean jump size
    jump_std: float = 0.02            # Jump size std dev
    
    # VIX range
    vix_base: float = 15.0
    vix_range: float = 5.0
    
    # Volume patterns
    volume_base: int = 100000
    volume_volatility: float = 0.3
    
    # Bid-ask spread (bps)
    spread_base_bps: float = 5.0
    spread_volatility_bps: float = 2.0


# Predefined scenarios
SCENARIOS: Dict[Scenario, ScenarioParams] = {
    Scenario.NORMAL: ScenarioParams(
        annual_drift=0.10,
        annual_volatility=0.15,
        jump_intensity=0.005,
        vix_base=14.0,
        vix_range=3.0
    ),
    Scenario.VOLATILE: ScenarioParams(
        annual_drift=0.0,
        annual_volatility=0.35,
        jump_intensity=0.02,
        jump_std=0.03,
        vix_base=22.0,
        vix_range=8.0,
        spread_base_bps=10.0
    ),
    Scenario.TRENDING_UP: ScenarioParams(
        annual_drift=0.30,
        annual_volatility=0.12,
        jump_intensity=0.003,
        vix_base=12.0,
        vix_range=2.0
    ),
    Scenario.TRENDING_DOWN: ScenarioParams(
        annual_drift=-0.25,
        annual_volatility=0.20,
        jump_intensity=0.01,
        vix_base=18.0,
        vix_range=5.0
    ),
    Scenario.RANGE_BOUND: ScenarioParams(
        annual_drift=0.0,
        annual_volatility=0.10,
        jump_intensity=0.002,
        vix_base=13.0,
        vix_range=2.0
    ),
    Scenario.CRASH: ScenarioParams(
        annual_drift=-0.80,
        annual_volatility=0.50,
        jump_intensity=0.05,
        jump_mean=-0.02,
        jump_std=0.04,
        vix_base=35.0,
        vix_range=15.0,
        spread_base_bps=25.0
    ),
    Scenario.SPIKE: ScenarioParams(
        annual_drift=0.60,
        annual_volatility=0.40,
        jump_intensity=0.03,
        jump_mean=0.01,
        jump_std=0.03,
        vix_base=25.0,
        vix_range=10.0
    ),
    Scenario.EXPIRY_DAY: ScenarioParams(
        annual_drift=0.0,
        annual_volatility=0.25,
        jump_intensity=0.015,
        vix_base=18.0,
        vix_range=6.0,
        volume_base=200000,
        volume_volatility=0.5
    ),
}


# Instrument configurations
INSTRUMENTS = {
    'NIFTY': {
        'token': 256265,
        'base_price': 22500.0,
        'lot_size': 50,
        'tick_size': 0.05,
        'strike_interval': 50
    },
    'BANKNIFTY': {
        'token': 260105,
        'base_price': 48000.0,
        'lot_size': 15,
        'tick_size': 0.05,
        'strike_interval': 100
    },
    'FINNIFTY': {
        'token': 257801,
        'base_price': 21000.0,
        'lot_size': 25,
        'tick_size': 0.05,
        'strike_interval': 50
    }
}


# =============================================================================
# DATA STRUCTURES
# =============================================================================

@dataclass
class TickData:
    """Simulated tick data."""
    instrument_token: int
    timestamp: str
    last_price: float
    open: float
    high: float
    low: float
    close: float
    volume: int
    change: float = 0.0
    change_percent: float = 0.0
    bid_price: float = 0.0
    bid_quantity: int = 0
    ask_price: float = 0.0
    ask_quantity: int = 0
    oi: int = 0
    
    def to_redis_format(self) -> Dict:
        return {k: str(v) for k, v in asdict(self).items()}


@dataclass
class OptionData:
    """Simulated option data."""
    instrument_token: int
    timestamp: str
    underlying_price: float
    strike: float
    expiry: str
    option_type: str  # CE or PE
    last_price: float
    bid_price: float
    ask_price: float
    iv: float
    delta: float
    gamma: float
    theta: float
    vega: float
    oi: int
    volume: int
    
    def to_redis_format(self) -> Dict:
        return {k: str(v) for k, v in asdict(self).items()}


# =============================================================================
# PRICE MODELS
# =============================================================================

class GBMWithJumps:
    """
    Geometric Brownian Motion with Merton Jump-Diffusion.
    
    dS = μSdt + σSdW + Sdq
    
    where:
    - μ = drift
    - σ = volatility  
    - dW = Wiener process
    - dq = Poisson jump process
    """
    
    def __init__(self, params: ScenarioParams, dt: float = 1/252/78):
        """
        Args:
            params: Scenario parameters
            dt: Time step (default: 1 candle = 5min of 6.5hr trading day)
        """
        self.params = params
        self.dt = dt
        
        # Convert annual parameters to per-step
        self.drift = params.annual_drift * dt
        self.volatility = params.annual_volatility * math.sqrt(dt)
        
    def step(self, price: float) -> float:
        """Generate next price."""
        # GBM component
        dW = np.random.normal(0, 1)
        gbm_return = self.drift + self.volatility * dW
        
        # Jump component
        jump = 0.0
        if np.random.random() < self.params.jump_intensity:
            jump = np.random.normal(
                self.params.jump_mean, 
                self.params.jump_std
            )
        
        # New price
        total_return = gbm_return + jump
        new_price = price * math.exp(total_return)
        
        return new_price
    
    def generate_path(self, start_price: float, steps: int) -> List[float]:
        """Generate price path."""
        prices = [start_price]
        price = start_price
        
        for _ in range(steps):
            price = self.step(price)
            prices.append(price)
        
        return prices


class VIXSimulator:
    """Simulate VIX movement correlated with price."""
    
    def __init__(self, params: ScenarioParams):
        self.params = params
        self.vix = params.vix_base
        
    def update(self, price_return: float) -> float:
        """Update VIX based on price return."""
        # VIX tends to increase with negative returns
        vix_change = -price_return * 50  # Amplify price moves
        vix_change += np.random.normal(0, 0.5)  # Random component
        
        self.vix += vix_change
        
        # Keep within bounds
        vix_min = self.params.vix_base - self.params.vix_range
        vix_max = self.params.vix_base + self.params.vix_range
        self.vix = max(vix_min, min(vix_max, self.vix))
        
        return self.vix


class VolumeSimulator:
    """Simulate realistic volume patterns."""
    
    # Intraday volume distribution (normalized)
    INTRADAY_PATTERN = [
        1.5,   # 09:15 - Opening surge
        1.3,   # 09:20
        1.2,   # 09:25
        1.1,   # 09:30
        1.0,   # 09:35
        0.9,   # ...
        0.8,
        0.7,
        0.7,
        0.6,   # Mid-morning lull
        0.6,
        0.6,
        0.5,
        0.5,
        0.5,
        0.5,   # Lunch time
        0.5,
        0.5,
        0.6,
        0.6,
        0.7,
        0.7,
        0.8,
        0.9,
        1.0,
        1.1,
        1.2,
        1.3,
        1.4,
        1.5,   # 15:25 - Closing surge
        1.8,   # 15:30
    ]
    
    def __init__(self, params: ScenarioParams):
        self.params = params
        self.candle_index = 0
        
    def next(self, price_change_pct: float) -> int:
        """Get next volume based on time and price move."""
        # Base volume with intraday pattern
        pattern_idx = self.candle_index % len(self.INTRADAY_PATTERN)
        pattern_mult = self.INTRADAY_PATTERN[pattern_idx]
        
        base = self.params.volume_base * pattern_mult
        
        # Higher volume on larger moves
        move_mult = 1.0 + abs(price_change_pct) * 5
        
        # Random variation
        random_mult = np.random.lognormal(0, self.params.volume_volatility)
        
        volume = int(base * move_mult * random_mult)
        
        self.candle_index += 1
        return volume


# =============================================================================
# OPTIONS CHAIN SIMULATOR
# =============================================================================

class OptionsChainSimulator:
    """Generate realistic options chain."""
    
    def __init__(self, symbol: str, expiry_days: int = 7):
        self.config = INSTRUMENTS[symbol]
        self.expiry_days = expiry_days
        self.base_oi = 1000000
        
    def black_scholes_price(
        self, 
        S: float, 
        K: float, 
        T: float, 
        r: float, 
        sigma: float, 
        option_type: str
    ) -> float:
        """Calculate Black-Scholes option price."""
        if T <= 0:
            if option_type == 'CE':
                return max(0, S - K)
            else:
                return max(0, K - S)
        
        d1 = (math.log(S / K) + (r + sigma**2 / 2) * T) / (sigma * math.sqrt(T))
        d2 = d1 - sigma * math.sqrt(T)
        
        from scipy.stats import norm
        
        if option_type == 'CE':
            price = S * norm.cdf(d1) - K * math.exp(-r * T) * norm.cdf(d2)
        else:
            price = K * math.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)
        
        return max(0.05, price)
    
    def calculate_greeks(
        self,
        S: float,
        K: float,
        T: float,
        r: float,
        sigma: float,
        option_type: str
    ) -> Dict[str, float]:
        """Calculate option Greeks."""
        from scipy.stats import norm
        
        if T <= 0:
            return {'delta': 0, 'gamma': 0, 'theta': 0, 'vega': 0}
        
        d1 = (math.log(S / K) + (r + sigma**2 / 2) * T) / (sigma * math.sqrt(T))
        d2 = d1 - sigma * math.sqrt(T)
        
        # Delta
        if option_type == 'CE':
            delta = norm.cdf(d1)
        else:
            delta = norm.cdf(d1) - 1
        
        # Gamma
        gamma = norm.pdf(d1) / (S * sigma * math.sqrt(T))
        
        # Theta (per day)
        theta = -(S * norm.pdf(d1) * sigma) / (2 * math.sqrt(T))
        if option_type == 'CE':
            theta -= r * K * math.exp(-r * T) * norm.cdf(d2)
        else:
            theta += r * K * math.exp(-r * T) * norm.cdf(-d2)
        theta /= 365
        
        # Vega (per 1% move in vol)
        vega = S * math.sqrt(T) * norm.pdf(d1) / 100
        
        return {
            'delta': round(delta, 4),
            'gamma': round(gamma, 6),
            'theta': round(theta, 2),
            'vega': round(vega, 2)
        }
    
    def generate_chain(
        self,
        spot_price: float,
        vix: float,
        timestamp: str,
        num_strikes: int = 15
    ) -> List[OptionData]:
        """Generate complete options chain."""
        options = []
        
        # ATM strike
        strike_interval = self.config['strike_interval']
        atm_strike = round(spot_price / strike_interval) * strike_interval
        
        # Generate strikes around ATM
        strikes = [
            atm_strike + i * strike_interval
            for i in range(-num_strikes // 2, num_strikes // 2 + 1)
        ]
        
        # Time to expiry
        T = self.expiry_days / 365
        r = 0.07  # Risk-free rate
        
        # Base IV from VIX
        base_iv = vix / 100
        
        try:
            from scipy.stats import norm
        except ImportError:
            logger.warning("scipy not available, using simplified pricing")
            return options
        
        for strike in strikes:
            for opt_type in ['CE', 'PE']:
                # IV smile - higher IV for OTM options
                moneyness = abs(spot_price - strike) / spot_price
                iv = base_iv * (1 + moneyness * 0.5)
                
                # Price
                price = self.black_scholes_price(spot_price, strike, T, r, iv, opt_type)
                
                # Greeks
                greeks = self.calculate_greeks(spot_price, strike, T, r, iv, opt_type)
                
                # Bid-ask spread (wider for OTM)
                spread_pct = 0.02 * (1 + moneyness)
                bid = price * (1 - spread_pct)
                ask = price * (1 + spread_pct)
                
                # OI - higher at ATM
                oi_mult = 1 / (1 + moneyness * 2)
                oi = int(self.base_oi * oi_mult * np.random.lognormal(0, 0.3))
                
                # Volume
                volume = int(oi * 0.1 * np.random.lognormal(0, 0.5))
                
                # Create option token (simplified)
                opt_token = self.config['token'] + int(strike) * 10 + (1 if opt_type == 'CE' else 2)
                
                option = OptionData(
                    instrument_token=opt_token,
                    timestamp=timestamp,
                    underlying_price=spot_price,
                    strike=strike,
                    expiry=(datetime.now() + timedelta(days=self.expiry_days)).strftime('%Y-%m-%d'),
                    option_type=opt_type,
                    last_price=round(price, 2),
                    bid_price=round(bid, 2),
                    ask_price=round(ask, 2),
                    iv=round(iv * 100, 2),
                    delta=greeks['delta'],
                    gamma=greeks['gamma'],
                    theta=greeks['theta'],
                    vega=greeks['vega'],
                    oi=oi,
                    volume=volume
                )
                
                options.append(option)
        
        return options


# =============================================================================
# MARKET SIMULATOR
# =============================================================================

class MarketSimulator:
    """Main market data simulator."""
    
    def __init__(
        self,
        symbol: str,
        scenario: Scenario,
        redis_client: Optional[redis.Redis] = None
    ):
        self.symbol = symbol
        self.scenario = scenario
        self.params = SCENARIOS[scenario]
        self.config = INSTRUMENTS[symbol]
        self.redis = redis_client
        
        # Initialize models
        self.price_model = GBMWithJumps(self.params)
        self.vix_sim = VIXSimulator(self.params)
        self.volume_sim = VolumeSimulator(self.params)
        self.options_sim = OptionsChainSimulator(symbol)
        
        # State
        self.current_price = self.config['base_price']
        self.prev_price = self.current_price
        self.session_open = self.current_price
        self.session_high = self.current_price
        self.session_low = self.current_price
        self.current_vix = self.params.vix_base
        
        # Stats
        self.ticks_generated = 0
        
    def generate_tick(self) -> TickData:
        """Generate next tick."""
        # Update price
        self.prev_price = self.current_price
        self.current_price = self.price_model.step(self.current_price)
        
        # Round to tick size
        tick_size = self.config['tick_size']
        self.current_price = round(self.current_price / tick_size) * tick_size
        
        # Update session stats
        self.session_high = max(self.session_high, self.current_price)
        self.session_low = min(self.session_low, self.current_price)
        
        # Calculate changes
        price_return = (self.current_price - self.prev_price) / self.prev_price
        change = self.current_price - self.session_open
        change_pct = (change / self.session_open) * 100
        
        # Update VIX
        self.current_vix = self.vix_sim.update(price_return)
        
        # Generate volume
        volume = self.volume_sim.next(price_return * 100)
        
        # Bid-ask spread
        spread_bps = self.params.spread_base_bps + np.random.normal(0, self.params.spread_volatility_bps)
        spread = self.current_price * spread_bps / 10000
        
        bid_price = self.current_price - spread / 2
        ask_price = self.current_price + spread / 2
        
        # Timestamp
        timestamp = datetime.now().isoformat()
        
        tick = TickData(
            instrument_token=self.config['token'],
            timestamp=timestamp,
            last_price=round(self.current_price, 2),
            open=round(self.session_open, 2),
            high=round(self.session_high, 2),
            low=round(self.session_low, 2),
            close=round(self.current_price, 2),
            volume=volume,
            change=round(change, 2),
            change_percent=round(change_pct, 2),
            bid_price=round(bid_price, 2),
            bid_quantity=int(np.random.lognormal(8, 1)),
            ask_price=round(ask_price, 2),
            ask_quantity=int(np.random.lognormal(8, 1)),
            oi=int(np.random.lognormal(14, 0.5))
        )
        
        self.ticks_generated += 1
        return tick
    
    def generate_options_chain(self) -> List[OptionData]:
        """Generate current options chain."""
        timestamp = datetime.now().isoformat()
        return self.options_sim.generate_chain(
            self.current_price,
            self.current_vix,
            timestamp
        )
    
    def publish_tick(self, tick: TickData):
        """Publish tick to Redis."""
        if self.redis:
            self.redis.xadd(
                'mft:ticks',
                tick.to_redis_format(),
                maxlen=100000
            )
            
            # Update current price
            self.redis.hset(
                f'mft:price:{tick.instrument_token}',
                mapping=tick.to_redis_format()
            )
    
    def publish_options(self, options: List[OptionData]):
        """Publish options to Redis."""
        if self.redis:
            for opt in options:
                self.redis.xadd(
                    'mft:options',
                    opt.to_redis_format(),
                    maxlen=100000
                )
    
    def reset_session(self):
        """Reset for new session."""
        self.session_open = self.current_price
        self.session_high = self.current_price
        self.session_low = self.current_price
        self.volume_sim.candle_index = 0


# =============================================================================
# CLI
# =============================================================================

def load_config() -> Dict:
    """Load Redis configuration."""
    config = {
        'redis': {
            'host': 'localhost',
            'port': 6379,
            'password': ''
        }
    }
    
    creds_path = os.path.join(PROJECT_ROOT, 'config', 'credentials.yaml')
    if os.path.exists(creds_path):
        try:
            with open(creds_path) as f:
                creds = yaml.safe_load(f)
                redis_creds = creds.get('databases', {}).get('redis', {})
                if redis_creds:
                    config['redis']['host'] = redis_creds.get('host', 'localhost')
                    if config['redis']['host'] == 'redis-master':
                        config['redis']['host'] = 'localhost'
                    config['redis']['port'] = redis_creds.get('port', 6379)
        except Exception as e:
            logger.warning(f"Could not load config: {e}")
    
    return config


def parse_args():
    parser = argparse.ArgumentParser(
        description='MFT Market Data Simulator',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  Normal market for 60 minutes:
    python simulate.py --symbol NIFTY --scenario normal --duration 60

  Volatile market at 10x speed:
    python simulate.py --symbol BANKNIFTY --scenario volatile --speed 10

  Market crash simulation:
    python simulate.py --scenario crash --duration 30

  Save to file:
    python simulate.py --scenario normal --output data/sim.csv

Scenarios:
  normal       - Regular market conditions (VIX ~14)
  volatile     - High volatility (VIX ~22)
  trending_up  - Strong bullish trend
  trending_down- Bearish trend
  range_bound  - Sideways market
  crash        - Market crash scenario (VIX ~35)
  spike        - Sharp upward move
  expiry_day   - Expiry day volatility
        """
    )
    
    parser.add_argument('--symbol', type=str, default='NIFTY',
                        choices=['NIFTY', 'BANKNIFTY', 'FINNIFTY'])
    parser.add_argument('--scenario', type=str, default='normal',
                        choices=[s.value for s in Scenario])
    parser.add_argument('--duration', type=int, default=60,
                        help='Duration in minutes (default: 60)')
    parser.add_argument('--speed', type=float, default=1.0,
                        help='Speed multiplier (1=realtime, 0=max)')
    parser.add_argument('--interval', type=int, default=5,
                        help='Candle interval in seconds (default: 5)')
    parser.add_argument('--output', type=str,
                        help='Output CSV file path')
    parser.add_argument('--no-redis', action='store_true',
                        help='Do not publish to Redis')
    parser.add_argument('--include-options', action='store_true',
                        help='Generate options chain')
    parser.add_argument('-v', '--verbose', action='store_true')
    
    return parser.parse_args()


def main():
    args = parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    # Load config
    config = load_config()
    
    # Connect to Redis
    redis_client = None
    if not args.no_redis:
        try:
            redis_client = redis.Redis(
                host=config['redis']['host'],
                port=config['redis']['port'],
                decode_responses=True
            )
            redis_client.ping()
            logger.info(f"Connected to Redis at {config['redis']['host']}")
        except Exception as e:
            logger.warning(f"Redis not available: {e}")
            redis_client = None
    
    # Create simulator
    scenario = Scenario(args.scenario)
    simulator = MarketSimulator(args.symbol, scenario, redis_client)
    
    logger.info("=" * 60)
    logger.info("MFT Market Simulator")
    logger.info("=" * 60)
    logger.info(f"Symbol: {args.symbol}")
    logger.info(f"Scenario: {scenario.value}")
    logger.info(f"Duration: {args.duration} minutes")
    logger.info(f"Speed: {'MAX' if args.speed == 0 else f'{args.speed}x'}")
    logger.info(f"Start Price: {simulator.current_price}")
    logger.info("=" * 60)
    
    # Calculate total ticks
    ticks_per_minute = 60 / args.interval
    total_ticks = int(args.duration * ticks_per_minute)
    
    # Output file
    output_file = None
    if args.output:
        output_file = open(args.output, 'w')
        output_file.write('timestamp,instrument_token,open,high,low,close,volume,change,change_percent\n')
    
    # Run simulation
    start_time = time.time()
    
    try:
        for i in range(total_ticks):
            # Generate tick
            tick = simulator.generate_tick()
            
            # Publish to Redis
            simulator.publish_tick(tick)
            
            # Generate options chain periodically
            if args.include_options and i % 12 == 0:  # Every minute
                options = simulator.generate_options_chain()
                simulator.publish_options(options)
            
            # Write to file
            if output_file:
                output_file.write(
                    f"{tick.timestamp},{tick.instrument_token},{tick.open},"
                    f"{tick.high},{tick.low},{tick.close},{tick.volume},"
                    f"{tick.change},{tick.change_percent}\n"
                )
            
            # Progress
            if i % 100 == 0:
                elapsed = time.time() - start_time
                progress = (i / total_ticks) * 100
                logger.info(
                    f"Progress: {progress:.1f}% | Price: {tick.last_price:.2f} | "
                    f"Change: {tick.change_percent:+.2f}% | VIX: {simulator.current_vix:.1f}"
                )
            
            # Speed control
            if args.speed > 0:
                time.sleep(args.interval / args.speed)
                
    except KeyboardInterrupt:
        logger.info("\nSimulation interrupted")
    finally:
        if output_file:
            output_file.close()
    
    # Final stats
    elapsed = time.time() - start_time
    logger.info("\n" + "=" * 60)
    logger.info("SIMULATION COMPLETE")
    logger.info("=" * 60)
    logger.info(f"Ticks Generated: {simulator.ticks_generated}")
    logger.info(f"Final Price: {simulator.current_price:.2f}")
    logger.info(f"Session High: {simulator.session_high:.2f}")
    logger.info(f"Session Low: {simulator.session_low:.2f}")
    logger.info(f"Net Change: {simulator.current_price - simulator.session_open:+.2f}")
    logger.info(f"Elapsed Time: {elapsed:.1f}s")
    logger.info("=" * 60)


if __name__ == '__main__':
    main()

