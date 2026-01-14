# Redis Key Schema - MFT Trading System

## Overview

This document defines the Redis key schema for the MFT trading system. All keys follow a consistent naming convention for easy discovery and management.

## Key Naming Convention

```
<namespace>:<entity>:<identifier>
```

- **namespace**: Top-level category (positions, orders, features, etc.)
- **entity**: Specific type within the namespace
- **identifier**: Unique identifier (symbol, order_id, etc.)

---

## Key Schemas

### 1. Positions (`positions:*`)

Store current open positions for real-time access.

| Key Pattern | Type | Description | TTL |
|-------------|------|-------------|-----|
| `positions:open` | Hash | All open positions | None |
| `positions:open:{symbol}` | Hash | Position for specific symbol | None |
| `positions:{position_id}` | Hash | Full position details | None |
| `positions:summary` | Hash | Portfolio summary (totals) | None |

**Hash Fields for `positions:open:{symbol}`:**
```
{
    "position_id": "uuid",
    "symbol": "NIFTY24JAN22000CE",
    "instrument_token": "12345678",
    "side": "BUY",
    "quantity": "50",
    "average_price": "150.50",
    "current_price": "155.25",
    "unrealized_pnl": "237.50",
    "delta": "0.45",
    "gamma": "0.012",
    "theta": "-15.5",
    "vega": "8.2",
    "strategy_type": "DEBIT_SPREAD",
    "opened_at": "2024-01-15T09:30:00Z",
    "updated_at": "2024-01-15T10:15:00Z"
}
```

---

### 2. Active Orders (`orders:active:*`)

Track orders currently in progress.

| Key Pattern | Type | Description | TTL |
|-------------|------|-------------|-----|
| `orders:active` | Set | Set of active order IDs | None |
| `orders:active:{order_id}` | Hash | Active order details | 1 day |
| `orders:pending` | List | Queue of pending orders | None |
| `orders:recent` | Sorted Set | Recent orders (score = timestamp) | None |

**Hash Fields for `orders:active:{order_id}`:**
```
{
    "order_id": "internal-uuid",
    "broker_order_id": "zerodha-order-id",
    "symbol": "BANKNIFTY24JAN48000PE",
    "side": "SELL",
    "quantity": "25",
    "price": "200.00",
    "status": "SENT",
    "filled_quantity": "0",
    "average_price": "0",
    "created_at": "2024-01-15T10:00:00Z",
    "sent_at": "2024-01-15T10:00:01Z",
    "strategy_type": "IV_CRUSH"
}
```

---

### 3. Current Features (`features:current`)

Real-time feature values for ML models.

| Key Pattern | Type | Description | TTL |
|-------------|------|-------------|-----|
| `features:current` | Hash | Latest feature vector | 60s |
| `features:current:{symbol}` | Hash | Symbol-specific features | 60s |
| `features:history` | Stream | Feature history stream | 1 hour |

**Hash Fields for `features:current`:**
```
{
    "timestamp": "2024-01-15T10:15:30Z",
    "nifty_price": "21500.50",
    "nifty_change_pct": "0.45",
    "banknifty_price": "48200.75",
    "vix": "14.25",
    "pcr": "1.15",
    "max_pain_nifty": "21400",
    "iv_rank_nifty": "35",
    "iv_percentile_nifty": "42",
    "rsi_14": "55.5",
    "macd_signal": "positive",
    "volume_ratio": "1.25",
    "oi_change_pct": "2.5",
    "fii_oi_change": "15000",
    "regime": "TRENDING"
}
```

---

### 4. Current Regime (`regime:current`)

Market regime classification from ML model.

| Key Pattern | Type | Description | TTL |
|-------------|------|-------------|-----|
| `regime:current` | Hash | Current regime state | 60s |
| `regime:history` | List | Regime history (last 100) | None |
| `regime:transitions` | Stream | Regime change events | 1 day |

**Hash Fields for `regime:current`:**
```
{
    "regime": "TRENDING",
    "confidence": "0.85",
    "sub_regime": "TRENDING_UP",
    "volatility_state": "LOW",
    "trend_strength": "0.72",
    "prediction_timestamp": "2024-01-15T10:15:00Z",
    "model_version": "v1.2.3",
    "valid_until": "2024-01-15T10:16:00Z"
}
```

**Regime Values:**
- `TRENDING` - Clear directional movement
- `MEAN_REVERTING` - Range-bound oscillation
- `HIGH_VOLATILITY` - Elevated VIX/rapid moves
- `UNCERTAIN` - No clear pattern

---

### 5. Risk Metrics (`risk:metrics`)

Real-time risk monitoring data.

| Key Pattern | Type | Description | TTL |
|-------------|------|-------------|-----|
| `risk:metrics` | Hash | Current risk metrics | 30s |
| `risk:portfolio` | Hash | Portfolio-level Greeks | 30s |
| `risk:limits` | Hash | Current limit usage | None |
| `risk:killswitch` | Hash | Kill switch states | None |
| `risk:alerts` | List | Recent risk alerts | 1 hour |

**Hash Fields for `risk:metrics`:**
```
{
    "timestamp": "2024-01-15T10:15:00Z",
    "daily_pnl": "-1250.50",
    "daily_pnl_pct": "-0.25",
    "unrealized_pnl": "500.25",
    "total_pnl": "-750.25",
    "margin_used": "125000",
    "margin_available": "375000",
    "max_drawdown_today": "-0.35",
    "trades_today": "2",
    "wins_today": "1",
    "losses_today": "1",
    "portfolio_delta": "25.5",
    "portfolio_gamma": "1.2",
    "portfolio_theta": "-450",
    "portfolio_vega": "125"
}
```

**Hash Fields for `risk:killswitch`:**
```
{
    "daily_loss_limit": "inactive",
    "consecutive_loss": "inactive",
    "api_health": "active",
    "iv_spike": "inactive",
    "end_of_day": "inactive",
    "manual": "inactive",
    "last_triggered": "",
    "last_trigger_reason": ""
}
```

---

### 6. Session Data (`session:*`)

Trading session management.

| Key Pattern | Type | Description | TTL |
|-------------|------|-------------|-----|
| `session:current` | Hash | Current session info | EOD |
| `session:config` | Hash | Active config snapshot | None |
| `session:heartbeat` | String | Last heartbeat timestamp | 30s |

**Hash Fields for `session:current`:**
```
{
    "session_id": "2024-01-15",
    "started_at": "2024-01-15T09:15:00Z",
    "status": "ACTIVE",
    "trading_enabled": "true",
    "entry_allowed": "true",
    "exit_only": "false",
    "capital": "500000",
    "broker_connected": "true"
}
```

---

### 7. Market Data Cache (`market:*`)

High-frequency market data caching.

| Key Pattern | Type | Description | TTL |
|-------------|------|-------------|-----|
| `market:ltp:{symbol}` | String | Last traded price | 5s |
| `market:quote:{symbol}` | Hash | Full quote data | 5s |
| `market:ohlc:{symbol}:{timeframe}` | Hash | OHLC bar | 30s |
| `market:chain:{underlying}` | Hash | Option chain | 30s |
| `market:ticks` | Stream | Tick stream | 5 min |

---

### 8. Event Streams (`events:*`)

Event-driven architecture using Redis Streams.

| Key Pattern | Type | Description | Max Length |
|-------------|------|-------------|------------|
| `events:signals` | Stream | Trading signals | 10000 |
| `events:orders` | Stream | Order events | 10000 |
| `events:fills` | Stream | Fill notifications | 10000 |
| `events:risk` | Stream | Risk events | 10000 |
| `events:market` | Stream | Market data events | 50000 |

**Stream Entry Format:**
```
XADD events:signals * \
    type "ENTRY" \
    strategy "DEBIT_SPREAD" \
    symbol "NIFTY24JAN22000CE" \
    side "BUY" \
    confidence "0.85" \
    timestamp "2024-01-15T10:15:00Z"
```

---

## Redis Commands Reference

### Connection (via Sentinel)
```python
from redis.sentinel import Sentinel

sentinel = Sentinel([
    ('redis-sentinel-1', 26379),
    ('redis-sentinel-2', 26379),
    ('redis-sentinel-3', 26379)
], socket_timeout=0.1)

master = sentinel.master_for('mymaster', password='redis_password')
slave = sentinel.slave_for('mymaster', password='redis_password')
```

### Common Operations

```bash
# Get current position
HGETALL positions:open:NIFTY24JAN22000CE

# Get all active orders
SMEMBERS orders:active

# Get current features
HGETALL features:current

# Get regime
HGET regime:current regime

# Get risk metrics
HGETALL risk:metrics

# Check kill switch status
HGETALL risk:killswitch

# Read last 10 signals
XREVRANGE events:signals + - COUNT 10
```

---

## Data Expiration Policy

| Category | Default TTL | Rationale |
|----------|-------------|-----------|
| Positions | None | Persisted until closed |
| Active Orders | 1 day | Cleanup stale orders |
| Features | 60s | Must be fresh |
| Regime | 60s | Prediction validity |
| Risk Metrics | 30s | Real-time monitoring |
| Market Data | 5-30s | High-frequency updates |
| Streams | Capped by length | Rolling window |

---

## Memory Estimation

| Data Type | Est. Size per Key | Max Keys | Total |
|-----------|-------------------|----------|-------|
| Positions | ~500 bytes | 10 | 5 KB |
| Orders | ~400 bytes | 100 | 40 KB |
| Features | ~2 KB | 50 | 100 KB |
| Market Data | ~200 bytes | 500 | 100 KB |
| Streams | ~100 bytes/entry | 100K entries | 10 MB |

**Total Estimated: ~50 MB** (well within 800 MB limit)

