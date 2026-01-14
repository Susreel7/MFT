#!/usr/bin/env python3
"""
MFT Trading System - Data Collector Job
========================================

Job 1: Fetch historical data from Kite API and store in TimescaleDB

Features:
- Fetches NIFTY/BANKNIFTY spot OHLCV data
- Fetches INDIA VIX data
- Fetches NIFTY options data (multiple expiries and strikes)
- Stores all data in TimescaleDB
- NO CACHING - Direct to database

Usage:
    python scripts/job_data_collector.py --months 6 --clear
    python scripts/job_data_collector.py --months 3 --symbol NIFTY

Author: MFT Trading System
"""

import os
import sys
import yaml
import time
import logging
import argparse
from pathlib import Path
from datetime import datetime, timedelta, date
from typing import Dict, List, Optional
import psycopg2
from psycopg2.extras import execute_values

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class DatabaseManager:
    """Manage TimescaleDB operations"""
    
    def __init__(self, credentials_path: str = None):
        self.credentials_path = credentials_path or str(PROJECT_ROOT / 'config' / 'credentials.yaml')
        self.conn = None
        self.config = self._load_config()
        self._connect()
    
    def _load_config(self) -> Dict:
        with open(self.credentials_path, 'r') as f:
            config = yaml.safe_load(f)
        return config.get('databases', {}).get('timescaledb', {})
    
    def _connect(self):
        try:
            self.conn = psycopg2.connect(
                host=self.config.get('host', 'localhost'),
                port=self.config.get('port', 5434),
                database=self.config.get('database', 'mft_timeseries'),
                user=self.config.get('username', 'mft_admin'),
                password=self.config.get('password', '')
            )
            self.conn.autocommit = True
            logger.info("Connected to TimescaleDB")
        except Exception as e:
            logger.error(f"Database connection failed: {e}")
            raise
    
    def create_tables(self):
        """Create all required tables"""
        with self.conn.cursor() as cur:
            # Spot OHLCV
            cur.execute("""
                CREATE TABLE IF NOT EXISTS mft_spot_ohlcv (
                    timestamp TIMESTAMPTZ NOT NULL,
                    symbol VARCHAR(20) NOT NULL,
                    open DOUBLE PRECISION,
                    high DOUBLE PRECISION,
                    low DOUBLE PRECISION,
                    close DOUBLE PRECISION,
                    volume BIGINT,
                    PRIMARY KEY (timestamp, symbol)
                )
            """)
            
            # VIX data
            cur.execute("""
                CREATE TABLE IF NOT EXISTS mft_vix (
                    timestamp TIMESTAMPTZ NOT NULL PRIMARY KEY,
                    open DOUBLE PRECISION,
                    high DOUBLE PRECISION,
                    low DOUBLE PRECISION,
                    close DOUBLE PRECISION,
                    volume BIGINT
                )
            """)
            
            # Options OHLCV
            cur.execute("""
                CREATE TABLE IF NOT EXISTS mft_options_ohlcv (
                    timestamp TIMESTAMPTZ NOT NULL,
                    trading_symbol VARCHAR(50) NOT NULL,
                    instrument_token BIGINT,
                    underlying VARCHAR(20),
                    strike INTEGER,
                    expiry DATE,
                    option_type VARCHAR(2),
                    open DOUBLE PRECISION,
                    high DOUBLE PRECISION,
                    low DOUBLE PRECISION,
                    close DOUBLE PRECISION,
                    volume BIGINT,
                    oi BIGINT DEFAULT 0,
                    PRIMARY KEY (timestamp, trading_symbol)
                )
            """)
            
            # Create indexes
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_spot_symbol_time 
                ON mft_spot_ohlcv (symbol, timestamp DESC)
            """)
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_options_underlying_time 
                ON mft_options_ohlcv (underlying, timestamp DESC)
            """)
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_options_expiry 
                ON mft_options_ohlcv (expiry, strike, option_type)
            """)
            
            logger.info("Database tables created/verified")
    
    def clear_all_data(self):
        """Clear all data from tables"""
        with self.conn.cursor() as cur:
            cur.execute("TRUNCATE mft_spot_ohlcv")
            cur.execute("TRUNCATE mft_vix")
            cur.execute("TRUNCATE mft_options_ohlcv")
            logger.info("All data cleared from database")
    
    def store_spot_data(self, data: List[Dict], symbol: str):
        """Store spot OHLCV data"""
        if not data:
            return
        
        with self.conn.cursor() as cur:
            values = [
                (
                    d['date'] if isinstance(d['date'], datetime) else datetime.fromisoformat(str(d['date']).replace('Z', '+00:00')),
                    symbol,
                    float(d['open']),
                    float(d['high']),
                    float(d['low']),
                    float(d['close']),
                    int(d['volume'])
                )
                for d in data
            ]
            
            execute_values(
                cur,
                """INSERT INTO mft_spot_ohlcv 
                   (timestamp, symbol, open, high, low, close, volume)
                   VALUES %s
                   ON CONFLICT (timestamp, symbol) DO UPDATE SET
                   open = EXCLUDED.open, high = EXCLUDED.high,
                   low = EXCLUDED.low, close = EXCLUDED.close,
                   volume = EXCLUDED.volume""",
                values
            )
            logger.info(f"Stored {len(values)} {symbol} spot bars")
    
    def store_vix_data(self, data: List[Dict]):
        """Store VIX data"""
        if not data:
            return
        
        with self.conn.cursor() as cur:
            values = [
                (
                    d['date'] if isinstance(d['date'], datetime) else datetime.fromisoformat(str(d['date']).replace('Z', '+00:00')),
                    float(d['open']),
                    float(d['high']),
                    float(d['low']),
                    float(d['close']),
                    int(d['volume'])
                )
                for d in data
            ]
            
            execute_values(
                cur,
                """INSERT INTO mft_vix 
                   (timestamp, open, high, low, close, volume)
                   VALUES %s
                   ON CONFLICT (timestamp) DO UPDATE SET
                   open = EXCLUDED.open, high = EXCLUDED.high,
                   low = EXCLUDED.low, close = EXCLUDED.close,
                   volume = EXCLUDED.volume""",
                values
            )
            logger.info(f"Stored {len(values)} VIX bars")
    
    def store_options_data(self, data: List[Dict], instrument: Dict):
        """Store options OHLCV data"""
        if not data:
            return
        
        with self.conn.cursor() as cur:
            values = [
                (
                    d['date'] if isinstance(d['date'], datetime) else datetime.fromisoformat(str(d['date']).replace('Z', '+00:00')),
                    instrument['tradingsymbol'],
                    instrument['instrument_token'],
                    instrument['name'],
                    int(instrument['strike']),
                    instrument['expiry'],
                    instrument['instrument_type'],
                    float(d['open']),
                    float(d['high']),
                    float(d['low']),
                    float(d['close']),
                    int(d['volume']),
                    int(d.get('oi', 0))
                )
                for d in data
            ]
            
            execute_values(
                cur,
                """INSERT INTO mft_options_ohlcv 
                   (timestamp, trading_symbol, instrument_token, underlying, strike, 
                    expiry, option_type, open, high, low, close, volume, oi)
                   VALUES %s
                   ON CONFLICT (timestamp, trading_symbol) DO UPDATE SET
                   open = EXCLUDED.open, high = EXCLUDED.high,
                   low = EXCLUDED.low, close = EXCLUDED.close,
                   volume = EXCLUDED.volume, oi = EXCLUDED.oi""",
                values
            )
    
    def get_stats(self) -> Dict:
        """Get database statistics"""
        stats = {}
        with self.conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM mft_spot_ohlcv")
            stats['spot_bars'] = cur.fetchone()[0]
            
            cur.execute("SELECT COUNT(*) FROM mft_vix")
            stats['vix_bars'] = cur.fetchone()[0]
            
            cur.execute("SELECT COUNT(*) FROM mft_options_ohlcv")
            stats['options_bars'] = cur.fetchone()[0]
            
            cur.execute("SELECT COUNT(DISTINCT trading_symbol) FROM mft_options_ohlcv")
            stats['options_contracts'] = cur.fetchone()[0]
            
            cur.execute("SELECT MIN(timestamp), MAX(timestamp) FROM mft_spot_ohlcv")
            row = cur.fetchone()
            stats['date_range'] = (row[0], row[1]) if row[0] else (None, None)
        
        return stats
    
    def close(self):
        if self.conn:
            self.conn.close()


class KiteDataFetcher:
    """Fetch data from Kite Connect API"""
    
    TOKENS = {
        'NIFTY': 256265,
        'NIFTY 50': 256265,
        'BANKNIFTY': 260105,
        'NIFTY BANK': 260105,
        'INDIA VIX': 264969,
    }
    
    def __init__(self, credentials_path: str = None):
        self.credentials_path = credentials_path or str(PROJECT_ROOT / 'config' / 'credentials.yaml')
        self.credentials = self._load_credentials()
        self.kite = None
        self._init_kite()
    
    def _load_credentials(self) -> Dict:
        with open(self.credentials_path, 'r') as f:
            config = yaml.safe_load(f)
        return config.get('zerodha', {})
    
    def _init_kite(self):
        try:
            from kiteconnect import KiteConnect
            self.kite = KiteConnect(api_key=self.credentials.get('api_key'))
            self.kite.set_access_token(self.credentials.get('access_token'))
            logger.info("Kite Connect initialized successfully")
        except Exception as e:
            logger.error(f"Kite Connect init failed: {e}")
            raise
    
    def fetch_historical(self, token: int, from_date: datetime, 
                        to_date: datetime, interval: str = '5minute') -> List[Dict]:
        """Fetch historical data with pagination"""
        all_data = []
        current = from_date
        chunk_days = 60 if 'minute' in interval else 365
        
        while current < to_date:
            chunk_end = min(current + timedelta(days=chunk_days), to_date)
            
            try:
                data = self.kite.historical_data(
                    instrument_token=token,
                    from_date=current,
                    to_date=chunk_end,
                    interval=interval
                )
                all_data.extend(data)
                time.sleep(0.35)  # Rate limiting
            except Exception as e:
                logger.error(f"Error fetching data: {e}")
            
            current = chunk_end + timedelta(days=1)
        
        return all_data
    
    def fetch_spot_data(self, symbol: str, from_date: datetime, 
                       to_date: datetime) -> List[Dict]:
        """Fetch spot OHLCV data"""
        token = self.TOKENS.get(symbol)
        if not token:
            logger.error(f"Unknown symbol: {symbol}")
            return []
        
        logger.info(f"Fetching {symbol} spot data: {from_date.date()} to {to_date.date()}")
        return self.fetch_historical(token, from_date, to_date)
    
    def fetch_vix_data(self, from_date: datetime, to_date: datetime) -> List[Dict]:
        """Fetch INDIA VIX data"""
        logger.info(f"Fetching VIX data: {from_date.date()} to {to_date.date()}")
        return self.fetch_historical(self.TOKENS['INDIA VIX'], from_date, to_date)
    
    def get_nifty_options_instruments(self) -> List[Dict]:
        """Get all NIFTY option instruments"""
        try:
            instruments = self.kite.instruments('NFO')
            nifty_opts = [
                i for i in instruments 
                if i['name'] == 'NIFTY' and i['instrument_type'] in ['CE', 'PE']
            ]
            logger.info(f"Found {len(nifty_opts)} NIFTY option instruments")
            return nifty_opts
        except Exception as e:
            logger.error(f"Error fetching instruments: {e}")
            return []
    
    def get_banknifty_options_instruments(self) -> List[Dict]:
        """Get all BANKNIFTY option instruments"""
        try:
            instruments = self.kite.instruments('NFO')
            bn_opts = [
                i for i in instruments 
                if i['name'] == 'BANKNIFTY' and i['instrument_type'] in ['CE', 'PE']
            ]
            logger.info(f"Found {len(bn_opts)} BANKNIFTY option instruments")
            return bn_opts
        except Exception as e:
            logger.error(f"Error fetching instruments: {e}")
            return []
    
    def fetch_option_data(self, instrument: Dict, from_date: datetime,
                         to_date: datetime) -> List[Dict]:
        """Fetch option OHLCV data"""
        return self.fetch_historical(
            instrument['instrument_token'], 
            from_date, 
            to_date
        )


def main():
    parser = argparse.ArgumentParser(description='MFT Data Collector Job')
    parser.add_argument('--months', type=int, default=6, help='Months of data to fetch')
    parser.add_argument('--symbol', type=str, default='NIFTY', help='Symbol (NIFTY/BANKNIFTY)')
    parser.add_argument('--clear', action='store_true', help='Clear existing data first')
    parser.add_argument('--strikes', type=int, default=10, help='Number of strikes around ATM')
    
    args = parser.parse_args()
    
    logger.info("=" * 70)
    logger.info("MFT DATA COLLECTOR JOB")
    logger.info("=" * 70)
    
    # Initialize
    db = DatabaseManager()
    db.create_tables()
    
    if args.clear:
        logger.info("Clearing existing data...")
        db.clear_all_data()
    
    fetcher = KiteDataFetcher()
    
    # Calculate date range
    end_date = datetime.now()
    start_date = end_date - timedelta(days=args.months * 30)
    
    logger.info(f"Date range: {start_date.date()} to {end_date.date()}")
    logger.info(f"Symbol: {args.symbol}")
    
    # Fetch spot data
    logger.info("\n[1/4] Fetching spot data...")
    spot_data = fetcher.fetch_spot_data(args.symbol, start_date, end_date)
    db.store_spot_data(spot_data, args.symbol)
    
    # Fetch VIX data
    logger.info("\n[2/4] Fetching VIX data...")
    vix_data = fetcher.fetch_vix_data(start_date, end_date)
    db.store_vix_data(vix_data)
    
    # Fetch options data
    logger.info("\n[3/4] Fetching options instruments...")
    
    if args.symbol == 'NIFTY':
        options_instruments = fetcher.get_nifty_options_instruments()
    else:
        options_instruments = fetcher.get_banknifty_options_instruments()
    
    if options_instruments:
        # Calculate ATM based on latest spot price
        avg_spot = spot_data[-1]['close'] if spot_data else 24000
        atm = round(avg_spot / 50) * 50
        
        # Get strikes range
        strike_step = 50 if args.symbol == 'NIFTY' else 100
        strikes_range = [atm + (i * strike_step) for i in range(-args.strikes, args.strikes + 1)]
        
        logger.info(f"ATM Strike: {atm}")
        logger.info(f"Fetching strikes: {min(strikes_range)} to {max(strikes_range)}")
        
        # Filter instruments
        valid_instruments = [
            inst for inst in options_instruments
            if inst['strike'] in strikes_range and inst['expiry'] >= start_date.date()
        ]
        
        logger.info(f"\n[4/4] Fetching {len(valid_instruments)} option contracts...")
        
        fetched = 0
        for i, inst in enumerate(valid_instruments):
            try:
                data = fetcher.fetch_option_data(inst, start_date, end_date)
                if data:
                    db.store_options_data(data, inst)
                    fetched += 1
                
                if (i + 1) % 20 == 0:
                    logger.info(f"Progress: {i + 1}/{len(valid_instruments)} ({fetched} with data)")
                
                time.sleep(0.35)  # Rate limiting
            except Exception as e:
                logger.debug(f"Error fetching {inst['tradingsymbol']}: {e}")
        
        logger.info(f"Successfully fetched {fetched} option contracts")
    
    # Print statistics
    stats = db.get_stats()
    
    logger.info("\n" + "=" * 70)
    logger.info("DATA COLLECTION COMPLETE")
    logger.info("=" * 70)
    logger.info(f"Spot bars: {stats['spot_bars']:,}")
    logger.info(f"VIX bars: {stats['vix_bars']:,}")
    logger.info(f"Options bars: {stats['options_bars']:,}")
    logger.info(f"Options contracts: {stats['options_contracts']:,}")
    if stats['date_range'][0]:
        logger.info(f"Date range: {stats['date_range'][0]} to {stats['date_range'][1]}")
    logger.info("=" * 70)
    
    db.close()


if __name__ == '__main__':
    main()

