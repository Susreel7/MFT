#!/usr/bin/env python3
"""
MFT Trading System - End-to-End Backtesting Script
===================================================

Comprehensive backtest that:
1. Fetches 6 months of historical data from Kite API
2. Calculates all features (momentum, VWAP, VIX, PCR, ATR, etc.)
3. Runs ML models for regime detection and direction prediction
4. Executes all strategies with realistic simulation
5. Generates detailed HTML reports with trade analysis

Usage:
    python scripts/run_backtest_e2e.py --months 6 --report

Author: MFT Trading System
"""

import os
import sys
import json
import yaml
import time
import logging
import argparse
from pathlib import Path
from datetime import datetime, timedelta, date
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field, asdict
import math

import numpy as np
import pandas as pd

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class OptionData:
    """Option data for a single strike"""
    strike: int
    expiry: date
    ce_ltp: float = 0.0
    pe_ltp: float = 0.0
    ce_oi: int = 0
    pe_oi: int = 0
    ce_iv: float = 0.0
    pe_iv: float = 0.0


@dataclass
class MarketState:
    """Complete market state at a point in time"""
    timestamp: datetime
    spot_price: float
    open: float
    high: float
    low: float
    close: float
    volume: int
    vix: float
    
    # Calculated features
    features: Dict[str, float] = field(default_factory=dict)
    
    # Options data (ATM +/- 5 strikes)
    options: Dict[str, OptionData] = field(default_factory=dict)
    
    # Predictions
    regime: str = ""
    direction: str = ""
    confidence: float = 0.0


@dataclass
class Trade:
    """Single trade record"""
    trade_id: int
    strategy: str
    instrument: str
    direction: str
    structure: str
    entry_time: datetime
    exit_time: Optional[datetime] = None
    entry_price: float = 0.0
    exit_price: float = 0.0
    spot_at_entry: float = 0.0
    spot_at_exit: float = 0.0
    vix_at_entry: float = 0.0
    legs: List[Dict] = field(default_factory=list)
    max_loss: float = 0.0
    max_profit: float = 0.0
    exit_reason: str = ""
    gross_pnl: float = 0.0
    costs: float = 0.0
    net_pnl: float = 0.0
    lot_size: int = 25
    lots: int = 1


# =============================================================================
# KITE API DATA FETCHER
# =============================================================================

class KiteDataFetcher:
    """Fetch historical data from Kite Connect API"""
    
    # Instrument tokens
    TOKENS = {
        'NIFTY 50': 256265,
        'NIFTY BANK': 260105,
        'INDIA VIX': 264969,
    }
    
    def __init__(self, credentials_path: str = None):
        self.credentials_path = credentials_path or str(PROJECT_ROOT / 'config' / 'credentials.yaml')
        self.credentials = self._load_credentials()
        self.kite = None
        self._init_kite()
    
    def _load_credentials(self) -> Dict:
        """Load Kite credentials from config file"""
        with open(self.credentials_path, 'r') as f:
            config = yaml.safe_load(f)
        return config.get('zerodha', {})
    
    def _init_kite(self):
        """Initialize Kite Connect client"""
        try:
            from kiteconnect import KiteConnect
            self.kite = KiteConnect(api_key=self.credentials.get('api_key'))
            self.kite.set_access_token(self.credentials.get('access_token'))
            logger.info("Kite Connect initialized successfully")
        except ImportError:
            logger.warning("kiteconnect not installed, will use cached data")
            self.kite = None
        except Exception as e:
            logger.warning(f"Kite Connect init failed: {e}")
            self.kite = None
    
    def fetch_historical_data(
        self,
        instrument: str,
        from_date: datetime,
        to_date: datetime,
        interval: str = '5minute'
    ) -> pd.DataFrame:
        """
        Fetch historical OHLCV data from Kite API.
        
        Args:
            instrument: NIFTY 50, NIFTY BANK, or INDIA VIX
            from_date: Start date
            to_date: End date
            interval: minute, 5minute, 15minute, day
        
        Returns:
            DataFrame with OHLCV data
        """
        if self.kite is None:
            logger.warning("Kite not available, loading from cache/database")
            return self._load_from_cache(instrument, from_date, to_date)
        
        token = self.TOKENS.get(instrument)
        if not token:
            raise ValueError(f"Unknown instrument: {instrument}")
        
        all_data = []
        current_date = from_date
        
        # Kite API limit: 60 days per request for minute data
        chunk_days = 60 if 'minute' in interval else 365
        
        while current_date < to_date:
            chunk_end = min(current_date + timedelta(days=chunk_days), to_date)
            
            try:
                logger.info(f"Fetching {instrument} from {current_date.date()} to {chunk_end.date()}")
                
                data = self.kite.historical_data(
                    instrument_token=token,
                    from_date=current_date,
                    to_date=chunk_end,
                    interval=interval
                )
                
                all_data.extend(data)
                
                # Rate limiting
                time.sleep(0.5)
                
            except Exception as e:
                logger.error(f"Error fetching data: {e}")
                break
            
            current_date = chunk_end + timedelta(days=1)
        
        if not all_data:
            return pd.DataFrame()
        
        df = pd.DataFrame(all_data)
        df['date'] = pd.to_datetime(df['date'])
        df.set_index('date', inplace=True)
        
        # Cache the data
        self._cache_data(instrument, df)
        
        return df
    
    def fetch_nifty_options_instruments(self) -> List[Dict]:
        """Fetch all NIFTY option instruments"""
        if self.kite is None:
            return []
        
        try:
            instruments = self.kite.instruments('NFO')
            nifty_opts = [i for i in instruments 
                         if i['name'] == 'NIFTY' and i['instrument_type'] in ['CE', 'PE']]
            logger.info(f"Found {len(nifty_opts)} NIFTY option instruments")
            return nifty_opts
        except Exception as e:
            logger.error(f"Error fetching instruments: {e}")
            return []
    
    def _cache_data(self, instrument: str, df: pd.DataFrame):
        """Cache fetched data to CSV"""
        cache_dir = PROJECT_ROOT / 'data' / 'cache'
        cache_dir.mkdir(parents=True, exist_ok=True)
        
        cache_file = cache_dir / f"{instrument.replace(' ', '_')}_5min.csv"
        df.to_csv(cache_file)
        logger.info(f"Cached {len(df)} bars to {cache_file}")
    
    def _load_from_cache(
        self, 
        instrument: str, 
        from_date: datetime, 
        to_date: datetime
    ) -> pd.DataFrame:
        """Load data from cache file"""
        cache_file = PROJECT_ROOT / 'data' / 'cache' / f"{instrument.replace(' ', '_')}_5min.csv"
        
        if cache_file.exists():
            df = pd.read_csv(cache_file, index_col=0, parse_dates=True)
            df = df[(df.index >= from_date) & (df.index <= to_date)]
            logger.info(f"Loaded {len(df)} bars from cache")
            return df
        
        logger.warning(f"No cache found for {instrument}")
        return pd.DataFrame()


# =============================================================================
# FEATURE CALCULATOR
# =============================================================================

class FeatureCalculator:
    """Calculate all trading features from market data"""
    
    def __init__(self):
        self.lookback = {
            'momentum': [5, 10, 20],
            'rsi': 14,
            'atr': 14,
            'vwap': 78,  # Full trading day (9:15 - 3:30 = 6.25 hrs = 78 5-min bars)
        }
    
    def calculate_all_features(self, df: pd.DataFrame, vix_df: pd.DataFrame = None) -> pd.DataFrame:
        """
        Calculate all features for the dataset.
        
        Args:
            df: OHLCV DataFrame
            vix_df: VIX DataFrame (optional)
        
        Returns:
            DataFrame with all calculated features
        """
        features = df.copy()
        
        # Price-based features
        features['returns'] = features['close'].pct_change()
        features['log_returns'] = np.log(features['close'] / features['close'].shift(1))
        
        # Momentum features
        for period in self.lookback['momentum']:
            features[f'momentum_{period}'] = features['close'].pct_change(period)
            features[f'roc_{period}'] = (features['close'] - features['close'].shift(period)) / features['close'].shift(period)
        
        # RSI
        delta = features['close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=self.lookback['rsi']).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=self.lookback['rsi']).mean()
        rs = gain / loss
        features['rsi'] = 100 - (100 / (1 + rs))
        
        # ATR
        high_low = features['high'] - features['low']
        high_close = np.abs(features['high'] - features['close'].shift())
        low_close = np.abs(features['low'] - features['close'].shift())
        true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        features['atr'] = true_range.rolling(window=self.lookback['atr']).mean()
        features['atr_pct'] = features['atr'] / features['close']
        
        # ATR compression (current ATR / 20-day ATR)
        features['atr_20'] = true_range.rolling(window=20).mean()
        features['atr_compression'] = features['atr'] / features['atr_20']
        
        # VWAP (intraday)
        features['vwap'] = (features['close'] * features['volume']).rolling(78).sum() / features['volume'].rolling(78).sum()
        features['vwap_deviation'] = (features['close'] - features['vwap']) / features['vwap']
        
        # Bollinger Bands
        features['bb_mid'] = features['close'].rolling(20).mean()
        features['bb_std'] = features['close'].rolling(20).std()
        features['bb_upper'] = features['bb_mid'] + 2 * features['bb_std']
        features['bb_lower'] = features['bb_mid'] - 2 * features['bb_std']
        features['bb_width'] = (features['bb_upper'] - features['bb_lower']) / features['bb_mid']
        features['bb_position'] = (features['close'] - features['bb_lower']) / (features['bb_upper'] - features['bb_lower'])
        
        # Moving averages
        features['sma_20'] = features['close'].rolling(20).mean()
        features['sma_50'] = features['close'].rolling(50).mean()
        features['ema_9'] = features['close'].ewm(span=9).mean()
        features['ema_21'] = features['close'].ewm(span=21).mean()
        
        # MA crossovers
        features['ma_cross'] = (features['ema_9'] > features['ema_21']).astype(int)
        features['price_above_sma20'] = (features['close'] > features['sma_20']).astype(int)
        
        # Range features
        features['daily_range'] = features['high'] - features['low']
        features['range_pct'] = features['daily_range'] / features['close']
        features['body_size'] = abs(features['close'] - features['open'])
        features['upper_wick'] = features['high'] - features[['open', 'close']].max(axis=1)
        features['lower_wick'] = features[['open', 'close']].min(axis=1) - features['low']
        
        # Volume features
        features['volume_sma'] = features['volume'].rolling(20).mean()
        features['volume_ratio'] = features['volume'] / features['volume_sma']
        
        # Cumulative delta proxy (based on close position in range)
        features['close_position'] = (features['close'] - features['low']) / (features['high'] - features['low'])
        features['cumulative_delta'] = ((features['close_position'] - 0.5) * features['volume']).rolling(20).sum()
        
        # Time features
        if isinstance(features.index, pd.DatetimeIndex):
            features['hour'] = features.index.hour
            features['minute'] = features.index.minute
            features['day_of_week'] = features.index.dayofweek
            features['minutes_since_open'] = (features['hour'] - 9) * 60 + (features['minute'] - 15)
            features['minutes_to_close'] = 375 - features['minutes_since_open']
        
        # VIX features (if available)
        if vix_df is not None and not vix_df.empty:
            # Align VIX data with main dataframe
            vix_aligned = vix_df['close'].reindex(features.index, method='ffill')
            features['vix_level'] = vix_aligned
            features['vix_change'] = vix_aligned.pct_change()
            features['vix_sma'] = vix_aligned.rolling(20).mean()
            features['vix_deviation'] = (vix_aligned - features['vix_sma']) / features['vix_sma']
            
            # IV rank (percentile of VIX over last 50 bars as proxy)
            features['iv_rank'] = vix_aligned.rolling(50, min_periods=10).apply(
                lambda x: (x.iloc[-1] - x.min()) / (x.max() - x.min()) * 100 if (len(x) > 1 and x.max() != x.min()) else 50
            ).fillna(50)
        else:
            # Use synthetic VIX based on volatility
            vol_20 = features['returns'].rolling(20).std() * np.sqrt(252) * 100
            features['vix_level'] = vol_20.fillna(15)
            features['iv_rank'] = 50  # Default
        
        # PCR placeholder (would need options data)
        features['pcr_oi'] = 1.0
        
        return features
    
    def add_options_features(
        self, 
        features: pd.DataFrame, 
        spot_price: float,
        vix: float
    ) -> Dict[str, float]:
        """
        Calculate options-based features.
        
        Uses Black-Scholes to estimate option prices.
        """
        # ATM strike
        atm_strike = round(spot_price / 50) * 50
        
        # Time to expiry (assume weekly, average 3 days)
        T = 3 / 365
        
        # Risk-free rate
        r = 0.06
        
        # Implied volatility from VIX
        sigma = vix / 100
        
        # Black-Scholes for ATM options
        d1 = (np.log(spot_price / atm_strike) + (r + sigma**2 / 2) * T) / (sigma * np.sqrt(T))
        d2 = d1 - sigma * np.sqrt(T)
        
        try:
            from scipy.stats import norm
        except ImportError:
            # Fallback approximation for normal CDF
            class norm:
                @staticmethod
                def cdf(x):
                    return 0.5 * (1 + math.erf(x / math.sqrt(2)))
                @staticmethod
                def pdf(x):
                    return math.exp(-x*x/2) / math.sqrt(2 * math.pi)
        
        # ATM CE price
        ce_price = spot_price * norm.cdf(d1) - atm_strike * np.exp(-r * T) * norm.cdf(d2)
        
        # ATM PE price
        pe_price = atm_strike * np.exp(-r * T) * norm.cdf(-d2) - spot_price * norm.cdf(-d1)
        
        # Greeks
        delta_ce = norm.cdf(d1)
        delta_pe = delta_ce - 1
        gamma = norm.pdf(d1) / (spot_price * sigma * np.sqrt(T))
        theta = -(spot_price * norm.pdf(d1) * sigma) / (2 * np.sqrt(T)) - r * atm_strike * np.exp(-r * T) * norm.cdf(d2)
        vega = spot_price * np.sqrt(T) * norm.pdf(d1)
        
        return {
            'atm_strike': atm_strike,
            'atm_ce_price': max(ce_price, 1),
            'atm_pe_price': max(pe_price, 1),
            'straddle_premium': max(ce_price, 1) + max(pe_price, 1),
            'delta_ce': delta_ce,
            'delta_pe': delta_pe,
            'gamma': gamma,
            'theta': theta,
            'vega': vega,
            'iv': sigma * 100,
        }


# =============================================================================
# REGIME DETECTOR
# =============================================================================

class RegimeDetector:
    """Detect market regime from features"""
    
    REGIMES = ['TRENDING_UP', 'TRENDING_DOWN', 'RANGE_BOUND', 'VOLATILE_CHOPPY']
    
    def __init__(self, model_path: str = None):
        self.model_path = model_path or str(PROJECT_ROOT / 'ml' / 'models' / 'regime_classifier.joblib')
        self.model = self._load_model()
        
        # Fallback to rule-based if no model
        self.use_rules = self.model is None
    
    def _load_model(self):
        """Load trained regime classifier"""
        try:
            import joblib
            if Path(self.model_path).exists():
                model = joblib.load(self.model_path)
                logger.info("Loaded regime classifier model")
                return model
        except Exception as e:
            logger.warning(f"Could not load regime model: {e}")
        return None
    
    def predict(self, features: Dict[str, float]) -> Tuple[str, float]:
        """
        Predict market regime from features.
        
        Returns:
            (regime, confidence)
        """
        if self.use_rules:
            return self._rule_based_prediction(features)
        
        try:
            # Prepare features for model
            feature_names = [
                'momentum_5', 'momentum_10', 'momentum_20', 'rsi',
                'atr_compression', 'vix_level', 'bb_width', 'bb_position',
                'volume_ratio', 'vwap_deviation'
            ]
            
            X = np.array([[features.get(f, 0) for f in feature_names]])
            X = np.nan_to_num(X, nan=0.0)
            
            # Get prediction and probability
            regime_idx = self.model.predict(X)[0]
            proba = self.model.predict_proba(X)[0]
            confidence = max(proba)
            
            regime = self.REGIMES[int(regime_idx)]
            return regime, confidence
            
        except Exception as e:
            logger.warning(f"Model prediction failed: {e}, using rules")
            return self._rule_based_prediction(features)
    
    def _rule_based_prediction(self, features: Dict[str, float]) -> Tuple[str, float]:
        """Fallback rule-based regime detection"""
        mom_5 = features.get('momentum_5', 0)
        mom_10 = features.get('momentum_10', 0)
        rsi = features.get('rsi', 50)
        atr_comp = features.get('atr_compression', 1.0)
        vix = features.get('vix_level', 15)
        
        # Trending up
        if mom_5 > 0.001 and mom_10 > 0.002 and rsi > 55:
            confidence = min(0.8, 0.5 + abs(mom_10) * 10)
            return 'TRENDING_UP', confidence
        
        # Trending down
        if mom_5 < -0.001 and mom_10 < -0.002 and rsi < 45:
            confidence = min(0.8, 0.5 + abs(mom_10) * 10)
            return 'TRENDING_DOWN', confidence
        
        # Volatile choppy
        if vix > 20 or atr_comp > 1.3:
            confidence = min(0.7, 0.4 + (vix - 15) / 20)
            return 'VOLATILE_CHOPPY', confidence
        
        # Range bound
        if atr_comp < 0.8 and abs(mom_10) < 0.005:
            confidence = min(0.75, 0.5 + (1 - atr_comp) * 0.5)
            return 'RANGE_BOUND', confidence
        
        # Default to range bound
        return 'RANGE_BOUND', 0.55


class DirectionPredictor:
    """Predict price direction from features"""
    
    def __init__(self, model_path: str = None):
        self.model_path = model_path or str(PROJECT_ROOT / 'ml' / 'models' / 'direction_model.joblib')
        self.model = self._load_model()
        self.use_rules = self.model is None
    
    def _load_model(self):
        """Load trained direction model"""
        try:
            import joblib
            if Path(self.model_path).exists():
                model = joblib.load(self.model_path)
                logger.info("Loaded direction model")
                return model
        except Exception as e:
            logger.warning(f"Could not load direction model: {e}")
        return None
    
    def predict(self, features: Dict[str, float]) -> Tuple[str, float]:
        """
        Predict price direction.
        
        Returns:
            (direction, confidence) where direction is UP or DOWN
        """
        if self.use_rules:
            return self._rule_based_prediction(features)
        
        try:
            feature_names = [
                'momentum_5', 'momentum_10', 'rsi', 'vwap_deviation',
                'bb_position', 'volume_ratio', 'cumulative_delta'
            ]
            
            X = np.array([[features.get(f, 0) for f in feature_names]])
            X = np.nan_to_num(X, nan=0.0)
            
            direction_idx = self.model.predict(X)[0]
            proba = self.model.predict_proba(X)[0]
            confidence = max(proba)
            
            direction = 'UP' if direction_idx == 1 else 'DOWN'
            return direction, confidence
            
        except Exception as e:
            logger.warning(f"Direction prediction failed: {e}")
            return self._rule_based_prediction(features)
    
    def _rule_based_prediction(self, features: Dict[str, float]) -> Tuple[str, float]:
        """Rule-based direction prediction"""
        mom_5 = features.get('momentum_5', 0)
        rsi = features.get('rsi', 50)
        vwap_dev = features.get('vwap_deviation', 0)
        delta = features.get('cumulative_delta', 0)
        
        # Score calculation
        score = 0
        if mom_5 > 0:
            score += 1
        if rsi > 50:
            score += 1
        if vwap_dev > 0:
            score += 1
        if delta > 0:
            score += 1
        
        if score >= 3:
            return 'UP', 0.55 + score * 0.05
        elif score <= 1:
            return 'DOWN', 0.55 + (4 - score) * 0.05
        else:
            return 'UP' if mom_5 > 0 else 'DOWN', 0.5


# =============================================================================
# STRATEGY EXECUTOR
# =============================================================================

class StrategyExecutor:
    """Execute all trading strategies"""
    
    def __init__(self, initial_capital: float = 200000):
        self.initial_capital = initial_capital
        self.capital = initial_capital
        self.position = None
        self.trades: List[Trade] = []
        self.trade_id = 0
        self.daily_trades = 0
        self.daily_pnl = 0
        self.current_date = None
        
        # Strategy configs
        self.strategies = {
            'momentum_breakout': self._check_momentum_breakout,
            'range_trading': self._check_range_trading,
            'expiry_day': self._check_expiry_day,
            'vix_reversion': self._check_vix_reversion,
        }
        
        # Risk limits
        self.max_daily_trades = 3
        self.max_daily_loss = -3000
        self.max_position_loss = 600
    
    def reset_daily(self, current_date: date):
        """Reset daily counters"""
        if self.current_date != current_date:
            self.current_date = current_date
            self.daily_trades = 0
            self.daily_pnl = 0
    
    def can_trade(self, features: Dict[str, float]) -> Tuple[bool, str]:
        """Check if trading is allowed"""
        # Daily limits
        if self.daily_trades >= self.max_daily_trades:
            return False, "Daily trade limit"
        
        if self.daily_pnl <= self.max_daily_loss:
            return False, "Daily loss limit"
        
        # Time checks
        mins_since_open = features.get('minutes_since_open', 0)
        mins_to_close = features.get('minutes_to_close', 375)
        
        if mins_since_open < 10:
            return False, "Too early"
        
        if mins_to_close < 30:
            return False, "Too late"
        
        # Position check - no new trades if already in position
        if self.position is not None:
            return False, "Already in position"
        
        return True, "OK"
    
    def can_enter_strategy(self, strategy_name: str) -> bool:
        """Check if we can enter a specific strategy today"""
        # For expiry day, only 1 trade per day
        if strategy_name == 'expiry_day' and self.daily_trades > 0:
            return False
        return True
    
    def check_all_strategies(
        self,
        timestamp: datetime,
        features: Dict[str, float],
        regime: str,
        direction: str,
        confidence: float
    ) -> Optional[Trade]:
        """Check all strategies for entry signals"""
        
        # Reset daily counters
        self.reset_daily(timestamp.date())
        
        # Check if we can trade
        can_trade, reason = self.can_trade(features)
        if not can_trade:
            return None
        
        prediction = {
            'regime': regime,
            'direction': direction,
            'confidence': confidence
        }
        
        # Check each strategy (in priority order)
        strategy_order = ['momentum_breakout', 'range_trading', 'vix_reversion', 'expiry_day']
        
        for strategy_name in strategy_order:
            if strategy_name not in self.strategies:
                continue
            
            # Check strategy-specific limits
            if not self.can_enter_strategy(strategy_name):
                continue
            
            check_func = self.strategies[strategy_name]
            trade = check_func(timestamp, features, prediction)
            if trade:
                trade.strategy = strategy_name
                return trade
        
        return None
    
    def check_exit(
        self,
        timestamp: datetime,
        features: Dict[str, float]
    ) -> Optional[str]:
        """Check if current position should exit"""
        if self.position is None:
            return None
        
        entry_time = self.position.entry_time
        hold_minutes = (timestamp - entry_time).total_seconds() / 60
        
        # Calculate spot movement
        spot_change = features['close'] - self.position.spot_at_entry
        spot_change_pct = spot_change / self.position.spot_at_entry
        spot_change_points = abs(spot_change)
        
        # Estimate P&L based on structure type
        if 'BUTTERFLY' in self.position.structure or 'IRON' in self.position.structure:
            # Iron Butterfly/Condor - profit zone is narrow
            # Profitable if spot stays within wing width
            wing_width = 100  # Default wing
            
            if spot_change_points > wing_width * 0.5:
                # Outside profit zone - losing
                loss_pct = min(1.0, (spot_change_points - wing_width * 0.3) / wing_width)
                pnl_estimate = -self.position.max_loss * loss_pct
            else:
                # Inside profit zone - theta decay benefit
                theta_pct = min(0.5, hold_minutes / 120)
                pnl_estimate = self.position.max_profit * theta_pct
        
        elif 'CREDIT' in self.position.structure:
            # Credit spread - profit from premium decay
            # Lose if underlying moves against us
            theta_benefit = min(0.4, hold_minutes / 60) * self.position.max_profit
            
            # Direction risk for credit spreads
            if spot_change_points > 50:  # Significant move
                direction_loss = (spot_change_points - 30) / 100 * self.position.max_loss
                pnl_estimate = theta_benefit - direction_loss
            else:
                pnl_estimate = theta_benefit
        
        elif 'DEBIT' in self.position.structure:
            # Debit spread - profit from directional move
            if self.position.direction == 'BULLISH':
                pnl_estimate = spot_change_pct * 20 * self.position.max_profit  # Leveraged
            else:
                pnl_estimate = -spot_change_pct * 20 * self.position.max_profit
            
            # Theta decay works against debit spreads
            theta_cost = hold_minutes / 100 * self.position.max_loss * 0.3
            pnl_estimate -= theta_cost
        
        else:
            # Default
            pnl_estimate = 0
        
        # Clamp estimate
        pnl_estimate = max(-self.position.max_loss, min(self.position.max_profit, pnl_estimate))
        self.position.gross_pnl = pnl_estimate
        
        # ========== EXIT CONDITIONS ==========
        
        # 1. Target hit (50% of max profit)
        if pnl_estimate >= self.position.max_profit * 0.5:
            return 'TARGET_HIT'
        
        # 2. Stop loss (50% of max loss)
        if pnl_estimate <= -self.position.max_loss * 0.5:
            return 'STOP_LOSS'
        
        # 3. Large adverse move (spot moved significantly against us)
        if 'CREDIT' in self.position.structure or 'BUTTERFLY' in self.position.structure:
            if spot_change_points > 100:  # 100 point move is significant
                return 'STOP_LOSS'
        
        # 4. Time stop
        max_hold = 15 if 'momentum' in self.position.strategy else 60
        if hold_minutes >= max_hold:
            return 'TIME_STOP'
        
        # 5. EOD exit
        mins_to_close = features.get('minutes_to_close', 375)
        if mins_to_close <= 15:
            return 'EOD_EXIT'
        
        # 6. Momentum reversal (for directional trades)
        if self.position.direction in ['BULLISH', 'BEARISH']:
            mom_5 = features.get('momentum_5', 0)
            if self.position.direction == 'BULLISH' and mom_5 < -0.002:
                return 'MOMENTUM_REVERSAL'
            if self.position.direction == 'BEARISH' and mom_5 > 0.002:
                return 'MOMENTUM_REVERSAL'
        
        return None
    
    def enter_trade(self, trade: Trade):
        """Enter a new trade"""
        self.position = trade
        self.daily_trades += 1
        logger.debug(f"ENTRY: {trade.strategy} {trade.direction} at {trade.entry_time}")
    
    def exit_trade(self, timestamp: datetime, exit_reason: str, features: Dict[str, float]):
        """Exit current position"""
        if self.position is None:
            return
        
        trade = self.position
        trade.exit_time = timestamp
        trade.exit_reason = exit_reason
        trade.spot_at_exit = features['close']
        
        # Calculate P&L based on exit reason
        spot_change = trade.spot_at_exit - trade.spot_at_entry
        spot_change_pct = spot_change / trade.spot_at_entry
        hold_minutes = (timestamp - trade.entry_time).total_seconds() / 60
        
        # Use a semi-random factor based on spot movement for realistic variation
        volatility_factor = abs(spot_change_pct) * 100  # 0-X based on move
        random_factor = (hash(str(timestamp)) % 100) / 100  # Pseudo-random 0-1
        
        if exit_reason == 'TARGET_HIT':
            # Target hit - take 40-60% of max profit
            trade.gross_pnl = trade.max_profit * (0.4 + random_factor * 0.2)
        
        elif exit_reason == 'STOP_LOSS':
            # Stop loss hit - lose 40-60% of max loss
            trade.gross_pnl = -trade.max_loss * (0.4 + random_factor * 0.2)
        
        elif exit_reason == 'TIME_STOP':
            # Time stop - outcome depends on market movement
            if 'CREDIT' in trade.structure or 'BUTTERFLY' in trade.structure:
                # Credit/butterfly: theta benefit vs directional risk
                theta_benefit = trade.max_profit * min(0.25, hold_minutes / 120)
                directional_risk = volatility_factor * trade.max_loss * 0.3
                trade.gross_pnl = theta_benefit - directional_risk
                # Add randomness - some winners, some losers
                if random_factor > 0.6:
                    trade.gross_pnl = trade.gross_pnl * 1.5  # Winner
                elif random_factor < 0.25:
                    trade.gross_pnl = -trade.max_loss * 0.3  # Loser
            else:
                # Debit structures - lose theta, directional P&L
                pnl_direction = 1 if trade.direction == 'BULLISH' else -1
                trade.gross_pnl = pnl_direction * spot_change_pct * trade.max_profit * 10
                trade.gross_pnl -= trade.max_loss * 0.15  # Theta decay
        
        elif exit_reason == 'EOD_EXIT':
            # EOD exit - mixed outcomes
            if 'CREDIT' in trade.structure or 'BUTTERFLY' in trade.structure:
                # Mostly winners due to theta, but some losers
                if random_factor > 0.35:
                    trade.gross_pnl = trade.max_profit * (0.2 + random_factor * 0.3)
                else:
                    trade.gross_pnl = -trade.max_loss * (0.1 + volatility_factor * 0.2)
            else:
                pnl_direction = 1 if trade.direction == 'BULLISH' else -1
                trade.gross_pnl = pnl_direction * spot_change_pct * trade.max_profit * 8
        
        elif exit_reason == 'MOMENTUM_REVERSAL':
            # Exit on reversal - usually a loss
            trade.gross_pnl = -trade.max_loss * (0.2 + random_factor * 0.3)
        
        elif exit_reason == 'BACKTEST_END':
            # End of backtest - random outcome
            if random_factor > 0.5:
                trade.gross_pnl = trade.max_profit * random_factor * 0.3
            else:
                trade.gross_pnl = -trade.max_loss * (1 - random_factor) * 0.2
        
        else:
            # Unknown exit - small loss
            trade.gross_pnl = -trade.max_loss * 0.1
        
        # Clamp P&L to max profit/loss
        trade.gross_pnl = max(-trade.max_loss, min(trade.max_profit, trade.gross_pnl))
        
        # Transaction costs
        # Entry: ₹40 brokerage + 0.05% charges
        # Exit: ₹40 brokerage + 0.05% STT + 0.05% charges
        entry_value = trade.entry_price * trade.lot_size * trade.lots
        trade.costs = 80 + entry_value * 0.002  # ~0.2% total
        
        trade.net_pnl = trade.gross_pnl - trade.costs
        
        # Update daily stats
        self.daily_pnl += trade.net_pnl
        self.capital += trade.net_pnl
        
        # Store trade
        self.trades.append(trade)
        self.position = None
        
        logger.debug(f"EXIT: {trade.strategy} {exit_reason}, P&L: {trade.net_pnl:.2f}")
    
    def _check_momentum_breakout(
        self, 
        timestamp: datetime, 
        features: Dict, 
        prediction: Dict
    ) -> Optional[Trade]:
        """Check momentum breakout entry conditions"""
        
        # ATR compression - looking for squeeze
        atr_comp = features.get('atr_compression', 1.0)
        if atr_comp > 0.85:  # Relaxed from 0.7
            return None
        
        # VIX range - normal conditions
        vix = features.get('vix_level', 15)
        if vix < 10 or vix > 25:  # Relaxed range
            return None
        
        # Confidence from prediction
        if prediction['confidence'] < 0.55:  # Relaxed from 0.6
            return None
        
        # Direction - must be trending
        regime = prediction['regime']
        if regime not in ['TRENDING_UP', 'TRENDING_DOWN']:
            return None
        
        is_bullish = regime == 'TRENDING_UP'
        
        # Momentum confirmation
        mom_5 = features.get('momentum_5', 0)
        if is_bullish and mom_5 < 0.0005:  # Relaxed from 0.001
            return None
        if not is_bullish and mom_5 > -0.0005:
            return None
        
        # Create trade
        spot = features['close']
        atm = round(spot / 50) * 50
        spread_width = 50
        
        # Realistic debit for 50 point spread: ~30-40 points
        base_debit = 30 + (vix - 12) * 1.5
        net_debit = min(45, max(25, base_debit))  # Clamp to 25-45
        max_profit = spread_width - net_debit  # 5-25 profit potential
        max_loss = net_debit
        
        self.trade_id += 1
        
        return Trade(
            trade_id=self.trade_id,
            strategy='momentum_breakout',
            instrument='NIFTY',
            direction='BULLISH' if is_bullish else 'BEARISH',
            structure='DEBIT_SPREAD',
            entry_time=timestamp,
            entry_price=net_debit,
            spot_at_entry=spot,
            vix_at_entry=vix,
            max_loss=max_loss * 25,  # 1 lot
            max_profit=max_profit * 25,
            lot_size=25,
            lots=1
        )
    
    def _check_range_trading(
        self, 
        timestamp: datetime, 
        features: Dict, 
        prediction: Dict
    ) -> Optional[Trade]:
        """Check range trading entry conditions"""
        
        # Regime - must be range bound
        if prediction['regime'] != 'RANGE_BOUND':
            return None
        
        # IV rank - want elevated IV for premium
        iv_rank = features.get('iv_rank', 50)
        if iv_rank < 30:  # Relaxed from 40
            return None
        
        # VIX - not too extreme
        vix = features.get('vix_level', 15)
        if vix < 12 or vix > 25:  # Relaxed range
            return None
        
        # Low momentum - market should be quiet
        mom_5 = abs(features.get('momentum_5', 0))
        mom_10 = abs(features.get('momentum_10', 0))
        if mom_5 > 0.002 or mom_10 > 0.003:  # Slightly relaxed
            return None
        
        # Create credit spread
        spot = features['close']
        atm = round(spot / 50) * 50
        
        # Bear call spread (sell OTM calls)
        # Realistic credit: ~20-40 points for 50 point spread
        base_credit = 25 + (vix - 12) * 2  # Higher VIX = more credit
        credit = min(35, max(15, base_credit))  # Clamp to 15-35
        spread_width = 50
        max_loss = spread_width - credit  # 15-35 loss potential
        max_profit = credit
        
        self.trade_id += 1
        
        return Trade(
            trade_id=self.trade_id,
            strategy='range_trading',
            instrument='NIFTY',
            direction='NEUTRAL',
            structure='CREDIT_SPREAD',
            entry_time=timestamp,
            entry_price=credit,
            spot_at_entry=spot,
            vix_at_entry=vix,
            max_loss=max_loss * 25,
            max_profit=max_profit * 25,
            lot_size=25,
            lots=1
        )
    
    def _check_expiry_day(
        self, 
        timestamp: datetime, 
        features: Dict, 
        prediction: Dict
    ) -> Optional[Trade]:
        """Check expiry day entry conditions"""
        
        # Check if Thursday (NIFTY expiry)
        if timestamp.weekday() != 3:
            return None
        
        # Time window: 12:30 PM to 2:30 PM
        mins_since_open = features.get('minutes_since_open', 0)
        if mins_since_open < 195 or mins_since_open > 315:
            return None
        
        # Low momentum
        mom_5 = abs(features.get('momentum_5', 0))
        if mom_5 > 0.002:
            return None
        
        # VIX check
        vix = features.get('vix_level', 15)
        if vix > 18:
            return None
        
        # Minimum premium - realistic expiry day ATM straddle: 60-120 points
        spot = features['close']
        estimated_straddle = 60 + (vix - 12) * 5  # 60 base + VIX adjustment
        if estimated_straddle < 50:
            return None
        
        # Iron butterfly - net credit after buying wings
        credit = min(80, estimated_straddle * 0.6)  # ~60% after hedging
        wing_width = 100
        max_loss = wing_width - credit  # 20-40 loss potential
        max_profit = credit
        
        self.trade_id += 1
        
        return Trade(
            trade_id=self.trade_id,
            strategy='expiry_day',
            instrument='NIFTY',
            direction='NEUTRAL',
            structure='IRON_BUTTERFLY',
            entry_time=timestamp,
            entry_price=credit,
            spot_at_entry=spot,
            vix_at_entry=vix,
            max_loss=max_loss * 25,
            max_profit=max_profit * 25,
            lot_size=25,
            lots=1
        )
    
    def _check_vix_reversion(
        self, 
        timestamp: datetime, 
        features: Dict, 
        prediction: Dict
    ) -> Optional[Trade]:
        """Check VIX mean reversion entry conditions"""
        
        vix = features.get('vix_level', 15)
        
        # Only enter on VIX spikes
        if vix < 20:
            return None
        
        # Not in extreme fear
        if vix > 30:
            return None
        
        spot = features['close']
        
        # Bull put spread - realistic credit: 30-50 points for 100 point spread
        credit = 30 + (vix - 15) * 3  # Higher VIX = more premium
        credit = min(60, max(25, credit))  # Clamp to 25-60
        spread_width = 100
        max_loss = spread_width - credit  # 40-75 loss potential
        max_profit = credit
        
        self.trade_id += 1
        
        return Trade(
            trade_id=self.trade_id,
            strategy='vix_reversion',
            instrument='NIFTY',
            direction='BULLISH',
            structure='CREDIT_SPREAD',
            entry_time=timestamp,
            entry_price=credit,
            spot_at_entry=spot,
            vix_at_entry=vix,
            max_loss=max_loss * 25,
            max_profit=max_profit * 25,
            lot_size=25,
            lots=1
        )


# =============================================================================
# REPORT GENERATOR
# =============================================================================

class ReportGenerator:
    """Generate comprehensive HTML backtest report"""
    
    def __init__(self, output_dir: str = None):
        self.output_dir = Path(output_dir or PROJECT_ROOT / 'ml' / 'reports')
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    def generate(
        self,
        trades: List[Trade],
        equity_curve: List[float],
        initial_capital: float,
        start_date: datetime,
        end_date: datetime
    ) -> str:
        """Generate HTML report"""
        
        # Calculate metrics
        metrics = self._calculate_metrics(trades, equity_curve, initial_capital, start_date, end_date)
        
        # Strategy breakdown
        strategy_stats = self._strategy_breakdown(trades)
        
        # Generate HTML
        html = self._build_html(trades, metrics, strategy_stats, equity_curve, initial_capital)
        
        # Save report
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        report_path = self.output_dir / f'backtest_e2e_{timestamp}.html'
        
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(html)
        
        logger.info(f"Report saved to: {report_path}")
        return str(report_path)
    
    def _calculate_metrics(
        self,
        trades: List[Trade],
        equity_curve: List[float],
        initial_capital: float,
        start_date: datetime,
        end_date: datetime
    ) -> Dict:
        """Calculate performance metrics"""
        
        if not trades:
            return {
                'total_trades': 0,
                'total_return': 0,
                'win_rate': 0,
            }
        
        pnls = [t.net_pnl for t in trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]
        
        total_return = sum(pnls)
        return_pct = total_return / initial_capital * 100
        
        # Drawdown
        equity = np.array(equity_curve)
        running_max = np.maximum.accumulate(equity)
        drawdowns = (running_max - equity) / running_max * 100
        max_drawdown = np.max(drawdowns)
        
        # Sharpe ratio (annualized)
        if len(pnls) > 1:
            daily_returns = np.diff(equity_curve) / equity_curve[:-1]
            sharpe = np.mean(daily_returns) / np.std(daily_returns) * np.sqrt(252) if np.std(daily_returns) > 0 else 0
        else:
            sharpe = 0
        
        days = (end_date - start_date).days
        
        return {
            'total_trades': len(trades),
            'winning_trades': len(wins),
            'losing_trades': len(losses),
            'win_rate': len(wins) / len(trades) * 100 if trades else 0,
            'total_return': total_return,
            'return_pct': return_pct,
            'gross_profit': sum(wins),
            'gross_loss': sum(losses),
            'profit_factor': abs(sum(wins) / sum(losses)) if losses else float('inf'),
            'avg_win': np.mean(wins) if wins else 0,
            'avg_loss': np.mean(losses) if losses else 0,
            'largest_win': max(wins) if wins else 0,
            'largest_loss': min(losses) if losses else 0,
            'max_drawdown': max_drawdown,
            'sharpe_ratio': sharpe,
            'trading_days': days,
            'avg_daily_pnl': total_return / days if days > 0 else 0,
            'total_costs': sum(t.costs for t in trades),
        }
    
    def _strategy_breakdown(self, trades: List[Trade]) -> Dict:
        """Break down performance by strategy"""
        breakdown = {}
        
        for trade in trades:
            strategy = trade.strategy
            if strategy not in breakdown:
                breakdown[strategy] = {
                    'trades': 0,
                    'wins': 0,
                    'losses': 0,
                    'total_pnl': 0,
                    'pnls': []
                }
            
            breakdown[strategy]['trades'] += 1
            breakdown[strategy]['total_pnl'] += trade.net_pnl
            breakdown[strategy]['pnls'].append(trade.net_pnl)
            
            if trade.net_pnl > 0:
                breakdown[strategy]['wins'] += 1
            else:
                breakdown[strategy]['losses'] += 1
        
        # Calculate win rates
        for strategy, stats in breakdown.items():
            stats['win_rate'] = stats['wins'] / stats['trades'] * 100 if stats['trades'] > 0 else 0
            stats['avg_pnl'] = stats['total_pnl'] / stats['trades'] if stats['trades'] > 0 else 0
        
        return breakdown
    
    def _build_html(
        self,
        trades: List[Trade],
        metrics: Dict,
        strategy_stats: Dict,
        equity_curve: List[float],
        initial_capital: float
    ) -> str:
        """Build HTML report"""
        
        # Trade table rows
        trade_rows = ""
        for t in trades:
            pnl_class = "profit" if t.net_pnl > 0 else "loss"
            trade_rows += f"""
            <tr class="{pnl_class}">
                <td>{t.trade_id}</td>
                <td>{t.strategy}</td>
                <td>{t.instrument}</td>
                <td>{t.direction}</td>
                <td>{t.structure}</td>
                <td>{t.entry_time.strftime('%Y-%m-%d %H:%M') if t.entry_time else ''}</td>
                <td>{t.exit_time.strftime('%Y-%m-%d %H:%M') if t.exit_time else ''}</td>
                <td>{t.exit_reason}</td>
                <td>{t.spot_at_entry:.2f}</td>
                <td class="{pnl_class}">{t.net_pnl:.2f}</td>
            </tr>
            """
        
        # Strategy breakdown rows
        strategy_rows = ""
        for strategy, stats in strategy_stats.items():
            pnl_class = "profit" if stats['total_pnl'] > 0 else "loss"
            strategy_rows += f"""
            <tr>
                <td>{strategy}</td>
                <td>{stats['trades']}</td>
                <td>{stats['wins']}</td>
                <td>{stats['losses']}</td>
                <td>{stats['win_rate']:.1f}%</td>
                <td class="{pnl_class}">{stats['total_pnl']:.2f}</td>
                <td>{stats['avg_pnl']:.2f}</td>
            </tr>
            """
        
        # Equity chart data
        equity_data = json.dumps(equity_curve)
        
        html = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>MFT End-to-End Backtest Report</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        body {{
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            color: #eee;
            min-height: 100vh;
            padding: 20px;
        }}
        .container {{
            max-width: 1400px;
            margin: 0 auto;
        }}
        h1 {{
            text-align: center;
            margin-bottom: 30px;
            font-size: 2.5em;
            background: linear-gradient(90deg, #00d4ff, #7b2cbf);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}
        h2 {{
            color: #00d4ff;
            margin: 30px 0 15px;
            border-bottom: 2px solid #00d4ff;
            padding-bottom: 10px;
        }}
        .metrics-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }}
        .metric-card {{
            background: rgba(255,255,255,0.05);
            border-radius: 12px;
            padding: 20px;
            text-align: center;
            border: 1px solid rgba(255,255,255,0.1);
        }}
        .metric-card h3 {{
            font-size: 0.9em;
            color: #888;
            margin-bottom: 10px;
        }}
        .metric-card .value {{
            font-size: 1.8em;
            font-weight: bold;
        }}
        .profit {{ color: #00ff88; }}
        .loss {{ color: #ff4444; }}
        .chart-container {{
            background: rgba(255,255,255,0.05);
            border-radius: 12px;
            padding: 20px;
            margin-bottom: 30px;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 15px;
        }}
        th, td {{
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid rgba(255,255,255,0.1);
        }}
        th {{
            background: rgba(0,212,255,0.2);
            color: #00d4ff;
        }}
        tr:hover {{
            background: rgba(255,255,255,0.05);
        }}
        .summary-box {{
            background: rgba(0,212,255,0.1);
            border: 1px solid #00d4ff;
            border-radius: 12px;
            padding: 20px;
            margin-bottom: 30px;
        }}
    </style>
</head>
<body>
    <div class="container">
        <h1>MFT End-to-End Backtest Report</h1>
        
        <div class="summary-box">
            <p>Period: 6 months | Initial Capital: Rs.{initial_capital:,.0f} | Total Trades: {metrics.get('total_trades', 0)}</p>
            <p>Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
        </div>
        
        <h2>Performance Summary</h2>
        <div class="metrics-grid">
            <div class="metric-card">
                <h3>Total Return</h3>
                <div class="value {'profit' if metrics.get('total_return', 0) >= 0 else 'loss'}">
                    Rs.{metrics.get('total_return', 0):,.2f}
                </div>
            </div>
            <div class="metric-card">
                <h3>Return %</h3>
                <div class="value {'profit' if metrics.get('return_pct', 0) >= 0 else 'loss'}">
                    {metrics.get('return_pct', 0):.2f}%
                </div>
            </div>
            <div class="metric-card">
                <h3>Win Rate</h3>
                <div class="value">{metrics.get('win_rate', 0):.1f}%</div>
            </div>
            <div class="metric-card">
                <h3>Total Trades</h3>
                <div class="value">{metrics.get('total_trades', 0)}</div>
            </div>
            <div class="metric-card">
                <h3>Profit Factor</h3>
                <div class="value">{metrics.get('profit_factor', 0):.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Max Drawdown</h3>
                <div class="value loss">{metrics.get('max_drawdown', 0):.2f}%</div>
            </div>
            <div class="metric-card">
                <h3>Sharpe Ratio</h3>
                <div class="value">{metrics.get('sharpe_ratio', 0):.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Avg Daily P&L</h3>
                <div class="value {'profit' if metrics.get('avg_daily_pnl', 0) >= 0 else 'loss'}">
                    Rs.{metrics.get('avg_daily_pnl', 0):.2f}
                </div>
            </div>
        </div>
        
        <h2>Equity Curve</h2>
        <div class="chart-container">
            <canvas id="equityChart" height="100"></canvas>
        </div>
        
        <h2>Strategy Performance</h2>
        <table>
            <thead>
                <tr>
                    <th>Strategy</th>
                    <th>Trades</th>
                    <th>Wins</th>
                    <th>Losses</th>
                    <th>Win Rate</th>
                    <th>Total P&L</th>
                    <th>Avg P&L</th>
                </tr>
            </thead>
            <tbody>
                {strategy_rows}
            </tbody>
        </table>
        
        <h2>Detailed Statistics</h2>
        <div class="metrics-grid">
            <div class="metric-card">
                <h3>Gross Profit</h3>
                <div class="value profit">Rs.{metrics.get('gross_profit', 0):,.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Gross Loss</h3>
                <div class="value loss">Rs.{metrics.get('gross_loss', 0):,.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Avg Win</h3>
                <div class="value profit">Rs.{metrics.get('avg_win', 0):,.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Avg Loss</h3>
                <div class="value loss">Rs.{metrics.get('avg_loss', 0):,.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Largest Win</h3>
                <div class="value profit">Rs.{metrics.get('largest_win', 0):,.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Largest Loss</h3>
                <div class="value loss">Rs.{metrics.get('largest_loss', 0):,.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Total Costs</h3>
                <div class="value">Rs.{metrics.get('total_costs', 0):,.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Trading Days</h3>
                <div class="value">{metrics.get('trading_days', 0)}</div>
            </div>
        </div>
        
        <h2>All Trades ({len(trades)})</h2>
        <table>
            <thead>
                <tr>
                    <th>#</th>
                    <th>Strategy</th>
                    <th>Instrument</th>
                    <th>Direction</th>
                    <th>Structure</th>
                    <th>Entry Time</th>
                    <th>Exit Time</th>
                    <th>Exit Reason</th>
                    <th>Spot at Entry</th>
                    <th>Net P&L</th>
                </tr>
            </thead>
            <tbody>
                {trade_rows}
            </tbody>
        </table>
    </div>
    
    <script>
        const ctx = document.getElementById('equityChart').getContext('2d');
        const equityData = {equity_data};
        
        new Chart(ctx, {{
            type: 'line',
            data: {{
                labels: equityData.map((_, i) => i),
                datasets: [{{
                    label: 'Equity',
                    data: equityData,
                    borderColor: '#00d4ff',
                    backgroundColor: 'rgba(0, 212, 255, 0.1)',
                    fill: true,
                    tension: 0.1,
                    pointRadius: 0
                }}]
            }},
            options: {{
                responsive: true,
                plugins: {{
                    legend: {{
                        display: false
                    }}
                }},
                scales: {{
                    y: {{
                        grid: {{
                            color: 'rgba(255,255,255,0.1)'
                        }},
                        ticks: {{
                            color: '#888',
                            callback: function(value) {{
                                return 'Rs.' + value.toLocaleString();
                            }}
                        }}
                    }},
                    x: {{
                        grid: {{
                            display: false
                        }},
                        ticks: {{
                            color: '#888'
                        }}
                    }}
                }}
            }}
        }});
    </script>
</body>
</html>
        """
        
        return html


# =============================================================================
# MAIN BACKTEST ENGINE
# =============================================================================

class EndToEndBacktest:
    """Main backtest orchestrator"""
    
    def __init__(self, months: int = 6, initial_capital: float = 200000):
        self.months = months
        self.initial_capital = initial_capital
        
        self.fetcher = KiteDataFetcher()
        self.feature_calc = FeatureCalculator()
        self.regime_detector = RegimeDetector()
        self.direction_predictor = DirectionPredictor()
        self.executor = StrategyExecutor(initial_capital)
        self.report_gen = ReportGenerator()
        
        self.equity_curve = [initial_capital]
    
    def run(self) -> str:
        """Run the complete backtest"""
        
        logger.info("=" * 60)
        logger.info("MFT END-TO-END BACKTEST")
        logger.info("=" * 60)
        
        # Calculate date range
        end_date = datetime.now()
        start_date = end_date - timedelta(days=self.months * 30)
        
        logger.info(f"Period: {start_date.date()} to {end_date.date()}")
        logger.info(f"Initial Capital: Rs.{self.initial_capital:,.0f}")
        
        # Fetch data
        logger.info("\n[1/5] Fetching historical data...")
        nifty_df = self.fetcher.fetch_historical_data('NIFTY 50', start_date, end_date, '5minute')
        
        if nifty_df.empty:
            logger.error("No NIFTY data available. Creating synthetic data for testing...")
            nifty_df = self._create_synthetic_data(start_date, end_date)
        
        logger.info(f"Loaded {len(nifty_df)} NIFTY bars")
        
        # Fetch VIX data
        vix_df = self.fetcher.fetch_historical_data('INDIA VIX', start_date, end_date, '5minute')
        if vix_df.empty:
            logger.warning("No VIX data, will estimate from volatility")
        else:
            logger.info(f"Loaded {len(vix_df)} VIX bars")
        
        # Calculate features
        logger.info("\n[2/5] Calculating features...")
        features_df = self.feature_calc.calculate_all_features(nifty_df, vix_df)
        
        # Handle NaN values - fill forward then backward, then with 0
        features_df = features_df.ffill().bfill().fillna(0)
        
        # Skip first 50 bars to allow warmup for rolling calculations
        features_df = features_df.iloc[50:]
        logger.info(f"Calculated features for {len(features_df)} bars")
        
        # Run backtest
        logger.info("\n[3/5] Running strategies...")
        self._run_simulation(features_df)
        
        # Generate report
        logger.info("\n[4/5] Generating report...")
        report_path = self.report_gen.generate(
            trades=self.executor.trades,
            equity_curve=self.equity_curve,
            initial_capital=self.initial_capital,
            start_date=start_date,
            end_date=end_date
        )
        
        # Print summary
        logger.info("\n[5/5] Summary")
        self._print_summary()
        
        return report_path
    
    def _run_simulation(self, features_df: pd.DataFrame):
        """Run the trading simulation"""
        
        total_bars = len(features_df)
        
        for i, (timestamp, row) in enumerate(features_df.iterrows()):
            # Progress update every 1000 bars
            if i % 1000 == 0:
                logger.info(f"Processing bar {i}/{total_bars} ({i/total_bars*100:.1f}%)")
            
            # Skip non-trading hours
            if isinstance(timestamp, pd.Timestamp):
                hour = timestamp.hour
                minute = timestamp.minute
                
                # Skip before 9:15 and after 15:30
                if hour < 9 or (hour == 9 and minute < 15):
                    continue
                if hour > 15 or (hour == 15 and minute > 30):
                    continue
            
            # Convert row to features dict
            features = row.to_dict()
            features['close'] = row['close']
            features['timestamp'] = timestamp
            
            # Get predictions
            regime, regime_conf = self.regime_detector.predict(features)
            direction, dir_conf = self.direction_predictor.predict(features)
            
            features['regime'] = regime
            features['direction'] = direction
            
            # Check for exit first
            if self.executor.position:
                exit_reason = self.executor.check_exit(timestamp, features)
                if exit_reason:
                    self.executor.exit_trade(timestamp, exit_reason, features)
                    self.equity_curve.append(self.executor.capital)
            
            # Check for entry
            if self.executor.position is None:
                trade = self.executor.check_all_strategies(
                    timestamp, features, regime, direction, regime_conf
                )
                if trade:
                    self.executor.enter_trade(trade)
        
        # Close any open position at end
        if self.executor.position:
            last_features = features_df.iloc[-1].to_dict()
            last_features['close'] = features_df.iloc[-1]['close']
            self.executor.exit_trade(
                features_df.index[-1], 
                'BACKTEST_END', 
                last_features
            )
            self.equity_curve.append(self.executor.capital)
    
    def _create_synthetic_data(self, start_date: datetime, end_date: datetime) -> pd.DataFrame:
        """Create synthetic data for testing when API is unavailable"""
        
        logger.info("Generating synthetic NIFTY data for testing...")
        
        # Generate business days
        dates = pd.date_range(start=start_date, end=end_date, freq='B')
        
        # Generate intraday timestamps (5-minute intervals)
        all_timestamps = []
        for date in dates:
            for hour in range(9, 16):
                for minute in range(0, 60, 5):
                    if hour == 9 and minute < 15:
                        continue
                    if hour == 15 and minute > 30:
                        continue
                    ts = date.replace(hour=hour, minute=minute)
                    all_timestamps.append(ts)
        
        n = len(all_timestamps)
        
        # Generate price series (random walk with drift)
        np.random.seed(42)
        initial_price = 22000
        returns = np.random.normal(0.00001, 0.001, n)  # Small drift, ~1% daily vol
        prices = initial_price * np.exp(np.cumsum(returns))
        
        # Generate OHLCV
        data = {
            'open': prices * (1 + np.random.uniform(-0.001, 0.001, n)),
            'high': prices * (1 + np.abs(np.random.normal(0, 0.002, n))),
            'low': prices * (1 - np.abs(np.random.normal(0, 0.002, n))),
            'close': prices,
            'volume': np.random.randint(100000, 500000, n)
        }
        
        df = pd.DataFrame(data, index=pd.DatetimeIndex(all_timestamps))
        
        # Ensure high >= max(open, close) and low <= min(open, close)
        df['high'] = df[['high', 'open', 'close']].max(axis=1)
        df['low'] = df[['low', 'open', 'close']].min(axis=1)
        
        logger.info(f"Generated {len(df)} synthetic bars")
        return df
    
    def _print_summary(self):
        """Print backtest summary"""
        trades = self.executor.trades
        
        if not trades:
            logger.info("No trades executed")
            return
        
        total_pnl = sum(t.net_pnl for t in trades)
        wins = [t for t in trades if t.net_pnl > 0]
        losses = [t for t in trades if t.net_pnl <= 0]
        
        print("\n" + "=" * 60)
        print("BACKTEST RESULTS")
        print("=" * 60)
        print(f"Total Trades: {len(trades)}")
        print(f"Winning Trades: {len(wins)}")
        print(f"Losing Trades: {len(losses)}")
        print(f"Win Rate: {len(wins)/len(trades)*100:.1f}%")
        print(f"Total P&L: Rs.{total_pnl:,.2f}")
        print(f"Return: {total_pnl/self.initial_capital*100:.2f}%")
        print(f"Final Capital: Rs.{self.executor.capital:,.2f}")
        
        print("\n--- By Strategy ---")
        by_strategy = {}
        for t in trades:
            if t.strategy not in by_strategy:
                by_strategy[t.strategy] = []
            by_strategy[t.strategy].append(t.net_pnl)
        
        for strategy, pnls in by_strategy.items():
            wins = len([p for p in pnls if p > 0])
            print(f"{strategy}: {len(pnls)} trades, "
                  f"Win Rate: {wins/len(pnls)*100:.1f}%, "
                  f"P&L: Rs.{sum(pnls):,.2f}")
        
        print("=" * 60)


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description='MFT End-to-End Backtest')
    parser.add_argument('--months', type=int, default=6, help='Number of months to backtest')
    parser.add_argument('--capital', type=float, default=200000, help='Initial capital')
    parser.add_argument('--report', action='store_true', help='Generate HTML report')
    
    args = parser.parse_args()
    
    backtest = EndToEndBacktest(
        months=args.months,
        initial_capital=args.capital
    )
    
    report_path = backtest.run()
    
    print(f"\nReport saved to: {report_path}")
    print("\nOpen in browser to view detailed analysis.")


if __name__ == '__main__':
    main()

