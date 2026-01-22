#!/usr/bin/env python3
"""
MFT Trading System - Live Market Data Collector

Collects live market data during market hours and stores in TimescaleDB.
Designed to run as a scheduled job (Windows Task Scheduler or cron).

Usage:
    python data_collector.py                    # Run once
    python data_collector.py --continuous       # Run continuously during market hours
    python data_collector.py --instruments NIFTY,BANKNIFTY  # Specific instruments
    python data_collector.py --dry-run          # Test without saving
"""

import os
import sys
import json
import time
import signal
import logging
import argparse
import asyncio
from datetime import datetime, timedelta, time as dtime
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict
from contextlib import contextmanager

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

import yaml
import psycopg2
from psycopg2.extras import execute_values
import redis

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(f'logs/data_collector_{datetime.now().strftime("%Y%m%d")}.log')
    ]
)
logger = logging.getLogger('DataCollector')


# =============================================================================
# Configuration
# =============================================================================

@dataclass
class MarketHours:
    """Indian market trading hours."""
    pre_market_start: dtime = dtime(9, 0)
    market_open: dtime = dtime(9, 15)
    market_close: dtime = dtime(15, 30)
    post_market_end: dtime = dtime(16, 0)
    
    @classmethod
    def is_market_open(cls) -> bool:
        """Check if market is currently open."""
        now = datetime.now().time()
        # Market is open Mon-Fri, 9:15 AM - 3:30 PM IST
        if datetime.now().weekday() >= 5:  # Saturday or Sunday
            return False
        return cls.market_open <= now <= cls.market_close
    
    @classmethod
    def is_trading_day(cls) -> bool:
        """Check if today is a trading day (excludes holidays)."""
        # Basic check - weekday only
        # TODO: Add holiday calendar integration
        return datetime.now().weekday() < 5
    
    @classmethod
    def time_to_market_open(cls) -> Optional[timedelta]:
        """Get time until market opens."""
        now = datetime.now()
        if now.weekday() >= 5:
            # Weekend - calculate time to Monday
            days_until_monday = 7 - now.weekday()
            market_open_dt = datetime.combine(
                now.date() + timedelta(days=days_until_monday),
                cls.market_open
            )
        else:
            market_open_dt = datetime.combine(now.date(), cls.market_open)
            if now.time() > cls.market_close:
                # After market close, next day
                market_open_dt += timedelta(days=1)
        
        return market_open_dt - now if market_open_dt > now else None


@dataclass
class TickData:
    """Market tick data structure."""
    instrument_token: int
    tradingsymbol: str
    timestamp: datetime
    last_price: float
    last_quantity: int
    volume: int
    buy_quantity: int
    sell_quantity: int
    open: float
    high: float
    low: float
    close: float
    change: float
    oi: int = 0
    oi_day_high: int = 0
    oi_day_low: int = 0


@dataclass
class OHLCData:
    """OHLC candle data structure."""
    instrument_token: int
    tradingsymbol: str
    timestamp: datetime
    interval: str  # '1min', '5min', '15min', '1hour', '1day'
    open: float
    high: float
    low: float
    close: float
    volume: int
    oi: int = 0


# =============================================================================
# Database Handler
# =============================================================================

class TimescaleDBHandler:
    """Handle TimescaleDB connections and data storage."""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.conn = None
        self._connect()
    
    def _connect(self):
        """Establish database connection."""
        try:
            self.conn = psycopg2.connect(
                host=self.config.get('host', 'localhost'),
                port=self.config.get('port', 5434),
                database=self.config.get('database', 'mft_timeseries'),
                user=self.config.get('username', 'mft_admin'),
                password=self.config.get('password', ''),
                connect_timeout=10
            )
            self.conn.autocommit = False
            logger.info(f"Connected to TimescaleDB at {self.config.get('host')}:{self.config.get('port')}")
        except Exception as e:
            logger.error(f"Failed to connect to TimescaleDB: {e}")
            raise
    
    def ensure_tables(self):
        """Ensure required tables exist."""
        with self.conn.cursor() as cur:
            # Ticks table (hypertable)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS market_ticks (
                    time TIMESTAMPTZ NOT NULL,
                    instrument_token INTEGER NOT NULL,
                    tradingsymbol VARCHAR(50) NOT NULL,
                    last_price DOUBLE PRECISION,
                    last_quantity INTEGER,
                    volume BIGINT,
                    buy_quantity BIGINT,
                    sell_quantity BIGINT,
                    open DOUBLE PRECISION,
                    high DOUBLE PRECISION,
                    low DOUBLE PRECISION,
                    close DOUBLE PRECISION,
                    change DOUBLE PRECISION,
                    oi BIGINT DEFAULT 0,
                    oi_day_high BIGINT DEFAULT 0,
                    oi_day_low BIGINT DEFAULT 0
                );
            """)
            
            # Check if hypertable exists
            cur.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM timescaledb_information.hypertables 
                    WHERE hypertable_name = 'market_ticks'
                );
            """)
            if not cur.fetchone()[0]:
                cur.execute("""
                    SELECT create_hypertable('market_ticks', 'time', 
                        chunk_time_interval => INTERVAL '1 day',
                        if_not_exists => TRUE
                    );
                """)
            
            # OHLC table (hypertable)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS market_ohlc (
                    time TIMESTAMPTZ NOT NULL,
                    instrument_token INTEGER NOT NULL,
                    tradingsymbol VARCHAR(50) NOT NULL,
                    interval VARCHAR(10) NOT NULL,
                    open DOUBLE PRECISION,
                    high DOUBLE PRECISION,
                    low DOUBLE PRECISION,
                    close DOUBLE PRECISION,
                    volume BIGINT,
                    oi BIGINT DEFAULT 0,
                    UNIQUE (time, instrument_token, interval)
                );
            """)
            
            cur.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM timescaledb_information.hypertables 
                    WHERE hypertable_name = 'market_ohlc'
                );
            """)
            if not cur.fetchone()[0]:
                cur.execute("""
                    SELECT create_hypertable('market_ohlc', 'time',
                        chunk_time_interval => INTERVAL '7 days',
                        if_not_exists => TRUE
                    );
                """)
            
            # Create indexes
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_ticks_instrument_time 
                ON market_ticks (instrument_token, time DESC);
            """)
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_ohlc_instrument_interval_time 
                ON market_ohlc (instrument_token, interval, time DESC);
            """)
            
            self.conn.commit()
            logger.info("Database tables ensured")
    
    def insert_ticks(self, ticks: List[TickData]) -> int:
        """Insert tick data in batch."""
        if not ticks:
            return 0
        
        data = [
            (
                t.timestamp, t.instrument_token, t.tradingsymbol,
                t.last_price, t.last_quantity, t.volume,
                t.buy_quantity, t.sell_quantity,
                t.open, t.high, t.low, t.close, t.change,
                t.oi, t.oi_day_high, t.oi_day_low
            )
            for t in ticks
        ]
        
        with self.conn.cursor() as cur:
            execute_values(
                cur,
                """
                INSERT INTO market_ticks (
                    time, instrument_token, tradingsymbol,
                    last_price, last_quantity, volume,
                    buy_quantity, sell_quantity,
                    open, high, low, close, change,
                    oi, oi_day_high, oi_day_low
                ) VALUES %s
                ON CONFLICT DO NOTHING
                """,
                data
            )
            self.conn.commit()
            return len(ticks)
    
    def insert_ohlc(self, candles: List[OHLCData]) -> int:
        """Insert OHLC data in batch."""
        if not candles:
            return 0
        
        data = [
            (
                c.timestamp, c.instrument_token, c.tradingsymbol,
                c.interval, c.open, c.high, c.low, c.close,
                c.volume, c.oi
            )
            for c in candles
        ]
        
        with self.conn.cursor() as cur:
            execute_values(
                cur,
                """
                INSERT INTO market_ohlc (
                    time, instrument_token, tradingsymbol,
                    interval, open, high, low, close, volume, oi
                ) VALUES %s
                ON CONFLICT (time, instrument_token, interval) 
                DO UPDATE SET
                    high = GREATEST(market_ohlc.high, EXCLUDED.high),
                    low = LEAST(market_ohlc.low, EXCLUDED.low),
                    close = EXCLUDED.close,
                    volume = EXCLUDED.volume,
                    oi = EXCLUDED.oi
                """,
                data
            )
            self.conn.commit()
            return len(candles)
    
    def get_latest_tick(self, instrument_token: int) -> Optional[datetime]:
        """Get the latest tick timestamp for an instrument."""
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT MAX(time) FROM market_ticks 
                WHERE instrument_token = %s
            """, (instrument_token,))
            result = cur.fetchone()
            return result[0] if result and result[0] else None
    
    def close(self):
        """Close database connection."""
        if self.conn:
            self.conn.close()
            logger.info("Database connection closed")


# =============================================================================
# Redis Cache Handler
# =============================================================================

class RedisCacheHandler:
    """Handle Redis caching for real-time data."""
    
    def __init__(self, config: Dict[str, Any]):
        self.client = redis.Redis(
            host=config.get('host', 'localhost'),
            port=config.get('port', 6379),
            password=config.get('password'),
            decode_responses=True
        )
        self._test_connection()
    
    def _test_connection(self):
        """Test Redis connection."""
        try:
            self.client.ping()
            logger.info("Connected to Redis")
        except Exception as e:
            logger.warning(f"Redis not available: {e}")
    
    def cache_tick(self, tick: TickData):
        """Cache latest tick data."""
        key = f"tick:{tick.instrument_token}"
        self.client.hset(key, mapping={
            'tradingsymbol': tick.tradingsymbol,
            'last_price': tick.last_price,
            'volume': tick.volume,
            'change': tick.change,
            'timestamp': tick.timestamp.isoformat()
        })
        self.client.expire(key, 300)  # 5 minute TTL
    
    def publish_tick(self, tick: TickData):
        """Publish tick to Redis stream."""
        self.client.xadd(
            f"stream:ticks:{tick.instrument_token}",
            {
                'data': json.dumps({
                    'tradingsymbol': tick.tradingsymbol,
                    'last_price': tick.last_price,
                    'volume': tick.volume,
                    'timestamp': tick.timestamp.isoformat()
                })
            },
            maxlen=10000  # Keep last 10k ticks per instrument
        )
    
    def close(self):
        """Close Redis connection."""
        self.client.close()


# =============================================================================
# Market Data Collector
# =============================================================================

class MarketDataCollector:
    """
    Main data collector class.
    Collects live market data and stores in TimescaleDB.
    """
    
    # Default instruments to collect
    DEFAULT_INSTRUMENTS = {
        256265: 'NIFTY 50',
        260105: 'NIFTY BANK',
        257801: 'NIFTY FIN SERVICE',
        261889: 'NIFTY MIDCAP 50',
    }
    
    def __init__(
        self,
        credentials_path: str = 'config/credentials.yaml',
        instruments: Optional[List[str]] = None,
        dry_run: bool = False
    ):
        self.dry_run = dry_run
        self.running = False
        self.stats = {
            'ticks_collected': 0,
            'candles_created': 0,
            'errors': 0,
            'start_time': None
        }
        
        # Load configuration
        self.config = self._load_config(credentials_path)
        
        # Initialize handlers
        if not dry_run:
            self.db = TimescaleDBHandler(self.config['databases']['timescaledb'])
            self.db.ensure_tables()
            
            try:
                self.cache = RedisCacheHandler(self.config['databases']['redis'])
            except Exception:
                self.cache = None
                logger.warning("Redis cache not available, continuing without caching")
        else:
            self.db = None
            self.cache = None
            logger.info("DRY RUN MODE - No data will be saved")
        
        # Set up instruments
        self.instruments = self._resolve_instruments(instruments)
        
        # Tick buffer for batching
        self.tick_buffer: List[TickData] = []
        self.buffer_size = 100
        self.last_flush = datetime.now()
        self.flush_interval = timedelta(seconds=5)
        
        # OHLC aggregation
        self.ohlc_buffers: Dict[str, Dict[int, OHLCData]] = {
            '1min': {},
            '5min': {},
            '15min': {}
        }
    
    def _load_config(self, path: str) -> Dict[str, Any]:
        """Load configuration from YAML file."""
        config_path = Path(path)
        if not config_path.is_absolute():
            config_path = Path(__file__).parent.parent / path
        
        if not config_path.exists():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        
        with open(config_path, 'r') as f:
            config = yaml.safe_load(f)
        
        logger.info(f"Loaded configuration from {config_path}")
        return config
    
    def _resolve_instruments(self, instruments: Optional[List[str]]) -> Dict[int, str]:
        """Resolve instrument names to tokens."""
        if not instruments:
            return self.DEFAULT_INSTRUMENTS.copy()
        
        # TODO: Implement instrument lookup via Kite API
        # For now, use default mapping
        logger.info(f"Using instruments: {list(self.DEFAULT_INSTRUMENTS.values())}")
        return self.DEFAULT_INSTRUMENTS.copy()
    
    def _on_tick(self, tick_data: Dict[str, Any]):
        """Process incoming tick data."""
        try:
            tick = TickData(
                instrument_token=tick_data['instrument_token'],
                tradingsymbol=tick_data.get('tradingsymbol', 
                    self.instruments.get(tick_data['instrument_token'], 'UNKNOWN')),
                timestamp=tick_data.get('timestamp', datetime.now()),
                last_price=tick_data.get('last_price', 0),
                last_quantity=tick_data.get('last_quantity', 0),
                volume=tick_data.get('volume', 0),
                buy_quantity=tick_data.get('buy_quantity', 0),
                sell_quantity=tick_data.get('sell_quantity', 0),
                open=tick_data.get('ohlc', {}).get('open', 0),
                high=tick_data.get('ohlc', {}).get('high', 0),
                low=tick_data.get('ohlc', {}).get('low', 0),
                close=tick_data.get('ohlc', {}).get('close', 0),
                change=tick_data.get('change', 0),
                oi=tick_data.get('oi', 0),
                oi_day_high=tick_data.get('oi_day_high', 0),
                oi_day_low=tick_data.get('oi_day_low', 0)
            )
            
            # Add to buffer
            self.tick_buffer.append(tick)
            self.stats['ticks_collected'] += 1
            
            # Update OHLC aggregation
            self._update_ohlc(tick)
            
            # Cache in Redis
            if self.cache:
                self.cache.cache_tick(tick)
                self.cache.publish_tick(tick)
            
            # Flush buffer if needed
            if (len(self.tick_buffer) >= self.buffer_size or 
                datetime.now() - self.last_flush > self.flush_interval):
                self._flush_buffer()
            
        except Exception as e:
            logger.error(f"Error processing tick: {e}")
            self.stats['errors'] += 1
    
    def _update_ohlc(self, tick: TickData):
        """Update OHLC aggregation buffers."""
        for interval in self.ohlc_buffers:
            # Determine candle start time
            if interval == '1min':
                candle_time = tick.timestamp.replace(second=0, microsecond=0)
            elif interval == '5min':
                minute = (tick.timestamp.minute // 5) * 5
                candle_time = tick.timestamp.replace(minute=minute, second=0, microsecond=0)
            elif interval == '15min':
                minute = (tick.timestamp.minute // 15) * 15
                candle_time = tick.timestamp.replace(minute=minute, second=0, microsecond=0)
            else:
                continue
            
            key = (tick.instrument_token, candle_time)
            buffer = self.ohlc_buffers[interval]
            
            if key not in buffer:
                # New candle
                buffer[key] = OHLCData(
                    instrument_token=tick.instrument_token,
                    tradingsymbol=tick.tradingsymbol,
                    timestamp=candle_time,
                    interval=interval,
                    open=tick.last_price,
                    high=tick.last_price,
                    low=tick.last_price,
                    close=tick.last_price,
                    volume=tick.volume,
                    oi=tick.oi
                )
            else:
                # Update existing candle
                candle = buffer[key]
                candle.high = max(candle.high, tick.last_price)
                candle.low = min(candle.low, tick.last_price)
                candle.close = tick.last_price
                candle.volume = tick.volume
                candle.oi = tick.oi
    
    def _flush_buffer(self):
        """Flush tick buffer to database."""
        if not self.tick_buffer:
            return
        
        if self.dry_run:
            logger.info(f"[DRY RUN] Would save {len(self.tick_buffer)} ticks")
            self.tick_buffer.clear()
            return
        
        try:
            count = self.db.insert_ticks(self.tick_buffer)
            logger.debug(f"Flushed {count} ticks to database")
            self.tick_buffer.clear()
            self.last_flush = datetime.now()
        except Exception as e:
            logger.error(f"Error flushing tick buffer: {e}")
            self.stats['errors'] += 1
    
    def _flush_ohlc(self):
        """Flush OHLC buffers to database."""
        if self.dry_run:
            return
        
        for interval, buffer in self.ohlc_buffers.items():
            if buffer:
                candles = list(buffer.values())
                try:
                    count = self.db.insert_ohlc(candles)
                    self.stats['candles_created'] += count
                    logger.debug(f"Flushed {count} {interval} candles")
                except Exception as e:
                    logger.error(f"Error flushing {interval} OHLC: {e}")
                buffer.clear()
    
    def collect_snapshot(self):
        """Collect a single snapshot of market data (for scheduled runs)."""
        logger.info("Collecting market data snapshot...")
        self.stats['start_time'] = datetime.now()
        
        if not MarketHours.is_market_open():
            logger.warning("Market is closed. Skipping collection.")
            return self.stats
        
        try:
            # Simulate tick data collection (replace with actual Kite WebSocket)
            # In production, this would connect to Kite streaming API
            for token, symbol in self.instruments.items():
                # Simulated tick data
                tick_data = {
                    'instrument_token': token,
                    'tradingsymbol': symbol,
                    'timestamp': datetime.now(),
                    'last_price': 20000 + (token % 1000),  # Simulated price
                    'last_quantity': 100,
                    'volume': 1000000,
                    'buy_quantity': 500000,
                    'sell_quantity': 500000,
                    'ohlc': {
                        'open': 19900,
                        'high': 20100,
                        'low': 19850,
                        'close': 20000
                    },
                    'change': 0.5,
                    'oi': 0
                }
                self._on_tick(tick_data)
            
            # Flush remaining data
            self._flush_buffer()
            self._flush_ohlc()
            
        except Exception as e:
            logger.error(f"Error during snapshot collection: {e}")
            self.stats['errors'] += 1
        
        logger.info(f"Snapshot complete: {self.stats['ticks_collected']} ticks collected")
        return self.stats
    
    def run_continuous(self, duration_minutes: Optional[int] = None):
        """
        Run continuous data collection during market hours.
        
        Args:
            duration_minutes: Optional duration limit in minutes
        """
        self.running = True
        self.stats['start_time'] = datetime.now()
        
        # Set up signal handlers
        signal.signal(signal.SIGINT, self._handle_shutdown)
        signal.signal(signal.SIGTERM, self._handle_shutdown)
        
        logger.info("Starting continuous data collection...")
        
        end_time = None
        if duration_minutes:
            end_time = datetime.now() + timedelta(minutes=duration_minutes)
        
        try:
            while self.running:
                # Check market hours
                if not MarketHours.is_market_open():
                    wait_time = MarketHours.time_to_market_open()
                    if wait_time:
                        logger.info(f"Market closed. Waiting {wait_time} until market opens...")
                        time.sleep(min(wait_time.total_seconds(), 60))
                    continue
                
                # Check duration limit
                if end_time and datetime.now() >= end_time:
                    logger.info("Duration limit reached")
                    break
                
                # Collect data snapshot
                self.collect_snapshot()
                
                # Wait before next collection
                time.sleep(1)  # Collect every second
                
        except KeyboardInterrupt:
            logger.info("Received keyboard interrupt")
        finally:
            self._shutdown()
    
    def _handle_shutdown(self, signum, frame):
        """Handle shutdown signals."""
        logger.info(f"Received signal {signum}, shutting down...")
        self.running = False
    
    def _shutdown(self):
        """Clean shutdown."""
        logger.info("Shutting down data collector...")
        
        # Flush remaining data
        self._flush_buffer()
        self._flush_ohlc()
        
        # Close connections
        if self.db:
            self.db.close()
        if self.cache:
            self.cache.close()
        
        # Print final stats
        duration = datetime.now() - self.stats['start_time'] if self.stats['start_time'] else timedelta(0)
        logger.info(f"""
============================================================
  Data Collection Summary
============================================================
  Duration: {duration}
  Ticks Collected: {self.stats['ticks_collected']}
  Candles Created: {self.stats['candles_created']}
  Errors: {self.stats['errors']}
============================================================
        """)


# =============================================================================
# CLI Entry Point
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='MFT Trading System - Live Market Data Collector',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s                          # Run single snapshot
  %(prog)s --continuous             # Run continuously during market hours
  %(prog)s --continuous --duration 60   # Run for 60 minutes
  %(prog)s --dry-run                # Test without saving data
  %(prog)s --instruments NIFTY,BANKNIFTY  # Specific instruments
        """
    )
    
    parser.add_argument(
        '--continuous', '-c',
        action='store_true',
        help='Run continuously during market hours'
    )
    parser.add_argument(
        '--duration', '-d',
        type=int,
        help='Duration in minutes (for continuous mode)'
    )
    parser.add_argument(
        '--instruments', '-i',
        type=str,
        help='Comma-separated list of instruments to collect'
    )
    parser.add_argument(
        '--config',
        type=str,
        default='config/credentials.yaml',
        help='Path to credentials config file'
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Test mode - no data saved'
    )
    parser.add_argument(
        '--force',
        action='store_true',
        help='Force run even if market is closed'
    )
    
    args = parser.parse_args()
    
    # Ensure logs directory exists
    Path('logs').mkdir(exist_ok=True)
    
    # Parse instruments
    instruments = None
    if args.instruments:
        instruments = [i.strip() for i in args.instruments.split(',')]
    
    # Create collector
    collector = MarketDataCollector(
        credentials_path=args.config,
        instruments=instruments,
        dry_run=args.dry_run
    )
    
    # Run collection
    if args.continuous:
        collector.run_continuous(duration_minutes=args.duration)
    else:
        if not MarketHours.is_market_open() and not args.force:
            logger.warning("Market is closed. Use --force to run anyway or --continuous to wait.")
            sys.exit(1)
        collector.collect_snapshot()


if __name__ == '__main__':
    main()

