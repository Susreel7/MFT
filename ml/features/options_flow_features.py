"""
MFT Trading System - Options Flow Features
==========================================

Options order flow often predicts underlying moves.
"Smart money" trades options first, then spot moves.

Key Features:
- Unusual Options Activity (UOA)
- Gamma Exposure (GEX) - predicts pinning/acceleration
- Max Pain - expiry day magnet
- IV Surface Slope - skew and term structure
- Put/Call Volume Ratio

These features are especially powerful for index options trading.
"""

import numpy as np
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime, date
import math


@dataclass
class OptionData:
    """Single option contract data"""
    strike: float
    expiry: date
    option_type: str  # 'CE' or 'PE'
    ltp: float
    volume: int
    oi: int
    iv: float
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    vega: float = 0.0


class OptionsFlowFeatures:
    """
    Options order flow features for predicting underlying moves.
    
    Smart money often trades options before moving the underlying.
    These features detect that activity.
    """
    
    def __init__(self, spot: float = 0.0):
        """
        Initialize options flow calculator.
        
        Args:
            spot: Current spot price
        """
        self.spot = spot
        self.chain: Dict[float, Dict] = {}  # strike -> {ce: OptionData, pe: OptionData}
        
        # Historical averages for UOA detection
        self.avg_call_volume = 0.0
        self.avg_put_volume = 0.0
        self.avg_call_oi = 0.0
        self.avg_put_oi = 0.0
        
        # Cached features
        self._last_features: Dict = {}
    
    def update_spot(self, spot: float):
        """Update spot price"""
        self.spot = spot
    
    def update_chain(self, chain_data: Dict):
        """
        Update option chain data.
        
        Args:
            chain_data: Dict mapping strike -> option data
        """
        self.chain = chain_data
        self._update_averages()
    
    def _update_averages(self):
        """Update rolling averages for UOA detection"""
        call_vols = []
        put_vols = []
        call_ois = []
        put_ois = []
        
        for strike, data in self.chain.items():
            if 'ce' in data:
                call_vols.append(data['ce'].get('volume', 0))
                call_ois.append(data['ce'].get('oi', 0))
            if 'pe' in data:
                put_vols.append(data['pe'].get('volume', 0))
                put_ois.append(data['pe'].get('oi', 0))
        
        # Use exponential smoothing
        alpha = 0.2
        if call_vols:
            new_avg = np.mean(call_vols)
            self.avg_call_volume = alpha * new_avg + (1 - alpha) * self.avg_call_volume if self.avg_call_volume else new_avg
        if put_vols:
            new_avg = np.mean(put_vols)
            self.avg_put_volume = alpha * new_avg + (1 - alpha) * self.avg_put_volume if self.avg_put_volume else new_avg
        if call_ois:
            new_avg = np.mean(call_ois)
            self.avg_call_oi = alpha * new_avg + (1 - alpha) * self.avg_call_oi if self.avg_call_oi else new_avg
        if put_ois:
            new_avg = np.mean(put_ois)
            self.avg_put_oi = alpha * new_avg + (1 - alpha) * self.avg_put_oi if self.avg_put_oi else new_avg
    
    def calc_unusual_options_activity(self) -> Dict[str, float]:
        """
        Detect unusual options activity (UOA).
        
        UOA often indicates smart money positioning before big moves.
        Volume/OI ratios > 2x normal = unusual activity.
        
        Returns:
            Dict with UOA metrics
        """
        total_call_volume = 0
        total_put_volume = 0
        total_call_oi = 0
        total_put_oi = 0
        unusual_calls = 0
        unusual_puts = 0
        
        for strike, data in self.chain.items():
            if 'ce' in data:
                vol = data['ce'].get('volume', 0)
                oi = data['ce'].get('oi', 0)
                total_call_volume += vol
                total_call_oi += oi
                
                # Check if unusual
                if self.avg_call_volume > 0 and vol > 2 * self.avg_call_volume:
                    unusual_calls += 1
            
            if 'pe' in data:
                vol = data['pe'].get('volume', 0)
                oi = data['pe'].get('oi', 0)
                total_put_volume += vol
                total_put_oi += oi
                
                if self.avg_put_volume > 0 and vol > 2 * self.avg_put_volume:
                    unusual_puts += 1
        
        # Calculate ratios
        call_vol_ratio = total_call_volume / self.avg_call_volume if self.avg_call_volume > 0 else 1.0
        put_vol_ratio = total_put_volume / self.avg_put_volume if self.avg_put_volume > 0 else 1.0
        
        # Volume-weighted direction
        total_vol = total_call_volume + total_put_volume
        if total_vol > 0:
            call_dominance = total_call_volume / total_vol
        else:
            call_dominance = 0.5
        
        return {
            'call_vol_ratio': float(call_vol_ratio),
            'put_vol_ratio': float(put_vol_ratio),
            'unusual_call_count': unusual_calls,
            'unusual_put_count': unusual_puts,
            'call_dominance': float(call_dominance),  # > 0.5 = bullish flow
            'uoa_score': float((call_vol_ratio + put_vol_ratio) / 2),  # Overall activity level
        }
    
    def calc_gamma_exposure(self, spot: float = None) -> float:
        """
        Calculate net Gamma Exposure (GEX).
        
        GEX predicts pinning/acceleration:
        - POSITIVE GEX: Market makers are net short gamma
          -> They hedge by buying dips, selling rallies
          -> MEAN REVERSION expected
        
        - NEGATIVE GEX: Market makers are net long gamma
          -> They hedge same direction as move
          -> TREND ACCELERATION expected
        
        Args:
            spot: Spot price (uses stored if None)
        
        Returns:
            Total gamma exposure (positive = pinning, negative = acceleration)
        """
        spot = spot or self.spot
        if spot == 0:
            return 0.0
        
        total_gex = 0.0
        
        for strike, data in self.chain.items():
            strike = float(strike)
            
            # Call gamma (dealers typically short calls -> short gamma)
            if 'ce' in data:
                call_oi = data['ce'].get('oi', 0)
                call_gamma = data['ce'].get('gamma', self._estimate_gamma(spot, strike, 'CE'))
                # Short calls = short gamma
                total_gex -= call_oi * call_gamma * 100 * spot
            
            # Put gamma (dealers typically short puts -> long gamma)
            if 'pe' in data:
                put_oi = data['pe'].get('oi', 0)
                put_gamma = data['pe'].get('gamma', self._estimate_gamma(spot, strike, 'PE'))
                # Short puts = long gamma (puts have negative gamma but short position flips sign)
                total_gex += put_oi * put_gamma * 100 * spot
        
        return total_gex
    
    def _estimate_gamma(self, spot: float, strike: float, option_type: str) -> float:
        """
        Estimate gamma if not provided.
        
        Simple approximation based on moneyness.
        """
        moneyness = spot / strike
        
        # ATM options have highest gamma
        # Gamma decays as we move away from ATM
        atm_factor = np.exp(-0.5 * ((moneyness - 1.0) * 10) ** 2)
        
        # Base gamma estimate (very rough)
        base_gamma = 0.01  # 1% of spot per 1% move
        
        return base_gamma * atm_factor
    
    def calc_max_pain(self) -> float:
        """
        Calculate Max Pain strike.
        
        Max Pain is the strike where total option value is minimized.
        On expiry day, price tends to gravitate toward max pain.
        
        Returns:
            Max pain strike price
        """
        if not self.chain:
            return self.spot
        
        strikes = sorted([float(s) for s in self.chain.keys()])
        
        if not strikes:
            return self.spot
        
        min_pain = float('inf')
        max_pain_strike = strikes[len(strikes) // 2]
        
        for test_strike in strikes:
            total_pain = 0.0
            
            for strike, data in self.chain.items():
                strike = float(strike)
                
                # Call pain (ITM calls have value)
                if 'ce' in data:
                    call_oi = data['ce'].get('oi', 0)
                    if test_strike > strike:
                        # Call is ITM
                        total_pain += call_oi * (test_strike - strike) * 100
                
                # Put pain (ITM puts have value)
                if 'pe' in data:
                    put_oi = data['pe'].get('oi', 0)
                    if test_strike < strike:
                        # Put is ITM
                        total_pain += put_oi * (strike - test_strike) * 100
            
            if total_pain < min_pain:
                min_pain = total_pain
                max_pain_strike = test_strike
        
        return max_pain_strike
    
    def calc_max_pain_distance(self, spot: float = None) -> float:
        """
        Calculate distance from current price to max pain.
        
        Returns:
            Distance as percentage of spot
        """
        spot = spot or self.spot
        if spot == 0:
            return 0.0
        
        max_pain = self.calc_max_pain()
        return (max_pain - spot) / spot
    
    def calc_iv_surface_slope(self) -> Dict[str, float]:
        """
        Calculate IV surface characteristics.
        
        Put Skew: Elevated put IV = fear, bearish
        Call Skew: Elevated call IV = greed, bullish
        Term Structure: Front > Back = near-term uncertainty
        
        Returns:
            Dict with IV surface metrics
        """
        if not self.chain or self.spot == 0:
            return {
                'put_skew': 1.0,
                'call_skew': 1.0,
                'term_structure': 1.0,
                'atm_iv': 0.15,
                'iv_percentile': 0.5,
            }
        
        # Find ATM strike
        atm_strike = self._find_atm_strike()
        
        # Get ATM IV
        atm_iv = self._get_strike_iv(atm_strike)
        
        # 25-delta equivalent (rough approximation: ~2.5% OTM)
        otm_distance = self.spot * 0.025
        
        put_25d_strike = atm_strike - otm_distance
        call_25d_strike = atm_strike + otm_distance
        
        put_25d_iv = self._get_strike_iv(put_25d_strike, 'PE')
        call_25d_iv = self._get_strike_iv(call_25d_strike, 'CE')
        
        # Skew ratios
        put_skew = put_25d_iv / atm_iv if atm_iv > 0 else 1.0
        call_skew = call_25d_iv / atm_iv if atm_iv > 0 else 1.0
        
        # Term structure (would need multiple expiries)
        # For single expiry, use IV percentile as proxy
        all_ivs = []
        for strike, data in self.chain.items():
            if 'ce' in data and data['ce'].get('iv', 0) > 0:
                all_ivs.append(data['ce']['iv'])
            if 'pe' in data and data['pe'].get('iv', 0) > 0:
                all_ivs.append(data['pe']['iv'])
        
        iv_percentile = 0.5
        if all_ivs:
            iv_percentile = np.mean(np.array(all_ivs) <= atm_iv)
        
        return {
            'put_skew': float(put_skew),
            'call_skew': float(call_skew),
            'term_structure': 1.0,  # Placeholder for single expiry
            'atm_iv': float(atm_iv),
            'iv_percentile': float(iv_percentile),
        }
    
    def _find_atm_strike(self) -> float:
        """Find closest strike to spot"""
        if not self.chain:
            return self.spot
        
        strikes = [float(s) for s in self.chain.keys()]
        return min(strikes, key=lambda s: abs(s - self.spot))
    
    def _get_strike_iv(self, strike: float, option_type: str = None) -> float:
        """Get IV for a strike"""
        # Find closest strike
        closest = self._find_closest_strike(strike)
        
        if closest not in self.chain:
            return 0.15  # Default IV
        
        data = self.chain[closest]
        
        if option_type == 'CE' and 'ce' in data:
            return data['ce'].get('iv', 0.15)
        elif option_type == 'PE' and 'pe' in data:
            return data['pe'].get('iv', 0.15)
        else:
            # Average of CE and PE
            ce_iv = data.get('ce', {}).get('iv', 0)
            pe_iv = data.get('pe', {}).get('iv', 0)
            if ce_iv and pe_iv:
                return (ce_iv + pe_iv) / 2
            return ce_iv or pe_iv or 0.15
    
    def _find_closest_strike(self, target: float) -> float:
        """Find closest available strike"""
        if not self.chain:
            return target
        strikes = [float(s) for s in self.chain.keys()]
        return min(strikes, key=lambda s: abs(s - target))
    
    def calc_pcr(self) -> Dict[str, float]:
        """
        Calculate Put-Call Ratio metrics.
        
        PCR > 1.0: Bearish sentiment (more puts)
        PCR < 1.0: Bullish sentiment (more calls)
        Extreme PCR often signals reversal.
        
        Returns:
            Dict with PCR metrics
        """
        total_call_oi = 0
        total_put_oi = 0
        total_call_vol = 0
        total_put_vol = 0
        
        for strike, data in self.chain.items():
            if 'ce' in data:
                total_call_oi += data['ce'].get('oi', 0)
                total_call_vol += data['ce'].get('volume', 0)
            if 'pe' in data:
                total_put_oi += data['pe'].get('oi', 0)
                total_put_vol += data['pe'].get('volume', 0)
        
        pcr_oi = total_put_oi / total_call_oi if total_call_oi > 0 else 1.0
        pcr_vol = total_put_vol / total_call_vol if total_call_vol > 0 else 1.0
        
        return {
            'pcr_oi': float(pcr_oi),
            'pcr_volume': float(pcr_vol),
            'total_oi': total_call_oi + total_put_oi,
            'total_volume': total_call_vol + total_put_vol,
        }
    
    def calc_all_features(self, spot: float = None) -> Dict[str, float]:
        """
        Calculate all options flow features.
        
        Returns:
            Dict with all 8 options flow features
        """
        spot = spot or self.spot
        
        uoa = self.calc_unusual_options_activity()
        iv_surface = self.calc_iv_surface_slope()
        pcr = self.calc_pcr()
        
        features = {
            # Unusual activity
            'uoa_score': uoa['uoa_score'],
            'call_dominance': uoa['call_dominance'],
            
            # Gamma exposure
            'gex': self.calc_gamma_exposure(spot),
            
            # Max pain
            'max_pain_distance': self.calc_max_pain_distance(spot),
            
            # IV surface
            'put_skew': iv_surface['put_skew'],
            'call_skew': iv_surface['call_skew'],
            'atm_iv': iv_surface['atm_iv'],
            
            # PCR
            'pcr': pcr['pcr_oi'],
        }
        
        self._last_features = features
        return features

