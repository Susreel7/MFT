# MFT Trading System - Scripts Reference

## Quick Reference

| Script | Purpose | Usage |
|--------|---------|-------|
| `mft.bat` | Master control script | `mft start`, `mft stop`, `mft test` |
| `run-tests.bat` | Test runner | `run-tests all`, `run-tests unit` |
| `test-mft-system.ps1` | Comprehensive system tests | `.\test-mft-system.ps1` |
| `test-zerodha-api.ps1` | Kite API testing & token refresh | `.\test-zerodha-api.ps1` |
| `test_postgres_failover.ps1` | PostgreSQL failover testing | `.\test_postgres_failover.ps1` |
| `test_redis_failover.ps1` | Redis failover testing | `.\test_redis_failover.ps1` |

---

## `mft.bat` - Master Control Script

The primary script for all MFT system operations.

### Docker Operations

```batch
# Start all services
mft start

# Start only databases
mft start-db

# Start only applications (requires DBs running)
mft start-apps

# Stop all services
mft stop

# Restart all services
mft restart

# Show service status
mft status

# View logs (all or specific service)
mft logs
mft logs market-data-gateway

# Remove everything (containers, volumes, networks)
mft clean

# Rebuild all Docker images
mft rebuild
```

### Testing

```batch
# Run full test suite
mft test

# Test database connectivity only
mft test-db

# Test Kite API connectivity
mft test-api

# Test service health
mft test-services
```

### Utilities

```batch
# Show how to refresh Kite token
mft token

# Show all service ports
mft ports

# Quick health check
mft health

# Open shell in container
mft shell postgres-primary
mft shell redis-master
```

---

## `run-tests.bat` - Test Runner

Unified test runner for all test types.

```batch
# Run all tests
run-tests all

# Run unit tests only (no Docker required)
run-tests unit

# Run integration tests (requires Docker)
run-tests integration

# Run load/performance tests
run-tests load

# Test Kite API
run-tests api

# Test databases
run-tests db

# Test services
run-tests services

# Run Python test suite
run-tests python
```

---

## `test-mft-system.ps1` - Comprehensive System Tests

PowerShell script for thorough system testing.

```powershell
# Run with defaults (50 tick burst)
.\test-mft-system.ps1

# Run with custom tick count
.\test-mft-system.ps1 -TickBurstCount 500

# Force historical data mode
.\test-mft-system.ps1 -ForceHistorical
```

### Test Categories
- Database connectivity (PostgreSQL, Redis, TimescaleDB)
- Database replication status
- Service health endpoints
- Inter-service communication (Gateway → Redis → OrderBook)
- Kite API connectivity (when credentials available)
- Historical data API
- Load testing with latency measurements

---

## `test-zerodha-api.ps1` - Kite API Testing

Test Kite Connect API and refresh access tokens.

```powershell
# Test API with existing credentials
.\test-zerodha-api.ps1

# Generate new access token from request token
.\test-zerodha-api.ps1 -RequestToken "your_request_token"
```

### Access Token Refresh Process
1. Open: `https://kite.zerodha.com/connect/login?api_key=YOUR_KEY&v=3`
2. Login with Zerodha credentials
3. Copy `request_token` from redirect URL
4. Run: `.\test-zerodha-api.ps1 -RequestToken "TOKEN"`
5. Update `config/credentials.yaml` with new access token
6. Restart gateway: `mft restart`

---

## `test_postgres_failover.ps1` - PostgreSQL Failover Testing

Test PostgreSQL HA failover through Pgpool.

```powershell
.\test_postgres_failover.ps1
```

### What It Tests
- Connection through Pgpool
- Primary/standby identification
- Failover triggering
- Automatic failback
- Data consistency

---

## `test_redis_failover.ps1` - Redis Failover Testing

Test Redis Sentinel automatic failover.

```powershell
.\test_redis_failover.ps1
```

### What It Tests
- Sentinel cluster health
- Master identification
- Failover triggering
- Replica promotion
- Client reconnection

---

## Directory Structure

```
scripts/
├── mft.bat                    # Master control script
├── run-tests.bat              # Unified test runner
├── test-mft-system.ps1        # Comprehensive system tests
├── test-zerodha-api.ps1       # Kite API testing
├── test_postgres_failover.ps1 # PostgreSQL HA testing
├── test_redis_failover.ps1    # Redis HA testing
└── README.md                  # This file
```

---

## Common Workflows

### Daily Startup
```batch
mft start
mft health
mft test-services
```

### After Code Changes
```batch
mft rebuild
mft restart
run-tests all
```

### Token Refresh (Daily)
```batch
mft token
# Follow instructions to get new token
# Update credentials.yaml
mft restart
```

### Troubleshooting
```batch
mft status
mft logs market-data-gateway
mft test-db
mft test-services
```

### Full System Reset
```batch
mft clean
mft start
run-tests all
```

