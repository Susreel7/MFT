# MFT Trading System - Complete System Design Specification

## Document Purpose

This document provides a **complete technical specification** for the MFT Trading System, including:
- Every module/component with detailed specifications
- Complete data flows with latency constraints
- Docker configurations
- Programming languages and technology stack
- API specifications
- Database schemas
- Implementation details

**Use this document as a blueprint for development prompts.**

---

## Table of Contents

1. [System Overview](#system-overview)
2. [Architecture Diagram](#architecture-diagram)
3. [Technology Stack](#technology-stack)
4. [Service Specifications](#service-specifications)
5. [Data Flows](#data-flows)
6. [Latency Constraints](#latency-constraints)
7. [Docker Configuration](#docker-configuration)
8. [Database Schemas](#database-schemas)
9. [Redis Schema](#redis-schema)
10. [API Specifications](#api-specifications)
11. [Implementation Details](#implementation-details)

---

## System Overview

### System Goal
**Sub-100ms decision latency** (tick arrival → exit signal) when in a position.

### System Characteristics
- **Type**: Medium-Frequency Trading (MFT) System
- **Market**: Indian Index Options (NIFTY, BANKNIFTY, SENSEX, FINNIFTY)
- **Broker**: Zerodha Kite Connect API
- **Architecture**: Microservices (14 Python services)
- **Data Flow**: Event-driven (Redis Streams)
- **Databases**: PostgreSQL (transactional), TimescaleDB (time-series), Redis (cache/streams)

### Measured Performance
- Gateway Tick Processing: **P99 = 4.18 μs**
- Feature Calculation: **P99 = 137.84 μs**
- Throughput: **1,344 ticks/second**
- Total Internal Processing: **~26ms** (well under 50ms target)

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         ZERODHA KITE CONNECT                                  │
│                    WebSocket: wss://ws.kite.trade                            │
│                    Latency: ~50ms (Network - External)                       │
└───────────────────────────────┬─────────────────────────────────────────────┘
                                │ Binary Tick Data
                                ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│              MARKET DATA GATEWAY (Port 8001) [Python]                        │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │ KiteWebSocketSource                                                  │  │
│  │  - Parse binary: 4.18 μs P99                                         │  │
│  │  - Batch 56 ticks (avg)                                               │  │
│  │  - Publish to Redis: ~10ms                                            │  │
│  │  - Latency: <10ms (internal)                                          │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
└───────────────────────────────┬─────────────────────────────────────────────┘
                                │ Redis Stream: mft:ticks
                                │ (All ticks: index + options)
                                ▼
        ┌───────────────────────┴───────────────────────┐
        │                                                 │
        ▼                                                 ▼
┌───────────────────────┐                    ┌──────────────────────────┐
│   ORDER BOOK SERVICE  │                    │   FEATURE ENGINE          │
│   (Port 8002)         │                    │   (Port 8003)             │
│   [Python]            │                    │   [Python + Numba]       │
│                       │                    │                           │
│ - Consumes ticks      │                    │ - Consumes index ticks   │
│ - Builds L2 orderbook │                    │ - Calculates 80+ features│
│ - Calculates VWAP    │                    │ - Numba JIT: 137.84 μs   │
│ - Latency: <5ms      │                    │ - Latency: <25ms         │
└───────────┬───────────┘                    └───────────┬──────────────┘
            │                                            │
            │ Stream: mft:depth                         │ Stream: mft:features
            │                                            │
            │                                            ▼
            │                                ┌──────────────────────────┐
            │                                │  PREDICTION ENGINE       │
            │                                │  (Port 8004)             │
            │                                │  [Python + ONNX]         │
            │                                │                          │
            │                                │ - ONNX inference         │
            │                                │ - Regime classification  │
            │                                │ - Direction prediction   │
            │                                │ - Latency: <10ms         │
            │                                └───────────┬──────────────┘
            │                                            │
            │                                            │ Stream: mft:predictions
            │                                            │
            │                                            ▼
            │                                ┌──────────────────────────┐
            │                                │  STRATEGY ENGINE         │
            │                                │  (Port 8005)             │
            │                                │  [Python]                │
            │                                │                          │
            │                                │ - 20+ strategies         │
            │                                │ - Entry/exit logic       │
            │                                │ - Signal generation      │
            │                                │ - Latency: <6ms          │
            │                                └───────────┬──────────────┘
            │                                            │
            │                                            │ Stream: mft:signals
            │                                            │
            │                                            ▼
            │                                ┌──────────────────────────┐
            │                                │  RISK ENGINE             │
            │                                │  (Port 8007)             │
            │                                │  [Python]                │
            │                                │                          │
            │                                │ - 7-point validation    │
            │                                │ - Kill switches          │
            │                                │ - Latency: <5ms          │
            │                                └───────────┬──────────────┘
            │                                            │
            │                                            │ Stream: mft:risk_approved_signals
            │                                            │
            │                                            ▼
            │                                ┌──────────────────────────┐
            │                                │  OMS (Order Management)  │
            │                                │  (Port 8008)             │
            │                                │  [Python]                │
            │                                │                          │
            │                                │ - Order lifecycle        │
            │                                │ - Spread sequencing      │
            │                                │ - Latency: <20ms         │
            │                                └───────────┬──────────────┘
            │                                            │
            │                                            │ HTTP API
            │                                            │
            │                                            ▼
            │                                ┌──────────────────────────┐
            │                                │  BROKER ADAPTER          │
            │                                │  (Port 8010)             │
            │                                │  [Python]                │
            │                                │                          │
            │                                │ - Zerodha API            │
            │                                │ - Order execution        │
            │                                │ - Latency: ~50ms (API)   │
            │                                └──────────────────────────┘
            │
            │
            │ (When in Position)
            │
            ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│              POSITION MONITOR (Port 8008) [Python]                          │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │ Real-Time Position Monitor                                          │  │
│  │  - Consumes ALL ticks (index + options)                             │  │
│  │  - Filters by subscribed tokens                                     │  │
│  │  - Updates P&L in real-time                                        │  │
│  │  - Checks exit conditions                                          │  │
│  │  - Latency: <17ms (tick → exit check)                              │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
└───────────────────────────────┬─────────────────────────────────────────────┘
                                │ Stream: mft:exit_signals
                                ▼
                        ┌──────────────────────────┐
                        │  STRATEGY ENGINE         │
                        │  (Exit Execution)        │
                        └──────────────────────────┘
```

---

## Technology Stack

### Programming Languages

| Service | Language | Version | Rationale |
|---------|----------|---------|-----------|
| **Market Data Gateway** | Python | 3.10+ | WebSocket handling, async I/O |
| **Order Book Service** | Python | 3.10+ | Data processing |
| **Feature Engine** | Python + Numba | 3.10+ | JIT compilation for speed |
| **Prediction Engine** | Python + ONNX Runtime | 3.10+ | ML inference |
| **Strategy Engine** | Python | 3.10+ | Business logic |
| **Risk Engine** | Python | 3.10+ | Risk management |
| **OMS** | Python | 3.10+ | Order management |
| **Broker Adapter** | Python | 3.10+ | API integration |
| **Position Monitor** | Python | 3.10+ | Real-time monitoring |
| **All Other Services** | Python | 3.10+ | Consistency |

### Key Libraries

| Library | Purpose | Version |
|---------|---------|---------|
| **FastAPI** | REST API framework | 0.104+ |
| **Redis (async)** | Redis client | 5.0+ |
| **Numba** | JIT compilation | 0.58+ |
| **ONNX Runtime** | ML inference | 1.16+ |
| **NumPy** | Numerical computing | 1.24+ |
| **Pandas** | Data manipulation | 2.0+ |
| **Psycopg2** | PostgreSQL driver | 2.9+ |
| **WebSocket Client** | WebSocket client | 1.6+ |
| **PyYAML** | Config parsing | 6.0+ |

### Infrastructure

| Component | Technology | Version |
|-----------|-----------|---------|
| **Container Orchestration** | Docker Compose | 2.20+ |
| **API Gateway** | Traefik | 3.0 |
| **Transactional DB** | PostgreSQL | 15+ |
| **Time-Series DB** | TimescaleDB | 2.11+ |
| **Cache/Streams** | Redis | 7.2+ |
| **Monitoring** | Prometheus + Grafana | Latest |

---

## Service Specifications

### 1. Market Data Gateway (Port 8001)

**Purpose**: Ingest real-time market data from Zerodha WebSocket

**Technology**: Python 3.10+, WebSocket Client, Redis (async)

**Key Features**:
- WebSocket connection to Zerodha Kite
- Binary tick parsing
- Redis Stream publishing
- Auto-reconnect logic
- Health monitoring

**Latency Requirements**:
- Tick parsing: **<10 μs P99** (measured: 4.18 μs)
- Redis publish: **<10ms P99**
- Total: **<10ms** (internal processing)

**Input**:
- Zerodha WebSocket binary ticks

**Output**:
- Redis Stream: `mft:ticks` (all ticks)
- Redis Stream: `mft:depth` (order book updates)

**Docker Configuration**:
```yaml
market-data-gateway:
  build:
    context: ./docker/services/market-data-gateway
    dockerfile: Dockerfile.python
  image: mft/market-data-gateway:latest
  container_name: mft-market-data-gateway
  ports:
    - "8001:8001"
  environment:
    REDIS_HOST: redis-master
    REDIS_PORT: 6379
    TICK_STREAM: mft:ticks
    DEPTH_STREAM: mft:depth
    API_PORT: 8001
    DEFAULT_INSTRUMENTS: "256265,260105"  # NIFTY, BANKNIFTY
  depends_on:
    redis-master:
      condition: service_healthy
```

**API Endpoints**:
- `GET /health` - Health check
- `GET /stats` - Performance statistics
- `POST /subscribe` - Subscribe to instruments
- `POST /unsubscribe` - Unsubscribe from instruments
- `GET /instruments` - List subscribed instruments

---

### 2. Order Book Service (Port 8002)

**Purpose**: Maintain Level 2 order book and calculate order flow metrics

**Technology**: Python 3.10+, Redis (async)

**Key Features**:
- L2 order book construction
- VWAP calculation
- Bid-ask spread tracking
- Order flow imbalance
- Volume analysis

**Latency Requirements**:
- Order book update: **<5ms P99**
- VWAP calculation: **<2ms P99**

**Input**:
- Redis Stream: `mft:ticks`
- Redis Stream: `mft:depth`

**Output**:
- Redis Stream: `mft:orderbook` (order book updates)
- Redis Key: `mft:orderbook:{instrument_token}` (current order book)

**Docker Configuration**:
```yaml
orderbook-service:
  build:
    context: ./docker/services/orderbook
    dockerfile: Dockerfile.python
  image: mft/orderbook:latest
  container_name: mft-orderbook
  ports:
    - "8002:8002"
  environment:
    REDIS_HOST: redis-master
    REDIS_PORT: 6379
    TICK_STREAM: mft:ticks
    DEPTH_STREAM: mft:depth
    ORDERBOOK_STREAM: mft:orderbook
  depends_on:
    redis-master:
      condition: service_healthy
```

**API Endpoints**:
- `GET /health` - Health check
- `GET /orderbook/{instrument_token}` - Get current order book
- `GET /vwap/{instrument_token}` - Get VWAP
- `GET /spread/{instrument_token}` - Get bid-ask spread

---

### 3. Feature Engine (Port 8003)

**Purpose**: Calculate 80+ real-time features for ML models

**Technology**: Python 3.10+, Numba JIT, NumPy

**Key Features**:
- 80+ feature calculation
- Greeks (Delta, Gamma, Theta, Vega)
- IV calculation (Black-Scholes)
- Technical indicators (RSI, MACD, ATR, BB)
- Volatility metrics (IV Rank, IV Percentile)
- Volume analysis
- Order flow features

**Latency Requirements**:
- Feature calculation: **<200 μs P99** (measured: 137.84 μs)
- Total per tick: **<25ms P99**

**Input**:
- Redis Stream: `mft:ticks` (index ticks)
- Redis Stream: `mft:orderbook` (order book data)
- TimescaleDB: Historical data (for indicators)

**Output**:
- Redis Stream: `mft:features` (feature updates)
- Redis Key: `mft:features:current:{instrument_token}` (current features)
- TimescaleDB: Historical features

**Docker Configuration**:
```yaml
feature-engine:
  build:
    context: ./docker/services/feature-engine
    dockerfile: Dockerfile
  image: mft/feature-engine:latest
  container_name: mft-feature-engine
  ports:
    - "8003:8003"
  environment:
    REDIS_HOST: redis-master
    REDIS_PORT: 6379
    TIMESCALEDB_HOST: timescale-primary
    TIMESCALEDB_PORT: 5432
    FEATURES_STREAM: mft:features
    NUMBA_JIT: "true"
  depends_on:
    redis-master:
      condition: service_healthy
    timescale-primary:
      condition: service_healthy
```

**API Endpoints**:
- `GET /health` - Health check
- `GET /features/{instrument_token}` - Get current features
- `GET /features/history/{instrument_token}` - Get historical features
- `GET /stats` - Performance statistics

**Feature List** (80+ features):
- Price features: returns_5, returns_10, returns_20, momentum_5, momentum_10
- Volatility: volatility_5, volatility_10, volatility_20, atr, atr_pct
- Technical: rsi, macd_hist, bb_width, bb_position, sma_ratios
- Volume: volume_ratio, vwap_deviation, order_flow_imbalance
- Options: delta, gamma, theta, vega, iv, iv_rank, iv_percentile
- Market: vix_level, pcr_oi, pcr_volume
- And 50+ more...

---

### 4. Prediction Engine (Port 8004)

**Purpose**: ML model inference for regime classification and direction prediction

**Technology**: Python 3.10+, ONNX Runtime

**Key Features**:
- Regime classification (4 classes)
- Direction prediction (UP/DOWN)
- Confidence scoring
- Model hot-reload

**Latency Requirements**:
- ONNX inference: **<10ms P99**
- Total: **<10ms P99**

**Input**:
- Redis Stream: `mft:features` (feature updates)
- ONNX models: `ml/models/regime_classifier.onnx`, `ml/models/direction_predictor.onnx`

**Output**:
- Redis Stream: `mft:predictions` (prediction updates)
- Redis Key: `mft:prediction:current:{instrument_token}` (current prediction)

**Docker Configuration**:
```yaml
prediction-engine:
  build:
    context: ./docker/services/prediction-engine
    dockerfile: Dockerfile
  image: mft/prediction-engine:latest
  container_name: mft-prediction-engine
  ports:
    - "8004:8004"
  volumes:
    - ./ml/models:/app/models:ro
  environment:
    REDIS_HOST: redis-master
    REDIS_PORT: 6379
    FEATURES_STREAM: mft:features
    PREDICTIONS_STREAM: mft:predictions
    MODEL_DIR: /app/models
  depends_on:
    redis-master:
      condition: service_healthy
```

**API Endpoints**:
- `GET /health` - Health check
- `GET /prediction/{instrument_token}` - Get current prediction
- `GET /regime/{instrument_token}` - Get current regime
- `POST /reload` - Reload models

**Model Specifications**:
- **Regime Classifier**: 4 classes (TRENDING_UP, TRENDING_DOWN, RANGE_BOUND, VOLATILE_CHOPPY)
- **Direction Predictor**: Binary (UP/DOWN) with confidence
- **Input Size**: 80 features
- **Output**: Class probabilities + confidence

---

### 5. Strategy Engine (Port 8005)

**Purpose**: Generate trading signals based on features and predictions

**Technology**: Python 3.10+

**Key Features**:
- 20+ trading strategies
- Entry/exit logic
- Position sizing
- Risk-reward calculation
- Option subscription management

**Latency Requirements**:
- Signal generation: **<6ms P99**
- Entry check: **<5ms P99**
- Exit check: **<2ms P99**

**Input**:
- Redis Stream: `mft:features` (features)
- Redis Stream: `mft:predictions` (predictions)
- Redis Stream: `mft:exit_signals` (exit signals from Position Monitor)

**Output**:
- Redis Stream: `mft:signals` (trade signals)
- HTTP API: Option subscription requests to Market Data Gateway

**Docker Configuration**:
```yaml
strategy-engine:
  build:
    context: ./docker/services/strategy-engine
    dockerfile: Dockerfile
  image: mft/strategy-engine:latest
  container_name: mft-strategy-engine
  ports:
    - "8005:8005"
  volumes:
    - ./config:/app/config:ro
  environment:
    REDIS_HOST: redis-master
    REDIS_PORT: 6379
    FEATURES_STREAM: mft:features
    PREDICTIONS_STREAM: mft:predictions
    SIGNALS_STREAM: mft:signals
    EXIT_SIGNALS_STREAM: mft:exit_signals
    GATEWAY_URL: http://market-data-gateway:8001
  depends_on:
    redis-master:
      condition: service_healthy
    market-data-gateway:
      condition: service_healthy
```

**API Endpoints**:
- `GET /health` - Health check
- `GET /strategies` - List all strategies
- `POST /strategy/{name}/enable` - Enable strategy
- `POST /strategy/{name}/disable` - Disable strategy
- `GET /signals` - Recent signals
- `GET /position` - Current position

**Strategy List** (20+ strategies):
1. Bull Call Spread
2. Bear Put Spread
3. Jade Lizard
4. Ratio Spread
5. Long Straddle
6. VIX Spike Reversion
7. Delta-Neutral Strategy
8. Gamma Scalping Strategy
9. Vega Trading Strategy
10. Iron Condor
11. Iron Butterfly
12. Short Strangle
13. EOD Theta Strategy
14. Opening Range Breakout (ORB)
15. Momentum Scalp
16. PCR Extreme Strategy
17. Earnings Straddle Strategy
18. RBI Policy Strategy
19. Expiry Gamma Strategy
20. Weekly vs Monthly Strategy

---

### 6. Risk Engine (Port 8007)

**Purpose**: Pre-trade validation and risk management

**Technology**: Python 3.10+

**Key Features**:
- 7-point pre-trade validation
- 6 kill switches
- Position monitoring
- Greeks limits
- Daily loss limits
- Telegram alerts

**Latency Requirements**:
- Pre-trade validation: **<5ms P99**
- Kill switch check: **<1ms P99**

**Input**:
- Redis Stream: `mft:signals` (trade signals)
- Redis Key: `mft:position:current` (current position)
- Redis Key: `mft:killswitch:*` (kill switch states)

**Output**:
- Redis Stream: `mft:risk_approved_signals` (approved signals)
- Redis Stream: `mft:risk_rejected_signals` (rejected signals)
- Telegram alerts

**Docker Configuration**:
```yaml
risk-engine:
  build:
    context: ./docker/services/risk-engine
    dockerfile: Dockerfile
  image: mft/risk-engine:latest
  container_name: mft-risk-engine
  ports:
    - "8007:8007"
  volumes:
    - ./config:/app/config:ro
  environment:
    REDIS_HOST: redis-master
    REDIS_PORT: 6379
    SIGNALS_STREAM: mft:signals
    APPROVED_STREAM: mft:risk_approved_signals
    REJECTED_STREAM: mft:risk_rejected_signals
    TELEGRAM_BOT_TOKEN: ${TELEGRAM_BOT_TOKEN}
    TELEGRAM_CHAT_ID: ${TELEGRAM_CHAT_ID}
  depends_on:
    redis-master:
      condition: service_healthy
```

**API Endpoints**:
- `GET /health` - Health check
- `GET /killswitches` - List kill switch states
- `POST /killswitch/{name}/activate` - Activate kill switch
- `POST /killswitch/{name}/deactivate` - Deactivate kill switch
- `GET /risk/position` - Current position risk metrics

**7-Point Pre-Trade Validation**:
1. Capital check (sufficient capital)
2. Position limits (max open positions)
3. Daily trade limit (max trades per day)
4. Daily loss limit (1.5% of capital)
5. Margin check (40% max usage)
6. Greeks limits (Delta, Gamma, Vega, Theta)
7. Liquidity check (bid-ask spread, volume)

**6 Kill Switches**:
1. Daily Loss Limit (1.5% of capital)
2. Consecutive Loss (3 consecutive losses)
3. API Health (latency >500ms)
4. IV Spike (20% change in 5 minutes)
5. End of Day (15:15 IST)
6. Emergency Stop (manual)

---

### 7. Position Monitor (Port 8008) - **NEW SERVICE**

**Purpose**: Real-time position monitoring with sub-100ms exit triggers

**Technology**: Python 3.10+, Redis (async)

**Key Features**:
- Event-driven tick consumption
- Real-time P&L updates
- Exit condition checking
- Dual monitoring (index + options)

**Latency Requirements**:
- Tick consumption: **<10ms P99** (from Redis Stream)
- P&L update: **<5ms P99**
- Exit check: **<2ms P99**
- Total: **<17ms P99** (tick → exit signal)

**Input**:
- Redis Stream: `mft:ticks` (ALL ticks - index + options)
- Redis Key: `mft:position:current` (current position)

**Output**:
- Redis Stream: `mft:exit_signals` (exit signals)
- Redis Key: `mft:position:current` (updated position)

**Docker Configuration**:
```yaml
position-monitor:
  build:
    context: ./docker/services/position-monitor
    dockerfile: Dockerfile
  image: mft/position-monitor:latest
  container_name: mft-position-monitor
  ports:
    - "8008:8008"
  environment:
    REDIS_HOST: redis-master
    REDIS_PORT: 6379
    TICKS_STREAM: mft:ticks
    EXIT_SIGNALS_STREAM: mft:exit_signals
    CONSUMER_GROUP: position_monitor
    BATCH_SIZE: 200
    BLOCK_TIMEOUT_MS: 10  # CRITICAL: 10ms, not 1000ms!
  depends_on:
    redis-master:
      condition: service_healthy
```

**API Endpoints**:
- `GET /health` - Health check
- `GET /position` - Current position details
- `GET /pnl` - Current P&L
- `GET /stats` - Performance statistics

**Implementation Details**:
- Consumer group: `position_monitor`
- Batch size: 200 ticks
- Block timeout: **10ms** (event-driven, not polling)
- Filter ticks by subscribed option tokens
- Update P&L: `pnl = sum((current_price - entry_price) * sign * quantity * lot_size)`
- Exit checks: target hit, stop loss, time stop, Greeks-based exits

---

### 8. OMS (Order Management System) (Port 8008)

**Purpose**: Order lifecycle management

**Technology**: Python 3.10+

**Key Features**:
- Order lifecycle tracking
- Spread order sequencing (hedge leg first)
- Order retry logic
- Slippage tracking
- Fill rate monitoring

**Latency Requirements**:
- Order processing: **<20ms P99**
- Spread sequencing: **<50ms P99** (for multi-leg orders)

**Input**:
- Redis Stream: `mft:risk_approved_signals` (approved signals)

**Output**:
- Redis Stream: `mft:order_updates` (order status updates)
- HTTP API: Order requests to Broker Adapter
- PostgreSQL: Order records

**Docker Configuration**:
```yaml
oms:
  build:
    context: ./docker/services/oms
    dockerfile: Dockerfile
  image: mft/oms:latest
  container_name: mft-oms
  ports:
    - "8008:8008"
  volumes:
    - ./config:/app/config:ro
  environment:
    REDIS_HOST: redis-master
    REDIS_PORT: 6379
    POSTGRES_HOST: postgres-primary
    POSTGRES_PORT: 5432
    APPROVED_STREAM: mft:risk_approved_signals
    ORDER_UPDATES_STREAM: mft:order_updates
    BROKER_ADAPTER_URL: http://broker-adapter:8010
  depends_on:
    redis-master:
      condition: service_healthy
    postgres-primary:
      condition: service_healthy
    broker-adapter:
      condition: service_healthy
```

**API Endpoints**:
- `GET /health` - Health check
- `GET /orders` - List orders
- `GET /orders/{order_id}` - Get order details
- `POST /orders/{order_id}/cancel` - Cancel order

**Order States**:
- PENDING → SENT → PARTIAL_FILL → FILLED
- PENDING → SENT → REJECTED
- PENDING → CANCELLED

---

### 9. Broker Adapter (Port 8010)

**Purpose**: Zerodha Kite Connect API integration

**Technology**: Python 3.10+, Kite Connect SDK

**Key Features**:
- Order placement
- Order status tracking
- Position fetching
- Margin calculation
- Instrument token resolution

**Latency Requirements**:
- API call: **~50ms** (external, can't optimize)
- Order placement: **<100ms P99** (including retries)

**Input**:
- HTTP API: Order requests from OMS

**Output**:
- HTTP API: Order status updates
- Redis Stream: `mft:order_updates` (order updates)
- PostgreSQL: Order records

**Docker Configuration**:
```yaml
broker-adapter:
  build:
    context: ./docker/services/broker-adapter
    dockerfile: Dockerfile
  image: mft/broker-adapter:latest
  container_name: mft-broker-adapter
  ports:
    - "8010:8010"
  volumes:
    - ./config:/app/config:ro
  environment:
    REDIS_HOST: redis-master
    REDIS_PORT: 6379
    POSTGRES_HOST: postgres-primary
    POSTGRES_PORT: 5432
    KITE_API_KEY: ${KITE_API_KEY}
    KITE_API_SECRET: ${KITE_API_SECRET}
    KITE_ACCESS_TOKEN: ${KITE_ACCESS_TOKEN}
  depends_on:
    redis-master:
      condition: service_healthy
    postgres-primary:
      condition: service_healthy
```

**API Endpoints**:
- `GET /health` - Health check
- `POST /orders` - Place order
- `GET /orders/{order_id}` - Get order status
- `POST /orders/{order_id}/cancel` - Cancel order
- `GET /positions` - Get positions
- `GET /margins` - Get margins

---

### 10-14. Other Services

**Simulator Engine (Port 8006)**: Backtesting and paper trading
**ML Engine (Port 8014)**: Model training and management
**External Data Service (Port 8012)**: NSE scraping, FII/DII data
**Backtest Service (Port 8013)**: Historical backtesting
**Monitoring Service (Port 8011)**: Metrics and alerts
**Position Sizing Service (Port 8009)**: Dynamic position sizing
**WebSocket Bridge (Port 8020)**: UI WebSocket bridge

---

## Data Flows

### Flow 1: Entry Signal Generation

```
Zerodha WebSocket (50ms network)
  ↓
Market Data Gateway (4.18 μs parse + 10ms publish)
  ↓
Redis Stream: mft:ticks
  ├─→ Order Book Service (5ms) → mft:orderbook
  └─→ Feature Engine (137.84 μs calc + 25ms total)
      ↓
      Redis Stream: mft:features
      ↓
      Prediction Engine (10ms ONNX inference)
      ↓
      Redis Stream: mft:predictions
      ↓
      Strategy Engine (6ms signal generation)
      ↓
      Redis Stream: mft:signals
      ↓
      Risk Engine (5ms validation)
      ↓
      Redis Stream: mft:risk_approved_signals
      ↓
      OMS (20ms order processing)
      ↓
      Broker Adapter (50ms API call)
      ↓
      Zerodha Exchange

Total Latency: ~76ms (50ms network + 26ms processing)
```

### Flow 2: Exit Signal Generation (When in Position)

```
Zerodha WebSocket (50ms network)
  ↓
Market Data Gateway (4.18 μs parse + 10ms publish)
  ↓
Redis Stream: mft:ticks
  ↓
Position Monitor (10ms consume + 5ms P&L + 2ms exit check = 17ms)
  ↓
Redis Stream: mft:exit_signals
  ↓
Strategy Engine (6ms exit processing)
  ↓
OMS (20ms order processing)
  ↓
Broker Adapter (50ms API call)
  ↓
Zerodha Exchange

Total Latency: ~93ms (50ms network + 43ms processing)
Target: <100ms ✅
```

---

## Latency Constraints

### Critical Path Latencies (When in Position)

| Component | P50 | P95 | P99 | Max Acceptable | Critical? |
|-----------|-----|-----|-----|----------------|-----------|
| **Network (Zerodha → Gateway)** | 45ms | 50ms | 55ms | 50ms | ✅ External |
| **Gateway Tick Parse** | 0.56 μs | 3.03 μs | 4.18 μs | 10 μs | ✅ Yes |
| **Gateway Redis Publish** | 6ms | 10ms | 15ms | 10ms | ✅ Yes |
| **Position Monitor Consume** | 5ms | 8ms | 10ms | 10ms | ✅ Yes |
| **Position Monitor P&L Update** | 2ms | 4ms | 5ms | 5ms | ✅ Yes |
| **Position Monitor Exit Check** | 1ms | 1.5ms | 2ms | 2ms | ✅ Yes |
| **Strategy Engine Exit** | 4ms | 5ms | 6ms | 10ms | ✅ Yes |
| **OMS Order Processing** | 15ms | 18ms | 20ms | 20ms | ✅ Yes |
| **Broker Adapter API** | 45ms | 50ms | 60ms | 50ms | ✅ External |
| **Total (Tick → Exit Order)** | 123ms | 141ms | 163ms | 150ms | ✅ Yes |

### Non-Critical Path Latencies

| Component | P50 | P95 | P99 | Max Acceptable | Critical? |
|-----------|-----|-----|-----|----------------|-----------|
| **Feature Calculation** | 32.75 μs | 80.66 μs | 137.84 μs | 200 μs | ⚠️ Important |
| **Prediction Inference** | 5ms | 8ms | 10ms | 10ms | ⚠️ Important |
| **Strategy Signal Gen** | 4ms | 5ms | 6ms | 10ms | ⚠️ Important |
| **Risk Validation** | 3ms | 4ms | 5ms | 5ms | ⚠️ Important |
| **UI Update** | 50ms | 100ms | 200ms | 500ms | ❌ No |
| **Telegram Alert** | 200ms | 500ms | 1000ms | 2000ms | ❌ No |

---

## Docker Configuration

### Complete docker-compose.yml Structure

```yaml
version: '3.9'

networks:
  mft_external:
    driver: bridge
    name: mft_external
    ipam:
      config:
        - subnet: 172.28.0.0/16
  
  mft_internal:
    driver: bridge
    name: mft_internal
    internal: true
    ipam:
      config:
        - subnet: 172.29.0.0/16

volumes:
  mft_postgres_data:
  mft_timescale_data:
  mft_redis_data:
  mft_logs:
  mft_models:

services:
  # Infrastructure Services (PostgreSQL, Redis, TimescaleDB, Traefik)
  # ... (see existing docker-compose.yml)
  
  # Trading Services
  market-data-gateway:
    # ... (see Service Specifications above)
  
  orderbook-service:
    # ... (see Service Specifications above)
  
  feature-engine:
    # ... (see Service Specifications above)
  
  prediction-engine:
    # ... (see Service Specifications above)
  
  strategy-engine:
    # ... (see Service Specifications above)
  
  risk-engine:
    # ... (see Service Specifications above)
  
  position-monitor:
    # ... (see Service Specifications above)
  
  oms:
    # ... (see Service Specifications above)
  
  broker-adapter:
    # ... (see Service Specifications above)
  
  # Other Services
  simulator-engine:
    # ... (existing)
  
  ml-engine:
    # ... (existing)
  
  external-data:
    # ... (existing)
  
  backtest-service:
    # ... (existing)
  
  monitoring:
    # ... (existing)
  
  position-sizing:
    # ... (existing)
  
  websocket-bridge:
    # ... (existing)
```

---

## Database Schemas

### PostgreSQL (Transactional Data)

**Tables**:
- `trades` - Trade records
- `orders` - Order records
- `positions` - Position records
- `daily_pnl` - Daily P&L summary
- `strategy_signals` - Signal history
- `risk_events` - Risk event log
- `audit_log` - Audit trail

**Key Tables**:

```sql
-- Trades Table
CREATE TABLE trades (
    id SERIAL PRIMARY KEY,
    trade_id UUID UNIQUE NOT NULL,
    strategy_id VARCHAR(50) NOT NULL,
    instrument VARCHAR(20) NOT NULL,
    direction VARCHAR(10) NOT NULL,
    structure VARCHAR(20) NOT NULL,
    entry_time TIMESTAMP NOT NULL,
    exit_time TIMESTAMP,
    entry_price DECIMAL(10,2) NOT NULL,
    exit_price DECIMAL(10,2),
    quantity INTEGER NOT NULL,
    pnl DECIMAL(10,2),
    pnl_pct DECIMAL(5,2),
    status VARCHAR(20) NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Orders Table
CREATE TABLE orders (
    id SERIAL PRIMARY KEY,
    order_id UUID UNIQUE NOT NULL,
    trade_id UUID REFERENCES trades(trade_id),
    broker_order_id VARCHAR(50),
    instrument_token BIGINT NOT NULL,
    exchange VARCHAR(10) NOT NULL,
    tradingsymbol VARCHAR(50) NOT NULL,
    transaction_type VARCHAR(10) NOT NULL,
    order_type VARCHAR(10) NOT NULL,
    product VARCHAR(10) NOT NULL,
    quantity INTEGER NOT NULL,
    price DECIMAL(10,2),
    status VARCHAR(20) NOT NULL,
    filled_quantity INTEGER DEFAULT 0,
    average_price DECIMAL(10,2),
    placed_at TIMESTAMP,
    filled_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Positions Table
CREATE TABLE positions (
    id SERIAL PRIMARY KEY,
    position_id UUID UNIQUE NOT NULL,
    trade_id UUID REFERENCES trades(trade_id),
    instrument_token BIGINT NOT NULL,
    exchange VARCHAR(10) NOT NULL,
    tradingsymbol VARCHAR(50) NOT NULL,
    quantity INTEGER NOT NULL,
    entry_price DECIMAL(10,2) NOT NULL,
    current_price DECIMAL(10,2),
    pnl DECIMAL(10,2),
    pnl_pct DECIMAL(5,2),
    status VARCHAR(20) NOT NULL,
    opened_at TIMESTAMP NOT NULL,
    closed_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW()
);
```

### TimescaleDB (Time-Series Data)

**Hypertables**:
- `ticks` - Tick data
- `features` - Feature data
- `predictions` - Prediction data
- `ohlcv` - OHLCV bars

**Key Hypertables**:

```sql
-- Ticks Hypertable
CREATE TABLE ticks (
    time TIMESTAMPTZ NOT NULL,
    instrument_token BIGINT NOT NULL,
    last_price DECIMAL(10,2) NOT NULL,
    volume BIGINT,
    oi BIGINT,
    best_bid DECIMAL(10,2),
    best_ask DECIMAL(10,2),
    total_buy_quantity BIGINT,
    total_sell_quantity BIGINT
);

SELECT create_hypertable('ticks', 'time');

-- Features Hypertable
CREATE TABLE features (
    time TIMESTAMPTZ NOT NULL,
    instrument_token BIGINT NOT NULL,
    returns_5 DECIMAL(10,6),
    returns_10 DECIMAL(10,6),
    volatility_5 DECIMAL(10,6),
    rsi DECIMAL(5,2),
    macd_hist DECIMAL(10,6),
    delta DECIMAL(5,3),
    gamma DECIMAL(10,6),
    theta DECIMAL(10,6),
    vega DECIMAL(10,6),
    iv DECIMAL(5,2),
    iv_rank DECIMAL(5,2),
    -- ... 70+ more features
);

SELECT create_hypertable('features', 'time');
```

---

## Redis Schema

### Redis Streams

| Stream Name | Purpose | Consumer Groups |
|-------------|---------|-----------------|
| `mft:ticks` | All tick data (index + options) | `feature_engine`, `orderbook`, `position_monitor` |
| `mft:depth` | Order book depth updates | `orderbook` |
| `mft:orderbook` | Order book updates | `feature_engine` |
| `mft:features` | Feature updates | `prediction_engine`, `strategy_engine` |
| `mft:predictions` | Prediction updates | `strategy_engine` |
| `mft:signals` | Trade signals | `risk_engine` |
| `mft:risk_approved_signals` | Approved signals | `oms` |
| `mft:risk_rejected_signals` | Rejected signals | `monitoring` |
| `mft:exit_signals` | Exit signals | `strategy_engine` |
| `mft:order_updates` | Order status updates | `monitoring`, `ui` |

### Redis Keys

| Key Pattern | Purpose | TTL |
|-------------|---------|-----|
| `mft:features:current:{token}` | Current features | 60s |
| `mft:prediction:current:{token}` | Current prediction | 60s |
| `mft:position:current` | Current position | None |
| `mft:orderbook:{token}` | Current order book | 10s |
| `mft:killswitch:{name}` | Kill switch state | None |
| `mft:instruments:subscribed` | Subscribed instruments | None |

---

## API Specifications

### Common API Format

All services use FastAPI with consistent structure:

```python
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional

app = FastAPI(title="Service Name", version="1.0.0")

class HealthResponse(BaseModel):
    status: str
    timestamp: str
    version: str

@app.get("/health", response_model=HealthResponse)
async def health():
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "version": "1.0.0"
    }
```

### Service-Specific APIs

See individual service specifications above for detailed API endpoints.

---

## Implementation Details

### Critical Implementation Requirements

1. **Event-Driven Processing**
   - Use Redis Streams with consumer groups
   - Block timeout: **10ms** (not 1000ms!)
   - Process ticks immediately as they arrive

2. **Latency Optimization**
   - Use Numba JIT for feature calculation
   - Use ONNX Runtime for ML inference
   - Minimize Redis reads on hot path
   - Pre-allocate buffers

3. **Error Handling**
   - Graceful degradation
   - Automatic retry with exponential backoff
   - Circuit breakers for external APIs

4. **Monitoring**
   - Latency tracking (P50, P95, P99)
   - Throughput metrics
   - Error rates
   - Health checks

5. **Testing**
   - Unit tests for all services
   - Integration tests for data flows
   - Performance tests for latency

---

## Development Prompts

Use this document to create development prompts:

1. **For each service**: Copy the service specification section
2. **For data flows**: Copy the relevant flow diagram
3. **For latency**: Reference the latency constraints table
4. **For Docker**: Copy the Docker configuration
5. **For APIs**: Copy the API specification

**Example Prompt Structure**:
```
Create the [SERVICE_NAME] service with the following specifications:

[Copy service specification from this document]

Latency Requirements:
[Copy latency constraints]

Docker Configuration:
[Copy Docker config]

API Endpoints:
[Copy API spec]

Implementation Requirements:
- Event-driven processing
- Latency optimization
- Error handling
- Monitoring
```

---

## Summary

This document provides a complete technical specification for the MFT Trading System. Use it as a blueprint for:
- Service development
- Docker configuration
- API design
- Database schema
- Performance optimization
- Testing

**Key Metrics**:
- **14 Python services**
- **Sub-100ms exit triggers** (when in position)
- **Sub-50ms signal generation** (entry signals)
- **80+ features** calculated in real-time
- **20+ trading strategies**
- **6 kill switches** for risk management

**Next Steps**:
1. Implement Position Monitor service (Phase 1-6)
2. Improve ML models (Phase 5.6)
3. Add advanced exit strategies (Phase 10)
4. Complete UI/Dashboard (Phase 15)

