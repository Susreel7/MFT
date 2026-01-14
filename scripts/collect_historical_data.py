#!/usr/bin/env python3
"""
MFT Trading System - Historical Data Collection
================================================

Collects historical OHLCV data from Kite Connect API and stores in TimescaleDB.

Instruments:
- NIFTY 50 (token: 256265)
- NIFTY BANK (token: 260105)
- INDIA VIX (token: 264969)

Usage:
    python collect_historical_data.py --days 365
    python collect_historical_data.py --start 2025-01-01 --end 2025-12-31
    python collect_historical_data.py --symbol NIFTY --days 30

Requirements:
    - Valid Kite Connect access_token in config/credentials.yaml
    - TimescaleDB running on port 5434
    - pip install kiteconnect psycopg2-binary pyyaml
"""

import os
import sys
import argparse
import yaml
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
import time

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

try:
    from kiteconnect import KiteConnect
except ImportError:
    print("ERROR: kiteconnect not installed. Run: pip install kiteconnect")
    sys.exit(1)

try:
    import psycopg2
    from psycopg2.extras import execute_batch
except ImportError:
    print("ERROR: psycopg2 not installed. Run: pip install psycopg2-binary")
    sys.exit(1)

# =============================================================================
# CONFIGURATION
# =============================================================================

# Instrument mappings
INSTRUMENTS = {
    'NIFTY': {
        'token': 256265,
        'exchange': 'NSE',
        'tradingsymbol': 'NIFTY 50'
    },
    'BANKNIFTY': {
        'token': 260105,
        'exchange': 'NSE',
        'tradingsymbol': 'NIFTY BANK'
    },
    'VIX': {
        'token': 264969,
        'exchange': 'NSE',
        'tradingsymbol': 'INDIA VIX'
    }
}

# Kite API rate limits
RATE_LIMIT_DELAY = 0.35  # 3 requests per second max
MAX_DAYS_PER_REQUEST = 60  # Kite API limit for minute data

# Database configuration (defaults, overridden by credentials.yaml)
DB_CONFIG = {
    'host': os.getenv('TIMESCALE_HOST', 'localhost'),
    'port': int(os.getenv('TIMESCALE_PORT', 5434)),
    'database': os.getenv('TIMESCALE_DB', 'mft_timeseries'),
    'user': os.getenv('TIMESCALE_USER', 'mft_admin'),
    'password': os.getenv('TIMESCALE_PASSWORD', 'timescale_secure_password')
}

# =============================================================================
# LOGGING
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)


# =============================================================================
# CREDENTIALS LOADER
# =============================================================================

def load_credentials() -> Dict:
    """Load credentials from config/credentials.yaml"""
    config_path = os.path.join(PROJECT_ROOT, 'config', 'credentials.yaml')
    
    if not os.path.exists(config_path):
        logger.error(f"Credentials file not found: {config_path}")
        logger.info("Copy config/credentials.yaml.example to config/credentials.yaml and fill in your values")
        sys.exit(1)
    
    with open(config_path, 'r') as f:
        creds = yaml.safe_load(f)
    
    return creds


def get_kite_client(creds: Dict) -> KiteConnect:
    """Initialize and authenticate Kite Connect client"""
    zerodha = creds.get('zerodha', {})
    
    api_key = zerodha.get('api_key', '')
    access_token = zerodha.get('access_token', '')
    
    if not api_key or api_key == 'your_api_key_here':
        logger.error("API key not configured in credentials.yaml")
        sys.exit(1)
    
    if not access_token or access_token == '':
        logger.error("Access token not set. Run refresh-token.ps1 to get a new token")
        sys.exit(1)
    
    kite = KiteConnect(api_key=api_key)
    kite.set_access_token(access_token)
    
    # Verify authentication
    try:
        profile = kite.profile()
        logger.info(f"Authenticated as: {profile.get('user_name', 'Unknown')} ({profile.get('user_id', 'Unknown')})")
    except Exception as e:
        logger.error(f"Authentication failed: {e}")
        logger.error("Access token may have expired. Run refresh-token.ps1")
        sys.exit(1)
    
    return kite


def get_db_connection(creds: Dict) -> psycopg2.extensions.connection:
    """Get TimescaleDB connection"""
    db_creds = creds.get('databases', {}).get('timescaledb', {})
    
    config = {
        'host': db_creds.get('host', DB_CONFIG['host']),
        'port': db_creds.get('port', DB_CONFIG['port']),
        'database': db_creds.get('database', DB_CONFIG['database']),
        'user': db_creds.get('username', DB_CONFIG['user']),
        'password': db_creds.get('password', DB_CONFIG['password'])
    }
    
    # For local development, use localhost instead of Docker service name
    if config['host'] in ['timescale-primary', 'timescale-pgpool']:
        config['host'] = 'localhost'
    
    try:
        conn = psycopg2.connect(**config)
        logger.info(f"Connected to TimescaleDB at {config['host']}:{config['port']}")
        return conn
    except Exception as e:
        logger.error(f"Database connection failed: {e}")
        logger.info("Make sure TimescaleDB is running: docker-compose up -d timescale-primary")
        sys.exit(1)


# =============================================================================
# DATA COLLECTION
# =============================================================================

def fetch_historical_data(
    kite: KiteConnect,
    instrument_token: int,
    from_date: datetime,
    to_date: datetime,
    interval: str = '5minute'
) -> List[Dict]:
    """
    Fetch historical data from Kite API
    
    Args:
        kite: KiteConnect client
        instrument_token: Instrument token
        from_date: Start date
        to_date: End date  
        interval: Candle interval (minute, 5minute, 15minute, day)
    
    Returns:
        List of OHLCV dictionaries
    """
    all_data = []
    current_start = from_date
    
    while current_start < to_date:
        # Kite API limits: max 60 days for minute data, 400 days for day data
        max_days = MAX_DAYS_PER_REQUEST if interval in ['minute', '5minute', '15minute'] else 400
        current_end = min(current_start + timedelta(days=max_days), to_date)
        
        try:
            logger.debug(f"Fetching {interval} data: {current_start.date()} to {current_end.date()}")
            
            data = kite.historical_data(
                instrument_token=instrument_token,
                from_date=current_start,
                to_date=current_end,
                interval=interval
            )
            
            all_data.extend(data)
            logger.debug(f"  Retrieved {len(data)} candles")
            
            # Rate limiting
            time.sleep(RATE_LIMIT_DELAY)
            
        except Exception as e:
            logger.error(f"Error fetching data for {instrument_token}: {e}")
            # Continue with next chunk
        
        current_start = current_end
    
    return all_data


def insert_ohlcv_data(
    conn: psycopg2.extensions.connection,
    data: List[Dict],
    instrument_token: int,
    symbol: str,
    interval: str = '5minute'
) -> Tuple[int, int]:
    """
    Insert OHLCV data into TimescaleDB
    
    Returns:
        Tuple of (inserted_count, skipped_count)
    """
    if not data:
        return 0, 0
    
    cursor = conn.cursor()
    
    # Prepare batch insert
    insert_sql = """
        INSERT INTO spot_ohlcv (timestamp, instrument_token, symbol, open, high, low, close, volume, interval)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (timestamp, instrument_token) DO UPDATE SET
            open = EXCLUDED.open,
            high = EXCLUDED.high,
            low = EXCLUDED.low,
            close = EXCLUDED.close,
            volume = EXCLUDED.volume
    """
    
    records = [
        (
            row['date'],
            instrument_token,
            symbol,
            row['open'],
            row['high'],
            row['low'],
            row['close'],
            row.get('volume', 0),
            interval
        )
        for row in data
    ]
    
    try:
        execute_batch(cursor, insert_sql, records, page_size=1000)
        conn.commit()
        inserted = len(records)
        logger.info(f"Inserted/updated {inserted} records for {symbol}")
        return inserted, 0
    except Exception as e:
        conn.rollback()
        logger.error(f"Insert error: {e}")
        return 0, len(records)
    finally:
        cursor.close()


def insert_vix_data(
    conn: psycopg2.extensions.connection,
    data: List[Dict],
    interval: str = '5minute'
) -> Tuple[int, int]:
    """Insert VIX data into vix_history table"""
    if not data:
        return 0, 0
    
    cursor = conn.cursor()
    
    insert_sql = """
        INSERT INTO vix_history (timestamp, vix_value, open, high, low, close, interval, source)
        VALUES (%s, %s, %s, %s, %s, %s, %s, 'KITE')
        ON CONFLICT (timestamp) DO UPDATE SET
            vix_value = EXCLUDED.vix_value,
            open = EXCLUDED.open,
            high = EXCLUDED.high,
            low = EXCLUDED.low,
            close = EXCLUDED.close
    """
    
    records = [
        (
            row['date'],
            row['close'],  # vix_value is the close
            row['open'],
            row['high'],
            row['low'],
            row['close'],
            interval
        )
        for row in data
    ]
    
    try:
        execute_batch(cursor, insert_sql, records, page_size=1000)
        conn.commit()
        inserted = len(records)
        logger.info(f"Inserted/updated {inserted} VIX records")
        return inserted, 0
    except Exception as e:
        conn.rollback()
        logger.error(f"VIX insert error: {e}")
        return 0, len(records)
    finally:
        cursor.close()


def log_collection_run(
    conn: psycopg2.extensions.connection,
    collection_type: str,
    symbol: str,
    start_date: datetime,
    end_date: datetime,
    status: str,
    records_collected: int,
    records_inserted: int,
    error_message: Optional[str] = None
):
    """Log the data collection run"""
    cursor = conn.cursor()
    
    insert_sql = """
        INSERT INTO data_collection_log 
        (collection_type, start_date, end_date, symbol, status, records_collected, records_inserted, 
         completed_at, source, error_message)
        VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), 'kite_api', %s)
    """
    
    try:
        cursor.execute(insert_sql, (
            collection_type, start_date.date(), end_date.date(), symbol, 
            status, records_collected, records_inserted, error_message
        ))
        conn.commit()
    except Exception as e:
        logger.warning(f"Failed to log collection run: {e}")
        conn.rollback()
    finally:
        cursor.close()


# =============================================================================
# MAIN COLLECTION FUNCTIONS
# =============================================================================

def collect_spot_data(
    kite: KiteConnect,
    conn: psycopg2.extensions.connection,
    symbols: List[str],
    start_date: datetime,
    end_date: datetime,
    interval: str = '5minute'
):
    """Collect spot OHLCV data for specified symbols"""
    
    total_collected = 0
    total_inserted = 0
    
    for symbol in symbols:
        if symbol not in INSTRUMENTS:
            logger.warning(f"Unknown symbol: {symbol}, skipping")
            continue
        
        inst = INSTRUMENTS[symbol]
        token = inst['token']
        trading_symbol = inst['tradingsymbol']
        
        logger.info(f"\n{'='*60}")
        logger.info(f"Collecting {symbol} ({trading_symbol}) data")
        logger.info(f"Period: {start_date.date()} to {end_date.date()}")
        logger.info(f"Interval: {interval}")
        logger.info('='*60)
        
        # Fetch data from Kite
        data = fetch_historical_data(kite, token, start_date, end_date, interval)
        
        if not data:
            logger.warning(f"No data retrieved for {symbol}")
            log_collection_run(conn, 'spot_ohlcv', symbol, start_date, end_date, 
                             'failed', 0, 0, 'No data from API')
            continue
        
        logger.info(f"Retrieved {len(data)} candles from Kite API")
        total_collected += len(data)
        
        # Insert into database
        if symbol == 'VIX':
            inserted, skipped = insert_vix_data(conn, data, interval)
        else:
            inserted, skipped = insert_ohlcv_data(conn, data, token, trading_symbol, interval)
        
        total_inserted += inserted
        
        # Log the collection run
        status = 'completed' if inserted > 0 else 'failed'
        log_collection_run(conn, 'spot_ohlcv', symbol, start_date, end_date,
                         status, len(data), inserted)
        
        logger.info(f"Completed {symbol}: {inserted} records inserted")
    
    return total_collected, total_inserted


def verify_data(conn: psycopg2.extensions.connection, symbols: List[str]):
    """Verify collected data"""
    cursor = conn.cursor()
    
    logger.info("\n" + "="*60)
    logger.info("DATA VERIFICATION")
    logger.info("="*60)
    
    for symbol in symbols:
        if symbol not in INSTRUMENTS:
            continue
        
        token = INSTRUMENTS[symbol]['token']
        trading_symbol = INSTRUMENTS[symbol]['tradingsymbol']
        
        if symbol == 'VIX':
            cursor.execute("""
                SELECT 
                    COUNT(*) as total_records,
                    MIN(timestamp) as earliest,
                    MAX(timestamp) as latest,
                    MIN(vix_value) as min_val,
                    MAX(vix_value) as max_val
                FROM vix_history
            """)
        else:
            cursor.execute("""
                SELECT 
                    COUNT(*) as total_records,
                    MIN(timestamp) as earliest,
                    MAX(timestamp) as latest,
                    MIN(close) as min_close,
                    MAX(close) as max_close
                FROM spot_ohlcv
                WHERE instrument_token = %s
            """, (token,))
        
        row = cursor.fetchone()
        if row and row[0] > 0:
            logger.info(f"\n{symbol} ({trading_symbol}):")
            logger.info(f"  Total Records: {row[0]:,}")
            logger.info(f"  Date Range: {row[1]} to {row[2]}")
            logger.info(f"  Price Range: {row[3]:,.2f} to {row[4]:,.2f}")
        else:
            logger.warning(f"\n{symbol}: No data found")
    
    cursor.close()


# =============================================================================
# CLI
# =============================================================================

def parse_args():
    parser = argparse.ArgumentParser(
        description='Collect historical OHLCV data from Kite Connect API',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  Collect last 365 days of all instruments:
    python collect_historical_data.py --days 365

  Collect specific date range:
    python collect_historical_data.py --start 2025-01-01 --end 2025-12-31

  Collect only NIFTY:
    python collect_historical_data.py --symbol NIFTY --days 30

  Collect daily data (larger historical range):
    python collect_historical_data.py --days 365 --interval day

Instrument Tokens:
  NIFTY    : 256265
  BANKNIFTY: 260105
  INDIA VIX: 264969
        """
    )
    
    parser.add_argument(
        '--days', type=int, default=365,
        help='Number of days to collect (from today backwards). Default: 365'
    )
    parser.add_argument(
        '--start', type=str,
        help='Start date (YYYY-MM-DD). Overrides --days'
    )
    parser.add_argument(
        '--end', type=str,
        help='End date (YYYY-MM-DD). Defaults to today'
    )
    parser.add_argument(
        '--symbol', type=str, nargs='+', default=['NIFTY', 'BANKNIFTY', 'VIX'],
        choices=['NIFTY', 'BANKNIFTY', 'VIX', 'ALL'],
        help='Symbols to collect. Default: all three'
    )
    parser.add_argument(
        '--interval', type=str, default='5minute',
        choices=['minute', '5minute', '15minute', 'day'],
        help='Candle interval. Default: 5minute'
    )
    parser.add_argument(
        '--verify-only', action='store_true',
        help='Only verify existing data, do not collect'
    )
    parser.add_argument(
        '-v', '--verbose', action='store_true',
        help='Enable verbose logging'
    )
    
    return parser.parse_args()


def main():
    args = parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    # Determine date range
    end_date = datetime.now()
    if args.end:
        end_date = datetime.strptime(args.end, '%Y-%m-%d')
    
    if args.start:
        start_date = datetime.strptime(args.start, '%Y-%m-%d')
    else:
        start_date = end_date - timedelta(days=args.days)
    
    # Determine symbols
    symbols = args.symbol
    if 'ALL' in symbols:
        symbols = ['NIFTY', 'BANKNIFTY', 'VIX']
    
    logger.info("="*60)
    logger.info("MFT Historical Data Collection")
    logger.info("="*60)
    logger.info(f"Date Range: {start_date.date()} to {end_date.date()}")
    logger.info(f"Symbols: {', '.join(symbols)}")
    logger.info(f"Interval: {args.interval}")
    logger.info("="*60)
    
    # Load credentials and connect
    creds = load_credentials()
    conn = get_db_connection(creds)
    
    if args.verify_only:
        verify_data(conn, symbols)
        conn.close()
        return
    
    kite = get_kite_client(creds)
    
    # Collect data
    try:
        total_collected, total_inserted = collect_spot_data(
            kite, conn, symbols, start_date, end_date, args.interval
        )
        
        logger.info("\n" + "="*60)
        logger.info("COLLECTION COMPLETE")
        logger.info("="*60)
        logger.info(f"Total Candles Retrieved: {total_collected:,}")
        logger.info(f"Total Records Inserted: {total_inserted:,}")
        
        # Verify
        verify_data(conn, symbols)
        
    except KeyboardInterrupt:
        logger.info("\nCollection interrupted by user")
    except Exception as e:
        logger.error(f"Collection failed: {e}")
        raise
    finally:
        conn.close()
        logger.info("\nDatabase connection closed")


if __name__ == '__main__':
    main()

