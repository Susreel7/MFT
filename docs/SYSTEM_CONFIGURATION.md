# MFT Trading System - Configuration Reference

## Quick Reference Card

### Service Ports

| Service | Container Port | Host Port | Protocol | Description |
|---------|---------------|-----------|----------|-------------|
| PostgreSQL Primary | 5432 | 5432 | TCP | Primary transactional database |
| PostgreSQL Standby | 5432 | 5433 | TCP | Standby replica |
| Pgpool (PostgreSQL) | 5432 | 5430 | TCP | PostgreSQL connection pooler |
| Redis Master | 6379 | 6379 | TCP | Primary cache/streams |
| Redis Replica | 6379 | 6380 | TCP | Redis replica |
| Redis Sentinel 1 | 26379 | 26379 | TCP | Redis HA sentinel |
| Redis Sentinel 2 | 26379 | 26380 | TCP | Redis HA sentinel |
| Redis Sentinel 3 | 26379 | 26381 | TCP | Redis HA sentinel |
| TimescaleDB Primary | 5432 | 5434 | TCP | Primary time-series database |
| TimescaleDB Standby | 5432 | 5435 | TCP | TimescaleDB replica |
| Pgpool (TimescaleDB) | 5432 | 5436 | TCP | TimescaleDB connection pooler |
| Market Data Gateway | 8001 | 8001 | HTTP | Market data service API |
| Order Book Service | 8002 | 8002 | HTTP | Order book service API |

### Network Configuration

| Network | Subnet | Type | Purpose |
|---------|--------|------|---------|
| mft_external | 172.28.0.0/16 | Bridge | External access (APIs, monitoring) |
| mft_internal | 172.29.0.0/16 | Bridge (Internal) | Service-to-service communication |

### Container Names

| Service | Container Name | Hostname |
|---------|---------------|----------|
| PostgreSQL Primary | mft-postgres-primary | postgres-primary |
| PostgreSQL Standby | mft-postgres-standby | postgres-standby |
| Pgpool | mft-pgpool | pgpool |
| Redis Master | mft-redis-master | redis-master |
| Redis Replica | mft-redis-replica | redis-replica |
| Redis Sentinel 1 | mft-redis-sentinel-1 | redis-sentinel-1 |
| Redis Sentinel 2 | mft-redis-sentinel-2 | redis-sentinel-2 |
| Redis Sentinel 3 | mft-redis-sentinel-3 | redis-sentinel-3 |
| TimescaleDB Primary | mft-timescale-primary | timescale-primary |
| TimescaleDB Standby | mft-timescale-standby | timescale-standby |
| TimescaleDB Pgpool | mft-timescale-pgpool | timescale-pgpool |
| Market Data Gateway | mft-market-data-gateway | market-data-gateway |
| Order Book Service | mft-orderbook-service | orderbook-service |

---

## Environment Variables

### Database Credentials

```bash
# PostgreSQL
POSTGRES_USER=mft_admin
POSTGRES_PASSWORD=your_secure_postgres_password
POSTGRES_DB=mft_trading
POSTGRES_REPLICATION_USER=replicator
POSTGRES_REPLICATION_PASSWORD=your_secure_repl_password

# TimescaleDB
TIMESCALE_USER=mft_admin
TIMESCALE_PASSWORD=your_secure_timescale_password
TIMESCALE_DB=mft_timeseries
TIMESCALE_REPLICATION_USER=ts_replicator
TIMESCALE_REPLICATION_PASSWORD=ts_repl_password

# Redis
REDIS_PASSWORD=redis_secure_password
REDIS_MASTER_NAME=mymaster

# Pgpool
PGPOOL_ADMIN_USER=pgpool_admin
PGPOOL_ADMIN_PASSWORD=pgpool_admin_password
```

### Service Configuration

```bash
# Market Data Gateway
KITE_API_KEY=your_api_key
KITE_ACCESS_TOKEN=your_access_token
REDIS_HOST=redis-master
REDIS_PORT=6379
API_PORT=8001
DEFAULT_INSTRUMENTS=256265,260105
OPERATING_MODE=auto  # auto | realtime | historical

# Order Book Service
ORDERBOOK_HOST=0.0.0.0
ORDERBOOK_PORT=8002
TICK_STREAM=mft:ticks
DEPTH_STREAM=mft:depth
OI_STREAM=mft:oi
CONSUMER_GROUP=orderbook_service
BATCH_SIZE=100
VWAP_WINDOW_SEC=300
```

---

## API Endpoints

### Market Data Gateway (Port 8001)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Service health check |
| `/stats` | GET | Service statistics |
| `/ready` | GET | Readiness check |
| `/api/ltp?i=token1,token2` | GET | Last traded price |
| `/api/ohlc?i=token1,token2` | GET | OHLC data |
| `/api/quote?i=token1,token2` | GET | Full quote |
| `/api/historical/{token}?from=&to=&interval=` | GET | Historical candles |
| `/subscribe` | POST | Subscribe to instruments |
| `/unsubscribe` | POST | Unsubscribe from instruments |
| `/subscriptions` | GET | List active subscriptions |

### Order Book Service (Port 8002)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Service health check |
| `/stats` | GET | Service statistics |
| `/book/{instrument_token}` | GET | L2 order book snapshot |
| `/vwap/{instrument_token}` | GET | VWAP value |
| `/spread/{instrument_token}` | GET | Bid-ask spread |
| `/imbalance/{instrument_token}` | GET | Order flow imbalance |
| `/oi/{instrument_token}` | GET | Open interest |

---

## Redis Streams

### Stream Keys

| Stream Key | Producer | Consumer | Data Type |
|------------|----------|----------|-----------|
| `mft:ticks` | Market Data Gateway | Order Book Service | Tick data (JSON) |
| `mft:depth` | Market Data Gateway | Order Book Service | Market depth (JSON) |
| `mft:oi` | Market Data Gateway | Order Book Service | Open interest (JSON) |
| `mft:bars:30s` | Market Data Gateway | Strategy Engine | 30-second OHLCV bars |
| `mft:bars:1m` | Market Data Gateway | Strategy Engine | 1-minute OHLCV bars |

### Consumer Groups

| Group Name | Stream | Purpose |
|------------|--------|---------|
| `orderbook_service` | `mft:ticks`, `mft:depth` | Order book updates |
| `strategy_engine` | `mft:bars:*` | Strategy signal generation |
| `risk_monitor` | `mft:ticks` | Risk monitoring |

---

## Docker Volumes

| Volume Name | Mount Point | Purpose |
|-------------|-------------|---------|
| `mft_postgres_data` | `/var/lib/postgresql/data` | PostgreSQL primary data |
| `mft_postgres_standby_data` | `/var/lib/postgresql/data` | PostgreSQL standby data |
| `mft_redis_data` | `/data` | Redis master persistence |
| `mft_redis_replica_data` | `/data` | Redis replica persistence |
| `mft_timescale_data` | `/var/lib/postgresql/data` | TimescaleDB primary data |
| `mft_timescale_standby_data` | `/var/lib/postgresql/data` | TimescaleDB standby data |
| `mft_logs` | `/var/log/*` | Application logs |
| `mft_models` | `/app/models` | ML model storage |
| `mft_config` | `/app/config` | Configuration files |
| `mft_backtest_data` | `/app/data` | Backtest historical data |

---

## Connection Strings

### PostgreSQL
```
# Primary
postgresql://mft_admin:<POSTGRES_PASSWORD>@localhost:5432/mft_trading

# Via Pgpool (load balanced)
postgresql://mft_admin:<POSTGRES_PASSWORD>@localhost:5430/mft_trading
```

### TimescaleDB
```
# Primary
postgresql://mft_admin:<TIMESCALE_PASSWORD>@localhost:5434/mft_timeseries

# Via Pgpool (load balanced)
postgresql://mft_admin:<TIMESCALE_PASSWORD>@localhost:5436/mft_timeseries
```

### Redis
```
# Direct
redis://:redis_secure_password@localhost:6379

# With Sentinel (for HA)
redis-sentinel://:redis_secure_password@localhost:26379,localhost:26380,localhost:26381/mymaster
```

---

## Common Instrument Tokens

| Instrument | Token | Exchange | Description |
|------------|-------|----------|-------------|
| NIFTY 50 | 256265 | NSE | Nifty 50 Index |
| NIFTY BANK | 260105 | NSE | Bank Nifty Index |
| RELIANCE | 738561 | NSE | Reliance Industries |
| HDFC BANK | 341249 | NSE | HDFC Bank |
| TCS | 2953217 | NSE | Tata Consultancy Services |

---

## Health Check URLs

```bash
# Market Data Gateway
curl http://localhost:8001/health
curl http://localhost:8001/stats

# Order Book Service
curl http://localhost:8002/health
curl http://localhost:8002/stats

# PostgreSQL (via psql)
docker exec mft-postgres-primary pg_isready -U mft_admin

# Redis (via redis-cli)
docker exec mft-redis-master redis-cli ping

# TimescaleDB (via psql)
docker exec mft-timescale-primary pg_isready -U mft_admin
```

---

## Troubleshooting Quick Commands

```bash
# View all container status
docker ps --filter "name=mft-"

# View logs for specific service
docker logs mft-market-data-gateway --tail 100 -f

# Check Redis streams
docker exec mft-redis-master redis-cli XLEN mft:ticks
docker exec mft-redis-master redis-cli XINFO STREAM mft:ticks

# Check PostgreSQL replication
docker exec mft-postgres-primary psql -U mft_admin -d mft_trading -c "SELECT * FROM pg_stat_replication"

# Check Redis Sentinel status
docker exec mft-redis-sentinel-1 redis-cli -p 26379 SENTINEL master mymaster

# Restart a specific service
docker restart mft-market-data-gateway

# Full system restart
cd scripts && mft.bat restart
```

---

## File Locations

| Purpose | Path |
|---------|------|
| Main compose file | `docker-compose.yml` |
| Services override | `docker-compose.services.yml` |
| Environment template | `docker/env.template` |
| Credentials | `config/credentials.yaml` |
| Trading config | `config/trading_config.yaml` |
| Risk config | `config/risk_config.yaml` |
| Strategy config | `config/strategy_config.yaml` |
| Master script | `scripts/mft.bat` |
| Test script | `scripts/test-mft-system.ps1` |
| Python tests | `tests/python/` |

