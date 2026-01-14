#!/usr/bin/env python3
"""
MFT Trading System - NSE Options EOD Data Collection
=====================================================

Downloads and parses End-of-Day option chain data from NSE website.
Stores in TimescaleDB for backtesting and analysis.

Data includes:
- Strike prices, expiries
- OI, Volume, LTP, IV
- CE and PE data

Sources:
- NSE Options Chain: https://www.nseindia.com/api/option-chain-indices
- NSE Historical Data: https://www.nseindia.com/api/historical/fo/derivatives

Usage:
    python collect_options_eod.py --today              # Collect today's EOD
    python collect_options_eod.py --date 2025-01-13    # Specific date
    python collect_options_eod.py --backfill 30        # Last 30 days
    python collect_options_eod.py --symbol NIFTY       # Only NIFTY options

Requirements:
    pip install requests psycopg2-binary pyyaml beautifulsoup4 lxml
"""

import os
import sys
import argparse
import yaml
import json
import logging
import time
import random
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
from decimal import Decimal
import math

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

try:
    import requests
except ImportError:
    print("ERROR: requests not installed. Run: pip install requests")
    sys.exit(1)

try:
    import psycopg2
    from psycopg2.extras import execute_batch
except ImportError:
    print("ERROR: psycopg2 not installed. Run: pip install psycopg2-binary")
    sys.exit(1)

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None
    print("WARNING: beautifulsoup4 not installed. Some features may not work.")

# =============================================================================
# CONFIGURATION
# =============================================================================

# NSE API endpoints
NSE_BASE_URL = "https://www.nseindia.com"
NSE_API_OPTION_CHAIN = "/api/option-chain-indices"
NSE_API_HISTORICAL = "/api/historical/fo/derivatives"

# Request configuration
REQUEST_TIMEOUT = 30
RETRY_ATTEMPTS = 3
RETRY_DELAY = 5

# User-Agent rotation (NSE blocks bots)
USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
]

# Symbol mappings
SYMBOLS = {
    'NIFTY': {
        'underlying': 'NIFTY 50',
        'lot_size': 50,
        'nse_symbol': 'NIFTY'
    },
    'BANKNIFTY': {
        'underlying': 'NIFTY BANK',
        'lot_size': 15,
        'nse_symbol': 'BANKNIFTY'
    }
}

# Database configuration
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
# NSE SESSION MANAGER
# =============================================================================

class NSESession:
    """
    Manages authenticated session with NSE website.
    Handles cookies, headers, and rate limiting.
    """
    
    def __init__(self):
        self.session = requests.Session()
        self.cookies_initialized = False
        self._setup_session()
    
    def _setup_session(self):
        """Setup session with proper headers to mimic real browser"""
        self.session.headers.update({
            'User-Agent': random.choice(USER_AGENTS),
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
            'Accept-Language': 'en-US,en;q=0.9,hi;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Cache-Control': 'max-age=0',
            'Sec-Ch-Ua': '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
            'Sec-Ch-Ua-Mobile': '?0',
            'Sec-Ch-Ua-Platform': '"Windows"',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'none',
            'Sec-Fetch-User': '?1',
            'Upgrade-Insecure-Requests': '1',
        })
    
    def _init_cookies(self):
        """Initialize cookies by visiting NSE homepage"""
        try:
            # Random delay to seem more human
            time.sleep(random.uniform(1, 3))
            
            # Visit homepage first to get cookies
            self.session.headers['Referer'] = ''
            response = self.session.get(
                NSE_BASE_URL,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=True
            )
            
            if response.status_code == 403:
                logger.warning("NSE returned 403, trying alternative approach...")
                # Try with different approach - direct API call sometimes works
                time.sleep(random.uniform(2, 4))
                self.session.headers['User-Agent'] = random.choice(USER_AGENTS)
                response = self.session.get(
                    f"{NSE_BASE_URL}/market-data/live-equity-market",
                    timeout=REQUEST_TIMEOUT
                )
            
            response.raise_for_status()
            
            # Small delay then visit option chain page
            time.sleep(random.uniform(1, 2))
            self.session.headers['Referer'] = NSE_BASE_URL
            response = self.session.get(
                f"{NSE_BASE_URL}/option-chain",
                timeout=REQUEST_TIMEOUT
            )
            
            self.cookies_initialized = True
            logger.debug("NSE cookies initialized")
            
        except Exception as e:
            logger.error(f"Failed to initialize NSE cookies: {e}")
            logger.info("NSE website may be blocking automated access.")
            logger.info("Try using --bhav-copy option for historical data instead.")
            raise
    
    def get(self, endpoint: str, params: Dict = None) -> Optional[Dict]:
        """Make authenticated GET request to NSE API"""
        if not self.cookies_initialized:
            self._init_cookies()
        
        url = f"{NSE_BASE_URL}{endpoint}"
        
        for attempt in range(RETRY_ATTEMPTS):
            try:
                # Randomize User-Agent
                self.session.headers['User-Agent'] = random.choice(USER_AGENTS)
                
                response = self.session.get(
                    url,
                    params=params,
                    timeout=REQUEST_TIMEOUT
                )
                
                if response.status_code == 401:
                    # Re-initialize cookies
                    logger.warning("Session expired, re-initializing...")
                    self.cookies_initialized = False
                    self._init_cookies()
                    continue
                
                response.raise_for_status()
                return response.json()
                
            except requests.exceptions.HTTPError as e:
                logger.error(f"HTTP error (attempt {attempt+1}/{RETRY_ATTEMPTS}): {e}")
                if attempt < RETRY_ATTEMPTS - 1:
                    time.sleep(RETRY_DELAY * (attempt + 1))
            except requests.exceptions.RequestException as e:
                logger.error(f"Request failed (attempt {attempt+1}/{RETRY_ATTEMPTS}): {e}")
                if attempt < RETRY_ATTEMPTS - 1:
                    time.sleep(RETRY_DELAY * (attempt + 1))
            except json.JSONDecodeError as e:
                logger.error(f"JSON decode error: {e}")
                return None
        
        return None


# =============================================================================
# KITE API HISTORICAL OPTIONS (Recommended Method)
# =============================================================================

try:
    from kiteconnect import KiteConnect
    KITE_AVAILABLE = True
except ImportError:
    KITE_AVAILABLE = False


def collect_options_via_kite(
    conn: psycopg2.extensions.connection,
    creds: Dict,
    symbol: str,
    start_date: datetime,
    end_date: datetime
) -> Tuple[int, int]:
    """
    Collect historical options data using Kite Connect API.
    This is the most reliable method for historical options data.
    """
    if not KITE_AVAILABLE:
        logger.error("kiteconnect not installed. Run: pip install kiteconnect")
        return 0, 0
    
    zerodha = creds.get('zerodha', {})
    api_key = zerodha.get('api_key', '')
    access_token = zerodha.get('access_token', '')
    
    if not api_key or not access_token:
        logger.error("Kite credentials not configured")
        return 0, 0
    
    kite = KiteConnect(api_key=api_key)
    kite.set_access_token(access_token)
    
    try:
        profile = kite.profile()
        logger.info(f"Authenticated as: {profile.get('user_name', 'Unknown')}")
    except Exception as e:
        logger.error(f"Kite authentication failed: {e}")
        return 0, 0
    
    # Get all options instruments for the symbol
    logger.info(f"Fetching {symbol} options instruments from Kite...")
    instruments = kite.instruments('NFO')
    
    # Filter for our symbol's options
    options = [
        i for i in instruments 
        if i['name'] == symbol and i['instrument_type'] in ['CE', 'PE']
    ]
    
    logger.info(f"Found {len(options)} {symbol} options contracts")
    
    if not options:
        return 0, 0
    
    total_collected = 0
    total_inserted = 0
    
    # Group by expiry to process efficiently
    expiries = set(i['expiry'] for i in options)
    logger.info(f"Processing {len(expiries)} expiry dates...")
    
    for opt in options:
        token = opt['instrument_token']
        trading_symbol = opt['tradingsymbol']
        strike = opt['strike']
        option_type = opt['instrument_type']
        expiry = opt['expiry']
        
        try:
            # Fetch historical data
            data = kite.historical_data(
                instrument_token=token,
                from_date=start_date,
                to_date=end_date,
                interval='day'
            )
            
            if not data:
                continue
            
            # Get underlying price (approximate from strike if not available)
            underlying_close = strike  # Will be updated later
            
            # Convert to our record format
            records = []
            for bar in data:
                bar_date = bar['date'].date() if hasattr(bar['date'], 'date') else bar['date']
                
                records.append({
                    'date': bar_date,
                    'symbol': symbol,
                    'expiry': expiry,
                    'strike': Decimal(str(strike)),
                    'option_type': option_type,
                    'open': bar['open'],
                    'high': bar['high'],
                    'low': bar['low'],
                    'close': bar['close'],
                    'volume': bar.get('volume', 0),
                    'oi': bar.get('oi', 0),
                    'change_in_oi': 0,
                    'iv': 0,  # Calculate separately
                    'bid_price': 0,
                    'ask_price': 0,
                    'bid_qty': 0,
                    'ask_qty': 0,
                    'underlying_close': underlying_close,
                    'lot_size': SYMBOLS.get(symbol, {}).get('lot_size', 50)
                })
            
            if records:
                inserted, _ = insert_options_data(conn, records)
                total_collected += len(records)
                total_inserted += inserted
            
            # Rate limiting
            time.sleep(0.35)
            
        except Exception as e:
            logger.debug(f"Error fetching {trading_symbol}: {e}")
            continue
        
        # Progress update every 100 options
        if total_collected > 0 and total_collected % 1000 == 0:
            logger.info(f"Progress: {total_collected} records collected, {total_inserted} inserted")
    
    return total_collected, total_inserted


# =============================================================================
# BHAV COPY DOWNLOADER (Alternative for Historical Data)
# =============================================================================

NSE_BHAV_COPY_URL = "https://archives.nseindia.com/content/historical/DERIVATIVES/{year}/{month}/fo{date}bhav.csv.zip"
NSE_BHAV_COPY_URL_ALT = "https://www1.nseindia.com/content/historical/DERIVATIVES/{year}/{month}/fo{date}bhav.csv.zip"

def download_bhav_copy(date: datetime, output_dir: str = None) -> Optional[str]:
    """
    Download NSE F&O bhav copy for a specific date.
    
    Args:
        date: Date to download
        output_dir: Directory to save file (default: temp dir)
    
    Returns:
        Path to downloaded CSV file or None if failed
    """
    import zipfile
    import tempfile
    import io
    
    if output_dir is None:
        output_dir = tempfile.gettempdir()
    
    date_str = date.strftime('%d%b%Y').upper()
    month_str = date.strftime('%b').upper()
    year_str = date.strftime('%Y')
    
    urls = [
        NSE_BHAV_COPY_URL.format(year=year_str, month=month_str, date=date_str),
        NSE_BHAV_COPY_URL_ALT.format(year=year_str, month=month_str, date=date_str),
    ]
    
    headers = {
        'User-Agent': random.choice(USER_AGENTS),
        'Accept': '*/*',
        'Referer': 'https://www.nseindia.com/',
    }
    
    for url in urls:
        try:
            logger.debug(f"Trying bhav copy URL: {url}")
            response = requests.get(url, headers=headers, timeout=30)
            
            if response.status_code == 200:
                # Extract ZIP file
                with zipfile.ZipFile(io.BytesIO(response.content)) as z:
                    csv_name = z.namelist()[0]
                    output_path = os.path.join(output_dir, csv_name)
                    z.extractall(output_dir)
                    logger.info(f"Downloaded bhav copy: {csv_name}")
                    return output_path
                    
        except requests.exceptions.RequestException as e:
            logger.debug(f"URL failed: {url} - {e}")
            continue
        except zipfile.BadZipFile:
            logger.debug(f"Invalid ZIP from: {url}")
            continue
    
    logger.warning(f"Could not download bhav copy for {date.date()}")
    return None


def parse_bhav_copy(csv_path: str, symbol: str, date: datetime) -> List[Dict]:
    """
    Parse NSE bhav copy CSV file into option records.
    
    Bhav copy format:
    INSTRUMENT,SYMBOL,EXPIRY_DT,STRIKE_PR,OPTION_TYP,OPEN,HIGH,LOW,CLOSE,SETTLE_PR,
    CONTRACTS,VAL_INLAKH,OPEN_INT,CHG_IN_OI,TIMESTAMP
    """
    import csv
    
    records = []
    
    # Get underlying close from spot data (approximate)
    underlying_close = 0
    
    try:
        with open(csv_path, 'r') as f:
            reader = csv.DictReader(f)
            
            for row in reader:
                # Filter for our symbol and only options
                if row.get('SYMBOL', '') != symbol:
                    continue
                
                option_type = row.get('OPTION_TYP', '')
                if option_type not in ['CE', 'PE']:
                    continue
                
                try:
                    expiry = datetime.strptime(row['EXPIRY_DT'], '%d-%b-%Y').date()
                    strike = Decimal(row['STRIKE_PR'])
                    
                    # If this is an index option, get underlying close
                    if row.get('INSTRUMENT') == 'OPTIDX':
                        if underlying_close == 0:
                            # Approximate underlying from ATM strike
                            underlying_close = float(strike)
                    
                    records.append({
                        'date': date.date(),
                        'symbol': symbol,
                        'expiry': expiry,
                        'strike': strike,
                        'option_type': option_type,
                        'open': float(row.get('OPEN', 0) or 0),
                        'high': float(row.get('HIGH', 0) or 0),
                        'low': float(row.get('LOW', 0) or 0),
                        'close': float(row.get('CLOSE', 0) or 0),
                        'settle_price': float(row.get('SETTLE_PR', 0) or 0),
                        'volume': int(float(row.get('CONTRACTS', 0) or 0)),
                        'oi': int(float(row.get('OPEN_INT', 0) or 0)),
                        'change_in_oi': int(float(row.get('CHG_IN_OI', 0) or 0)),
                        'iv': 0,  # Not in bhav copy, calculate later
                        'bid_price': 0,
                        'ask_price': 0,
                        'bid_qty': 0,
                        'ask_qty': 0,
                        'underlying_close': underlying_close,
                        'lot_size': SYMBOLS.get(symbol, {}).get('lot_size', 50)
                    })
                except (ValueError, KeyError) as e:
                    continue
        
        # Update underlying_close for all records if we found it
        if underlying_close > 0:
            for record in records:
                if record['underlying_close'] == 0:
                    record['underlying_close'] = underlying_close
                    
    except Exception as e:
        logger.error(f"Error parsing bhav copy: {e}")
    
    return records


def collect_via_bhav_copy(
    conn: psycopg2.extensions.connection,
    symbol: str,
    date: datetime
) -> Tuple[int, int]:
    """Collect options data using bhav copy download"""
    logger.info(f"Collecting {symbol} options via bhav copy for {date.date()}")
    
    csv_path = download_bhav_copy(date)
    
    if not csv_path:
        log_collection_run(conn, 'options_eod', symbol, date, 'failed', 0, 0, 'Bhav copy not available')
        return 0, 0
    
    try:
        records = parse_bhav_copy(csv_path, symbol, date)
        
        if not records:
            logger.warning(f"No records parsed for {symbol} from bhav copy")
            log_collection_run(conn, 'options_eod', symbol, date, 'failed', 0, 0, 'No records in bhav copy')
            return 0, 0
        
        logger.info(f"Parsed {len(records)} option records from bhav copy")
        
        inserted, skipped = insert_options_data(conn, records)
        
        if inserted > 0:
            calculate_and_store_pcr(conn, symbol, date)
        
        status = 'completed' if inserted > 0 else 'failed'
        log_collection_run(conn, 'options_eod', symbol, date, status, len(records), inserted)
        
        return len(records), inserted
        
    finally:
        # Clean up downloaded file
        try:
            os.remove(csv_path)
        except:
            pass


# =============================================================================
# OPTIONS DATA PARSER
# =============================================================================

def parse_option_chain(data: Dict, symbol: str, date: datetime) -> List[Dict]:
    """
    Parse NSE option chain JSON response into records.
    
    Args:
        data: NSE API response
        symbol: NIFTY or BANKNIFTY
        date: Date of the data
    
    Returns:
        List of option records
    """
    records = []
    
    if not data:
        return records
    
    # Get underlying price
    underlying_info = data.get('records', {}).get('underlyingValue', 0)
    
    # Get all option data
    option_data = data.get('records', {}).get('data', [])
    
    for row in option_data:
        expiry_str = row.get('expiryDate', '')
        
        try:
            expiry = datetime.strptime(expiry_str, '%d-%b-%Y').date()
        except ValueError:
            continue
        
        strike = row.get('strikePrice', 0)
        
        # Parse CE data
        ce_data = row.get('CE', {})
        if ce_data:
            records.append({
                'date': date.date(),
                'symbol': symbol,
                'expiry': expiry,
                'strike': Decimal(str(strike)),
                'option_type': 'CE',
                'open': ce_data.get('openPrice', 0),
                'high': ce_data.get('highPrice', 0),
                'low': ce_data.get('lowPrice', 0),
                'close': ce_data.get('lastPrice', 0),
                'volume': ce_data.get('totalTradedVolume', 0),
                'oi': ce_data.get('openInterest', 0),
                'change_in_oi': ce_data.get('changeinOpenInterest', 0),
                'iv': ce_data.get('impliedVolatility', 0),
                'bid_price': ce_data.get('bidprice', 0),
                'ask_price': ce_data.get('askPrice', 0),
                'bid_qty': ce_data.get('bidQty', 0),
                'ask_qty': ce_data.get('askQty', 0),
                'underlying_close': underlying_info,
                'lot_size': SYMBOLS.get(symbol, {}).get('lot_size', 50)
            })
        
        # Parse PE data
        pe_data = row.get('PE', {})
        if pe_data:
            records.append({
                'date': date.date(),
                'symbol': symbol,
                'expiry': expiry,
                'strike': Decimal(str(strike)),
                'option_type': 'PE',
                'open': pe_data.get('openPrice', 0),
                'high': pe_data.get('highPrice', 0),
                'low': pe_data.get('lowPrice', 0),
                'close': pe_data.get('lastPrice', 0),
                'volume': pe_data.get('totalTradedVolume', 0),
                'oi': pe_data.get('openInterest', 0),
                'change_in_oi': pe_data.get('changeinOpenInterest', 0),
                'iv': pe_data.get('impliedVolatility', 0),
                'bid_price': pe_data.get('bidprice', 0),
                'ask_price': pe_data.get('askPrice', 0),
                'bid_qty': pe_data.get('bidQty', 0),
                'ask_qty': pe_data.get('askQty', 0),
                'underlying_close': underlying_info,
                'lot_size': SYMBOLS.get(symbol, {}).get('lot_size', 50)
            })
    
    return records


def calculate_greeks(
    spot: float,
    strike: float,
    days_to_expiry: int,
    iv: float,
    option_type: str,
    risk_free_rate: float = 0.07
) -> Dict:
    """
    Calculate option Greeks using Black-Scholes model.
    
    Returns:
        Dict with delta, gamma, theta, vega
    """
    if iv <= 0 or days_to_expiry <= 0 or spot <= 0 or strike <= 0:
        return {'delta': None, 'gamma': None, 'theta': None, 'vega': None}
    
    T = days_to_expiry / 365.0
    S = spot
    K = strike
    r = risk_free_rate
    sigma = iv / 100.0 if iv > 1 else iv  # Convert percentage to decimal
    
    try:
        sqrt_T = math.sqrt(T)
        d1 = (math.log(S/K) + (r + 0.5 * sigma**2) * T) / (sigma * sqrt_T)
        d2 = d1 - sigma * sqrt_T
        
        # Standard normal CDF and PDF
        def norm_cdf(x):
            return 0.5 * (1 + math.erf(x / math.sqrt(2)))
        
        def norm_pdf(x):
            return math.exp(-0.5 * x**2) / math.sqrt(2 * math.pi)
        
        # Calculate Greeks
        if option_type == 'CE':
            delta = norm_cdf(d1)
        else:  # PE
            delta = norm_cdf(d1) - 1
        
        gamma = norm_pdf(d1) / (S * sigma * sqrt_T)
        vega = S * sqrt_T * norm_pdf(d1) / 100  # Per 1% move in IV
        
        if option_type == 'CE':
            theta = (-(S * norm_pdf(d1) * sigma) / (2 * sqrt_T) 
                     - r * K * math.exp(-r * T) * norm_cdf(d2)) / 365
        else:
            theta = (-(S * norm_pdf(d1) * sigma) / (2 * sqrt_T) 
                     + r * K * math.exp(-r * T) * norm_cdf(-d2)) / 365
        
        return {
            'delta': round(delta, 6),
            'gamma': round(gamma, 10),
            'theta': round(theta, 4),
            'vega': round(vega, 4)
        }
    except (ValueError, ZeroDivisionError):
        return {'delta': None, 'gamma': None, 'theta': None, 'vega': None}


# =============================================================================
# DATABASE OPERATIONS
# =============================================================================

def load_credentials() -> Dict:
    """Load credentials from config/credentials.yaml"""
    config_path = os.path.join(PROJECT_ROOT, 'config', 'credentials.yaml')
    
    if not os.path.exists(config_path):
        logger.warning("Credentials file not found, using defaults")
        return {}
    
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)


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
    
    # For local development
    if config['host'] in ['timescale-primary', 'timescale-pgpool']:
        config['host'] = 'localhost'
    
    try:
        conn = psycopg2.connect(**config)
        logger.info(f"Connected to TimescaleDB at {config['host']}:{config['port']}")
        return conn
    except Exception as e:
        logger.error(f"Database connection failed: {e}")
        sys.exit(1)


def insert_options_data(
    conn: psycopg2.extensions.connection,
    records: List[Dict]
) -> Tuple[int, int]:
    """
    Insert options EOD data into TimescaleDB.
    
    Returns:
        Tuple of (inserted_count, skipped_count)
    """
    if not records:
        return 0, 0
    
    cursor = conn.cursor()
    
    insert_sql = """
        INSERT INTO options_eod (
            date, symbol, expiry, strike, option_type,
            open, high, low, close, volume, oi, change_in_oi,
            iv, delta, gamma, theta, vega,
            bid_price, ask_price, bid_qty, ask_qty,
            underlying_close, lot_size
        )
        VALUES (
            %(date)s, %(symbol)s, %(expiry)s, %(strike)s, %(option_type)s,
            %(open)s, %(high)s, %(low)s, %(close)s, %(volume)s, %(oi)s, %(change_in_oi)s,
            %(iv)s, %(delta)s, %(gamma)s, %(theta)s, %(vega)s,
            %(bid_price)s, %(ask_price)s, %(bid_qty)s, %(ask_qty)s,
            %(underlying_close)s, %(lot_size)s
        )
        ON CONFLICT (date, symbol, expiry, strike, option_type)
        DO UPDATE SET
            open = EXCLUDED.open,
            high = EXCLUDED.high,
            low = EXCLUDED.low,
            close = EXCLUDED.close,
            volume = EXCLUDED.volume,
            oi = EXCLUDED.oi,
            change_in_oi = EXCLUDED.change_in_oi,
            iv = EXCLUDED.iv,
            delta = EXCLUDED.delta,
            gamma = EXCLUDED.gamma,
            theta = EXCLUDED.theta,
            vega = EXCLUDED.vega,
            underlying_close = EXCLUDED.underlying_close
    """
    
    try:
        # Calculate Greeks for each record
        for record in records:
            days_to_expiry = (record['expiry'] - record['date']).days
            greeks = calculate_greeks(
                spot=float(record['underlying_close']),
                strike=float(record['strike']),
                days_to_expiry=days_to_expiry,
                iv=float(record['iv']) if record['iv'] else 0,
                option_type=record['option_type']
            )
            record.update(greeks)
        
        execute_batch(cursor, insert_sql, records, page_size=500)
        conn.commit()
        inserted = len(records)
        return inserted, 0
    except Exception as e:
        conn.rollback()
        logger.error(f"Insert error: {e}")
        return 0, len(records)
    finally:
        cursor.close()


def calculate_and_store_pcr(
    conn: psycopg2.extensions.connection,
    symbol: str,
    date: datetime
):
    """Calculate and store PCR metrics from options data"""
    cursor = conn.cursor()
    
    try:
        # Get aggregated PCR data
        cursor.execute("""
            SELECT 
                expiry,
                SUM(CASE WHEN option_type = 'CE' THEN oi ELSE 0 END) as call_oi,
                SUM(CASE WHEN option_type = 'PE' THEN oi ELSE 0 END) as put_oi,
                SUM(CASE WHEN option_type = 'CE' THEN volume ELSE 0 END) as call_vol,
                SUM(CASE WHEN option_type = 'PE' THEN volume ELSE 0 END) as put_vol
            FROM options_eod
            WHERE symbol = %s AND date = %s
            GROUP BY expiry
        """, (symbol, date.date()))
        
        rows = cursor.fetchall()
        
        for row in rows:
            expiry, call_oi, put_oi, call_vol, put_vol = row
            
            pcr_oi = put_oi / call_oi if call_oi > 0 else 0
            pcr_volume = put_vol / call_vol if call_vol > 0 else 0
            
            # Find max pain (strike with maximum combined OI)
            cursor.execute("""
                SELECT strike,
                    SUM(CASE WHEN option_type = 'CE' THEN oi ELSE 0 END) as call_oi,
                    SUM(CASE WHEN option_type = 'PE' THEN oi ELSE 0 END) as put_oi
                FROM options_eod
                WHERE symbol = %s AND date = %s AND expiry = %s
                GROUP BY strike
                ORDER BY (SUM(CASE WHEN option_type = 'CE' THEN oi ELSE 0 END) + 
                         SUM(CASE WHEN option_type = 'PE' THEN oi ELSE 0 END)) DESC
                LIMIT 1
            """, (symbol, date.date(), expiry))
            
            max_pain_row = cursor.fetchone()
            max_pain_strike = max_pain_row[0] if max_pain_row else None
            
            # Insert PCR record
            cursor.execute("""
                INSERT INTO pcr_history (
                    timestamp, symbol, expiry, pcr_oi, pcr_volume,
                    total_call_oi, total_put_oi, total_call_volume, total_put_volume,
                    max_pain_strike
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (timestamp, symbol, expiry)
                DO UPDATE SET
                    pcr_oi = EXCLUDED.pcr_oi,
                    pcr_volume = EXCLUDED.pcr_volume,
                    total_call_oi = EXCLUDED.total_call_oi,
                    total_put_oi = EXCLUDED.total_put_oi,
                    max_pain_strike = EXCLUDED.max_pain_strike
            """, (
                date, symbol, expiry, pcr_oi, pcr_volume,
                call_oi, put_oi, call_vol, put_vol, max_pain_strike
            ))
        
        conn.commit()
        logger.info(f"PCR metrics calculated for {symbol} on {date.date()}")
        
    except Exception as e:
        conn.rollback()
        logger.error(f"PCR calculation error: {e}")
    finally:
        cursor.close()


def log_collection_run(
    conn: psycopg2.extensions.connection,
    collection_type: str,
    symbol: str,
    date: datetime,
    status: str,
    records_collected: int,
    records_inserted: int,
    error_message: Optional[str] = None
):
    """Log the data collection run"""
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            INSERT INTO data_collection_log 
            (collection_type, start_date, end_date, symbol, status, records_collected, 
             records_inserted, completed_at, source, error_message)
            VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), 'nse_website', %s)
        """, (
            collection_type, date.date(), date.date(), symbol,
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

def collect_options_eod(
    nse: NSESession,
    conn: psycopg2.extensions.connection,
    symbol: str,
    date: datetime
) -> Tuple[int, int]:
    """
    Collect options EOD data for a single symbol and date.
    
    Returns:
        Tuple of (collected, inserted)
    """
    logger.info(f"Collecting {symbol} options for {date.date()}")
    
    # Fetch option chain from NSE
    params = {'symbol': SYMBOLS[symbol]['nse_symbol']}
    data = nse.get(NSE_API_OPTION_CHAIN, params)
    
    if not data:
        logger.error(f"No data received for {symbol}")
        log_collection_run(conn, 'options_eod', symbol, date, 'failed', 0, 0, 'No API response')
        return 0, 0
    
    # Parse the data
    records = parse_option_chain(data, symbol, date)
    
    if not records:
        logger.warning(f"No records parsed for {symbol}")
        log_collection_run(conn, 'options_eod', symbol, date, 'failed', 0, 0, 'No records parsed')
        return 0, 0
    
    logger.info(f"Parsed {len(records)} option records")
    
    # Insert into database
    inserted, skipped = insert_options_data(conn, records)
    
    # Calculate and store PCR metrics
    if inserted > 0:
        calculate_and_store_pcr(conn, symbol, date)
    
    # Log the run
    status = 'completed' if inserted > 0 else 'failed'
    log_collection_run(conn, 'options_eod', symbol, date, status, len(records), inserted)
    
    logger.info(f"Inserted {inserted} records for {symbol}")
    
    return len(records), inserted


def collect_multiple_dates(
    nse: NSESession,
    conn: psycopg2.extensions.connection,
    symbols: List[str],
    start_date: datetime,
    end_date: datetime
):
    """Collect options data for multiple dates"""
    
    total_collected = 0
    total_inserted = 0
    
    current_date = start_date
    
    while current_date <= end_date:
        # Skip weekends
        if current_date.weekday() >= 5:
            current_date += timedelta(days=1)
            continue
        
        logger.info(f"\n{'='*60}")
        logger.info(f"Processing date: {current_date.date()}")
        logger.info('='*60)
        
        for symbol in symbols:
            collected, inserted = collect_options_eod(nse, conn, symbol, current_date)
            total_collected += collected
            total_inserted += inserted
            
            # Rate limiting between symbols
            time.sleep(2 + random.random() * 2)
        
        current_date += timedelta(days=1)
        
        # Rate limiting between days
        time.sleep(3 + random.random() * 3)
    
    return total_collected, total_inserted


def verify_data(conn: psycopg2.extensions.connection, symbols: List[str]):
    """Verify collected options data"""
    cursor = conn.cursor()
    
    logger.info("\n" + "="*60)
    logger.info("DATA VERIFICATION")
    logger.info("="*60)
    
    for symbol in symbols:
        cursor.execute("""
            SELECT 
                COUNT(*) as total_records,
                COUNT(DISTINCT date) as trading_days,
                COUNT(DISTINCT expiry) as expiries,
                MIN(date) as earliest,
                MAX(date) as latest,
                SUM(CASE WHEN option_type = 'CE' THEN 1 ELSE 0 END) as call_count,
                SUM(CASE WHEN option_type = 'PE' THEN 1 ELSE 0 END) as put_count
            FROM options_eod
            WHERE symbol = %s
        """, (symbol,))
        
        row = cursor.fetchone()
        if row and row[0] > 0:
            logger.info(f"\n{symbol} Options:")
            logger.info(f"  Total Records: {row[0]:,}")
            logger.info(f"  Trading Days: {row[1]}")
            logger.info(f"  Unique Expiries: {row[2]}")
            logger.info(f"  Date Range: {row[3]} to {row[4]}")
            logger.info(f"  Calls: {row[5]:,} | Puts: {row[6]:,}")
        else:
            logger.warning(f"\n{symbol}: No options data found")
    
    # Check PCR data
    cursor.execute("""
        SELECT 
            symbol,
            COUNT(*) as records,
            AVG(pcr_oi) as avg_pcr
        FROM pcr_history
        GROUP BY symbol
    """)
    
    pcr_rows = cursor.fetchall()
    if pcr_rows:
        logger.info("\nPCR Data:")
        for row in pcr_rows:
            logger.info(f"  {row[0]}: {row[1]} records, avg PCR: {row[2]:.4f}")
    
    cursor.close()


# =============================================================================
# CLI
# =============================================================================

def parse_args():
    parser = argparse.ArgumentParser(
        description='Collect NSE Options EOD data',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  Collect today's data (via NSE API):
    python collect_options_eod.py --today

  Collect specific date via bhav copy (historical):
    python collect_options_eod.py --date 2025-01-13 --bhav-copy

  Backfill last 180 days (6 months) using bhav copies:
    python collect_options_eod.py --backfill 180 --bhav-copy

  Only NIFTY options:
    python collect_options_eod.py --symbol NIFTY --today

Note: 
  - NSE live API only works during market hours and may block bots
  - For historical data, use --bhav-copy option (recommended)
  - Bhav copies are available for dates after market close
        """
    )
    
    parser.add_argument(
        '--today', action='store_true',
        help="Collect today's EOD data"
    )
    parser.add_argument(
        '--date', type=str,
        help='Specific date to collect (YYYY-MM-DD)'
    )
    parser.add_argument(
        '--backfill', type=int,
        help='Backfill N days from today'
    )
    parser.add_argument(
        '--symbol', type=str, nargs='+', default=['NIFTY', 'BANKNIFTY'],
        choices=['NIFTY', 'BANKNIFTY', 'ALL'],
        help='Symbols to collect. Default: NIFTY BANKNIFTY'
    )
    parser.add_argument(
        '--bhav-copy', action='store_true',
        help='Use NSE bhav copy download (may not work if NSE blocks)'
    )
    parser.add_argument(
        '--kite', action='store_true',
        help='Use Kite Connect API for historical options data (RECOMMENDED)'
    )
    parser.add_argument(
        '--verify-only', action='store_true',
        help='Only verify existing data'
    )
    parser.add_argument(
        '-v', '--verbose', action='store_true',
        help='Enable verbose logging'
    )
    
    return parser.parse_args()


def collect_multiple_dates_bhav(
    conn: psycopg2.extensions.connection,
    symbols: List[str],
    start_date: datetime,
    end_date: datetime
):
    """Collect options data for multiple dates using bhav copies"""
    
    total_collected = 0
    total_inserted = 0
    
    current_date = start_date
    
    while current_date <= end_date:
        # Skip weekends
        if current_date.weekday() >= 5:
            current_date += timedelta(days=1)
            continue
        
        logger.info(f"\n{'='*60}")
        logger.info(f"Processing date: {current_date.date()} (via bhav copy)")
        logger.info('='*60)
        
        for symbol in symbols:
            collected, inserted = collect_via_bhav_copy(conn, symbol, current_date)
            total_collected += collected
            total_inserted += inserted
        
        current_date += timedelta(days=1)
        
        # Small delay between dates
        time.sleep(1 + random.random())
    
    return total_collected, total_inserted


def main():
    args = parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    # Determine date range
    if args.today:
        start_date = datetime.now()
        end_date = datetime.now()
    elif args.date:
        start_date = datetime.strptime(args.date, '%Y-%m-%d')
        end_date = start_date
    elif args.backfill:
        end_date = datetime.now() - timedelta(days=1)  # Yesterday for bhav copies
        start_date = end_date - timedelta(days=args.backfill)
    else:
        logger.error("Must specify --today, --date, or --backfill")
        sys.exit(1)
    
    # Determine symbols
    symbols = args.symbol
    if 'ALL' in symbols:
        symbols = ['NIFTY', 'BANKNIFTY']
    
    use_bhav_copy = getattr(args, 'bhav_copy', False)
    use_kite = getattr(args, 'kite', False)
    
    # Determine collection method
    if use_kite:
        method = "Kite Connect API"
    elif use_bhav_copy:
        method = "NSE Bhav Copy Download"
    else:
        method = "NSE Live API"
    
    logger.info("="*60)
    logger.info("MFT Options EOD Data Collection")
    logger.info("="*60)
    logger.info(f"Date Range: {start_date.date()} to {end_date.date()}")
    logger.info(f"Symbols: {', '.join(symbols)}")
    logger.info(f"Method: {method}")
    logger.info("="*60)
    
    # Load credentials and connect
    creds = load_credentials()
    conn = get_db_connection(creds)
    
    if args.verify_only:
        verify_data(conn, symbols)
        conn.close()
        return
    
    try:
        if use_kite:
            # Use Kite Connect API (RECOMMENDED for historical)
            total_collected = 0
            total_inserted = 0
            for symbol in symbols:
                logger.info(f"\nCollecting {symbol} options via Kite API...")
                collected, inserted = collect_options_via_kite(
                    conn, creds, symbol, start_date, end_date
                )
                total_collected += collected
                total_inserted += inserted
        elif use_bhav_copy:
            # Use bhav copy download
            total_collected, total_inserted = collect_multiple_dates_bhav(
                conn, symbols, start_date, end_date
            )
        else:
            # Use NSE live API (may get blocked)
            nse = NSESession()
            total_collected, total_inserted = collect_multiple_dates(
                nse, conn, symbols, start_date, end_date
            )
        
        logger.info("\n" + "="*60)
        logger.info("COLLECTION COMPLETE")
        logger.info("="*60)
        logger.info(f"Total Records Parsed: {total_collected:,}")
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

