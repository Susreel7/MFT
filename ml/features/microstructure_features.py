"""
MFT Trading System - Microstructure Features
=============================================

High-frequency features that predict short-term price moves.
Based on market microstructure research:
- Order flow imbalance leads price moves
- Trade flow toxicity (VPIN) predicts volatility
- Price impact measures liquidity
- Spread dynamics signal upcoming moves

These features are CRITICAL for detecting trends before they happen.
"""

import numpy as np
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
from collections import deque


@dataclass
class Trade:
    """Single trade record"""
    timestamp: float
    price: float
    qty: int
    is_buy: bool
    price_change: float = 0.0


@dataclass
class Quote:
    """Single quote record"""
    timestamp: float
    bid: float
    ask: float
    bid_qty: int
    ask_qty: int


class MicrostructureFeatures:
    """
    High-frequency market microstructure features.
    
    These features capture order flow dynamics that
    lead price movements by 1-5 bars.
    """
    
    def __init__(self, lookback: int = 100, bucket_size: int = 20):
        """
        Initialize microstructure feature calculator.
        
        Args:
            lookback: Number of trades/quotes to keep
            bucket_size: Size of buckets for VPIN calculation
        """
        self.lookback = lookback
        self.bucket_size = bucket_size
        
        # Rolling buffers
        self.trades: deque = deque(maxlen=lookback)
        self.quotes: deque = deque(maxlen=lookback)
        
        # Cached calculations
        self._last_features: Dict = {}
    
    def update_trade(self, trade: Trade):
        """Add new trade to buffer"""
        self.trades.append(trade)
    
    def update_quote(self, quote: Quote):
        """Add new quote to buffer"""
        self.quotes.append(quote)
    
    def calc_order_flow_imbalance(self, trades: List[Trade] = None) -> float:
        """
        Calculate buy vs sell volume imbalance.
        
        ORDER FLOW IMBALANCE is the most predictive microstructure feature.
        Strong positive imbalance -> price going up
        Strong negative imbalance -> price going down
        
        Args:
            trades: List of trades (uses buffer if None)
        
        Returns:
            Imbalance in range [-1, 1]
        """
        trades = trades or list(self.trades)
        
        if not trades:
            return 0.0
        
        buy_vol = sum(t.qty for t in trades if t.is_buy)
        sell_vol = sum(t.qty for t in trades if not t.is_buy)
        
        total = buy_vol + sell_vol
        if total == 0:
            return 0.0
        
        return (buy_vol - sell_vol) / total
    
    def calc_order_flow_imbalance_weighted(self, trades: List[Trade] = None, decay: float = 0.95) -> float:
        """
        Time-weighted order flow imbalance.
        Recent trades weighted more heavily.
        
        Args:
            trades: List of trades
            decay: Exponential decay factor
        
        Returns:
            Weighted imbalance [-1, 1]
        """
        trades = trades or list(self.trades)
        
        if not trades:
            return 0.0
        
        buy_vol = 0.0
        sell_vol = 0.0
        weight = 1.0
        
        # Most recent trade first
        for trade in reversed(trades):
            if trade.is_buy:
                buy_vol += trade.qty * weight
            else:
                sell_vol += trade.qty * weight
            weight *= decay
        
        total = buy_vol + sell_vol
        if total == 0:
            return 0.0
        
        return (buy_vol - sell_vol) / total
    
    def calc_trade_flow_toxicity(self, trades: List[Trade] = None) -> float:
        """
        VPIN-like metric for trade flow toxicity.
        
        High toxicity = informed traders active = big move coming.
        Based on Volume-Synchronized Probability of Informed Trading.
        
        Args:
            trades: List of trades
        
        Returns:
            Toxicity score (0 = normal, >0.5 = high toxicity)
        """
        trades = trades or list(self.trades)
        
        if len(trades) < self.bucket_size * 2:
            return 0.0
        
        # Bucket trades by volume
        buckets = self._bucket_trades_by_volume(trades)
        
        if len(buckets) < 2:
            return 0.0
        
        # Calculate imbalance in each bucket
        imbalances = []
        for bucket in buckets:
            if bucket['total_vol'] > 0:
                imbalance = abs(bucket['buy_vol'] - bucket['sell_vol']) / bucket['total_vol']
                imbalances.append(imbalance)
        
        if not imbalances:
            return 0.0
        
        # Toxicity is average absolute imbalance
        return np.mean(imbalances)
    
    def _bucket_trades_by_volume(self, trades: List[Trade]) -> List[Dict]:
        """Group trades into volume buckets"""
        if not trades:
            return []
        
        total_volume = sum(t.qty for t in trades)
        bucket_volume = total_volume / max(1, len(trades) // self.bucket_size)
        
        buckets = []
        current_bucket = {'buy_vol': 0, 'sell_vol': 0, 'total_vol': 0}
        
        for trade in trades:
            if trade.is_buy:
                current_bucket['buy_vol'] += trade.qty
            else:
                current_bucket['sell_vol'] += trade.qty
            current_bucket['total_vol'] += trade.qty
            
            if current_bucket['total_vol'] >= bucket_volume:
                buckets.append(current_bucket)
                current_bucket = {'buy_vol': 0, 'sell_vol': 0, 'total_vol': 0}
        
        # Add remaining
        if current_bucket['total_vol'] > 0:
            buckets.append(current_bucket)
        
        return buckets
    
    def calc_price_impact(self, trades: List[Trade] = None) -> float:
        """
        Calculate average price impact per unit traded.
        
        HIGH PRICE IMPACT = LOW LIQUIDITY = volatile conditions
        LOW PRICE IMPACT = HIGH LIQUIDITY = stable conditions
        
        Args:
            trades: List of trades with price_change
        
        Returns:
            Average price impact (basis points per lot)
        """
        trades = trades or list(self.trades)
        
        if len(trades) < 2:
            return 0.0
        
        impacts = []
        for trade in trades:
            if trade.qty > 0 and trade.price_change != 0:
                # Impact in basis points per lot
                impact = abs(trade.price_change / trade.price) * 10000 / trade.qty
                impacts.append(impact)
        
        if not impacts:
            return 0.0
        
        # Use recent trades only
        return np.mean(impacts[-20:]) if len(impacts) >= 20 else np.mean(impacts)
    
    def calc_kyle_lambda(self, trades: List[Trade] = None) -> float:
        """
        Kyle's Lambda - price impact coefficient.
        
        Lambda = price_change / order_imbalance
        High lambda = informed traders present
        
        Args:
            trades: List of trades
        
        Returns:
            Kyle's lambda estimate
        """
        trades = trades or list(self.trades)
        
        if len(trades) < 10:
            return 0.0
        
        price_changes = []
        imbalances = []
        
        # Calculate rolling windows
        window_size = 5
        for i in range(window_size, len(trades)):
            window = trades[i-window_size:i]
            
            # Price change
            price_change = trades[i].price - trades[i-window_size].price
            price_changes.append(price_change)
            
            # Order imbalance
            buy_vol = sum(t.qty for t in window if t.is_buy)
            sell_vol = sum(t.qty for t in window if not t.is_buy)
            imbalance = buy_vol - sell_vol
            imbalances.append(imbalance)
        
        if not price_changes or not imbalances:
            return 0.0
        
        # Regression coefficient (price change on imbalance)
        imbalances = np.array(imbalances)
        price_changes = np.array(price_changes)
        
        var_imb = np.var(imbalances)
        if var_imb == 0:
            return 0.0
        
        cov = np.cov(price_changes, imbalances)[0, 1]
        return cov / var_imb
    
    def calc_spread_dynamics(self, quotes: List[Quote] = None) -> Dict[str, float]:
        """
        Analyze bid-ask spread patterns.
        
        SPREAD WIDENING often precedes volatility.
        SPREAD NARROWING suggests stability.
        
        Args:
            quotes: List of quotes
        
        Returns:
            Dict with spread statistics
        """
        quotes = quotes or list(self.quotes)
        
        if len(quotes) < 2:
            return {
                'spread_mean': 0.0,
                'spread_std': 0.0,
                'spread_trend': 0.0,
                'spread_percentile': 0.5,
                'spread_zscore': 0.0,
            }
        
        spreads = [(q.ask - q.bid) for q in quotes]
        spreads = np.array(spreads)
        
        mean = np.mean(spreads)
        std = np.std(spreads) if len(spreads) > 1 else 0.0
        
        # Trend over last 10 quotes
        lookback = min(10, len(spreads) - 1)
        trend = spreads[-1] - spreads[-lookback-1] if lookback > 0 else 0.0
        
        # Percentile of current spread
        current = spreads[-1]
        percentile = np.mean(spreads <= current) if len(spreads) > 0 else 0.5
        
        # Z-score
        zscore = (current - mean) / std if std > 0 else 0.0
        
        return {
            'spread_mean': float(mean),
            'spread_std': float(std),
            'spread_trend': float(trend),
            'spread_percentile': float(percentile),
            'spread_zscore': float(zscore),
        }
    
    def calc_quote_imbalance(self, quotes: List[Quote] = None) -> float:
        """
        Calculate size imbalance at best bid/ask.
        
        BID SIZE > ASK SIZE -> Buying pressure
        ASK SIZE > BID SIZE -> Selling pressure
        
        Args:
            quotes: List of quotes
        
        Returns:
            Imbalance in range [-1, 1]
        """
        quotes = quotes or list(self.quotes)
        
        if not quotes:
            return 0.0
        
        latest = quotes[-1]
        total = latest.bid_qty + latest.ask_qty
        
        if total == 0:
            return 0.0
        
        return (latest.bid_qty - latest.ask_qty) / total
    
    def calc_depth_imbalance(self, quotes: List[Quote] = None, levels: int = 5) -> float:
        """
        Multi-level depth imbalance.
        
        Uses rolling average of quote imbalances for stability.
        
        Args:
            quotes: List of quotes
            levels: Number of recent quotes to average
        
        Returns:
            Average imbalance
        """
        quotes = quotes or list(self.quotes)
        
        if len(quotes) < levels:
            return self.calc_quote_imbalance(quotes)
        
        imbalances = []
        for q in quotes[-levels:]:
            total = q.bid_qty + q.ask_qty
            if total > 0:
                imbalances.append((q.bid_qty - q.ask_qty) / total)
        
        return np.mean(imbalances) if imbalances else 0.0
    
    def calc_trade_arrival_rate(self, trades: List[Trade] = None, window_sec: float = 60.0) -> float:
        """
        Calculate trade arrival intensity.
        
        HIGH ARRIVAL RATE = high activity = potential breakout
        LOW ARRIVAL RATE = quiet market = range-bound
        
        Args:
            trades: List of trades with timestamps
            window_sec: Time window in seconds
        
        Returns:
            Trades per second
        """
        trades = trades or list(self.trades)
        
        if len(trades) < 2:
            return 0.0
        
        # Get time range
        start_time = trades[0].timestamp
        end_time = trades[-1].timestamp
        
        duration = end_time - start_time
        if duration <= 0:
            return 0.0
        
        # Count trades in recent window
        recent_count = sum(1 for t in trades if end_time - t.timestamp <= window_sec)
        
        return recent_count / window_sec
    
    def calc_all_features(
        self,
        trades: List[Trade] = None,
        quotes: List[Quote] = None
    ) -> Dict[str, float]:
        """
        Calculate all microstructure features.
        
        Returns:
            Dict with all 10 microstructure features
        """
        trades = trades or list(self.trades)
        quotes = quotes or list(self.quotes)
        
        spread_stats = self.calc_spread_dynamics(quotes)
        
        features = {
            # Order flow features
            'ofi': self.calc_order_flow_imbalance(trades),
            'ofi_weighted': self.calc_order_flow_imbalance_weighted(trades),
            
            # Toxicity/Information
            'trade_toxicity': self.calc_trade_flow_toxicity(trades),
            'kyle_lambda': self.calc_kyle_lambda(trades),
            
            # Liquidity
            'price_impact': self.calc_price_impact(trades),
            
            # Quote-based
            'quote_imbalance': self.calc_quote_imbalance(quotes),
            'depth_imbalance': self.calc_depth_imbalance(quotes),
            
            # Spread dynamics
            'spread_zscore': spread_stats['spread_zscore'],
            'spread_trend': spread_stats['spread_trend'],
            
            # Activity
            'trade_arrival_rate': self.calc_trade_arrival_rate(trades),
        }
        
        self._last_features = features
        return features


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def create_trade_from_tick(tick: Dict, prev_price: float = None) -> Trade:
    """
    Create Trade object from market tick.
    
    Args:
        tick: Dict with price, qty, timestamp, buy/sell indicator
        prev_price: Previous price for price_change calculation
    
    Returns:
        Trade object
    """
    price_change = 0.0
    if prev_price is not None:
        price_change = tick.get('price', 0) - prev_price
    
    return Trade(
        timestamp=tick.get('timestamp', 0),
        price=tick.get('price', 0),
        qty=tick.get('qty', tick.get('volume', 1)),
        is_buy=tick.get('is_buy', tick.get('side', '') == 'BUY'),
        price_change=price_change
    )


def create_quote_from_tick(tick: Dict) -> Quote:
    """
    Create Quote object from market tick.
    
    Args:
        tick: Dict with bid, ask, bid_qty, ask_qty, timestamp
    
    Returns:
        Quote object
    """
    return Quote(
        timestamp=tick.get('timestamp', 0),
        bid=tick.get('bid', tick.get('best_bid', 0)),
        ask=tick.get('ask', tick.get('best_ask', 0)),
        bid_qty=tick.get('bid_qty', tick.get('bid_volume', 1)),
        ask_qty=tick.get('ask_qty', tick.get('ask_volume', 1))
    )

