# MFT Trading System - API Reference

This document provides a comprehensive reference for all REST API endpoints in the MFT Trading System.

## Table of Contents

- [Overview](#overview)
- [Authentication](#authentication)
- [Common Response Formats](#common-response-formats)
- [Services](#services)
  - [Market Data Gateway (8001)](#market-data-gateway-8001)
  - [Order Book Service (8002)](#order-book-service-8002)
  - [Feature Engine (8003)](#feature-engine-8003)
  - [Prediction Engine (8004)](#prediction-engine-8004)
  - [Strategy Engine (8005/8015)](#strategy-engine-80058015)
  - [Simulator Engine (8006)](#simulator-engine-8006)
  - [Risk Engine (8007)](#risk-engine-8007)
  - [OMS Service (8008)](#oms-service-8008)
  - [Position Sizing (8009)](#position-sizing-8009)
  - [Broker Adapter (8010)](#broker-adapter-8010)
  - [Monitoring Service (8011)](#monitoring-service-8011)
  - [External Data Service (8012)](#external-data-service-8012)
  - [Backtest Service (8013)](#backtest-service-8013)
  - [ML Engine (8014)](#ml-engine-8014)
- [Error Codes](#error-codes)

---

## Overview

### Base URLs

All services are accessible via their respective ports:

| Service | Direct URL | Via Traefik |
|---------|------------|-------------|
| Market Data Gateway | `http://localhost:8001` | `https://api.mft.local/api/v1/market-data` |
| Order Book Service | `http://localhost:8002` | `https://api.mft.local/api/v1/orderbook` |
| Feature Engine | `http://localhost:8003` | `https://api.mft.local/api/v1/features` |
| Risk Engine | `http://localhost:8007` | `https://api.mft.local/api/v1/risk` |
| OMS | `http://localhost:8008` | `https://api.mft.local/api/v1/orders` |

### Request Format

- All POST/PUT requests should use `Content-Type: application/json`
- Query parameters for filtering should use URL encoding

### Rate Limits

| Endpoint Type | Limit |
|---------------|-------|
| Market Data | 100 req/sec |
| Trading (OMS, Risk) | 10 req/sec |
| Broker API | 3 req/sec |
| Backtest | 1 req/sec |
| Default | 60 req/min |

---

## Authentication

Protected endpoints require HTTP Basic Authentication:

```bash
curl -u admin:password http://localhost:8007/killswitch/activate -X POST
```

Or via header:

```bash
curl -H "Authorization: Basic YWRtaW46cGFzc3dvcmQ=" http://localhost:8007/killswitch/activate -X POST
```

**Protected Endpoints:**
- All kill switch operations
- Order placement/cancellation
- Strategy enable/disable

---

## Common Response Formats

### Health Check Response

All services implement a `/health` endpoint:

```json
{
  "status": "healthy",
  "service": "service-name",
  "timestamp": "2026-01-16T10:30:00.000Z",
  "uptime_seconds": 3600.5
}
```

### Error Response

```json
{
  "error": "Error description",
  "code": "ERROR_CODE",
  "details": "Additional information"
}
```

### Metrics Response

All services expose Prometheus metrics at `/metrics`:

```
# HELP service_requests_total Total requests
# TYPE service_requests_total counter
service_requests_total{method="GET",status="200"} 1234
```

---

## Services

---

## Market Data Gateway (8001)

Handles real-time market data from Zerodha WebSocket.

### GET /health

Health check endpoint.

**Response:**
```json
{
  "status": "healthy",
  "service": "market-data-gateway",
  "connected": true,
  "instruments_count": 50,
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### GET /metrics

Prometheus metrics.

### GET /status

Connection and subscription status.

**Response:**
```json
{
  "websocket_connected": true,
  "authenticated": true,
  "subscribed_instruments": [256265, 260105],
  "last_tick_time": "2026-01-16T10:30:00.000Z",
  "mode": "realtime"
}
```

### GET /instruments

List subscribed instruments.

**Response:**
```json
{
  "instruments": [
    {
      "token": 256265,
      "symbol": "NIFTY 50",
      "exchange": "NSE",
      "last_price": 24500.50,
      "volume": 1234567
    }
  ]
}
```

### POST /subscribe

Subscribe to instruments.

**Request:**
```json
{
  "tokens": [256265, 260105],
  "mode": "full"
}
```

**Response:**
```json
{
  "status": "subscribed",
  "tokens": [256265, 260105]
}
```

---

## Order Book Service (8002)

Manages L2 order books with real-time metrics.

### GET /health

Health check.

### GET /ready

Readiness check (Redis connected).

### GET /metrics

Prometheus metrics.

### GET /stats

Overall service statistics.

**Response:**
```json
{
  "total_updates": 1000000,
  "active_books": 50,
  "latency": {
    "avg_ms": 0.5,
    "p99_ms": 2.0
  }
}
```

### GET /instruments

List instruments with order books.

**Response:**
```json
{
  "instruments": [256265, 260105, 264969]
}
```

### GET /book/{instrument}

Get order book for instrument.

**Parameters:**
- `instrument` (path): Instrument token

**Response:**
```json
{
  "instrument": 256265,
  "symbol": "NIFTY 50",
  "bids": [
    {"price": 24500.00, "quantity": 1000, "orders": 5},
    {"price": 24499.50, "quantity": 2000, "orders": 8}
  ],
  "asks": [
    {"price": 24500.50, "quantity": 1500, "orders": 6},
    {"price": 24501.00, "quantity": 2500, "orders": 10}
  ],
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### GET /vwap/{instrument}

Get VWAP for instrument.

**Response:**
```json
{
  "instrument": 256265,
  "vwap": 24450.75,
  "volume": 5000000,
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### GET /spread/{instrument}

Get bid-ask spread.

**Response:**
```json
{
  "instrument": 256265,
  "bid": 24500.00,
  "ask": 24500.50,
  "spread": 0.50,
  "spread_bps": 2.04,
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### GET /imbalance/{instrument}

Get order book imbalance.

**Response:**
```json
{
  "instrument": 256265,
  "imbalance": 0.15,
  "bid_volume": 50000,
  "ask_volume": 42500,
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### GET /oi/{instrument}

Get open interest.

**Response:**
```json
{
  "instrument": 256265,
  "oi": 10000000,
  "oi_change": 500000,
  "oi_change_pct": 5.26,
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

---

## Feature Engine (8003)

Real-time feature calculation for ML models.

### GET /health

Health check.

**Response:**
```json
{
  "status": "healthy",
  "service": "feature-engine",
  "version": "2.0",
  "numba": true,
  "instruments": 50,
  "vix_level": 14.5
}
```

### GET /stats

Service statistics.

**Response:**
```json
{
  "stats": {
    "features_calculated": 1000000,
    "calculation_latency": {
      "avg_ms": 1.2,
      "p99_ms": 5.0
    }
  },
  "instruments": 50,
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### GET /features/current

Get all current feature vectors.

**Response:**
```json
{
  "data": {
    "256265": {
      "price": 24500.50,
      "returns_1m": 0.0012,
      "returns_5m": 0.0025,
      "volatility_5m": 0.15,
      "rsi_14": 55.5,
      "macd": 12.5,
      "volume_ratio": 1.2,
      "timestamp": 1705398600
    }
  },
  "count": 50
}
```

### GET /features/{token}

Get features for specific instrument.

**Parameters:**
- `token` (path): Instrument token

**Response:**
```json
{
  "features": {
    "price": 24500.50,
    "returns_1m": 0.0012,
    "returns_5m": 0.0025,
    "volatility_5m": 0.15,
    "rsi_14": 55.5,
    "macd": 12.5,
    "atr": 150.25,
    "bollinger_upper": 24600.00,
    "bollinger_lower": 24400.00,
    "timestamp": 1705398600
  }
}
```

### GET /iv/{symbol}

Get implied volatility data.

**Parameters:**
- `symbol` (path): Index symbol (NIFTY, BANKNIFTY)

**Response:**
```json
{
  "symbol": "NIFTY",
  "atm_iv": 14.5,
  "iv_rank": 35.0,
  "iv_percentile": 42.0,
  "timestamp": 1705398600
}
```

### GET /greeks/{symbol}

Get portfolio Greeks.

**Response:**
```json
{
  "symbol": "NIFTY",
  "delta": 25.5,
  "gamma": 2.1,
  "theta": -150.0,
  "vega": 85.0,
  "timestamp": 1705398600
}
```

---

## Prediction Engine (8004)

ML model inference for regime and direction.

### GET /health

Health check.

**Response:**
```json
{
  "status": "healthy",
  "service": "prediction-engine",
  "models_loaded": true,
  "regime_model": "loaded",
  "direction_model": "loaded",
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### GET /predict

Get current predictions.

**Response:**
```json
{
  "regime": {
    "prediction": "trending",
    "confidence": 0.78,
    "probabilities": {
      "trending": 0.78,
      "ranging": 0.15,
      "volatile": 0.07
    }
  },
  "direction": {
    "prediction": "bullish",
    "confidence": 0.65,
    "probabilities": {
      "bullish": 0.65,
      "bearish": 0.25,
      "neutral": 0.10
    }
  },
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### POST /predict

Get prediction for specific features.

**Request:**
```json
{
  "features": {
    "price": 24500.50,
    "returns_1m": 0.0012,
    "volatility_5m": 0.15,
    "rsi_14": 55.5
  }
}
```

**Response:**
```json
{
  "regime": "trending",
  "regime_confidence": 0.78,
  "direction": "bullish",
  "direction_confidence": 0.65
}
```

---

## Strategy Engine (8005/8015)

Trade signal generation and strategy management.

### GET /health

Health check.

### GET /stats

Daily P&L and trading statistics.

**Response:**
```json
{
  "daily_pnl": 1250.50,
  "trades_today": 2,
  "wins": 2,
  "losses": 0,
  "win_rate": 1.0,
  "max_drawdown": 500.00,
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### GET /strategies

List available strategies.

**Response:**
```json
{
  "strategies": [
    {
      "name": "momentum_breakout",
      "enabled": true,
      "trades_today": 1,
      "pnl_today": 750.00
    },
    {
      "name": "range_trading",
      "enabled": false,
      "trades_today": 0,
      "pnl_today": 0.00
    }
  ]
}
```

### POST /strategy/{name}/enable

Enable a strategy. **Requires authentication.**

**Parameters:**
- `name` (path): Strategy name

**Response:**
```json
{
  "strategy": "momentum_breakout",
  "status": "enabled"
}
```

### POST /strategy/{name}/disable

Disable a strategy. **Requires authentication.**

### GET /position

Get current position.

**Response:**
```json
{
  "has_position": true,
  "position": {
    "symbol": "NIFTY",
    "structure": "bull_call_spread",
    "legs": [
      {"strike": 24500, "type": "CE", "side": "BUY", "quantity": 25},
      {"strike": 24600, "type": "CE", "side": "SELL", "quantity": 25}
    ],
    "entry_price": 45.00,
    "current_price": 52.00,
    "unrealized_pnl": 175.00,
    "entry_time": "2026-01-16T09:30:00.000Z"
  }
}
```

### GET /signals

Get recent trade signals.

**Query Parameters:**
- `limit` (optional): Number of signals (default: 10)

**Response:**
```json
{
  "signals": [
    {
      "signal_id": "SIG001",
      "strategy": "momentum_breakout",
      "symbol": "NIFTY",
      "direction": "bullish",
      "structure": "bull_call_spread",
      "confidence": 0.72,
      "status": "executed",
      "timestamp": "2026-01-16T09:30:00.000Z"
    }
  ]
}
```

---

## Simulator Engine (8006)

Backtesting and simulation.

### GET /health

Health check.

### POST /simulate

Run market simulation.

**Request:**
```json
{
  "scenario": "volatile",
  "days": 10,
  "initial_capital": 200000,
  "strategy": "momentum_breakout"
}
```

**Response:**
```json
{
  "run_id": "SIM001",
  "status": "completed",
  "results": {
    "total_return": 0.052,
    "max_drawdown": 0.012,
    "sharpe_ratio": 1.85,
    "trades": 15,
    "win_rate": 0.67
  }
}
```

### GET /runs

List simulation runs.

### GET /runs/{run_id}

Get simulation results.

---

## Risk Engine (8007)

Pre-trade validation and risk management.

### GET /health

Health check.

**Response:**
```json
{
  "status": "healthy",
  "service": "risk-engine",
  "can_trade": true,
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### POST /validate

Validate a trade signal.

**Request:**
```json
{
  "signal_id": "SIG001",
  "strategy": "momentum_breakout",
  "symbol": "NIFTY",
  "direction": "bullish",
  "structure": "bull_call_spread",
  "legs": [
    {"strike": 24500, "type": "CE", "side": "BUY", "quantity": 25},
    {"strike": 24600, "type": "CE", "side": "SELL", "quantity": 25}
  ],
  "quantity": 25,
  "max_risk": 600,
  "features": {},
  "prediction": {}
}
```

**Response:**
```json
{
  "approved": true,
  "checks_passed": [
    "market_hours",
    "daily_loss_limit",
    "position_limit",
    "margin_check",
    "greek_limits",
    "liquidity_check",
    "kill_switch_check"
  ],
  "checks_failed": [],
  "rejection_reasons": [],
  "estimated_margin": 15000.00,
  "max_loss": 600.00,
  "check_duration_ms": 5.2
}
```

### GET /metrics

Get current risk metrics.

**Response:**
```json
{
  "daily_pnl": 1250.50,
  "daily_pnl_pct": 0.00625,
  "daily_loss_limit": 3000.00,
  "daily_loss_remaining": 1749.50,
  "margin_used": 15000.00,
  "margin_available": 185000.00,
  "greeks": {
    "delta": 25.5,
    "gamma": 2.1,
    "theta": -150.0,
    "vega": 85.0
  },
  "trades_today": 2,
  "consecutive_losses": 0
}
```

### GET /positions

Get monitored positions.

### GET /killswitch/status

Get kill switch states.

**Response:**
```json
{
  "can_trade": true,
  "switches": {
    "DAILY_LOSS_LIMIT": {"triggered": false, "value": 0.00625},
    "CONSECUTIVE_LOSS": {"triggered": false, "count": 0},
    "IV_SPIKE": {"triggered": false, "change": 0.02},
    "API_HEALTH": {"triggered": false, "latency_ms": 50},
    "END_OF_DAY": {"triggered": false, "time": "15:15"},
    "EMERGENCY_STOP": {"triggered": false}
  }
}
```

### POST /killswitch/activate

Manually activate emergency stop. **Requires authentication.**

**Request:**
```json
{
  "reason": "Manual safety stop"
}
```

**Response:**
```json
{
  "status": "activated",
  "switch": "EMERGENCY_STOP",
  "reason": "Manual safety stop",
  "activated_by": "admin"
}
```

### POST /killswitch/reset

Reset a triggered kill switch. **Requires authentication.**

**Request:**
```json
{
  "switch_type": "CONSECUTIVE_LOSS",
  "force": false
}
```

### GET /killswitch/events

Get kill switch event history.

**Query Parameters:**
- `limit` (optional): Number of events (default: 100)

---

## OMS Service (8008)

Order lifecycle management.

### GET /health

Health check.

**Response:**
```json
{
  "status": "healthy",
  "service": "oms",
  "mode": "paper",
  "active_orders": 0,
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### GET /api/v1/orders

List all orders.

**Response:**
```json
{
  "orders": [
    {
      "order_id": "ORD001",
      "symbol": "NIFTY26JAN24500CE",
      "quantity": 25,
      "filled_quantity": 25,
      "price": 150.00,
      "order_type": "LIMIT",
      "side": "BUY",
      "status": "FILLED",
      "created_at": "2026-01-16T09:30:00.000Z"
    }
  ]
}
```

### GET /api/v1/orders/{order_id}

Get order by ID.

### POST /api/v1/orders

Place new order. **Requires authentication.**

**Request:**
```json
{
  "client_order_id": "CLT001",
  "symbol": "NIFTY26JAN24500CE",
  "quantity": 25,
  "price": 150.00,
  "order_type": "LIMIT",
  "side": "BUY"
}
```

**Response:**
```json
{
  "order_id": "ORD001",
  "client_order_id": "CLT001",
  "symbol": "NIFTY26JAN24500CE",
  "quantity": 25,
  "filled_quantity": 0,
  "price": 150.00,
  "order_type": "LIMIT",
  "side": "BUY",
  "status": "NEW",
  "created_at": "2026-01-16T09:30:00.000Z"
}
```

### POST /api/v1/orders/{order_id}/cancel

Cancel order. **Requires authentication.**

### GET /api/v1/executions

List executions.

---

## Position Sizing (8009)

Dynamic position sizing calculations.

### GET /health

Health check.

### POST /calculate

Calculate position size.

**Request:**
```json
{
  "capital": 200000,
  "risk_per_trade": 0.003,
  "max_loss_per_lot": 500,
  "volatility": 0.15,
  "regime": "trending"
}
```

**Response:**
```json
{
  "recommended_lots": 1,
  "max_risk_amount": 600.00,
  "margin_required": 15000.00,
  "position_value": 25000.00,
  "risk_adjusted_size": 1
}
```

---

## Broker Adapter (8010)

Zerodha Kite Connect integration.

### GET /health

Health check.

**Response:**
```json
{
  "status": "healthy",
  "service": "broker-adapter",
  "mode": "mock",
  "connected": true,
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### GET /api/v1/status

Connection status.

**Response:**
```json
{
  "connected": true,
  "authenticated": true,
  "mode": "mock"
}
```

### POST /api/v1/connect

Connect to broker.

### POST /api/v1/disconnect

Disconnect from broker.

### GET /api/v1/positions

Get broker positions.

### GET /api/v1/margins

Get margin details.

**Response:**
```json
{
  "available": 185000.00,
  "used": 15000.00,
  "total": 200000.00
}
```

### GET /api/v1/orders

Get broker orders.

### POST /api/v1/order

Place order via broker.

---

## Monitoring Service (8011)

Metrics and Telegram alerts.

### GET /health

Health check.

### POST /alert

Send alert.

**Request:**
```json
{
  "level": "HIGH",
  "title": "Position Closed",
  "message": "Bull call spread closed with ₹750 profit",
  "tags": ["trade", "profit"]
}
```

### GET /alerts

Get recent alerts.

### GET /stats

Monitoring statistics.

---

## External Data Service (8012)

NSE data scraping.

### GET /health

Health check.

### GET /fii-dii

Get FII/DII data.

**Response:**
```json
{
  "date": "2026-01-16",
  "fii": {
    "buy": 5000.00,
    "sell": 4500.00,
    "net": 500.00
  },
  "dii": {
    "buy": 3000.00,
    "sell": 3200.00,
    "net": -200.00
  }
}
```

### GET /option-chain/{symbol}

Get option chain.

**Parameters:**
- `symbol` (path): NIFTY, BANKNIFTY, etc.

**Response:**
```json
{
  "symbol": "NIFTY",
  "expiry": "2026-01-23",
  "spot_price": 24500.50,
  "data": [
    {
      "strike": 24500,
      "ce_oi": 1000000,
      "ce_volume": 50000,
      "ce_ltp": 150.00,
      "ce_iv": 14.5,
      "pe_oi": 800000,
      "pe_volume": 40000,
      "pe_ltp": 120.00,
      "pe_iv": 13.8
    }
  ]
}
```

### GET /market-status

Get market status.

### GET /calendar

Get economic calendar.

### GET /expiry

Get upcoming expiry dates.

### GET /pcr/{symbol}

Get Put-Call Ratio.

**Response:**
```json
{
  "symbol": "NIFTY",
  "pcr_oi": 0.85,
  "pcr_volume": 0.92,
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

### GET /max-pain/{symbol}

Get max pain strike.

**Response:**
```json
{
  "symbol": "NIFTY",
  "max_pain_strike": 24500,
  "spot_price": 24520.50,
  "distance_pct": 0.08,
  "timestamp": "2026-01-16T10:30:00.000Z"
}
```

---

## Backtest Service (8013)

Historical backtesting.

### GET /health

Health check.

### POST /backtest/run

Run backtest.

**Request:**
```json
{
  "strategy": "momentum_breakout",
  "start_date": "2025-01-01",
  "end_date": "2025-12-31",
  "initial_capital": 200000,
  "slippage_bps": 2.0,
  "commission_per_trade": 20.0
}
```

**Response:**
```json
{
  "job_id": "BT001",
  "status": "running",
  "progress": 0.0
}
```

### GET /backtest/{job_id}/status

Get backtest status.

**Response:**
```json
{
  "job_id": "BT001",
  "status": "completed",
  "progress": 1.0,
  "duration_seconds": 120
}
```

### GET /backtest/{job_id}/results

Get backtest results.

**Response:**
```json
{
  "job_id": "BT001",
  "metrics": {
    "total_return": 0.125,
    "annualized_return": 0.125,
    "max_drawdown": 0.035,
    "sharpe_ratio": 2.15,
    "sortino_ratio": 2.85,
    "win_rate": 0.62,
    "profit_factor": 1.85,
    "total_trades": 156,
    "avg_trade_return": 0.0008
  },
  "trades": [...],
  "equity_curve": [...]
}
```

### GET /backtest/list

List all backtest jobs.

### DELETE /backtest/{job_id}

Delete backtest job.

---

## ML Engine (8014)

Model training and management.

### GET /health

Health check.

### GET /models

List available models.

**Response:**
```json
{
  "models": [
    {
      "name": "regime_classifier",
      "version": "1.0",
      "type": "classification",
      "accuracy": 0.72,
      "last_trained": "2026-01-15"
    },
    {
      "name": "direction_model",
      "version": "1.0",
      "type": "classification",
      "accuracy": 0.65,
      "last_trained": "2026-01-15"
    }
  ]
}
```

### POST /train

Start model training.

**Request:**
```json
{
  "model": "regime_classifier",
  "start_date": "2024-01-01",
  "end_date": "2025-12-31"
}
```

### GET /train/{job_id}

Get training status.

---

## Error Codes

| Code | HTTP Status | Description |
|------|-------------|-------------|
| `VALIDATION_ERROR` | 400 | Invalid request parameters |
| `AUTHENTICATION_ERROR` | 401 | Invalid or missing credentials |
| `AUTHORIZATION_ERROR` | 403 | Insufficient permissions |
| `NOT_FOUND` | 404 | Resource not found |
| `RATE_LIMIT_EXCEEDED` | 429 | Too many requests |
| `SERVICE_UNAVAILABLE` | 503 | Service not initialized |
| `KILL_SWITCH_ACTIVE` | 503 | Trading disabled by kill switch |
| `MARKET_CLOSED` | 503 | Outside trading hours |
| `BROKER_ERROR` | 502 | Broker API error |
| `INTERNAL_ERROR` | 500 | Internal server error |

---

## WebSocket Endpoints

### Market Data WebSocket

Connect to: `ws://localhost:8001/ws`

**Subscribe Message:**
```json
{
  "action": "subscribe",
  "tokens": [256265, 260105]
}
```

**Tick Message:**
```json
{
  "type": "tick",
  "token": 256265,
  "ltp": 24500.50,
  "volume": 1234567,
  "timestamp": 1705398600000
}
```

---

## Redis Streams

For internal service communication:

| Stream | Purpose |
|--------|---------|
| `mft:ticks` | Raw tick data |
| `mft:depth` | Order book depth |
| `mft:features` | Calculated features |
| `mft:signals` | Trade signals |
| `mft:order_updates` | Order status updates |
| `mft:executions` | Trade executions |
| `mft:positions` | Position updates |

