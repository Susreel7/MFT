#!/usr/bin/env python3
"""
MFT Trading System - WebSocket Bridge Service
==============================================

Bridges Redis streams to WebSocket clients (UI Dashboard).

This service:
1. Subscribes to all Redis streams (ticks, features, signals, alerts)
2. Broadcasts real-time updates to connected WebSocket clients
3. Provides REST endpoints for initial data fetch

Port: 8020
"""

import os
import sys
import json
import time
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Set, Optional, Any
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# =============================================================================
# CONFIGURATION
# =============================================================================

REDIS_HOST = os.getenv('REDIS_HOST', 'redis-master')
REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))
REDIS_PASSWORD = os.getenv('REDIS_PASSWORD', '')
API_PORT = int(os.getenv('API_PORT', 8020))

# Redis streams/keys to subscribe to
TICK_STREAM = 'mft:ticks'
SIGNAL_STREAM = 'mft:signals'
FEATURE_KEYS = ['features:256265', 'features:260105', 'features:264969']  # NIFTY, BANKNIFTY, VIX

# Service URLs for health aggregation
SERVICES = {
    'gateway': 'http://market-data-gateway:8001',
    'orderbook': 'http://orderbook-service:8002',
    'features': 'http://feature-engine:8003',
    'prediction': 'http://prediction-engine:8004',
    'strategy': 'http://strategy-engine:8005',
    'simulator': 'http://simulator-engine:8006',
    'risk': 'http://risk-engine:8007',
    'oms': 'http://oms:8008',
}

# Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)

# =============================================================================
# CONNECTION MANAGER
# =============================================================================

class ConnectionManager:
    """Manages WebSocket connections and broadcasts"""
    
    def __init__(self):
        self.active_connections: Set[WebSocket] = set()
        self.connection_count = 0
        self.message_count = 0
    
    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.add(websocket)
        self.connection_count += 1
        logger.info(f"Client connected. Total: {len(self.active_connections)}")
    
    def disconnect(self, websocket: WebSocket):
        self.active_connections.discard(websocket)
        logger.info(f"Client disconnected. Total: {len(self.active_connections)}")
    
    async def broadcast(self, message: dict):
        """Broadcast message to all connected clients"""
        if not self.active_connections:
            return
        
        self.message_count += 1
        data = json.dumps(message)
        
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_text(data)
            except Exception:
                disconnected.append(connection)
        
        # Clean up disconnected clients
        for conn in disconnected:
            self.active_connections.discard(conn)

manager = ConnectionManager()

# =============================================================================
# REDIS SUBSCRIBER
# =============================================================================

class RedisSubscriber:
    """Subscribes to Redis streams and broadcasts to WebSocket clients"""
    
    def __init__(self, manager: ConnectionManager):
        self.manager = manager
        self.redis: Optional[redis.Redis] = None
        self.running = False
        self.last_tick_time = 0
        self.tick_count = 0
        self.tps = 0
        
        # Cache for latest data
        self.latest_features: Dict[str, dict] = {}
        self.latest_prediction: Dict[str, dict] = {}
        self.daily_stats: dict = {}
        self.current_position: Optional[dict] = None
        self.recent_signals: List[dict] = []
        self.recent_alerts: List[dict] = []
    
    async def connect(self):
        """Connect to Redis"""
        try:
            self.redis = redis.Redis(
                host=REDIS_HOST,
                port=REDIS_PORT,
                password=REDIS_PASSWORD or None,
                decode_responses=True
            )
            await self.redis.ping()
            logger.info(f"Connected to Redis at {REDIS_HOST}:{REDIS_PORT}")
            return True
        except Exception as e:
            logger.error(f"Redis connection failed: {e}")
            return False
    
    async def start(self):
        """Start all subscription tasks"""
        self.running = True
        
        # Create consumer group for signals
        try:
            await self.redis.xgroup_create(SIGNAL_STREAM, 'ws_bridge', id='0', mkstream=True)
        except redis.ResponseError:
            pass  # Group exists
        
        # Start background tasks
        asyncio.create_task(self._tick_consumer())
        asyncio.create_task(self._signal_consumer())
        asyncio.create_task(self._feature_poller())
        asyncio.create_task(self._stats_poller())
        asyncio.create_task(self._tps_counter())
        
        logger.info("Redis subscriber started")
    
    async def stop(self):
        """Stop subscriber"""
        self.running = False
        if self.redis:
            await self.redis.close()
    
    async def _tick_consumer(self):
        """Consume tick stream and broadcast"""
        logger.info("Starting tick consumer...")
        last_id = '$'  # Start from latest
        
        while self.running:
            try:
                messages = await self.redis.xread(
                    {TICK_STREAM: last_id},
                    count=100,
                    block=100
                )
                
                if not messages:
                    continue
                
                for stream, entries in messages:
                    for msg_id, data in entries:
                        last_id = msg_id
                        self.tick_count += 1
                        
                        # Parse tick
                        tick = {
                            'type': 'tick',
                            'timestamp': time.time(),
                            'instrument_token': int(data.get('instrument_token', 0)),
                            'last_price': float(data.get('last_price', 0)),
                            'volume': int(data.get('volume', 0)),
                            'oi': int(data.get('oi', 0)),
                            'best_bid': float(data.get('best_bid', 0)),
                            'best_ask': float(data.get('best_ask', 0)),
                        }
                        
                        # Broadcast (throttled - every 250ms)
                        now = time.time()
                        if now - self.last_tick_time >= 0.25:
                            await self.manager.broadcast(tick)
                            self.last_tick_time = now
                            
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Tick consumer error: {e}")
                await asyncio.sleep(1)
    
    async def _signal_consumer(self):
        """Consume signal stream and broadcast"""
        logger.info("Starting signal consumer...")
        
        while self.running:
            try:
                messages = await self.redis.xreadgroup(
                    'ws_bridge', 'consumer_1',
                    {SIGNAL_STREAM: '>'},
                    count=10,
                    block=1000
                )
                
                if not messages:
                    continue
                
                for stream, entries in messages:
                    for msg_id, data in entries:
                        # Parse signal
                        signal = {
                            'type': 'signal',
                            'timestamp': time.time(),
                            'signal_type': data.get('type', 'UNKNOWN'),
                            'strategy': data.get('strategy', ''),
                            'strategy_name': data.get('strategy_name', ''),
                            'instrument': data.get('instrument', ''),
                            'direction': data.get('direction', ''),
                            'reason': data.get('reason', ''),
                            'pnl': float(data.get('pnl', 0)) if data.get('pnl') else 0,
                        }
                        
                        # Cache
                        self.recent_signals.append(signal)
                        if len(self.recent_signals) > 50:
                            self.recent_signals.pop(0)
                        
                        # Update position if entry/exit
                        if signal['signal_type'] == 'ENTRY':
                            self.current_position = signal
                        elif signal['signal_type'] == 'EXIT':
                            self.current_position = None
                        
                        # Broadcast immediately
                        await self.manager.broadcast(signal)
                        
                        # ACK
                        await self.redis.xack(SIGNAL_STREAM, 'ws_bridge', msg_id)
                        
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Signal consumer error: {e}")
                await asyncio.sleep(1)
    
    async def _feature_poller(self):
        """Poll features and broadcast"""
        logger.info("Starting feature poller...")
        
        while self.running:
            try:
                for key in FEATURE_KEYS:
                    data = await self.redis.get(key)
                    if data:
                        features = json.loads(data)
                        token = key.split(':')[1]
                        self.latest_features[token] = features
                        
                        # Broadcast feature update
                        await self.manager.broadcast({
                            'type': 'features',
                            'token': token,
                            'timestamp': time.time(),
                            'data': features
                        })
                
                await asyncio.sleep(0.5)  # Poll every 500ms
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Feature poller error: {e}")
                await asyncio.sleep(1)
    
    async def _stats_poller(self):
        """Poll daily stats and prediction from Redis"""
        logger.info("Starting stats poller...")
        
        while self.running:
            try:
                # Daily stats
                stats_data = await self.redis.get('mft:daily_stats')
                if stats_data:
                    self.daily_stats = json.loads(stats_data)
                    await self.manager.broadcast({
                        'type': 'stats',
                        'timestamp': time.time(),
                        'data': self.daily_stats
                    })
                
                # Current position
                position_data = await self.redis.get('mft:position:current')
                if position_data:
                    self.current_position = json.loads(position_data)
                    await self.manager.broadcast({
                        'type': 'position',
                        'timestamp': time.time(),
                        'data': self.current_position
                    })
                elif self.current_position:
                    self.current_position = None
                    await self.manager.broadcast({
                        'type': 'position',
                        'timestamp': time.time(),
                        'data': None
                    })
                
                # Prediction
                for symbol in ['NIFTY', 'BANKNIFTY']:
                    pred_data = await self.redis.get(f'mft:prediction:{symbol}')
                    if pred_data:
                        pred = json.loads(pred_data)
                        self.latest_prediction[symbol] = pred
                        await self.manager.broadcast({
                            'type': 'prediction',
                            'symbol': symbol,
                            'timestamp': time.time(),
                            'data': pred
                        })
                
                await asyncio.sleep(1)  # Poll every second
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Stats poller error: {e}")
                await asyncio.sleep(1)
    
    async def _tps_counter(self):
        """Calculate ticks per second"""
        while self.running:
            prev_count = self.tick_count
            await asyncio.sleep(1)
            self.tps = self.tick_count - prev_count
    
    def get_snapshot(self) -> dict:
        """Get current snapshot of all data"""
        return {
            'features': self.latest_features,
            'prediction': self.latest_prediction,
            'stats': self.daily_stats,
            'position': self.current_position,
            'signals': self.recent_signals[-10:],
            'alerts': self.recent_alerts[-10:],
            'tps': self.tps,
        }

# =============================================================================
# SERVICE HEALTH CHECKER
# =============================================================================

import httpx

async def check_service_health(name: str, url: str) -> dict:
    """Check health of a single service"""
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(f"{url}/health")
            if response.status_code == 200:
                data = response.json()
                return {
                    'name': name,
                    'status': 'healthy',
                    'mode': data.get('mode', 'unknown'),
                    'latency_ms': response.elapsed.total_seconds() * 1000
                }
            return {'name': name, 'status': 'unhealthy', 'error': f'HTTP {response.status_code}'}
    except Exception as e:
        return {'name': name, 'status': 'unhealthy', 'error': str(e)}

async def check_all_services() -> List[dict]:
    """Check health of all services"""
    tasks = [check_service_health(name, url) for name, url in SERVICES.items()]
    results = await asyncio.gather(*tasks)
    return list(results)

# =============================================================================
# FASTAPI APPLICATION
# =============================================================================

subscriber: Optional[RedisSubscriber] = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events"""
    global subscriber
    
    # Startup
    logger.info("=" * 60)
    logger.info("MFT WebSocket Bridge Service")
    logger.info("=" * 60)
    
    subscriber = RedisSubscriber(manager)
    if await subscriber.connect():
        await subscriber.start()
    else:
        logger.error("Failed to connect to Redis!")
    
    yield
    
    # Shutdown
    if subscriber:
        await subscriber.stop()
    logger.info("WebSocket Bridge stopped")

app = FastAPI(
    title="MFT WebSocket Bridge",
    version="1.0.0",
    lifespan=lifespan
)

# CORS for browser connections
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =============================================================================
# REST ENDPOINTS
# =============================================================================

@app.get("/health")
async def health():
    """Health check"""
    return {
        "status": "healthy",
        "service": "websocket-bridge",
        "timestamp": datetime.now().isoformat(),
        "connections": len(manager.active_connections),
        "messages_sent": manager.message_count,
        "redis_connected": subscriber.redis is not None if subscriber else False,
        "tps": subscriber.tps if subscriber else 0,
    }

@app.get("/snapshot")
async def snapshot():
    """Get current data snapshot"""
    if not subscriber:
        return {"error": "Service not initialized"}
    return subscriber.get_snapshot()

@app.get("/services")
async def services_health():
    """Get health of all backend services"""
    results = await check_all_services()
    healthy_count = sum(1 for r in results if r['status'] == 'healthy')
    return {
        "timestamp": datetime.now().isoformat(),
        "total": len(results),
        "healthy": healthy_count,
        "services": results
    }

@app.get("/features/{token}")
async def get_features(token: str):
    """Get latest features for a token"""
    if not subscriber:
        return {"error": "Service not initialized"}
    return subscriber.latest_features.get(token, {})

@app.get("/stats")
async def get_stats():
    """Get daily trading stats"""
    if not subscriber:
        return {"error": "Service not initialized"}
    return subscriber.daily_stats

@app.get("/position")
async def get_position():
    """Get current position"""
    if not subscriber:
        return {"error": "Service not initialized"}
    return subscriber.current_position or {"status": "NO_POSITION"}

@app.get("/signals")
async def get_signals(limit: int = 20):
    """Get recent signals"""
    if not subscriber:
        return {"error": "Service not initialized"}
    return subscriber.recent_signals[-limit:]

# =============================================================================
# WEBSOCKET ENDPOINT
# =============================================================================

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """Main WebSocket endpoint for real-time updates"""
    await manager.connect(websocket)
    
    # Send initial snapshot
    if subscriber:
        snapshot = subscriber.get_snapshot()
        await websocket.send_text(json.dumps({
            "type": "snapshot",
            "timestamp": time.time(),
            "data": snapshot
        }))
    
    try:
        while True:
            # Keep connection alive, receive any messages
            data = await websocket.receive_text()
            # Handle client messages if needed (subscriptions, etc.)
            try:
                msg = json.loads(data)
                if msg.get('type') == 'ping':
                    await websocket.send_text(json.dumps({
                        "type": "pong",
                        "timestamp": time.time()
                    }))
            except:
                pass
                
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        manager.disconnect(websocket)

# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=API_PORT, log_level="info")

