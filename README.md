# MFT - Medium-Frequency Trading System

<div align="center">

![MFT Trading System](https://img.shields.io/badge/MFT-Trading%20System-blue?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.10+-green?style=flat-square)
![C++](https://img.shields.io/badge/C++-17-blue?style=flat-square)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square)
![License](https://img.shields.io/badge/License-Private-red?style=flat-square)

**Production-grade automated trading system for Indian Index Options (NIFTY/BANKNIFTY/SENSEX) on NSE/BSE via Zerodha**

[Quick Start](#-quick-start) • [Architecture](#-architecture) • [Configuration](#-configuration) • [Documentation](#-documentation)

</div>

---

## 📋 Overview

MFT is a microservices-based trading system designed for:

| Parameter | Value |
|-----------|-------|
| **Capital** | ₹1-2 Lakhs |
| **Trades** | 1-3 per day |
| **Strategy** | Volatility + Structure-based edges |
| **Risk per Trade** | Maximum 0.3% of capital |
| **Daily Loss Limit** | Maximum 1.5% of capital |
| **Focus** | Defined-risk spreads (no naked options) |

### Key Features

- ✅ **Multi-Asset Support**: NIFTY, BANKNIFTY, SENSEX, FINNIFTY options
- ✅ **ML-Powered Predictions**: Regime classification + direction models
- ✅ **Real-time Risk Management**: 7-point pre-trade validation + kill switches
- ✅ **High Availability**: Database replication with automatic failover
- ✅ **Comprehensive Monitoring**: Prometheus + Grafana dashboards
- ✅ **Multiple Execution Modes**: Paper, Shadow, Live, Backtest

---

## 🚀 Quick Start

### Prerequisites

- **Docker Desktop** (v24+) with Docker Compose v2
- **PowerShell** 5.1+ (Windows) or Bash (Linux/Mac)
- **16GB RAM** minimum (32GB recommended for full stack)
- **Zerodha Kite Connect** API subscription

### 1. Clone and Configure

```powershell
# Clone the repository
git clone <repository-url> MFT
cd MFT

# Copy credentials template
cp config/credentials.yaml.example config/credentials.yaml

# Edit credentials with your Zerodha API details
notepad config/credentials.yaml
```

### 2. Configure Credentials

Edit `config/credentials.yaml` with your details:

```yaml
zerodha:
  api_key: "your_api_key_here"
  api_secret: "your_api_secret_here"
  user_id: "YOUR_CLIENT_ID"
  access_token: ""  # Update daily after login
```

### 3. Start the System

```powershell
# Start all services (first run will build images)
docker-compose up -d

# Check service status
docker-compose ps

# View logs
docker-compose logs -f
```

### 4. Verify Installation

```powershell
# Run smoke tests
python scripts/smoke_test.py

# Check service health
curl http://localhost:8007/health  # Risk Engine
curl http://localhost:8003/health  # Feature Engine
```

### 5. Access Dashboards

| Dashboard | URL | Credentials |
|-----------|-----|-------------|
| **Grafana** | http://localhost:3001 | admin / admin |
| **Prometheus** | http://localhost:9090 | - |
| **Traefik** | http://localhost:8084 | - |

---

## 🏗️ Architecture

### System Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              MFT Trading System                             │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐                  │
│  │ Market Data  │───▶│  Order Book  │───▶│   Feature    │                  │
│  │   Gateway    │    │   Service    │    │   Engine     │                  │
│  │   :8001      │    │   :8002      │    │   :8003      │                  │
│  └──────────────┘    └──────────────┘    └──────┬───────┘                  │
│         │                                       │                          │
│         ▼                                       ▼                          │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐                  │
│  │  Zerodha     │    │  Prediction  │◀───│   Strategy   │                  │
│  │  WebSocket   │    │   Engine     │    │    Engine    │                  │
│  │              │    │   :8004      │    │   :8005/8015 │                  │
│  └──────────────┘    └──────────────┘    └──────┬───────┘                  │
│                                                 │                          │
│                                                 ▼                          │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐                  │
│  │   Broker     │◀───│     OMS      │◀───│    Risk      │                  │
│  │   Adapter    │    │   Service    │    │   Engine     │                  │
│  │   :8010      │    │   :8008      │    │   :8007      │                  │
│  └──────────────┘    └──────────────┘    └──────────────┘                  │
│                                                                             │
├─────────────────────────────────────────────────────────────────────────────┤
│                            Supporting Services                              │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐                  │
│  │  External    │    │   ML         │    │  Simulator   │                  │
│  │   Data       │    │  Engine      │    │   Engine     │                  │
│  │   :8012      │    │   :8014      │    │   :8006      │                  │
│  └──────────────┘    └──────────────┘    └──────────────┘                  │
│                                                                             │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐                  │
│  │  Position    │    │  Monitoring  │    │  Backtest    │                  │
│  │   Sizing     │    │  Service     │    │   Service    │                  │
│  │   :8009      │    │   :8011      │    │   :8013      │                  │
│  └──────────────┘    └──────────────┘    └──────────────┘                  │
│                                                                             │
├─────────────────────────────────────────────────────────────────────────────┤
│                            Data Infrastructure                              │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌────────────────────────┐  ┌──────────────────┐  ┌────────────────────┐  │
│  │   TimescaleDB Cluster  │  │  Redis Cluster   │  │  PostgreSQL        │  │
│  │   Primary    :5434     │  │  Master   :6379  │  │  Primary   :5432   │  │
│  │   Standby    :5435     │  │  Replica  :6380  │  │  Standby   :5433   │  │
│  │   Pgpool     :5436     │  │  Sentinel :26379 │  │  Pgpool    :5430   │  │
│  └────────────────────────┘  └──────────────────┘  └────────────────────┘  │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Service Details

| Service | Port | Language | Purpose |
|---------|------|----------|---------|
| **Market Data Gateway** | 8001 | Python | WebSocket market data from Zerodha |
| **Order Book Service** | 8002 | Python | L2 order book management |
| **Feature Engine** | 8003 | Python | Real-time feature calculation |
| **Prediction Engine** | 8004 | Python | ML model inference (regime + direction) |
| **Strategy Engine** | 8005/8015 | Python | Trade signal generation |
| **Simulator Engine** | 8006 | Python | Backtesting & simulation |
| **Risk Engine** | 8007 | Python | Pre-trade validation + kill switches |
| **OMS** | 8008 | Python | Order lifecycle management |
| **Position Sizing** | 8009 | Python | Dynamic position sizing |
| **Broker Adapter** | 8010 | Python | Zerodha API integration |
| **Monitoring** | 8011 | Python | Metrics & Telegram alerts |
| **External Data** | 8012 | Python | NSE scraping, FII/DII data |
| **Backtest Service** | 8013 | Python | Historical backtesting |
| **ML Engine** | 8014 | Python | Model training & management |

### Database Architecture

| Database | Role | Port | Purpose |
|----------|------|------|---------|
| **TimescaleDB Primary** | Read/Write | 5434 | OHLCV, ticks, options chain |
| **TimescaleDB Standby** | Read-only | 5435 | Query load balancing |
| **TimescaleDB Pgpool** | Load Balancer | 5436 | Connection pooling, failover |
| **PostgreSQL Primary** | Read/Write | 5432 | Orders, trades, positions |
| **PostgreSQL Standby** | Read-only | 5433 | Query replica |
| **PostgreSQL Pgpool** | Load Balancer | 5430 | Connection pooling, failover |
| **Redis Master** | Read/Write | 6379 | Cache, streams, hot data |
| **Redis Replica** | Read-only | 6380 | Read scaling |
| **Redis Sentinel** | HA Manager | 26379-81 | Automatic failover |

---

## ⚙️ Configuration

### Configuration Files

| File | Purpose |
|------|---------|
| `config/credentials.yaml` | API keys, database passwords (NEVER commit!) |
| `config/trading_config.yaml` | Trading hours, capital, position limits |
| `config/risk_config.yaml` | Risk parameters, kill switches, Greek limits |
| `config/services_config.yaml` | Service ports, Redis streams, DB pools |
| `config/strategy_config.yaml` | Strategy parameters and thresholds |

### Environment Variables

Key environment variables (set in `.env` or `docker-compose.override.yml`):

```bash
# Execution Mode
EXECUTION_MODE=paper           # paper | live | shadow | backtest

# Logging
LOG_LEVEL=INFO                 # DEBUG | INFO | WARNING | ERROR

# Database Passwords (override defaults)
POSTGRES_PASSWORD=your_secure_password
REDIS_PASSWORD=your_redis_password
TIMESCALE_PASSWORD=your_timescale_password

# Zerodha API
KITE_API_KEY=your_api_key
KITE_API_SECRET=your_api_secret

# Telegram Alerts
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id
```

### Execution Modes

| Mode | Description | Use Case |
|------|-------------|----------|
| `paper` | Live data, simulated execution | Testing strategies with real market |
| `live` | Real orders via Zerodha | Production trading |
| `shadow` | Live data, signals only, no execution | Validate signals before going live |
| `backtest` | Historical data replay | Strategy development |

### Daily Token Refresh

Zerodha requires daily login. After logging in:

```powershell
# Run token refresh script
.\scripts\refresh-token.ps1

# Or manually update in credentials.yaml
access_token: "your_new_access_token"
```

---

## 📈 Trading Strategies

### Implemented Strategies

1. **Momentum Breakout**
   - Identifies breakout patterns
   - Uses debit spreads for directional trades

2. **Range Trading**
   - Trades mean-reversion in consolidation
   - Uses credit spreads

3. **Expiry Day Strategy**
   - Special handling for weekly expiry
   - Theta capture strategies

4. **IV Crush Spread**
   - Post-event volatility decay trades
   - Iron condors and butterflies

### Position Structures

| Structure | Risk Profile | Use Case |
|-----------|--------------|----------|
| Bull Call Spread | Defined risk, bullish | Breakouts |
| Bear Put Spread | Defined risk, bearish | Breakdowns |
| Iron Condor | Neutral, range-bound | Low volatility |
| Straddle | Volatile, directional unknown | Pre-event |

---

## 🛡️ Risk Management

### Pre-Trade Validation (7-Point Check)

1. ✅ Market hours validation
2. ✅ Daily loss limit check
3. ✅ Position limit check
4. ✅ Margin requirement validation
5. ✅ Greek exposure limits
6. ✅ Liquidity check (bid-ask spread, volume)
7. ✅ Kill switch status

### Kill Switches

| Switch | Trigger | Action |
|--------|---------|--------|
| **Daily Loss** | 1.5% capital loss | Flatten all, disable for day |
| **Consecutive Loss** | 3 losses in row | Pause 30 min, reduce size 50% |
| **IV Spike** | >20% IV change in 5 min | No new trades |
| **API Health** | Latency >500ms | No new trades |
| **End of Day** | 15:15 IST | Force exit all positions |
| **Emergency** | Manual trigger | Flatten all, full disable |

---

## 🧪 Testing Modes

### Available Testing Commands

```powershell
# Unit Tests
docker-compose -f docker-compose.test.yml run unit-tests

# Backtest with specific dates
python scripts/run_backtest_e2e.py --start 2025-01-01 --end 2025-01-31

# Historical Replay (100x speed)
python scripts/replay.py --start 2025-01-01 --end 2025-01-15 --speed 100

# Market Simulation
python scripts/simulate.py --scenario volatile --days 10

# Smoke Tests
python scripts/smoke_test.py
```

### Testing When Markets Are Closed

```powershell
# Option 1: Replay historical data
docker-compose exec simulator-engine python -m replay \
    --start 2025-01-01 --end 2025-01-31 --speed 100

# Option 2: Market simulator (synthetic data)
docker-compose exec simulator-engine python -m simulate \
    --scenario high_volatility --days 10

# Option 3: Unit tests (no market data needed)
pytest tests/python/ -v
```

---

## 📊 Monitoring

### Grafana Dashboards

Access at http://localhost:3001 (admin/admin):

1. **System Overview** - All services health
2. **Trading Performance** - P&L, trades, win rate
3. **Risk Dashboard** - Greek exposure, kill switch status
4. **Latency Metrics** - Service response times
5. **Database Health** - Replication lag, connections

### Key Metrics

```bash
# Service health check
curl http://localhost:8007/health

# Risk metrics
curl http://localhost:8007/metrics

# Feature engine stats
curl http://localhost:8003/stats

# Current positions
curl http://localhost:8007/positions
```

### Telegram Alerts

Configure in `config/credentials.yaml`:

```yaml
telegram:
  enabled: true
  bot_token: "your_bot_token"
  chat_ids:
    critical: "your_chat_id"
    high: "your_chat_id"
```

Alert levels:
- **CRITICAL**: Kill switch activated, system errors
- **HIGH**: Large losses, API disconnection
- **MEDIUM**: Order fills, daily summary
- **LOW**: Debug information

---

## 📖 Documentation

| Document | Description |
|----------|-------------|
| [API Reference](./docs/api.md) | All API endpoints with examples |
| [Deployment Guide](./docs/deployment.md) | Production deployment steps |
| [Operations Guide](./docs/operations.md) | Daily operations procedures |
| [System Design](./system_design.md) | Complete architecture specs |
| [Testing Guide](./docs/TESTING.md) | Testing procedures |

---

## 🔧 Troubleshooting

### Common Issues

**Services not starting:**
```powershell
# Check Docker resources
docker system df
docker system prune -f

# Rebuild images
docker-compose build --no-cache
```

**Database connection errors:**
```powershell
# Check database health
docker-compose exec postgres-primary pg_isready
docker-compose exec redis-master redis-cli PING
```

**API token expired:**
```powershell
# Refresh Zerodha token
.\scripts\refresh-token.ps1
```

**High memory usage:**
```powershell
# Scale down non-essential services
docker-compose stop ml-engine simulator-engine backtest
```

---

## ⚠️ Disclaimer

**IMPORTANT**: This trading system is for educational and personal use. Trading in options involves substantial risk of loss. Key warnings:

- ⚠️ **No Guarantee of Profit**: Past performance is not indicative of future results
- ⚠️ **Capital at Risk**: Only trade with money you can afford to lose
- ⚠️ **Test Thoroughly**: Always test in paper mode before live trading
- ⚠️ **Understand the System**: Know how each component works before deployment
- ⚠️ **Monitor Actively**: Never leave live trading unattended

---

## 📄 License

Private - All rights reserved

---

<div align="center">

**Built with ❤️ for algorithmic trading**

</div>
