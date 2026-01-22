# MFT Trading System - Deployment Guide

This guide covers deploying the MFT Trading System from development to production environments.

## Table of Contents

- [Prerequisites](#prerequisites)
- [Environment Setup](#environment-setup)
- [Development Deployment](#development-deployment)
- [Production Deployment](#production-deployment)
- [Configuration Checklist](#configuration-checklist)
- [Database Setup](#database-setup)
- [SSL/TLS Configuration](#ssltls-configuration)
- [Monitoring Setup](#monitoring-setup)
- [Troubleshooting](#troubleshooting)

---

## Prerequisites

### Hardware Requirements

| Environment | CPU | RAM | Storage | Network |
|-------------|-----|-----|---------|---------|
| Development | 4 cores | 16GB | 50GB SSD | Stable internet |
| Production | 8+ cores | 32GB | 200GB SSD | Low-latency, reliable |

### Software Requirements

| Software | Version | Notes |
|----------|---------|-------|
| Docker Desktop | 24.0+ | With Docker Compose v2 |
| Python | 3.10+ | For scripts and tools |
| PowerShell | 5.1+ | Windows only |
| Git | 2.30+ | Version control |

### Account Requirements

- **Zerodha Kite Connect** subscription (₹2000/month)
- **Telegram Bot** (for alerts)

---

## Environment Setup

### 1. Clone Repository

```powershell
git clone <repository-url> MFT
cd MFT
```

### 2. Create Environment File

```powershell
# Copy template
cp env.example .env

# Edit environment variables
notepad .env
```

**Key Environment Variables:**

```bash
# Execution mode
EXECUTION_MODE=paper           # paper | live | shadow

# Logging
LOG_LEVEL=INFO

# Database passwords (CHANGE THESE!)
POSTGRES_PASSWORD=your_secure_postgres_password
REDIS_PASSWORD=your_secure_redis_password
TIMESCALE_PASSWORD=your_secure_timescale_password

# Replication passwords
POSTGRES_REPLICATION_PASSWORD=your_replication_password
TIMESCALE_REPLICATION_PASSWORD=your_ts_replication_password

# Zerodha API
KITE_API_KEY=your_api_key
KITE_API_SECRET=your_api_secret

# Telegram (optional)
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id

# Admin credentials
ADMIN_USERNAME=admin
ADMIN_PASSWORD=your_admin_password

# Grafana
GRAFANA_ADMIN_PASSWORD=your_grafana_password
```

### 3. Create Credentials File

```powershell
# Copy template
cp config/credentials.yaml.example config/credentials.yaml

# Edit with your credentials
notepad config/credentials.yaml
```

**IMPORTANT**: Never commit `credentials.yaml` to version control!

---

## Development Deployment

### Quick Start

```powershell
# Start all services
docker-compose up -d

# Check status
docker-compose ps

# View logs
docker-compose logs -f
```

### Selective Service Startup

```powershell
# Start only databases
docker-compose up -d postgres-primary redis-master timescale-primary

# Start core trading services
docker-compose up -d market-data-gateway feature-engine prediction-engine strategy-engine risk-engine oms

# Start monitoring
docker-compose up -d prometheus grafana monitoring
```

### Development Overrides

Create `docker-compose.override.yml` for local customizations:

```yaml
version: '3.8'

services:
  # Enable debug logging
  risk-engine:
    environment:
      LOG_LEVEL: DEBUG
  
  # Use mock broker
  broker-adapter:
    environment:
      BROKER_MODE: mock
  
  # Reduce resource limits for development
  timescale-primary:
    deploy:
      resources:
        limits:
          memory: 2G
```

### Running Tests

```powershell
# Python unit tests
pytest tests/python/ -v

# Integration tests
python tests/run_integration_tests.py

# Smoke test
python scripts/smoke_test.py
```

---

## Production Deployment

### Pre-Production Checklist

- [ ] All passwords changed from defaults
- [ ] SSL certificates configured
- [ ] Telegram alerts configured and tested
- [ ] Kill switches tested
- [ ] Backup procedures in place
- [ ] Monitoring dashboards configured
- [ ] Runbook prepared for operators

### 1. Production Environment File

Create `.env.prod`:

```bash
# Production settings
EXECUTION_MODE=live
LOG_LEVEL=INFO

# Strong passwords (use password manager)
POSTGRES_PASSWORD=<generated-32-char-password>
REDIS_PASSWORD=<generated-32-char-password>
TIMESCALE_PASSWORD=<generated-32-char-password>
POSTGRES_REPLICATION_PASSWORD=<generated-32-char-password>
TIMESCALE_REPLICATION_PASSWORD=<generated-32-char-password>

# Admin
ADMIN_PASSWORD=<generated-32-char-password>

# Zerodha (from credentials.yaml)
KITE_API_KEY=${KITE_API_KEY}
KITE_API_SECRET=${KITE_API_SECRET}

# Telegram
TELEGRAM_ENABLED=true
TELEGRAM_BOT_TOKEN=${TELEGRAM_BOT_TOKEN}
TELEGRAM_CHAT_ID=${TELEGRAM_CHAT_ID}
```

### 2. Use Production Compose File

```powershell
# Start with production config
docker-compose -f docker-compose.yml -f docker-compose.prod.yml --env-file .env.prod up -d
```

### 3. Production Docker Compose Overrides

`docker-compose.prod.yml`:

```yaml
version: '3.8'

services:
  # Production resource allocation
  timescale-primary:
    deploy:
      resources:
        limits:
          cpus: '4'
          memory: 8G
        reservations:
          cpus: '2'
          memory: 4G
    restart: always
  
  redis-master:
    deploy:
      resources:
        limits:
          cpus: '2'
          memory: 2G
    restart: always
  
  risk-engine:
    environment:
      TELEGRAM_ENABLED: "true"
    restart: always
    deploy:
      resources:
        limits:
          cpus: '2'
          memory: 1G
  
  # Disable development services
  simulator-engine:
    profiles: ["development"]
  
  backtest:
    profiles: ["development"]
```

### 4. Database Initialization

```powershell
# Wait for databases to be healthy
docker-compose exec postgres-primary pg_isready -U mft_admin
docker-compose exec timescale-primary pg_isready -U mft_admin

# Run migrations
docker-compose exec postgres-primary psql -U mft_admin -d mft_trading -f /migrations/001_initial_schema.sql
docker-compose exec postgres-primary psql -U mft_admin -d mft_trading -f /migrations/002_spread_orders.sql
```

### 5. Verify Deployment

```powershell
# Run pre-live checks
python scripts/pre_live_check.py

# Manual health checks
curl http://localhost:8007/health
curl http://localhost:8003/health
curl http://localhost:8010/health
```

---

## Configuration Checklist

### Security

- [ ] All default passwords changed
- [ ] `credentials.yaml` has proper permissions (600)
- [ ] SSL/TLS enabled for external access
- [ ] Admin endpoints protected
- [ ] Firewall rules configured

### Trading

- [ ] Capital limits configured in `trading_config.yaml`
- [ ] Risk parameters set in `risk_config.yaml`
- [ ] Trading hours correct (IST timezone)
- [ ] Instruments configured correctly

### Risk Management

- [ ] Daily loss limit set (1.5% default)
- [ ] Per-trade risk limit set (0.3% default)
- [ ] Kill switches enabled and tested
- [ ] Greek limits configured

### Monitoring

- [ ] Telegram bot token configured
- [ ] Telegram chat IDs set for all alert levels
- [ ] Grafana dashboards imported
- [ ] Prometheus scraping all services

### Broker

- [ ] Zerodha API key and secret set
- [ ] Daily token refresh procedure documented
- [ ] Test order placed in paper mode

---

## Database Setup

### TimescaleDB Initialization

The primary TimescaleDB container automatically:
1. Creates hypertables for time-series data
2. Sets up compression policies
3. Configures retention policies

Manual verification:

```sql
-- Connect to TimescaleDB
docker-compose exec timescale-primary psql -U mft_admin -d mft_timeseries

-- Check hypertables
SELECT * FROM timescaledb_information.hypertables;

-- Check compression
SELECT * FROM timescaledb_information.compression_settings;
```

### PostgreSQL Schema

```powershell
# Apply migrations
docker-compose exec postgres-primary psql -U mft_admin -d mft_trading -f /migrations/001_initial_schema.sql
```

### Backup Configuration

```powershell
# Create backup script
# docker-compose exec postgres-primary pg_dump -U mft_admin mft_trading > backup_$(date +%Y%m%d).sql
```

---

## SSL/TLS Configuration

### Development (Self-Signed)

Traefik generates self-signed certificates automatically.

### Production (Let's Encrypt)

1. Configure domain in Traefik:

```yaml
# docker/traefik/traefik.yml
certificatesResolvers:
  letsencrypt:
    acme:
      email: admin@yourdomain.com
      storage: /etc/traefik/acme/acme.json
      httpChallenge:
        entryPoint: web
```

2. Set environment variable:

```bash
ACME_EMAIL=admin@yourdomain.com
```

### Internal Services

For internal service communication, use the internal Docker network which doesn't require TLS.

---

## Monitoring Setup

### Grafana Configuration

1. Access Grafana: http://localhost:3001
2. Login with admin credentials
3. Dashboards are auto-provisioned from `docker/monitoring/grafana/dashboards/`

### Prometheus Targets

Verify all targets are up:
1. Access Prometheus: http://localhost:9090
2. Go to Status → Targets
3. All targets should show "UP"

### Alert Configuration

Configure alert rules in `docker/monitoring/prometheus/alerts.yml`:

```yaml
groups:
  - name: mft-alerts
    rules:
      - alert: HighLatency
        expr: histogram_quantile(0.99, rate(http_request_duration_seconds_bucket[5m])) > 0.5
        for: 5m
        labels:
          severity: warning
```

---

## Troubleshooting

### Common Issues

#### Services Not Starting

```powershell
# Check Docker resources
docker system df
docker system prune -f

# Check logs
docker-compose logs <service-name>

# Rebuild specific service
docker-compose build --no-cache <service-name>
```

#### Database Connection Errors

```powershell
# Check database health
docker-compose exec postgres-primary pg_isready -U mft_admin
docker-compose exec redis-master redis-cli PING

# Check network connectivity
docker network inspect mft_internal

# Restart database services
docker-compose restart postgres-primary timescale-primary redis-master
```

#### High Memory Usage

```powershell
# Check container stats
docker stats

# Identify memory hogs
docker-compose top

# Scale down non-essential services
docker-compose stop ml-engine simulator-engine backtest
```

#### API Token Expired

```powershell
# Refresh Zerodha token
.\scripts\refresh-token.ps1

# Or manually update credentials.yaml
notepad config/credentials.yaml
```

#### Redis Failover Issues

```powershell
# Check sentinel status
docker-compose exec redis-sentinel-1 redis-cli -p 26379 SENTINEL masters

# Force failover (if needed)
docker-compose exec redis-sentinel-1 redis-cli -p 26379 SENTINEL failover mymaster
```

#### PostgreSQL Replication Lag

```powershell
# Check replication status
docker-compose exec postgres-primary psql -U mft_admin -c "SELECT * FROM pg_stat_replication;"

# Check lag on standby
docker-compose exec postgres-standby psql -U mft_admin -c "SELECT now() - pg_last_xact_replay_timestamp() AS lag;"
```

### Log Analysis

```powershell
# View all logs
docker-compose logs -f

# View specific service
docker-compose logs -f risk-engine

# Search for errors
docker-compose logs | grep -i error

# Export logs
docker-compose logs > mft_logs_$(Get-Date -Format "yyyyMMdd").txt
```

### Performance Tuning

#### Redis

Increase memory limit in `docker/redis/redis-master.conf`:
```
maxmemory 2gb
maxmemory-policy volatile-lru
```

#### TimescaleDB

Adjust `docker/timescaledb/postgresql.conf`:
```
shared_buffers = 2GB
work_mem = 256MB
maintenance_work_mem = 512MB
effective_cache_size = 6GB
```

#### Docker Resources

Increase Docker Desktop resources:
- Memory: 16GB+
- CPUs: 8+
- Disk: 100GB+

---

## Rollback Procedures

### Service Rollback

```powershell
# Roll back to previous image
docker-compose pull <service-name>
docker-compose up -d <service-name>
```

### Database Rollback

```powershell
# Restore from backup
docker-compose exec postgres-primary psql -U mft_admin mft_trading < backup_YYYYMMDD.sql
```

### Full System Rollback

```powershell
# Stop all services
docker-compose down

# Restore volumes from backup
# (restore procedure depends on backup method)

# Start services
docker-compose up -d
```

---

## Health Check Commands

Quick health verification script:

```powershell
# Check all services
$services = @(8001, 8002, 8003, 8004, 8005, 8006, 8007, 8008, 8009, 8010, 8011, 8012, 8013, 8014)

foreach ($port in $services) {
    try {
        $response = Invoke-RestMethod -Uri "http://localhost:$port/health" -TimeoutSec 5
        Write-Host "Port $port : $($response.status)" -ForegroundColor Green
    } catch {
        Write-Host "Port $port : FAILED" -ForegroundColor Red
    }
}
```

---

## Next Steps

After successful deployment:

1. **Run Pre-Live Checks**: `python scripts/pre_live_check.py`
2. **Configure Alerts**: Test Telegram notifications
3. **Paper Trade**: Run in paper mode for at least 1 week
4. **Monitor**: Watch Grafana dashboards
5. **Go Live**: Follow the [Operations Runbook](./RUNBOOK.md)

