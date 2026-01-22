#!/usr/bin/env python3
"""
MFT Trading System - NSE Data Scraper
======================================
Scrape NSE website for:
- Option chain data
- FII/DII participation data
- Market statistics
"""

import os
import json
import time
import logging
import asyncio
from datetime import datetime, date
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field, asdict

import aiohttp
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


# =============================================================================
# Data Structures
# =============================================================================

@dataclass
class OptionData:
    """Single option contract data."""
    strike_price: float
    expiry_date: str
    option_type: str  # CE or PE
    
    # Call/Put specific
    open_interest: int = 0
    change_in_oi: int = 0
    volume: int = 0
    iv: float = 0.0
    ltp: float = 0.0
    bid_qty: int = 0
    bid_price: float = 0.0
    ask_price: float = 0.0
    ask_qty: int = 0
    
    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class OptionChain:
    """Complete option chain for a symbol."""
    symbol: str
    spot_price: float
    timestamp: datetime
    expiry_date: str
    
    options: List[OptionData] = field(default_factory=list)
    
    # Summary metrics
    total_ce_oi: int = 0
    total_pe_oi: int = 0
    pcr_oi: float = 0.0
    max_pain: float = 0.0
    
    def to_dict(self) -> Dict:
        return {
            'symbol': self.symbol,
            'spot_price': self.spot_price,
            'timestamp': self.timestamp.isoformat(),
            'expiry_date': self.expiry_date,
            'options': [o.to_dict() for o in self.options],
            'total_ce_oi': self.total_ce_oi,
            'total_pe_oi': self.total_pe_oi,
            'pcr_oi': self.pcr_oi,
            'max_pain': self.max_pain
        }


@dataclass
class FIIDIIData:
    """FII/DII participation data."""
    date: str
    
    # FII data (in crores)
    fii_buy: float = 0.0
    fii_sell: float = 0.0
    fii_net: float = 0.0
    
    # DII data (in crores)
    dii_buy: float = 0.0
    dii_sell: float = 0.0
    dii_net: float = 0.0
    
    # Derivatives
    fii_index_futures_long: int = 0
    fii_index_futures_short: int = 0
    fii_index_options_long: int = 0
    fii_index_options_short: int = 0
    
    def to_dict(self) -> Dict:
        return asdict(self)


# =============================================================================
# NSE Scraper
# =============================================================================

class NSEScraper:
    """Scrape NSE website for market data."""
    
    # NSE API endpoints
    BASE_URL = "https://www.nseindia.com"
    OPTION_CHAIN_URL = "https://www.nseindia.com/api/option-chain-indices"
    OPTION_CHAIN_EQUITIES_URL = "https://www.nseindia.com/api/option-chain-equities"
    FII_DII_URL = "https://www.nseindia.com/api/fiidiiTradeReact"
    MARKET_STATUS_URL = "https://www.nseindia.com/api/marketStatus"
    
    # Headers to mimic browser
    HEADERS = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'application/json, text/javascript, */*; q=0.01',
        'Accept-Language': 'en-US,en;q=0.9',
        'Accept-Encoding': 'gzip, deflate, br',
        'Referer': 'https://www.nseindia.com/',
        'X-Requested-With': 'XMLHttpRequest',
        'Connection': 'keep-alive',
    }
    
    def __init__(self, cache_ttl_seconds: int = 60):
        self.cache_ttl = cache_ttl_seconds
        self._session: Optional[aiohttp.ClientSession] = None
        self._cookies: Dict = {}
        self._last_cookie_refresh = 0
        
    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None or self._session.closed:
            connector = aiohttp.TCPConnector(ssl=False)
            timeout = aiohttp.ClientTimeout(total=30)
            self._session = aiohttp.ClientSession(
                connector=connector,
                timeout=timeout,
                headers=self.HEADERS
            )
        return self._session
    
    async def _refresh_cookies(self) -> bool:
        """Refresh cookies by visiting main page."""
        # Only refresh every 5 minutes
        if time.time() - self._last_cookie_refresh < 300:
            return True
            
        try:
            session = await self._get_session()
            async with session.get(self.BASE_URL) as response:
                if response.status == 200:
                    self._cookies = {c.key: c.value for c in session.cookie_jar}
                    self._last_cookie_refresh = time.time()
                    logger.info("NSE cookies refreshed successfully")
                    return True
                else:
                    logger.warning(f"Failed to refresh cookies: {response.status}")
                    return False
        except Exception as e:
            logger.error(f"Error refreshing cookies: {e}")
            return False
    
    async def _fetch_json(self, url: str, params: Dict = None) -> Optional[Dict]:
        """Fetch JSON from NSE API."""
        await self._refresh_cookies()
        
        try:
            session = await self._get_session()
            async with session.get(url, params=params) as response:
                if response.status == 200:
                    return await response.json()
                else:
                    logger.warning(f"NSE API returned {response.status} for {url}")
                    return None
        except Exception as e:
            logger.error(f"Error fetching {url}: {e}")
            return None
    
    # =========================================================================
    # Option Chain
    # =========================================================================
    
    async def get_option_chain(self, symbol: str) -> Optional[OptionChain]:
        """Get option chain for a symbol."""
        symbol = symbol.upper()
        
        # Determine URL based on symbol
        if symbol in ('NIFTY', 'BANKNIFTY', 'NIFTYIT', 'FINNIFTY'):
            url = self.OPTION_CHAIN_URL
        else:
            url = self.OPTION_CHAIN_EQUITIES_URL
        
        data = await self._fetch_json(url, {'symbol': symbol})
        
        if not data or 'records' not in data:
            logger.warning(f"No option chain data for {symbol}")
            return None
        
        try:
            records = data['records']
            filtered = data.get('filtered', {})
            
            # Get spot price
            spot_price = records.get('underlyingValue', 0)
            
            # Get expiry dates
            expiry_dates = records.get('expiryDates', [])
            current_expiry = expiry_dates[0] if expiry_dates else ''
            
            # Parse options
            options = []
            total_ce_oi = 0
            total_pe_oi = 0
            
            for item in records.get('data', []):
                strike = item.get('strikePrice', 0)
                expiry = item.get('expiryDate', current_expiry)
                
                # Call option
                if 'CE' in item:
                    ce = item['CE']
                    opt = OptionData(
                        strike_price=strike,
                        expiry_date=expiry,
                        option_type='CE',
                        open_interest=ce.get('openInterest', 0),
                        change_in_oi=ce.get('changeinOpenInterest', 0),
                        volume=ce.get('totalTradedVolume', 0),
                        iv=ce.get('impliedVolatility', 0),
                        ltp=ce.get('lastPrice', 0),
                        bid_qty=ce.get('bidQty', 0),
                        bid_price=ce.get('bidprice', 0),
                        ask_price=ce.get('askPrice', 0),
                        ask_qty=ce.get('askQty', 0)
                    )
                    options.append(opt)
                    total_ce_oi += opt.open_interest
                
                # Put option
                if 'PE' in item:
                    pe = item['PE']
                    opt = OptionData(
                        strike_price=strike,
                        expiry_date=expiry,
                        option_type='PE',
                        open_interest=pe.get('openInterest', 0),
                        change_in_oi=pe.get('changeinOpenInterest', 0),
                        volume=pe.get('totalTradedVolume', 0),
                        iv=pe.get('impliedVolatility', 0),
                        ltp=pe.get('lastPrice', 0),
                        bid_qty=pe.get('bidQty', 0),
                        bid_price=pe.get('bidprice', 0),
                        ask_price=pe.get('askPrice', 0),
                        ask_qty=pe.get('askQty', 0)
                    )
                    options.append(opt)
                    total_pe_oi += opt.open_interest
            
            # Calculate PCR
            pcr_oi = total_pe_oi / total_ce_oi if total_ce_oi > 0 else 0
            
            # Calculate Max Pain (simplified)
            max_pain = self._calculate_max_pain(options, spot_price)
            
            return OptionChain(
                symbol=symbol,
                spot_price=spot_price,
                timestamp=datetime.now(),
                expiry_date=current_expiry,
                options=options,
                total_ce_oi=total_ce_oi,
                total_pe_oi=total_pe_oi,
                pcr_oi=round(pcr_oi, 2),
                max_pain=max_pain
            )
            
        except Exception as e:
            logger.error(f"Error parsing option chain: {e}")
            return None
    
    def _calculate_max_pain(self, options: List[OptionData], spot: float) -> float:
        """Calculate max pain strike price."""
        if not options:
            return spot
        
        # Group by strike
        strikes = {}
        for opt in options:
            if opt.strike_price not in strikes:
                strikes[opt.strike_price] = {'ce_oi': 0, 'pe_oi': 0}
            
            if opt.option_type == 'CE':
                strikes[opt.strike_price]['ce_oi'] = opt.open_interest
            else:
                strikes[opt.strike_price]['pe_oi'] = opt.open_interest
        
        # Calculate pain at each strike
        min_pain = float('inf')
        max_pain_strike = spot
        
        for test_strike in strikes.keys():
            total_pain = 0
            
            for strike, data in strikes.items():
                # CE pain: if spot > strike, CE writers lose
                if test_strike > strike:
                    total_pain += data['ce_oi'] * (test_strike - strike)
                
                # PE pain: if spot < strike, PE writers lose
                if test_strike < strike:
                    total_pain += data['pe_oi'] * (strike - test_strike)
            
            if total_pain < min_pain:
                min_pain = total_pain
                max_pain_strike = test_strike
        
        return max_pain_strike
    
    # =========================================================================
    # FII/DII Data
    # =========================================================================
    
    async def get_fii_dii_data(self) -> Optional[FIIDIIData]:
        """Get FII/DII participation data."""
        data = await self._fetch_json(self.FII_DII_URL)
        
        if not data:
            logger.warning("No FII/DII data available")
            return None
        
        try:
            fii_dii = FIIDIIData(date=date.today().isoformat())
            
            for item in data:
                category = item.get('category', '')
                
                if category == 'FII/FPI':
                    fii_dii.fii_buy = float(item.get('buyValue', 0))
                    fii_dii.fii_sell = float(item.get('sellValue', 0))
                    fii_dii.fii_net = float(item.get('netValue', 0))
                    
                elif category == 'DII':
                    fii_dii.dii_buy = float(item.get('buyValue', 0))
                    fii_dii.dii_sell = float(item.get('sellValue', 0))
                    fii_dii.dii_net = float(item.get('netValue', 0))
            
            return fii_dii
            
        except Exception as e:
            logger.error(f"Error parsing FII/DII data: {e}")
            return None
    
    async def get_fii_derivatives_data(self) -> Optional[Dict]:
        """Get FII derivatives (F&O) data."""
        # This endpoint may require different handling
        url = "https://www.nseindia.com/api/reports"
        params = {'archives': '[{"name":"FO_PARTICIPANT_VOL"}]'}
        
        data = await self._fetch_json(url, params)
        
        if not data:
            return None
        
        try:
            # Parse FII derivatives positions
            result = {
                'date': date.today().isoformat(),
                'index_futures': {
                    'fii_long': 0,
                    'fii_short': 0,
                    'fii_net': 0
                },
                'index_options': {
                    'fii_long': 0,
                    'fii_short': 0,
                    'fii_net': 0
                }
            }
            
            # Parse based on actual data structure
            return result
            
        except Exception as e:
            logger.error(f"Error parsing FII derivatives data: {e}")
            return None
    
    # =========================================================================
    # Market Status
    # =========================================================================
    
    async def get_market_status(self) -> Optional[Dict]:
        """Get current market status."""
        data = await self._fetch_json(self.MARKET_STATUS_URL)
        
        if not data:
            return None
        
        try:
            result = {
                'timestamp': datetime.now().isoformat(),
                'markets': []
            }
            
            for market in data.get('marketState', []):
                result['markets'].append({
                    'market': market.get('market', ''),
                    'status': market.get('marketStatus', ''),
                    'trade_date': market.get('tradeDate', ''),
                    'start_time': market.get('startTime', ''),
                    'end_time': market.get('endTime', '')
                })
            
            return result
            
        except Exception as e:
            logger.error(f"Error parsing market status: {e}")
            return None
    
    # =========================================================================
    # Cleanup
    # =========================================================================
    
    async def close(self):
        """Close the session."""
        if self._session and not self._session.closed:
            await self._session.close()


# =============================================================================
# Convenience Functions
# =============================================================================

async def get_nifty_option_chain() -> Optional[OptionChain]:
    """Quick function to get NIFTY option chain."""
    scraper = NSEScraper()
    try:
        return await scraper.get_option_chain('NIFTY')
    finally:
        await scraper.close()


async def get_banknifty_option_chain() -> Optional[OptionChain]:
    """Quick function to get BANKNIFTY option chain."""
    scraper = NSEScraper()
    try:
        return await scraper.get_option_chain('BANKNIFTY')
    finally:
        await scraper.close()

