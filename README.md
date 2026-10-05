# MFT — High-Performance Medium-Frequency Trading System

<div align="center">

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge)](https://opensource.org/licenses/MIT)
[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![C++](https://img.shields.io/badge/C++-17-00599C?style=for-the-badge&logo=c%2B%2B&logoColor=white)](https://isocpp.org/)
[![Next.js](https://img.shields.io/badge/Next.js-14.1-000000?style=for-the-badge&logo=next.js&logoColor=white)](https://nextjs.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)
[![Security Audit](https://img.shields.io/badge/Secrets%20Audit-Zero%20Leaks%20Passed-brightgreen?style=for-the-badge&logo=shield)](./scripts/security_audit.py)

**Production-grade, microservices-driven automated trading infrastructure for Indian Index Options (NIFTY 50, BANK NIFTY, FIN NIFTY, SENSEX) on NSE/BSE via Zerodha Kite Connect.**

[🚀 Quick Start](#-quick-start) • [🏗️ Architecture](#-system-architecture) • [🖥️ Web UI Dashboard](#-nextjs-web-dashboard) • [🛡️ Risk Management](#️-risk-management--kill-switches) • [🔒 Security & Credential Hygiene](#-security--credential-hygiene) • [⚖️ License & Patents](#-license-copyright--patents)

</div>

---

## ⚡ Executive Summary

MFT is a containerized, event-driven trading platform purpose-built for defined-risk option strategies with strict risk containment, low-latency execution, real-time feature extraction, and ML-driven market regime detection.

| Core Metric | Target Specification |
|:---|:---|
| **Underlying Instruments** | NIFTY 50 (`256265`), BANK NIFTY (`260105`), FIN NIFTY (`257801`), SENSEX |
| **Trading Style** | Defined-risk debit/credit spreads, iron condors, volatility crush |
| **Max Trades / Day** | 1 to 5 high-conviction trades |
| **Capital Allocation** | ₹1,00,000 – ₹2,00,000 per active account |
| **Max Risk per Trade** | **≤ 0.3%** of total capital |
| **Daily Hard Stop Loss** | **≤ 1.5%** of capital (Automated kill switch) |
| **Execution Architecture** | Hybrid C++17 ultra-fast engine + Python ML services + Next.js 14 UI |
| **Supported Modes** | `paper` (simulated execution), `shadow` (signals only), `live` (Zerodha API) |

---

## 🚀 Quick Start

<details open>
<summary><b>Click to expand / collapse 5-minute setup guide</b></summary>

### 1. Prerequisites
- **Docker Desktop 24+** & Docker Compose v2
- **Node.js 18+** & npm
- **Python 3.10+**
- **Zerodha Kite Connect Developer Account** ([developers.kite.trade](https://developers.kite.trade/))

### 2. Clone and Configure Environment

```bash
# Clone the repository
git clone https://github.com/<your-username>/MFT.git
cd MFT

# Create your private environment file from the template
cp .env.example .env

# Verify repository security before doing anything
npm run audit:secrets
```

### 3. Set Up Your Environment Variables

Open `.env` in your editor and provide your Zerodha and database values:

```env
# Zerodha Kite Connect
KITE_API_KEY=your_kite_api_key_here
KITE_API_SECRET=your_kite_api_secret_here
KITE_USER_ID=your_zerodha_client_id

# Execution Mode: paper (recommended for testing) | shadow | live
EXECUTION_MODE=paper
MFT_ENVIRONMENT=development
```

> **Security Note**: Never commit `.env` or `credentials.yaml`. Both are strictly ignored by `.gitignore`.

### 4. Daily Zerodha Authentication

Zerodha enforces mandatory daily 2FA login expiring at ~6:00 AM IST:

```bash
# Windows
.\scripts\mft.bat token

# Or visit the authorization URL directly:
# https://kite.zerodha.com/connect/login?api_key=YOUR_API_KEY&v=3
```
After login, copy your `request_token`, generate your daily session, and export `KITE_ACCESS_TOKEN`.

### 5. Launch the System

```bash
# Start backend microservices and databases
docker-compose up -d

# Start the Next.js Web Dashboard
npm run dev

# Open in browser: http://localhost:3000
```

</details>

---

## 🏗️ System Architecture

```
                                  ┌────────────────────────┐
                                  │   Zerodha Kite Connect │
                                  │  WebSocket / REST API  │
                                  └───────────┬────────────┘
                                              │ WSS / HTTP
                                              ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                                   MFT Microservices                                    │
│                                                                                        │
│   ┌────────────────────┐       ┌────────────────────┐       ┌─────────────────────┐    │
│   │ Market Data Gateway│──────▶│ Order Book Service │──────▶│   Feature Engine    │    │
│   │    (Port 8001)     │       │    (Port 8002)     │       │     (Port 8003)     │    │
│   └────────────────────┘       └────────────────────┘       └──────────┬──────────┘    │
│             │                            ▲                             │               │
│             ▼                            │                             ▼               │
│   ┌────────────────────┐                 │                  ┌─────────────────────┐    │
│   │   Redis Streams    │─────────────────┘                  │  Prediction Engine  │    │
│   │    (Port 6379)     │                                    │     (Port 8004)     │    │
│   └────────────────────┘                                    └──────────┬──────────┘    │
│             ▲                                                          │               │
│             │                                                          ▼               │
│   ┌────────────────────┐       ┌────────────────────┐       ┌─────────────────────┐    │
│   │ Broker Adapter /   │◀──────│  Order Management  │◀──────│   Strategy Engine   │    │
│   │ Execution (:8010)  │       │    OMS (:8008)     │       │   (:8005 / :8015)   │    │
│   └────────────────────┘       └────────────────────┘       └──────────▲──────────┘    │
│                                          ▲                             │               │
│                                          └──────────────┬──────────────┘               │
│                                                         │                              │
│                                              ┌────────────────────┐                    │
│                                              │ Risk Engine (:8007)│                    │
│                                              │ (7-Point Checks)   │                    │
│                                              └────────────────────┘                    │
└───────────────────────────────────────────────────────┬────────────────────────────────┘
                                                        │
                                                        ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                              Next.js 14 Real-Time Dashboard                            │
│                  Live Charts • Order Flow • Risk Monitor • Kill Switches               │
│                                   http://localhost:3000                                │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 🖥️ Next.js Web Dashboard

The trading dashboard provides real-time oversight and manual control:

<details open>
<summary><b>Dashboard Capabilities & Routes</b></summary>

| Route | Feature | Key Metrics / Actions |
|:---|:---|:---|
| `/` | **Command Center** | Real-time P&L, Daily Drawdown, Win-Loss Ratio, Position Monitor |
| `/trading` | **Execution Desk** | Live Order Book (L2), Level 2 Depth, Options Greeks (Delta, Vega, Theta) |
| `/strategies`| **Strategy Control** | Active strategy toggles, parameter adjustment, allocation sliders |
| `/risk` | **Risk Cockpit** | VaR, Greek limits, 7-point pre-trade checks, **Emergency Kill Switch** |
| `/ml` | **Intelligence Center** | Regime classification, volatility forecasts, directional probabilities |
| `/backtest` | **Replay & Backtest** | Historical simulation, strategy replay up to 100x speed |
| `/orders` | **Order Ledger** | Audited order history, fill prices, slippage analytics |
| `/system` | **Health & Telemetry**| Microservices latency, database replication lag, Redis memory |

</details>

---

## 🛡️ Risk Management & Kill Switches

Risk mitigation is authoritative and hardware/software decoupled. No trade can bypass the 7-Point Pre-Trade Validator:

```
[Signal Generated] 
       │
       ▼
 [1. Market Hours Check (09:15 - 15:15 IST)] ────▶ FAIL ──▶ Reject Trade
       │ Pass
       ▼
 [2. Daily Loss Limit Check (< 1.5% Capital)] ───▶ FAIL ──▶ Flatten & Lock
       │ Pass
       ▼
 [3. Max Capital Allocation (< 0.3% Risk)] ──────▶ FAIL ──▶ Resize / Reject
       │ Pass
       ▼
 [4. Margin & Buying Power Validation] ──────────▶ FAIL ──▶ Reject Trade
       │ Pass
       ▼
 [5. Portfolio Greek Constraints (Delta/Vega)] ──▶ FAIL ──▶ Reject Trade
       │ Pass
       ▼
 [6. Liquidity & Spread Tolerance Check] ────────▶ FAIL ──▶ Reject Trade
       │ Pass
       ▼
 [7. System Health & Kill Switch Inactive] ───────▶ FAIL ──▶ Halt Execution
       │ Pass
       ▼
[Route to Broker Adapter via OMS]
```

### Automated Circuit Breakers

| Circuit Breaker | Trigger Threshold | Automated Action |
|:---|:---|:---|
| **Daily Drawdown Limit** | 1.5% loss on starting capital | Immediately cancels open orders, market-flattens positions, disables trading for the session. |
| **Consecutive Loss Limit**| 3 consecutive losing trades | 30-minute mandatory cooldown; cuts subsequent lot sizes by 50%. |
| **Implied Volatility Spike**| IV index shifts > 20% in < 5 min | Blocks new entry orders; switches to delta-neutral defense mode. |
| **API Latency Anomaly** | Broker round-trip latency > 500ms | Enters degraded state; prohibits new order placement until latency normalizes. |
| **End of Session Square-Off** | 15:15 IST | Automatically squares off all intraday index option positions. |
| **Manual Kill Switch** | Single click in UI or CLI | Hard emergency flatten: market-exits all open positions across all instruments. |

---

## 🔒 Security & Credential Hygiene

<details open>
<summary><b>Zero-Credential Storage Policy</b></summary>

This repository enforces a strict zero-credential baseline:

1. **No Hardcoded Secrets**: All API keys, tokens, database passwords, and Telegram tokens are supplied strictly via environment variables or uncommitted local configuration.
2. **Automated Security Audit Script**: Included in `scripts/security_audit.py`. Run anytime:
   ```bash
   npm run audit:secrets
   # or
   python3 scripts/security_audit.py
   ```
3. **Pre-Commit Enforcement**: The repository `.gitignore` automatically blocks `.env*`, `credentials.yaml`, certificate files (`*.pem`, `*.key`), and temporary test result artifacts from being staged or committed.
4. **Masked Telemetry**: All loggers, REST endpoints, and UI views automatically mask sensitive strings (e.g. `kite_xxxx...xxxx`).

</details>

---

## 📊 Microservices Topology & Port Directory

<details>
<summary><b>Click to view service ports, endpoints, and health checks</b></summary>

| Service Name | Port | Protocol | Health Endpoint | Responsibility |
|:---|:---:|:---:|:---|:---|
| **Market Data Gateway** | `8001` | HTTP / WSS | `GET /health` | Kite WebSocket streaming & tick parsing |
| **Order Book Service** | `8002` | HTTP / TCP | `GET /health` | L2 order book construction & book metrics |
| **Feature Engine** | `8003` | HTTP | `GET /health` | Real-time technical indicators & order flow features |
| **Prediction Engine** | `8004` | HTTP | `GET /health` | Machine learning inference & regime scoring |
| **Strategy Engine** | `8005` | HTTP | `GET /health` | Options signal generation & spread assembly |
| **Simulator Engine** | `8006` | HTTP | `GET /health` | Paper trading & historical candle replay |
| **Risk Engine** | `8007` | HTTP | `GET /health` | 7-point validation, Greek limits, kill switches |
| **Order Management (OMS)** | `8008` | HTTP | `GET /health` | Order state machine, lifecycle tracking |
| **Position Sizing** | `8009` | HTTP | `GET /health` | Dynamic lot sizing & margin calculation |
| **Broker Adapter** | `8010` | HTTP | `GET /health` | Zerodha Kite API client & rate-limit handling |
| **Monitoring Service** | `8011` | HTTP | `GET /health` | Prometheus metrics exporter & Telegram alerts |
| **External Data Service** | `8012` | HTTP | `GET /health` | NSE macro indicators, PCR, FII/DII data |
| **Backtest Engine** | `8013` | HTTP | `GET /health` | High-throughput historical backtesting |
| **ML Engine** | `8014` | HTTP | `GET /health` | Model training, validation, and serialization |
| **WebSocket Bridge** | `8020` | WSS | `GET /health` | Real-time push bridge to Next.js dashboard |
| **Next.js Dashboard** | `3000` | HTTP | `GET /` | Web UI frontend |
| **PostgreSQL Primary** | `5432` | TCP | `pg_isready` | Transactional data storage |
| **TimescaleDB Primary** | `5434` | TCP | `pg_isready` | High-volume time-series storage |
| **Redis Master** | `6379` | TCP | `redis-cli PING` | Fast memory cache & stream broker |

</details>

---

## 🧪 Testing, Simulation & Replay

When markets are closed, you can test strategies using the built-in market simulator and historical replay engine:

```bash
# 1. Run full unit and integration test suite
pytest tests/ -v

# 2. Run historical replay (100x speed for testing signals)
python3 scripts/replay.py --start 2026-01-01 --end 2026-01-31 --speed 100

# 3. Synthetic market simulation under volatile market conditions
python3 scripts/simulate.py --scenario high_volatility --days 5

# 4. Verify system smoke test
python3 scripts/smoke_test.py
```

---

## ⚖️ License, Copyright & Patents

### MIT License
This project is licensed under the **MIT License**. You are free to use, modify, distribute, and integrate this software in private or commercial settings, provided the copyright notice and license are retained.

See the full [LICENSE](./LICENSE) text.

### Copyright Notice
```
Copyright (c) 2026 Susreel Somavarapu and MFT Trading System Contributors
All rights reserved.
```

### Patent Grant & Defensive Termination
This repository is released with an explicit patent grant and defensive termination clause protecting contributors and licensees against patent litigation. Refer to [PATENTS.md](./PATENTS.md) and [NOTICE.md](./NOTICE.md) for full terms.

---

## ⚠️ Regulatory & Financial Risk Disclaimer

> **IMPORTANT LEGAL & FINANCIAL NOTICE**  
> 
> 1. **No Financial or Investment Advice**: The software, code, algorithms, models, and strategies in this repository are published solely for educational, algorithmic research, and developer demonstration purposes. Nothing contained herein constitutes investment advice, financial planning, or a solicitation to trade securities.
> 2. **High Risk of Derivative Trading**: Trading options on Indian exchanges (NSE/BSE) carries substantial risk of monetary loss. The majority of individual traders in the derivatives segment incur financial losses. Never trade with capital you cannot afford to lose.
> 3. **Regulatory Compliance**: Users are independently responsible for ensuring full compliance with the Securities and Exchange Board of India (SEBI), exchange guidelines, and broker terms of service.
> 4. **No Warranties**: The authors, contributors, and copyright holders disclaim all liability for any direct, indirect, incidental, or consequential damages resulting from the use or execution of this software. Always test thoroughly in paper trading mode before considering live deployment.
