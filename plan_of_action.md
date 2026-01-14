# MFT Trading System - Implementation Plan of Action

## Project Overview

| Item | Value |
|------|-------|
| **Project Name** | Medium-Frequency Trading System for Indian Index Options |
| **Target Exchange** | NSE (National Stock Exchange of India) |
| **Broker** | Zerodha (Kite Connect API) |
| **Capital** | ₹1,00,000 - ₹2,00,000 |
| **Architecture** | Microservices with Docker containers |
| **Primary Language** | C++20 |
| **ML Framework** | Python + ONNX Runtime |

---

## 📅 ESTIMATED TIME TO COMPLETION WITH CURSOR

### Summary

| Development Phase | Duration | With Cursor Assistance |
|-------------------|----------|------------------------|
| Phase 1-2: Foundation & DB | 5-6 days | 3-4 days |
| Phase 3-4: Data & Features | 8-10 days | 5-6 days |
| Phase 5-6: Strategy & OMS | 8-10 days | 5-6 days |
| Phase 7-8: Monitoring & Backtest | 5-6 days | 3-4 days |
| Phase 9: Integration Testing | 4-5 days | 3-4 days |
| Phase 10: Paper Trading | 14-21 days | 14-21 days (cannot accelerate) |
| Phase 11: Go Live | 7-14 days | 7-14 days (gradual deployment) |

### **Total Estimated Time**

| Scenario | Duration |
|----------|----------|
| **Development Only (Phases 1-9)** | **25-35 days (~1-1.5 months)** |
| **Including Paper Trading (Phases 1-10)** | **40-55 days (~1.5-2 months)** |
| **Full Production Ready (All Phases)** | **50-70 days (~2-2.5 months)** |

### Assumptions for ETA
- Full-time development (6-8 hours/day)
- Single developer with Cursor AI assistance
- Prior C++ and Python knowledge
- Zerodha API access already available
- No major blockers or scope changes

---

## Phase-wise Implementation Plan

### PHASE 1: PROJECT FOUNDATION (Days 1-2)

#### 1.1 Repository Setup
- [ ] Initialize Git repository
- [ ] Create project directory structure
- [ ] Setup .gitignore for C++/Python/Docker
- [ ] Configure CMakeLists.txt (root)
- [ ] Create conanfile.txt with dependencies

#### 1.2 Development Environment
- [ ] Install Docker Desktop (Windows)
- [ ] Install CMake 3.20+
- [ ] Install Conan package manager
- [ ] Install Python 3.11+ with venv
- [ ] Install Visual Studio Build Tools / MSVC
- [ ] Setup VS Code / CLion extensions

#### 1.3 Configuration Framework
- [ ] Create config/ directory
- [ ] Define trading_config.yaml schema
- [ ] Define risk_config.yaml schema
- [ ] Define strategy_config.yaml schema
- [ ] Create credentials.yaml.example
- [ ] Implement ConfigManager (C++)

#### 1.4 Docker Base Setup
- [ ] Create docker/Dockerfile.cpp-base
- [ ] Create docker/Dockerfile.python-base
- [ ] Create initial docker-compose.yml
- [ ] Setup Docker networks (mft_external, mft_internal)
- [ ] Configure Docker volumes

**Deliverables:**
- ✅ Working development environment
- ✅ Project skeleton with all directories
- ✅ Base Docker images building
- ✅ Configuration management working

**Estimated Time:** 2 days

---

### PHASE 2: DATABASE CLUSTERS (Days 3-5)

#### 2.1 PostgreSQL Cluster
- [ ] Create docker/postgres/ directory
- [ ] Setup postgres-primary container
- [ ] Setup postgres-standby container
- [ ] Configure streaming replication (postgresql.conf, pg_hba.conf)
- [ ] Setup Pgpool-II container
- [ ] Configure auto-failover scripts
- [ ] Test failover scenarios
- [ ] Create database schema (all tables)
- [ ] Create migration scripts

#### 2.2 Redis Cluster
- [ ] Create docker/redis/ directory
- [ ] Setup redis-master container
- [ ] Setup redis-replica container
- [ ] Configure Redis Sentinel (3 instances)
- [ ] Test automatic failover
- [ ] Configure persistence (RDB + AOF)
- [ ] Test data persistence

#### 2.3 TimescaleDB Cluster
- [ ] Create docker/timescaledb/ directory
- [ ] Setup timescale-primary container
- [ ] Setup timescale-standby container
- [ ] Configure streaming replication
- [ ] Setup Pgpool-II for TimescaleDB
- [ ] Create hypertables with proper partitioning
- [ ] Configure retention policies (6 months)
- [ ] Setup compression policies

#### 2.4 Database Connectivity Layer
- [ ] Create src/database/ directory
- [ ] Implement DatabaseManager base class
- [ ] Implement PostgresClient with connection pooling
- [ ] Implement RedisClient with Sentinel support
- [ ] Implement TimescaleClient
- [ ] Add automatic reconnection logic
- [ ] Create health check functions
- [ ] Write unit tests

**Deliverables:**
- ✅ All database clusters running with replication
- ✅ Automatic failover tested and working
- ✅ Database schemas created
- ✅ Connection layer implemented and tested

**Estimated Time:** 3 days

---

### PHASE 3: CORE SERVICES - DATA LAYER (Days 6-10)

#### 3.1 Market Data Gateway Service
- [ ] Create src/market_data/ directory
- [ ] Implement WebSocket client for Zerodha Kite Ticker
- [ ] Handle binary message parsing (Zerodha format)
- [ ] Create tick-to-bar aggregator (30-second bars)
- [ ] Implement Redis Streams publisher
- [ ] Create REST API endpoints (health, status, subscribe)
- [ ] Add connection management (reconnect, heartbeat)
- [ ] Implement rate limiting
- [ ] Write unit tests
- [ ] Create Dockerfile
- [ ] Add to docker-compose.yml

#### 3.2 Order Book Service
- [ ] Create src/orderbook/ directory
- [ ] Design cache-aligned order book data structure
- [ ] Implement price level aggregation
- [ ] Create VWAP calculator (rolling)
- [ ] Implement OI tracking with change detection
- [ ] Create bid-ask spread calculator
- [ ] Implement order flow imbalance metric
- [ ] Subscribe to market data events
- [ ] Create REST API endpoints
- [ ] Write unit tests
- [ ] Create Dockerfile
- [ ] Add to docker-compose.yml

#### 3.3 External Data Client Service
- [ ] Create src/external/ directory (Python service)
- [ ] Implement NSE website scraper
- [ ] Create FII/DII data fetcher
- [ ] Implement economic calendar parser
- [ ] Add data caching layer (Redis)
- [ ] Create scheduled refresh jobs
- [ ] Create REST API endpoints
- [ ] Write unit tests
- [ ] Create Dockerfile
- [ ] Add to docker-compose.yml

**Deliverables:**
- ✅ Market data flowing from Zerodha
- ✅ Order books updating in real-time
- ✅ External data available via API
- ✅ All services containerized

**Estimated Time:** 5 days

---

### PHASE 4: FEATURE & PREDICTION ENGINES (Days 11-16)

#### 4.1 Feature Engine Service
- [ ] Create src/features/ directory
- [ ] Implement Black-Scholes IV calculator
- [ ] Create Greeks calculator (Delta, Gamma, Theta, Vega)
- [ ] Implement ATR calculator (14-period)
- [ ] Create VWAP deviation feature
- [ ] Implement IV percentile (20-day rolling)
- [ ] Create IV rank calculator
- [ ] Implement order flow features
- [ ] Create put-call ratio calculator
- [ ] Implement momentum indicators
- [ ] Create feature vector assembler (50+ features)
- [ ] Store features in TimescaleDB
- [ ] Cache current features in Redis
- [ ] Create REST API endpoints
- [ ] Write unit tests
- [ ] Create Dockerfile
- [ ] Add to docker-compose.yml

#### 4.2 ML Model Training (Python)
- [ ] Create ml/ directory
- [ ] Implement data preparation pipeline
- [ ] Create feature engineering scripts
- [ ] Collect historical data (or use synthetic)
- [ ] Train regime classifier (XGBoost)
  - Classes: LOW_VOL_RANGE, VOLATILITY_EXPANSION, POST_EVENT_COOLDOWN, CHOPPY_NO_TRADE
- [ ] Train direction predictor (LightGBM)
- [ ] Train volatility predictor (Linear + ES)
- [ ] Validate models with cross-validation
- [ ] Export models to ONNX format
- [ ] Create model versioning system
- [ ] Document model performance

#### 4.3 Prediction Engine Service
- [ ] Create src/prediction/ directory
- [ ] Integrate ONNX Runtime (C++)
- [ ] Implement model loader with hot-reload
- [ ] Create regime classification endpoint
- [ ] Create direction prediction endpoint
- [ ] Create volatility prediction endpoint
- [ ] Add confidence thresholds
- [ ] Implement prediction caching
- [ ] Create REST API endpoints
- [ ] Write unit tests
- [ ] Create Dockerfile
- [ ] Add to docker-compose.yml

**Deliverables:**
- ✅ 50+ features calculated every 30 seconds
- ✅ ML models trained and exported to ONNX
- ✅ Predictions available via API with <1ms latency
- ✅ All services containerized

**Estimated Time:** 6 days

---

### PHASE 5: STRATEGY & RISK ENGINES (Days 17-22)

#### 5.1 Strategy Engine Service
- [ ] Create src/strategy/ directory
- [ ] Design base strategy interface (IStrategy)
- [ ] Implement Debit Spread strategy
  - Entry conditions (regime, VWAP, order flow, IV)
  - Trade structure (ATM + OTM spread)
  - Exit conditions (target, SL, time, regime flip)
- [ ] Implement Straddle strategy
  - Entry conditions (ATR compression, IV rising, OI)
  - Trade structure (ATM CE + PE)
  - Exit conditions
- [ ] Implement IV Crush strategy
  - Entry conditions (large move, IV spike, stall)
  - Trade structure (OTM credit spread)
  - Exit conditions
- [ ] Create signal generation logic
- [ ] Implement strategy state machine
- [ ] Add strategy enable/disable controls
- [ ] Create REST API endpoints
- [ ] Write unit tests
- [ ] Create Dockerfile
- [ ] Add to docker-compose.yml

#### 5.2 Risk Engine Service
- [ ] Create src/risk/ directory
- [ ] Implement pre-trade validation checklist
  - Max loss check (<0.3% per trade)
  - Liquidity check (bid-ask spread, volume)
  - Slippage estimation (<10%)
  - Margin check (<40% usage)
  - Position limit check (max 1 open)
  - Time window validation (09:25-14:45)
  - Regime validation
- [ ] Create real-time P&L monitor
- [ ] Implement Greek limits monitor (Delta, Gamma, Vega)
- [ ] Create exposure monitor
- [ ] Implement kill switch logic
  - Daily loss > 1.5%
  - 3 consecutive losses
  - API issues
  - IV spike
  - EOD force exit
- [ ] Create REST API endpoints
- [ ] Write unit tests
- [ ] Create Dockerfile
- [ ] Add to docker-compose.yml

#### 5.3 Position Sizing Service
- [ ] Create src/position/ directory
- [ ] Implement max-loss-based sizing
- [ ] Create volatility-adjusted sizing
- [ ] Implement margin calculator
- [ ] Add consecutive loss adjustment
- [ ] Create REST API endpoints
- [ ] Write unit tests
- [ ] Create Dockerfile
- [ ] Add to docker-compose.yml

**Deliverables:**
- ✅ All 3 strategies implemented and tested
- ✅ Complete risk validation pipeline
- ✅ Kill switches working
- ✅ Position sizing accurate

**Estimated Time:** 6 days

---

### PHASE 6: ORDER MANAGEMENT & EXECUTION (Days 23-28)

#### 6.1 OMS Service
- [ ] Create src/oms/ directory
- [ ] Design order data structures
- [ ] Implement order lifecycle state machine
  - PENDING → SENT → ACK → PARTIAL → FILLED
  - PENDING → REJECTED
  - * → CANCELLED
- [ ] Create order validation
- [ ] Implement spread order sequencing (hedge first)
- [ ] Create partial fill handling (60% threshold)
- [ ] Implement slippage control
- [ ] Add order timeout handling
- [ ] Create execution algorithms
  - AGGRESSIVE (for exits)
  - PASSIVE (for entries)
- [ ] Create REST API endpoints
- [ ] Write unit tests
- [ ] Create Dockerfile
- [ ] Add to docker-compose.yml

#### 6.2 Broker Adapter Service (Zerodha)
- [ ] Create src/broker/ directory
- [ ] Implement Zerodha Kite API client (C++)
- [ ] Create authentication flow (token management)
- [ ] Implement order placement
- [ ] Implement order modification
- [ ] Implement order cancellation
- [ ] Create position query
- [ ] Create margin query
- [ ] Implement order status polling
- [ ] Add rate limiting (3 req/sec)
- [ ] Handle API errors gracefully
- [ ] Create REST API endpoints
- [ ] Write unit tests
- [ ] Create Dockerfile
- [ ] Add to docker-compose.yml

#### 6.3 API Gateway Setup
- [ ] Create docker/traefik/ directory
- [ ] Configure Traefik as API gateway
- [ ] Setup routes to all services
- [ ] Implement rate limiting
- [ ] Add JWT authentication (optional for internal)
- [ ] Configure health checks for backends
- [ ] Setup circuit breaker
- [ ] Add to docker-compose.yml
- [ ] Test all routes

**Deliverables:**
- ✅ Orders can be placed via internal API
- ✅ Zerodha integration fully working
- ✅ API Gateway routing all traffic
- ✅ Complete order lifecycle management

**Estimated Time:** 6 days

---

### PHASE 7: MONITORING & OBSERVABILITY (Days 29-32)

#### 7.1 Monitoring Service
- [ ] Create src/monitoring/ directory (Python)
- [ ] Implement Prometheus metrics exporter
- [ ] Create trading metrics
  - Orders sent/filled/rejected
  - Fill latency histogram
  - Slippage distribution
  - P&L tracking
  - Win rate
- [ ] Create system health metrics
- [ ] Implement alert rules
- [ ] Setup Telegram bot integration
- [ ] Create alert notification logic
- [ ] Create REST API endpoints
- [ ] Create Dockerfile
- [ ] Add to docker-compose.yml

#### 7.2 Observability Stack
- [ ] Create docker/monitoring/ directory
- [ ] Setup Prometheus container
- [ ] Configure service discovery
- [ ] Setup Grafana container
- [ ] Create Trading Dashboard
  - Today's P&L curve
  - Open positions
  - Recent trades
  - Risk utilization
- [ ] Create System Health Dashboard
  - API connectivity
  - Data freshness
  - Error rates
  - Latency percentiles
- [ ] Create Strategy Performance Dashboard
- [ ] Setup AlertManager
- [ ] Configure alert routing
- [ ] Setup Jaeger for distributed tracing
- [ ] Configure ELK stack (optional, can use simpler logging)

#### 7.3 Logging Infrastructure
- [ ] Implement structured logging (all C++ services)
- [ ] Use spdlog for C++ logging
- [ ] Configure log levels
- [ ] Setup log aggregation
- [ ] Configure log retention

**Deliverables:**
- ✅ All metrics visible in Grafana
- ✅ Alerts configured and working
- ✅ Telegram notifications active
- ✅ Distributed tracing working

**Estimated Time:** 4 days

---

### PHASE 8: BACKTEST & PAPER TRADING (Days 33-36)

#### 8.1 Backtest Service
- [ ] Create backtest service (Python)
- [ ] Implement historical data loader
- [ ] Create event-driven backtest engine
- [ ] Add realistic slippage simulation
- [ ] Implement commission modeling
- [ ] Create performance analyzer
  - Win rate
  - Profit factor
  - Max drawdown
  - Sharpe ratio
  - Return distribution
- [ ] Generate backtest reports
- [ ] Create REST API endpoints
- [ ] Create Dockerfile
- [ ] Add to docker-compose.yml

#### 8.2 Paper Trading Mode
- [ ] Add paper trading configuration flag
- [ ] Implement simulated order execution
- [ ] Create virtual portfolio tracking
- [ ] Add paper vs live mode switching
- [ ] Create paper trading dashboard

#### 8.3 Historical Data Collection
- [ ] Setup data collection jobs
- [ ] Store historical OHLCV data
- [ ] Store historical options chain
- [ ] Store historical IV data
- [ ] Create data validation scripts

**Deliverables:**
- ✅ Backtest system working
- ✅ Paper trading mode operational
- ✅ Historical data pipeline ready
- ✅ Performance analysis tools

**Estimated Time:** 4 days

---

### PHASE 9: INTEGRATION TESTING (Days 37-40)

#### 9.1 End-to-End Testing
- [ ] Test complete market data flow
- [ ] Verify feature calculation accuracy
- [ ] Validate ML prediction outputs
- [ ] Test strategy signal generation
- [ ] Verify risk validation pipeline
- [ ] Test complete order flow (paper mode)
- [ ] Test kill switch scenarios
- [ ] Verify alert notifications

#### 9.2 Failover Testing
- [ ] Test PostgreSQL failover
  - Kill primary, verify standby promotion
  - Verify data integrity
- [ ] Test Redis failover
  - Kill master, verify replica promotion
- [ ] Test TimescaleDB failover
- [ ] Test service restart recovery
- [ ] Document failover procedures

#### 9.3 Performance Testing
- [ ] Measure end-to-end latency
- [ ] Load test API endpoints
- [ ] Simulate high volatility scenarios
- [ ] Profile and optimize bottlenecks
- [ ] Document performance benchmarks

#### 9.4 Bug Fixes & Optimization
- [ ] Fix identified issues
- [ ] Optimize slow paths
- [ ] Review code quality
- [ ] Update documentation

**Deliverables:**
- ✅ All integration tests passing
- ✅ Failover tested and documented
- ✅ Performance benchmarks recorded
- ✅ System stable and ready

**Estimated Time:** 4 days

---

### PHASE 10: PAPER TRADING VALIDATION (Days 41-55)

#### 10.1 Paper Trading Execution (2 weeks minimum)
- [ ] Run system in paper mode full trading days
- [ ] Monitor all metrics daily
- [ ] Track simulated P&L
- [ ] Review each trade
- [ ] Identify and fix issues
- [ ] Document observations

#### 10.2 Parameter Tuning
- [ ] Analyze paper trading results
- [ ] Tune strategy parameters
- [ ] Optimize risk thresholds
- [ ] Adjust position sizing
- [ ] Refine ML models if needed

#### 10.3 Documentation
- [ ] Complete API documentation
- [ ] Write operational runbook
- [ ] Create troubleshooting guide
- [ ] Document deployment procedures
- [ ] Create user guide

**Deliverables:**
- ✅ 2+ weeks of paper trading data
- ✅ Validated strategy performance
- ✅ Parameters optimized
- ✅ Full documentation

**Estimated Time:** 14-21 days (cannot be accelerated - need market days)

---

### PHASE 11: LIVE DEPLOYMENT (Days 56-70)

#### 11.1 Pre-Live Checklist
- [ ] All tests passing
- [ ] Paper trading showing expected performance
- [ ] Risk limits configured correctly
- [ ] Kill switches tested
- [ ] Monitoring alerts working
- [ ] Backup/recovery tested
- [ ] Zerodha API credentials verified (live)
- [ ] Capital allocated in trading account

#### 11.2 Gradual Deployment
- [ ] Week 1: Start with 25% capital (~₹50,000)
  - Monitor closely
  - Max 1 trade per day
  - Review every trade
- [ ] Week 2: Increase to 50% capital
  - If Week 1 profitable or within expected range
  - Enable all strategies
- [ ] Week 3+: Full capital deployment
  - Full automation
  - Regular monitoring

#### 11.3 Ongoing Operations
- [ ] Daily P&L review (automated report)
- [ ] Weekly performance analysis
- [ ] Monthly strategy review
- [ ] Quarterly model retraining consideration

**Deliverables:**
- ✅ Live trading operational
- ✅ Gradual capital deployment complete
- ✅ Monitoring and alerting active
- ✅ Operational procedures established

**Estimated Time:** 14 days

---

## Technology Stack Summary

| Component | Technology | Version |
|-----------|------------|---------|
| Core Services | C++20 | GCC 11+ / MSVC 19.29+ |
| Build | CMake + Conan | CMake 3.20+, Conan 2.0 |
| HTTP Framework | Drogon / cpp-httplib | Latest |
| WebSocket | Boost.Beast | 1.80+ |
| JSON | nlohmann/json | 3.11+ |
| ML Training | Python + XGBoost/LightGBM | Python 3.11 |
| ML Inference | ONNX Runtime | 1.16+ |
| Message Queue | Redis Streams | Redis 7.0+ |
| Cache | Redis Sentinel | Redis 7.0+ |
| Relational DB | PostgreSQL + Pgpool | PG 15+, Pgpool 4.4+ |
| Time-Series DB | TimescaleDB | 2.11+ |
| API Gateway | Traefik | 3.0+ |
| Metrics | Prometheus | 2.45+ |
| Dashboards | Grafana | 10.0+ |
| Tracing | Jaeger | 1.47+ |
| Logging | spdlog (C++) / Python logging | Latest |
| Alerts | AlertManager + Telegram | Latest |
| Containers | Docker + Compose | Docker 24+, Compose 2.20+ |

---

## Risk Mitigation

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| Zerodha API downtime | Medium | High | Circuit breaker, auto-reconnect, graceful degradation |
| Database failure | Low | High | Active-passive replication with auto-failover (<30s RTO) |
| Service crash | Medium | Medium | Docker restart policy, health checks, redundancy |
| Capital loss | Medium | High | Strict risk limits, kill switches, max 0.3% per trade |
| Strategy failure | Medium | Medium | Paper trading validation, gradual deployment |
| Network issues | Medium | Medium | Retry logic, timeout handling, connection pooling |
| Data feed issues | Medium | High | Data validation, stale data detection, fallback sources |
| ML model degradation | Low | Medium | Regular monitoring, periodic retraining |

---

## Success Criteria

| Metric | Target | Measurement |
|--------|--------|-------------|
| System uptime | > 99.9% | Prometheus/Grafana |
| Order fill rate | > 95% | Trade logs |
| End-to-end latency | < 10ms | Jaeger tracing |
| Database failover time | < 30 seconds | Failover tests |
| Feature calculation | < 2ms | Profiling |
| ML inference | < 1ms | Profiling |
| Win rate | 55-65% | Trade analysis |
| Monthly return | 3-5% | P&L tracking |
| Max drawdown | < 5% | P&L tracking |
| Sharpe ratio | > 1.5 | Performance analysis |

---

## Daily Development Schedule (Example)

| Time | Activity |
|------|----------|
| 09:00-09:30 | Review previous day's work, plan today |
| 09:30-12:30 | Core development (3 hours focused) |
| 12:30-13:30 | Lunch break |
| 13:30-16:30 | Core development (3 hours focused) |
| 16:30-17:00 | Testing, documentation |
| 17:00-17:30 | Code review, commit, plan next day |

---

## Immediate Next Steps (Day 1)

1. **Initialize project**
   ```bash
   mkdir -p MFT/{src,config,docker,ml,models,scripts,tests}
   cd MFT
   git init
   ```

2. **Create CMakeLists.txt** (root)

3. **Create docker-compose.yml** (basic structure)

4. **Setup database clusters** (PostgreSQL, Redis, TimescaleDB)

5. **Create first service** (Market Data Gateway)

---

## TESTING & DATA INGESTION GUIDE

### How to Test When Markets Are Off

Since Indian markets (NSE) operate only 09:15 AM - 03:30 PM IST on weekdays, you need alternative methods to test the system during off-hours, weekends, and development.

#### Method 1: Historical Data Replay (Recommended)

**Setup Time:** 2-3 hours

```bash
# Step 1: Ensure you have collected historical data (during market hours)
# Data is stored in TimescaleDB

# Step 2: Start the system in replay mode
docker-compose up -d

# Step 3: Run the data replay service
docker-compose exec backtest-service python replay.py \
    --source timescaledb \
    --start "2025-01-01" \
    --end "2025-01-31" \
    --speed 100  # 100x speed = 1 month in ~4 hours

# Step 4: Watch the system process historical data
docker-compose logs -f strategy-engine
```

**Tasks for Historical Data Replay:**
- [ ] Create `scripts/replay.py` - Data replay orchestrator
- [ ] Add replay endpoints to Market Data Gateway
- [ ] Store collected data during market hours
- [ ] Test with different time periods

#### Method 2: Market Data Simulator (For Edge Cases)

**Setup Time:** 1-2 hours

```bash
# Start simulator with specific scenario
docker-compose exec backtest-service python simulate.py \
    --scenario high_volatility \
    --duration 5  # 5 trading days
    --initial_price 24000

# Available scenarios:
# - normal: Standard market behavior
# - trending_up: Bull market
# - trending_down: Bear market
# - high_volatility: VIX spike
# - low_volatility: Range compression
# - flash_crash: Sudden drop
# - expiry_day: Theta decay focus
```

**Tasks for Market Simulator:**
- [ ] Implement GBM price model
- [ ] Create options chain generator (Black-Scholes)
- [ ] Add realistic bid-ask spreads
- [ ] Implement scenario presets

#### Method 3: Unit Test with Mock Data

**Setup Time:** Already part of development

```bash
# Run unit tests (no external data needed)
docker-compose -f docker-compose.test.yml run unit-tests

# Run specific service tests
docker-compose exec feature-engine ./run_tests
```

---

### Data Collection Schedule

To build up historical data for testing, follow this schedule:

| When | Action | Duration |
|------|--------|----------|
| **Development Phase** | Run data collector during market hours | 09:15-15:30 daily |
| **Week 1-2** | Collect basic OHLCV + options chain | 2 weeks |
| **Week 3+** | Continue collection, start backtesting | Ongoing |

**Data Collection Tasks:**
- [ ] Create `scripts/data_collector.py`
- [ ] Setup scheduled job (cron/Task Scheduler)
- [ ] Implement data validation
- [ ] Create data export/import tools

```bash
# Run data collector (during market hours)
python scripts/data_collector.py --instruments NIFTY,BANKNIFTY --store timescaledb
```

---

### Paper Trading Setup

#### Prerequisites
1. Zerodha account with API access
2. System fully developed and unit tested
3. At least 1 week of historical data for backtesting

#### Paper Trading Configuration

```yaml
# config/trading_config.yaml

execution:
  mode: "paper"  # "paper" | "shadow" | "live"
  
paper_trading:
  initial_capital: 100000
  slippage_model: "realistic"
  slippage_bps: 10
  fill_delay_ms: 500
  partial_fill_probability: 0.05
```

#### Paper Trading Workflow

```
Week 1-2 of Paper Trading:
═══════════════════════════

Day 1:  ┌─────────────────────────────────────┐
        │ Start system in paper mode          │
        │ Monitor all components              │
        │ Check: Data flowing correctly?      │
        └─────────────────────────────────────┘
                      │
Day 2-5: ┌─────────────────────────────────────┐
         │ System generates signals            │
         │ Paper trades executed               │
         │ Track virtual P&L                   │
         │ Review each trade end-of-day        │
         └─────────────────────────────────────┘
                      │
Day 6-10: ┌─────────────────────────────────────┐
          │ Continue paper trading              │
          │ Analyze patterns                    │
          │ Tune parameters if needed           │
          │ Document observations               │
          └─────────────────────────────────────┘
                      │
Day 11-14: ┌─────────────────────────────────────┐
           │ Final paper trading week            │
           │ No more parameter changes           │
           │ Validate final performance          │
           │ Prepare for live (if profitable)    │
           └─────────────────────────────────────┘
```

#### Paper Trading Checklist

**Before Starting Paper Trading:**
- [ ] All services running without errors
- [ ] Market data connection stable
- [ ] Features calculated correctly
- [ ] ML models loaded and predicting
- [ ] Risk engine rejecting bad trades
- [ ] Kill switches tested manually
- [ ] Monitoring dashboards working
- [ ] Alerts configured (Telegram)

**Daily Paper Trading Review:**
- [ ] Check morning startup (09:15)
- [ ] Verify market data flowing
- [ ] Monitor trades during the day
- [ ] Review EOD positions closed (15:15)
- [ ] Analyze virtual P&L
- [ ] Check for any errors/warnings
- [ ] Update paper trading log

#### Paper Trading Commands

```bash
# Start in paper trading mode
export EXECUTION_MODE=paper
docker-compose up -d

# Monitor paper trades
docker-compose logs -f oms-service | grep "PAPER"

# View virtual portfolio
curl http://localhost:8011/api/v1/paper/portfolio

# View paper trade history
curl http://localhost:8011/api/v1/paper/trades

# End-of-day paper trading report
curl http://localhost:8011/api/v1/paper/report/daily
```

---

### Shadow Mode Testing

Run the system with live data but NO execution to validate before going live.

```bash
# Start in shadow mode
export EXECUTION_MODE=shadow
docker-compose up -d

# Shadow mode will:
# - Process live market data
# - Generate signals normally
# - Run risk checks
# - Log what trades WOULD be placed
# - NOT call Zerodha API

# View shadow trade log
docker-compose logs -f oms-service | grep "SHADOW"
```

**Shadow Mode Checklist (3-5 days):**
- [ ] Signals generated at expected rate
- [ ] Risk engine approving valid trades
- [ ] Risk engine rejecting bad trades
- [ ] Kill switches would trigger correctly
- [ ] EOD position flatten would work
- [ ] No unexpected errors
- [ ] Hypothetical P&L reasonable

---

### Testing Schedule Summary

| Phase | Duration | Data Source | Execution Mode |
|-------|----------|-------------|----------------|
| Unit Tests | Continuous | Mock data | N/A |
| Simulation Tests | 1-2 days | Simulator | Backtest |
| Backtesting | 2-3 days | Historical | Backtest |
| Integration Tests | 2-3 days | Replay | Backtest |
| Shadow Mode | 3-5 days | **Live** | Shadow |
| Paper Trading | 2+ weeks | **Live** | Paper |
| Live (25% capital) | 1 week | **Live** | Live |
| Live (50% capital) | 1 week | **Live** | Live |
| Live (100% capital) | Ongoing | **Live** | Live |

---

### Quick Test Commands Reference

```bash
# ============ UNIT TESTS ============
# Run all unit tests
docker-compose -f docker-compose.test.yml run unit-tests

# Run specific service tests
docker-compose exec orderbook-service ./run_tests
docker-compose exec feature-engine ./run_tests

# ============ BACKTEST ============
# Run backtest with historical data
docker-compose exec backtest-service python backtest.py \
    --strategy debit_spread \
    --start 2025-01-01 \
    --end 2025-06-30 \
    --capital 100000

# Run backtest for all strategies
docker-compose exec backtest-service python backtest.py --strategy all

# ============ SIMULATION ============
# Run market simulation
docker-compose exec backtest-service python simulate.py \
    --scenario volatile \
    --days 30

# ============ DATA REPLAY ============
# Replay historical data (when markets closed)
docker-compose exec backtest-service python replay.py \
    --speed 50 \
    --date 2025-06-15

# ============ SHADOW MODE ============
# Run with live data, no execution
export EXECUTION_MODE=shadow
docker-compose up -d

# ============ PAPER TRADING ============
# Run with live data, simulated execution
export EXECUTION_MODE=paper
docker-compose up -d

# View paper portfolio
curl http://localhost:8011/api/v1/paper/portfolio

# ============ DATA COLLECTION ============
# Collect live data (run during market hours)
python scripts/data_collector.py --duration 6h

# Export collected data
python scripts/export_data.py --format parquet --output ./data/
```

---

### Testing Infrastructure Tasks

Add these to Phase 8 (Backtest & Paper Trading):

#### 8.4 Testing Infrastructure
- [ ] Create `docker-compose.test.yml` for isolated testing
- [ ] Implement data replay service
- [ ] Create market data simulator
- [ ] Build synthetic data generator
- [ ] Implement paper trade executor
- [ ] Create virtual portfolio tracker
- [ ] Build shadow mode executor
- [ ] Create testing dashboard
- [ ] Implement test report generator

#### 8.5 Data Collection Infrastructure
- [ ] Create `scripts/data_collector.py`
- [ ] Implement scheduled collection job
- [ ] Create data validation scripts
- [ ] Build data export tools (CSV, Parquet)
- [ ] Create data import tools
- [ ] Implement data quality checks
- [ ] Setup data retention policies

#### 8.6 Paper Trading Dashboard
- [ ] Create paper trading overview page
- [ ] Implement virtual P&L chart
- [ ] Build trade log viewer
- [ ] Create slippage analysis view
- [ ] Implement strategy comparison
- [ ] Add alert history viewer

---

## Notes

- **Cursor AI significantly accelerates development** by generating boilerplate, suggesting implementations, and helping debug issues
- **Paper trading phase cannot be shortened** - need real market days for validation
- **Gradual live deployment is critical** - never go full capital on day 1
- **Regular commits and testing** throughout development
- **Document as you go** - don't leave documentation for the end
- **Collect data during market hours** - even during development, run the data collector to build historical data
- **Test edge cases with simulator** - markets won't always give you edge cases naturally

---

## Changelog

| Date | Version | Changes |
|------|---------|---------|
| 2026-01-13 | 1.0 | Initial plan created |
| 2026-01-13 | 1.1 | Added testing, data ingestion, and paper trading sections |

