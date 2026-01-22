#!/usr/bin/env python3
"""
MFT Trading System - Data Replay System
=========================================

Replays historical data from TimescaleDB to Redis Streams for testing.
Publishes data in the same format as live market data.

Features:
- Speed control (1x, 10x, 100x, max)
- Date range selection
- Pause/resume/seek
- Progress tracking
- Multiple data sources (timescaledb, csv, parquet)

Usage:
    python replay.py --start 2025-01-01 --end 2025-01-31
    python replay.py --start 2025-01-01 --speed 10
    python replay.py --date 2025-01-15 --symbol NIFTY
    python replay.py --csv data/historical.csv --speed max
"""

import os
import sys
import json
import time
import signal
import argparse
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Generator, Any
from dataclasses import dataclass, asdict
from enum import Enum
import threading

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

try:
    import psycopg2
    import pandas as pd
    import yaml
except ImportError as e:
    print(f"ERROR: Missing dependency - {e}")
    print("Run: pip install psycopg2-binary pandas pyyaml redis")
    sys.exit(1)

try:
    import redis
except ImportError:
    print("ERROR: redis not installed. Run: pip install redis")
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


# Instrument mappings
INSTRUMENTS = {
    'NIFTY': {'token': 256265, 'exchange': 'NSE', 'tradingsymbol': 'NIFTY 50'},
    'BANKNIFTY': {'token': 260105, 'exchange': 'NSE', 'tradingsymbol': 'NIFTY BANK'},
    'VIX': {'token': 264969, 'exchange': 'NSE', 'tradingsymbol': 'INDIA VIX'},
    'FINNIFTY': {'token': 257801, 'exchange': 'NSE', 'tradingsymbol': 'NIFTY FIN SERVICE'},
}


class ReplayState(str, Enum):
    """Replay state enum."""
    STOPPED = "STOPPED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    SEEKING = "SEEKING"
    COMPLETED = "COMPLETED"


@dataclass
class ReplayConfig:
    """Replay configuration."""
    # Data source
    source: str = "timescaledb"  # timescaledb, csv, parquet
    
    # Date range
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    
    # Speed control
    speed: float = 1.0  # 1x = real-time, 10x = 10x faster, 0 = max speed
    
    # Symbols
    symbols: List[str] = None
    
    # Data interval
    interval: str = "5minute"
    
    # Redis streams
    tick_stream: str = "mft:ticks"
    depth_stream: str = "mft:depth"
    
    # File paths (for csv/parquet source)
    data_file: str = ""
    
    def __post_init__(self):
        if self.symbols is None:
            self.symbols = ['NIFTY', 'BANKNIFTY']


@dataclass
class TickData:
    """Tick data structure matching live format."""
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
    
    # Additional fields for compatibility
    average_price: float = 0.0
    buy_quantity: int = 0
    sell_quantity: int = 0
    oi: int = 0
    oi_day_high: int = 0
    oi_day_low: int = 0
    
    def to_dict(self) -> Dict:
        return asdict(self)
    
    def to_redis_format(self) -> Dict:
        """Format for Redis stream."""
        return {
            'instrument_token': str(self.instrument_token),
            'timestamp': self.timestamp,
            'last_price': str(self.last_price),
            'open': str(self.open),
            'high': str(self.high),
            'low': str(self.low),
            'close': str(self.close),
            'volume': str(self.volume),
            'change': str(self.change),
            'change_percent': str(self.change_percent),
            'average_price': str(self.average_price),
            'buy_quantity': str(self.buy_quantity),
            'sell_quantity': str(self.sell_quantity),
            'oi': str(self.oi)
        }


# =============================================================================
# DATA LOADERS
# =============================================================================

class DataLoader:
    """Base class for data loaders."""
    
    def load(self, config: ReplayConfig) -> Generator[TickData, None, None]:
        """Load and yield tick data."""
        raise NotImplementedError


class TimescaleDBLoader(DataLoader):
    """Load data from TimescaleDB."""
    
    def __init__(self, db_config: Dict):
        self.db_config = db_config
        self.conn = None
    
    def connect(self):
        """Connect to database."""
        if self.conn is None or self.conn.closed:
            self.conn = psycopg2.connect(**self.db_config)
        return self.conn
    
    def disconnect(self):
        """Close connection."""
        if self.conn and not self.conn.closed:
            self.conn.close()
    
    def load(self, config: ReplayConfig) -> Generator[TickData, None, None]:
        """Load tick data from TimescaleDB."""
        conn = self.connect()
        cursor = conn.cursor()
        
        # Build token list
        tokens = [INSTRUMENTS[s]['token'] for s in config.symbols if s in INSTRUMENTS]
        
        if not tokens:
            logger.error("No valid symbols specified")
            return
        
        # Query data
        query = """
            SELECT 
                timestamp, instrument_token, symbol,
                open, high, low, close, volume
            FROM spot_ohlcv
            WHERE instrument_token = ANY(%s)
              AND timestamp >= %s
              AND timestamp <= %s
            ORDER BY timestamp, instrument_token
        """
        
        try:
            cursor.execute(query, (tokens, config.start_date, config.end_date))
            
            prev_close = {}
            
            for row in cursor:
                timestamp, token, symbol, open_p, high, low, close, volume = row
                
                # Calculate change from previous close
                change = 0.0
                change_pct = 0.0
                if token in prev_close and prev_close[token] > 0:
                    change = close - prev_close[token]
                    change_pct = (change / prev_close[token]) * 100
                prev_close[token] = close
                
                tick = TickData(
                    instrument_token=token,
                    timestamp=timestamp.isoformat(),
                    last_price=close,
                    open=open_p,
                    high=high,
                    low=low,
                    close=close,
                    volume=volume,
                    change=round(change, 2),
                    change_percent=round(change_pct, 2),
                    average_price=(open_p + high + low + close) / 4
                )
                
                yield tick
                
        except Exception as e:
            logger.error(f"Database error: {e}")
        finally:
            cursor.close()
    
    def get_date_range(self, symbols: List[str]) -> tuple:
        """Get available date range from database."""
        conn = self.connect()
        cursor = conn.cursor()
        
        tokens = [INSTRUMENTS[s]['token'] for s in symbols if s in INSTRUMENTS]
        
        cursor.execute("""
            SELECT MIN(timestamp), MAX(timestamp)
            FROM spot_ohlcv
            WHERE instrument_token = ANY(%s)
        """, (tokens,))
        
        row = cursor.fetchone()
        cursor.close()
        
        return row if row else (None, None)
    
    def count_records(self, config: ReplayConfig) -> int:
        """Count total records to replay."""
        conn = self.connect()
        cursor = conn.cursor()
        
        tokens = [INSTRUMENTS[s]['token'] for s in config.symbols if s in INSTRUMENTS]
        
        cursor.execute("""
            SELECT COUNT(*)
            FROM spot_ohlcv
            WHERE instrument_token = ANY(%s)
              AND timestamp >= %s
              AND timestamp <= %s
        """, (tokens, config.start_date, config.end_date))
        
        count = cursor.fetchone()[0]
        cursor.close()
        
        return count


class CSVLoader(DataLoader):
    """Load data from CSV file."""
    
    def load(self, config: ReplayConfig) -> Generator[TickData, None, None]:
        """Load tick data from CSV."""
        if not os.path.exists(config.data_file):
            logger.error(f"CSV file not found: {config.data_file}")
            return
        
        df = pd.read_csv(config.data_file, parse_dates=['timestamp'])
        df.sort_values('timestamp', inplace=True)
        
        # Filter by date range
        if config.start_date:
            df = df[df['timestamp'] >= config.start_date]
        if config.end_date:
            df = df[df['timestamp'] <= config.end_date]
        
        prev_close = {}
        
        for _, row in df.iterrows():
            token = int(row.get('instrument_token', 256265))
            close = float(row['close'])
            
            change = 0.0
            change_pct = 0.0
            if token in prev_close and prev_close[token] > 0:
                change = close - prev_close[token]
                change_pct = (change / prev_close[token]) * 100
            prev_close[token] = close
            
            tick = TickData(
                instrument_token=token,
                timestamp=row['timestamp'].isoformat(),
                last_price=close,
                open=float(row['open']),
                high=float(row['high']),
                low=float(row['low']),
                close=close,
                volume=int(row.get('volume', 0)),
                change=round(change, 2),
                change_percent=round(change_pct, 2)
            )
            
            yield tick


class ParquetLoader(DataLoader):
    """Load data from Parquet file."""
    
    def load(self, config: ReplayConfig) -> Generator[TickData, None, None]:
        """Load tick data from Parquet."""
        if not os.path.exists(config.data_file):
            logger.error(f"Parquet file not found: {config.data_file}")
            return
        
        df = pd.read_parquet(config.data_file)
        df.sort_values('timestamp', inplace=True)
        
        # Similar to CSV loader
        prev_close = {}
        
        for _, row in df.iterrows():
            token = int(row.get('instrument_token', 256265))
            close = float(row['close'])
            
            change = 0.0
            change_pct = 0.0
            if token in prev_close and prev_close[token] > 0:
                change = close - prev_close[token]
                change_pct = (change / prev_close[token]) * 100
            prev_close[token] = close
            
            tick = TickData(
                instrument_token=token,
                timestamp=pd.Timestamp(row['timestamp']).isoformat(),
                last_price=close,
                open=float(row['open']),
                high=float(row['high']),
                low=float(row['low']),
                close=close,
                volume=int(row.get('volume', 0)),
                change=round(change, 2),
                change_percent=round(change_pct, 2)
            )
            
            yield tick


# =============================================================================
# REPLAY ENGINE
# =============================================================================

class ReplayEngine:
    """
    Data replay engine.
    
    Publishes historical data to Redis streams at controlled speed.
    Supports pause/resume/seek operations.
    """
    
    def __init__(self, config: ReplayConfig, redis_client: redis.Redis):
        self.config = config
        self.redis = redis_client
        
        # State
        self.state = ReplayState.STOPPED
        self.current_timestamp: Optional[datetime] = None
        self.progress = 0.0
        self.ticks_published = 0
        self.total_ticks = 0
        
        # Control
        self._pause_event = threading.Event()
        self._pause_event.set()  # Not paused initially
        self._stop_flag = False
        self._seek_target: Optional[datetime] = None
        
        # Loader
        self.loader: Optional[DataLoader] = None
        self._data_iterator: Optional[Generator] = None
        
        # Stats
        self.start_time: Optional[datetime] = None
        self.replay_start_time: Optional[datetime] = None
        
    def setup(self, db_config: Dict = None):
        """Setup the replay engine."""
        # Create appropriate loader
        if self.config.source == 'timescaledb':
            self.loader = TimescaleDBLoader(db_config or {})
            
            # Get record count
            self.total_ticks = self.loader.count_records(self.config)
            logger.info(f"Total ticks to replay: {self.total_ticks:,}")
            
        elif self.config.source == 'csv':
            self.loader = CSVLoader()
        elif self.config.source == 'parquet':
            self.loader = ParquetLoader()
        else:
            raise ValueError(f"Unknown data source: {self.config.source}")
        
        # Setup Redis
        self.redis.ping()
        logger.info("Redis connection verified")
        
        # Publish replay metadata
        self._publish_metadata()
    
    def _publish_metadata(self):
        """Publish replay metadata to Redis."""
        metadata = {
            'status': 'replay',
            'source': self.config.source,
            'start_date': self.config.start_date.isoformat() if self.config.start_date else '',
            'end_date': self.config.end_date.isoformat() if self.config.end_date else '',
            'speed': str(self.config.speed),
            'symbols': ','.join(self.config.symbols),
            'total_ticks': str(self.total_ticks)
        }
        
        self.redis.hset('mft:replay:metadata', mapping=metadata)
        self.redis.set('mft:replay:status', self.state.value)
    
    def start(self):
        """Start replay."""
        if self.state == ReplayState.RUNNING:
            logger.warning("Replay already running")
            return
        
        self.state = ReplayState.RUNNING
        self._stop_flag = False
        self._pause_event.set()
        
        self.start_time = datetime.now()
        self.ticks_published = 0
        
        # Get data iterator
        self._data_iterator = self.loader.load(self.config)
        
        # Run replay
        self._run_replay()
    
    def pause(self):
        """Pause replay."""
        if self.state != ReplayState.RUNNING:
            return
        
        self.state = ReplayState.PAUSED
        self._pause_event.clear()
        self.redis.set('mft:replay:status', self.state.value)
        logger.info("Replay paused")
    
    def resume(self):
        """Resume replay."""
        if self.state != ReplayState.PAUSED:
            return
        
        self.state = ReplayState.RUNNING
        self._pause_event.set()
        self.redis.set('mft:replay:status', self.state.value)
        logger.info("Replay resumed")
    
    def stop(self):
        """Stop replay."""
        self._stop_flag = True
        self._pause_event.set()  # Unblock if paused
        self.state = ReplayState.STOPPED
        self.redis.set('mft:replay:status', self.state.value)
        logger.info("Replay stopped")
    
    def seek(self, target_time: datetime):
        """Seek to specific timestamp."""
        self._seek_target = target_time
        self.state = ReplayState.SEEKING
        logger.info(f"Seeking to {target_time}")
    
    def _run_replay(self):
        """Main replay loop."""
        logger.info("Starting replay...")
        
        prev_timestamp = None
        
        try:
            for tick in self._data_iterator:
                # Check stop flag
                if self._stop_flag:
                    break
                
                # Wait if paused
                self._pause_event.wait()
                
                # Parse timestamp
                tick_time = datetime.fromisoformat(tick.timestamp.replace('Z', '+00:00').replace('+00:00', ''))
                
                # Handle seeking
                if self._seek_target:
                    if tick_time < self._seek_target:
                        continue
                    self._seek_target = None
                    self.state = ReplayState.RUNNING
                
                # Speed control
                if self.config.speed > 0 and prev_timestamp:
                    # Calculate delay based on timestamp difference
                    time_diff = (tick_time - prev_timestamp).total_seconds()
                    if time_diff > 0:
                        sleep_time = time_diff / self.config.speed
                        # Cap sleep time to avoid long waits
                        sleep_time = min(sleep_time, 1.0)
                        if sleep_time > 0.001:
                            time.sleep(sleep_time)
                
                prev_timestamp = tick_time
                
                # Publish to Redis stream
                self._publish_tick(tick)
                
                # Update progress
                self.ticks_published += 1
                self.current_timestamp = tick_time
                
                if self.total_ticks > 0:
                    self.progress = (self.ticks_published / self.total_ticks) * 100
                
                # Log progress periodically
                if self.ticks_published % 1000 == 0:
                    self._log_progress()
            
            # Completed
            self.state = ReplayState.COMPLETED
            self.redis.set('mft:replay:status', self.state.value)
            logger.info("Replay completed")
            
        except Exception as e:
            logger.error(f"Replay error: {e}")
            self.state = ReplayState.STOPPED
            self.redis.set('mft:replay:status', 'ERROR')
        
        # Final stats
        self._log_final_stats()
    
    def _publish_tick(self, tick: TickData):
        """Publish tick to Redis stream."""
        try:
            # Publish to tick stream
            self.redis.xadd(
                self.config.tick_stream,
                tick.to_redis_format(),
                maxlen=100000  # Keep last 100k ticks
            )
            
            # Also update current price key
            price_key = f"mft:price:{tick.instrument_token}"
            self.redis.hset(price_key, mapping={
                'last_price': str(tick.last_price),
                'timestamp': tick.timestamp,
                'change': str(tick.change),
                'change_percent': str(tick.change_percent)
            })
            
        except Exception as e:
            logger.error(f"Failed to publish tick: {e}")
    
    def _log_progress(self):
        """Log replay progress."""
        elapsed = (datetime.now() - self.start_time).total_seconds()
        tps = self.ticks_published / elapsed if elapsed > 0 else 0
        
        logger.info(
            f"Progress: {self.progress:.1f}% | "
            f"Ticks: {self.ticks_published:,}/{self.total_ticks:,} | "
            f"Speed: {tps:.0f} ticks/sec | "
            f"Time: {self.current_timestamp}"
        )
        
        # Update Redis
        self.redis.hset('mft:replay:metadata', mapping={
            'progress': f"{self.progress:.1f}",
            'ticks_published': str(self.ticks_published),
            'current_timestamp': self.current_timestamp.isoformat() if self.current_timestamp else ''
        })
    
    def _log_final_stats(self):
        """Log final replay statistics."""
        elapsed = (datetime.now() - self.start_time).total_seconds()
        tps = self.ticks_published / elapsed if elapsed > 0 else 0
        
        logger.info("\n" + "="*60)
        logger.info("REPLAY COMPLETE")
        logger.info("="*60)
        logger.info(f"Total Ticks Published: {self.ticks_published:,}")
        logger.info(f"Elapsed Time: {elapsed:.1f} seconds")
        logger.info(f"Average Speed: {tps:.0f} ticks/second")
        logger.info("="*60)
    
    def get_status(self) -> Dict:
        """Get current replay status."""
        return {
            'state': self.state.value,
            'progress': self.progress,
            'ticks_published': self.ticks_published,
            'total_ticks': self.total_ticks,
            'current_timestamp': self.current_timestamp.isoformat() if self.current_timestamp else None,
            'speed': self.config.speed
        }


# =============================================================================
# CLI
# =============================================================================

def load_config() -> Dict:
    """Load configuration from files."""
    config = {
        'timescaledb': {
            'host': 'localhost',
            'port': 5434,
            'dbname': 'mft_timeseries',
            'user': 'mft_admin',
            'password': 'timescale_secure_password'
        },
        'redis': {
            'host': 'localhost',
            'port': 6379,
            'password': ''
        }
    }
    
    # Try to load from credentials.yaml
    creds_path = os.path.join(PROJECT_ROOT, 'config', 'credentials.yaml')
    if os.path.exists(creds_path):
        try:
            with open(creds_path) as f:
                creds = yaml.safe_load(f)
                
                # TimescaleDB
                ts_creds = creds.get('databases', {}).get('timescaledb', {})
                if ts_creds:
                    config['timescaledb']['host'] = ts_creds.get('host', config['timescaledb']['host'])
                    if config['timescaledb']['host'] in ['timescale-primary', 'timescale-pgpool']:
                        config['timescaledb']['host'] = 'localhost'
                    config['timescaledb']['port'] = ts_creds.get('port', config['timescaledb']['port'])
                    config['timescaledb']['dbname'] = ts_creds.get('database', config['timescaledb']['dbname'])
                    config['timescaledb']['user'] = ts_creds.get('username', config['timescaledb']['user'])
                    config['timescaledb']['password'] = ts_creds.get('password', config['timescaledb']['password'])
                
                # Redis
                redis_creds = creds.get('databases', {}).get('redis', {})
                if redis_creds:
                    config['redis']['host'] = redis_creds.get('host', config['redis']['host'])
                    if config['redis']['host'] in ['redis-master']:
                        config['redis']['host'] = 'localhost'
                    config['redis']['port'] = redis_creds.get('port', config['redis']['port'])
                    config['redis']['password'] = redis_creds.get('password', config['redis']['password'])
                    
        except Exception as e:
            logger.warning(f"Could not load credentials: {e}")
    
    return config


def parse_args():
    parser = argparse.ArgumentParser(
        description='MFT Data Replay System - Replay historical data to Redis',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  Replay last 30 days at real-time speed:
    python replay.py --days 30

  Replay specific date range at 10x speed:
    python replay.py --start 2025-01-01 --end 2025-01-31 --speed 10

  Replay single day at maximum speed:
    python replay.py --date 2025-01-15 --speed 0

  Replay only NIFTY data:
    python replay.py --start 2025-01-01 --symbol NIFTY --speed 100

  Replay from CSV file:
    python replay.py --csv data/historical.csv --speed max

Speed options:
  1     = Real-time (1x)
  10    = 10x faster
  100   = 100x faster
  0/max = Maximum speed (no delay)
        """
    )
    
    # Date range options
    parser.add_argument('--start', type=str, help='Start date (YYYY-MM-DD)')
    parser.add_argument('--end', type=str, help='End date (YYYY-MM-DD)')
    parser.add_argument('--date', type=str, help='Single date to replay (YYYY-MM-DD)')
    parser.add_argument('--days', type=int, default=7, help='Days to replay from today (default: 7)')
    
    # Speed control
    parser.add_argument('--speed', type=str, default='1',
                        help='Replay speed: 1, 10, 100, 0/max (default: 1)')
    
    # Symbols
    parser.add_argument('--symbol', type=str, nargs='+', default=['NIFTY', 'BANKNIFTY'],
                        choices=['NIFTY', 'BANKNIFTY', 'VIX', 'FINNIFTY', 'ALL'],
                        help='Symbols to replay (default: NIFTY BANKNIFTY)')
    
    # Data source
    parser.add_argument('--source', type=str, default='timescaledb',
                        choices=['timescaledb', 'csv', 'parquet'],
                        help='Data source (default: timescaledb)')
    parser.add_argument('--csv', type=str, help='CSV file path (sets source to csv)')
    parser.add_argument('--parquet', type=str, help='Parquet file path (sets source to parquet)')
    
    # Interval
    parser.add_argument('--interval', type=str, default='5minute',
                        choices=['minute', '5minute', '15minute', 'day'],
                        help='Data interval (default: 5minute)')
    
    # Redis
    parser.add_argument('--redis-host', type=str, default='localhost')
    parser.add_argument('--redis-port', type=int, default=6379)
    parser.add_argument('--tick-stream', type=str, default='mft:ticks')
    
    # Other
    parser.add_argument('-v', '--verbose', action='store_true', help='Verbose output')
    parser.add_argument('--dry-run', action='store_true', help='Show config without running')
    
    return parser.parse_args()


def main():
    args = parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    # Load config
    config = load_config()
    
    # Parse speed
    speed = 0.0 if args.speed in ['0', 'max'] else float(args.speed)
    
    # Parse date range
    if args.date:
        start_date = datetime.strptime(args.date, '%Y-%m-%d')
        end_date = start_date + timedelta(days=1)
    elif args.start:
        start_date = datetime.strptime(args.start, '%Y-%m-%d')
        end_date = datetime.strptime(args.end, '%Y-%m-%d') if args.end else datetime.now()
    else:
        end_date = datetime.now()
        start_date = end_date - timedelta(days=args.days)
    
    # Parse symbols
    symbols = args.symbol
    if 'ALL' in symbols:
        symbols = list(INSTRUMENTS.keys())
    
    # Determine source
    source = args.source
    data_file = ''
    if args.csv:
        source = 'csv'
        data_file = args.csv
    elif args.parquet:
        source = 'parquet'
        data_file = args.parquet
    
    # Create replay config
    replay_config = ReplayConfig(
        source=source,
        start_date=start_date,
        end_date=end_date,
        speed=speed,
        symbols=symbols,
        interval=args.interval,
        tick_stream=args.tick_stream,
        data_file=data_file
    )
    
    # Log configuration
    logger.info("="*60)
    logger.info("MFT Data Replay System")
    logger.info("="*60)
    logger.info(f"Source: {replay_config.source}")
    logger.info(f"Date Range: {start_date.date()} to {end_date.date()}")
    logger.info(f"Symbols: {', '.join(symbols)}")
    logger.info(f"Speed: {'MAX' if speed == 0 else f'{speed}x'}")
    logger.info(f"Interval: {replay_config.interval}")
    logger.info(f"Redis Stream: {replay_config.tick_stream}")
    logger.info("="*60)
    
    if args.dry_run:
        logger.info("Dry run - exiting")
        return
    
    # Connect to Redis
    redis_config = config['redis']
    if args.redis_host != 'localhost':
        redis_config['host'] = args.redis_host
    if args.redis_port != 6379:
        redis_config['port'] = args.redis_port
    
    try:
        redis_client = redis.Redis(
            host=redis_config['host'],
            port=redis_config['port'],
            password=redis_config.get('password', ''),
            decode_responses=True
        )
        redis_client.ping()
        logger.info(f"Connected to Redis at {redis_config['host']}:{redis_config['port']}")
    except Exception as e:
        logger.error(f"Failed to connect to Redis: {e}")
        logger.info("Make sure Redis is running: docker-compose up -d redis-master")
        sys.exit(1)
    
    # Create and run replay engine
    engine = ReplayEngine(replay_config, redis_client)
    
    # Handle Ctrl+C gracefully
    def signal_handler(sig, frame):
        logger.info("\nStopping replay...")
        engine.stop()
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    
    # Setup and run
    engine.setup(config['timescaledb'])
    engine.start()


if __name__ == '__main__':
    main()

