"""
MFT Trading System - SENSEX Data Collection
============================================

Collect SENSEX spot and options data from BSE/Kite.

Features:
- SENSEX spot data from BSE
- SENSEX options from BFO (BSE F&O) segment
- Store in TimescaleDB alongside NIFTY/BANKNIFTY
- Handle BSE-specific token formats

Usage:
    python scripts/collect_sensex_data.py --spot --days 30
    python scripts/collect_sensex_data.py --options --days 7
    python scripts/collect_sensex_data.py --all --days 30
"""

import os
import sys
import argparse
from datetime import datetime, timedelta, date
import time
from typing import Dict, List, Optional, Tuple
import logging

# Add project paths
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import yaml
import numpy as np

try:
    from kiteconnect import KiteConnect
    HAS_KITE = True
except ImportError:
    HAS_KITE = False
    print("WARNING: kiteconnect not installed")

try:
    import psycopg2
    from psycopg2.extras import execute_values
    HAS_PSYCOPG2 = True
except ImportError:
    HAS_PSYCOPG2 = False
    print("WARNING: psycopg2 not installed")

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# SENSEX Configuration
SENSEX_CONFIG = {
    'symbol': 'SENSEX',
    'exchange': 'BSE',
    'segment': 'BFO',
    'token': 265,
    'lot_size': 10,
    'strike_interval': 100,
    'expiry_day': 'friday',
    'options_exchange': 'BFO'
}


class SensexDataCollector:
    """
    Collect SENSEX spot and options data.
    
    Handles:
    - BSE spot data collection
    - BFO options data collection
    - TimescaleDB storage
    - Rate limiting for API calls
    """
    
    def __init__(self, credentials_path: str = None):
        """
        Initialize collector.
        
        Args:
            credentials_path: Path to credentials.yaml
        """
        self.credentials = self._load_credentials(credentials_path)
        self.kite = None
        self.db_conn = None
        
        if HAS_KITE:
            self._init_kite()
        
        if HAS_PSYCOPG2:
            self._init_db()
    
    def _load_credentials(self, path: str = None) -> Dict:
        """Load credentials from yaml file"""
        if path is None:
            path = os.path.join(
                os.path.dirname(__file__), '..', 'config', 'credentials.yaml'
            )
        
        try:
            with open(path, 'r') as f:
                return yaml.safe_load(f)
        except Exception as e:
            logger.error(f"Failed to load credentials: {e}")
            return {}
    
    def _init_kite(self):
        """Initialize Kite Connect client"""
        if not self.credentials.get('kite'):
            logger.warning("Kite credentials not found")
            return
        
        try:
            self.kite = KiteConnect(api_key=self.credentials['kite']['api_key'])
            self.kite.set_access_token(self.credentials['kite']['access_token'])
            logger.info("Kite Connect initialized")
        except Exception as e:
            logger.error(f"Failed to initialize Kite: {e}")
    
    def _init_db(self):
        """Initialize database connection"""
        if not self.credentials.get('timescaledb'):
            logger.warning("TimescaleDB credentials not found")
            return
        
        try:
            self.db_conn = psycopg2.connect(
                host=self.credentials['timescaledb']['host'],
                port=self.credentials['timescaledb']['port'],
                database=self.credentials['timescaledb']['database'],
                user=self.credentials['timescaledb']['user'],
                password=self.credentials['timescaledb']['password']
            )
            logger.info("TimescaleDB connected")
        except Exception as e:
            logger.error(f"Failed to connect to TimescaleDB: {e}")
    
    def collect_spot_data(
        self,
        days: int = 30,
        interval: str = '5minute'
    ) -> int:
        """
        Collect SENSEX spot OHLCV data.
        
        Args:
            days: Number of days to collect
            interval: Candle interval
        
        Returns:
            Number of records inserted
        """
        if not self.kite:
            logger.error("Kite client not initialized")
            return 0
        
        logger.info(f"Collecting SENSEX spot data for {days} days...")
        
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        total_inserted = 0
        
        # Collect in chunks of 60 days (Kite API limit)
        current_start = start_date
        while current_start < end_date:
            current_end = min(current_start + timedelta(days=60), end_date)
            
            try:
                # Get SENSEX data
                # Try different token formats for BSE
                tokens_to_try = [
                    f"BSE:{SENSEX_CONFIG['token']}",
                    f"BSE:SENSEX",
                    265,  # Direct token
                ]
                
                data = None
                for token in tokens_to_try:
                    try:
                        data = self.kite.historical_data(
                            instrument_token=token if isinstance(token, int) else None,
                            tradingsymbol=token if isinstance(token, str) else None,
                            from_date=current_start,
                            to_date=current_end,
                            interval=interval
                        )
                        if data:
                            break
                    except:
                        continue
                
                if not data:
                    logger.warning(f"No data for SENSEX from {current_start} to {current_end}")
                    current_start = current_end
                    continue
                
                # Insert into database
                inserted = self._insert_spot_data(data, 'SENSEX')
                total_inserted += inserted
                
                logger.info(f"Inserted {inserted} SENSEX records ({current_start.date()} to {current_end.date()})")
                
            except Exception as e:
                logger.error(f"Error collecting SENSEX spot data: {e}")
            
            current_start = current_end
            time.sleep(0.5)  # Rate limiting
        
        logger.info(f"Total SENSEX spot records inserted: {total_inserted}")
        return total_inserted
    
    def _insert_spot_data(self, data: List[Dict], symbol: str) -> int:
        """Insert spot data into TimescaleDB"""
        if not self.db_conn or not data:
            return 0
        
        records = []
        for candle in data:
            records.append((
                candle['date'],
                symbol,
                float(candle['open']),
                float(candle['high']),
                float(candle['low']),
                float(candle['close']),
                int(candle['volume'])
            ))
        
        query = """
        INSERT INTO spot_ohlcv (timestamp, symbol, open, high, low, close, volume)
        VALUES %s
        ON CONFLICT (timestamp, symbol) DO UPDATE SET
            open = EXCLUDED.open,
            high = EXCLUDED.high,
            low = EXCLUDED.low,
            close = EXCLUDED.close,
            volume = EXCLUDED.volume
        """
        
        try:
            with self.db_conn.cursor() as cursor:
                execute_values(cursor, query, records)
            self.db_conn.commit()
            return len(records)
        except Exception as e:
            logger.error(f"Failed to insert spot data: {e}")
            self.db_conn.rollback()
            return 0
    
    def collect_options_data(
        self,
        days: int = 7,
        strikes_around_atm: int = 10
    ) -> int:
        """
        Collect SENSEX options data from BFO.
        
        Args:
            days: Number of days to collect
            strikes_around_atm: Number of strikes around ATM to collect
        
        Returns:
            Number of records inserted
        """
        if not self.kite:
            logger.error("Kite client not initialized")
            return 0
        
        logger.info(f"Collecting SENSEX options data for {days} days...")
        
        # Get current SENSEX price for ATM calculation
        spot_price = self._get_sensex_spot()
        if not spot_price:
            logger.error("Could not get SENSEX spot price")
            return 0
        
        logger.info(f"SENSEX spot price: {spot_price}")
        
        # Calculate ATM strike
        atm_strike = round(spot_price / SENSEX_CONFIG['strike_interval']) * SENSEX_CONFIG['strike_interval']
        
        # Get strike range
        strike_interval = SENSEX_CONFIG['strike_interval']
        min_strike = atm_strike - (strikes_around_atm * strike_interval)
        max_strike = atm_strike + (strikes_around_atm * strike_interval)
        
        logger.info(f"ATM: {atm_strike}, Strike range: {min_strike} - {max_strike}")
        
        # Get upcoming expiries
        expiries = self._get_sensex_expiries()
        if not expiries:
            logger.warning("No SENSEX expiries found")
            expiries = [self._get_next_friday()]
        
        total_inserted = 0
        
        # Collect for each expiry
        for expiry in expiries[:3]:  # Limit to 3 nearest expiries
            for strike in range(int(min_strike), int(max_strike) + 1, strike_interval):
                for option_type in ['CE', 'PE']:
                    try:
                        data = self._get_option_data(strike, expiry, option_type)
                        if data:
                            inserted = self._insert_options_data(data)
                            total_inserted += inserted
                            
                        time.sleep(0.3)  # Rate limiting
                    except Exception as e:
                        logger.debug(f"Error getting {strike}{option_type}: {e}")
        
        logger.info(f"Total SENSEX options records inserted: {total_inserted}")
        return total_inserted
    
    def _get_sensex_spot(self) -> Optional[float]:
        """Get current SENSEX spot price"""
        if not self.kite:
            return None
        
        try:
            # Try to get from LTP
            quotes = self.kite.quote(['BSE:SENSEX'])
            if quotes and 'BSE:SENSEX' in quotes:
                return quotes['BSE:SENSEX']['last_price']
        except:
            pass
        
        # Fallback: get from database
        if self.db_conn:
            try:
                with self.db_conn.cursor() as cursor:
                    cursor.execute("""
                        SELECT close FROM spot_ohlcv 
                        WHERE symbol = 'SENSEX' 
                        ORDER BY timestamp DESC LIMIT 1
                    """)
                    row = cursor.fetchone()
                    if row:
                        return row[0]
            except:
                pass
        
        # Default value if nothing works
        return 80000.0  # Approximate SENSEX level
    
    def _get_sensex_expiries(self) -> List[date]:
        """Get upcoming SENSEX expiry dates (Fridays)"""
        expiries = []
        current = datetime.now().date()
        
        # Find next 4 Fridays
        for _ in range(4):
            days_until_friday = (4 - current.weekday()) % 7
            if days_until_friday == 0 and current <= datetime.now().date():
                days_until_friday = 7
            next_friday = current + timedelta(days=days_until_friday)
            expiries.append(next_friday)
            current = next_friday + timedelta(days=1)
        
        return expiries
    
    def _get_next_friday(self) -> date:
        """Get next Friday date"""
        today = datetime.now().date()
        days_until_friday = (4 - today.weekday()) % 7
        if days_until_friday == 0:
            days_until_friday = 7
        return today + timedelta(days=days_until_friday)
    
    def _get_option_data(
        self,
        strike: int,
        expiry: date,
        option_type: str
    ) -> Optional[Dict]:
        """Get option data for a specific contract"""
        if not self.kite:
            return None
        
        # Construct trading symbol
        expiry_str = expiry.strftime('%y%b').upper()
        symbol = f"SENSEX{expiry_str}{strike}{option_type}"
        
        try:
            # Get quote
            quotes = self.kite.quote([f"BFO:{symbol}"])
            if quotes and f"BFO:{symbol}" in quotes:
                quote = quotes[f"BFO:{symbol}"]
                return {
                    'timestamp': datetime.now(),
                    'symbol': 'SENSEX',
                    'strike': strike,
                    'expiry': expiry,
                    'option_type': option_type,
                    'ltp': quote.get('last_price', 0),
                    'volume': quote.get('volume', 0),
                    'oi': quote.get('oi', 0),
                    'bid': quote.get('depth', {}).get('buy', [{}])[0].get('price', 0),
                    'ask': quote.get('depth', {}).get('sell', [{}])[0].get('price', 0),
                }
        except Exception as e:
            logger.debug(f"Failed to get {symbol}: {e}")
        
        return None
    
    def _insert_options_data(self, data: Dict) -> int:
        """Insert options data into TimescaleDB"""
        if not self.db_conn or not data:
            return 0
        
        query = """
        INSERT INTO options_eod (timestamp, symbol, strike, expiry, option_type, ltp, volume, oi, bid, ask)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (timestamp, symbol, strike, expiry, option_type) DO UPDATE SET
            ltp = EXCLUDED.ltp,
            volume = EXCLUDED.volume,
            oi = EXCLUDED.oi,
            bid = EXCLUDED.bid,
            ask = EXCLUDED.ask
        """
        
        try:
            with self.db_conn.cursor() as cursor:
                cursor.execute(query, (
                    data['timestamp'],
                    data['symbol'],
                    data['strike'],
                    data['expiry'],
                    data['option_type'],
                    data['ltp'],
                    data['volume'],
                    data['oi'],
                    data.get('bid', 0),
                    data.get('ask', 0)
                ))
            self.db_conn.commit()
            return 1
        except Exception as e:
            logger.debug(f"Failed to insert options data: {e}")
            self.db_conn.rollback()
            return 0
    
    def close(self):
        """Close connections"""
        if self.db_conn:
            self.db_conn.close()
            logger.info("Database connection closed")


def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(description="Collect SENSEX data")
    parser.add_argument('--spot', action='store_true', help='Collect spot data')
    parser.add_argument('--options', action='store_true', help='Collect options data')
    parser.add_argument('--all', action='store_true', help='Collect all data')
    parser.add_argument('--days', type=int, default=30, help='Number of days to collect')
    parser.add_argument('--strikes', type=int, default=10, help='Strikes around ATM')
    
    args = parser.parse_args()
    
    collector = SensexDataCollector()
    
    try:
        if args.all or args.spot:
            collector.collect_spot_data(days=args.days)
        
        if args.all or args.options:
            collector.collect_options_data(days=args.days, strikes_around_atm=args.strikes)
        
        if not (args.all or args.spot or args.options):
            print("Please specify --spot, --options, or --all")
            parser.print_help()
    
    finally:
        collector.close()


if __name__ == "__main__":
    main()

