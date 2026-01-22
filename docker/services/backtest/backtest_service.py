#!/usr/bin/env python3
"""
MFT Trading System - Backtest Service
======================================

REST API for running backtests:
- POST /backtest/run - Start a new backtest
- GET /backtest/{id}/status - Get backtest status
- GET /backtest/{id}/results - Get backtest results

Port: 8013
"""

import os
import sys
import json
import uuid
import logging
import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict
from concurrent.futures import ThreadPoolExecutor

# Add parent directory for common imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'common'))

try:
    from config_loader import ConfigLoader
except ImportError:
    ConfigLoader = None

from aiohttp import web
from prometheus_client import Counter, Gauge, Histogram, generate_latest, CONTENT_TYPE_LATEST

from backtest_engine import (
    BacktestEngine, BacktestConfig, OrderSide, OrderType,
    calculate_metrics, simple_ma_strategy
)

logger = logging.getLogger(__name__)


# =============================================================================
# Prometheus Metrics
# =============================================================================

REQUEST_COUNT = Counter(
    'mft_backtest_requests_total',
    'Total requests',
    ['endpoint', 'status']
)

REQUEST_LATENCY = Histogram(
    'mft_backtest_request_duration_seconds',
    'Request duration',
    ['endpoint']
)

BACKTEST_RUNS = Counter(
    'mft_backtest_runs_total',
    'Total backtests run',
    ['status']
)

ACTIVE_BACKTESTS = Gauge(
    'mft_backtest_active',
    'Currently running backtests'
)


# =============================================================================
# Backtest Job
# =============================================================================

@dataclass
class BacktestJob:
    """Backtest job tracking."""
    job_id: str
    status: str  # pending, running, completed, failed
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    
    config: Dict = None
    results: Dict = None
    error: Optional[str] = None
    progress: float = 0.0


# =============================================================================
# Backtest Service
# =============================================================================

class BacktestService:
    """REST API service for backtesting."""
    
    def __init__(self, config: Dict):
        self.config = config
        self.host = config.get('host', '0.0.0.0')
        self.port = config.get('port', 8013)
        
        # Job tracking
        self.jobs: Dict[str, BacktestJob] = {}
        self.max_concurrent = config.get('max_concurrent', 4)
        
        # Thread pool for running backtests
        self.executor = ThreadPoolExecutor(max_workers=self.max_concurrent)
        
        # HTTP app
        self.app = web.Application()
        self._setup_routes()
        
        # Stats
        self.start_time = datetime.utcnow()
    
    def _setup_routes(self):
        """Setup HTTP routes."""
        self.app.router.add_get('/health', self.health_handler)
        self.app.router.add_get('/metrics', self.metrics_handler)
        
        # Backtest endpoints
        self.app.router.add_post('/backtest/run', self.run_backtest_handler)
        self.app.router.add_get('/backtest/{job_id}/status', self.status_handler)
        self.app.router.add_get('/backtest/{job_id}/results', self.results_handler)
        self.app.router.add_get('/backtest/list', self.list_handler)
        self.app.router.add_delete('/backtest/{job_id}', self.delete_handler)
        
        # Paper trading endpoints (using backtest engine)
        self.app.router.add_get('/paper/portfolio', self.paper_portfolio_handler)
        self.app.router.add_get('/paper/trades', self.paper_trades_handler)
        self.app.router.add_get('/paper/pnl', self.paper_pnl_handler)
    
    async def start(self):
        """Start the service."""
        logger.info(f"Starting Backtest Service on {self.host}:{self.port}")
        
        runner = web.AppRunner(self.app)
        await runner.setup()
        site = web.TCPSite(runner, self.host, self.port)
        await site.start()
        
        logger.info(f"Backtest Service running on http://{self.host}:{self.port}")
    
    # =========================================================================
    # HTTP Handlers
    # =========================================================================
    
    async def health_handler(self, request: web.Request) -> web.Response:
        """Health check."""
        active = sum(1 for j in self.jobs.values() if j.status == 'running')
        
        return web.json_response({
            'status': 'healthy',
            'service': 'mft-backtest',
            'version': '1.0.0',
            'uptime_seconds': (datetime.utcnow() - self.start_time).total_seconds(),
            'active_backtests': active,
            'total_backtests': len(self.jobs)
        })
    
    async def metrics_handler(self, request: web.Request) -> web.Response:
        """Prometheus metrics."""
        return web.Response(
            body=generate_latest(),
            content_type=CONTENT_TYPE_LATEST
        )
    
    async def run_backtest_handler(self, request: web.Request) -> web.Response:
        """Start a new backtest."""
        try:
            data = await request.json()
            
            # Parse config
            config = BacktestConfig(
                start_date=datetime.fromisoformat(data.get('start_date', (datetime.now() - timedelta(days=30)).isoformat())),
                end_date=datetime.fromisoformat(data.get('end_date', datetime.now().isoformat())),
                symbols=data.get('symbols', ['NIFTY']),
                initial_capital=data.get('initial_capital', 1000000),
                slippage_bps=data.get('slippage_bps', 2.0),
                commission_per_trade=data.get('commission_per_trade', 20.0),
                strategy_params=data.get('strategy_params', {})
            )
            
            # Create job
            job_id = str(uuid.uuid4())[:8]
            job = BacktestJob(
                job_id=job_id,
                status='pending',
                created_at=datetime.utcnow(),
                config={
                    'start_date': config.start_date.isoformat(),
                    'end_date': config.end_date.isoformat(),
                    'symbols': config.symbols,
                    'initial_capital': config.initial_capital
                }
            )
            self.jobs[job_id] = job
            
            # Run backtest in thread pool
            loop = asyncio.get_event_loop()
            loop.run_in_executor(
                self.executor,
                self._run_backtest,
                job_id,
                config,
                data.get('strategy', 'simple_ma')
            )
            
            REQUEST_COUNT.labels(endpoint='run', status='202').inc()
            
            return web.json_response({
                'job_id': job_id,
                'status': 'pending',
                'message': 'Backtest started'
            }, status=202)
            
        except Exception as e:
            logger.error(f"Error starting backtest: {e}")
            REQUEST_COUNT.labels(endpoint='run', status='400').inc()
            return web.json_response({'error': str(e)}, status=400)
    
    def _run_backtest(self, job_id: str, config: BacktestConfig, strategy: str):
        """Run backtest (in thread pool)."""
        job = self.jobs.get(job_id)
        if not job:
            return
        
        try:
            job.status = 'running'
            job.started_at = datetime.utcnow()
            ACTIVE_BACKTESTS.inc()
            
            # Create engine
            engine = BacktestEngine(config)
            
            # Set strategy
            if strategy == 'simple_ma':
                engine.set_strategy(simple_ma_strategy)
            else:
                # Custom strategy from params
                engine.set_strategy(self._create_strategy(config.strategy_params))
            
            # Run backtest
            metrics = engine.run()
            
            # Store results
            job.results = engine.get_results()
            job.status = 'completed'
            job.completed_at = datetime.utcnow()
            
            BACKTEST_RUNS.labels(status='success').inc()
            
        except Exception as e:
            logger.error(f"Backtest {job_id} failed: {e}")
            job.status = 'failed'
            job.error = str(e)
            job.completed_at = datetime.utcnow()
            
            BACKTEST_RUNS.labels(status='failed').inc()
            
        finally:
            ACTIVE_BACKTESTS.dec()
    
    def _create_strategy(self, params: Dict):
        """Create custom strategy from parameters."""
        def strategy(engine: BacktestEngine, timestamp: datetime):
            # Example: configurable MA crossover
            fast_period = params.get('fast_period', 5)
            slow_period = params.get('slow_period', 20)
            
            for symbol in engine.config.symbols:
                if symbol not in engine.data:
                    continue
                
                df = engine.data[symbol]
                idx = df.index.get_loc(timestamp) if timestamp in df.index else -1
                
                if idx < slow_period:
                    continue
                
                close_prices = df['close'].iloc[idx-slow_period:idx+1]
                ma_fast = close_prices.iloc[-fast_period:].mean()
                ma_slow = close_prices.mean()
                
                pos = engine.get_position(symbol)
                current_qty = pos.quantity if pos else 0
                
                position_size = params.get('position_size', 50)
                
                if ma_fast > ma_slow and current_qty <= 0:
                    engine.place_order(symbol, OrderSide.BUY, position_size, OrderType.MARKET)
                elif ma_fast < ma_slow and current_qty > 0:
                    engine.place_order(symbol, OrderSide.SELL, current_qty, OrderType.MARKET)
        
        return strategy
    
    async def status_handler(self, request: web.Request) -> web.Response:
        """Get backtest status."""
        job_id = request.match_info['job_id']
        
        job = self.jobs.get(job_id)
        if not job:
            return web.json_response({'error': 'Job not found'}, status=404)
        
        return web.json_response({
            'job_id': job.job_id,
            'status': job.status,
            'created_at': job.created_at.isoformat(),
            'started_at': job.started_at.isoformat() if job.started_at else None,
            'completed_at': job.completed_at.isoformat() if job.completed_at else None,
            'progress': job.progress,
            'error': job.error
        })
    
    async def results_handler(self, request: web.Request) -> web.Response:
        """Get backtest results."""
        job_id = request.match_info['job_id']
        
        job = self.jobs.get(job_id)
        if not job:
            return web.json_response({'error': 'Job not found'}, status=404)
        
        if job.status != 'completed':
            return web.json_response({
                'error': 'Backtest not completed',
                'status': job.status
            }, status=400)
        
        return web.json_response(job.results)
    
    async def list_handler(self, request: web.Request) -> web.Response:
        """List all backtests."""
        jobs = []
        for job in self.jobs.values():
            jobs.append({
                'job_id': job.job_id,
                'status': job.status,
                'created_at': job.created_at.isoformat(),
                'config': job.config
            })
        
        return web.json_response({
            'total': len(jobs),
            'jobs': sorted(jobs, key=lambda x: x['created_at'], reverse=True)
        })
    
    async def delete_handler(self, request: web.Request) -> web.Response:
        """Delete a backtest job."""
        job_id = request.match_info['job_id']
        
        if job_id in self.jobs:
            job = self.jobs[job_id]
            if job.status == 'running':
                return web.json_response({'error': 'Cannot delete running job'}, status=400)
            del self.jobs[job_id]
            return web.json_response({'message': 'Job deleted'})
        
        return web.json_response({'error': 'Job not found'}, status=404)
    
    # =========================================================================
    # Paper Trading Endpoints
    # =========================================================================
    
    async def paper_portfolio_handler(self, request: web.Request) -> web.Response:
        """Get paper trading portfolio (placeholder)."""
        # This would connect to a running paper trading session
        return web.json_response({
            'cash': 1000000,
            'positions': [],
            'total_value': 1000000,
            'unrealized_pnl': 0,
            'realized_pnl': 0
        })
    
    async def paper_trades_handler(self, request: web.Request) -> web.Response:
        """Get paper trading trades (placeholder)."""
        return web.json_response({
            'trades': []
        })
    
    async def paper_pnl_handler(self, request: web.Request) -> web.Response:
        """Get paper trading P&L (placeholder)."""
        return web.json_response({
            'total_pnl': 0,
            'day_pnl': 0,
            'unrealized_pnl': 0,
            'realized_pnl': 0
        })


# =============================================================================
# Main
# =============================================================================

def load_config() -> Dict:
    """Load configuration."""
    config = {
        'host': '0.0.0.0',
        'port': 8013,
        'max_concurrent': 4
    }
    
    if ConfigLoader:
        try:
            loader = ConfigLoader()
            svc_cfg = loader.get('backtest_service', {})
            if svc_cfg:
                config['host'] = svc_cfg.get('host', config['host'])
                config['port'] = svc_cfg.get('port', config['port'])
                config['max_concurrent'] = svc_cfg.get('max_concurrent', config['max_concurrent'])
        except Exception as e:
            logger.warning(f"Error loading config: {e}")
    
    # Environment overrides
    config['host'] = os.getenv('BACKTEST_HOST', config['host'])
    config['port'] = int(os.getenv('BACKTEST_PORT', config['port']))
    
    return config


async def main():
    """Main entry point."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    config = load_config()
    logger.info(f"Starting with config: host={config['host']}, port={config['port']}")
    
    service = BacktestService(config)
    await service.start()
    
    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:
        logger.info("Shutting down...")


if __name__ == '__main__':
    asyncio.run(main())

