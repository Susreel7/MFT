# MFT Trading System - Development Prompts Guide

## How to Use This Document

1. **Follow prompts in order** - Each prompt builds on previous work
2. **Copy and paste** the prompt to Cursor AI
3. **Review generated code** before moving to next prompt
4. **Test each component** before proceeding
5. **Check off completed prompts** ✅

---

## CURRENT ARCHITECTURE SUMMARY (For New Chat Context)

### Services Running (All Python-based)
| Service | Port | Redis Stream | Status |
|---------|------|--------------|--------|
| Market Data Gateway | 8001 | mft:ticks, mft:depth | ✅ Done |
| Order Book Service | 8002 | Consumes mft:ticks | ✅ Done |
| Feature Engine | 8003 | mft:features | ✅ Done |
| Prediction Engine | 8004 | mft:predictions | ✅ Done |
| Strategy Engine | 8010 | mft:signals | ✅ Done (13 strategies) |
| Simulator Engine | 8006 | N/A | ✅ Done |
| ML Engine | 8007 | N/A | ✅ Done |
| Risk Engine | 8007 | mft:risk | Phase 7 |
| **Dashboard UI** | 3000 | WebSocket | Phase 15 |

### Databases
| Database | Port | Purpose |
|----------|------|---------|
| Redis Master | 6379 | Streams, caching |
| PostgreSQL | 5432 | Trades, orders, audit |
| TimescaleDB | 5434 | Time-series, features |

### Key Configuration Files
- `config/credentials.yaml` - Zerodha Kite API credentials
- `config/trading_config.yaml` - Trading parameters
- `config/risk_config.yaml` - Risk limits

### Performance Targets
- Gateway Tick Processing: <10 μs P99 ✅
- Feature Calculation: <200 μs P99 ✅
- ML Inference: <100 ms P99 (Phase 5)
- Signal Generation: <50 ms (Phase 6)

### Kite API Integration
- WebSocket: Real-time ticks (NIFTY: 256265, BANKNIFTY: 260105)
- REST API: Orders, positions, margins
- Token refresh: `scripts/refresh-token.ps1`

---

## PHASE 1: PROJECT FOUNDATION

### Prompt 1.1: Project Structure Setup
```
Create the complete project directory structure for our MFT Trading System with the following:

1. Create all directories:
   - src/ (with subdirectories for each service)
   - config/
   - docker/
   - ml/
   - models/
   - scripts/
   - tests/
   - data/

2. Create root CMakeLists.txt for C++20 project with:
   - Project name: MFT
   - C++20 standard
   - Find packages: Boost, OpenSSL, nlohmann_json
   - Add subdirectories for each service

3. Create conanfile.txt with dependencies:
   - boost/1.83.0
   - openssl/3.1.0
   - nlohmann_json/3.11.2
   - spdlog/1.12.0
   - cpp-httplib/0.14.0
   - hiredis/1.2.0
   - libpqxx/7.8.0
   - onnxruntime/1.16.0

4. Create .gitignore for C++, Python, Docker

Refer to system_design.md for the complete structure.
```

**Status:** completed

---

### Prompt 1.2: Configuration Management
```
Create the configuration management system for MFT:

1. Create config/trading_config.yaml with:
   - Trading time rules (start: 09:25, stop_entry: 14:45, force_exit: 15:15)
   - Position limits (max_open: 1, max_trades_day: 3)
   - Risk parameters (max_risk_per_trade: 0.003, max_daily_loss: 0.015)
   - Instruments (NIFTY, BANKNIFTY with lot sizes)

2. Create config/risk_config.yaml with:
   - Kill switch thresholds
   - Greek limits (delta, gamma, vega)
   - Slippage limits
   - Margin limits

3. Create config/strategy_config.yaml with:
   - Debit spread parameters
   - Straddle parameters
   - IV crush parameters
   - Entry/exit conditions per strategy

4. Create config/credentials.yaml.example (template, no real values)

5. Create src/core/config_manager.h and config_manager.cpp:
   - Load YAML configs
   - Validate configurations
   - Provide getters for all parameters
   - Hot-reload capability

Use yaml-cpp library for parsing. Include proper error handling.
```

**Status:** completed

---

### Prompt 1.3: Logging Framework
```
Create a centralized logging framework for the MFT system:

1. Create src/utils/logger.h and logger.cpp:
   - Use spdlog library
   - Support multiple log levels (TRACE, DEBUG, INFO, WARN, ERROR, CRITICAL)
   - Support multiple sinks:
     - Console (colored)
     - File (rotating, 100MB max, 5 files)
     - JSON format for ELK ingestion
   - Include context: timestamp, service name, thread ID, file:line
   - Async logging for performance

2. Create logging macros:
   - LOG_TRADE(msg) - For trade events
   - LOG_RISK(msg) - For risk events
   - LOG_MARKET(msg) - For market data events
   - LOG_ORDER(msg) - For order events

3. Create src/utils/metrics.h:
   - Prometheus metric types (Counter, Gauge, Histogram)
   - Metric registration
   - HTTP endpoint for scraping

Example usage:
Logger::init("market-data-gateway", LogLevel::INFO);
LOG_INFO("Service started");
LOG_TRADE("Order placed: {}", order_id);
```

**Status:** ⬜ Completed

---

### Prompt 1.4: Common Utilities
```
Create common utility classes used across all services:

1. Create src/utils/time_utils.h:
   - IST timezone handling
   - Market hours checker (is_market_open, is_trading_window)
   - Time formatting for logs
   - Nanosecond precision timestamps

2. Create src/utils/math_utils.h:
   - Black-Scholes option pricing
   - Greeks calculation (delta, gamma, theta, vega)
   - IV calculation (Newton-Raphson)
   - Statistics (mean, std, percentile)

3. Create src/utils/json_utils.h:
   - JSON serialization helpers
   - Safe parsing with defaults

4. Create src/utils/ring_buffer.h:
   - Lock-free SPSC ring buffer
   - Template class for any data type
   - Used for market data pipeline

5. Create src/utils/thread_pool.h:
   - Simple thread pool for async tasks

All utilities should be header-only or header + cpp, well documented.
```

**Status:** ⬜ Completed

---

## PHASE 2: DATABASE INFRASTRUCTURE

### Prompt 2.1: Docker Compose Base
```
Create the base docker-compose.yml for MFT system:

1. Define networks:
   - mft_external (for exposed services)
   - mft_internal (for internal communication)

2. Define volumes for persistent data:
   - mft_postgres_data
   - mft_redis_data
   - mft_timescale_data
   - mft_logs

3. Add placeholder services (we'll fill them in subsequent prompts):
   - postgres-primary
   - postgres-standby
   - pgpool
   - redis-master
   - redis-replica
   - redis-sentinel (x3)
   - timescale-primary
   - timescale-standby

4. Add healthcheck configurations for all services

5. Add restart policies (unless-stopped)

Refer to system_design.md Section 4 for network topology.
```

**Status:** ⬜ Completed
---

### Prompt 2.2: PostgreSQL HA Cluster
```
Create PostgreSQL High Availability cluster with streaming replication:

1. Create docker/postgres/Dockerfile:
   - Base: postgres:15-alpine
   - Add replication scripts

2. Create docker/postgres/primary/postgresql.conf:
   - Enable WAL archiving
   - Configure replication slots
   - Tune for trading workload

3. Create docker/postgres/primary/pg_hba.conf:
   - Allow replication from standby

4. Create docker/postgres/standby/recovery.conf:
   - Configure as standby
   - Point to primary

5. Create docker/postgres/init-primary.sh:
   - Create replication user
   - Create mft_db database
   - Run schema migrations

6. Create docker/postgres/init-standby.sh:
   - Wait for primary
   - Start as replica

7. Create database schema (migrations/001_initial_schema.sql):
   - trades table
   - orders table
   - positions table
   - daily_pnl table
   - strategy_signals table
   - risk_events table
   - audit_log table

Include all indexes, constraints, and comments.
Refer to system_design.md Section 12.1 for schema details.
```

**Status:** ⬜ Completed

---

### Prompt 2.3: Pgpool-II Setup
```
Create Pgpool-II configuration for PostgreSQL load balancing and failover:

1. Create docker/pgpool/Dockerfile:
   - Base: pgpool/pgpool:4.4

2. Create docker/pgpool/pgpool.conf:
   - Backend definitions (primary, standby)
   - Connection pooling settings
   - Load balancing (SELECT to standby)
   - Health check settings
   - Failover configuration

3. Create docker/pgpool/failover.sh:
   - Promote standby to primary
   - Update backend status
   - Send alert notification

4. Create docker/pgpool/pool_hba.conf:
   - Authentication rules

5. Update docker-compose.yml:
   - Add pgpool service
   - Configure dependencies
   - Expose port 5430

6. Create test script to verify failover:
   - Connect through pgpool
   - Kill primary
   - Verify automatic failover
   - Verify data integrity
```

**Status:** ⬜ Completed

---

### Prompt 2.4: Redis HA Cluster with Sentinel
```
Create Redis High Availability cluster with Sentinel:

1. Create docker/redis/master.conf:
   - Persistence (RDB + AOF)
   - Memory limits
   - Connection settings

2. Create docker/redis/replica.conf:
   - Point to master
   - Read-only mode

3. Create docker/redis/sentinel.conf:
   - Monitor master
   - Quorum: 2
   - Failover timeout
   - Notification script

4. Create docker/redis/Dockerfile for custom image

5. Update docker-compose.yml with:
   - redis-master service
   - redis-replica service
   - redis-sentinel-1, redis-sentinel-2, redis-sentinel-3 services

6. Create test script:
   - Connect via Sentinel
   - Kill master
   - Verify failover
   - Check data integrity

Define Redis key schemas for:
- positions:* 
- orders:active:*
- features:current
- regime:current
- risk:metrics
```

**Status:** ⬜ Completed

---

### Prompt 2.5: TimescaleDB HA Cluster
```
Create TimescaleDB High Availability cluster for time-series data:

1. Create docker/timescaledb/Dockerfile:
   - Base: timescale/timescaledb:2.11.0-pg15

2. Create docker/timescaledb/primary.conf:
   - Enable replication
   - Tune for time-series workload

3. Create docker/timescaledb/init.sql:
   - Create hypertables:
     - ohlcv_30sec (timestamp, instrument, open, high, low, close, volume, oi)
     - ohlcv_1min
     - options_chain (timestamp, instrument, strike, type, expiry, bid, ask, last, iv, oi, volume)
     - iv_history
     - greeks_history
     - features (timestamp, feature_vector JSONB)
   - Configure retention policies (6 months)
   - Configure compression policies

4. Create Pgpool configuration for TimescaleDB (port 5436)

5. Update docker-compose.yml with TimescaleDB services

Include proper chunk intervals for hypertables (1 day for ohlcv, 1 hour for options_chain).
```

**Status:** ⬜ Completed

---

### Prompt 2.6: Database Client Library
```
Create C++ database client library for all database connections:

1. Create src/database/db_manager.h:
   - Abstract interface for database operations
   - Connection state management

2. Create src/database/postgres_client.h and .cpp:
   - Use libpqxx library
   - Connection pooling
   - Automatic reconnection
   - Prepared statements for common queries
   - Transaction support
   - Query timeout handling

3. Create src/database/redis_client.h and .cpp:
   - Use hiredis library
   - Sentinel support for HA
   - Connection pooling
   - Pub/Sub support
   - Pipeline support for bulk operations

4. Create src/database/timescale_client.h and .cpp:
   - Extends postgres_client
   - Bulk insert for time-series
   - Query helpers for time ranges

5. Create connection configuration:
   - Read from config files
   - Support environment variables
   - Connection string building

Include comprehensive error handling and logging.
Write unit tests for each client.
```

**Status:** ⬜ Completed

---

## PHASE 3: MARKET DATA LAYER

### Prompt 3.1: Zerodha Kite API Client
```
Create Zerodha Kite API integration for authentication and REST API:

1. Create src/broker/kite_api.h and .cpp:
   - Login/authentication flow
   - Access token management
   - Token refresh handling
   
2. Implement REST API methods:
   - get_instruments() - Get instrument list
   - get_quote(instruments) - Get LTP/OHLC
   - get_positions() - Get current positions
   - get_margins() - Get margin details
   - place_order(params) - Place order
   - modify_order(order_id, params) - Modify order
   - cancel_order(order_id) - Cancel order
   - get_order_history(order_id) - Get order status

3. Add rate limiting (3 requests/second)

4. Add request/response logging

5. Handle API errors with proper exceptions

6. Create config for API credentials (read from credentials.yaml)

Use cpp-httplib for HTTP requests.
Include retry logic with exponential backoff.
```

**Status:** ⬜ Completed

---

### Prompt 3.2: Zerodha WebSocket Client
```
Create Zerodha Kite Ticker WebSocket client for real-time market data:

1. Create src/market_data/websocket_client.h and .cpp:
   - WebSocket connection using Boost.Beast
   - Binary message parsing (Zerodha's binary format)
   - Automatic reconnection with exponential backoff
   - Heartbeat handling
   - Connection state management

2. Implement message types:
   - LTP mode
   - Quote mode (with depth)
   - Full mode (with OHLC)

3. Create src/market_data/message_parser.h and .cpp:
   - Parse binary packets
   - Extract tick data
   - Handle different packet types

4. Create tick data structure:
   struct Tick {
       uint32_t instrument_token;
       double last_price;
       double open, high, low, close;
       int64_t volume;
       int64_t oi;
       double bid_price, ask_price;
       int32_t bid_qty, ask_qty;
       uint64_t timestamp;
   };

5. Implement subscription management:
   - subscribe(instruments)
   - unsubscribe(instruments)
   - set_mode(instruments, mode)

Include comprehensive logging for debugging.
```

**Status:** ⬜ Completed

---

### Prompt 3.3: Market Data Gateway Service
```
Create the Market Data Gateway microservice:

1. Create src/market_data/gateway.h and .cpp:
   - Main service class
   - WebSocket client integration
   - Tick data reception
   - Bar aggregation (30-second bars)

2. Create src/market_data/bar_aggregator.h and .cpp:
   - Aggregate ticks to OHLCV bars
   - Support 30-second and 1-minute timeframes
   - Handle bar completion events

3. Create src/market_data/data_publisher.h and .cpp:
   - Publish to Redis Streams
   - Stream: market_data:ticks
   - Stream: market_data:bars

4. Create REST API endpoints (using cpp-httplib):
   - GET /health - Health check
   - GET /status - Connection status
   - GET /subscriptions - List subscriptions
   - POST /subscribe - Subscribe to instruments
   - POST /unsubscribe - Unsubscribe

5. Create src/market_data/main.cpp:
   - Service initialization
   - Config loading
   - Graceful shutdown handling

6. Create docker/services/market-data-gateway/Dockerfile

7. Add to docker-compose.yml with proper dependencies

Port: 8001
```

**Status:** ⬜ Completed

---

### Prompt 3.4: Order Book Service
```
Create the Order Book Service for maintaining in-memory order books:

1. Create src/orderbook/price_level.h:
   struct PriceLevel {
       double price;
       int64_t quantity;
       int32_t order_count;
   };

2. Create src/orderbook/orderbook.h and .cpp:
   - L2 order book (top 5 bid/ask)
   - Thread-safe updates
   - VWAP calculation (rolling)
   - OI tracking with change detection
   - Bid-ask spread calculation
   - Order flow imbalance metric

3. Create src/orderbook/orderbook_manager.h and .cpp:
   - Manage multiple order books
   - Subscribe to Redis Streams for updates
   - Update books on new data

4. Create REST API endpoints:
   - GET /health
   - GET /book/{instrument} - Get order book
   - GET /vwap/{instrument} - Get VWAP
   - GET /oi/{instrument} - Get OI
   - GET /spread/{instrument} - Get bid-ask spread
   - GET /imbalance/{instrument} - Get order flow imbalance

5. Create src/orderbook/main.cpp

6. Create Dockerfile and add to docker-compose.yml

Port: 8002
```

**Status:** ⬜ completed

---

## PHASE 4: FEATURE ENGINEERING

### Prompt 4.1: Volatility Features
```
Create volatility feature calculations:

1. Create src/features/volatility_features.h and .cpp:

   a) Implied Volatility Calculator:
      - Newton-Raphson method to invert Black-Scholes
      - Handle edge cases (deep ITM/OTM)
      - Input: option_price, spot, strike, expiry, rate, type
      - Output: IV (annualized)

   b) IV Percentile:
      - Rolling 20-day percentile
      - Store historical IVs in TimescaleDB
      - Calculate where current IV ranks

   c) IV Rank:
      - (Current IV - Min) / (Max - Min)
      - Over last 252 trading days

   d) IV Skew:
      - Compare 25-delta put IV vs 25-delta call IV
      - Indicates directional sentiment

   e) Realized vs Implied Spread:
      - Calculate realized volatility (20-day)
      - Compare to current IV
      - Signal for mean reversion

2. Write unit tests with known values

3. Optimize for speed (<1ms per calculation)
```

**Status:** ⬜ Completed

---

### Prompt 4.2: Price and Technical Features
```
Create price and technical indicator features:

1. Create src/features/price_features.h and .cpp:

   a) VWAP Calculator:
      - Rolling intraday VWAP
      - VWAP deviation (current price vs VWAP)

   b) ATR Calculator:
      - 14-period ATR on 1-minute bars
      - ATR compression ratio (current vs average)

   c) Momentum Indicators:
      - Rate of Change (ROC) - 5, 10, 20 periods
      - Price momentum direction

   d) Range Analysis:
      - Intraday high-low range
      - Range as % of price

   e) Gap Analysis:
      - Gap from previous close
      - Gap fill probability feature

2. Create src/features/orderflow_features.h and .cpp:

   a) OI Build-up:
      - Direction of OI change
      - OI change rate

   b) Put-Call Ratio:
      - OI-based PCR
      - Volume-based PCR

   c) Cumulative Delta:
      - Buy vs sell pressure
      - Based on trade direction inference

3. Write unit tests
```

**Status:** ⬜ Completed

---

### Prompt 4.3: Greeks Calculator
```
Create Greeks calculation module:

1. Create src/features/greeks_calculator.h and .cpp:

   a) Delta (∂V/∂S):
      - For calls: N(d1)
      - For puts: N(d1) - 1

   b) Gamma (∂²V/∂S²):
      - n(d1) / (S * σ * √T)

   c) Theta (∂V/∂t):
      - Time decay per day

   d) Vega (∂V/∂σ):
      - Sensitivity to volatility

   e) Portfolio Greeks:
      - Net delta across all positions
      - Net gamma
      - Net vega
      - Net theta

2. Use analytical formulas (Black-Scholes) for speed

3. Handle edge cases:
   - Near expiry (small T)
   - Deep ITM/OTM
   - Zero days to expiry

4. Write unit tests comparing to known values

5. Optimize for batch calculation of entire option chain
```

**Status:** ⬜ Completed

---

### Prompt 4.4: Feature Engine Service
```
Create the Feature Engine microservice:

1. Create src/features/feature_engine.h and .cpp:
   - Main service class
   - Subscribe to market data events
   - Calculate all features on each bar
   - Publish feature vectors

2. Create src/features/feature_vector.h:
   struct FeatureVector {
       uint64_t timestamp;
       // Volatility features (10)
       double atm_iv, iv_percentile, iv_rank, iv_skew, rv_iv_spread;
       double vix_level, iv_term_structure, iv_change_5min;
       // Price features (10)
       double vwap_deviation, atr, atr_compression;
       double momentum_5, momentum_10, momentum_20;
       double range_pct, gap_size;
       // Order flow features (10)
       double oi_direction, pcr_oi, pcr_volume;
       double cumulative_delta, order_imbalance;
       // Greeks (8)
       double net_delta, net_gamma, net_theta, net_vega;
       // Time features (5)
       int minutes_since_open, minutes_to_close;
       int day_of_week, days_to_expiry;
       bool is_expiry_day;
       // ... total 50+ features
   };

3. Create feature caching in Redis
4. Store feature history in TimescaleDB

5. Create REST API endpoints:
   - GET /health
   - GET /features/current - Current feature vector
   - GET /features/history?start=&end= - Historical features
   - GET /iv/{instrument}
   - GET /greeks/{instrument}

6. Create Dockerfile and add to docker-compose.yml

Port: 8003
```

**Status:** ⬜ Completed

---

## PHASE 5: DATA & OPTIONS INFRASTRUCTURE (CRITICAL FOR PROFITS)

> **IMPORTANT:** Before ML/Strategies, we need proper options data and features.
> Current Feature Engine only has index data. For profitable options trading,
> we need: Option Chain, IV, Greeks, ATR, PCR, VIX.

### Prompt 5.1: Historical Data Collection
```
Create data collection infrastructure to gather training data:

WHY: ML models need 6+ months of historical data to train properly.
Without good data, strategies will fail.

1. Create scripts/collect_historical_data.py:
   - Use Kite Historical Data API (kite.historical_data())
   - Collect NIFTY & BANKNIFTY spot data (5-minute candles)
   - Collect India VIX data
   - Date range: Last 12 months
   - Store in TimescaleDB (port 5434)
   
   Data to collect per day:
   - OHLCV for NIFTY (token: 256265)
   - OHLCV for BANKNIFTY (token: 260105)  
   - OHLCV for INDIA VIX (token: 264969)

2. Create scripts/collect_options_eod.py:
   - Download NSE EOD option chain data (free from NSE website)
   - Parse and store: strike, expiry, CE/PE, OI, volume, LTP, IV
   - Store in TimescaleDB table: options_chain_historical
   
3. Create data/schema/historical_tables.sql:
   CREATE TABLE spot_ohlcv (
       timestamp TIMESTAMPTZ NOT NULL,
       instrument_token INT NOT NULL,
       symbol VARCHAR(20),
       open DECIMAL(12,2),
       high DECIMAL(12,2),
       low DECIMAL(12,2),
       close DECIMAL(12,2),
       volume BIGINT,
       PRIMARY KEY (timestamp, instrument_token)
   );
   SELECT create_hypertable('spot_ohlcv', 'timestamp');
   
   CREATE TABLE options_eod (
       date DATE NOT NULL,
       symbol VARCHAR(20),
       expiry DATE,
       strike DECIMAL(10,2),
       option_type CHAR(2),  -- CE or PE
       open DECIMAL(12,2),
       high DECIMAL(12,2),
       low DECIMAL(12,2),
       close DECIMAL(12,2),
       volume BIGINT,
       oi BIGINT,
       iv DECIMAL(8,4),
       PRIMARY KEY (date, symbol, expiry, strike, option_type)
   );

4. Run data collection:
   - Schedule daily EOD collection (after 6 PM)
   - Backfill 12 months of spot data
   - Backfill 6 months of options EOD
```

**Status:** ⬜Completed
---

### Prompt 5.2: Enhanced Feature Engine with Options Data
```
Enhance Feature Engine with critical options features for profitable trading:

WHY: Current features don't include IV, Greeks, ATR, VIX - essential for options.

1. Update docker/services/feature-engine/feature_engine.py to add:

   A) INDIA VIX Integration:
      - Subscribe to VIX token (264969) via Gateway
      - Track VIX level (fear gauge)
      - VIX change % (5min, 15min)
      - VIX > 20 = high fear, VIX < 13 = complacency
   
   B) ATR (Average True Range):
      @jit(nopython=True, cache=True)
      def calc_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14):
          tr = np.maximum(high - low, 
                          np.maximum(np.abs(high - np.roll(close, 1)),
                                     np.abs(low - np.roll(close, 1))))
          return np.mean(tr[-period:])
      
      - ATR as % of price (normalized)
      - ATR compression ratio: current_atr / avg_atr_20
   
   C) IV Calculation (Black-Scholes inversion):
      def calc_iv(option_price, spot, strike, tte, rate, is_call):
          # Newton-Raphson to find IV
          # Use bisection as fallback
          # Return annualized IV
      
      - ATM IV (closest strike)
      - IV Rank = (Current IV - 52wk Low) / (52wk High - 52wk Low)
      - IV Percentile (where current IV ranks in last 252 days)
   
   D) Put-Call Ratio:
      - PCR_OI = Total Put OI / Total Call OI
      - PCR_Volume = Put Volume / Call Volume
      - PCR > 1.2 = bearish sentiment, PCR < 0.8 = bullish

2. Create Option Chain Fetcher (runs every 30 seconds):
   class OptionChainFetcher:
       def fetch(self):
           # Use kite.quote() for option chain
           # Get ATM ± 5 strikes
           # Calculate IV for each strike
           # Store in Redis hash 'mft:optionchain:{symbol}'

3. Updated FeatureVector output:
   {
     # Existing features...
     'vix_level': 14.5,
     'vix_change_5m': -0.3,
     'atr_14': 125.5,
     'atr_pct': 0.49,
     'atr_compression': 0.75,
     'atm_iv': 12.5,
     'iv_rank': 35.2,
     'iv_percentile': 42.0,
     'pcr_oi': 1.15,
     'pcr_volume': 0.95,
     'atm_ce_price': 150.0,
     'atm_pe_price': 145.0,
     'atm_strike': 25800
   }

4. Update Gateway to subscribe to VIX:
   - Add INDIA VIX token (264969) to default instruments
   - Parse and publish VIX ticks
```

**Status:** ⬜ Completed

---

### Prompt 5.3: Backtesting Framework (MUST HAVE BEFORE LIVE)
```
Create backtesting framework to validate strategies BEFORE live trading:

WHY: Never trade a strategy without backtesting. This is how you lose money.

1. Create ml/backtest/backtest_engine.py:
   
   class BacktestEngine:
       def __init__(self, start_date, end_date, capital=200000):
           self.capital = capital
           self.positions = []
           self.trades = []
           self.equity_curve = []
       
       def run(self, strategy, data):
           for bar in data:
               # Update features
               # Check entry signals
               # Check exit signals
               # Track P&L
           return self.generate_report()

2. Create ml/backtest/data_loader.py:
   - Load historical spot data from TimescaleDB
   - Load historical options EOD data
   - Reconstruct feature vectors for each bar
   - Handle missing data, weekends, holidays

3. Create ml/backtest/trade_simulator.py:
   - Simulate option trades with realistic assumptions:
     - Slippage: 0.5% of option price
     - Brokerage: ₹20 per order
     - STT: 0.05% on sell side
     - Spread cost: Use historical bid-ask
   
   def simulate_trade(entry_price, exit_price, quantity, is_buy):
       slippage = entry_price * 0.005
       brokerage = 20
       actual_entry = entry_price + slippage if is_buy else entry_price - slippage
       # ... calculate P&L

4. Create ml/backtest/metrics.py:
   - Total Return %
   - CAGR
   - Max Drawdown
   - Sharpe Ratio (use 6% risk-free rate)
   - Sortino Ratio  
   - Win Rate
   - Profit Factor = Gross Profit / Gross Loss
   - Average Win / Average Loss
   - Max Consecutive Losses
   - Recovery Factor = Net Profit / Max Drawdown

5. Create ml/backtest/report_generator.py:
   - Generate HTML report with:
     - Equity curve chart
     - Monthly returns heatmap
     - Trade distribution
     - Drawdown chart
     - Key metrics summary
   - Save to: ml/reports/backtest_{strategy}_{date}.html

6. Example backtest run:
   python -m ml.backtest.run --strategy debit_spread --start 2024-01-01 --end 2024-12-31
```

**Status:** ⬜ Completed

---

### Prompt 5.4: ML Models for Market Regime Detection
```
Create ML models ONLY after you have:
✅ 6+ months historical data collected
✅ Backtesting framework working
✅ Enhanced features (IV, VIX, ATR, PCR)

1. Create ml/train_regime_classifier.py:
   
   Regime Labels (label based on what happened NEXT, not current state):
   - TRENDING_UP: Next 30min moved >0.3% up with low retracement
   - TRENDING_DOWN: Next 30min moved >0.3% down with low retracement
   - RANGE_BOUND: Next 30min stayed within 0.2% range
   - VOLATILE_CHOPPY: High movement but no clear direction (avoid trading)
   
   Features (from enhanced Feature Engine):
   - vwap_deviation, momentum_5, momentum_10, momentum_20
   - atr_compression, atr_pct
   - vix_level, vix_change_5m
   - iv_rank, iv_percentile
   - pcr_oi, pcr_volume
   - order_imbalance, cumulative_delta
   - position_in_range, gap_size
   - minutes_since_open, day_of_week
   
   Training:
   - Use XGBoost with class weights (regimes are imbalanced)
   - Walk-forward validation (train on 6mo, test on 1mo, roll forward)
   - Target: >55% accuracy on TRENDING regimes (these are tradeable)
   - Export to ONNX

2. Create ml/train_direction_model.py:
   - Binary classifier: Will price go UP or DOWN in next 15-30 min?
   - Only predict when regime is TRENDING_UP or TRENDING_DOWN
   - Use probability threshold: >0.65 for entry
   - Features: momentum, order flow, VIX, IV changes
   
3. Validation Requirements:
   - Backtest each model's signals
   - Check if signals would have been PROFITABLE
   - Sharpe > 1.0 or don't use the model
   - Max drawdown < 10% or don't use the model
```

**Status:** ⬜ Completed

---

### Prompt 5.5: Prediction Engine Service
```
Create Prediction Engine ONLY after models pass backtesting:

1. Create docker/services/prediction-engine/prediction_engine.py:
   
   class PredictionEngine:
       def __init__(self):
           self.regime_model = ort.InferenceSession('models/regime_classifier.onnx')
           self.direction_model = ort.InferenceSession('models/direction_model.onnx')
           self.last_prediction = None
           self.prediction_count = 0
       
       def predict(self, features: dict) -> dict:
           # Only predict during trading hours
           if not self.is_trading_time(features):
               return {'regime': 'MARKET_CLOSED', 'tradeable': False}
           
           regime = self.predict_regime(features)
           
           # Only predict direction if regime is tradeable
           if regime in ['TRENDING_UP', 'TRENDING_DOWN']:
               direction = self.predict_direction(features)
               confidence = direction['confidence']
           else:
               direction = {'direction': 'NEUTRAL', 'confidence': 0}
               confidence = 0
           
           return {
               'regime': regime,
               'direction': direction['direction'],
               'confidence': confidence,
               'tradeable': regime in ['TRENDING_UP', 'TRENDING_DOWN'] and confidence > 0.65,
               'timestamp': time.time_ns()
           }

2. Publish to Redis stream 'mft:predictions'

3. REST API on port 8004:
   - GET /health
   - GET /prediction/{instrument} - Latest prediction
   - GET /regime - Current regime
   - GET /stats - Model performance

4. Add to docker-compose.yml
```

**Status:** ⬜ Completed

---

## PHASE 6: STRATEGY ENGINE (Profit-Making Strategies)

> **PREREQUISITE:** Complete Phase 5 (Data + Features + Backtesting + ML)
> **RULE:** Every strategy MUST be backtested with Sharpe > 1.0 before live

### Prompt 6.1: Strategy Framework
```
Create the strategy framework with proper risk controls:

1. Create docker/services/strategy-engine/base_strategy.py:

   from abc import ABC, abstractmethod
   from dataclasses import dataclass
   from typing import Optional, List
   
   @dataclass
   class TradeSetup:
       strategy_id: str
       instrument: str           # NIFTY or BANKNIFTY
       direction: str            # BULLISH or BEARISH
       structure: str            # DEBIT_SPREAD, CREDIT_SPREAD, STRADDLE
       legs: List[dict]          # [{strike, type, action, qty}]
       entry_price: float        # Net debit/credit
       stop_loss: float          # In points or %
       target: float             # In points or %
       max_loss: float           # In ₹
       max_profit: float         # In ₹
       confidence: float         # 0-1
       reason: str
   
   class BaseStrategy(ABC):
       def __init__(self, config: dict):
           self.config = config
           self.position = None
           self.daily_trades = 0
           self.daily_pnl = 0
       
       @abstractmethod
       def check_entry(self, features: dict, prediction: dict) -> Optional[TradeSetup]:
           '''Return TradeSetup if entry conditions met, else None'''
           pass
       
       @abstractmethod  
       def check_exit(self, features: dict, position: dict) -> Optional[str]:
           '''Return exit reason if should exit, else None'''
           pass
       
       def can_trade(self, features: dict) -> bool:
           '''Pre-flight checks before any trade'''
           # Time check
           if features['minutes_since_open'] < 10:  # First 10 mins
               return False
           if features['minutes_to_close'] < 45:    # Last 45 mins
               return False
           
           # Daily limits
           if self.daily_trades >= 3:
               return False
           if self.daily_pnl <= -3000:  # 1.5% of 2L
               return False
           
           # VIX check - don't trade in extreme fear
           if features.get('vix_level', 15) > 25:
               return False
           
           return True

2. Create trade structures:
   
   @dataclass
   class SpreadLeg:
       strike: int
       option_type: str  # CE or PE
       action: str       # BUY or SELL
       quantity: int
       price: float
   
   def create_bull_call_spread(spot: float, strikes: List[int], prices: dict) -> List[SpreadLeg]:
       '''Create bullish debit spread'''
       atm_strike = find_atm_strike(spot, strikes)
       otm_strike = atm_strike + 50  # 50 points OTM for NIFTY
       
       return [
           SpreadLeg(atm_strike, 'CE', 'BUY', 25, prices[f'{atm_strike}CE']),
           SpreadLeg(otm_strike, 'CE', 'SELL', 25, prices[f'{otm_strike}CE'])
       ]

3. Create strategy context:
   
   class StrategyContext:
       def __init__(self, redis_client):
           self.redis = redis_client
       
       def get_features(self, instrument: str) -> dict:
           return json.loads(self.redis.get(f'mft:features:{instrument}'))
       
       def get_prediction(self, instrument: str) -> dict:
           return json.loads(self.redis.get(f'mft:predictions:{instrument}'))
       
       def get_option_chain(self, symbol: str) -> dict:
           return json.loads(self.redis.get(f'mft:optionchain:{symbol}'))
       
       def get_position(self) -> Optional[dict]:
           return json.loads(self.redis.get('mft:position:current'))
```

**Status:** ⬜ Completed

---

### Prompt 6.2: Momentum Breakout Strategy (Debit Spread)
```
Implement momentum breakout using debit spreads:

WHY THIS WORKS: Buy when market is breaking out of a range with confirmation.
Risk is limited to premium paid. Profit potential is spread width - premium.

1. Create docker/services/strategy-engine/momentum_breakout.py:

   class MomentumBreakoutStrategy(BaseStrategy):
       '''
       Trade breakouts from range-bound conditions using debit spreads.
       Win rate target: 45%+
       Risk:Reward: 1:2 minimum
       '''
       
       def check_entry(self, features: dict, prediction: dict) -> Optional[TradeSetup]:
           if not self.can_trade(features):
               return None
           
           # ENTRY CONDITIONS (ALL must be true):
           
           # 1. Range squeeze detected (low ATR, about to expand)
           atr_compression = features.get('atr_compression', 1.0)
           if atr_compression > 0.7:  # ATR must be compressed
               return None
           
           # 2. VIX in normal range (not too fearful, not too complacent)
           vix = features.get('vix_level', 15)
           if vix < 11 or vix > 20:
               return None
           
           # 3. Clear direction signal from ML
           if prediction.get('confidence', 0) < 0.65:
               return None
           
           direction = prediction.get('direction')
           if direction not in ['TRENDING_UP', 'TRENDING_DOWN']:
               return None
           
           # 4. Momentum confirmation
           mom_5 = features.get('momentum_5', 0)
           if direction == 'TRENDING_UP' and mom_5 < 0.1:
               return None
           if direction == 'TRENDING_DOWN' and mom_5 > -0.1:
               return None
           
           # 5. Order flow confirmation
           delta = features.get('cumulative_delta', 0)
           if direction == 'TRENDING_UP' and delta < 0:
               return None
           if direction == 'TRENDING_DOWN' and delta > 0:
               return None
           
           # All conditions met - create trade setup
           spot = features['spot_price']
           is_bullish = direction == 'TRENDING_UP'
           
           return self.create_debit_spread(spot, is_bullish, features)
       
       def create_debit_spread(self, spot: float, is_bullish: bool, features: dict) -> TradeSetup:
           # Get strikes from option chain
           chain = self.context.get_option_chain('NIFTY')
           atm_strike = round(spot / 50) * 50  # Round to nearest 50
           
           if is_bullish:
               # Bull Call Spread: Buy ATM CE, Sell ATM+50 CE
               buy_strike = atm_strike
               sell_strike = atm_strike + 50
               option_type = 'CE'
           else:
               # Bear Put Spread: Buy ATM PE, Sell ATM-50 PE
               buy_strike = atm_strike
               sell_strike = atm_strike - 50
               option_type = 'PE'
           
           buy_price = chain[f'{buy_strike}{option_type}']['ltp']
           sell_price = chain[f'{sell_strike}{option_type}']['ltp']
           
           net_debit = buy_price - sell_price
           max_profit = 50 - net_debit  # Spread width - debit
           max_loss = net_debit
           
           # Position sizing: max loss = 0.3% of capital = ₹600
           lots = min(int(600 / (max_loss * 25)), 2)  # Max 2 lots
           
           return TradeSetup(
               strategy_id='momentum_breakout',
               instrument='NIFTY',
               direction='BULLISH' if is_bullish else 'BEARISH',
               structure='DEBIT_SPREAD',
               legs=[
                   {'strike': buy_strike, 'type': option_type, 'action': 'BUY', 'qty': 25 * lots},
                   {'strike': sell_strike, 'type': option_type, 'action': 'SELL', 'qty': 25 * lots}
               ],
               entry_price=net_debit,
               stop_loss=net_debit * 0.5,        # Exit at 50% loss
               target=max_profit * 0.5,           # Target 50% of max profit
               max_loss=net_debit * 25 * lots,
               max_profit=max_profit * 25 * lots,
               confidence=features.get('confidence', 0.65),
               reason=f"Momentum breakout {'bullish' if is_bullish else 'bearish'}, ATR compressed"
           )
       
       def check_exit(self, features: dict, position: dict) -> Optional[str]:
           # Get current prices
           chain = self.context.get_option_chain('NIFTY')
           current_value = self.calculate_spread_value(position, chain)
           entry_value = position['entry_price']
           
           pnl_pct = (current_value - entry_value) / entry_value
           
           # 1. Target hit (50% of max profit)
           if pnl_pct >= 0.5:
               return 'TARGET_HIT'
           
           # 2. Stop loss (50% of entry)
           if pnl_pct <= -0.5:
               return 'STOP_LOSS'
           
           # 3. Time stop (15 minutes max hold)
           hold_time = (time.time() - position['entry_time']) / 60
           if hold_time >= 15:
               return 'TIME_STOP'
           
           # 4. Momentum reversal
           mom_5 = features.get('momentum_5', 0)
           if position['direction'] == 'BULLISH' and mom_5 < -0.2:
               return 'MOMENTUM_REVERSAL'
           if position['direction'] == 'BEARISH' and mom_5 > 0.2:
               return 'MOMENTUM_REVERSAL'
           
           return None  # Hold position
```

**Status:** ⬜ Completed

---

### Prompt 6.3: Range Trading Strategy (Iron Condor/Credit Spread)
```
Implement range-bound trading using credit spreads:

WHY THIS WORKS: Sell premium when market is range-bound and IV is elevated.
Time decay (theta) works in your favor. 70%+ of options expire worthless.

1. Create docker/services/strategy-engine/range_trading.py:

   class RangeTradingStrategy(BaseStrategy):
       '''
       Sell credit spreads in range-bound, high IV environments.
       Win rate target: 65%+
       Risk:Reward: 2:1 (accept lower reward for higher probability)
       '''
       
       def check_entry(self, features: dict, prediction: dict) -> Optional[TradeSetup]:
           if not self.can_trade(features):
               return None
           
           # ENTRY CONDITIONS for selling premium:
           
           # 1. Range-bound regime (NOT trending)
           regime = prediction.get('regime')
           if regime not in ['RANGE_BOUND']:
               return None
           
           # 2. Elevated IV (more premium to collect)
           iv_rank = features.get('iv_rank', 50)
           if iv_rank < 40:  # IV must be above 40th percentile
               return None
           
           # 3. VIX elevated but not extreme
           vix = features.get('vix_level', 15)
           if vix < 14 or vix > 22:
               return None
           
           # 4. Low momentum (market not moving)
           mom_5 = abs(features.get('momentum_5', 0))
           mom_10 = abs(features.get('momentum_10', 0))
           if mom_5 > 0.15 or mom_10 > 0.25:
               return None
           
           # 5. Balanced PCR (no extreme sentiment)
           pcr = features.get('pcr_oi', 1.0)
           if pcr < 0.7 or pcr > 1.4:
               return None
           
           # All conditions met - sell credit spread
           return self.create_credit_spread(features)
       
       def create_credit_spread(self, features: dict) -> TradeSetup:
           spot = features['spot_price']
           chain = self.context.get_option_chain('NIFTY')
           atm = round(spot / 50) * 50
           
           # Sell OTM Call Spread (bear call spread) - 100 points OTM
           sell_ce_strike = atm + 100
           buy_ce_strike = atm + 150
           
           sell_ce_price = chain[f'{sell_ce_strike}CE']['ltp']
           buy_ce_price = chain[f'{buy_ce_strike}CE']['ltp']
           
           credit = sell_ce_price - buy_ce_price
           max_loss = 50 - credit  # Spread width - credit
           
           # Position sizing: max loss = 0.3% of capital = ₹600
           lots = min(int(600 / (max_loss * 25)), 2)
           
           return TradeSetup(
               strategy_id='range_trading',
               instrument='NIFTY',
               direction='NEUTRAL',
               structure='CREDIT_SPREAD',
               legs=[
                   {'strike': sell_ce_strike, 'type': 'CE', 'action': 'SELL', 'qty': 25 * lots},
                   {'strike': buy_ce_strike, 'type': 'CE', 'action': 'BUY', 'qty': 25 * lots}
               ],
               entry_price=credit,
               stop_loss=credit * 2,              # Stop at 2x credit (100% loss)
               target=credit * 0.5,               # Target 50% of credit
               max_loss=max_loss * 25 * lots,
               max_profit=credit * 25 * lots,
               confidence=0.65,
               reason=f"Range-bound market, IV rank {iv_rank}%, selling CE spread"
           )
       
       def check_exit(self, features: dict, position: dict) -> Optional[str]:
           chain = self.context.get_option_chain('NIFTY')
           current_value = self.calculate_spread_value(position, chain)
           entry_credit = position['entry_price']
           
           # Current P&L (credit spread: profit = entry - current)
           pnl = entry_credit - current_value
           pnl_pct = pnl / entry_credit
           
           # 1. Target: 50% of credit collected
           if pnl_pct >= 0.5:
               return 'TARGET_HIT'
           
           # 2. Stop: 100% loss (spread doubled against us)
           if pnl_pct <= -1.0:
               return 'STOP_LOSS'
           
           # 3. Breakout detected - exit immediately
           mom_5 = features.get('momentum_5', 0)
           if abs(mom_5) > 0.4:
               return 'BREAKOUT_EXIT'
           
           # 4. Time decay target (hold if profitable, exit EOD)
           if features.get('minutes_to_close', 60) < 30 and pnl > 0:
               return 'EOD_PROFIT_TAKE'
           
           return None
```

**Status:** ⬜ Completed

---

### Prompt 6.4: Expiry Day Strategy (Thursday/Wednesday Special)
```
Implement expiry day theta decay strategy:

WHY THIS WORKS: On expiry day, time value decays rapidly. 
ATM options lose 50%+ of value in last 2 hours. Sell premium and let it decay.
NIFTY expires Thursday, BANKNIFTY expires Wednesday.

1. Create docker/services/strategy-engine/expiry_day.py:

   class ExpiryDayStrategy(BaseStrategy):
       '''
       Sell ATM straddle/strangle on expiry day afternoon.
       Time decay accelerates exponentially in last 2-3 hours.
       Win rate target: 60%+
       Must be hedged with OTM options!
       '''
       
       def check_entry(self, features: dict, prediction: dict) -> Optional[TradeSetup]:
           # Only trade on expiry days
           if not self.is_expiry_day():
               return None
           
           if not self.can_trade(features):
               return None
           
           # ENTRY CONDITIONS:
           
           # 1. Time window: 12:30 PM to 2:30 PM (post-lunch, before close)
           mins = features.get('minutes_since_open', 0)
           if mins < 195 or mins > 315:  # 12:30 = 195 mins, 2:30 = 315 mins
               return None
           
           # 2. Range-bound or low momentum
           mom_5 = abs(features.get('momentum_5', 0))
           if mom_5 > 0.2:  # Too much movement
               return None
           
           # 3. VIX not spiking
           vix = features.get('vix_level', 15)
           if vix > 18:
               return None
           
           # 4. ATM straddle premium must be worth it (>30 points for NIFTY)
           chain = self.context.get_option_chain('NIFTY')
           spot = features['spot_price']
           atm = round(spot / 50) * 50
           
           ce_price = chain[f'{atm}CE']['ltp']
           pe_price = chain[f'{atm}PE']['ltp']
           total_premium = ce_price + pe_price
           
           if total_premium < 30:  # Not enough premium
               return None
           
           return self.create_iron_butterfly(spot, atm, chain, total_premium)
       
       def create_iron_butterfly(self, spot, atm, chain, premium) -> TradeSetup:
           '''
           Iron Butterfly: Sell ATM CE + PE, Buy OTM CE + PE for protection
           Max profit = premium collected - hedge cost
           Max loss = wing width - net credit
           '''
           wing_width = 100  # 100 points wings
           
           # Sell ATM
           sell_ce = atm
           sell_pe = atm
           # Buy OTM (protection)
           buy_ce = atm + wing_width
           buy_pe = atm - wing_width
           
           credit = (chain[f'{sell_ce}CE']['ltp'] + chain[f'{sell_pe}PE']['ltp'] -
                    chain[f'{buy_ce}CE']['ltp'] - chain[f'{buy_pe}PE']['ltp'])
           
           max_loss = wing_width - credit
           
           # Position sizing: max 1 lot on expiry day
           lots = 1
           
           return TradeSetup(
               strategy_id='expiry_day',
               instrument='NIFTY',
               direction='NEUTRAL',
               structure='IRON_BUTTERFLY',
               legs=[
                   {'strike': sell_ce, 'type': 'CE', 'action': 'SELL', 'qty': 25},
                   {'strike': sell_pe, 'type': 'PE', 'action': 'SELL', 'qty': 25},
                   {'strike': buy_ce, 'type': 'CE', 'action': 'BUY', 'qty': 25},
                   {'strike': buy_pe, 'type': 'PE', 'action': 'BUY', 'qty': 25},
               ],
               entry_price=credit,
               stop_loss=credit * 1.5,  # Stop at 150% of credit
               target=credit * 0.6,      # Target 60% decay
               max_loss=max_loss * 25,
               max_profit=credit * 25,
               confidence=0.60,
               reason=f"Expiry day theta decay, {credit:.0f} credit collected"
           )
       
       def check_exit(self, features: dict, position: dict) -> Optional[str]:
           # 1. Target hit
           current_value = self.get_position_value(position)
           if current_value <= position['entry_price'] * 0.4:  # 60% decayed
               return 'TARGET_HIT'
           
           # 2. Stop loss
           if current_value >= position['entry_price'] * 1.5:
               return 'STOP_LOSS'
           
           # 3. Time exit: 3:15 PM (mandatory)
           if features.get('minutes_to_close', 60) <= 15:
               return 'EOD_EXIT'
           
           # 4. Breakout - exit immediately
           mom_5 = abs(features.get('momentum_5', 0))
           if mom_5 > 0.4:
               return 'BREAKOUT_EXIT'
           
           return None
       
       def is_expiry_day(self) -> bool:
           today = datetime.now()
           # NIFTY: Thursday, BANKNIFTY: Wednesday
           # Check if it's a trading holiday too
           return today.weekday() == 3  # Thursday for NIFTY
```

**Status:** ⬜ Completed

---

### Prompt 6.5: Strategy Engine Service
```
Create the Strategy Engine microservice that orchestrates all strategies:

1. Create docker/services/strategy-engine/strategy_engine.py:

   class StrategyEngine:
       def __init__(self):
           self.strategies = {
               'momentum_breakout': MomentumBreakoutStrategy(config),
               'range_trading': RangeTradingStrategy(config),
               'expiry_day': ExpiryDayStrategy(config)
           }
           self.enabled_strategies = set()
           self.current_position = None
           self.daily_stats = {'trades': 0, 'pnl': 0, 'wins': 0, 'losses': 0}
       
       async def run(self):
           '''Main loop - runs on each feature update'''
           async for message in self.redis.xread('mft:features'):
               features = json.loads(message['data'])
               prediction = await self.get_prediction(features['instrument_token'])
               
               # Check if we should exit current position
               if self.current_position:
                   exit_signal = self.check_exits(features, prediction)
                   if exit_signal:
                       await self.execute_exit(exit_signal)
                       continue
               
               # Check for new entry (only if no position)
               if not self.current_position:
                   entry_signal = self.check_entries(features, prediction)
                   if entry_signal:
                       await self.publish_signal(entry_signal)
       
       def check_entries(self, features, prediction) -> Optional[TradeSetup]:
           '''Check all enabled strategies for entry signals'''
           for name, strategy in self.strategies.items():
               if name not in self.enabled_strategies:
                   continue
               
               setup = strategy.check_entry(features, prediction)
               if setup:
                   log_info(f"Entry signal from {name}: {setup.reason}")
                   return setup
           
           return None
       
       def check_exits(self, features, prediction) -> Optional[str]:
           '''Check current position for exit signals'''
           strategy_id = self.current_position['strategy_id']
           strategy = self.strategies[strategy_id]
           
           return strategy.check_exit(features, self.current_position)

2. Create REST API endpoints (port 8005):
   - GET /health
   - GET /stats - Daily P&L, trades, win rate
   - GET /strategies - List strategies with enabled status
   - POST /strategies/{id}/enable - Enable strategy
   - POST /strategies/{id}/disable - Disable strategy
   - GET /position - Current position details
   - GET /signals/history - Past signals

3. Add to docker-compose.yml:
   strategy-engine:
     build:
       context: ./docker/services/strategy-engine
       dockerfile: Dockerfile
     image: mft/strategy-engine:latest
     container_name: mft-strategy-engine
     ports:
       - "8005:8005"
     environment:
       REDIS_HOST: redis-master
       REDIS_PORT: 6379
     depends_on:
       - redis-master
       - feature-engine
       - prediction-engine
```

**Status:** ⬜ Completed

---

## PHASE 7: RISK MANAGEMENT

### Prompt 7.1: Pre-Trade Risk Checks
```
Create pre-trade risk validation (Python):

CONTEXT:
- Signals come from 'mft:signals' Redis stream
- Risk config in config/risk_config.yaml
- Kite API for margin queries
- All checks must complete in <10ms

1. Create docker/services/risk-engine/pre_trade_checks.py:

   Implement validation checklist (ALL must pass):
   
   a) Max Loss Check:
      - Per trade max loss < 0.3% of capital (from risk_config.yaml)
      - Calculate from spread width + slippage estimate
   
   b) Liquidity Check (from features):
      - bid_ask_spread < 2% of option price
      - Use order_imbalance to gauge depth
      - Order size < 10% of estimated liquidity
   
   c) Slippage Estimate:
      - Expected slippage < 10% of spread value
      - Use historical bid_ask_spread data
   
   d) Margin Check (via Kite API):
      - kite.margins() to get available margin
      - Total margin usage < 40% of capital
   
   e) Position Limits (from Redis 'mft:positions'):
      - Max open positions: 1 (from trading_config.yaml)
      - Max trades per day: 3
      - No existing position in same underlying
   
   f) Time Window Check (from features):
      - minutes_since_open > 5 (after 09:20)
      - minutes_to_close > 45 (before 14:45)
   
   g) Regime Validation (from predictions):
      - regime != 'CHOPPY_NO_TRADE'
      - regime allows the specific strategy

2. Return detailed RiskCheckResult:
   @dataclass
   class RiskCheckResult:
       approved: bool
       checks_passed: List[str]
       checks_failed: List[str]
       rejection_reasons: List[str]
       estimated_margin: float
       max_loss: float

3. Log all validation results to 'mft:risk:logs' stream
```

**Status:** ✅ Completed
- Created `docker/services/risk-engine/pre_trade_checks.py`
- Implemented all 7 pre-trade risk checks:
  - Max Loss Check (0.3% of capital limit)
  - Liquidity Check (bid-ask spread, order imbalance)
  - Slippage Estimate (<15% of trade value)
  - Margin Check (<40% of capital)
  - Position Limits (max 1 position, 3 trades/day)
  - Time Window Check (09:20-14:45)
  - Regime Validation (strategy-regime compatibility)
- Added REST API (FastAPI) on port 8011
- Added 22 unit tests in `tests/python/test_risk/test_pre_trade_checks.py`

---

### Prompt 7.2: Real-Time Risk Monitoring
```
Create real-time risk monitoring:

1. Create src/risk/position_monitor.h and .cpp:
   - Track all open positions
   - Real-time P&L calculation (MTM)
   - Portfolio Greeks aggregation

2. Create src/risk/greek_limits.h and .cpp:
   - Net Delta limit: ±50
   - Net Gamma limit: ±10
   - Net Vega limit: ±100
   - Alert when approaching limits

3. Create src/risk/exposure_monitor.h and .cpp:
   - Gross notional exposure
   - Net exposure by underlying
   - Margin utilization tracking

4. Create src/risk/pnl_tracker.h and .cpp:
   - Realized P&L
   - Unrealized P&L
   - Daily P&L curve
   - Per-position P&L

5. Publish risk metrics to Redis for dashboard
```

**Status:** ✅ Completed
- Created `docker/services/risk-engine/position_monitor.py`
- Implemented:
  - PositionMonitor: Real-time position tracking and P&L calculation
  - GreeksCalculator: Black-Scholes Greeks calculation
  - ExposureMonitor: Gross/net exposure tracking
  - PnLTracker: Realized/unrealized P&L with statistics
- Greek limit checks (Delta ±50, Gamma ±10, Vega ±100)
- REST API (FastAPI) on port 8012
- Added 21 unit tests in `tests/python/test_risk/test_position_monitor.py`
- Added Dockerfile and requirements.txt
- Added risk-engine to docker-compose.yml

---

### Prompt 7.3: Kill Switches
```
Implement kill switch logic:

1. Create src/risk/kill_switch.h and .cpp:

   Kill Switch Triggers:
   
   a) DAILY_LOSS_LIMIT:
      - Trigger: daily_loss > 1.5% of capital
      - Action: Flatten all positions, disable trading for day
      - Alert: HIGH PRIORITY
   
   b) CONSECUTIVE_LOSS:
      - Trigger: 3 or more consecutive losses
      - Action: Pause trading for 30 minutes
      - Action: Reduce position size by 50%
   
   c) API_HEALTH:
      - Trigger: API latency > 500ms OR disconnected
      - Action: No new trades
      - Action: Monitor existing positions only
   
   d) IV_SPIKE:
      - Trigger: IV change > 20% in 5 minutes
      - Action: No new trades
      - Action: Review existing positions
   
   e) END_OF_DAY:
      - Trigger: Time = 15:15
      - Action: Force exit all positions
      - No exceptions

2. Implement state machine for kill switch states
3. Implement manual override (emergency stop)
4. Create recovery procedures for each kill switch

5. Log all kill switch activations to audit_log
```

**Status:** ✅ Completed
- Created `docker/services/risk-engine/kill_switch.py`
- Implemented 6 kill switch types:
  - DAILY_LOSS_LIMIT (1.5% capital → flatten + disable)
  - CONSECUTIVE_LOSS (3 losses → pause 30min + reduce 50%)
  - API_HEALTH (latency >500ms or disconnect → no new trades)
  - IV_SPIKE (>20% in 5min → no new trades)
  - END_OF_DAY (15:15 → force exit all)
  - EMERGENCY_STOP (manual → flatten + disable)
- State machine for transitions (INACTIVE/TRIGGERED/RECOVERING)
- Recovery procedures per switch type
- Event logging to Redis stream
- REST API on port 8013
- Added 28 tests in `tests/python/test_risk/test_kill_switch.py`

---

### Prompt 7.4: Risk Engine Service
```
Create the Risk Engine microservice:

1. Create src/risk/risk_engine.h and .cpp:
   - Main service class
   - Subscribe to trade signals
   - Run pre-trade validation
   - Monitor positions in real-time
   - Manage kill switches

2. Create REST API endpoints:
   - GET /health
   - POST /validate - Validate a trade (returns approval/rejection)
   - GET /metrics - Get current risk metrics
   - GET /positions - Get monitored positions
   - POST /killswitch/activate - Manual kill switch
   - POST /killswitch/reset - Reset kill switch (with auth)
   - GET /killswitch/status - Current kill switch states

3. Create Dockerfile and add to docker-compose.yml

4. Integrate with Telegram for alerts

Port: 8007
```

**Status:** ✅ Completed
- Created `docker/services/risk-engine/risk_engine.py` - Unified risk management service
- Orchestrates: Pre-trade validation, Position monitoring, Kill switches, Telegram alerts
- Subscribes to `mft:signals` Redis stream for real-time validation
- REST API endpoints:
  - `GET /health` - Health check
  - `POST /validate` - Validate trade signal
  - `GET /metrics` - Full risk metrics
  - `GET /positions` - Monitored positions
  - `POST /killswitch/activate` - Manual emergency stop (auth required)
  - `POST /killswitch/reset` - Reset kill switch (auth required)
  - `GET /killswitch/status` - Current states
  - `GET /greeks` - Portfolio Greeks
  - `GET /exposure` - Exposure breakdown
  - `GET /pnl` - P&L summary
- Telegram alerting for kill switches and rejections
- Admin auth for sensitive endpoints
- Updated Dockerfile to use unified service on port 8007
- Added 17 tests in `tests/python/test_risk/test_risk_engine.py`
- Total risk engine tests: 88

---

## PHASE 8: ORDER MANAGEMENT

### Prompt 8.1: Order Data Structures
```
Create order management data structures:

1. Create src/oms/order.h:
   
   enum class OrderStatus {
       PENDING,        // Created, not sent
       SENT,          // Sent to broker
       ACKNOWLEDGED,  // Broker acknowledged
       PARTIAL,       // Partially filled
       FILLED,        // Fully filled
       REJECTED,      // Rejected by broker
       CANCELLED,     // Cancelled
       EXPIRED        // Expired (GTC/GTD)
   };
   
   enum class OrderType {
       LIMIT,         // Only LIMIT allowed
   };
   
   enum class OrderSide {
       BUY,
       SELL
   };
   
   struct Order {
       std::string order_id;      // Internal ID
       std::string broker_order_id; // Zerodha order ID
       std::string instrument;
       OrderSide side;
       OrderType type;
       int quantity;
       double price;
       OrderStatus status;
       int filled_quantity;
       double average_price;
       std::string rejection_reason;
       uint64_t created_at;
       uint64_t updated_at;
   };

2. Create src/oms/spread_order.h:
   - Group multiple legs
   - Track spread P&L
   - Handle leg sequencing
```

**Status:** ✅ Completed
- Created `docker/services/order-engine/order.py` with comprehensive order data structures:
  - `Order` dataclass: Single order with status tracking, fill updates, slippage calculation
  - `SpreadOrder` dataclass: Multi-leg order with execution sequencing
  - `SpreadLeg` dataclass: Individual spread leg with order linkage
  - `SpreadBuilder` factory: Creates Bull Call, Bear Put, Iron Condor, Straddle spreads
  - Enums: `OrderStatus`, `OrderType`, `OrderSide`, `ProductType`, `Exchange`, `SpreadOrderStatus`, `LegType`
- Features:
  - Kite API parameter conversion (`to_kite_params()`)
  - Status lifecycle management
  - Fill rate and slippage calculation
  - Hedge-first execution sequencing
  - Max profit/loss tracking
- Added 43 tests in `tests/python/test_oms/test_order.py`

---

### Prompt 8.2: Order Lifecycle Management
```
Create order lifecycle management:

1. Create src/oms/order_manager.h and .cpp:
   - Create orders
   - Track order state transitions
   - Handle order updates from broker
   - Persist orders to database

2. Implement order validation:
   - Validate instrument exists
   - Validate quantity (lot size multiples)
   - Validate price (within reasonable range)

3. Implement spread order sequencing:
   - Place HEDGE leg first (protective)
   - Wait for confirmation
   - Place PRIMARY leg
   - If primary fails, unwind hedge

4. Implement partial fill handling:
   - If partial > 60%, complete fill
   - If partial < 60% and timeout, cancel all
   - Track average fill price

5. Implement timeout handling:
   - Order timeout: 30 seconds
   - Cancel if not filled
```

**Status:** ⬜ Completed

---

### Prompt 8.3: Execution Algorithms
```
Create execution algorithms:

1. Create src/oms/execution_algo.h and .cpp:

   a) AGGRESSIVE (for exits/emergency):
      - Hit best bid/ask immediately
      - Allow crossing spread
      - Priority: speed over price
   
   b) PASSIVE (for entries):
      - Post at mid-point
      - Wait up to 5 seconds
      - Improve price if not filled
      - Cancel if price moves away
   
   c) SMART (adaptive):
      - Start passive
      - Turn aggressive if urgent
      - Based on market conditions

2. Implement slippage control:
   - Pre-trade slippage estimate
   - Post-trade slippage recording
   - Abort if slippage > 2x estimate

3. Create execution statistics tracking:
   - Fill rate
   - Average slippage
   - Execution time
```

**Status:** ⬜ Completed
---

### Prompt 8.4: OMS Service
```
Create the Order Management System microservice:

1. Create src/oms/oms_service.h and .cpp:
   - Main service class
   - Receive validated signals from Risk Engine
   - Execute orders via Broker Adapter
   - Track order lifecycle
   - Handle order events

2. Create REST API endpoints:
   - GET /health
   - POST /orders - Place new order
   - GET /orders/{id} - Get order status
   - PUT /orders/{id} - Modify order
   - DELETE /orders/{id} - Cancel order
   - GET /orders/active - List active orders
   - GET /orders/history - Order history

3. Implement order audit trail
   - Log every state change
   - Store in audit_log table

4. Create Dockerfile and add to docker-compose.yml

Port: 8006
```

**Status:** ⬜ Completed

---

### Prompt 8.5: Broker Adapter Service
```
Create the Broker Adapter microservice:

1. Create src/broker/broker_adapter.h and .cpp:
   - Thin wrapper around Kite API
   - Handle authentication
   - Order routing
   - Position queries

2. Create src/broker/order_executor.h and .cpp:
   - Implement place_order()
   - Implement modify_order()
   - Implement cancel_order()
   - Handle rate limiting
   - Handle API errors

3. Create REST API endpoints:
   - GET /health
   - POST /orders/place - Place via Zerodha
   - POST /orders/modify - Modify order
   - POST /orders/cancel - Cancel order
   - GET /positions - Get positions from Zerodha
   - GET /margins - Get margins from Zerodha

4. Add request/response logging

5. Create Dockerfile and add to docker-compose.yml

Port: 8010
```

**Status:** ⬜ Completed.

---

## PHASE 9: POSITION SIZING

### Prompt 9.1: Position Sizing Engine
```
Create position sizing logic:

1. Create src/position/position_sizer.h and .cpp:

   Base Calculation:
   - max_loss = capital × 0.003 (0.3%)
   - For debit spread: max_loss_per_lot = premium_paid
   - For credit spread: max_loss_per_lot = width - credit
   - lots = floor(max_loss / max_loss_per_lot)

2. Implement adjustments:
   
   a) Volatility Adjustment:
      - If IV_percentile > 70: lots = lots × 0.5
   
   b) Consecutive Loss Adjustment:
      - If consecutive_losses >= 2: lots = lots × 0.5
   
   c) Liquidity Adjustment:
      - lots = min(lots, available_liquidity / 10)

3. Implement margin calculator:
   - Calculate span margin for options
   - Verify margin availability

4. Hard constraints:
   - Minimum: 1 lot
   - Maximum: Based on capital
   - NO pyramiding
   - NO averaging
```

**Status:** ⬜ Completed

---

### Prompt 9.2: Position Sizing Service
```
Create Position Sizing microservice:

1. Create src/position/position_service.h and .cpp:
   - Main service class
   - Calculate position size for signals
   - Track position count

2. Create REST API endpoints:
   - GET /health
   - POST /calculate - Calculate position size for trade
   - GET /margin/{instrument} - Get margin requirement
   - GET /constraints - Get current constraints

3. Create Dockerfile and add to docker-compose.yml

Port: 8008
```
r
**Status:** ⬜ Completed

---

## PHASE 10: MONITORING & OBSERVABILITY

### Prompt 10.1: Prometheus Metrics
```
Create metrics collection:

1. Create src/monitoring/metrics_exporter.h and .cpp:
   - Use prometheus-cpp library
   - Counter: orders_total, trades_total, signals_total
   - Gauge: open_positions, unrealized_pnl, margin_used
   - Histogram: order_latency, fill_latency, slippage

2. Add metrics to all services:
   - Request count
   - Request latency
   - Error count
   - Queue depths

3. Create /metrics endpoint on each service

4. Configure Prometheus to scrape all services

5. Create alerting rules in prometheus/alerts.yml:
   - High error rate
   - Service down
   - High latency
   - Kill switch activated
```

**Status:** ⬜ Completed

---

### Prompt 10.2: Grafana Dashboards
```
Create Grafana dashboards:

1. Create docker/monitoring/grafana/dashboards/:

   a) trading_overview.json:
      - Today's P&L curve
      - Open positions
      - Recent trades table
      - Risk utilization gauge
      - Kill switch status
   
   b) system_health.json:
      - Service status (up/down)
      - API connectivity
      - Data freshness
      - Error rates
      - Latency percentiles
   
   c) strategy_performance.json:
      - Per-strategy P&L
      - Win/loss distribution
      - Signal accuracy
      - Holding time analysis

2. Configure Grafana datasources

3. Set up dashboard provisioning
```

**Status:** ⬜ Completed

---

### Prompt 10.3: Alerting & Notifications
```
Create alerting system:

1. Create src/monitoring/alerter.h and .cpp:
   - Alert severity levels (INFO, WARNING, CRITICAL)
   - Alert routing
   - Alert throttling (no spam)

2. Create src/monitoring/telegram_bot.h and .cpp:
   - Telegram Bot API integration
   - Send alerts to configured chat
   - Support message formatting

3. Alert types:
   - TRADE_ENTRY: New trade entered
   - TRADE_EXIT: Trade exited
   - KILL_SWITCH: Kill switch activated
   - RISK_BREACH: Risk limit breached
   - API_ERROR: Broker API error
   - SYSTEM_ERROR: Service error

4. Create Monitoring Service (Python):
   - Aggregate alerts from all services
   - Send to Telegram

Port: 8011
```

**Status:** ⬜ Completed

---

## PHASE 11: EXTERNAL DATA

### Prompt 11.1: External Data Client
```
Create External Data Client service (Python):

1. Create src/external/nse_scraper.py:
   - Scrape NSE website for option chain
   - Get FII/DII data
   - Parse and normalize data

2. Create src/external/economic_calendar.py:
   - Track important events
   - RBI announcements
   - Expiry dates
   - US Fed events

3. Create REST API endpoints:
   - GET /health
   - GET /fii-dii - FII/DII data
   - GET /calendar - Economic calendar
   - GET /option-chain/{symbol} - Live option chain

4. Implement caching in Redis

5. Create Dockerfile and add to docker-compose.yml

Port: 8009
```

**Status:** ⬜ Completed

---

## PHASE 12: TESTING INFRASTRUCTURE

### Prompt 12.1: Data Replay System
```
Create data replay system for testing:

1. Create scripts/replay.py:
   - Load historical data from TimescaleDB
   - Publish to Redis Streams (same format as live)
   - Support speed control (1x, 10x, 100x)
   - Support date range selection
   - Support pause/resume/seek

2. Create src/testing/replay_publisher.h and .cpp:
   - C++ version for faster replay
   - Same functionality as Python version

3. Create replay configuration:
   - Source (timescaledb/csv/parquet)
   - Date range
   - Speed
   - Instruments
```

**Status:** ⬜ Completed

---

### Prompt 12.2: Market Simulator
```
Create market data simulator:

1. Create scripts/simulate.py:
   - Generate synthetic market data
   - Support scenarios: normal, volatile, trending
   - Price model: GBM with jumps
   - Options chain generation

2. Create src/testing/market_simulator.h and .cpp:
   - C++ simulator for performance
   - Realistic bid-ask spreads
   - Volume patterns
   - OI changes
```

**Status:** ⬜ Completed

---

### Prompt 12.3: Paper Trading System
```
Create paper trading system:

1. Create src/testing/paper_executor.h and .cpp:
   - Simulated order execution
   - Realistic fill simulation
   - Slippage modeling
   - Partial fill simulation

2. Create src/testing/virtual_portfolio.h and .cpp:
   - Track virtual positions
   - Calculate virtual P&L
   - Mark-to-market using live prices

3. Create paper trading dashboard endpoints:
   - GET /paper/portfolio
   - GET /paper/trades
   - GET /paper/pnl
```

**Status:** ⬜ Completed

---

### Prompt 12.4: Backtest Service
```
Create backtest service:

1. Create src/backtest/backtest_engine.py:
   - Event-driven backtest
   - Load historical data
   - Run strategies
   - Simulate execution with slippage
   - Generate performance report

2. Create performance metrics:
   - Total return
   - Win rate
   - Profit factor
   - Max drawdown
   - Sharpe ratio
   - Sortino ratio

3. Create REST API endpoints:
   - POST /backtest/run
   - GET /backtest/{id}/status
   - GET /backtest/{id}/results

Port: 8012
```

**Status:** ⬜ Completed

---

## PHASE 13: INTEGRATION & DEPLOYMENT

### Prompt 13.1: API Gateway Setup
```
Create API Gateway with Traefik:

1. Create docker/traefik/traefik.yml:
   - Entry points
   - Providers (Docker)
   - API dashboard

2. Create docker/traefik/dynamic.yml:
   - Routes to all services
   - Rate limiting
   - Circuit breaker
   - Health checks

3. Update docker-compose.yml:
   - Add Traefik service
   - Configure labels on all services

4. Add authentication (optional):
   - JWT validation
   - API key validation
```

**Status:** ⬜ Completed

---

### Prompt 13.2: Full Docker Compose
```
Create complete docker-compose.yml with all services:

1. Update docker-compose.yml to include ALL services:
   - All database clusters
   - All trading services
   - All monitoring services
   - API Gateway
   - Proper dependencies
   - Health checks
   - Resource limits

2. Create docker-compose.override.yml for development

3. Create docker-compose.prod.yml for production

4. Create .env.example with all environment variables

5. Test full system startup
```

**Status:** ⬜ Completed

---

### Prompt 13.3: Integration Tests
```
Create integration tests:

1. Create tests/integration/test_market_data_flow.py:
   - Test data from gateway to order book

2. Create tests/integration/test_signal_to_order.py:
   - Test signal generation to order placement

3. Create tests/integration/test_risk_validation.py:
   - Test all risk checks

4. Create tests/integration/test_killswitch.py:
   - Test kill switch triggers

5. Create tests/integration/test_failover.py:
   - Test database failover
   - Test service restart recovery

6. Create test runner script
```

**Status:** ⬜ Not Started

---

### Prompt 13.4: Data Collection Scripts
```
Create data collection infrastructure:

1. Create scripts/data_collector.py:
   - Collect live market data during market hours
   - Store in TimescaleDB
   - Run as scheduled job

2. Create scripts/export_data.py:
   - Export data to CSV/Parquet
   - For offline analysis

3. Create scripts/validate_data.py:
   - Check data quality
   - Find gaps
   - Report issues

4. Create scheduled task configuration:
   - Windows Task Scheduler
   - Or cron on Linux
```

**Status:** ⬜ Completed

---

## PHASE 14: FINAL STEPS

### Prompt 14.1: Documentation
```
Create comprehensive documentation:

1. Update README.md with:
   - Quick start guide
   - Architecture overview
   - Configuration guide

2. Create docs/api.md:
   - All API endpoints
   - Request/response examples
   - Error codes

3. Create docs/deployment.md:
   - Deployment steps
   - Configuration checklist
   - Troubleshooting guide

4. Create docs/operations.md:
   - Daily operations
   - Monitoring guide
   - Incident response
```

**Status:** ⬜ Completed

---

### Prompt 14.2: Go-Live Checklist
```
Create go-live preparation:

1. Create scripts/pre_live_check.py:
   - Verify all services running
   - Verify database connectivity
   - Verify broker API connection
   - Verify risk limits configured
   - Verify kill switches tested
   - Verify alerts working

2. Create config/production_config.yaml:
   - Production settings
   - Real credentials location
   - Production risk limits

3. Create runbook for going live:
   - Step-by-step procedure
   - Rollback plan
   - Emergency contacts
```

**Status:** ⬜ Completed

---

## PHASE 5.6: ML Model Improvements (CRITICAL - Current Models Underperforming)

> **ISSUE IDENTIFIED:** Current regime classifier only 12% accurate on trending markets!
> Direction model has NEGATIVE Sharpe (-2.69) - worse than random.
> These models MUST be fixed before live trading.

### Prompt 5.6.1: Advanced Feature Engineering for Better Predictions
```
Enhance feature engineering for ML models - current features miss market microstructure:

WHY: Current models predict RANGE_BOUND 97% of the time, missing all profits.
Need better features to detect trends BEFORE they happen.

1. Create ml/features/microstructure_features.py:
   
   class MicrostructureFeatures:
       """High-frequency features that predict short-term moves"""
       
       def calc_order_flow_imbalance(self, trades: List[Trade]) -> float:
           """Buy vs sell volume imbalance - leads price moves"""
           buy_vol = sum(t.qty for t in trades if t.is_buy)
           sell_vol = sum(t.qty for t in trades if not t.is_buy)
           return (buy_vol - sell_vol) / (buy_vol + sell_vol + 1e-8)
       
       def calc_trade_flow_toxicity(self, trades: List[Trade]) -> float:
           """VPIN-like metric - high toxicity = big move coming"""
           # Volume-synchronized probability of informed trading
           buckets = self.bucket_trades(trades)
           return np.std([b['imbalance'] for b in buckets])
       
       def calc_price_impact(self, trades: List[Trade]) -> float:
           """How much each trade moves price - liquidity measure"""
           impacts = [abs(t.price_change) / t.qty for t in trades]
           return np.mean(impacts[-20:])
       
       def calc_spread_dynamics(self, quotes: List[Quote]) -> dict:
           """Bid-ask spread patterns"""
           spreads = [q.ask - q.bid for q in quotes]
           return {
               'spread_mean': np.mean(spreads),
               'spread_std': np.std(spreads),
               'spread_trend': spreads[-1] - spreads[-10],  # Widening = volatility coming
           }
       
       def calc_quote_imbalance(self, quotes: List[Quote]) -> float:
           """Size imbalance at best bid/ask"""
           return (quotes[-1].bid_qty - quotes[-1].ask_qty) / \
                  (quotes[-1].bid_qty + quotes[-1].ask_qty)

2. Create ml/features/options_flow_features.py:
   
   class OptionsFlowFeatures:
       """Options order flow predicts underlying moves"""
       
       def calc_unusual_options_activity(self, chain: Dict) -> dict:
           """Detect smart money options flow"""
           return {
               'call_vol_ratio': self.call_volume / self.avg_call_volume,
               'put_vol_ratio': self.put_volume / self.avg_put_volume,
               'large_trades_direction': self.large_trade_imbalance,
               'sweep_count': self.count_sweeps(),  # Aggressive orders
           }
       
       def calc_gamma_exposure(self, chain: Dict, spot: float) -> float:
           """Market maker gamma - predicts pinning/acceleration"""
           total_gex = 0
           for strike, data in chain.items():
               call_gamma = data['call_oi'] * data['call_gamma']
               put_gamma = data['put_oi'] * data['put_gamma']
               total_gex += (call_gamma - put_gamma) * 100 * spot
           return total_gex
       
       def calc_max_pain(self, chain: Dict) -> float:
           """Strike where most options expire worthless"""
           # Strong magnet on expiry days
           pass
       
       def calc_iv_surface_slope(self, chain: Dict) -> dict:
           """IV term structure and skew"""
           return {
               'put_skew': self.calc_25d_put_iv / self.calc_atm_iv,
               'call_skew': self.calc_25d_call_iv / self.calc_atm_iv,
               'term_structure': self.front_iv / self.back_iv,
           }

3. Create ml/features/technical_patterns.py:
   
   class TechnicalPatterns:
       """Pattern recognition that actually works for intraday"""
       
       def detect_support_resistance(self, prices: List[float], lookback: int = 50):
           """Find S/R levels from order flow clustering"""
           # Use kernel density estimation, not simple pivot points
           from scipy.stats import gaussian_kde
           kde = gaussian_kde(prices[-lookback:])
           # Find modes - these are S/R levels
           pass
       
       def detect_opening_range_breakout(self, prices: List[float], orb_window: int = 15):
           """ORB is one of few patterns that work intraday"""
           orb_high = max(prices[:orb_window])
           orb_low = min(prices[:orb_window])
           current = prices[-1]
           return {
               'orb_high': orb_high,
               'orb_low': orb_low,
               'breakout_up': current > orb_high,
               'breakout_down': current < orb_low,
               'range_position': (current - orb_low) / (orb_high - orb_low),
           }
       
       def detect_volume_profile(self, prices: List, volumes: List) -> dict:
           """Volume at price - POC, VAH, VAL"""
           # Point of Control predicts reversion
           pass

4. Update feature vector (total 80+ features now):
   - Microstructure: 10 features
   - Options Flow: 8 features  
   - Technical Patterns: 7 features
   - Existing: 55 features
```

**Status:** ⬜ Completed

---

### Prompt 5.6.2: Improved Regime Classification with Deep Learning
```
Replace XGBoost regime classifier with better architecture:

WHY: XGBoost classifies 97% as RANGE_BOUND because it's the majority class.
Need model that can detect trending regimes even when rare.

1. Create ml/models/regime_lstm.py:
   
   import torch
   import torch.nn as nn
   
   class RegimeLSTM(nn.Module):
       """
       LSTM for regime classification - captures temporal patterns.
       Regime detection needs SEQUENCE understanding, not point-in-time.
       """
       def __init__(self, input_size=80, hidden_size=128, num_layers=2, num_classes=4):
           super().__init__()
           self.lstm = nn.LSTM(input_size, hidden_size, num_layers, 
                               batch_first=True, dropout=0.3, bidirectional=True)
           self.attention = nn.MultiheadAttention(hidden_size * 2, num_heads=8)
           self.fc = nn.Sequential(
               nn.Linear(hidden_size * 2, 64),
               nn.ReLU(),
               nn.Dropout(0.3),
               nn.Linear(64, num_classes)
           )
       
       def forward(self, x):
           # x shape: (batch, seq_len, features)
           lstm_out, _ = self.lstm(x)
           # Self-attention over time steps
           attn_out, _ = self.attention(lstm_out, lstm_out, lstm_out)
           # Use last hidden state
           out = self.fc(attn_out[:, -1, :])
           return out

2. Create ml/models/regime_transformer.py:
   
   class RegimeTransformer(nn.Module):
       """
       Transformer for regime - attention captures long-range dependencies.
       Better than LSTM for detecting regime transitions.
       """
       def __init__(self, input_size=80, d_model=128, nhead=8, num_layers=4):
           super().__init__()
           self.embedding = nn.Linear(input_size, d_model)
           self.pos_encoding = PositionalEncoding(d_model)
           encoder_layer = nn.TransformerEncoderLayer(d_model, nhead, dim_feedforward=512)
           self.transformer = nn.TransformerEncoder(encoder_layer, num_layers)
           self.fc = nn.Linear(d_model, 4)
       
       def forward(self, x):
           x = self.embedding(x)
           x = self.pos_encoding(x)
           x = self.transformer(x)
           return self.fc(x[:, -1, :])

3. Create ml/models/ensemble_regime.py:
   
   class EnsembleRegimeClassifier:
       """
       Ensemble of multiple models - more robust than single model.
       Each model votes, use soft voting with calibration.
       """
       def __init__(self):
           self.models = {
               'xgboost': XGBClassifier(scale_pos_weight=10),  # Weight rare classes
               'lstm': RegimeLSTM(),
               'transformer': RegimeTransformer(),
               'random_forest': RandomForestClassifier(class_weight='balanced'),
           }
           self.calibrator = CalibratedClassifierCV()
       
       def fit(self, X, y):
           for name, model in self.models.items():
               print(f"Training {name}...")
               model.fit(X, y)
           # Calibrate probabilities
           self.calibrator.fit(self.predict_proba(X), y)
       
       def predict_proba(self, X) -> np.ndarray:
           """Soft voting with probability calibration"""
           probas = []
           for model in self.models.values():
               probas.append(model.predict_proba(X))
           return np.mean(probas, axis=0)

4. Training improvements:
   
   # Use SMOTE for minority class oversampling
   from imblearn.over_sampling import SMOTE
   smote = SMOTE(sampling_strategy='minority')
   X_resampled, y_resampled = smote.fit_resample(X, y)
   
   # Use focal loss for class imbalance
   class FocalLoss(nn.Module):
       def __init__(self, gamma=2, alpha=None):
           super().__init__()
           self.gamma = gamma
           self.alpha = alpha  # Per-class weights
       
       def forward(self, inputs, targets):
           ce_loss = F.cross_entropy(inputs, targets, reduction='none')
           pt = torch.exp(-ce_loss)
           focal_loss = (1 - pt) ** self.gamma * ce_loss
           return focal_loss.mean()
   
   # Use proper time-series cross-validation
   from sklearn.model_selection import TimeSeriesSplit
   tscv = TimeSeriesSplit(n_splits=5, gap=10)  # Gap prevents look-ahead

5. Validation metrics that matter for trading:
   
   def trading_metrics(y_true, y_pred, returns):
       """Evaluate if predictions would be profitable"""
       # Precision on TRENDING is what matters, not accuracy
       trending_mask = y_true.isin(['TRENDING_UP', 'TRENDING_DOWN'])
       trending_precision = precision_score(
           y_true[trending_mask], 
           y_pred[trending_mask], 
           average='weighted'
       )
       
       # Simulate trades
       signals = np.where(y_pred == 'TRENDING_UP', 1, 
                         np.where(y_pred == 'TRENDING_DOWN', -1, 0))
       pnl = (signals * returns).cumsum()
       sharpe = pnl.mean() / pnl.std() * np.sqrt(252)
       
       return {
           'trending_precision': trending_precision,
           'simulated_sharpe': sharpe,
           'max_drawdown': calc_max_drawdown(pnl),
       }
```

**Status:** ⬜ Completed

---

### Prompt 5.6.3: Reinforcement Learning for Strategy Selection
```
Create RL agent for dynamic strategy selection:

WHY: Different market regimes need different strategies.
Static rules don't adapt. RL learns optimal policy from data.

1. Create ml/models/strategy_rl.py:
   
   import gymnasium as gym
   from stable_baselines3 import PPO, A2C
   
   class TradingEnv(gym.Env):
       """
       Custom trading environment for RL.
       State: market features + current position
       Action: which strategy to use (or no trade)
       Reward: P&L adjusted for risk
       """
       
       def __init__(self, data, strategies):
           super().__init__()
           self.data = data
           self.strategies = strategies
           
           # State: 80 features + position info
           self.observation_space = gym.spaces.Box(
               low=-np.inf, high=np.inf, shape=(85,)
           )
           
           # Actions: 0=hold, 1-13=activate strategy
           self.action_space = gym.spaces.Discrete(14)
           
           self.reset()
       
       def step(self, action):
           # Execute action
           if action == 0:  # Hold/No trade
               reward = 0
           else:
               strategy = self.strategies[action - 1]
               trade_result = self._execute_strategy(strategy)
               reward = self._calculate_reward(trade_result)
           
           # Move to next timestep
           self.current_step += 1
           done = self.current_step >= len(self.data)
           
           return self._get_obs(), reward, done, False, {}
       
       def _calculate_reward(self, trade_result):
           """Risk-adjusted reward"""
           pnl = trade_result['pnl']
           # Penalize large drawdowns
           dd_penalty = max(0, trade_result['drawdown'] - 0.02) * 10
           # Bonus for risk management
           risk_bonus = 1 if trade_result['risk_respected'] else -2
           return pnl - dd_penalty + risk_bonus

2. Train RL agent:
   
   from stable_baselines3 import PPO
   from stable_baselines3.common.vec_env import SubprocVecEnv
   
   def train_strategy_agent():
       # Parallel environments for faster training
       envs = SubprocVecEnv([
           lambda: TradingEnv(train_data, strategies)
           for _ in range(8)
       ])
       
       model = PPO(
           "MlpPolicy",
           envs,
           learning_rate=3e-4,
           n_steps=2048,
           batch_size=64,
           n_epochs=10,
           gamma=0.99,
           verbose=1,
           tensorboard_log="./rl_logs/"
       )
       
       model.learn(total_timesteps=1_000_000)
       model.save("models/strategy_selector_ppo")

3. Deploy RL agent for live trading:
   
   class RLStrategySelector:
       def __init__(self, model_path):
           self.model = PPO.load(model_path)
           self.strategies = load_all_strategies()
       
       def select_strategy(self, features: np.ndarray) -> Optional[str]:
           """Use RL agent to select best strategy"""
           action, _ = self.model.predict(features, deterministic=True)
           
           if action == 0:
               return None  # No trade
           
           return list(STRATEGY_REGISTRY.keys())[action - 1]
```

**Status:** ⬜ Completed

---

## PHASE 5.7: SENSEX Options Support (User Requirement)

### Prompt 5.7.1: Add SENSEX Index Tracking
```
Add SENSEX options tracking alongside NIFTY and BANKNIFTY:

1. Update config/trading_config.yaml:
   
   instruments:
     NIFTY:
       token: 256265
       exchange: NSE
       lot_size: 25
       strike_interval: 50
       expiry: Thursday
     BANKNIFTY:
       token: 260105
       exchange: NSE
       lot_size: 15
       strike_interval: 100
       expiry: Wednesday
     SENSEX:  # NEW
       token: 265  # BSE SENSEX token
       exchange: BSE
       lot_size: 10
       strike_interval: 100
       expiry: Friday
       options_exchange: BFO  # BSE F&O segment

2. Update data collection for BSE:
   
   # scripts/collect_sensex_data.py
   - Collect SENSEX spot data from BSE
   - Collect SENSEX options from BFO segment
   - Store in same TimescaleDB tables
   - Handle BSE-specific token formats

3. Update Feature Engine:
   - Subscribe to SENSEX token (265)
   - Calculate features for SENSEX
   - Handle BSE market hours (same as NSE)

4. Update Strategy Engine:
   - Enable strategies for SENSEX
   - Handle different lot sizes
   - Handle Friday expiry
```

**Status:** ✅ Completed
- Created `config/instruments.py` with multi-instrument support
- Added SENSEX config to `config/trading_config.yaml`
- Created `scripts/collect_sensex_data.py` for BSE data collection
- Added 30 tests in `tests/python/test_config/test_instruments.py`

---

## PHASE 6.6: Advanced Options Strategies (Missing Strategies)

### Prompt 6.6.1: Greeks-Based Strategies
```
Add sophisticated Greeks-based strategies:

1. Create docker/services/strategy-engine/strategies/greeks_based.py:

   class DeltaNeutralStrategy(BaseStrategy):
       """
       Maintain delta-neutral position, profit from gamma/theta.
       Classic market maker strategy.
       """
       def check_entry(self, features, prediction):
           # Entry: High IV rank + range-bound regime
           if features.get('iv_rank', 0) < 60:
               return None
           if prediction.get('regime') != 'RANGE_BOUND':
               return None
           
           # Create delta-neutral position
           return self.create_delta_neutral_straddle(features)
       
       def create_delta_neutral_straddle(self, features):
           """Sell straddle with delta hedge"""
           spot = features['spot_price']
           atm = round(spot / 50) * 50
           
           # Sell ATM straddle
           legs = [
               OptionLeg('SELL', atm, 'CE', 1),
               OptionLeg('SELL', atm, 'PE', 1),
           ]
           
           # Calculate position delta
           ce_delta = features.get(f'delta_{atm}CE', 0.5)
           pe_delta = features.get(f'delta_{atm}PE', -0.5)
           net_delta = ce_delta + pe_delta
           
           # Hedge with futures if needed
           if abs(net_delta) > 0.1:
               futures_qty = -int(net_delta * 25)  # Opposite sign
               # Add futures leg to neutralize delta
           
           return TradeSetup(...)
       
       def check_exit(self, features, position):
           # Re-hedge when delta drifts
           current_delta = self.calculate_position_delta(position, features)
           if abs(current_delta) > 0.3:
               return 'DELTA_DRIFT'
           # Time decay target
           if self.theta_captured(position) > 0.5:
               return 'THETA_TARGET'
   
   class GammaScalpingStrategy(BaseStrategy):
       """
       Buy options for gamma, scalp by delta hedging.
       Profit from realized volatility > implied volatility.
       """
       def check_entry(self, features, prediction):
           # Entry when RV > IV expected
           rv = features.get('realized_vol_10', 0)
           iv = features.get('atm_iv', 0)
           
           if rv < iv * 0.8:  # Need RV > IV
               return None
           
           # Buy straddle for gamma
           return self.create_long_gamma_position(features)
       
       def check_exit(self, features, position):
           # Exit when gamma decays too much
           if features.get('days_to_expiry', 30) < 5:
               return 'GAMMA_DECAY'
   
   class VegaTradingStrategy(BaseStrategy):
       """
       Trade volatility itself using calendar spreads.
       """
       def check_entry(self, features, prediction):
           # Buy near-term, sell far-term when term structure inverted
           near_iv = features.get('front_month_iv', 0)
           far_iv = features.get('back_month_iv', 0)
           
           if near_iv > far_iv * 1.1:  # Term structure inverted
               return self.create_calendar_spread(features)
           
           return None
```

**Status:** ✅ Completed
- Created `docker/services/strategy-engine/strategies/greeks_based.py`
- Implemented DeltaNeutralStrategy (short straddle with delta hedging)
- Implemented GammaScalpingStrategy (long gamma when RV > IV)
- Implemented VegaTradingStrategy (calendar spreads for term structure)
- Added Greeks estimation functions (delta, gamma, theta, vega)
- Added 33 tests in `tests/python/test_strategies/test_greeks_strategies.py`
- Total strategies now: 16

---

### Prompt 6.6.2: Event-Driven Strategies
```
Add strategies for specific events:

1. Create docker/services/strategy-engine/strategies/event_driven.py:

   class EarningsStraddleStrategy(BaseStrategy):
       """
       Buy straddle before earnings, sell after announcement.
       Works for Index components with high weight.
       """
       pass
   
   class RBIPolicyStrategy(BaseStrategy):
       """
       Position before RBI monetary policy.
       Banks move 2-3% on rate decisions.
       """
       def check_entry(self, features, prediction):
           if not self.is_rbi_policy_day():
               return None
           
           # Buy BANKNIFTY straddle before announcement
           return self.create_banknifty_straddle(features)
   
   class ExpiryGammaStrategy(BaseStrategy):
       """
       Exploit gamma acceleration on expiry day.
       Market makers delta hedge creates directional moves.
       """
       def check_entry(self, features, prediction):
           if not features.get('is_expiry_day'):
               return None
           
           # Calculate gamma exposure at current price
           gex = features.get('gamma_exposure', 0)
           
           if gex > 0:  # Positive GEX = pinning likely
               return self.create_iron_butterfly(features)
           else:  # Negative GEX = acceleration likely
               return self.create_long_straddle(features)
   
   class WeeklyVsMonthlyStrategy(BaseStrategy):
       """
       Exploit premium difference between weekly and monthly options.
       Sell weekly, buy monthly for protection.
       """
       pass
```

**Status:** ✅ Completed
- Created `docker/services/strategy-engine/strategies/event_driven.py`
- Implemented EarningsStraddleStrategy (straddle before major earnings)
- Implemented RBIPolicyStrategy (BANKNIFTY straddle before RBI MPC)
- Implemented ExpiryGammaStrategy (GEX-based expiry day trades)
- Implemented WeeklyVsMonthlyStrategy (premium arbitrage)
- Added RBI MPC calendar 2024-2026
- Added 25 tests in `tests/python/test_strategies/test_event_driven.py`
- Total strategies now: 20

---

## PHASE 6.7: Testing Framework (CRITICAL - Test Before Trade)

> **HFT/MFT Testing Requirements:**
> - Microsecond-level latency tests
> - Deterministic replay for debugging
> - Stress testing under extreme conditions
> - P&L reconciliation tests

### Prompt 6.7.1: Unit Testing Framework for Python Services
```
Create comprehensive unit tests for all Python services:

1. Create tests/python/strategies/test_all_strategies.py:
   
   import pytest
   from docker.services.strategy_engine.strategies import *
   
   class TestBullCallSpreadStrategy:
       """Unit tests for Bull Call Spread"""
       
       @pytest.fixture
       def strategy(self):
           return BullCallSpreadStrategy({'max_daily_trades': 3})
       
       @pytest.fixture
       def bullish_features(self):
           return {
               'spot_price': 25000,
               'momentum_5': 0.15,
               'momentum_10': 0.12,
               'vix_level': 14.5,
               'atr_compression': 0.65,
               'confidence': 0.72,
               'minutes_since_open': 60,
               'minutes_to_close': 180,
               'pcr_oi': 0.85,
               'iv_rank': 35,
           }
       
       def test_entry_conditions_bullish(self, strategy, bullish_features):
           """Should enter when all bullish conditions met"""
           prediction = {'regime': 'TRENDING_UP', 'confidence': 0.72}
           setup = strategy.check_entry(bullish_features, prediction)
           assert setup is not None
           assert setup.direction == 'BULLISH'
           assert setup.structure == 'DEBIT_SPREAD'
       
       def test_no_entry_high_vix(self, strategy, bullish_features):
           """Should NOT enter when VIX too high"""
           bullish_features['vix_level'] = 28
           prediction = {'regime': 'TRENDING_UP', 'confidence': 0.72}
           setup = strategy.check_entry(bullish_features, prediction)
           assert setup is None
       
       def test_no_entry_low_confidence(self, strategy, bullish_features):
           """Should NOT enter when confidence below threshold"""
           prediction = {'regime': 'TRENDING_UP', 'confidence': 0.45}
           setup = strategy.check_entry(bullish_features, prediction)
           assert setup is None
       
       def test_exit_target_hit(self, strategy, bullish_features):
           """Should exit when target reached"""
           position = {
               'entry_price': 25,
               'current_value': 38,  # 50%+ profit
               'direction': 'BULLISH',
           }
           exit_reason = strategy.check_exit(bullish_features, position)
           assert exit_reason == 'TARGET_HIT'
       
       def test_exit_stop_loss(self, strategy, bullish_features):
           """Should exit when stop loss hit"""
           position = {
               'entry_price': 25,
               'current_value': 10,  # 60% loss
               'direction': 'BULLISH',
           }
           exit_reason = strategy.check_exit(bullish_features, position)
           assert exit_reason == 'STOP_LOSS'
   
   # Similar test classes for ALL 13 strategies
   class TestIronCondorStrategy:
       ...
   
   class TestLongStraddleStrategy:
       ...

2. Create tests/python/ml/test_regime_classifier.py:
   
   import pytest
   import numpy as np
   from ml.train_regime_classifier import RegimeClassifierTrainer
   
   class TestRegimeClassifier:
       
       @pytest.fixture
       def sample_features(self):
           """Generate synthetic features"""
           np.random.seed(42)
           return np.random.randn(1000, 80)
       
       def test_model_loads(self):
           """Model should load without errors"""
           import joblib
           model = joblib.load('ml/models/regime_classifier.joblib')
           assert model is not None
       
       def test_prediction_shape(self, sample_features):
           """Predictions should have correct shape"""
           import joblib
           model = joblib.load('ml/models/regime_classifier.joblib')
           preds = model.predict(sample_features)
           assert len(preds) == len(sample_features)
       
       def test_trending_detection_rate(self):
           """Model should detect at least 30% of trending periods"""
           # Load test data with known trending periods
           X_test, y_test = load_test_data()
           trending_mask = y_test.isin([0, 1])  # TRENDING_UP, TRENDING_DOWN
           
           import joblib
           model = joblib.load('ml/models/regime_classifier.joblib')
           preds = model.predict(X_test)
           
           # True positives for trending
           trending_correct = ((preds == y_test) & trending_mask).sum()
           trending_total = trending_mask.sum()
           
           detection_rate = trending_correct / trending_total
           assert detection_rate >= 0.30, f"Only {detection_rate:.1%} trending detected"

3. Create tests/python/backtest/test_metrics.py:
   
   import pytest
   import numpy as np
   from ml.backtest.metrics import MetricsCalculator
   
   class TestMetricsCalculator:
       
       @pytest.fixture
       def sample_returns(self):
           """Sample daily returns"""
           return np.array([0.01, -0.005, 0.02, -0.01, 0.015, -0.008, 0.025])
       
       def test_sharpe_ratio_positive(self, sample_returns):
           """Sharpe should be positive for profitable returns"""
           calc = MetricsCalculator()
           sharpe = calc.calculate_sharpe(sample_returns)
           assert sharpe > 0
       
       def test_max_drawdown_calculation(self):
           """Max drawdown should be correct"""
           equity = [100, 110, 105, 115, 108, 120]
           calc = MetricsCalculator()
           dd = calc.calculate_max_drawdown(equity)
           # Max DD was from 115 to 108 = 6.09%
           assert abs(dd - 6.09) < 0.1
       
       def test_win_rate_50_percent(self):
           """Win rate should be 50% for equal wins/losses"""
           trades = [100, -100, 200, -150, 50, -50]
           calc = MetricsCalculator()
           wr = calc.calculate_win_rate(trades)
           assert wr == 50.0
```

**Status:** ⬜ Completed

---

### Prompt 6.7.2: Performance & Latency Testing
```
Create performance benchmarks for HFT requirements:

1. Create tests/performance/test_latency.py:
   
   import pytest
   import time
   import statistics
   import numpy as np
   
   class TestGatewayLatency:
       """Gateway must process ticks in <10μs P99"""
       
       def test_tick_processing_latency(self, gateway_client):
           """Measure tick processing latency"""
           latencies = []
           
           for _ in range(10000):
               tick = generate_mock_tick()
               start = time.perf_counter_ns()
               gateway_client.process_tick(tick)
               latency_ns = time.perf_counter_ns() - start
               latencies.append(latency_ns / 1000)  # Convert to μs
           
           p50 = np.percentile(latencies, 50)
           p95 = np.percentile(latencies, 95)
           p99 = np.percentile(latencies, 99)
           
           print(f"Tick Processing - P50: {p50:.2f}μs, P95: {p95:.2f}μs, P99: {p99:.2f}μs")
           
           assert p99 < 10, f"P99 latency {p99:.2f}μs exceeds 10μs target"
   
   class TestFeatureEngineLatency:
       """Feature calculation must complete in <200μs P99"""
       
       def test_feature_calculation_latency(self, feature_engine):
           latencies = []
           
           for _ in range(5000):
               bar = generate_mock_bar()
               start = time.perf_counter_ns()
               feature_engine.calculate_features(bar)
               latency_ns = time.perf_counter_ns() - start
               latencies.append(latency_ns / 1000)
           
           p99 = np.percentile(latencies, 99)
           assert p99 < 200, f"P99 latency {p99:.2f}μs exceeds 200μs target"
   
   class TestStrategyLatency:
       """Strategy evaluation must complete in <1ms P99"""
       
       def test_strategy_evaluation_latency(self, strategy_engine):
           latencies = []
           features = generate_mock_features()
           
           for _ in range(1000):
               start = time.perf_counter_ns()
               strategy_engine.evaluate_all_strategies(features)
               latency_ns = time.perf_counter_ns() - start
               latencies.append(latency_ns / 1_000_000)  # Convert to ms
           
           p99 = np.percentile(latencies, 99)
           assert p99 < 1, f"P99 latency {p99:.2f}ms exceeds 1ms target"

2. Create tests/performance/test_throughput.py:
   
   class TestSystemThroughput:
       """System should handle 10,000+ ticks/second"""
       
       def test_tick_throughput(self, gateway_client):
           num_ticks = 100000
           
           start = time.perf_counter()
           for _ in range(num_ticks):
               tick = generate_mock_tick()
               gateway_client.process_tick(tick)
           elapsed = time.perf_counter() - start
           
           throughput = num_ticks / elapsed
           print(f"Throughput: {throughput:,.0f} ticks/sec")
           
           assert throughput > 10000, f"Throughput {throughput:,.0f} below 10K target"
       
       def test_concurrent_api_throughput(self, api_client):
           """API should handle 1000+ requests/sec"""
           import concurrent.futures
           
           num_requests = 5000
           start = time.perf_counter()
           
           with concurrent.futures.ThreadPoolExecutor(max_workers=50) as executor:
               futures = [
                   executor.submit(api_client.health_check)
                   for _ in range(num_requests)
               ]
               concurrent.futures.wait(futures)
           
           elapsed = time.perf_counter() - start
           rps = num_requests / elapsed
           
           print(f"API Throughput: {rps:,.0f} requests/sec")
           assert rps > 1000

3. Create tests/performance/test_memory.py:
   
   import tracemalloc
   
   class TestMemoryUsage:
       """Services should not leak memory"""
       
       def test_gateway_memory_stability(self, gateway_client):
           """Gateway memory should not grow unbounded"""
           tracemalloc.start()
           
           initial_memory = tracemalloc.get_traced_memory()[0]
           
           # Process 1 million ticks
           for _ in range(1_000_000):
               tick = generate_mock_tick()
               gateway_client.process_tick(tick)
           
           final_memory = tracemalloc.get_traced_memory()[0]
           tracemalloc.stop()
           
           memory_growth_mb = (final_memory - initial_memory) / 1024 / 1024
           print(f"Memory growth: {memory_growth_mb:.2f} MB")
           
           # Should not grow more than 100MB
           assert memory_growth_mb < 100
```

**Status:** ⬜ Completed

---

### Prompt 6.7.3: Stress Testing & Chaos Engineering
```
Create stress tests for extreme market conditions:

1. Create tests/stress/test_extreme_conditions.py:
   
   class TestExtremeMarketConditions:
       """System behavior under stress"""
       
       def test_flash_crash_scenario(self, full_system):
           """System should handle 5% drop in 5 minutes"""
           # Simulate flash crash - 5% drop
           prices = [25000]
           for i in range(60):  # 60 ticks in 5 minutes
               drop = 25000 * 0.05 * (i / 60)
               prices.append(25000 - drop)
           
           for price in prices:
               full_system.process_tick({'price': price, 'volume': 100000})
           
           # Verify kill switches triggered
           assert full_system.risk_engine.kill_switch_active
           
           # Verify positions were closed
           assert full_system.position_manager.open_positions == 0
       
       def test_gap_opening(self, full_system):
           """Handle 2%+ gap up/down opening"""
           # Previous close: 25000
           # Gap up open: 25500 (+2%)
           full_system.on_market_open({'price': 25500, 'prev_close': 25000})
           
           # Should not immediately trade
           assert full_system.strategy_engine.in_cooldown
       
       def test_expiry_volatility(self, full_system):
           """Handle expiry day volatility"""
           # Simulate expiry day with high volume
           for _ in range(100):
               tick = generate_expiry_day_tick()
               full_system.process_tick(tick)
           
           # Position limits should be reduced
           assert full_system.risk_engine.position_limit == 1
       
       def test_api_disconnection(self, full_system):
           """Handle broker API disconnection"""
           full_system.broker_adapter.disconnect()
           
           # Should enter safe mode
           assert full_system.in_safe_mode
           
           # Should not place new orders
           order = full_system.place_order({'type': 'BUY'})
           assert order.status == 'REJECTED'
           assert 'API disconnected' in order.reason

2. Create tests/stress/test_data_quality.py:
   
   class TestDataQuality:
       """Handle bad/missing data gracefully"""
       
       def test_missing_ticks(self, feature_engine):
           """Handle gaps in tick data"""
           # Normal tick
           feature_engine.process_tick({'time': '09:15:00', 'price': 25000})
           
           # Gap - missing 5 minutes
           feature_engine.process_tick({'time': '09:20:00', 'price': 25050})
           
           # Features should still be valid
           features = feature_engine.get_features()
           assert not np.isnan(features['momentum_5'])
       
       def test_stale_options_data(self, option_chain_fetcher):
           """Handle stale options quotes"""
           chain = option_chain_fetcher.fetch()
           
           # Mark data as stale
           chain['last_update'] = datetime.now() - timedelta(minutes=5)
           
           # Strategy should use stale data cautiously
           assert chain['is_stale'] == True
       
       def test_invalid_prices(self, data_validator):
           """Reject obviously invalid prices"""
           invalid_ticks = [
               {'price': -100},  # Negative
               {'price': 0},     # Zero
               {'price': 999999999},  # Too high
               {'price': None},  # Missing
           ]
           
           for tick in invalid_ticks:
               assert data_validator.validate(tick) == False

3. Create tests/stress/test_recovery.py:
   
   class TestSystemRecovery:
       """System should recover from failures"""
       
       def test_redis_reconnection(self, full_system):
           """Reconnect to Redis after disconnect"""
           full_system.redis.disconnect()
           time.sleep(1)
           
           # Should auto-reconnect
           assert full_system.redis.connected
       
       def test_database_reconnection(self, full_system):
           """Reconnect to DB after disconnect"""
           full_system.db.disconnect()
           time.sleep(1)
           
           # Should auto-reconnect
           assert full_system.db.connected
       
       def test_position_recovery_on_restart(self, full_system):
           """Recover position state after restart"""
           # Create position
           full_system.open_position({'strategy': 'iron_condor', 'legs': [...]})
           
           # Simulate restart
           state = full_system.save_state()
           full_system.shutdown()
           
           new_system = FullSystem()
           new_system.restore_state(state)
           
           # Position should be restored
           assert new_system.position_manager.has_position
```

**Status:** ⬜ Completed

---

### Prompt 6.7.4: Backtesting Validation Tests
```
Validate backtesting framework produces correct results:

1. Create tests/backtest/test_backtest_accuracy.py:
   
   class TestBacktestAccuracy:
       """Ensure backtest results are reliable"""
       
       def test_pnl_calculation(self):
           """P&L calculation should match manual calculation"""
           # Known trade: Buy 25000 CE @ 100, Sell @ 150
           trade = {
               'entry': {'strike': 25000, 'type': 'CE', 'price': 100, 'qty': 25},
               'exit': {'price': 150},
           }
           
           expected_gross = (150 - 100) * 25  # 1250
           expected_costs = 40 + 40 + 1250 * 0.001  # brokerage + STT
           expected_net = expected_gross - expected_costs
           
           actual = TradeSimulator().calculate_pnl(trade)
           
           assert abs(actual['gross_pnl'] - expected_gross) < 1
           assert abs(actual['net_pnl'] - expected_net) < 5
       
       def test_no_look_ahead_bias(self):
           """Ensure strategy cannot see future data"""
           # Create strategy with intentional look-ahead
           class CheatingStrategy(BaseStrategy):
               def check_entry(self, features, prediction):
                   # Try to access future price
                   future_price = features.get('future_price')
                   if future_price:
                       pytest.fail("Look-ahead bias detected!")
                   return None
           
           # Run backtest
           engine = BacktestEngine()
           engine.run(CheatingStrategy({}), test_data)
       
       def test_fill_simulation_realistic(self):
           """Simulated fills should be realistic"""
           # Large order should have more slippage
           small_order = {'qty': 25, 'price': 100}
           large_order = {'qty': 250, 'price': 100}
           
           sim = TradeSimulator()
           small_fill = sim.simulate_fill(small_order)
           large_fill = sim.simulate_fill(large_order)
           
           assert large_fill['slippage'] > small_fill['slippage']
       
       def test_known_profitable_strategy(self):
           """A known profitable strategy should show profit in backtest"""
           # Simple momentum strategy that we know works
           class SimpleMomentum(BaseStrategy):
               def check_entry(self, features, prediction):
                   if features['momentum_10'] > 0.02:
                       return TradeSetup(direction='BULLISH', ...)
                   return None
           
           result = BacktestEngine().run(SimpleMomentum({}), test_data)
           
           # Should be profitable (we verified manually)
           assert result['total_pnl'] > 0

2. Create tests/backtest/test_metrics_validation.py:
   
   class TestMetricsValidation:
       """Validate all metrics are calculated correctly"""
       
       def test_sharpe_ratio_formula(self):
           """Sharpe should use correct formula"""
           returns = np.array([0.01, 0.02, -0.01, 0.015, -0.005])
           
           # Manual calculation
           excess_returns = returns - 0.06/252  # Daily risk-free
           expected_sharpe = np.mean(excess_returns) / np.std(excess_returns) * np.sqrt(252)
           
           actual_sharpe = MetricsCalculator().calculate_sharpe(returns)
           
           assert abs(actual_sharpe - expected_sharpe) < 0.01
       
       def test_max_drawdown_correct(self):
           """Max drawdown should be peak-to-trough"""
           equity = [100, 110, 105, 120, 100, 115]
           #            ^peak        ^trough = 20/120 = 16.67%
           
           expected_dd = 16.67
           actual_dd = MetricsCalculator().calculate_max_drawdown(equity)
           
           assert abs(actual_dd - expected_dd) < 0.1
```

**Status:** ⬜ Completed

---

### Prompt 6.7.5: Continuous Integration Pipeline
```
Create CI/CD pipeline for automated testing:

1. Create .github/workflows/test.yml:
   
   name: MFT Test Suite
   
   on:
     push:
       branches: [main, develop]
     pull_request:
       branches: [main]
   
   jobs:
     unit-tests:
       runs-on: ubuntu-latest
       steps:
         - uses: actions/checkout@v4
         
         - name: Set up Python
           uses: actions/setup-python@v4
           with:
             python-version: '3.11'
         
         - name: Install dependencies
           run: |
             pip install -r requirements.txt
             pip install pytest pytest-cov
         
         - name: Run unit tests
           run: |
             pytest tests/python/ -v --cov=docker/services --cov-report=xml
         
         - name: Upload coverage
           uses: codecov/codecov-action@v3
     
     integration-tests:
       runs-on: ubuntu-latest
       needs: unit-tests
       services:
         redis:
           image: redis:7
           ports:
             - 6379:6379
         postgres:
           image: postgres:15
           env:
             POSTGRES_PASSWORD: test
           ports:
             - 5432:5432
       
       steps:
         - uses: actions/checkout@v4
         
         - name: Run integration tests
           run: |
             pytest tests/python/test_integration.py -v
     
     performance-tests:
       runs-on: ubuntu-latest
       needs: integration-tests
       steps:
         - uses: actions/checkout@v4
         
         - name: Run performance tests
           run: |
             pytest tests/performance/ -v --benchmark-json=benchmark.json
         
         - name: Check performance regression
           run: |
             python scripts/check_performance.py benchmark.json
     
     docker-build:
       runs-on: ubuntu-latest
       needs: [unit-tests, integration-tests]
       steps:
         - uses: actions/checkout@v4
         
         - name: Build all services
           run: |
             docker-compose build --parallel
         
         - name: Run smoke tests
           run: |
             docker-compose up -d
             sleep 30
             python scripts/smoke_test.py
             docker-compose down

2. Create scripts/smoke_test.py:
   
   """Quick smoke test to verify all services start correctly"""
   
   import requests
   import sys
   
   SERVICES = {
       'gateway': 'http://localhost:8001/health',
       'orderbook': 'http://localhost:8002/health',
       'features': 'http://localhost:8003/health',
       'prediction': 'http://localhost:8004/health',
       'strategy': 'http://localhost:8010/health',
       'simulator': 'http://localhost:8006/health',
       'ml': 'http://localhost:8007/health',
   }
   
   def main():
       failed = []
       
       for name, url in SERVICES.items():
           try:
               response = requests.get(url, timeout=10)
               if response.status_code == 200:
                   print(f"✓ {name}: OK")
               else:
                   print(f"✗ {name}: Status {response.status_code}")
                   failed.append(name)
           except Exception as e:
               print(f"✗ {name}: {e}")
               failed.append(name)
       
       if failed:
           print(f"\n{len(failed)} services failed: {', '.join(failed)}")
           sys.exit(1)
       
       print("\nAll services healthy!")
       sys.exit(0)
   
   if __name__ == "__main__":
       main()

3. Create pytest.ini at project root:
   
   [pytest]
   testpaths = tests
   python_files = test_*.py
   python_classes = Test*
   python_functions = test_*
   markers =
       slow: marks tests as slow
       integration: marks tests as integration tests
       performance: marks tests as performance tests
       stress: marks tests as stress tests
   addopts = -v --tb=short
   filterwarnings = ignore::DeprecationWarning

4. Create requirements-test.txt:
   
   pytest==7.4.3
   pytest-cov==4.1.0
   pytest-asyncio==0.21.1
   pytest-benchmark==4.0.0
   pytest-timeout==2.2.0
   pytest-xdist==3.5.0
   coverage==7.3.2
   hypothesis==6.92.1
   locust==2.20.1
   responses==0.24.1
   faker==21.0.0
```

**Status:** ⬜ Completed

---

## PHASE 15: UI/UX DASHBOARD (Professional Trading Interface)

> **ARCHITECTURE:** React 18 + TypeScript + TailwindCSS + Shadcn/UI
> **REAL-TIME:** WebSocket connections to all services
> **CHARTS:** Lightweight Charts (TradingView) + Recharts
> **STATE:** Zustand for global state + React Query for API caching

### Prompt 15.1: UI Project Setup & Architecture
```
Create the MFT Trading Dashboard frontend application:

1. Create ui/ directory with Next.js 14 (App Router):
   npx create-next-app@latest ui --typescript --tailwind --eslint --app --src-dir

2. Install core dependencies:
   cd ui && npm install:
   - @tanstack/react-query (API state management)
   - zustand (global state)
   - lightweight-charts (TradingView charts)
   - recharts (metrics visualization)
   - lucide-react (icons)
   - date-fns (date handling)
   - socket.io-client (WebSocket)
   - axios (HTTP client)
   - @radix-ui/react-* (UI primitives)
   - class-variance-authority (styling)
   - tailwind-merge (utility)

3. Create ui/src/lib/api-client.ts:
   
   const API_ENDPOINTS = {
     GATEWAY: 'http://localhost:8001',
     ORDERBOOK: 'http://localhost:8002', 
     FEATURES: 'http://localhost:8003',
     PREDICTION: 'http://localhost:8004',
     STRATEGY: 'http://localhost:8010',
     SIMULATOR: 'http://localhost:8006',
     ML_ENGINE: 'http://localhost:8007',
     RISK: 'http://localhost:8007',
   };
   
   export class MFTApiClient {
     // Gateway APIs
     async getGatewayHealth() { return fetch(`${API_ENDPOINTS.GATEWAY}/health`) }
     async getSubscriptions() { return fetch(`${API_ENDPOINTS.GATEWAY}/subscriptions`) }
     async subscribe(instruments: string[]) { ... }
     
     // Feature Engine APIs
     async getCurrentFeatures() { return fetch(`${API_ENDPOINTS.FEATURES}/features/current`) }
     async getFeatureHistory(start: string, end: string) { ... }
     async getIV(instrument: string) { ... }
     async getGreeks(instrument: string) { ... }
     
     // Strategy Engine APIs
     async getStrategies() { return fetch(`${API_ENDPOINTS.STRATEGY}/strategies`) }
     async enableStrategy(id: string) { ... }
     async disableStrategy(id: string) { ... }
     async getPosition() { ... }
     async getSignalHistory() { ... }
     async getDailyStats() { ... }
     
     // Simulator APIs
     async runSimulation(config: SimulationConfig) { ... }
     async getSimulationStatus(runId: string) { ... }
     async getSimulationResults(runId: string) { ... }
     async getReports() { ... }
     
     // ML Engine APIs
     async trainRegimeModel(symbol: string) { ... }
     async trainDirectionModel(symbol: string) { ... }
     async predict(features: object) { ... }
     async getModels() { ... }
   }

4. Create ui/src/lib/websocket.ts:
   
   export class MFTWebSocket {
     private sockets: Map<string, WebSocket> = new Map();
     
     connect(service: string, onMessage: (data: any) => void) {
       const ws = new WebSocket(`ws://localhost:${PORT}/ws`);
       ws.onmessage = (event) => onMessage(JSON.parse(event.data));
       this.sockets.set(service, ws);
     }
     
     subscribeToTicks(callback: (tick: Tick) => void) { ... }
     subscribeToFeatures(callback: (features: Features) => void) { ... }
     subscribeToSignals(callback: (signal: Signal) => void) { ... }
   }

5. Create ui/src/store/trading-store.ts (Zustand):
   
   interface TradingState {
     // Market Data
     currentTick: Tick | null;
     tickHistory: Tick[];
     
     // Features
     currentFeatures: Features | null;
     featureHistory: Features[];
     
     // Predictions
     currentRegime: string;
     currentDirection: string;
     confidence: number;
     
     // Position
     currentPosition: Position | null;
     dailyStats: DailyStats;
     
     // Strategies
     strategies: Strategy[];
     enabledStrategies: Set<string>;
     
     // Actions
     updateTick: (tick: Tick) => void;
     updateFeatures: (features: Features) => void;
     setStrategies: (strategies: Strategy[]) => void;
     toggleStrategy: (id: string) => void;
   }

6. Create directory structure:
   ui/src/
   ├── app/
   │   ├── layout.tsx           # Root layout with providers
   │   ├── page.tsx             # Dashboard home
   │   ├── trading/page.tsx     # Live trading view
   │   ├── strategies/page.tsx  # Strategy management
   │   ├── backtest/page.tsx    # Backtesting interface
   │   ├── ml/page.tsx          # ML model management
   │   ├── risk/page.tsx        # Risk dashboard
   │   ├── orders/page.tsx      # Order management
   │   ├── config/page.tsx      # Configuration
   │   └── system/page.tsx      # System health
   ├── components/
   │   ├── ui/                  # Shadcn components
   │   ├── charts/              # Chart components
   │   ├── dashboard/           # Dashboard widgets
   │   ├── trading/             # Trading components
   │   └── layout/              # Layout components
   ├── lib/
   │   ├── api-client.ts
   │   ├── websocket.ts
   │   └── utils.ts
   ├── store/
   │   └── trading-store.ts
   └── types/
       └── index.ts

7. Create Dockerfile for UI:
   FROM node:20-alpine
   WORKDIR /app
   COPY package*.json ./
   RUN npm ci
   COPY . .
   RUN npm run build
   EXPOSE 3000
   CMD ["npm", "start"]

8. Add to docker-compose.yml:
   mft-dashboard:
     build: ./ui
     ports:
       - "3000:3000"
     depends_on:
       - strategy-engine
       - feature-engine
     environment:
       - NEXT_PUBLIC_API_BASE_URL=http://localhost
```

**Status:** ⬜ Completed

---

### Prompt 15.2: Main Dashboard & Navigation
```
Create the main dashboard layout and navigation:

1. Create ui/src/components/layout/Sidebar.tsx:
   
   const navigation = [
     { name: 'Dashboard', href: '/', icon: LayoutDashboard },
     { name: 'Live Trading', href: '/trading', icon: TrendingUp },
     { name: 'Strategies', href: '/strategies', icon: Zap },
     { name: 'Backtesting', href: '/backtest', icon: FlaskConical },
     { name: 'ML Models', href: '/ml', icon: Brain },
     { name: 'Risk Monitor', href: '/risk', icon: Shield },
     { name: 'Orders', href: '/orders', icon: FileText },
     { name: 'Configuration', href: '/config', icon: Settings },
     { name: 'System Health', href: '/system', icon: Activity },
   ];
   
   - Collapsible sidebar with icons
   - Active state indication
   - Dark/light theme toggle
   - System status indicator (green/yellow/red)

2. Create ui/src/components/layout/Header.tsx:
   
   - Current time (IST) with live update
   - Market status badge (PRE-OPEN, OPEN, CLOSED)
   - Connection status indicators for all services
   - Quick P&L display (Today: ₹X,XXX)
   - Kill switch button (emergency stop)
   - Notification bell with dropdown

3. Create ui/src/app/page.tsx (Main Dashboard):
   
   Dashboard Grid Layout:
   ┌─────────────────────────────────────────────────────────────┐
   │  HEADER: Time | Market Status | P&L | Kill Switch | Alerts  │
   ├─────────────┬─────────────┬─────────────┬───────────────────┤
   │  TODAY'S    │  CURRENT    │  MARKET     │  ACTIVE           │
   │  P&L CARD   │  POSITION   │  REGIME     │  STRATEGIES       │
   │  ₹XX,XXX    │  (if any)   │  TRENDING   │  3/5 enabled      │
   ├─────────────┴─────────────┴─────────────┴───────────────────┤
   │                    PRICE CHART (TradingView)                 │
   │              NIFTY 5-min with signals overlay                │
   ├─────────────────────────────────────────────────────────────┤
   │  FEATURES         │  PREDICTIONS      │  RECENT SIGNALS     │
   │  VIX: 14.5        │  Regime: RANGE    │  12:45 BUY Signal   │
   │  ATR: 125         │  Direction: UP    │  11:30 EXIT Target  │
   │  IV Rank: 35%     │  Confidence: 72%  │  10:15 BUY Signal   │
   └─────────────────────────────────────────────────────────────┘

4. Create ui/src/components/dashboard/PnLCard.tsx:
   
   - Today's realized P&L (large number)
   - Unrealized P&L (if position open)
   - Win/Loss count
   - Trend indicator (up/down arrow)
   - Comparison with previous day

5. Create ui/src/components/dashboard/PositionCard.tsx:
   
   - Show current position details
   - Strategy name
   - Entry price, current price, P&L
   - Time in trade
   - Exit button (manual override)

6. Create ui/src/components/dashboard/RegimeCard.tsx:
   
   - Current regime with color coding:
     - TRENDING_UP: Green
     - TRENDING_DOWN: Red
     - RANGE_BOUND: Yellow
     - VOLATILE_CHOPPY: Orange
   - Confidence percentage
   - Time in current regime

7. Create ui/src/components/dashboard/StrategySummary.tsx:
   
   - List of strategies with enable/disable toggle
   - Status indicator (active/waiting/disabled)
   - Today's performance per strategy
```

**Status:** ⬜ Completed
---

### Prompt 15.3: Live Trading View
```
Create comprehensive live trading interface:

1. Create ui/src/app/trading/page.tsx:
   
   Layout:
   ┌─────────────────────────────────────────────────────────────┐
   │  INSTRUMENT SELECTOR: NIFTY ▼ | BANKNIFTY | Custom          │
   ├─────────────────────────────────────────────────────────────┤
   │                                                             │
   │              MAIN PRICE CHART (TradingView)                 │
   │         - Candlestick chart with volume                     │
   │         - Entry/exit markers                                │
   │         - Support/resistance lines                          │
   │         - VWAP overlay                                      │
   │                                                             │
   ├───────────────────────┬─────────────────────────────────────┤
   │   OPTION CHAIN        │   GREEKS DASHBOARD                  │
   │   Strike | CE | PE    │   Delta: +15.5  Gamma: +2.3         │
   │   25800  |150 |145    │   Theta: -125   Vega: +45           │
   │   25850  |125 |170    │   Net Premium: ₹15,500              │
   │   25900  |100 |195    │                                     │
   ├───────────────────────┼─────────────────────────────────────┤
   │   ORDER BOOK          │   TRADE PANEL                       │
   │   Bid    | Ask        │   [BUY CALL] [BUY PUT]              │
   │   25,155 | 25,156     │   [SELL CALL] [SELL PUT]            │
   │   Spread: 1.0         │   Strike: [____] Qty: [___]         │
   │   Imbalance: +0.15    │   [PLACE ORDER]                     │
   └───────────────────────┴─────────────────────────────────────┘

2. Create ui/src/components/trading/PriceChart.tsx:
   
   import { createChart } from 'lightweight-charts';
   
   Features:
   - Real-time candlestick updates via WebSocket
   - Multiple timeframes (1m, 5m, 15m, 1h)
   - Volume bars
   - Trade markers (entry/exit points)
   - Drawing tools (trendlines, horizontal lines)
   - Indicators overlay (VWAP, ATR bands)
   - Signal annotations

3. Create ui/src/components/trading/OptionChain.tsx:
   
   - Live option chain grid
   - Color coding for ITM/OTM
   - IV display per strike
   - OI and volume columns
   - Change highlighting (green/red flash)
   - Click to select for trading
   - ATM strike highlighted

4. Create ui/src/components/trading/GreeksDashboard.tsx:
   
   - Portfolio Greeks display
   - Visual gauge for each Greek
   - Delta exposure chart
   - Theta decay projection
   - Greeks limit warnings
   - P&L vs spot price curve

5. Create ui/src/components/trading/OrderBook.tsx:
   
   - L2 depth visualization
   - Bid/ask ladder
   - Spread display
   - Order flow imbalance indicator
   - Recent trades ticker

6. Create ui/src/components/trading/QuickTradePanel.tsx:
   
   - One-click trading buttons
   - Pre-configured spreads:
     - Bull Call Spread
     - Bear Put Spread
     - Iron Condor
     - Straddle
   - Custom leg builder
   - Position size calculator
   - Margin requirement preview
```

**Status:** ⬜ Completed

---

### Prompt 15.4: Strategy Management Interface
```
Create comprehensive strategy management UI:

1. Create ui/src/app/strategies/page.tsx:
   
   Layout:
   ┌─────────────────────────────────────────────────────────────┐
   │  STRATEGY OVERVIEW                                          │
   │  Total: 13 | Enabled: 5 | Active Signals: 2                 │
   ├─────────────────────────────────────────────────────────────┤
   │                                                             │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ MOMENTUM BREAKOUT                              [ON] │   │
   │  │ Type: Debit Spread | Win Rate: 45% | Sharpe: 1.2   │   │
   │  │ Today: 2 trades | P&L: +₹1,250                     │   │
   │  │ [Configure] [Backtest] [View Signals]              │   │
   │  └─────────────────────────────────────────────────────┘   │
   │                                                             │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ RANGE TRADING                                  [ON] │   │
   │  │ Type: Credit Spread | Win Rate: 65% | Sharpe: 0.9  │   │
   │  │ Today: 1 trades | P&L: +₹800                       │   │
   │  │ [Configure] [Backtest] [View Signals]              │   │
   │  └─────────────────────────────────────────────────────┘   │
   │  ... more strategies ...                                    │
   └─────────────────────────────────────────────────────────────┘

2. Create ui/src/components/strategies/StrategyCard.tsx:
   
   - Strategy name and type badge
   - Enable/disable toggle with confirmation
   - Key metrics display
   - Quick stats (today, this week, all-time)
   - Action buttons (Configure, Backtest, History)
   - Status indicator (waiting/in-trade/disabled)

3. Create ui/src/components/strategies/StrategyConfig.tsx (Modal/Drawer):
   
   Strategy Configuration Panel:
   ┌─────────────────────────────────────────────────────────────┐
   │  Configure: Momentum Breakout Strategy                  [X] │
   ├─────────────────────────────────────────────────────────────┤
   │  ENTRY CONDITIONS                                           │
   │  ├─ ATR Compression Threshold: [0.7____] (0.5 - 1.0)       │
   │  ├─ Min Confidence: [0.65___] (0.5 - 0.9)                  │
   │  ├─ VIX Range: Min [11__] Max [20__]                       │
   │  ├─ Momentum Threshold: [0.1___] %                         │
   │  └─ Order Flow Confirmation: [✓] Required                  │
   │                                                             │
   │  EXIT CONDITIONS                                            │
   │  ├─ Target: [50___] % of max profit                        │
   │  ├─ Stop Loss: [50___] % of entry                          │
   │  ├─ Time Stop: [15___] minutes                             │
   │  └─ Momentum Reversal Exit: [✓] Enabled                    │
   │                                                             │
   │  POSITION SIZING                                            │
   │  ├─ Max Risk Per Trade: [0.3__] % of capital               │
   │  ├─ Max Lots: [2____]                                      │
   │  └─ Max Daily Trades: [3____]                              │
   │                                                             │
   │  TRADING HOURS                                              │
   │  ├─ Start After: [09:25] (minutes after open)              │
   │  └─ Stop Before: [14:45] (minutes before close)            │
   │                                                             │
   │  [Reset to Default]           [Save Configuration]          │
   └─────────────────────────────────────────────────────────────┘

4. Create ui/src/components/strategies/SignalHistory.tsx:
   
   - Table of all signals generated
   - Filters: strategy, date range, result
   - Columns: Time, Strategy, Direction, Entry, Exit, P&L, Reason
   - Export to CSV
   - Click to view trade details

5. Create ui/src/components/strategies/StrategyComparison.tsx:
   
   - Side-by-side strategy comparison
   - Performance metrics chart
   - Correlation analysis
   - Drawdown comparison
   - Win rate over time

6. Create ui/src/app/strategies/[id]/page.tsx (Strategy Detail):
   
   - Full strategy configuration
   - Historical performance chart
   - Trade log for this strategy
   - Parameter optimization results
   - A/B test results
```

**Status:** ⬜ Completed

---

### Prompt 15.5: Backtesting Interface
```
Create comprehensive backtesting UI:

1. Create ui/src/app/backtest/page.tsx:
   
   Layout:
   ┌─────────────────────────────────────────────────────────────┐
   │  BACKTESTING ENGINE                                         │
   ├─────────────────────────────────────────────────────────────┤
   │  NEW BACKTEST                              RECENT RUNS      │
   │  ┌───────────────────────────┐            ┌───────────────┐ │
   │  │ Strategy: [Dropdown ▼]   │            │ Run #1 ✓      │ │
   │  │ - All Strategies         │            │ 98% WR +75K   │ │
   │  │ - Momentum Breakout      │            ├───────────────┤ │
   │  │ - Range Trading          │            │ Run #2 ✓      │ │
   │  │ - Iron Condor            │            │ 62% WR +12K   │ │
   │  │                          │            ├───────────────┤ │
   │  │ Date Range:              │            │ Run #3 ✗      │ │
   │  │ [2025-07-01] to          │            │ 35% WR -25K   │ │
   │  │ [2026-01-14]             │            └───────────────┘ │
   │  │                          │                              │
   │  │ Initial Capital:         │                              │
   │  │ [₹ 200,000________]      │                              │
   │  │                          │                              │
   │  │ Options:                 │                              │
   │  │ [✓] Include slippage     │                              │
   │  │ [✓] Include costs        │                              │
   │  │ [ ] Real-time simulation │                              │
   │  │                          │                              │
   │  │ [RUN BACKTEST]           │                              │
   │  └───────────────────────────┘                              │
   └─────────────────────────────────────────────────────────────┘

2. Create ui/src/components/backtest/BacktestForm.tsx:
   
   - Strategy multi-select
   - Date range picker with presets (1M, 3M, 6M, 1Y, YTD)
   - Capital input
   - Slippage/cost toggles
   - Advanced options (expandable)
   - Run button with loading state
   - Progress indicator during run

3. Create ui/src/components/backtest/BacktestResults.tsx:
   
   Results Dashboard:
   ┌─────────────────────────────────────────────────────────────┐
   │  BACKTEST RESULTS: Run #20260114_181502                     │
   ├────────────┬────────────┬────────────┬─────────────────────┤
   │ Total P&L  │ Win Rate   │ Sharpe     │ Max Drawdown        │
   │ +₹75,090   │ 98.0%      │ 2.45       │ -3.2%               │
   │ +37.55%    │ 48W / 1L   │            │ ₹6,400              │
   ├────────────┴────────────┴────────────┴─────────────────────┤
   │                    EQUITY CURVE                             │
   │     ₹275K ─────────────────────────────────●               │
   │           │                         ●●●●●●                  │
   │     ₹250K │                  ●●●●●●                         │
   │           │           ●●●●●●                                │
   │     ₹200K ●●●●●●●●●●●                                       │
   │           Jul    Aug    Sep    Oct    Nov    Dec    Jan     │
   ├─────────────────────────────────────────────────────────────┤
   │  STRATEGY BREAKDOWN                                         │
   │  ┌─────────────────┬────────┬────────┬───────────────────┐ │
   │  │ Strategy        │ Trades │ Win %  │ P&L              │ │
   │  ├─────────────────┼────────┼────────┼───────────────────┤ │
   │  │ Long Straddle   │ 48     │ 98%    │ +₹73,953         │ │
   │  │ Iron Condor     │ 1      │ 100%   │ +₹1,136          │ │
   │  └─────────────────┴────────┴────────┴───────────────────┘ │
   ├─────────────────────────────────────────────────────────────┤
   │  [Download Report]  [Export Trades]  [Run Again]            │
   └─────────────────────────────────────────────────────────────┘

4. Create ui/src/components/backtest/EquityCurve.tsx:
   
   - Interactive line chart
   - Hover for daily details
   - Drawdown overlay option
   - Benchmark comparison (buy & hold)
   - Trade markers on chart

5. Create ui/src/components/backtest/TradeLog.tsx:
   
   - Sortable, filterable table
   - Columns: #, Date, Strategy, Direction, Entry, Exit, P&L, Hold Time
   - Color coding for profit/loss
   - Expand for trade details (legs, costs)
   - Pagination

6. Create ui/src/components/backtest/MonthlyReturns.tsx:
   
   - Heatmap of monthly returns
   - Color scale (red = loss, green = profit)
   - Year-over-year comparison
   - Click month for detailed breakdown

7. Create ui/src/components/backtest/MetricsPanel.tsx:
   
   Full metrics display:
   - Return Metrics: Total Return, CAGR, Monthly Avg
   - Risk Metrics: Max DD, Sharpe, Sortino, Calmar
   - Trade Metrics: Win Rate, Profit Factor, Avg Win/Loss
   - Holding Metrics: Avg Hold Time, Max Consecutive Wins/Losses

8. Create ui/src/components/backtest/ReportViewer.tsx:
   
   - Embedded HTML report viewer
   - Full-screen mode
   - Print/Download options
   - Share link generation
```

**Status:** ⬜ Completed

---

### Prompt 15.6: ML Model Management Interface
```
Create ML model management dashboard:

1. Create ui/src/app/ml/page.tsx:
   
   Layout:
   ┌─────────────────────────────────────────────────────────────┐
   │  ML MODEL MANAGEMENT                                        │
   ├─────────────────────────────────────────────────────────────┤
   │  AVAILABLE MODELS                                           │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ 🧠 Regime Classifier                           [v1] │   │
   │  │ Status: LOADED ● | Accuracy: 67.2%                  │   │
   │  │ Last trained: 2026-01-10 | Samples: 15,432          │   │
   │  │ [Retrain] [Performance] [Export] [Delete]           │   │
   │  └─────────────────────────────────────────────────────┘   │
   │                                                             │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ 📈 Direction Model                             [v1] │   │
   │  │ Status: LOADED ● | Accuracy: 58.4%                  │   │
   │  │ Last trained: 2026-01-10 | Samples: 12,156          │   │
   │  │ [Retrain] [Performance] [Export] [Delete]           │   │
   │  └─────────────────────────────────────────────────────┘   │
   │                                                             │
   │  TRAINING                                                   │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ Train New Model                                     │   │
   │  │ Type: [Regime Classifier ▼]                         │   │
   │  │ Symbol: [NIFTY ▼]                                   │   │
   │  │ Date Range: [6 months ▼]                            │   │
   │  │ [START TRAINING]                                    │   │
   │  └─────────────────────────────────────────────────────┘   │
   └─────────────────────────────────────────────────────────────┘

2. Create ui/src/components/ml/ModelCard.tsx:
   
   - Model name and version
   - Status badge (loaded/unloaded/training)
   - Key metrics (accuracy, F1, etc.)
   - Training date and samples
   - Action buttons

3. Create ui/src/components/ml/TrainingPanel.tsx:
   
   Training Configuration:
   - Model type selector
   - Symbol selection
   - Training date range
   - Hyperparameters (advanced, expandable):
     - n_estimators
     - max_depth
     - learning_rate
     - class_weights
   - Validation split
   - Walk-forward folds
   - Start training button
   - Progress bar during training

4. Create ui/src/components/ml/ModelPerformance.tsx (Modal):
   
   - Confusion matrix visualization
   - ROC curve
   - Feature importance chart
   - Classification report table
   - Walk-forward validation results
   - Backtest results with this model
   - Regime distribution chart

5. Create ui/src/components/ml/LivePrediction.tsx:
   
   - Current prediction display
   - Regime pie chart
   - Direction confidence bar
   - Feature contribution (SHAP-like)
   - Historical prediction accuracy
   - Prediction latency

6. Create ui/src/components/ml/FeatureImportance.tsx:
   
   - Bar chart of top 20 features
   - Color coding by category
   - Click to see feature details
   - Compare across models

7. Create ui/src/components/ml/TrainingHistory.tsx:
   
   - List of all training runs
   - Metrics comparison
   - Model version management
   - Rollback capability
```

**Status:** ⬜ Completed

---

### Prompt 15.7: Risk Management Dashboard
```
Create comprehensive risk management interface:

1. Create ui/src/app/risk/page.tsx:
   
   Layout:
   ┌─────────────────────────────────────────────────────────────┐
   │  ⚠️ RISK DASHBOARD                     [KILL SWITCH 🔴]    │
   ├─────────────────────────────────────────────────────────────┤
   │  DAILY LIMITS                                               │
   │  ┌──────────────┬──────────────┬──────────────────────────┐ │
   │  │ Daily P&L    │ Trade Count  │ Margin Used              │ │
   │  │ -₹1,200      │ 2/3          │ ₹45,000/₹80,000          │ │
   │  │ ████████░░░░ │ ██████░░░░░░ │ ████████░░░░░░           │ │
   │  │ Limit: -3K   │ Limit: 3     │ Limit: 40%               │ │
   │  └──────────────┴──────────────┴──────────────────────────┘ │
   │                                                             │
   │  PORTFOLIO GREEKS                                           │
   │  ┌──────────────┬──────────────┬──────────────┬──────────┐ │
   │  │ Net Delta    │ Net Gamma    │ Net Theta    │ Net Vega │ │
   │  │ +25.5        │ +2.3         │ -125         │ +45      │ │
   │  │ Limit: ±50   │ Limit: ±10   │              │ Limit:100│ │
   │  └──────────────┴──────────────┴──────────────┴──────────┘ │
   │                                                             │
   │  KILL SWITCH STATUS                                         │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ Daily Loss Limit      ●  OK                         │   │
   │  │ Consecutive Losses    ●  OK (0/3)                   │   │
   │  │ API Health            ●  Connected (12ms)           │   │
   │  │ IV Spike              ●  OK (VIX: 14.5)             │   │
   │  │ End of Day            ●  2h 15m remaining           │   │
   │  └─────────────────────────────────────────────────────┘   │
   │                                                             │
   │  RISK EVENTS LOG                                            │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ 12:45:32 | WARNING | Greek limit approaching        │   │
   │  │ 11:20:15 | INFO    | Trade validated successfully   │   │
   │  │ 10:05:43 | WARNING | VIX spike detected             │   │
   │  └─────────────────────────────────────────────────────┘   │
   └─────────────────────────────────────────────────────────────┘

2. Create ui/src/components/risk/LimitGauge.tsx:
   
   - Circular or linear progress gauge
   - Color zones (green/yellow/red)
   - Current value vs limit
   - Tooltip with details
   - Alert threshold markers

3. Create ui/src/components/risk/GreeksPanel.tsx:
   
   - Visual representation of each Greek
   - Position contribution breakdown
   - Limit warnings
   - Greeks over time chart
   - What-if scenario calculator

4. Create ui/src/components/risk/KillSwitchPanel.tsx:
   
   - Status of each kill switch trigger
   - Manual activation button (with confirmation)
   - Reset button (with auth)
   - History of activations
   - Current state explanation

5. Create ui/src/components/risk/RiskEventsLog.tsx:
   
   - Real-time risk event stream
   - Severity badges (INFO, WARNING, CRITICAL)
   - Filter by type/severity
   - Search functionality
   - Export capability

6. Create ui/src/components/risk/ExposureChart.tsx:
   
   - P&L vs spot price curve
   - Payoff diagram for current position
   - Breakeven points
   - Max profit/loss lines

7. Create ui/src/components/risk/PreTradeCheck.tsx:
   
   Pre-trade validation panel:
   - Run validation on proposed trade
   - Show all checks (pass/fail)
   - Detailed rejection reasons
   - Margin requirement
   - Estimated slippage
```

**Status:** ⬜ Completed

---

### Prompt 15.8: Order Management Interface
```
Create order management and execution UI:

1. Create ui/src/app/orders/page.tsx:
   
   Layout:
   ┌─────────────────────────────────────────────────────────────┐
   │  ORDER MANAGEMENT                                           │
   ├─────────────────────────────────────────────────────────────┤
   │  ACTIVE ORDERS (2)                                          │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ #ORD001 | NIFTY 25800 CE | BUY 25 | ₹150 | PENDING │   │
   │  │ [Modify] [Cancel]                    Sent: 12:45:32 │   │
   │  ├─────────────────────────────────────────────────────┤   │
   │  │ #ORD002 | NIFTY 25850 CE | SELL 25 | ₹125 | PARTIAL│   │
   │  │ Filled: 15/25 @ ₹124.50             [Cancel Rest]   │   │
   │  └─────────────────────────────────────────────────────┘   │
   │                                                             │
   │  ORDER ENTRY                                                │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ Instrument: [NIFTY 25800 CE ▼]                      │   │
   │  │ Side: [BUY ○] [SELL ○]                              │   │
   │  │ Quantity: [25____] (lot size: 25)                   │   │
   │  │ Price: [₹ 150.00] | LTP: ₹149.50                    │   │
   │  │ Order Type: [LIMIT ▼]                               │   │
   │  │ Algo: [PASSIVE ▼] (AGGRESSIVE/PASSIVE/SMART)        │   │
   │  │                                                     │   │
   │  │ Margin Required: ₹12,500                            │   │
   │  │ [PLACE ORDER]                                       │   │
   │  └─────────────────────────────────────────────────────┘   │
   │                                                             │
   │  ORDER HISTORY                                              │
   │  [Filters: Today ▼ | All Status ▼ | Search...]             │
   │  ┌──────┬────────────┬──────┬────────┬────────┬─────────┐ │
   │  │ Time │ Instrument │ Side │ Qty    │ Price  │ Status  │ │
   │  ├──────┼────────────┼──────┼────────┼────────┼─────────┤ │
   │  │12:30 │ 25800 CE   │ BUY  │ 25     │ ₹148.5 │ FILLED  │ │
   │  │12:35 │ 25850 CE   │ SELL │ 25     │ ₹124.0 │ FILLED  │ │
   │  │11:15 │ 25700 PE   │ BUY  │ 25     │ ₹165.0 │CANCELLED│ │
   │  └──────┴────────────┴──────┴────────┴────────┴─────────┘ │
   └─────────────────────────────────────────────────────────────┘

2. Create ui/src/components/orders/ActiveOrders.tsx:
   
   - Real-time order status updates
   - Modify order dialog
   - Cancel with confirmation
   - Fill progress indicator
   - Time since sent

3. Create ui/src/components/orders/OrderEntry.tsx:
   
   - Instrument search/dropdown
   - Side toggle (BUY/SELL)
   - Quantity input with lot size validation
   - Price input with LTP reference
   - Order type selector
   - Execution algo selector
   - Margin preview
   - Submit with loading state

4. Create ui/src/components/orders/SpreadBuilder.tsx:
   
   Spread/Multi-leg Order Builder:
   - Add/remove legs
   - Strike selection per leg
   - Net debit/credit calculation
   - Payoff preview
   - One-click spread templates

5. Create ui/src/components/orders/OrderHistory.tsx:
   
   - Filterable order history table
   - Date range picker
   - Status filter
   - Export to CSV
   - Order detail expansion

6. Create ui/src/components/orders/ExecutionStats.tsx:
   
   - Fill rate statistics
   - Average slippage
   - Execution time distribution
   - Comparison by algo type
```

**Status:** ⬜ Not Started

---

### Prompt 15.9: Configuration Management Interface
```
Create comprehensive configuration management UI:

1. Create ui/src/app/config/page.tsx:
   
   Layout:
   ┌─────────────────────────────────────────────────────────────┐
   │  CONFIGURATION MANAGEMENT                                   │
   ├─────────────────────────────────────────────────────────────┤
   │  [Trading Config] [Risk Config] [Strategy Config] [API]    │
   ├─────────────────────────────────────────────────────────────┤
   │                                                             │
   │  TRADING CONFIGURATION                                      │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ Trading Hours                                       │   │
   │  │ ├─ Start Time:     [09:25____]                     │   │
   │  │ ├─ Stop New Entry: [14:45____]                     │   │
   │  │ └─ Force Exit:     [15:15____]                     │   │
   │  │                                                     │   │
   │  │ Position Limits                                     │   │
   │  │ ├─ Max Open Positions: [1________]                 │   │
   │  │ ├─ Max Trades/Day:     [3________]                 │   │
   │  │ └─ Max Lots/Trade:     [2________]                 │   │
   │  │                                                     │   │
   │  │ Instruments                                         │   │
   │  │ ├─ [✓] NIFTY     (Lot: 25, Token: 256265)         │   │
   │  │ └─ [✓] BANKNIFTY (Lot: 15, Token: 260105)         │   │
   │  │                                                     │   │
   │  │ [Save Changes] [Reset to Default] [Export]          │   │
   │  └─────────────────────────────────────────────────────┘   │
   │                                                             │
   └─────────────────────────────────────────────────────────────┘

2. Create ui/src/components/config/TradingConfigForm.tsx:
   
   Editable trading configuration:
   - Trading hours section
   - Position limits section
   - Instruments section with add/remove
   - Save with validation
   - Reset to default
   - Config version history

3. Create ui/src/components/config/RiskConfigForm.tsx:
   
   Risk Configuration:
   - Daily loss limit (% and absolute)
   - Per-trade risk limit
   - Greek limits (delta, gamma, vega)
   - Slippage limits
   - Margin utilization limit
   - Kill switch thresholds

4. Create ui/src/components/config/StrategyConfigList.tsx:
   
   - List all strategy configs
   - Edit each strategy's parameters
   - Enable/disable strategies
   - Clone strategy config
   - Import/export configs

5. Create ui/src/components/config/ApiCredentials.tsx:
   
   API Credentials Management:
   - Zerodha API key (masked)
   - Access token status
   - Token refresh button
   - Last refresh time
   - Connection test button

6. Create ui/src/components/config/ConfigHistory.tsx:
   
   - Version history of config changes
   - Diff viewer between versions
   - Rollback to previous version
   - Change author and timestamp

7. Create ui/src/components/config/ConfigExport.tsx:
   
   - Export all configs to JSON/YAML
   - Import configs from file
   - Validation on import
   - Selective export
```

**Status:** ⬜ Not Started

---

### Prompt 15.10: System Health & Monitoring Interface
```
Create system health monitoring dashboard:

1. Create ui/src/app/system/page.tsx:
   
   Layout:
   ┌─────────────────────────────────────────────────────────────┐
   │  SYSTEM HEALTH MONITOR                                      │
   ├─────────────────────────────────────────────────────────────┤
   │  SERVICE STATUS                                             │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ ● Market Data Gateway  │ 8001 │ Healthy │ 5.2ms     │   │
   │  │ ● Order Book Service   │ 8002 │ Healthy │ 3.1ms     │   │
   │  │ ● Feature Engine       │ 8003 │ Healthy │ 12.5ms    │   │
   │  │ ● Prediction Engine    │ 8004 │ Healthy │ 45.2ms    │   │
   │  │ ● Strategy Engine      │ 8010 │ Healthy │ 8.3ms     │   │
   │  │ ● Simulator Engine     │ 8006 │ Healthy │ 15.1ms    │   │
   │  │ ● ML Engine            │ 8007 │ Healthy │ 22.4ms    │   │
   │  │ ● TimescaleDB          │ 5434 │ Healthy │ 2.1ms     │   │
   │  │ ● Redis Master         │ 6379 │ Healthy │ 0.8ms     │   │
   │  │ ● PostgreSQL           │ 5432 │ Healthy │ 1.5ms     │   │
   │  └─────────────────────────────────────────────────────┘   │
   │                                                             │
   │  LATENCY METRICS                                            │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │          Gateway Tick Processing Latency             │   │
   │  │    P50: 2.1μs  │  P95: 4.8μs  │  P99: 5.9μs         │   │
   │  │    ▁▂▃▅▆▇█▇▆▅▃▂▁▁▂▃▄▅▆▇█▇▆▅▄▃▂▁                     │   │
   │  └─────────────────────────────────────────────────────┘   │
   │                                                             │
   │  RESOURCE USAGE                                             │
   │  ┌──────────────┬──────────────┬──────────────────────────┐ │
   │  │ CPU          │ Memory       │ Disk                     │ │
   │  │ 23%          │ 4.2GB/16GB   │ 45GB/100GB               │ │
   │  │ ████░░░░░░░░ │ ████████░░░░ │ █████████░░░░░░          │ │
   │  └──────────────┴──────────────┴──────────────────────────┘ │
   │                                                             │
   │  DATA FRESHNESS                                             │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ Last Tick:    2ms ago                               │   │
   │  │ Last Feature: 150ms ago                             │   │
   │  │ Last Signal:  5min ago                              │   │
   │  │ DB Sync:      OK (lag: 0.5s)                        │   │
   │  └─────────────────────────────────────────────────────┘   │
   └─────────────────────────────────────────────────────────────┘

2. Create ui/src/components/system/ServiceStatus.tsx:
   
   - Grid of all services
   - Health indicator (green/yellow/red)
   - Last health check time
   - Response latency
   - Click to view details
   - Restart button (with confirmation)

3. Create ui/src/components/system/LatencyChart.tsx:
   
   - Real-time latency histogram
   - P50, P95, P99 indicators
   - Historical comparison
   - Service selector
   - Alert threshold line

4. Create ui/src/components/system/ResourceMonitor.tsx:
   
   - CPU usage gauge
   - Memory usage gauge
   - Disk usage gauge
   - Network I/O
   - Per-container breakdown

5. Create ui/src/components/system/LogViewer.tsx:
   
   - Aggregated logs from all services
   - Real-time streaming
   - Filter by service/level
   - Search functionality
   - Download logs

6. Create ui/src/components/system/AlertsPanel.tsx:
   
   - Recent alerts list
   - Severity badges
   - Acknowledge button
   - Alert history
   - Configure alert rules

7. Create ui/src/components/system/DatabaseStatus.tsx:
   
   - Connection status per DB
   - Query performance stats
   - Table sizes
   - Replication lag
   - Recent slow queries

8. Create ui/src/components/system/DockerStatus.tsx:
   
   - Container status grid
   - CPU/Memory per container
   - Logs per container
   - Restart/Stop buttons
   - Image versions
```

**Status:** ⬜ Not Started

---

### Prompt 15.11: Unit Tests & Test Runner Interface
```
Create test management and execution UI:

1. Create ui/src/app/tests/page.tsx:
   
   Layout:
   ┌─────────────────────────────────────────────────────────────┐
   │  TEST RUNNER                                                │
   ├─────────────────────────────────────────────────────────────┤
   │  TEST SUITES                                                │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ [✓] Unit Tests           │ 156 tests │ ● All Pass  │   │
   │  │ [✓] Integration Tests    │ 45 tests  │ ● All Pass  │   │
   │  │ [✓] Strategy Tests       │ 28 tests  │ ● 2 Failed  │   │
   │  │ [✓] API Tests            │ 89 tests  │ ● All Pass  │   │
   │  │ [ ] Performance Tests    │ 12 tests  │ ○ Not Run   │   │
   │  └─────────────────────────────────────────────────────┘   │
   │                                                             │
   │  [Run Selected] [Run All] [Run Failed Only]                 │
   │                                                             │
   │  TEST RESULTS                                               │
   │  ┌─────────────────────────────────────────────────────┐   │
   │  │ Total: 330 | Passed: 328 | Failed: 2 | Skipped: 0   │   │
   │  │ Duration: 45.2s                                     │   │
   │  │                                                     │   │
   │  │ FAILED TESTS:                                       │   │
   │  │ ✗ test_momentum_strategy_entry_conditions           │   │
   │  │   Expected momentum > 0.1, got 0.08                 │   │
   │  │   File: tests/strategies/test_momentum.py:45        │   │
   │  │   [View] [Debug] [Skip]                             │   │
   │  │                                                     │   │
   │  │ ✗ test_range_strategy_iv_threshold                  │   │
   │  │   IV rank 38 below threshold 40                     │   │
   │  │   File: tests/strategies/test_range.py:78           │   │
   │  │   [View] [Debug] [Skip]                             │   │
   │  └─────────────────────────────────────────────────────┘   │
   │                                                             │
   │  COVERAGE: 78.5%                                            │
   │  ████████████████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░        │
   └─────────────────────────────────────────────────────────────┘

2. Create ui/src/components/tests/TestSuiteList.tsx:
   
   - Expandable test suite tree
   - Checkbox for selection
   - Status indicator
   - Test count
   - Last run time
   - Run duration

3. Create ui/src/components/tests/TestRunner.tsx:
   
   - Run selected tests
   - Real-time progress
   - Live output streaming
   - Stop button
   - Parallel execution option

4. Create ui/src/components/tests/TestResults.tsx:
   
   - Summary statistics
   - Passed/Failed/Skipped counts
   - Duration
   - Failed test details
   - Stack traces
   - Expected vs Actual

5. Create ui/src/components/tests/CoverageReport.tsx:
   
   - Overall coverage percentage
   - Coverage by module
   - Uncovered lines viewer
   - Coverage trend chart
   - Coverage badges

6. Create ui/src/components/tests/TestHistory.tsx:
   
   - Historical test runs
   - Pass rate trend
   - Flaky test detection
   - Performance regression alerts
```

**Status:** ⬜ Not Started

---

### Prompt 15.12: Real-time Notifications & Alerts
```
Create notification and alert management:

1. Create ui/src/components/notifications/NotificationCenter.tsx:
   
   Notification Bell Dropdown:
   ┌─────────────────────────────────────────────────────────────┐
   │  🔔 Notifications (3 unread)                          [X]  │
   ├─────────────────────────────────────────────────────────────┤
   │  ● TRADE ENTRY                              2 min ago      │
   │    Bull Call Spread entered on NIFTY                       │
   │    Entry: ₹25.50 | Max Loss: ₹600                         │
   ├─────────────────────────────────────────────────────────────┤
   │  ● TRADE EXIT                               15 min ago     │
   │    Target hit! P&L: +₹1,250                               │
   ├─────────────────────────────────────────────────────────────┤
   │  ○ RISK WARNING                             1 hour ago     │
   │    Greek limit approaching (Delta: 45/50)                  │
   ├─────────────────────────────────────────────────────────────┤
   │  [Mark All Read] [Settings] [View All]                     │
   └─────────────────────────────────────────────────────────────┘

2. Create ui/src/components/notifications/AlertSettings.tsx:
   
   Alert Configuration:
   - Trade alerts (entry/exit)
   - Risk alerts (limits, kill switch)
   - System alerts (service down, latency)
   - Price alerts (custom levels)
   - Delivery channels:
     - In-app notifications
     - Browser push
     - Email
     - Telegram

3. Create ui/src/components/notifications/ToastNotification.tsx:
   
   - Real-time toast for important events
   - Different styles by severity
   - Action buttons
   - Auto-dismiss with timer
   - Sound alerts (optional)

4. Create ui/src/components/notifications/AlertHistory.tsx:
   
   - Full alert history
   - Filter by type/severity
   - Search functionality
   - Export capability

5. Create WebSocket subscription for real-time alerts:
   
   // Subscribe to alert streams
   ws.subscribe('mft:alerts', (alert) => {
     showToast(alert);
     updateNotificationCount();
   });
```

**Status:** ⬜ Not Started

---

### Prompt 15.13: Mobile-Responsive Design & PWA
```
Create mobile-responsive design and PWA support:

1. Update ui/tailwind.config.js for responsive breakpoints:
   
   screens: {
     'sm': '640px',   // Mobile landscape
     'md': '768px',   // Tablet
     'lg': '1024px',  // Desktop
     'xl': '1280px',  // Large desktop
     '2xl': '1536px', // Ultra-wide
   }

2. Create ui/src/components/layout/MobileNav.tsx:
   
   - Bottom navigation for mobile
   - Hamburger menu
   - Quick action buttons
   - Swipe gestures

3. Create responsive dashboard layouts:
   
   Mobile Layout:
   ┌─────────────────────┐
   │  P&L: +₹1,250      │
   │  Position: None     │
   ├─────────────────────┤
   │                     │
   │   PRICE CHART       │
   │   (Full width)      │
   │                     │
   ├─────────────────────┤
   │ [Trade] [Alerts]    │
   │ [Strategies]        │
   └─────────────────────┘

4. Create ui/src/app/manifest.json for PWA:
   
   {
     "name": "MFT Trading Dashboard",
     "short_name": "MFT",
     "theme_color": "#0f172a",
     "background_color": "#0f172a",
     "display": "standalone",
     "orientation": "any",
     "icons": [...]
   }

5. Create service worker for offline support:
   
   - Cache static assets
   - Cache API responses
   - Background sync for orders
   - Push notifications

6. Create mobile-specific components:
   
   - SwipeableTradePanel
   - MobileOrderEntry
   - TouchFriendlyCharts
   - GestureControls
```

**Status:** ⬜ Not Started

---

### Prompt 15.14: Dashboard Theming & Customization
```
Create theming and customization system:

1. Create ui/src/lib/themes.ts:
   
   const themes = {
     dark: {
       name: 'Dark Mode',
       colors: {
         background: '#0f172a',
         surface: '#1e293b',
         primary: '#3b82f6',
         success: '#22c55e',
         danger: '#ef4444',
         warning: '#f59e0b',
         text: '#f8fafc',
         muted: '#94a3b8',
       }
     },
     light: {
       name: 'Light Mode',
       colors: {
         background: '#ffffff',
         surface: '#f8fafc',
         primary: '#2563eb',
         // ...
       }
     },
     bloomberg: {
       name: 'Bloomberg Terminal',
       colors: {
         background: '#000000',
         surface: '#1a1a1a',
         primary: '#ff6600',
         text: '#ff6600',
         // ...
       }
     },
     tradingview: {
       name: 'TradingView',
       colors: {
         background: '#131722',
         surface: '#1e222d',
         primary: '#2962ff',
         // ...
       }
     }
   };

2. Create ui/src/components/settings/ThemeSelector.tsx:
   
   - Theme preview cards
   - One-click theme switch
   - Custom theme builder
   - Import/export themes

3. Create ui/src/components/settings/LayoutCustomizer.tsx:
   
   - Drag-and-drop widget arrangement
   - Show/hide widgets
   - Resize widgets
   - Save layout presets
   - Reset to default

4. Create ui/src/components/settings/ChartSettings.tsx:
   
   - Default timeframe
   - Chart style (candle/line/area)
   - Indicator defaults
   - Color schemes
   - Grid visibility

5. Create ui/src/store/preferences-store.ts:
   
   - Persist user preferences
   - Sync across devices
   - Default preferences
```

**Status:** ⬜ Not Started

---

### Prompt 15.15: UI Docker Integration & Deployment
```
Finalize UI Docker integration:

1. Update ui/Dockerfile:
   
   # Build stage
   FROM node:20-alpine AS builder
   WORKDIR /app
   COPY package*.json ./
   RUN npm ci
   COPY . .
   ENV NEXT_TELEMETRY_DISABLED 1
   RUN npm run build
   
   # Production stage
   FROM node:20-alpine AS runner
   WORKDIR /app
   ENV NODE_ENV production
   COPY --from=builder /app/public ./public
   COPY --from=builder /app/.next/standalone ./
   COPY --from=builder /app/.next/static ./.next/static
   EXPOSE 3000
   CMD ["node", "server.js"]

2. Add to docker-compose.yml:
   
   mft-dashboard:
     build:
       context: ./ui
       dockerfile: Dockerfile
     image: mft/dashboard:latest
     container_name: mft-dashboard
     hostname: dashboard
     restart: unless-stopped
     networks:
       - mft_external
     ports:
       - "3000:3000"
     environment:
       - NEXT_PUBLIC_GATEWAY_URL=http://localhost:8001
       - NEXT_PUBLIC_FEATURE_URL=http://localhost:8003
       - NEXT_PUBLIC_PREDICTION_URL=http://localhost:8004
       - NEXT_PUBLIC_STRATEGY_URL=http://localhost:8010
       - NEXT_PUBLIC_SIMULATOR_URL=http://localhost:8006
       - NEXT_PUBLIC_ML_URL=http://localhost:8007
       - NEXT_PUBLIC_WS_URL=ws://localhost:8001
     depends_on:
       - strategy-engine
       - feature-engine
       - simulator-engine
       - ml-engine
     healthcheck:
       test: ["CMD", "curl", "-f", "http://localhost:3000/api/health"]
       interval: 30s
       timeout: 10s
       retries: 3
     labels:
       - "com.mft.service=dashboard"
       - "com.mft.component=ui"

3. Create ui/src/app/api/health/route.ts:
   
   export async function GET() {
     return Response.json({
       status: 'healthy',
       timestamp: new Date().toISOString()
     });
   }

4. Create nginx.conf for production:
   
   - Reverse proxy to all services
   - SSL termination
   - Gzip compression
   - Cache headers
   - Rate limiting

5. Create scripts/build-ui.ps1:
   
   # Build and deploy UI
   cd ui
   npm run build
   docker-compose build mft-dashboard
   docker-compose up -d mft-dashboard

6. Final service port summary:
   
   | Service           | Port  | UI Route          |
   |-------------------|-------|-------------------|
   | Dashboard         | 3000  | /                 |
   | Gateway           | 8001  | /api/gateway      |
   | OrderBook         | 8002  | /api/orderbook    |
   | Features          | 8003  | /api/features     |
   | Prediction        | 8004  | /api/prediction   |
   | Strategy          | 8010  | /api/strategy     |
   | Simulator         | 8006  | /api/simulator    |
   | ML Engine         | 8007  | /api/ml           |
```

**Status:** ⬜ Not Started

---

## PROMPT USAGE TIPS

1. **Copy entire prompt** including code blocks
2. **Wait for completion** before next prompt
3. **Test each component** before moving forward
4. **Commit frequently** after each working piece
5. **Ask for clarification** if output is unclear
6. **Modify prompts** as needed for your specific requirements

## ESTIMATED TIME PER PROMPT

| Prompt Type | Time |
|-------------|------|
| Setup/Config | 15-30 min |
| Service Implementation | 1-2 hours |
| Database Setup | 30-60 min |
| **Unit Testing (per suite)** | 1-2 hours |
| **Performance Testing** | 2-3 hours |
| **ML Model Training** | 2-4 hours |
| Integration | 1-2 hours |
| UI Component | 2-3 hours |
| UI Page/Dashboard | 3-4 hours |
| UI Integration | 2-3 hours |

**Total Prompts:** ~79
**Estimated Total Time:** 130-150 hours of development

### Time Breakdown by Priority
| Priority | Phase | Time Estimate |
|----------|-------|---------------|
| CRITICAL | Phase 6.7 Testing | 10-15 hours |
| CRITICAL | Phase 5.6 ML Improvements | 8-12 hours |
| HIGH | Phase 7 Risk | 8-10 hours |
| HIGH | Phase 15 UI/UX | 30-40 hours |
| MEDIUM | Others | 70-80 hours |

---

## CRITICAL ISSUES IDENTIFIED (Must Fix Before Live Trading)

### Issue 1: Regime Classifier Performance
| Metric | Current | Target | Status |
|--------|---------|--------|--------|
| Overall Accuracy | 93.4% | >90% | ✅ OK (misleading!) |
| **Trending Accuracy** | **12.2%** | >50% | ❌ CRITICAL |
| RANGE_BOUND Bias | 97% predictions | <60% | ❌ CRITICAL |

**Problem:** Model predicts RANGE_BOUND almost always, missing all trending opportunities.
**Solution:** Phase 5.6.2 - Use LSTM/Transformer with focal loss for class imbalance.

### Issue 2: Direction Model Performance
| Metric | Current | Target | Status |
|--------|---------|--------|--------|
| Accuracy | 47.8% | >55% | ❌ Worse than coin flip |
| Sharpe Ratio | -2.69 | >1.0 | ❌ CRITICAL |
| Max Drawdown | 4.4% | <10% | ✅ OK |

**Problem:** Model is essentially random, Sharpe is NEGATIVE.
**Solution:** Phase 5.6.2 - Better features + ensemble models.

### Issue 3: Missing SENSEX Support
User requested tracking SENSEX options alongside NIFTY/BANKNIFTY.
**Solution:** Phase 5.7.1 - Add BSE/BFO integration.

### Issue 4: No Automated Testing
Only basic integration tests exist. No:
- Unit tests for strategies
- Unit tests for ML models
- Performance benchmarks
- Stress tests
**Solution:** Phase 6.7 - Comprehensive testing framework.

---

## PROGRESS TRACKER

| Phase | Prompts | Completed | Notes |
|-------|---------|-----------|-------|
| Phase 1: Foundation | 4 | ✅ 4/4 | Project structure, configs, logging |
| Phase 2: Database | 6 | ✅ 6/6 | Redis, PostgreSQL, TimescaleDB running |
| Phase 3: Market Data | 4 | ✅ 4/4 | Gateway, OrderBook, WebSocket live |
| Phase 4: Features | 4 | ✅ 4/4 | Feature Engine with Numba JIT |
| Phase 5: Data & Options | 5 | ✅ 5/5 | Historical data, enhanced features, backtest |
| **Phase 5.6: ML Improvements** | **3** | ⬜ 0/3 | **CRITICAL - Fix broken models** |
| **Phase 5.7: SENSEX Support** | **1** | ⬜ 0/1 | Add BSE integration |
| Phase 6: Strategy | 5 | ✅ 5/5 | 13 strategies implemented, Docker deployed |
| **Phase 6.6: Advanced Strategies** | **2** | ⬜ 0/2 | Greeks-based, Event-driven |
| **Phase 6.7: Testing Framework** | **5** | ⬜ 0/5 | **CRITICAL - Test before trade** |
| Phase 7: Risk | 4 | ⬜ 0/4 | Pre-trade checks, kill switches |
| Phase 8: OMS | 5 | ⬜ 0/5 | Order lifecycle, execution |
| Phase 9: Position Sizing | 2 | ⬜ 0/2 | Dynamic sizing based on risk |
| Phase 10: Monitoring | 3 | ⬜ 0/3 | Prometheus, Grafana, alerts |
| Phase 11: External Data | 1 | ⬜ 0/1 | NSE scraper, economic calendar |
| Phase 12: Testing | 4 | ⬜ 0/4 | Paper trading, simulation |
| Phase 13: Integration | 4 | ⬜ 0/4 | Full system testing |
| Phase 14: Final | 2 | ⬜ 0/2 | Documentation, go-live |
| **Phase 15: UI/UX** | **15** | ⬜ 0/15 | Professional trading dashboard |
| **TOTAL** | **79** | **28/79** | ~35% Complete |

---

## RECOMMENDED NEXT STEPS (Priority Order)

1. **Phase 6.7: Testing Framework** - HIGHEST PRIORITY
   - Create unit tests for all 13 strategies
   - Create performance benchmarks
   - Set up CI/CD pipeline
   - Without tests, any code change risks breaking the system

2. **Phase 5.6: ML Model Improvements** - CRITICAL
   - Current models are essentially broken
   - Must fix before considering live trading
   - Implement LSTM/Transformer for regime detection

3. **Phase 7: Risk Management** - SAFETY
   - Kill switches protect against catastrophic losses
   - Pre-trade checks ensure valid orders

4. **Phase 15: UI/UX** - USABILITY
   - Interact with all APIs from a single interface
   - Monitor positions and P&L in real-time

---

## CRITICAL PATH TO PROFITS

**Phase 5 is CRITICAL - Don't skip these steps:**

1. **5.1 Historical Data** → Need 6+ months data to train ML ✅
2. **5.2 Enhanced Features** → Add IV, Greeks, VIX, ATR, PCR ✅
3. **5.3 Backtesting** → Validate strategies BEFORE live trading ✅
4. **5.4 ML Models** → Only after data & backtest work ✅
5. **5.5 Prediction Engine** → Deploy ML models ✅

**Phase 6 strategies implemented with:**
- 13 trading strategies (spreads, premium, volatility, intraday, sentiment)
- Specific entry/exit rules
- Position sizing logic
- Risk:Reward calculations
- Win rate targets

**Phase 15 UI/UX provides:**
- Professional trading dashboard with real-time data
- Strategy management and configuration interface
- Backtesting runner with visual reports
- ML model training and monitoring
- Risk management dashboard with kill switches
- Order management and execution interface
- System health monitoring
- Mobile-responsive PWA support

---

## START HERE (for new chat)

```
MFT System Current Status

COMPLETED SERVICES:
- Gateway (8001): Real-time Zerodha WebSocket, 5.96μs P99
- OrderBook (8002): VWAP, spreads
- Features (8003): Numba JIT, 137μs P99
- Prediction (8004): Regime & Direction ML models
- Strategy (8010): 13 trading strategies deployed
- Simulator (8006): Backtesting API with HTML reports
- ML Engine (8007): Model training & inference
- Databases: Redis (6379), PostgreSQL (5432), TimescaleDB (5434)

BACKTEST RESULTS (6 months, profitable strategies):
- Win Rate: 98% | Total P&L: +₹75,090 | Return: 37.55%
- Strategies: Long Straddle, Iron Condor

⚠️ CRITICAL ISSUES IDENTIFIED:
1. Regime Classifier: Only 12% trending accuracy (predicts RANGE_BOUND 97%)
2. Direction Model: Negative Sharpe (-2.69), worse than random
3. No automated tests for strategies or ML models

RECOMMENDED NEXT STEPS (Priority Order):
1. Phase 6.7 (Testing Framework) - CRITICAL
   - Create unit tests before any further development
   - Without tests, changes can break working code

2. Phase 5.6 (ML Improvements) - CRITICAL
   - Fix broken models with LSTM/Transformer
   - Add better features (microstructure, options flow)

3. Phase 7 (Risk Engine)
   - Kill switches for safety

4. Phase 15 (UI/UX)
   - Professional trading dashboard

See prompts.md for 79 detailed prompts across all phases.
```

Good luck building your **profitable** MFT Trading System! 🚀💰

