# MFT - Medium-Frequency Trading System

A production-grade automated trading system for Indian Index Options (NIFTY/BANKNIFTY) on NSE via Zerodha.

## 🎯 Overview

This system is designed for:
- **Capital**: ₹1-2 Lakhs
- **Trades**: 1-3 per day
- **Strategy**: Volatility + Structure-based edges
- **Risk**: Maximum 0.3% per trade, 1.5% daily
- **Focus**: Defined-risk spreads (no naked options)

## 🏗️ Architecture

Microservices architecture with 12 independent services running in Docker containers:

| Service | Language | Purpose |
|---------|----------|---------|
| Market Data Gateway | C++ | WebSocket market data ingestion |
| Order Book Service | C++ | In-memory L2 order book |
| Feature Engine | C++ | Real-time feature calculation |
| Prediction Engine | C++ + ONNX | ML model inference |
| Strategy Engine | C++ | Trading signal generation |
| OMS Service | C++ | Order lifecycle management |
| Risk Engine | C++ | Pre-trade & real-time risk |
| Position Sizing | C++ | Dynamic position sizing |
| External Data Client | Python | NSE scraping, FII/DII |
| Broker Adapter | C++ | Zerodha API integration |
| Monitoring Service | Python | Metrics & alerts |
| Backtest Service | Python | Historical backtesting |

## 📊 Database Architecture

High-availability clusters with automatic failover:

- **PostgreSQL** (Primary + Standby + Pgpool) - Transactional data
- **Redis** (Master + Replica + Sentinel) - Cache/Hot data
- **TimescaleDB** (Primary + Standby + Pgpool) - Time-series data

## 📈 Trading Strategies

1. **Debit Spread** - Directional MFT with defined risk
2. **Controlled Straddle** - Volatility expansion capture
3. **IV Crush Spread** - Post-event premium decay

## 🛡️ Risk Management

- Pre-trade validation (7-point checklist)
- Real-time P&L monitoring
- Greek limits (Delta, Gamma, Vega)
- Kill switches (daily loss, consecutive losses, time-based)
- Automatic position flattening at 15:15

## 📁 Project Structure

```
MFT/
├── config/           # Configuration files
├── docker/           # Dockerfiles & compose
├── src/              # C++ source code
├── ml/               # Python ML training
├── models/           # ONNX models
├── scripts/          # Utility scripts
├── tests/            # Unit & integration tests
├── system_design.md  # Complete system design
└── plan_of_action.md # Implementation plan
```

## 🚀 Quick Start

```bash
# Clone and setup
cd MFT

# Start all services
docker-compose up -d

# Check status
docker-compose ps

# View logs
docker-compose logs -f
```

## 🧪 Testing Modes

| Mode | Command | Use Case |
|------|---------|----------|
| **Unit Tests** | `docker-compose -f docker-compose.test.yml run unit-tests` | Component testing |
| **Backtest** | `python backtest.py --strategy all` | Historical validation |
| **Replay** | `python replay.py --speed 100` | Test when markets closed |
| **Simulator** | `python simulate.py --scenario volatile` | Edge case testing |
| **Shadow** | `EXECUTION_MODE=shadow docker-compose up` | Live data, no execution |
| **Paper** | `EXECUTION_MODE=paper docker-compose up` | Live data, virtual trades |
| **Live** | `EXECUTION_MODE=live docker-compose up` | Real trading |

### Testing When Markets Are Off

```bash
# Option 1: Replay historical data (100x speed)
docker-compose exec backtest-service python replay.py \
    --start 2025-01-01 --end 2025-01-31 --speed 100

# Option 2: Run market simulator
docker-compose exec backtest-service python simulate.py \
    --scenario high_volatility --days 10

# Option 3: Run unit tests (no market data needed)
docker-compose -f docker-compose.test.yml run unit-tests
```

## 📖 Documentation

- [System Design](./system_design.md) - Complete architecture & specifications
- [Plan of Action](./plan_of_action.md) - Implementation timeline & phases
- [**Development Prompts**](./prompts.md) - **Step-by-step prompts to build the system** ⭐

## ⚠️ Disclaimer

This trading system is for educational purposes. Trading in options involves substantial risk of loss. Past performance is not indicative of future results. Always test thoroughly in paper trading before live deployment.

## 📄 License

Private - All rights reserved

