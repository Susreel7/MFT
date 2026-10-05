"""
MFT Trading System - Feature Vector (Python Implementation)
============================================================

Complete feature vector structure with 50+ features for ML model input.
"""

import json
import time
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Any, Optional


# =============================================================================
# CONSTANTS
# =============================================================================

TOTAL_FEATURES = 50


# =============================================================================
# FEATURE VECTOR
# =============================================================================

@dataclass
class FeatureVector:
    """Complete feature vector for ML model input (50+ features)"""
    
    # Metadata
    timestamp_ns: int = 0
    instrument_token: int = 0
    version: int = 1
    
    # =========================================================================
    # VOLATILITY FEATURES (10)
    # =========================================================================
    atm_iv: float = 0.0             # At-the-money implied volatility
    iv_percentile: float = 0.0      # IV percentile (0-100)
    iv_rank: float = 0.0            # IV rank (0-1)
    iv_skew: float = 0.0            # 25-delta skew (put - call IV)
    rv_iv_spread: float = 0.0       # Realized vol - Implied vol
    vix_level: float = 0.0          # India VIX level
    iv_term_structure: float = 0.0  # Near month IV / Far month IV
    iv_change_5min: float = 0.0     # IV change in last 5 minutes
    iv_min_252d: float = 0.0        # 252-day IV minimum
    iv_max_252d: float = 0.0        # 252-day IV maximum
    
    # =========================================================================
    # PRICE FEATURES (12)
    # =========================================================================
    spot_price: float = 0.0         # Current spot price
    vwap: float = 0.0               # Intraday VWAP
    vwap_deviation: float = 0.0     # Price deviation from VWAP (%)
    atr: float = 0.0                # Average True Range
    atr_pct: float = 0.0            # ATR as % of price
    atr_compression: float = 0.0    # Current TR / ATR ratio
    momentum_5: float = 0.0         # 5-period ROC
    momentum_10: float = 0.0        # 10-period ROC
    momentum_20: float = 0.0        # 20-period ROC
    day_range_pct: float = 0.0      # Intraday range as % of price
    gap_size: float = 0.0           # Gap from prev close (%)
    position_in_range: float = 0.0  # Position in day's range (0-1)
    
    # =========================================================================
    # ORDER FLOW FEATURES (10)
    # =========================================================================
    open_interest: int = 0          # Current open interest
    oi_change_pct: float = 0.0      # OI change (%)
    oi_direction: int = 0           # OI direction (-1, 0, 1)
    pcr_oi: float = 0.0             # Put-Call ratio (OI)
    pcr_volume: float = 0.0         # Put-Call ratio (Volume)
    pcr_change: float = 0.0         # PCR change from previous
    cumulative_delta: float = 0.0   # Cumulative buy-sell delta
    buy_ratio: float = 0.0          # Buy volume ratio (0-1)
    sell_ratio: float = 0.0         # Sell volume ratio (0-1)
    order_imbalance: float = 0.0    # Order flow imbalance (-1 to 1)
    
    # =========================================================================
    # GREEKS FEATURES (8)
    # =========================================================================
    net_delta: float = 0.0          # Portfolio delta
    net_gamma: float = 0.0          # Portfolio gamma
    net_theta: float = 0.0          # Portfolio theta (daily)
    net_vega: float = 0.0           # Portfolio vega
    delta_hedge_qty: float = 0.0    # Delta hedge quantity needed
    gamma_exposure: float = 0.0     # Gamma exposure in Rs
    theta_decay: float = 0.0        # Expected theta decay today
    vega_exposure: float = 0.0      # Vega exposure per 1% IV move
    
    # =========================================================================
    # TIME FEATURES (7)
    # =========================================================================
    minutes_since_open: int = 0     # Minutes since 9:15 AM
    minutes_to_close: int = 0       # Minutes until 3:30 PM
    day_of_week: int = 0            # 0=Mon, 4=Fri
    days_to_expiry: int = 0         # Days to options expiry
    is_expiry_day: bool = False     # Is today expiry day
    is_weekly_expiry: bool = False  # Is weekly (Thursday) expiry
    is_monthly_expiry: bool = False # Is monthly expiry
    
    # =========================================================================
    # MARKET STRUCTURE FEATURES (7)
    # =========================================================================
    bid_ask_spread: float = 0.0     # Bid-ask spread (%)
    best_bid: float = 0.0           # Best bid price
    best_ask: float = 0.0           # Best ask price
    bid_qty: int = 0                # Best bid quantity
    ask_qty: int = 0                # Best ask quantity
    market_depth_imbalance: float = 0.0  # (bid_qty - ask_qty) / total
    liquidity_score: float = 0.0    # 0-1 liquidity score
    
    # =========================================================================
    # OI BUILDUP FLAGS
    # =========================================================================
    long_buildup: bool = False      # Price up + OI up
    short_buildup: bool = False     # Price down + OI up
    long_unwinding: bool = False    # Price down + OI down
    short_covering: bool = False    # Price up + OI down
    
    # =========================================================================
    # VALIDITY FLAGS
    # =========================================================================
    is_valid: bool = False          # Is feature vector valid
    has_volatility: bool = False    # Has volatility features
    has_greeks: bool = False        # Has greeks features
    has_orderflow: bool = False     # Has order flow features
    
    # =========================================================================
    # METHODS
    # =========================================================================
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return asdict(self)
    
    def to_json(self) -> str:
        """Convert to JSON string"""
        return json.dumps(self.to_dict())
    
    def to_nested_dict(self) -> Dict[str, Any]:
        """Convert to nested dictionary (grouped by category)"""
        return {
            'metadata': {
                'timestamp_ns': self.timestamp_ns,
                'instrument_token': self.instrument_token,
                'version': self.version,
            },
            'volatility': {
                'atm_iv': self.atm_iv,
                'iv_percentile': self.iv_percentile,
                'iv_rank': self.iv_rank,
                'iv_skew': self.iv_skew,
                'rv_iv_spread': self.rv_iv_spread,
                'vix_level': self.vix_level,
                'iv_term_structure': self.iv_term_structure,
                'iv_change_5min': self.iv_change_5min,
                'iv_min_252d': self.iv_min_252d,
                'iv_max_252d': self.iv_max_252d,
            },
            'price': {
                'spot_price': self.spot_price,
                'vwap': self.vwap,
                'vwap_deviation': self.vwap_deviation,
                'atr': self.atr,
                'atr_pct': self.atr_pct,
                'atr_compression': self.atr_compression,
                'momentum_5': self.momentum_5,
                'momentum_10': self.momentum_10,
                'momentum_20': self.momentum_20,
                'day_range_pct': self.day_range_pct,
                'gap_size': self.gap_size,
                'position_in_range': self.position_in_range,
            },
            'orderflow': {
                'open_interest': self.open_interest,
                'oi_change_pct': self.oi_change_pct,
                'oi_direction': self.oi_direction,
                'pcr_oi': self.pcr_oi,
                'pcr_volume': self.pcr_volume,
                'pcr_change': self.pcr_change,
                'cumulative_delta': self.cumulative_delta,
                'buy_ratio': self.buy_ratio,
                'sell_ratio': self.sell_ratio,
                'order_imbalance': self.order_imbalance,
            },
            'greeks': {
                'net_delta': self.net_delta,
                'net_gamma': self.net_gamma,
                'net_theta': self.net_theta,
                'net_vega': self.net_vega,
                'delta_hedge_qty': self.delta_hedge_qty,
                'gamma_exposure': self.gamma_exposure,
                'theta_decay': self.theta_decay,
                'vega_exposure': self.vega_exposure,
            },
            'time': {
                'minutes_since_open': self.minutes_since_open,
                'minutes_to_close': self.minutes_to_close,
                'day_of_week': self.day_of_week,
                'days_to_expiry': self.days_to_expiry,
                'is_expiry_day': self.is_expiry_day,
                'is_weekly_expiry': self.is_weekly_expiry,
                'is_monthly_expiry': self.is_monthly_expiry,
            },
            'market_structure': {
                'bid_ask_spread': self.bid_ask_spread,
                'best_bid': self.best_bid,
                'best_ask': self.best_ask,
                'bid_qty': self.bid_qty,
                'ask_qty': self.ask_qty,
                'market_depth_imbalance': self.market_depth_imbalance,
                'liquidity_score': self.liquidity_score,
            },
            'oi_buildup': {
                'long_buildup': self.long_buildup,
                'short_buildup': self.short_buildup,
                'long_unwinding': self.long_unwinding,
                'short_covering': self.short_covering,
            },
            'validity': {
                'is_valid': self.is_valid,
                'has_volatility': self.has_volatility,
                'has_greeks': self.has_greeks,
                'has_orderflow': self.has_orderflow,
            }
        }
    
    def to_array(self) -> List[float]:
        """Convert to flat array for ML model input (normalized)"""
        return [
            # Volatility (10)
            self.atm_iv,
            self.iv_percentile / 100.0,
            self.iv_rank,
            self.iv_skew,
            self.rv_iv_spread,
            self.vix_level / 100.0,
            self.iv_term_structure,
            self.iv_change_5min,
            self.iv_min_252d,
            self.iv_max_252d,
            
            # Price (10)
            self.vwap_deviation / 100.0,
            self.atr_pct / 100.0,
            self.atr_compression,
            self.momentum_5 / 100.0,
            self.momentum_10 / 100.0,
            self.momentum_20 / 100.0,
            self.day_range_pct / 100.0,
            self.gap_size / 100.0,
            self.position_in_range,
            self.bid_ask_spread / 100.0,
            
            # Order flow (10)
            self.oi_change_pct / 100.0,
            float(self.oi_direction),
            self.pcr_oi,
            self.pcr_volume,
            self.pcr_change,
            self.cumulative_delta,
            self.buy_ratio,
            self.sell_ratio,
            self.order_imbalance,
            self.market_depth_imbalance,
            
            # Greeks (8)
            self.net_delta,
            self.net_gamma,
            self.net_theta,
            self.net_vega,
            self.delta_hedge_qty,
            self.gamma_exposure,
            self.theta_decay,
            self.vega_exposure,
            
            # Time (7)
            self.minutes_since_open / 375.0,
            self.minutes_to_close / 375.0,
            self.day_of_week / 4.0,
            self.days_to_expiry / 30.0,
            1.0 if self.is_expiry_day else 0.0,
            1.0 if self.is_weekly_expiry else 0.0,
            1.0 if self.is_monthly_expiry else 0.0,
            
            # OI Buildup (4)
            1.0 if self.long_buildup else 0.0,
            1.0 if self.short_buildup else 0.0,
            1.0 if self.long_unwinding else 0.0,
            1.0 if self.short_covering else 0.0,
            
            # Liquidity (1)
            self.liquidity_score,
        ]
    
    @staticmethod
    def from_dict(data: Dict[str, Any]) -> 'FeatureVector':
        """Create from dictionary"""
        fv = FeatureVector()
        for key, value in data.items():
            if hasattr(fv, key):
                setattr(fv, key, value)
        return fv
    
    @staticmethod
    def from_json(json_str: str) -> 'FeatureVector':
        """Create from JSON string"""
        data = json.loads(json_str)
        return FeatureVector.from_dict(data)
    
    @staticmethod
    def get_feature_names() -> List[str]:
        """Get feature names for ML (50 features)"""
        return [
            # Volatility
            "atm_iv", "iv_percentile", "iv_rank", "iv_skew", "rv_iv_spread",
            "vix_level", "iv_term_structure", "iv_change_5min", "iv_min_252d", "iv_max_252d",
            # Price
            "vwap_deviation", "atr_pct", "atr_compression",
            "momentum_5", "momentum_10", "momentum_20",
            "day_range_pct", "gap_size", "position_in_range", "bid_ask_spread",
            # Order flow
            "oi_change_pct", "oi_direction", "pcr_oi", "pcr_volume", "pcr_change",
            "cumulative_delta", "buy_ratio", "sell_ratio", "order_imbalance", "market_depth_imbalance",
            # Greeks
            "net_delta", "net_gamma", "net_theta", "net_vega",
            "delta_hedge_qty", "gamma_exposure", "theta_decay", "vega_exposure",
            # Time
            "minutes_since_open", "minutes_to_close", "day_of_week", "days_to_expiry",
            "is_expiry_day", "is_weekly_expiry", "is_monthly_expiry",
            # OI buildup
            "long_buildup", "short_buildup", "long_unwinding", "short_covering",
            # Liquidity
            "liquidity_score"
        ]


# =============================================================================
# BENCHMARK
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Feature Vector Benchmark")
    print("=" * 60)
    
    # Create sample feature vector
    fv = FeatureVector(
        timestamp_ns=time.time_ns(),
        instrument_token=256265,
        spot_price=25000.0,
        vwap=24950.0,
        vwap_deviation=0.2,
        atm_iv=0.15,
        iv_percentile=65.0,
        is_valid=True
    )
    
    # Benchmark to_json
    iterations = 10000
    start = time.perf_counter()
    for _ in range(iterations):
        _ = fv.to_json()
    elapsed = time.perf_counter() - start
    print(f"to_json(): {elapsed/iterations*1000000:.2f} us/call")
    
    # Benchmark to_array
    start = time.perf_counter()
    for _ in range(iterations):
        _ = fv.to_array()
    elapsed = time.perf_counter() - start
    print(f"to_array(): {elapsed/iterations*1000000:.2f} us/call")
    
    # Print feature vector
    print(f"\nFeature vector has {len(fv.to_array())} features")
    print(f"Feature names: {len(FeatureVector.get_feature_names())}")

