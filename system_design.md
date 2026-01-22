# MFT Trading System - Complete System Design

## 1. HIGH-LEVEL ARCHITECTURE

```
┌─────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                    MFT TRADING SYSTEM - MICROSERVICES ARCHITECTURE                               │
│                                         (All Components in Docker Containers)                                    │
├─────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                                                  │
│    ┌─────────────────────────────────────────────────────────────────────────────────────────────────────────┐  │
│    │                                          EXTERNAL LAYER                                                  │  │
│    │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐              │  │
│    │  │    NSE       │  │   Zerodha    │  │   India      │  │    News      │  │   Economic   │              │  │
│    │  │  Exchange    │  │   Kite API   │  │   VIX        │  │   Feeds      │  │   Calendar   │              │  │
│    │  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘              │  │
│    └─────────┼──────────────────┼──────────────────┼──────────────────┼──────────────────┼────────────────────┘  │
│              │                  │                  │                  │                  │                       │
│              └──────────────────┴──────────────────┴──────────────────┴──────────────────┘                       │
│                                                    │                                                             │
│    ┌───────────────────────────────────────────────▼───────────────────────────────────────────────────────────┐│
│    │                                        API GATEWAY (Kong/Traefik)                                         ││
│    │                                   Load Balancing | Rate Limiting | Auth                                    ││
│    │                                         Port: 8000 (External)                                              ││
│    └───────────────────────────────────────────────┬───────────────────────────────────────────────────────────┘│
│                                                    │                                                             │
│    ┌───────────────────────────────────────────────▼───────────────────────────────────────────────────────────┐│
│    │                                      SERVICE MESH (Consul + Envoy)                                        ││
│    │                              Service Discovery | Health Checks | Circuit Breaker                          ││
│    └───────────────────────────────────────────────┬───────────────────────────────────────────────────────────┘│
│                                                    │                                                             │
│    ┌───────────────────────────────────────────────┴───────────────────────────────────────────────────────────┐│
│    │                                          MESSAGE BUS (Redis Streams)                                       ││
│    │                          Event-Driven Communication | Pub/Sub | Stream Processing                          ││
│    └───────────────────────────────────────────────────────────────────────────────────────────────────────────┘│
│                                                                                                                  │
│    ┌─────────────────────────────────────────────────────────────────────────────────────────────────────────┐  │
│    │                                           CORE SERVICES LAYER                                            │  │
│    │                                                                                                          │  │
│    │  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐       │  │
│    │  │  Market     │ │  Order      │ │  Feature    │ │ Prediction  │ │  Strategy   │ │  Simulator  │       │  │
│    │  │  Data       │ │  Book       │ │  Engine     │ │  Engine     │ │  Engine     │ │  Engine     │       │  │
│    │  │  Gateway    │ │  Service    │ │  Service    │ │  Service    │ │  Service    │ │             │       │  │
│    │  │  :8001      │ │  :8002      │ │  :8003      │ │  :8004      │ │  :8005      │ │  :8006      │       │  │
│    │  └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘       │  │
│    │                                                                                                          │  │
│    │  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐       │  │
│    │  │   Risk      │ │    OMS      │ │  Position   │ │  Broker     │ │  Monitoring │ │  External   │       │  │
│    │  │  Engine     │ │  Service    │ │  Sizing     │ │  Adapter    │ │  Service    │ │  Data       │       │  │
│    │  │  Service    │ │             │ │  Service    │ │  (Zerodha)  │ │             │ │  Client     │       │  │
│    │  │  :8007      │ │  :8008      │ │  :8009      │ │  :8010      │ │  :8011      │ │  :8012      │       │  │
│    │  └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘       │  │
│    │                                                                                                          │  │
│    │  ┌─────────────┐                                                                                        │  │
│    │  │  Backtest   │                                                                                        │  │
│    │  │  Service    │                                                                                        │  │
│    │  │  :8013      │                                                                                        │  │
│    │  └─────────────┘                                                                                        │  │
│    │                                                                                                          │  │
│    └─────────────────────────────────────────────────────────────────────────────────────────────────────────┘  │
│                                                                                                                  │
│    ┌─────────────────────────────────────────────────────────────────────────────────────────────────────────┐  │
│    │                                       DATA PERSISTENCE LAYER                                             │  │
│    │                                    (Active-Passive Clusters with Failover)                               │  │
│    │                                                                                                          │  │
│    │  ┌─────────────────────────────────┐  ┌─────────────────────────────────┐  ┌──────────────────────────┐ │  │
│    │  │      REDIS CLUSTER              │  │      POSTGRESQL CLUSTER         │  │   TIMESCALEDB CLUSTER    │ │  │
│    │  │   (Hot Data / Cache)            │  │   (Transactional Data)          │  │   (Time-Series Data)     │ │  │
│    │  │                                 │  │                                 │  │                          │ │  │
│    │  │  ┌─────────┐   ┌─────────┐     │  │  ┌─────────┐   ┌─────────┐     │  │  ┌────────┐  ┌────────┐  │ │  │
│    │  │  │ PRIMARY │◄─►│ REPLICA │     │  │  │ PRIMARY │──►│ STANDBY │     │  │  │PRIMARY │─►│STANDBY │  │ │  │
│    │  │  │ :6379   │   │ :6380   │     │  │  │ :5432   │   │ :5433   │     │  │  │ :5434  │  │ :5435  │  │ │  │
│    │  │  └─────────┘   └─────────┘     │  │  └─────────┘   └─────────┘     │  │  └────────┘  └────────┘  │ │  │
│    │  │       │             │          │  │       │             ▲          │  │      │           ▲       │ │  │
│    │  │       └──────┬──────┘          │  │       │    Streaming│          │  │      │  Streaming│       │ │  │
│    │  │              │                 │  │       │    Replication         │  │      │  Replication      │ │  │
│    │  │        ┌─────▼─────┐           │  │       │             │          │  │      │           │       │ │  │
│    │  │        │ SENTINEL  │           │  │  ┌────▼─────────────┴───┐      │  │ ┌────▼───────────┴────┐  │ │  │
│    │  │        │ (Failover)│           │  │  │     PGPOOL-II        │      │  │ │    PGPOOL-II        │  │ │  │
│    │  │        │ :26379    │           │  │  │ (Connection Pooling  │      │  │ │ (Connection Pooling │  │ │  │
│    │  │        └───────────┘           │  │  │  + Auto Failover)    │      │  │ │  + Auto Failover)   │  │ │  │
│    │  │                                 │  │  │     :5430            │      │  │ │     :5436           │  │ │  │
│    │  │                                 │  │  └──────────────────────┘      │  │ └─────────────────────┘  │ │  │
│    │  └─────────────────────────────────┘  └─────────────────────────────────┘  └──────────────────────────┘ │  │
│    │                                                                                                          │  │
│    └─────────────────────────────────────────────────────────────────────────────────────────────────────────┘  │
│                                                                                                                  │
│    ┌─────────────────────────────────────────────────────────────────────────────────────────────────────────┐  │
│    │                                      OBSERVABILITY LAYER                                                 │  │
│    │                                                                                                          │  │
│    │  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐       │  │
│    │  │ Prometheus  │ │  Grafana    │ │   Jaeger    │ │    ELK      │ │  AlertMgr   │ │  Telegram   │       │  │
│    │  │  (Metrics)  │ │ (Dashboard) │ │  (Tracing)  │ │  (Logging)  │ │  (Alerts)   │ │    Bot      │       │  │
│    │  │  :9090      │ │  :3000      │ │  :16686     │ │  :5601      │ │  :9093      │ │             │       │  │
│    │  └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘       │  │
│    │                                                                                                          │  │
│    └─────────────────────────────────────────────────────────────────────────────────────────────────────────┘  │
│                                                                                                                  │
└─────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. DATABASE CLUSTER ARCHITECTURE (Active-Passive with Auto-Failover)

### 2.1 PostgreSQL Cluster (Transactional Data)

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                           POSTGRESQL HIGH AVAILABILITY CLUSTER                            │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                           │
│                              ┌──────────────────────┐                                    │
│                              │      PGPOOL-II       │                                    │
│                              │   (Virtual IP)       │                                    │
│                              │   :5430              │                                    │
│                              │                      │                                    │
│                              │ • Connection Pooling │                                    │
│                              │ • Load Balancing     │                                    │
│                              │ • Auto Failover      │                                    │
│                              │ • Health Checks      │                                    │
│                              └──────────┬───────────┘                                    │
│                                         │                                                │
│                    ┌────────────────────┼────────────────────┐                          │
│                    │                    │                    │                          │
│                    ▼                    │                    ▼                          │
│        ┌───────────────────┐            │        ┌───────────────────┐                  │
│        │   PRIMARY NODE    │            │        │   STANDBY NODE    │                  │
│        │   (Active)        │            │        │   (Passive)       │                  │
│        │                   │            │        │                   │                  │
│        │   postgres-primary│            │        │  postgres-standby │                  │
│        │   :5432           │            │        │   :5433           │                  │
│        │                   │            │        │                   │                  │
│        │ ┌───────────────┐ │            │        │ ┌───────────────┐ │                  │
│        │ │   mft_db      │ │ ──────────────────► │ │   mft_db      │ │                  │
│        │ │               │ │  Streaming          │ │   (replica)   │ │                  │
│        │ │ • trades      │ │  Replication        │ │               │ │                  │
│        │ │ • orders      │ │  (async)            │ │ READ-ONLY     │ │                  │
│        │ │ • positions   │ │            │        │ │ QUERIES       │ │                  │
│        │ │ • daily_pnl   │ │            │        │ │               │ │                  │
│        │ │ • risk_events │ │            │        │ │               │ │                  │
│        │ │ • audit_log   │ │            │        │ │               │ │                  │
│        │ └───────────────┘ │            │        │ └───────────────┘ │                  │
│        │                   │            │        │                   │                  │
│        │  WRITE + READ     │            │        │  READ ONLY        │                  │
│        └───────────────────┘            │        └───────────────────┘                  │
│                                         │                                                │
│                              ┌──────────┴───────────┐                                   │
│                              │   FAILOVER PROCESS   │                                   │
│                              │                      │                                   │
│                              │ 1. Pgpool detects    │                                   │
│                              │    primary failure   │                                   │
│                              │ 2. Promote standby   │                                   │
│                              │    to primary        │                                   │
│                              │ 3. Update routing    │                                   │
│                              │ 4. Alert operators   │                                   │
│                              │                      │                                   │
│                              │ RTO: < 30 seconds    │                                   │
│                              │ RPO: < 1 second      │                                   │
│                              └──────────────────────┘                                   │
│                                                                                           │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Redis Cluster (Cache/Hot Data)

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                             REDIS HIGH AVAILABILITY CLUSTER                               │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                           │
│                              ┌──────────────────────┐                                    │
│                              │   REDIS SENTINEL     │                                    │
│                              │   (3 instances)      │                                    │
│                              │                      │                                    │
│                              │ sentinel-1 :26379    │                                    │
│                              │ sentinel-2 :26380    │                                    │
│                              │ sentinel-3 :26381    │                                    │
│                              │                      │                                    │
│                              │ • Monitoring         │                                    │
│                              │ • Auto Failover      │                                    │
│                              │ • Notification       │                                    │
│                              └──────────┬───────────┘                                    │
│                                         │                                                │
│                    ┌────────────────────┼────────────────────┐                          │
│                    │                    │                    │                          │
│                    ▼                    │                    ▼                          │
│        ┌───────────────────┐            │        ┌───────────────────┐                  │
│        │   MASTER NODE     │            │        │   REPLICA NODE    │                  │
│        │   (Active)        │            │        │   (Passive)       │                  │
│        │                   │            │        │                   │                  │
│        │   redis-master    │            │        │   redis-replica   │                  │
│        │   :6379           │            │        │   :6380           │                  │
│        │                   │            │        │                   │                  │
│        │ Data:             │            │        │ Data:             │                  │
│        │ • positions       │ ──────────────────► │ • positions       │                  │
│        │ • active_orders   │  Async              │ • active_orders   │                  │
│        │ • feature_cache   │  Replication        │ • feature_cache   │                  │
│        │ • regime_state    │            │        │ • regime_state    │                  │
│        │ • session_data    │            │        │ • session_data    │                  │
│        │ • risk_metrics    │            │        │ • risk_metrics    │                  │
│        │                   │            │        │                   │                  │
│        │  WRITE + READ     │            │        │  READ ONLY        │                  │
│        └───────────────────┘            │        └───────────────────┘                  │
│                                         │                                                │
│                              ┌──────────┴───────────┐                                   │
│                              │   FAILOVER PROCESS   │                                   │
│                              │                      │                                   │
│                              │ 1. Sentinel quorum   │                                   │
│                              │    detects failure   │                                   │
│                              │ 2. Elect new master  │                                   │
│                              │ 3. Reconfigure       │                                   │
│                              │    replica           │                                   │
│                              │ 4. Update clients    │                                   │
│                              │                      │                                   │
│                              │ Failover: < 10 sec   │                                   │
│                              └──────────────────────┘                                   │
│                                                                                           │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

### 2.3 TimescaleDB Cluster (Time-Series Data)

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                           TIMESCALEDB HIGH AVAILABILITY CLUSTER                           │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                           │
│                              ┌──────────────────────┐                                    │
│                              │      PGPOOL-II       │                                    │
│                              │   (TimescaleDB)      │                                    │
│                              │   :5436              │                                    │
│                              └──────────┬───────────┘                                    │
│                                         │                                                │
│                    ┌────────────────────┼────────────────────┐                          │
│                    │                    │                    │                          │
│                    ▼                    │                    ▼                          │
│        ┌───────────────────┐            │        ┌───────────────────┐                  │
│        │   PRIMARY NODE    │            │        │   STANDBY NODE    │                  │
│        │                   │            │        │                   │                  │
│        │   timescale-pri   │            │        │  timescale-stby   │                  │
│        │   :5434           │            │        │   :5435           │                  │
│        │                   │            │        │                   │                  │
│        │ Hypertables:      │            │        │ Hypertables:      │                  │
│        │ • ohlcv_30sec     │ ──────────────────► │ • ohlcv_30sec     │                  │
│        │ • ohlcv_1min      │  Streaming          │ • ohlcv_1min      │                  │
│        │ • options_chain   │  Replication        │ • options_chain   │                  │
│        │ • iv_history      │            │        │ • iv_history      │                  │
│        │ • greeks_history  │            │        │ • greeks_history  │                  │
│        │ • features        │            │        │ • features        │                  │
│        │                   │            │        │                   │                  │
│        │ Retention: 6mo    │            │        │ Retention: 6mo    │                  │
│        │ Compression: ON   │            │        │ Compression: ON   │                  │
│        └───────────────────┘            │        └───────────────────┘                  │
│                                         │                                                │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. MICROSERVICES ARCHITECTURE

### 3.1 Service Communication Matrix

```
┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│                              SERVICE COMMUNICATION MATRIX                                    │
├─────────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                              │
│  ┌─────────────────┐     REST API (Sync)      ┌─────────────────┐                          │
│  │                 │ ◄─────────────────────── │                 │                          │
│  │   Service A     │                          │   Service B     │                          │
│  │                 │ ───────────────────────► │                 │                          │
│  └─────────────────┘    Redis Streams (Async) └─────────────────┘                          │
│                                                                                              │
│  Communication Types:                                                                        │
│  ═══════════════════                                                                        │
│                                                                                              │
│  1. SYNCHRONOUS (REST/gRPC) - For request-response patterns                                │
│     • Order placement → OMS                                                                 │
│     • Risk check → Risk Engine                                                              │
│     • Position query → Position Service                                                     │
│                                                                                              │
│  2. ASYNCHRONOUS (Redis Streams) - For event-driven patterns                               │
│     • Market data ticks → All consumers                                                     │
│     • Trade events → Monitoring, Database                                                   │
│     • Signals → Strategy Engine                                                             │
│                                                                                              │
├─────────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                              │
│  SERVICE DEPENDENCIES:                                                                       │
│                                                                                              │
│  Market Data Gateway ───► Order Book Service                                                │
│         │                        │                                                          │
│         │                        ▼                                                          │
│         │                 Feature Engine ───► Prediction Engine                             │
│         │                                            │                                      │
│         │                                            ▼                                      │
│         │                                     Strategy Engine                               │
│         │                                            │                                      │
│         │                    ┌───────────────────────┼───────────────────┐                 │
│         │                    │                       │                   │                 │
│         │                    ▼                       ▼                   ▼                 │
│         │             Risk Engine           Position Sizing         OMS Service            │
│         │                    │                       │                   │                 │
│         │                    └───────────────────────┼───────────────────┘                 │
│         │                                            │                                      │
│         │                                            ▼                                      │
│         │                                    Broker Adapter                                 │
│         │                                            │                                      │
│         │                                            ▼                                      │
│         └────────────────────────────────► Zerodha API                                     │
│                                                                                              │
└─────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Service Specifications

| Service | Language | Port | Memory | CPU | Replicas |
|---------|----------|------|--------|-----|----------|
| market-data-gateway | Python 3.11 | 8001 | 1GB | 2 | 1 |
| orderbook-service | Python 3.11 | 8002 | 512MB | 1 | 1 |
| feature-engine | Python 3.11 | 8003 | 1GB | 2 | 1 |
| prediction-engine | Python 3.11 | 8004 | 1GB | 2 | 1 |
| strategy-engine | Python 3.11 | 8005 | 512MB | 1 | 1 |
| simulator-engine | Python 3.11 | 8006 | 2GB | 2 | 1 |
| risk-engine | Python 3.11 | 8007 | 512MB | 1 | 1 |
| oms-service | C++20 | 8008 | 512MB | 1 | 1 |
| position-sizing | C++20 | 8009 | 256MB | 0.5 | 1 |
| broker-adapter | C++20 | 8010 | 256MB | 0.5 | 1 |
| monitoring-service | Python 3.11 | 8011 | 256MB | 0.5 | 1 |
| external-data-client | Python 3.11 | 8012 | 256MB | 0.5 | 1 |
| backtest-service | Python 3.11 | 8013 | 2GB | 2 | 1 |

### 3.3 Service API Endpoints

#### Market Data Gateway (8001)
```
GET  /health              - Health check
GET  /status              - Connection status
GET  /subscriptions       - List subscribed instruments
POST /subscribe           - Subscribe to instruments
POST /unsubscribe         - Unsubscribe from instruments
```

#### Order Book Service (8002)
```
GET  /health              - Health check
GET  /book/{instrument}   - Get L2 order book
GET  /vwap/{instrument}   - Get VWAP
GET  /oi/{instrument}     - Get open interest
GET  /spread/{instrument} - Get bid-ask spread
```

#### Feature Engine (8003)
```
GET  /health              - Health check
GET  /features/current    - Get current feature vector
GET  /features/history    - Get historical features
GET  /iv/{instrument}     - Get implied volatility
GET  /greeks/{instrument} - Get option greeks
```

#### Prediction Engine (8004)
```
GET  /health              - Health check
POST /predict/regime      - Get regime prediction
POST /predict/direction   - Get direction prediction
POST /predict/volatility  - Get volatility prediction
GET  /models/status       - Get model status
```

#### Strategy Engine (8005)
```
GET  /health                    - Health check
GET  /strategies                - List all strategies
GET  /signals/current           - Get current signals
POST /strategies/{id}/enable    - Enable strategy
POST /strategies/{id}/disable   - Disable strategy
```

#### Simulator Engine (8006)
```
GET  /health              - Health check
POST /simulate            - Run simulation
GET  /status              - Simulation status
GET  /results             - Get results
```

#### OMS Service (8008)
```
GET    /health            - Health check
POST   /orders            - Place new order
GET    /orders/{id}       - Get order status
DELETE /orders/{id}       - Cancel order
GET    /orders/active     - List active orders
POST   /spreads           - Place spread order
GET    /audit/{order_id}  - Get order audit trail
```

#### Risk Engine (8007)
```
GET  /health              - Health check
POST /validate            - Validate trade
GET  /metrics             - Get risk metrics
POST /killswitch/activate - Activate kill switch
GET  /killswitch/status   - Get kill switch status
```

#### Position Sizing (8009)
```
GET  /health              - Health check
POST /calculate           - Calculate position size
GET  /margin/{instrument} - Get margin requirement
GET  /params              - Get sizing parameters
```

#### Broker Adapter (8010)
```
GET  /health              - Health check
POST /orders/place        - Place order via Zerodha
POST /orders/modify       - Modify order
POST /orders/cancel       - Cancel order
GET  /positions           - Get positions
GET  /margins             - Get margins
POST /auth/login          - Initiate login flow
GET  /auth/status         - Get auth status
```

#### Monitoring Service (8011)
```
GET  /health              - Health check
GET  /metrics             - Prometheus metrics
POST /alerts              - Receive alert
GET  /alerts/history      - Get alert history
POST /telegram/send       - Send Telegram message
```

#### External Data Client (8012)
```
GET  /health              - Health check
GET  /metrics             - Prometheus metrics
GET  /fii-dii             - Get FII/DII data
GET  /calendar            - Get economic calendar
GET  /option-chain/{sym}  - Get option chain
GET  /market-status       - Get market status
GET  /expiry/weekly       - Get weekly expiry dates
GET  /holidays            - Get NSE holidays
GET  /pcr/{symbol}        - Get Put/Call ratio
GET  /max-pain/{symbol}   - Get max pain strike
```

#### Backtest Service (8013)
```
GET  /health              - Health check
GET  /metrics             - Prometheus metrics
POST /backtest/run        - Start backtest
GET  /backtest/{id}/status - Get backtest status
GET  /backtest/{id}/results - Get backtest results
GET  /backtest/list       - List all backtests
DELETE /backtest/{id}     - Delete backtest job
GET  /paper/portfolio     - Paper trading portfolio
GET  /paper/trades        - Paper trading trades
GET  /paper/pnl           - Paper trading P&L
```

---

## 4. DOCKER NETWORK ARCHITECTURE

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                              DOCKER NETWORK TOPOLOGY                                      │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                           │
│  ┌─────────────────────────────────────────────────────────────────────────────────────┐ │
│  │                           EXTERNAL NETWORK (mft_external)                            │ │
│  │                              Exposed to Host Machine                                  │ │
│  │                                                                                       │ │
│  │  ┌────────────┐  ┌────────────┐  ┌────────────┐  ┌────────────┐                     │ │
│  │  │ API Gateway│  │  Grafana   │  │ Prometheus │  │   Jaeger   │                     │ │
│  │  │   :8000    │  │   :3000    │  │   :9090    │  │   :16686   │                     │ │
│  │  └────────────┘  └────────────┘  └────────────┘  └────────────┘                     │ │
│  │                                                                                       │ │
│  └─────────────────────────────────────────────────────────────────────────────────────┘ │
│                                           │                                              │
│                                           │ (Bridge)                                     │
│                                           │                                              │
│  ┌─────────────────────────────────────────────────────────────────────────────────────┐ │
│  │                           INTERNAL NETWORK (mft_internal)                            │ │
│  │                              Isolated Service Communication                           │ │
│  │                                                                                       │ │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐     │ │
│  │  │ market-  │ │ order-   │ │ feature- │ │predict-  │ │strategy- │ │   oms-   │     │ │
│  │  │ data-gw  │ │ book     │ │ engine   │ │ engine   │ │ engine   │ │ service  │     │ │
│  │  └──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────┘     │ │
│  │                                                                                       │ │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐     │ │
│  │  │  risk-   │ │position- │ │external- │ │ broker-  │ │ monitor- │ │backtest- │     │ │
│  │  │ engine   │ │ sizing   │ │ data     │ │ adapter  │ │ service  │ │ service  │     │ │
│  │  └──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────┘     │ │
│  │                                                                                       │ │
│  │  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐                   │ │
│  │  │  Redis Cluster   │  │ PostgreSQL Cluster│  │ TimescaleDB      │                   │ │
│  │  │  master+replica  │  │ primary+standby  │  │ primary+standby  │                   │ │
│  │  │  +sentinel       │  │ +pgpool          │  │ +pgpool          │                   │ │
│  │  └──────────────────┘  └──────────────────┘  └──────────────────┘                   │ │
│  │                                                                                       │ │
│  └─────────────────────────────────────────────────────────────────────────────────────┘ │
│                                                                                           │
│  ┌─────────────────────────────────────────────────────────────────────────────────────┐ │
│  │                            DATA VOLUMES (Persistent)                                 │ │
│  │                                                                                       │ │
│  │  mft_redis_data     mft_postgres_data     mft_timescale_data     mft_logs           │ │
│  │  mft_models         mft_config            mft_backtest_data                          │ │
│  │                                                                                       │ │
│  └─────────────────────────────────────────────────────────────────────────────────────┘ │
│                                                                                           │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 5. DATA FLOW ARCHITECTURE

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              TRADING CYCLE (Every 30 seconds)                    │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                  │
│  T+0ms     ┌─────────────────┐                                                  │
│     ──────►│ Market Data     │ WebSocket tick → Aggregate to bar                │
│            │ Gateway         │                                                   │
│            └────────┬────────┘                                                  │
│                     │                                                            │
│  T+1ms              ▼                                                           │
│            ┌─────────────────┐                                                  │
│            │ Order Book      │ Update L2, calculate VWAP, OI                    │
│            │ Update          │                                                   │
│            └────────┬────────┘                                                  │
│                     │                                                            │
│  T+2ms              ▼                                                           │
│            ┌─────────────────┐                                                  │
│            │ Feature         │ Calculate 50+ features                           │
│            │ Extraction      │                                                   │
│            └────────┬────────┘                                                  │
│                     │                                                            │
│  T+3ms              ▼                                                           │
│            ┌─────────────────┐                                                  │
│            │ Prediction      │ Run ML models (regime, direction, vol)           │
│            │ Engine          │                                                   │
│            └────────┬────────┘                                                  │
│                     │                                                            │
│  T+4ms              ▼                                                           │
│            ┌─────────────────┐                                                  │
│            │ Strategy        │ Generate signals based on regime                 │
│            │ Engine          │                                                   │
│            └────────┬────────┘                                                  │
│                     │                                                            │
│                     ▼                                                           │
│            ┌─────────────────┐  NO SIGNAL                                       │
│            │ Signal?         │───────────────────────────────► Continue         │
│            └────────┬────────┘                                                  │
│                     │ YES                                                        │
│  T+5ms              ▼                                                           │
│            ┌─────────────────┐                                                  │
│            │ Position        │ Calculate optimal lot size                       │
│            │ Sizing          │                                                   │
│            └────────┬────────┘                                                  │
│                     │                                                            │
│  T+6ms              ▼                                                           │
│            ┌─────────────────┐                                                  │
│            │ Risk Engine     │ Pre-trade validation (ALL checks)                │
│            │ Validation      │                                                   │
│            └────────┬────────┘                                                  │
│                     │                                                            │
│                     ▼                                                           │
│            ┌─────────────────┐  REJECTED                                        │
│            │ Approved?       │───────────────────────────────► Log + Continue   │
│            └────────┬────────┘                                                  │
│                     │ YES                                                        │
│  T+7ms              ▼                                                           │
│            ┌─────────────────┐                                                  │
│            │ OMS             │ 1. Place hedge leg                               │
│            │ Order Placement │ 2. Wait for fill                                 │
│            │                 │ 3. Place primary leg                             │
│            └────────┬────────┘                                                  │
│                     │                                                            │
│  T+50-200ms         ▼                                                           │
│            ┌─────────────────┐                                                  │
│            │ Zerodha API     │ Order execution                                  │
│            │                 │                                                   │
│            └────────┬────────┘                                                  │
│                     │                                                            │
│                     ▼                                                           │
│            ┌─────────────────┐                                                  │
│            │ Fill Received   │ Update positions, log trade                      │
│            │                 │                                                   │
│            └────────┬────────┘                                                  │
│                     │                                                            │
│                     ▼                                                           │
│            ┌─────────────────┐                                                  │
│            │ Monitor Loop    │ Track P&L, check exit conditions                 │
│            │                 │                                                   │
│            └─────────────────┘                                                  │
│                                                                                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## 6. FAILOVER ARCHITECTURE

### 6.1 Recovery Time Objectives

| Component | RTO Target | RPO Target | Failover Method |
|-----------|------------|------------|-----------------|
| Redis | < 10 sec | ~0 | Sentinel auto-failover |
| PostgreSQL | < 30 sec | < 1 sec | Pgpool + streaming replication |
| TimescaleDB | < 30 sec | < 1 sec | Pgpool + streaming replication |
| Services | < 60 sec | N/A | Docker restart policy |
| API Gateway | < 10 sec | N/A | Health check + restart |

### 6.2 Failover Sequence

```
POSTGRESQL FAILOVER:
═══════════════════

1. PRIMARY FAILURE DETECTED
   │
   ▼
2. Pgpool marks primary as DOWN
   │
   ▼
3. Pgpool triggers failover script
   │
   ▼
4. Standby promoted to PRIMARY
   │  - pg_ctl promote
   │  - Update recovery.conf
   │
   ▼
5. Pgpool updates backend status
   │
   ▼
6. Client connections routed to new PRIMARY
   │
   ▼
7. Alert sent to operators
   │
   ▼
8. Old primary recovered as new STANDBY (manual)


REDIS FAILOVER:
═══════════════

1. Sentinel detects master unreachable (quorum vote)
   │
   ▼
2. Sentinel elects new master from replicas
   │
   ▼
3. Replica promoted (SLAVEOF NO ONE)
   │
   ▼
4. Other replicas reconfigured to new master
   │
   ▼
5. Clients notified via Pub/Sub
```

---

## 7. TRADING RULES SPECIFICATION

### 7.1 Time Rules

| Rule | Value |
|------|-------|
| Market Open | 09:15 AM IST |
| Trading Start | 09:25 AM IST (skip first 10 min) |
| New Entry Stop | 02:45 PM IST |
| Force Exit | 03:15 PM IST |
| Market Close | 03:30 PM IST |

### 7.2 Position Rules

| Rule | Value |
|------|-------|
| Max Open Positions | 1 |
| Max Trades Per Day | 3 |
| Max Risk Per Trade | 0.3% of capital |
| Max Daily Loss | 1.5% of capital |
| Max Margin Usage | 40% of capital |
| Pyramiding | ❌ NOT ALLOWED |
| Averaging Down | ❌ NOT ALLOWED |

### 7.3 Order Rules

| Rule | Value |
|------|-------|
| Order Type | LIMIT ONLY |
| Market Orders | ❌ NEVER |
| Spread Entry Sequence | Hedge leg FIRST |
| Partial Fill Threshold | 60% |
| Max Slippage | 10% of spread value |

### 7.4 Regime Classification

| Regime | Allowed Strategies | Description |
|--------|-------------------|-------------|
| LOW_VOL_RANGE | Debit Spread, Straddle | Low volatility, range-bound market |
| VOLATILITY_EXPANSION | Debit Spread | Volatility increasing, trending |
| POST_EVENT_COOLDOWN | IV Crush Spread | After large move, IV elevated |
| CHOPPY_NO_TRADE | ❌ NONE | Unpredictable, avoid trading |

### 7.5 Strategy Specifications

#### Strategy 1: Debit Spread
```
ENTRY CONDITIONS:
  ✓ Regime = LOW_VOL_RANGE or VOLATILITY_EXPANSION
  ✓ Price > VWAP (bullish) OR Price < VWAP (bearish)
  ✓ Order flow aligned with direction
  ✓ IV percentile < 70
  ✓ Time: 09:25 - 14:45

TRADE STRUCTURE:
  Bullish: Buy ATM CE + Sell OTM CE (50 pts)
  Bearish: Buy ATM PE + Sell OTM PE (50 pts)

EXIT CONDITIONS:
  • Target: 40% of max profit
  • Stop Loss: 50% of max loss
  • Time Stop: 20 minutes
  • Regime flip
```

#### Strategy 2: Controlled Straddle
```
ENTRY CONDITIONS:
  ✓ Regime = LOW_VOL_RANGE (about to break)
  ✓ ATR compression > 0.7
  ✓ IV rising
  ✓ OI building on both CE and PE
  ✓ VIX < 18

TRADE STRUCTURE:
  Buy ATM CE + Buy ATM PE (same expiry)

EXIT CONDITIONS:
  • Target: 30% profit
  • Stop Loss: 25% of entry cost
  • Time Stop: 10 minutes
  • EXIT FAST on direction confirmation
```

#### Strategy 3: IV Crush Spread
```
ENTRY CONDITIONS:
  ✓ Regime = POST_EVENT_COOLDOWN
  ✓ Large move completed (ATR > 1.5x normal)
  ✓ IV spike (> 80th percentile)
  ✓ Price stalling
  ✓ ML predicts IV decrease

TRADE STRUCTURE:
  Sell OTM Spread (NEVER naked)
  Direction opposite to prior move
  Width: 50 points

EXIT CONDITIONS:
  • Target: 50% of credit received
  • Stop Loss: 100% of credit
  • Time Stop: 30 minutes
```

### 7.6 Kill Switch Rules

| Trigger Condition | Action |
|-------------------|--------|
| Daily Loss > 1.5% of capital | Flatten all positions, disable trading for day |
| 3 Consecutive Losses | Pause 30 minutes, reduce size by 50% |
| API Latency > 500ms | No new trades, monitor existing |
| IV Change > 20% in 5 minutes | No new trades, review existing |
| Time = 15:15 | Force exit all positions |
| API Disconnection | No new trades, attempt reconnect |

### 7.7 Prohibited Actions

- ❌ Naked option selling
- ❌ Trading futures
- ❌ Expiry day naked trades
- ❌ Chasing price
- ❌ Revenge trading after loss
- ❌ Trading without regime confirmation
- ❌ Overriding risk limits
- ❌ Manual intervention in automated trades
- ❌ Averaging down losing positions
- ❌ Pyramiding into positions

---

## 8. SECURITY ARCHITECTURE

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                              SECURITY LAYERS                                              │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                           │
│  Layer 1: Network Security                                                               │
│  ═════════════════════════                                                               │
│  • Docker network isolation (internal services not exposed)                              │
│  • API Gateway is single entry point                                                     │
│  • TLS 1.3 for all external connections                                                  │
│                                                                                           │
│  Layer 2: Authentication                                                                 │
│  ═══════════════════════                                                                 │
│  • JWT tokens for API access                                                             │
│  • Service-to-service mTLS                                                               │
│  • API keys stored in environment variables                                              │
│                                                                                           │
│  Layer 3: Authorization                                                                  │
│  ════════════════════════                                                                │
│  • Role-based access control (RBAC)                                                      │
│  • Service-specific permissions                                                          │
│                                                                                           │
│  Layer 4: Data Protection                                                                │
│  ═════════════════════════                                                               │
│  • Encryption at rest (database)                                                         │
│  • Encryption in transit (TLS)                                                           │
│  • Sensitive config in environment variables                                             │
│                                                                                           │
│  Layer 5: Audit & Compliance                                                             │
│  ═══════════════════════════                                                             │
│  • All API calls logged                                                                  │
│  • Trade audit trail                                                                     │
│  • Immutable logs                                                                        │
│                                                                                           │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 9. TECHNOLOGY STACK

| Component | Technology | Reason |
|-----------|------------|--------|
| Core Services | C++20 | Low latency, deterministic |
| Build System | CMake + Conan | Cross-platform, dependency management |
| WebSocket | Boost.Beast | High-performance async |
| HTTP Server | Drogon / cpp-httplib | Fast C++ HTTP |
| JSON | nlohmann/json | Easy to use |
| Concurrency | Lock-free SPSC queues | No contention |
| ML Inference | ONNX Runtime | Fast C++ inference |
| ML Training | Python + XGBoost/LightGBM | Easy experimentation |
| Cache | Redis Sentinel | HA, sub-ms latency |
| Time-Series DB | TimescaleDB | Optimized for market data |
| Relational DB | PostgreSQL + Pgpool | Reliable, HA |
| Message Queue | Redis Streams | Event-driven |
| API Gateway | Traefik | Easy Docker integration |
| Service Discovery | Consul | Health checks |
| Metrics | Prometheus | Industry standard |
| Dashboards | Grafana | Visualization |
| Tracing | Jaeger | Distributed tracing |
| Logging | ELK Stack | Log aggregation |
| Alerting | AlertManager + Telegram | Mobile notifications |
| Containerization | Docker + Compose | Reproducible |

---

## 10. PERFORMANCE TARGETS

| Metric | Target |
|--------|--------|
| End-to-end latency (signal to order) | < 10ms |
| Feature calculation | < 2ms |
| ML inference | < 1ms |
| Database write | < 5ms |
| Database failover | < 30 seconds |
| Redis failover | < 10 seconds |
| System uptime | 99.9% |
| Order fill rate | > 95% |
| Win rate | 55-65% |
| Monthly return | 3-5% |
| Max drawdown | < 5% |
| Sharpe ratio | > 1.5 |

---

## 11. PROJECT STRUCTURE

```
MFT/
├── CMakeLists.txt
├── conanfile.txt
├── docker-compose.yml
├── README.md
├── system_design.md
├── plan_of_action.md
│
├── config/
│   ├── trading_config.yaml
│   ├── risk_config.yaml
│   ├── strategy_config.yaml
│   └── credentials.yaml.example
│
├── docker/
│   ├── Dockerfile.cpp-base
│   ├── Dockerfile.python-base
│   ├── postgres/
│   ├── redis/
│   ├── timescaledb/
│   └── monitoring/
│
├── src/
│   ├── core/
│   ├── market_data/
│   ├── orderbook/
│   ├── features/
│   ├── prediction/
│   ├── strategy/
│   ├── risk/
│   ├── oms/
│   ├── position/
│   ├── broker/
│   ├── external/
│   ├── database/
│   ├── monitoring/
│   └── utils/
│
├── ml/
│   ├── train_regime_classifier.py
│   ├── train_direction_model.py
│   └── export_onnx.py
│
├── models/
│   └── *.onnx
│
├── scripts/
│   ├── start.sh
│   ├── stop.sh
│   └── backtest.py
│
├── tests/
│   ├── unit/
│   └── integration/
│
└── deployment/
    ├── kubernetes/
    └── monitoring/
```

---

## 12. APPENDIX

### 12.1 Database Schema

#### PostgreSQL Tables
- `trades` - All executed trades
- `orders` - Order lifecycle
- `positions` - EOD positions
- `daily_pnl` - Daily P&L summary
- `strategy_signals` - Generated signals
- `risk_events` - Kill switch triggers
- `audit_log` - System events

#### TimescaleDB Hypertables
- `ohlcv_30sec` - 30-second OHLCV bars
- `ohlcv_1min` - 1-minute OHLCV bars
- `options_chain` - Options chain snapshots
- `iv_history` - IV historical data
- `greeks_history` - Greeks historical data
- `features` - Feature vectors

#### Redis Keys
- `positions:*` - Current positions
- `orders:active:*` - Active orders
- `features:current` - Latest feature vector
- `regime:current` - Current regime
- `risk:metrics` - Real-time risk metrics
- `session:*` - Session data

### 12.2 External APIs

- **Zerodha Kite Connect** - Trading API
- **Zerodha Kite Ticker** - WebSocket market data
- **NSE Website** - Option chain, FII/DII data
- **India VIX** - Volatility index

---

## 13. TESTING & SIMULATION ARCHITECTURE

### 13.1 Testing Overview

```
┌─────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                    TESTING & SIMULATION ARCHITECTURE                                             │
├─────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                                                  │
│  ┌─────────────────────────────────────────────────────────────────────────────────────────────────────────────┐│
│  │                                    DATA SOURCES FOR TESTING                                                  ││
│  │                                                                                                              ││
│  │  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐                    ││
│  │  │  HISTORICAL      │  │  MARKET DATA     │  │   SYNTHETIC      │  │   LIVE MARKET    │                    ││
│  │  │  DATA REPLAY     │  │  SIMULATOR       │  │   DATA GEN       │  │   (Paper Mode)   │                    ││
│  │  │                  │  │                  │  │                  │  │                  │                    ││
│  │  │  • TimescaleDB   │  │  • Random Walk   │  │  • Edge Cases    │  │  • Real Feed     │                    ││
│  │  │  • CSV Files     │  │  • GBM Model     │  │  • Stress Test   │  │  • Virtual Exec  │                    ││
│  │  │  • Parquet       │  │  • Replay + Jitter│ │  • Corner Cases  │  │  • Shadow Mode   │                    ││
│  │  └────────┬─────────┘  └────────┬─────────┘  └────────┬─────────┘  └────────┬─────────┘                    ││
│  │           │                     │                     │                     │                              ││
│  │           └─────────────────────┴─────────────────────┴─────────────────────┘                              ││
│  │                                              │                                                              ││
│  │                                              ▼                                                              ││
│  │                               ┌──────────────────────────────┐                                             ││
│  │                               │    DATA INGESTION ADAPTER    │                                             ││
│  │                               │                              │                                             ││
│  │                               │  • Same interface as live    │                                             ││
│  │                               │  • Configurable source       │                                             ││
│  │                               │  • Speed control             │                                             ││
│  │                               └──────────────┬───────────────┘                                             ││
│  │                                              │                                                              ││
│  └──────────────────────────────────────────────┼──────────────────────────────────────────────────────────────┘│
│                                                 │                                                               │
│                                                 ▼                                                               │
│  ┌─────────────────────────────────────────────────────────────────────────────────────────────────────────────┐│
│  │                                      MFT TRADING SYSTEM                                                      ││
│  │                              (Same code, different data source)                                              ││
│  └─────────────────────────────────────────────────────────────────────────────────────────────────────────────┘│
│                                                 │                                                               │
│                                                 ▼                                                               │
│  ┌─────────────────────────────────────────────────────────────────────────────────────────────────────────────┐│
│  │                                    ORDER EXECUTION MODES                                                     ││
│  │                                                                                                              ││
│  │  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐                    ││
│  │  │   BACKTEST       │  │   PAPER TRADE    │  │   SHADOW MODE    │  │   LIVE TRADE     │                    ││
│  │  │   EXECUTOR       │  │   EXECUTOR       │  │   EXECUTOR       │  │   EXECUTOR       │                    ││
│  │  │                  │  │                  │  │                  │  │                  │                    ││
│  │  │  • Instant fill  │  │  • Simulated     │  │  • Real signals  │  │  • Real orders   │                    ││
│  │  │  • Historical    │  │  • Realistic     │  │  • No execution  │  │  • Zerodha API   │                    ││
│  │  │  • Fast forward  │  │  • Live timing   │  │  • Log only      │  │  • Real money    │                    ││
│  │  └──────────────────┘  └──────────────────┘  └──────────────────┘  └──────────────────┘                    ││
│  │                                                                                                              ││
│  └─────────────────────────────────────────────────────────────────────────────────────────────────────────────┘│
│                                                                                                                  │
└─────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 13.2 Data Ingestion for Testing (When Markets Are Off)

#### Option 1: Historical Data Replay

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                           HISTORICAL DATA REPLAY SYSTEM                                   │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                           │
│  Data Sources:                                                                           │
│  ═════════════                                                                           │
│                                                                                           │
│  1. TimescaleDB (Previously Collected)                                                   │
│     • ohlcv_30sec - 30-second bars                                                       │
│     • options_chain - Full chain snapshots                                               │
│     • iv_history - IV data                                                               │
│                                                                                           │
│  2. CSV/Parquet Files                                                                    │
│     • Downloaded from NSE historical data                                                │
│     • Third-party data providers                                                         │
│                                                                                           │
│  3. External Data Providers                                                              │
│     • Quandl (now Nasdaq Data Link)                                                      │
│     • Yahoo Finance (free, limited)                                                      │
│     • NSE India website (bhavcopy)                                                       │
│                                                                                           │
│  ┌─────────────────────────────────────────────────────────────────────────────────────┐│
│  │                         DATA REPLAY SERVICE                                          ││
│  │                                                                                       ││
│  │  class DataReplayService:                                                            ││
│  │      def __init__(self, config):                                                     ││
│  │          self.source = config.data_source  # "timescale" | "csv" | "parquet"        ││
│  │          self.speed = config.replay_speed  # 1x, 10x, 100x, max                     ││
│  │          self.start_date = config.start_date                                        ││
│  │          self.end_date = config.end_date                                            ││
│  │                                                                                       ││
│  │      def start_replay(self):                                                         ││
│  │          # Publishes to same Redis Streams as live data                             ││
│  │          # Services consume without knowing it's replay                              ││
│  │                                                                                       ││
│  │      def set_speed(self, multiplier):                                               ││
│  │          # Control replay speed                                                      ││
│  │          # 1x = real-time, 100x = 100 days in ~14 minutes                          ││
│  │                                                                                       ││
│  │      def pause(self): ...                                                            ││
│  │      def resume(self): ...                                                           ││
│  │      def seek(self, timestamp): ...                                                  ││
│  │                                                                                       ││
│  └─────────────────────────────────────────────────────────────────────────────────────┘│
│                                                                                           │
│  Replay Modes:                                                                           │
│  ═════════════                                                                           │
│                                                                                           │
│  • SEQUENTIAL: Play data in order (default)                                             │
│  • RANDOM_DAY: Pick random trading days                                                 │
│  • SPECIFIC_EVENT: Replay specific events (expiry, budget, etc.)                       │
│  • STRESS_TEST: Replay high volatility periods                                          │
│                                                                                           │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

#### Option 2: Market Data Simulator

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                           MARKET DATA SIMULATOR                                           │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                           │
│  Purpose: Generate realistic synthetic market data when no historical data available     │
│                                                                                           │
│  ┌─────────────────────────────────────────────────────────────────────────────────────┐│
│  │                         PRICE SIMULATION MODELS                                      ││
│  ├─────────────────────────────────────────────────────────────────────────────────────┤│
│  │                                                                                       ││
│  │  1. Geometric Brownian Motion (GBM)                                                  ││
│  │     ─────────────────────────────────                                                ││
│  │     dS = μ·S·dt + σ·S·dW                                                            ││
│  │                                                                                       ││
│  │     Where:                                                                            ││
│  │     • S = Stock price                                                                ││
│  │     • μ = Drift (expected return)                                                    ││
│  │     • σ = Volatility                                                                 ││
│  │     • dW = Wiener process increment                                                  ││
│  │                                                                                       ││
│  │  2. Jump Diffusion Model                                                             ││
│  │     ────────────────────────                                                         ││
│  │     For simulating sudden market moves (news, events)                                ││
│  │                                                                                       ││
│  │  3. Mean Reversion Model                                                             ││
│  │     ────────────────────────                                                         ││
│  │     For range-bound market simulation                                                ││
│  │                                                                                       ││
│  └─────────────────────────────────────────────────────────────────────────────────────┘│
│                                                                                           │
│  ┌─────────────────────────────────────────────────────────────────────────────────────┐│
│  │                         OPTIONS PRICING SIMULATION                                   ││
│  ├─────────────────────────────────────────────────────────────────────────────────────┤│
│  │                                                                                       ││
│  │  Given simulated spot price, generate option prices using:                           ││
│  │                                                                                       ││
│  │  1. Black-Scholes for option prices                                                  ││
│  │  2. Add bid-ask spread (random, realistic)                                           ││
│  │  3. Simulate OI changes                                                              ││
│  │  4. Add realistic volume patterns                                                    ││
│  │                                                                                       ││
│  │  class OptionsChainSimulator:                                                        ││
│  │      def generate_chain(self, spot, expiry, iv_surface):                            ││
│  │          strikes = self.get_strikes(spot)  # ATM ± 10 strikes                       ││
│  │          for strike in strikes:                                                      ││
│  │              ce_price = black_scholes(spot, strike, expiry, iv, 'call')             ││
│  │              pe_price = black_scholes(spot, strike, expiry, iv, 'put')              ││
│  │              # Add spread, volume, OI                                                ││
│  │          return chain                                                                ││
│  │                                                                                       ││
│  └─────────────────────────────────────────────────────────────────────────────────────┘│
│                                                                                           │
│  Simulation Scenarios:                                                                   │
│  ════════════════════                                                                    │
│                                                                                           │
│  • TRENDING_UP: Bullish market                                                          │
│  • TRENDING_DOWN: Bearish market                                                        │
│  • RANGE_BOUND: Sideways market                                                         │
│  • HIGH_VOLATILITY: VIX spike scenario                                                  │
│  • LOW_VOLATILITY: Compressed range                                                     │
│  • EXPIRY_DAY: Theta decay simulation                                                   │
│  • GAP_UP/GAP_DOWN: Opening gaps                                                        │
│  • FLASH_CRASH: Sudden drop scenario                                                    │
│                                                                                           │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

#### Option 3: Synthetic Data Generator

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                           SYNTHETIC DATA GENERATOR                                        │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                           │
│  Purpose: Generate edge cases and stress test scenarios                                  │
│                                                                                           │
│  Test Scenarios:                                                                         │
│  ═══════════════                                                                         │
│                                                                                           │
│  1. LIQUIDITY CRUNCH                                                                     │
│     • Wide bid-ask spreads (5%+)                                                         │
│     • Low volume                                                                          │
│     • Test: System should reject trades                                                  │
│                                                                                           │
│  2. IV SPIKE                                                                             │
│     • IV jumps 30% in 5 minutes                                                          │
│     • Test: Kill switch activation                                                       │
│                                                                                           │
│  3. RAPID PRICE MOVEMENT                                                                 │
│     • 2% move in 1 minute                                                                │
│     • Test: Stop loss execution                                                          │
│                                                                                           │
│  4. API LATENCY                                                                          │
│     • Simulate 500ms+ delays                                                             │
│     • Test: System pauses trading                                                        │
│                                                                                           │
│  5. PARTIAL FILLS                                                                        │
│     • Orders partially filled                                                            │
│     • Test: Spread leg handling                                                          │
│                                                                                           │
│  6. MARKET OPEN CHAOS                                                                    │
│     • First 5 minutes volatility                                                         │
│     • Test: No-trade zone respected                                                      │
│                                                                                           │
│  7. END OF DAY RUSH                                                                      │
│     • Last 15 minutes                                                                    │
│     • Test: Force exit at 15:15                                                          │
│                                                                                           │
│  8. CONSECUTIVE LOSSES                                                                   │
│     • 3 losses in a row                                                                  │
│     • Test: Position sizing reduction                                                    │
│                                                                                           │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

### 13.3 Paper Trading Architecture

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                           PAPER TRADING SYSTEM                                            │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                           │
│                              ┌───────────────────────┐                                   │
│                              │   LIVE MARKET DATA    │                                   │
│                              │   (Zerodha Ticker)    │                                   │
│                              └───────────┬───────────┘                                   │
│                                          │                                               │
│                                          ▼                                               │
│  ┌─────────────────────────────────────────────────────────────────────────────────────┐│
│  │                              MFT TRADING SYSTEM                                      ││
│  │                         (Same code as production)                                    ││
│  │                                                                                       ││
│  │  Market Data → Order Book → Features → Prediction → Strategy → Risk → OMS           ││
│  │                                                                                       ││
│  └─────────────────────────────────────────────────────────────────────────────────────┘│
│                                          │                                               │
│                                          │ Order Request                                 │
│                                          ▼                                               │
│                              ┌───────────────────────┐                                   │
│                              │   MODE SWITCH         │                                   │
│                              │                       │                                   │
│                              │   if PAPER_TRADE:     │                                   │
│                              │     → Paper Executor  │                                   │
│                              │   else:               │                                   │
│                              │     → Live Executor   │                                   │
│                              └───────────┬───────────┘                                   │
│                                          │                                               │
│                    ┌─────────────────────┴─────────────────────┐                        │
│                    │                                           │                        │
│                    ▼                                           ▼                        │
│  ┌─────────────────────────────────┐       ┌─────────────────────────────────┐         │
│  │   PAPER TRADE EXECUTOR          │       │   LIVE EXECUTOR (Disabled)      │         │
│  │                                 │       │                                 │         │
│  │  ┌───────────────────────────┐ │       │  ┌───────────────────────────┐ │         │
│  │  │  SIMULATED ORDER BOOK     │ │       │  │     ZERODHA API           │ │         │
│  │  │                           │ │       │  │                           │ │         │
│  │  │  • Uses real market data  │ │       │  │     (Not called in        │ │         │
│  │  │  • Simulates fills        │ │       │  │      paper mode)          │ │         │
│  │  │  • Adds realistic slip    │ │       │  │                           │ │         │
│  │  └───────────────────────────┘ │       │  └───────────────────────────┘ │         │
│  │                                 │       │                                 │         │
│  │  Fill Simulation Logic:         │       │                                 │         │
│  │  ─────────────────────         │       │                                 │         │
│  │  • LIMIT order at bid/ask      │       │                                 │         │
│  │    → Fill after 1-3 seconds    │       │                                 │         │
│  │  • Price moved away            │       │                                 │         │
│  │    → Partial or no fill        │       │                                 │         │
│  │  • Add slippage (0.1-0.5%)     │       │                                 │         │
│  │  • Realistic latency           │       │                                 │         │
│  │                                 │       │                                 │         │
│  └─────────────────────────────────┘       └─────────────────────────────────┘         │
│                    │                                                                    │
│                    ▼                                                                    │
│  ┌─────────────────────────────────────────────────────────────────────────────────────┐│
│  │                         VIRTUAL PORTFOLIO TRACKER                                    ││
│  │                                                                                       ││
│  │  class VirtualPortfolio:                                                             ││
│  │      capital = 100000          # Starting capital                                    ││
│  │      positions = []            # Virtual positions                                   ││
│  │      trades = []               # Trade history                                       ││
│  │      realized_pnl = 0                                                                ││
│  │      unrealized_pnl = 0                                                              ││
│  │                                                                                       ││
│  │      def execute_virtual_trade(self, order, fill_price, slippage):                  ││
│  │          # Update positions, calculate P&L                                           ││
│  │          # Same logic as real trading                                                ││
│  │                                                                                       ││
│  │      def mark_to_market(self, current_prices):                                      ││
│  │          # Update unrealized P&L using live prices                                   ││
│  │                                                                                       ││
│  └─────────────────────────────────────────────────────────────────────────────────────┘│
│                                          │                                               │
│                                          ▼                                               │
│  ┌─────────────────────────────────────────────────────────────────────────────────────┐│
│  │                         PAPER TRADING DASHBOARD                                      ││
│  │                                                                                       ││
│  │  Real-time Display:                                                                  ││
│  │  • Virtual P&L curve                                                                 ││
│  │  • Open positions (virtual)                                                          ││
│  │  • Trade log                                                                         ││
│  │  • Win/Loss statistics                                                               ││
│  │  • Slippage analysis                                                                 ││
│  │  • Strategy performance                                                              ││
│  │                                                                                       ││
│  │  Comparison:                                                                         ││
│  │  • Expected vs Actual fills                                                          ││
│  │  • Simulated slippage vs estimates                                                   ││
│  │                                                                                       ││
│  └─────────────────────────────────────────────────────────────────────────────────────┘│
│                                                                                           │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

### 13.4 Testing Levels

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                           TESTING PYRAMID                                                 │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                           │
│                                    ┌─────────┐                                           │
│                                   /  LIVE     \                                          │
│                                  /   TRADING   \                                         │
│                                 /   (Gradual)   \                                        │
│                                /─────────────────\                                       │
│                               /                   \                                      │
│                              /    PAPER TRADING    \                                     │
│                             /    (2+ weeks live     \                                    │
│                            /      market data)       \                                   │
│                           /───────────────────────────\                                  │
│                          /                             \                                 │
│                         /      INTEGRATION TESTS        \                                │
│                        /      (End-to-end flows)         \                               │
│                       /───────────────────────────────────\                              │
│                      /                                     \                             │
│                     /         BACKTESTING                   \                            │
│                    /         (Historical data)               \                           │
│                   /───────────────────────────────────────────\                          │
│                  /                                             \                         │
│                 /            SIMULATION TESTS                   \                        │
│                /            (Synthetic scenarios)                \                       │
│               /───────────────────────────────────────────────────\                      │
│              /                                                     \                     │
│             /                  UNIT TESTS                           \                    │
│            /                  (Component level)                      \                   │
│           /───────────────────────────────────────────────────────────\                  │
│                                                                                           │
│  Coverage Requirements:                                                                  │
│  ═════════════════════                                                                   │
│                                                                                           │
│  Level              │ Required Before │ Pass Criteria                                   │
│  ──────────────────────────────────────────────────────────────                         │
│  Unit Tests         │ Any commit      │ 80%+ coverage, all pass                         │
│  Simulation Tests   │ Integration     │ All scenarios handled                           │
│  Backtesting        │ Paper trading   │ Positive expectancy                             │
│  Integration Tests  │ Paper trading   │ All flows working                               │
│  Paper Trading      │ Live trading    │ 2 weeks profitable/stable                       │
│  Live Trading       │ Full deployment │ Gradual capital increase                        │
│                                                                                           │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

### 13.5 Test Configuration

```yaml
# config/testing_config.yaml

testing:
  # Data source for testing
  data_source: "replay"  # "replay" | "simulator" | "live"
  
  # Replay settings (when data_source = "replay")
  replay:
    source: "timescaledb"  # "timescaledb" | "csv" | "parquet"
    start_date: "2025-01-01"
    end_date: "2025-12-31"
    speed: 100  # 1x = real-time, 100x = 100 days in ~14 mins
    include_options_chain: true
    
  # Simulator settings (when data_source = "simulator")
  simulator:
    model: "gbm"  # "gbm" | "jump_diffusion" | "mean_reversion"
    initial_price: 24000  # NIFTY starting price
    volatility: 0.15  # 15% annual volatility
    drift: 0.10  # 10% annual drift
    scenario: "normal"  # "normal" | "trending" | "volatile" | "crash"
    
  # Paper trading settings
  paper_trading:
    enabled: true
    initial_capital: 100000
    slippage_model: "realistic"  # "zero" | "fixed" | "realistic"
    slippage_bps: 10  # 0.1% slippage
    fill_probability: 0.95  # 95% of orders fill
    fill_delay_ms: 500  # Simulated fill delay
    
  # Execution mode
  execution_mode: "paper"  # "backtest" | "paper" | "shadow" | "live"
```

### 13.6 Data Collection Pipeline

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                     DATA COLLECTION FOR TESTING                                           │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                           │
│  ┌─────────────────────────────────────────────────────────────────────────────────────┐│
│  │                    LIVE DATA COLLECTION (During Market Hours)                        ││
│  │                                                                                       ││
│  │  Run this job during market hours to collect data for later replay:                  ││
│  │                                                                                       ││
│  │  1. Subscribe to Zerodha Kite Ticker                                                ││
│  │     • NIFTY, BANKNIFTY spot                                                          ││
│  │     • All ATM ± 5 strikes (weekly expiry)                                           ││
│  │     • India VIX                                                                      ││
│  │                                                                                       ││
│  │  2. Store in TimescaleDB                                                             ││
│  │     • Raw ticks (optional, high storage)                                             ││
│  │     • 30-second aggregated bars (recommended)                                        ││
│  │     • Options chain snapshots (every 30 sec)                                         ││
│  │                                                                                       ││
│  │  3. Storage Estimates (per day)                                                      ││
│  │     • 30-sec bars: ~5 MB                                                             ││
│  │     • Options chain: ~50 MB                                                          ││
│  │     • Features: ~10 MB                                                               ││
│  │     • Total: ~65 MB/day, ~1.3 GB/month                                              ││
│  │                                                                                       ││
│  └─────────────────────────────────────────────────────────────────────────────────────┘│
│                                                                                           │
│  ┌─────────────────────────────────────────────────────────────────────────────────────┐│
│  │                    HISTORICAL DATA SOURCES                                           ││
│  │                                                                                       ││
│  │  Free Sources:                                                                       ││
│  │  ─────────────                                                                       ││
│  │  • NSE India Bhavcopy (EOD data, free)                                              ││
│  │  • Yahoo Finance (NIFTY, limited history)                                           ││
│  │                                                                                       ││
│  │  Paid Sources:                                                                       ││
│  │  ────────────                                                                        ││
│  │  • Global Data Feeds (Indian market data)                                           ││
│  │  • TickerTape / TrueData                                                            ││
│  │  • Zerodha Historical API (limited)                                                 ││
│  │                                                                                       ││
│  │  Data Format:                                                                        ││
│  │  ────────────                                                                        ││
│  │  CSV columns: timestamp, open, high, low, close, volume, oi                         ││
│  │  Options: strike, type, expiry, bid, ask, last, iv, greeks                          ││
│  │                                                                                       ││
│  └─────────────────────────────────────────────────────────────────────────────────────┘│
│                                                                                           │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

### 13.7 Test Execution Commands

```bash
# Run unit tests
docker-compose -f docker-compose.test.yml run unit-tests

# Run with historical data replay (fast - 100x speed)
docker-compose up -d
docker-compose exec backtest-service python replay.py \
  --source timescaledb \
  --start 2025-06-01 \
  --end 2025-06-30 \
  --speed 100

# Run with market simulator
docker-compose exec backtest-service python simulate.py \
  --scenario volatile \
  --duration 30  # 30 trading days

# Run paper trading (live market data, simulated execution)
# Set EXECUTION_MODE=paper in .env
docker-compose up -d
# System will trade with live data but not place real orders

# Run shadow mode (live data, generate signals, no execution)
# Set EXECUTION_MODE=shadow in .env
docker-compose up -d
# System runs normally, logs what trades WOULD happen

# Run full backtest
docker-compose exec backtest-service python backtest.py \
  --strategy all \
  --start 2025-01-01 \
  --end 2025-12-31 \
  --capital 100000 \
  --output reports/backtest_2025.html
```

---

## 14. SHADOW MODE (Pre-Live Validation)

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                           SHADOW MODE ARCHITECTURE                                        │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                           │
│  Purpose: Run system with LIVE data but WITHOUT executing any orders                     │
│  Use Case: Final validation before going live                                            │
│                                                                                           │
│                              ┌───────────────────────┐                                   │
│                              │   LIVE MARKET DATA    │                                   │
│                              └───────────┬───────────┘                                   │
│                                          │                                               │
│                                          ▼                                               │
│                    ┌─────────────────────────────────────────┐                          │
│                    │         MFT TRADING SYSTEM              │                          │
│                    │     (Full pipeline running)             │                          │
│                    └─────────────────────┬───────────────────┘                          │
│                                          │                                               │
│                                          │ Trade Signal                                  │
│                                          ▼                                               │
│                    ┌─────────────────────────────────────────┐                          │
│                    │         SHADOW EXECUTOR                 │                          │
│                    │                                         │                          │
│                    │  • Receives all trade signals           │                          │
│                    │  • DOES NOT execute                     │                          │
│                    │  • Logs what WOULD happen               │                          │
│                    │  • Records hypothetical P&L             │                          │
│                    │  • Tracks slippage estimates            │                          │
│                    │                                         │                          │
│                    └─────────────────────┬───────────────────┘                          │
│                                          │                                               │
│                                          ▼                                               │
│                    ┌─────────────────────────────────────────┐                          │
│                    │         SHADOW REPORT                   │                          │
│                    │                                         │                          │
│                    │  "If this was live trading:"            │                          │
│                    │  • 5 trades would have been placed     │                          │
│                    │  • Est. P&L: +₹2,340                   │                          │
│                    │  • Win rate: 60%                        │                          │
│                    │  • Avg slippage: 0.08%                  │                          │
│                    │                                         │                          │
│                    └─────────────────────────────────────────┘                          │
│                                                                                           │
│  Shadow Mode Checklist (run for 3-5 days):                                              │
│  ═══════════════════════════════════════════                                            │
│  ☐ System generates signals correctly                                                   │
│  ☐ Risk engine approves/rejects appropriately                                           │
│  ☐ Kill switches would trigger correctly                                                │
│  ☐ No unexpected errors in logs                                                         │
│  ☐ Hypothetical P&L matches expectations                                                │
│  ☐ All alerts fire correctly                                                            │
│                                                                                           │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

