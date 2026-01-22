#!/usr/bin/env python3
"""
MFT Trading System - External Data Service
============================================
REST API for external market data:
- Option chain data from NSE
- FII/DII participation data
- Economic calendar events

Port: 8012
"""

import os
import sys
import json
import time
import logging
import asyncio
from datetime import datetime, date, timedelta
from typing import Dict, List, Optional, Any

# Add parent directory for common imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'common'))

try:
    from config_loader import ConfigLoader
except ImportError:
    ConfigLoader = None

import aiohttp
from aiohttp import web
import redis.asyncio as redis
from prometheus_client import Counter, Gauge, Histogram, generate_latest, CONTENT_TYPE_LATEST

from nse_scraper import NSEScraper, OptionChain, FIIDIIData
from economic_calendar import EconomicCalendar, CalendarEvent, EventType

logger = logging.getLogger(__name__)


# =============================================================================
# Prometheus Metrics
# =============================================================================

REQUEST_COUNT = Counter(
    'mft_external_data_requests_total',
    'Total requests',
    ['endpoint', 'status']
)

REQUEST_LATENCY = Histogram(
    'mft_external_data_request_duration_seconds',
    'Request duration',
    ['endpoint']
)

CACHE_HITS = Counter(
    'mft_external_data_cache_hits_total',
    'Cache hits',
    ['data_type']
)

CACHE_MISSES = Counter(
    'mft_external_data_cache_misses_total',
    'Cache misses',
    ['data_type']
)

NSE_SCRAPE_ERRORS = Counter(
    'mft_external_data_nse_errors_total',
    'NSE scraping errors'
)

SERVICE_UPTIME = Gauge(
    'mft_external_data_uptime_seconds',
    'Service uptime'
)


# =============================================================================
# Redis Cache
# =============================================================================

class DataCache:
    """Redis-based cache for external data."""
    
    # Cache TTLs in seconds
    OPTION_CHAIN_TTL = 60       # 1 minute
    FII_DII_TTL = 300           # 5 minutes
    CALENDAR_TTL = 3600         # 1 hour
    MARKET_STATUS_TTL = 30      # 30 seconds
    
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
    
    async def get(self, key: str) -> Optional[Dict]:
        """Get cached data."""
        try:
            data = await self.redis.get(key)
            if data:
                CACHE_HITS.labels(data_type=key.split(':')[1]).inc()
                return json.loads(data)
            CACHE_MISSES.labels(data_type=key.split(':')[1]).inc()
            return None
        except Exception as e:
            logger.error(f"Cache get error: {e}")
            return None
    
    async def set(self, key: str, value: Dict, ttl: int):
        """Set cached data."""
        try:
            await self.redis.setex(key, ttl, json.dumps(value))
        except Exception as e:
            logger.error(f"Cache set error: {e}")
    
    async def delete(self, key: str):
        """Delete cached data."""
        try:
            await self.redis.delete(key)
        except Exception as e:
            logger.error(f"Cache delete error: {e}")
    
    # Specific cache methods
    async def get_option_chain(self, symbol: str) -> Optional[Dict]:
        return await self.get(f"mft:oc:{symbol.upper()}")
    
    async def set_option_chain(self, symbol: str, data: Dict):
        await self.set(f"mft:oc:{symbol.upper()}", data, self.OPTION_CHAIN_TTL)
    
    async def get_fii_dii(self) -> Optional[Dict]:
        return await self.get("mft:fiidii:latest")
    
    async def set_fii_dii(self, data: Dict):
        await self.set("mft:fiidii:latest", data, self.FII_DII_TTL)
    
    async def get_calendar(self) -> Optional[Dict]:
        return await self.get("mft:calendar:events")
    
    async def set_calendar(self, data: Dict):
        await self.set("mft:calendar:events", data, self.CALENDAR_TTL)


# =============================================================================
# External Data Service
# =============================================================================

class ExternalDataService:
    """Main external data service."""
    
    def __init__(self, config: Dict):
        self.config = config
        self.host = config.get('host', '0.0.0.0')
        self.port = config.get('port', 8012)
        
        # Components
        self.scraper: Optional[NSEScraper] = None
        self.calendar = EconomicCalendar()
        self.cache: Optional[DataCache] = None
        self.redis: Optional[redis.Redis] = None
        
        # Stats
        self.start_time = datetime.utcnow()
        
        # HTTP app
        self.app = web.Application()
        self._setup_routes()
    
    def _setup_routes(self):
        """Setup HTTP routes."""
        self.app.router.add_get('/health', self.health_handler)
        self.app.router.add_get('/metrics', self.metrics_handler)
        
        # Data endpoints
        self.app.router.add_get('/fii-dii', self.fii_dii_handler)
        self.app.router.add_get('/calendar', self.calendar_handler)
        self.app.router.add_get('/option-chain/{symbol}', self.option_chain_handler)
        self.app.router.add_get('/market-status', self.market_status_handler)
        
        # Additional endpoints
        self.app.router.add_get('/expiry', self.expiry_handler)
        self.app.router.add_get('/holidays', self.holidays_handler)
        self.app.router.add_get('/pcr/{symbol}', self.pcr_handler)
        self.app.router.add_get('/max-pain/{symbol}', self.max_pain_handler)
        
        # Cache management
        self.app.router.add_post('/cache/clear', self.clear_cache_handler)
    
    async def start(self):
        """Start the service."""
        logger.info(f"Starting External Data Service on {self.host}:{self.port}")
        
        # Initialize Redis
        redis_config = self.config.get('redis', {})
        self.redis = redis.Redis(
            host=redis_config.get('host', 'redis-master'),
            port=redis_config.get('port', 6379),
            password=redis_config.get('password', ''),
            decode_responses=True
        )
        self.cache = DataCache(self.redis)
        
        # Initialize scraper
        self.scraper = NSEScraper()
        
        # Start uptime updater
        asyncio.create_task(self._update_uptime())
        
        # Start web server
        runner = web.AppRunner(self.app)
        await runner.setup()
        site = web.TCPSite(runner, self.host, self.port)
        await site.start()
        
        logger.info(f"External Data Service running on http://{self.host}:{self.port}")
    
    async def _update_uptime(self):
        """Update uptime metric."""
        while True:
            elapsed = (datetime.utcnow() - self.start_time).total_seconds()
            SERVICE_UPTIME.set(elapsed)
            await asyncio.sleep(10)
    
    # =========================================================================
    # HTTP Handlers
    # =========================================================================
    
    async def health_handler(self, request: web.Request) -> web.Response:
        """Health check endpoint."""
        # Check Redis connection
        redis_ok = False
        try:
            await self.redis.ping()
            redis_ok = True
        except:
            pass
        
        status = 'healthy' if redis_ok else 'degraded'
        
        return web.json_response({
            'status': status,
            'service': 'mft-external-data',
            'version': '1.0.0',
            'uptime_seconds': (datetime.utcnow() - self.start_time).total_seconds(),
            'redis_connected': redis_ok
        })
    
    async def metrics_handler(self, request: web.Request) -> web.Response:
        """Prometheus metrics endpoint."""
        return web.Response(
            body=generate_latest(),
            content_type=CONTENT_TYPE_LATEST
        )
    
    async def fii_dii_handler(self, request: web.Request) -> web.Response:
        """Get FII/DII participation data."""
        start = time.time()
        
        try:
            # Check cache first
            cached = await self.cache.get_fii_dii()
            if cached:
                REQUEST_COUNT.labels(endpoint='fii-dii', status='200').inc()
                REQUEST_LATENCY.labels(endpoint='fii-dii').observe(time.time() - start)
                return web.json_response({
                    'data': cached,
                    'cached': True
                })
            
            # Fetch fresh data
            data = await self.scraper.get_fii_dii_data()
            
            if data:
                result = data.to_dict()
                await self.cache.set_fii_dii(result)
                
                REQUEST_COUNT.labels(endpoint='fii-dii', status='200').inc()
                REQUEST_LATENCY.labels(endpoint='fii-dii').observe(time.time() - start)
                
                return web.json_response({
                    'data': result,
                    'cached': False
                })
            else:
                REQUEST_COUNT.labels(endpoint='fii-dii', status='503').inc()
                NSE_SCRAPE_ERRORS.inc()
                return web.json_response({
                    'error': 'Failed to fetch FII/DII data',
                    'message': 'NSE data unavailable'
                }, status=503)
                
        except Exception as e:
            logger.error(f"FII/DII handler error: {e}")
            REQUEST_COUNT.labels(endpoint='fii-dii', status='500').inc()
            return web.json_response({
                'error': str(e)
            }, status=500)
    
    async def calendar_handler(self, request: web.Request) -> web.Response:
        """Get economic calendar events."""
        start = time.time()
        
        try:
            # Parse query params
            days = int(request.query.get('days', 30))
            event_type = request.query.get('type')
            
            # Check cache
            cache_key = f"calendar_{days}_{event_type or 'all'}"
            cached = await self.cache.get_calendar()
            
            if cached and cached.get('cache_key') == cache_key:
                REQUEST_COUNT.labels(endpoint='calendar', status='200').inc()
                REQUEST_LATENCY.labels(endpoint='calendar').observe(time.time() - start)
                return web.json_response({
                    'data': cached,
                    'cached': True
                })
            
            # Get events
            start_date = date.today()
            end_date = start_date + timedelta(days=days)
            
            event_types = None
            if event_type:
                try:
                    event_types = [EventType(event_type.upper())]
                except ValueError:
                    pass
            
            events = self.calendar.get_events(start_date, end_date, event_types)
            
            result = {
                'cache_key': cache_key,
                'start_date': start_date.isoformat(),
                'end_date': end_date.isoformat(),
                'total_events': len(events),
                'events': [e.to_dict() for e in events]
            }
            
            await self.cache.set_calendar(result)
            
            REQUEST_COUNT.labels(endpoint='calendar', status='200').inc()
            REQUEST_LATENCY.labels(endpoint='calendar').observe(time.time() - start)
            
            return web.json_response({
                'data': result,
                'cached': False
            })
            
        except Exception as e:
            logger.error(f"Calendar handler error: {e}")
            REQUEST_COUNT.labels(endpoint='calendar', status='500').inc()
            return web.json_response({
                'error': str(e)
            }, status=500)
    
    async def option_chain_handler(self, request: web.Request) -> web.Response:
        """Get option chain for a symbol."""
        start = time.time()
        symbol = request.match_info['symbol'].upper()
        
        try:
            # Check cache
            cached = await self.cache.get_option_chain(symbol)
            if cached:
                REQUEST_COUNT.labels(endpoint='option-chain', status='200').inc()
                REQUEST_LATENCY.labels(endpoint='option-chain').observe(time.time() - start)
                return web.json_response({
                    'data': cached,
                    'cached': True
                })
            
            # Fetch fresh data
            data = await self.scraper.get_option_chain(symbol)
            
            if data:
                result = data.to_dict()
                await self.cache.set_option_chain(symbol, result)
                
                REQUEST_COUNT.labels(endpoint='option-chain', status='200').inc()
                REQUEST_LATENCY.labels(endpoint='option-chain').observe(time.time() - start)
                
                return web.json_response({
                    'data': result,
                    'cached': False
                })
            else:
                REQUEST_COUNT.labels(endpoint='option-chain', status='503').inc()
                NSE_SCRAPE_ERRORS.inc()
                return web.json_response({
                    'error': f'Failed to fetch option chain for {symbol}',
                    'message': 'NSE data unavailable'
                }, status=503)
                
        except Exception as e:
            logger.error(f"Option chain handler error: {e}")
            REQUEST_COUNT.labels(endpoint='option-chain', status='500').inc()
            return web.json_response({
                'error': str(e)
            }, status=500)
    
    async def market_status_handler(self, request: web.Request) -> web.Response:
        """Get market status."""
        start = time.time()
        
        try:
            data = await self.scraper.get_market_status()
            
            if data:
                REQUEST_COUNT.labels(endpoint='market-status', status='200').inc()
                REQUEST_LATENCY.labels(endpoint='market-status').observe(time.time() - start)
                return web.json_response({'data': data})
            else:
                # Return local calculation if NSE unavailable
                today = date.today()
                is_trading = self.calendar.is_trading_day(today)
                
                REQUEST_COUNT.labels(endpoint='market-status', status='200').inc()
                return web.json_response({
                    'data': {
                        'timestamp': datetime.now().isoformat(),
                        'is_trading_day': is_trading,
                        'source': 'local'
                    }
                })
                
        except Exception as e:
            logger.error(f"Market status handler error: {e}")
            REQUEST_COUNT.labels(endpoint='market-status', status='500').inc()
            return web.json_response({
                'error': str(e)
            }, status=500)
    
    async def expiry_handler(self, request: web.Request) -> web.Response:
        """Get expiry information."""
        try:
            today = date.today()
            next_expiry = self.calendar.get_next_expiry(today)
            monthly_expiry = self.calendar.get_monthly_expiry(today.year, today.month)
            
            return web.json_response({
                'today': today.isoformat(),
                'is_trading_day': self.calendar.is_trading_day(today),
                'next_expiry': next_expiry.isoformat(),
                'days_to_expiry': self.calendar.days_to_expiry(today),
                'is_expiry_day': next_expiry == today,
                'is_monthly_expiry': self.calendar.is_monthly_expiry(next_expiry),
                'monthly_expiry': monthly_expiry.isoformat()
            })
            
        except Exception as e:
            logger.error(f"Expiry handler error: {e}")
            return web.json_response({'error': str(e)}, status=500)
    
    async def holidays_handler(self, request: web.Request) -> web.Response:
        """Get holiday list."""
        try:
            year = int(request.query.get('year', date.today().year))
            holidays = self.calendar.get_holidays(year)
            
            return web.json_response({
                'year': year,
                'total': len(holidays),
                'holidays': holidays
            })
            
        except Exception as e:
            logger.error(f"Holidays handler error: {e}")
            return web.json_response({'error': str(e)}, status=500)
    
    async def pcr_handler(self, request: web.Request) -> web.Response:
        """Get Put-Call Ratio for a symbol."""
        symbol = request.match_info['symbol'].upper()
        
        try:
            # Check cache or fetch
            cached = await self.cache.get_option_chain(symbol)
            
            if cached:
                return web.json_response({
                    'symbol': symbol,
                    'pcr_oi': cached.get('pcr_oi', 0),
                    'total_ce_oi': cached.get('total_ce_oi', 0),
                    'total_pe_oi': cached.get('total_pe_oi', 0),
                    'timestamp': cached.get('timestamp'),
                    'cached': True
                })
            
            # Fetch fresh
            data = await self.scraper.get_option_chain(symbol)
            
            if data:
                await self.cache.set_option_chain(symbol, data.to_dict())
                
                return web.json_response({
                    'symbol': symbol,
                    'pcr_oi': data.pcr_oi,
                    'total_ce_oi': data.total_ce_oi,
                    'total_pe_oi': data.total_pe_oi,
                    'timestamp': data.timestamp.isoformat(),
                    'cached': False
                })
            else:
                return web.json_response({
                    'error': f'Failed to fetch PCR for {symbol}'
                }, status=503)
                
        except Exception as e:
            logger.error(f"PCR handler error: {e}")
            return web.json_response({'error': str(e)}, status=500)
    
    async def max_pain_handler(self, request: web.Request) -> web.Response:
        """Get Max Pain for a symbol."""
        symbol = request.match_info['symbol'].upper()
        
        try:
            # Check cache or fetch
            cached = await self.cache.get_option_chain(symbol)
            
            if cached:
                return web.json_response({
                    'symbol': symbol,
                    'max_pain': cached.get('max_pain', 0),
                    'spot_price': cached.get('spot_price', 0),
                    'expiry_date': cached.get('expiry_date'),
                    'timestamp': cached.get('timestamp'),
                    'cached': True
                })
            
            # Fetch fresh
            data = await self.scraper.get_option_chain(symbol)
            
            if data:
                await self.cache.set_option_chain(symbol, data.to_dict())
                
                return web.json_response({
                    'symbol': symbol,
                    'max_pain': data.max_pain,
                    'spot_price': data.spot_price,
                    'expiry_date': data.expiry_date,
                    'timestamp': data.timestamp.isoformat(),
                    'cached': False
                })
            else:
                return web.json_response({
                    'error': f'Failed to fetch Max Pain for {symbol}'
                }, status=503)
                
        except Exception as e:
            logger.error(f"Max Pain handler error: {e}")
            return web.json_response({'error': str(e)}, status=500)
    
    async def clear_cache_handler(self, request: web.Request) -> web.Response:
        """Clear cache."""
        try:
            data_type = request.query.get('type')
            
            if data_type == 'option-chain':
                symbol = request.query.get('symbol', '*')
                await self.cache.delete(f"mft:oc:{symbol.upper()}")
            elif data_type == 'fii-dii':
                await self.cache.delete("mft:fiidii:latest")
            elif data_type == 'calendar':
                await self.cache.delete("mft:calendar:events")
            else:
                # Clear all
                keys = await self.redis.keys("mft:*")
                for key in keys:
                    await self.redis.delete(key)
            
            return web.json_response({
                'status': 'success',
                'message': f'Cache cleared for {data_type or "all"}'
            })
            
        except Exception as e:
            logger.error(f"Clear cache error: {e}")
            return web.json_response({'error': str(e)}, status=500)
    
    async def cleanup(self):
        """Cleanup resources."""
        if self.scraper:
            await self.scraper.close()
        if self.redis:
            await self.redis.close()


# =============================================================================
# Main
# =============================================================================

def load_config() -> Dict:
    """Load configuration."""
    config = {
        'host': '0.0.0.0',
        'port': 8012,
        'redis': {
            'host': 'redis-master',
            'port': 6379,
            'password': ''
        }
    }
    
    # Try config loader
    if ConfigLoader:
        try:
            loader = ConfigLoader()
            
            # Redis config
            redis_cfg = loader.get('redis', {})
            if redis_cfg:
                config['redis']['host'] = redis_cfg.get('host', config['redis']['host'])
                config['redis']['port'] = redis_cfg.get('port', config['redis']['port'])
            
            # Service config
            svc_cfg = loader.get('external_data_service', {})
            if svc_cfg:
                config['host'] = svc_cfg.get('host', config['host'])
                config['port'] = svc_cfg.get('port', config['port'])
                
        except Exception as e:
            logger.warning(f"Error loading config: {e}")
    
    # Environment overrides
    config['host'] = os.getenv('EXTERNAL_DATA_HOST', config['host'])
    config['port'] = int(os.getenv('EXTERNAL_DATA_PORT', config['port']))
    config['redis']['host'] = os.getenv('REDIS_HOST', config['redis']['host'])
    config['redis']['port'] = int(os.getenv('REDIS_PORT', config['redis']['port']))
    config['redis']['password'] = os.getenv('REDIS_PASSWORD', config['redis']['password'])
    
    return config


async def main():
    """Main entry point."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    logger = logging.getLogger(__name__)
    
    config = load_config()
    logger.info(f"Starting with config: host={config['host']}, port={config['port']}")
    
    service = ExternalDataService(config)
    await service.start()
    
    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:
        logger.info("Shutting down...")
        await service.cleanup()


if __name__ == '__main__':
    asyncio.run(main())

