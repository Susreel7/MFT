"""
MFT Trading System - Backtest Data Loader
==========================================

Load historical data from TimescaleDB for backtesting:
- Spot OHLCV data (NIFTY, BANKNIFTY)
- Options EOD data
- VIX history
- Reconstruct feature vectors for each bar

Handles:
- Missing data interpolation
- Weekend/holiday filtering
- Data alignment across instruments
"""

import psycopg2
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field
import yaml
from pathlib import Path
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class Bar:
    """OHLCV bar data"""
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int = 0
    
    # Derived features
    features: Dict[str, float] = field(default_factory=dict)


@dataclass
class OptionsData:
    """Options chain data for a specific timestamp"""
    timestamp: datetime
    symbol: str
    expiry: datetime
    
    # ATM and nearby strikes
    strikes: List[float] = field(default_factory=list)
    
    # Call data
    ce_prices: Dict[float, float] = field(default_factory=dict)
    ce_oi: Dict[float, int] = field(default_factory=dict)
    ce_iv: Dict[float, float] = field(default_factory=dict)
    
    # Put data
    pe_prices: Dict[float, float] = field(default_factory=dict)
    pe_oi: Dict[float, int] = field(default_factory=dict)
    pe_iv: Dict[float, float] = field(default_factory=dict)
    
    # Aggregated metrics
    total_ce_oi: int = 0
    total_pe_oi: int = 0
    pcr_oi: float = 0.0


@dataclass
class DataSlice:
    """Complete data for a single timestamp"""
    timestamp: datetime
    bar: Bar
    vix: float = 0.0
    options: Optional[OptionsData] = None
    features: Dict[str, float] = field(default_factory=dict)


class DataLoader:
    """
    Load historical data from TimescaleDB for backtesting.
    
    Usage:
        loader = DataLoader()
        data = loader.load_data('NIFTY', start_date, end_date)
        for slice in data:
            # Access slice.bar, slice.vix, slice.options, slice.features
    """
    
    # Indian market holidays (partial list - should be loaded from config)
    HOLIDAYS_2024 = [
        datetime(2024, 1, 26),   # Republic Day
        datetime(2024, 3, 8),    # Mahashivratri
        datetime(2024, 3, 25),   # Holi
        datetime(2024, 3, 29),   # Good Friday
        datetime(2024, 4, 11),   # Idul Fitr
        datetime(2024, 4, 14),   # Dr. Ambedkar Jayanti
        datetime(2024, 4, 17),   # Ram Navami
        datetime(2024, 4, 21),   # Mahavir Jayanti
        datetime(2024, 5, 1),    # May Day
        datetime(2024, 5, 23),   # Buddha Purnima
        datetime(2024, 6, 17),   # Bakrid
        datetime(2024, 7, 17),   # Muharram
        datetime(2024, 8, 15),   # Independence Day
        datetime(2024, 10, 2),   # Gandhi Jayanti
        datetime(2024, 11, 1),   # Diwali Laxmi Puja
        datetime(2024, 11, 15),  # Guru Nanak Jayanti
        datetime(2024, 12, 25),  # Christmas
    ]
    
    # Instrument tokens (Zerodha)
    INSTRUMENT_TOKENS = {
        'NIFTY': 256265,
        'BANKNIFTY': 260105,
        'NIFTY50': 256265,
        'INDIA VIX': 264969,
    }
    
    def __init__(self, config_path: str = None):
        """
        Initialize data loader.
        
        Args:
            config_path: Path to credentials.yaml (optional)
        """
        self.config_path = config_path or "config/credentials.yaml"
        self.conn = None
        self._load_config()
    
    def _load_config(self):
        """Load database configuration"""
        # Default config
        default_config = {
            'host': 'localhost',
            'port': 5434,
            'dbname': 'mft_timeseries',
            'user': 'mft_admin',
            'password': 'change_this_timescale_password'
        }
        
        try:
            config_file = Path(self.config_path)
            if config_file.exists():
                with open(config_file) as f:
                    config = yaml.safe_load(f)
                    
                    # Try nested databases.timescaledb structure first
                    db_config = config.get('databases', {}).get('timescaledb', {})
                    if not db_config:
                        # Fallback to flat timescaledb key
                        db_config = config.get('timescaledb', {})
                    
                    if db_config:
                        self.db_config = {
                            'host': db_config.get('host', default_config['host']),
                            'port': db_config.get('port', default_config['port']),
                            'dbname': db_config.get('database', db_config.get('dbname', default_config['dbname'])),
                            'user': db_config.get('username', db_config.get('user', default_config['user'])),
                            'password': db_config.get('password', default_config['password'])
                        }
                    else:
                        self.db_config = default_config
            else:
                self.db_config = default_config
        except Exception as e:
            logger.warning(f"Could not load config: {e}, using defaults")
            self.db_config = default_config
    
    def connect(self):
        """Establish database connection"""
        if self.conn is None or self.conn.closed:
            self.conn = psycopg2.connect(**self.db_config)
        return self.conn
    
    def disconnect(self):
        """Close database connection"""
        if self.conn and not self.conn.closed:
            self.conn.close()
    
    def load_spot_data(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
        interval: str = '5minute'
    ) -> pd.DataFrame:
        """
        Load spot OHLCV data from TimescaleDB.
        
        Args:
            symbol: NIFTY, BANKNIFTY, etc.
            start_date: Start datetime
            end_date: End datetime
            interval: Data interval (5minute, 15minute, etc.)
        
        Returns:
            DataFrame with OHLCV data
        """
        conn = self.connect()
        
        instrument_token = self.INSTRUMENT_TOKENS.get(symbol.upper(), 0)
        
        query = """
        SELECT timestamp, open, high, low, close, volume
        FROM spot_ohlcv
        WHERE instrument_token = %s
          AND timestamp >= %s
          AND timestamp <= %s
        ORDER BY timestamp
        """
        
        try:
            df = pd.read_sql_query(
                query,
                conn,
                params=(instrument_token, start_date, end_date),
                parse_dates=['timestamp']
            )
            
            if not df.empty:
                df.set_index('timestamp', inplace=True)
            
            logger.info(f"Loaded {len(df)} bars for {symbol}")
            return df
            
        except Exception as e:
            logger.error(f"Error loading spot data: {e}")
            return pd.DataFrame()
    
    def load_vix_data(
        self,
        start_date: datetime,
        end_date: datetime
    ) -> pd.DataFrame:
        """
        Load VIX history from TimescaleDB.
        
        Returns:
            DataFrame with VIX values
        """
        conn = self.connect()
        
        query = """
        SELECT timestamp, close as vix
        FROM vix_history
        WHERE timestamp >= %s
          AND timestamp <= %s
        ORDER BY timestamp
        """
        
        try:
            df = pd.read_sql_query(
                query,
                conn,
                params=(start_date, end_date),
                parse_dates=['timestamp']
            )
            
            if not df.empty:
                df.set_index('timestamp', inplace=True)
            
            logger.info(f"Loaded {len(df)} VIX records")
            return df
            
        except Exception as e:
            logger.error(f"Error loading VIX data: {e}")
            # Try spot_ohlcv table as fallback
            try:
                query = """
                SELECT timestamp, close as vix
                FROM spot_ohlcv
                WHERE instrument_token = 264969
                  AND timestamp >= %s
                  AND timestamp <= %s
                ORDER BY timestamp
                """
                df = pd.read_sql_query(
                    query,
                    conn,
                    params=(start_date, end_date),
                    parse_dates=['timestamp']
                )
                if not df.empty:
                    df.set_index('timestamp', inplace=True)
                return df
            except:
                return pd.DataFrame()
    
    def load_options_eod(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
        num_strikes: int = 10
    ) -> pd.DataFrame:
        """
        Load historical options EOD data.
        
        Args:
            symbol: NIFTY, BANKNIFTY
            start_date: Start date
            end_date: End date
            num_strikes: Number of strikes around ATM to load
        
        Returns:
            DataFrame with options data
        """
        conn = self.connect()
        
        query = """
        SELECT 
            date,
            symbol,
            expiry,
            strike,
            option_type,
            open, high, low, close,
            volume, oi,
            iv
        FROM options_eod
        WHERE symbol = %s
          AND date >= %s
          AND date <= %s
        ORDER BY date, strike, option_type
        """
        
        try:
            df = pd.read_sql_query(
                query,
                conn,
                params=(symbol.upper(), start_date.date(), end_date.date()),
                parse_dates=['date', 'expiry']
            )
            
            logger.info(f"Loaded {len(df)} options EOD records for {symbol}")
            return df
            
        except Exception as e:
            logger.error(f"Error loading options EOD: {e}")
            return pd.DataFrame()
    
    def load_data(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
        interval: str = '5minute',
        include_vix: bool = True,
        include_options: bool = True
    ) -> List[DataSlice]:
        """
        Load complete historical data for backtesting.
        
        Args:
            symbol: NIFTY, BANKNIFTY
            start_date: Start datetime
            end_date: End datetime
            interval: Data interval
            include_vix: Include VIX data
            include_options: Include options data
        
        Returns:
            List of DataSlice objects
        """
        # Load spot data
        spot_df = self.load_spot_data(symbol, start_date, end_date, interval)
        
        if spot_df.empty:
            logger.warning("No spot data found")
            return []
        
        # Load VIX data
        vix_df = None
        if include_vix:
            vix_df = self.load_vix_data(start_date, end_date)
        
        # Load options data (daily granularity)
        options_df = None
        if include_options:
            options_df = self.load_options_eod(symbol, start_date, end_date)
        
        # Merge and create data slices
        data_slices = []
        
        for timestamp, row in spot_df.iterrows():
            # Create bar
            bar = Bar(
                timestamp=timestamp,
                open=row['open'],
                high=row['high'],
                low=row['low'],
                close=row['close'],
                volume=row.get('volume', 0)
            )
            
            # Get VIX value (forward fill from daily)
            vix_value = 0.0
            if vix_df is not None and not vix_df.empty:
                # Find nearest VIX value
                mask = vix_df.index <= timestamp
                if mask.any():
                    vix_value = vix_df.loc[mask, 'vix'].iloc[-1]
            
            # Get options data for the day
            options_data = None
            if options_df is not None and not options_df.empty:
                date = timestamp.date()
                day_options = options_df[options_df['date'].dt.date == date]
                
                if not day_options.empty:
                    options_data = self._parse_options_data(
                        day_options, 
                        timestamp, 
                        symbol, 
                        bar.close
                    )
            
            # Calculate features
            features = self._calculate_features(bar, vix_value, options_data)
            
            # Create data slice
            slice = DataSlice(
                timestamp=timestamp,
                bar=bar,
                vix=vix_value,
                options=options_data,
                features=features
            )
            
            data_slices.append(slice)
        
        logger.info(f"Created {len(data_slices)} data slices")
        return data_slices
    
    def _parse_options_data(
        self,
        df: pd.DataFrame,
        timestamp: datetime,
        symbol: str,
        spot_price: float
    ) -> OptionsData:
        """Parse options DataFrame into OptionsData object"""
        
        # Find nearest expiry
        expiries = df['expiry'].unique()
        nearest_expiry = min(expiries, key=lambda x: abs((x - timestamp).days))
        
        # Filter to nearest expiry
        df = df[df['expiry'] == nearest_expiry]
        
        # Find ATM strike
        strikes = df['strike'].unique()
        atm_strike = min(strikes, key=lambda x: abs(x - spot_price))
        
        # Get strikes around ATM
        sorted_strikes = sorted(strikes)
        atm_idx = sorted_strikes.index(atm_strike)
        start_idx = max(0, atm_idx - 5)
        end_idx = min(len(sorted_strikes), atm_idx + 6)
        relevant_strikes = sorted_strikes[start_idx:end_idx]
        
        # Build options data
        options = OptionsData(
            timestamp=timestamp,
            symbol=symbol,
            expiry=nearest_expiry,
            strikes=relevant_strikes
        )
        
        for strike in relevant_strikes:
            strike_data = df[df['strike'] == strike]
            
            ce_data = strike_data[strike_data['option_type'] == 'CE']
            pe_data = strike_data[strike_data['option_type'] == 'PE']
            
            if not ce_data.empty:
                options.ce_prices[strike] = float(ce_data['close'].iloc[0])
                options.ce_oi[strike] = int(ce_data['oi'].iloc[0]) if pd.notna(ce_data['oi'].iloc[0]) else 0
                options.ce_iv[strike] = float(ce_data['iv'].iloc[0]) if pd.notna(ce_data['iv'].iloc[0]) else 0
            
            if not pe_data.empty:
                options.pe_prices[strike] = float(pe_data['close'].iloc[0])
                options.pe_oi[strike] = int(pe_data['oi'].iloc[0]) if pd.notna(pe_data['oi'].iloc[0]) else 0
                options.pe_iv[strike] = float(pe_data['iv'].iloc[0]) if pd.notna(pe_data['iv'].iloc[0]) else 0
        
        # Calculate aggregated metrics
        options.total_ce_oi = sum(options.ce_oi.values())
        options.total_pe_oi = sum(options.pe_oi.values())
        
        if options.total_ce_oi > 0:
            options.pcr_oi = options.total_pe_oi / options.total_ce_oi
        
        return options
    
    def _calculate_features(
        self,
        bar: Bar,
        vix: float,
        options: Optional[OptionsData]
    ) -> Dict[str, float]:
        """Calculate features for a data slice"""
        features = {
            'price': bar.close,
            'vix': vix,
            'range': bar.high - bar.low,
            'range_pct': (bar.high - bar.low) / bar.close * 100 if bar.close > 0 else 0,
            'body': abs(bar.close - bar.open),
            'body_pct': abs(bar.close - bar.open) / bar.close * 100 if bar.close > 0 else 0,
        }
        
        if options:
            features['pcr_oi'] = options.pcr_oi
            features['total_ce_oi'] = options.total_ce_oi
            features['total_pe_oi'] = options.total_pe_oi
            
            # ATM IV
            if options.strikes:
                atm_strike = min(
                    options.strikes,
                    key=lambda x: abs(x - bar.close)
                )
                features['atm_ce_iv'] = options.ce_iv.get(atm_strike, 0)
                features['atm_pe_iv'] = options.pe_iv.get(atm_strike, 0)
                features['atm_ce_price'] = options.ce_prices.get(atm_strike, 0)
                features['atm_pe_price'] = options.pe_prices.get(atm_strike, 0)
        
        return features
    
    def filter_trading_hours(
        self,
        data: List[DataSlice],
        start_hour: int = 9,
        start_minute: int = 15,
        end_hour: int = 15,
        end_minute: int = 30
    ) -> List[DataSlice]:
        """
        Filter data to only trading hours.
        
        Default: 9:15 AM to 3:30 PM IST
        """
        filtered = []
        
        for slice in data:
            ts = slice.timestamp
            time_minutes = ts.hour * 60 + ts.minute
            start_minutes = start_hour * 60 + start_minute
            end_minutes = end_hour * 60 + end_minute
            
            if start_minutes <= time_minutes <= end_minutes:
                filtered.append(slice)
        
        return filtered
    
    def filter_holidays(
        self,
        data: List[DataSlice],
        holidays: List[datetime] = None
    ) -> List[DataSlice]:
        """Filter out market holidays"""
        holidays = holidays or self.HOLIDAYS_2024
        holiday_dates = set(h.date() for h in holidays)
        
        return [
            slice for slice in data
            if slice.timestamp.date() not in holiday_dates
        ]
    
    def resample_to_daily(
        self,
        data: List[DataSlice]
    ) -> List[DataSlice]:
        """Resample intraday data to daily bars"""
        if not data:
            return []
        
        # Group by date
        daily_groups = {}
        for slice in data:
            date = slice.timestamp.date()
            if date not in daily_groups:
                daily_groups[date] = []
            daily_groups[date].append(slice)
        
        # Create daily slices
        daily_slices = []
        
        for date, slices in sorted(daily_groups.items()):
            if not slices:
                continue
            
            # Aggregate OHLCV
            open_price = slices[0].bar.open
            high_price = max(s.bar.high for s in slices)
            low_price = min(s.bar.low for s in slices)
            close_price = slices[-1].bar.close
            volume = sum(s.bar.volume for s in slices)
            
            daily_bar = Bar(
                timestamp=datetime.combine(date, datetime.min.time()),
                open=open_price,
                high=high_price,
                low=low_price,
                close=close_price,
                volume=volume
            )
            
            # Use last VIX and options data of the day
            last_slice = slices[-1]
            
            daily_slice = DataSlice(
                timestamp=daily_bar.timestamp,
                bar=daily_bar,
                vix=last_slice.vix,
                options=last_slice.options,
                features=last_slice.features
            )
            
            daily_slices.append(daily_slice)
        
        return daily_slices
    
    def get_trading_dates(
        self,
        start_date: datetime,
        end_date: datetime
    ) -> List[datetime]:
        """Get list of trading dates (excluding weekends and holidays)"""
        dates = []
        current = start_date
        
        holiday_dates = set(h.date() for h in self.HOLIDAYS_2024)
        
        while current <= end_date:
            # Skip weekends
            if current.weekday() < 5:
                # Skip holidays
                if current.date() not in holiday_dates:
                    dates.append(current)
            current += timedelta(days=1)
        
        return dates
    
    def __enter__(self):
        """Context manager entry"""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.disconnect()

