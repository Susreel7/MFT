"""
MFT Trading System - Technical Pattern Features
===============================================

Pattern recognition that works for intraday trading.
Most "classical" patterns don't work intraday, but these do:

- Opening Range Breakout (ORB) - one of the few reliable intraday patterns
- Support/Resistance from order flow clustering
- Volume Profile (POC, VAH, VAL)
- VWAP deviation bands
- Trend exhaustion signals

These features help detect regime changes and breakout probability.
"""

import numpy as np
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from collections import deque


@dataclass
class PriceLevel:
    """Support/Resistance level"""
    price: float
    strength: float  # How many times tested
    type: str  # 'support' or 'resistance'


class TechnicalPatterns:
    """
    Technical pattern detection for intraday trading.
    
    Focus on patterns with statistical edge:
    - ORB breakouts
    - Volume-weighted levels
    - Mean reversion zones
    """
    
    def __init__(self, lookback: int = 100):
        """
        Initialize pattern detector.
        
        Args:
            lookback: Number of bars for analysis
        """
        self.lookback = lookback
        
        # Price/Volume history
        self.prices: deque = deque(maxlen=lookback)
        self.highs: deque = deque(maxlen=lookback)
        self.lows: deque = deque(maxlen=lookback)
        self.volumes: deque = deque(maxlen=lookback)
        
        # Opening range (set at start of day)
        self.orb_high: float = 0.0
        self.orb_low: float = 0.0
        self.orb_set: bool = False
        
        # VWAP tracking
        self.vwap: float = 0.0
        self.vwap_volume: float = 0.0
        self.vwap_pv_sum: float = 0.0
        
        # S/R levels
        self.support_levels: List[PriceLevel] = []
        self.resistance_levels: List[PriceLevel] = []
        
        # Cached features
        self._last_features: Dict = {}
    
    def update_bar(self, open_: float, high: float, low: float, close: float, volume: int):
        """
        Update with new price bar.
        
        Args:
            open_: Open price
            high: High price
            low: Low price
            close: Close price
            volume: Volume
        """
        self.prices.append(close)
        self.highs.append(high)
        self.lows.append(low)
        self.volumes.append(volume)
        
        # Update VWAP
        typical_price = (high + low + close) / 3
        self.vwap_pv_sum += typical_price * volume
        self.vwap_volume += volume
        if self.vwap_volume > 0:
            self.vwap = self.vwap_pv_sum / self.vwap_volume
    
    def set_opening_range(self, high: float, low: float):
        """
        Set the opening range for ORB calculations.
        
        Args:
            high: Opening range high
            low: Opening range low
        """
        self.orb_high = high
        self.orb_low = low
        self.orb_set = True
    
    def reset_day(self):
        """Reset daily calculations (VWAP, ORB)"""
        self.vwap = 0.0
        self.vwap_volume = 0.0
        self.vwap_pv_sum = 0.0
        self.orb_high = 0.0
        self.orb_low = 0.0
        self.orb_set = False
    
    def detect_opening_range_breakout(
        self,
        prices: List[float] = None,
        orb_window: int = 15
    ) -> Dict[str, float]:
        """
        Detect Opening Range Breakout (ORB).
        
        ORB is one of the few patterns with statistical edge intraday.
        - First 15 minutes define the range
        - Breakout above/below with volume = trend day likely
        - Failed breakout = range day
        
        Args:
            prices: Price list (uses buffer if None)
            orb_window: Number of bars for opening range
        
        Returns:
            Dict with ORB features
        """
        prices = prices or list(self.prices)
        
        if len(prices) < orb_window + 1:
            return {
                'orb_high': 0.0,
                'orb_low': 0.0,
                'breakout_up': False,
                'breakout_down': False,
                'range_position': 0.5,
                'orb_width_pct': 0.0,
                'breakout_strength': 0.0,
            }
        
        # Calculate ORB if not set
        if not self.orb_set:
            orb_prices = prices[:orb_window]
            self.orb_high = max(orb_prices)
            self.orb_low = min(orb_prices)
            self.orb_set = True
        
        current = prices[-1]
        orb_range = self.orb_high - self.orb_low
        
        # Breakout detection
        breakout_up = current > self.orb_high
        breakout_down = current < self.orb_low
        
        # Position within range
        if orb_range > 0:
            range_position = (current - self.orb_low) / orb_range
        else:
            range_position = 0.5
        
        # Breakout strength (how far beyond range)
        if breakout_up:
            breakout_strength = (current - self.orb_high) / self.orb_high if self.orb_high > 0 else 0
        elif breakout_down:
            breakout_strength = (self.orb_low - current) / self.orb_low if self.orb_low > 0 else 0
        else:
            breakout_strength = 0.0
        
        # ORB width as percentage
        mid_price = (self.orb_high + self.orb_low) / 2
        orb_width_pct = orb_range / mid_price if mid_price > 0 else 0
        
        return {
            'orb_high': float(self.orb_high),
            'orb_low': float(self.orb_low),
            'breakout_up': breakout_up,
            'breakout_down': breakout_down,
            'range_position': float(np.clip(range_position, 0, 1)),
            'orb_width_pct': float(orb_width_pct),
            'breakout_strength': float(breakout_strength),
        }
    
    def detect_support_resistance(
        self,
        prices: List[float] = None,
        lookback: int = 50,
        tolerance_pct: float = 0.002
    ) -> Dict[str, float]:
        """
        Find Support/Resistance levels using price clustering.
        
        Uses kernel density estimation to find price levels
        where price has clustered (high volume areas).
        
        Args:
            prices: Price list
            lookback: Number of bars to analyze
            tolerance_pct: Price tolerance for level detection
        
        Returns:
            Dict with S/R features
        """
        prices = prices or list(self.prices)
        
        if len(prices) < 10:
            return {
                'nearest_support': 0.0,
                'nearest_resistance': 0.0,
                'support_distance_pct': 0.0,
                'resistance_distance_pct': 0.0,
                'sr_levels_count': 0,
            }
        
        current = prices[-1]
        analysis_prices = prices[-lookback:] if len(prices) >= lookback else prices
        
        # Simple method: find local min/max clusters
        supports = []
        resistances = []
        
        # Rolling window to find local extremes
        window = 5
        for i in range(window, len(analysis_prices) - window):
            window_prices = analysis_prices[i-window:i+window+1]
            
            if analysis_prices[i] == min(window_prices):
                supports.append(analysis_prices[i])
            elif analysis_prices[i] == max(window_prices):
                resistances.append(analysis_prices[i])
        
        # Filter to distinct levels (within tolerance)
        support_levels = self._cluster_levels(supports, current * tolerance_pct)
        resistance_levels = self._cluster_levels(resistances, current * tolerance_pct)
        
        # Find nearest levels
        supports_below = [s for s in support_levels if s < current]
        resistances_above = [r for r in resistance_levels if r > current]
        
        nearest_support = max(supports_below) if supports_below else current * 0.99
        nearest_resistance = min(resistances_above) if resistances_above else current * 1.01
        
        return {
            'nearest_support': float(nearest_support),
            'nearest_resistance': float(nearest_resistance),
            'support_distance_pct': float((current - nearest_support) / current),
            'resistance_distance_pct': float((nearest_resistance - current) / current),
            'sr_levels_count': len(support_levels) + len(resistance_levels),
        }
    
    def _cluster_levels(self, levels: List[float], tolerance: float) -> List[float]:
        """Cluster nearby levels together"""
        if not levels:
            return []
        
        levels = sorted(levels)
        clusters = [[levels[0]]]
        
        for level in levels[1:]:
            if level - clusters[-1][-1] <= tolerance:
                clusters[-1].append(level)
            else:
                clusters.append([level])
        
        # Return mean of each cluster
        return [np.mean(c) for c in clusters]
    
    def detect_volume_profile(
        self,
        prices: List[float] = None,
        volumes: List[int] = None,
        num_levels: int = 20
    ) -> Dict[str, float]:
        """
        Calculate Volume Profile metrics.
        
        Volume Profile shows where most trading occurred:
        - POC (Point of Control): Price with most volume
        - VAH (Value Area High): Upper 70% boundary
        - VAL (Value Area Low): Lower 70% boundary
        
        Price tends to return to POC (mean reversion).
        
        Args:
            prices: Price list
            volumes: Volume list
            num_levels: Number of price levels
        
        Returns:
            Dict with volume profile features
        """
        prices = prices or list(self.prices)
        volumes = volumes or list(self.volumes)
        
        if len(prices) < 10 or len(volumes) < 10:
            return {
                'poc': 0.0,
                'vah': 0.0,
                'val': 0.0,
                'poc_distance_pct': 0.0,
                'value_area_width_pct': 0.0,
                'above_poc': False,
            }
        
        # Make sure lengths match
        min_len = min(len(prices), len(volumes))
        prices = prices[-min_len:]
        volumes = volumes[-min_len:]
        
        # Create price buckets
        price_min = min(prices)
        price_max = max(prices)
        price_range = price_max - price_min
        
        if price_range == 0:
            return {
                'poc': float(prices[-1]),
                'vah': float(prices[-1]),
                'val': float(prices[-1]),
                'poc_distance_pct': 0.0,
                'value_area_width_pct': 0.0,
                'above_poc': False,
            }
        
        bucket_size = price_range / num_levels
        
        # Aggregate volume by price level
        level_volume = {}
        for price, vol in zip(prices, volumes):
            level = int((price - price_min) / bucket_size)
            level = min(level, num_levels - 1)
            level_volume[level] = level_volume.get(level, 0) + vol
        
        # Find POC (level with most volume)
        poc_level = max(level_volume.keys(), key=lambda k: level_volume[k])
        poc = price_min + (poc_level + 0.5) * bucket_size
        
        # Calculate Value Area (70% of volume)
        total_volume = sum(level_volume.values())
        target_volume = total_volume * 0.7
        
        # Expand from POC until we have 70% volume
        included_levels = {poc_level}
        current_volume = level_volume.get(poc_level, 0)
        
        while current_volume < target_volume and len(included_levels) < num_levels:
            # Add adjacent level with most volume
            candidates = []
            min_level = min(included_levels)
            max_level = max(included_levels)
            
            if min_level > 0:
                candidates.append(min_level - 1)
            if max_level < num_levels - 1:
                candidates.append(max_level + 1)
            
            if not candidates:
                break
            
            best = max(candidates, key=lambda k: level_volume.get(k, 0))
            included_levels.add(best)
            current_volume += level_volume.get(best, 0)
        
        val = price_min + min(included_levels) * bucket_size
        vah = price_min + (max(included_levels) + 1) * bucket_size
        
        current = prices[-1]
        
        return {
            'poc': float(poc),
            'vah': float(vah),
            'val': float(val),
            'poc_distance_pct': float((current - poc) / poc) if poc > 0 else 0.0,
            'value_area_width_pct': float((vah - val) / poc) if poc > 0 else 0.0,
            'above_poc': current > poc,
        }
    
    def calc_vwap_bands(self, prices: List[float] = None) -> Dict[str, float]:
        """
        Calculate VWAP and standard deviation bands.
        
        VWAP is institutional benchmark:
        - Price below VWAP: Institutions bought cheaper
        - Price above VWAP: Institutions bought higher
        
        Mean reversion to VWAP is common.
        
        Args:
            prices: Price list
        
        Returns:
            Dict with VWAP band features
        """
        prices = prices or list(self.prices)
        
        if self.vwap == 0 or len(prices) < 2:
            return {
                'vwap': 0.0,
                'vwap_distance_pct': 0.0,
                'vwap_band_1_upper': 0.0,
                'vwap_band_1_lower': 0.0,
                'vwap_zscore': 0.0,
            }
        
        current = prices[-1]
        
        # Calculate standard deviation from VWAP
        deviations = [(p - self.vwap) ** 2 for p in prices]
        std = np.sqrt(np.mean(deviations)) if deviations else 0
        
        vwap_distance_pct = (current - self.vwap) / self.vwap if self.vwap > 0 else 0
        vwap_zscore = (current - self.vwap) / std if std > 0 else 0
        
        return {
            'vwap': float(self.vwap),
            'vwap_distance_pct': float(vwap_distance_pct),
            'vwap_band_1_upper': float(self.vwap + std),
            'vwap_band_1_lower': float(self.vwap - std),
            'vwap_zscore': float(vwap_zscore),
        }
    
    def detect_trend_exhaustion(self, prices: List[float] = None) -> Dict[str, float]:
        """
        Detect trend exhaustion signals.
        
        Signs of exhaustion:
        - Decreasing momentum
        - Higher highs with lower closes (distribution)
        - Lower lows with higher closes (accumulation)
        
        Args:
            prices: Price list
        
        Returns:
            Dict with exhaustion metrics
        """
        prices = prices or list(self.prices)
        highs = list(self.highs) if self.highs else prices
        lows = list(self.lows) if self.lows else prices
        
        if len(prices) < 10:
            return {
                'momentum_decay': 0.0,
                'distribution_signal': 0.0,
                'accumulation_signal': 0.0,
                'exhaustion_score': 0.0,
            }
        
        # Momentum decay (comparing recent to earlier momentum)
        recent_mom = (prices[-1] - prices[-5]) / prices[-5] if prices[-5] > 0 else 0
        earlier_mom = (prices[-5] - prices[-10]) / prices[-10] if prices[-10] > 0 else 0
        
        momentum_decay = 0.0
        if earlier_mom != 0:
            momentum_decay = 1 - abs(recent_mom / earlier_mom) if abs(earlier_mom) > abs(recent_mom) else 0
        
        # Distribution (higher highs but lower closes - bearish)
        recent_highs = highs[-5:]
        recent_closes = prices[-5:]
        
        high_trend = np.polyfit(range(len(recent_highs)), recent_highs, 1)[0] if len(recent_highs) >= 2 else 0
        close_trend = np.polyfit(range(len(recent_closes)), recent_closes, 1)[0] if len(recent_closes) >= 2 else 0
        
        distribution_signal = max(0, high_trend - close_trend) / max(abs(high_trend), abs(close_trend), 0.001)
        
        # Accumulation (lower lows but higher closes - bullish)
        recent_lows = lows[-5:]
        low_trend = np.polyfit(range(len(recent_lows)), recent_lows, 1)[0] if len(recent_lows) >= 2 else 0
        
        accumulation_signal = max(0, close_trend - low_trend) / max(abs(low_trend), abs(close_trend), 0.001)
        
        # Combined exhaustion score
        exhaustion_score = momentum_decay * max(distribution_signal, accumulation_signal)
        
        return {
            'momentum_decay': float(momentum_decay),
            'distribution_signal': float(distribution_signal),
            'accumulation_signal': float(accumulation_signal),
            'exhaustion_score': float(exhaustion_score),
        }
    
    def calc_all_features(
        self,
        prices: List[float] = None,
        volumes: List[int] = None
    ) -> Dict[str, float]:
        """
        Calculate all technical pattern features.
        
        Returns:
            Dict with all 7 technical pattern features
        """
        prices = prices or list(self.prices)
        volumes = volumes or list(self.volumes)
        
        orb = self.detect_opening_range_breakout(prices)
        sr = self.detect_support_resistance(prices)
        vp = self.detect_volume_profile(prices, volumes)
        vwap = self.calc_vwap_bands(prices)
        exhaust = self.detect_trend_exhaustion(prices)
        
        features = {
            # ORB features
            'orb_breakout_up': float(orb['breakout_up']),
            'orb_breakout_down': float(orb['breakout_down']),
            'orb_range_position': orb['range_position'],
            
            # S/R distance
            'sr_support_distance': sr['support_distance_pct'],
            'sr_resistance_distance': sr['resistance_distance_pct'],
            
            # VWAP
            'vwap_zscore': vwap['vwap_zscore'],
            
            # Volume Profile / Exhaustion
            'poc_distance': vp['poc_distance_pct'],
        }
        
        self._last_features = features
        return features

