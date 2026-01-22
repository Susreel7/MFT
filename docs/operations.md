# MFT Trading System - Operations Guide

This document covers daily operations, monitoring procedures, and incident response for the MFT Trading System.

## Table of Contents

- [Daily Operations](#daily-operations)
- [Monitoring Guide](#monitoring-guide)
- [Alert Response](#alert-response)
- [Incident Response](#incident-response)
- [Maintenance Procedures](#maintenance-procedures)
- [Emergency Procedures](#emergency-procedures)

---

## Daily Operations

### Pre-Market Checklist (8:30 AM - 9:15 AM IST)

Execute these steps every trading day before market opens:

#### 1. System Health Check

```powershell
# Run comprehensive health check
python scripts/pre_live_check.py

# Or manual checks:
# Check all services are healthy
curl http://localhost:8007/health  # Risk Engine
curl http://localhost:8003/health  # Feature Engine
curl http://localhost:8010/health  # Broker Adapter
```

#### 2. Zerodha Token Refresh

**CRITICAL**: Zerodha access tokens expire daily. Refresh before trading.

```powershell
# Option 1: Use refresh script
.\scripts\refresh-token.ps1

# Option 2: Manual login
# 1. Open: https://kite.zerodha.com/connect/login?api_key=<your_api_key>
# 2. Login with credentials
# 3. Copy request_token from redirect URL
# 4. Run token generation script
python scripts/generate_access_token.py --request_token=<token>
```

#### 3. Verify Broker Connection

```powershell
# Check broker adapter
curl http://localhost:8010/api/v1/status

# Expected response:
# {"connected": true, "authenticated": true, "mode": "live"}
```

#### 4. Check Risk Parameters

```powershell
# Verify risk engine status
curl http://localhost:8007/metrics

# Check kill switch status
curl http://localhost:8007/killswitch/status

# Verify no kill switches are active
```

#### 5. Check Market Data

```powershell
# Verify market data is flowing
curl http://localhost:8001/status

# Check feature engine
curl http://localhost:8003/stats
```

#### 6. Review Yesterday's Performance

```powershell
# Check strategy stats
curl http://localhost:8015/stats

# Review any overnight alerts in Telegram
```

### Market Hours Operations (9:15 AM - 3:30 PM IST)

#### Continuous Monitoring

1. **Grafana Dashboard**: Keep open at http://localhost:3001
2. **Telegram**: Watch for alerts
3. **Service Health**: Auto-monitored, alerts on failure

#### Key Metrics to Watch

| Metric | Normal Range | Alert Threshold |
|--------|--------------|-----------------|
| Daily P&L | -1.5% to +2% | < -1% warning |
| Service Latency | < 100ms | > 500ms critical |
| Win Rate (rolling) | > 40% | < 30% warning |
| Kill Switches | All clear | Any triggered |

#### Periodic Checks

**Every Hour:**
```powershell
# Quick health check
curl http://localhost:8007/health
curl http://localhost:8007/metrics
```

**At 12:00 PM (Mid-Day):**
- Review morning trades
- Check P&L status
- Verify positions correct

**At 2:30 PM (Pre-Close):**
- Review open positions
- Prepare for EOD exit
- Check 15:15 exit rule status

### Post-Market Checklist (3:30 PM - 4:00 PM IST)

#### 1. Verify Position Exit

```powershell
# Check all positions closed
curl http://localhost:8007/positions

# Should return empty or fully closed positions
```

#### 2. Record Daily Performance

```powershell
# Get daily stats
curl http://localhost:8015/stats > reports/daily_$(Get-Date -Format "yyyyMMdd").json

# Generate daily report
python scripts/report_generator.py --date today
```

#### 3. Review Trades

```bash
# Get trade history
curl http://localhost:8015/signals/history?date=$(date +%Y-%m-%d)
```

#### 4. Check System Logs

```powershell
# Export important logs
docker-compose logs --since 8h risk-engine > logs/risk_$(Get-Date -Format "yyyyMMdd").log
docker-compose logs --since 8h strategy-engine > logs/strategy_$(Get-Date -Format "yyyyMMdd").log
```

#### 5. Database Backup (Optional Daily)

```powershell
# Backup trading database
docker-compose exec postgres-primary pg_dump -U mft_admin mft_trading > backups/trading_$(Get-Date -Format "yyyyMMdd").sql
```

---

## Monitoring Guide

### Grafana Dashboards

Access at: http://localhost:3001 (admin/admin)

#### Dashboard: System Overview

Displays:
- All service health status
- Service uptime
- Error rates
- Response times

**What to look for:**
- All services green
- Uptime > 99.9%
- Error rate < 0.1%

#### Dashboard: Trading Performance

Displays:
- Daily P&L (absolute and %)
- Trade count
- Win rate
- Max drawdown

**What to look for:**
- P&L within -1.5% to +2%
- Win rate > 40%
- Max drawdown < 2%

#### Dashboard: Risk Metrics

Displays:
- Kill switch status
- Greek exposure
- Margin utilization
- Daily loss tracking

**What to look for:**
- All kill switches clear
- Greeks within limits
- Margin < 40%

#### Dashboard: Latency

Displays:
- Service response times (p50, p95, p99)
- Database query times
- Redis operation times

**What to look for:**
- p99 < 500ms
- No latency spikes

### Prometheus Queries

Access at: http://localhost:9090

**Useful Queries:**

```promql
# Service uptime
up{job=~"mft-.*"}

# Request latency (p99)
histogram_quantile(0.99, rate(http_request_duration_seconds_bucket[5m]))

# Error rate
sum(rate(http_requests_total{status=~"5.."}[5m])) / sum(rate(http_requests_total[5m]))

# Active orders
oms_orders_active

# Daily P&L
mft_daily_pnl
```

### Log Monitoring

```powershell
# Real-time logs (all services)
docker-compose logs -f --tail=100

# Specific service
docker-compose logs -f risk-engine

# Search for errors
docker-compose logs | Select-String -Pattern "ERROR|CRITICAL"

# Search for specific patterns
docker-compose logs | Select-String -Pattern "kill.switch"
```

### Telegram Alerts

Alert levels and response:

| Level | Sound | Action Required |
|-------|-------|-----------------|
| CRITICAL | Yes | Immediate (within 5 min) |
| HIGH | No | Soon (within 30 min) |
| MEDIUM | No | Review when convenient |
| LOW | No | Informational only |

---

## Alert Response

### CRITICAL Alerts

#### Kill Switch Activated

**Alert:** "🚨 KILL SWITCH ACTIVATED: DAILY_LOSS_LIMIT"

**Response:**
1. **Do NOT reset immediately**
2. Review daily P&L and trades
3. Identify cause of losses
4. Document in incident log
5. Kill switch auto-resets next trading day

```powershell
# Check kill switch details
curl http://localhost:8007/killswitch/status
curl http://localhost:8007/killswitch/events
```

#### System Error

**Alert:** "🚨 CRITICAL: Risk Engine Down"

**Response:**
1. Check service status
2. Review logs
3. Restart if needed
4. Verify functionality

```powershell
# Check status
docker-compose ps risk-engine

# View logs
docker-compose logs --tail=100 risk-engine

# Restart
docker-compose restart risk-engine

# Verify health
curl http://localhost:8007/health
```

#### API Disconnection

**Alert:** "🚨 CRITICAL: Broker API Disconnected"

**Response:**
1. Check broker adapter status
2. Verify Zerodha access token
3. Check internet connectivity
4. Reconnect if needed

```powershell
# Check status
curl http://localhost:8010/api/v1/status

# If token expired, refresh
.\scripts\refresh-token.ps1

# Reconnect
curl -X POST http://localhost:8010/api/v1/connect
```

### HIGH Alerts

#### Large Loss on Trade

**Alert:** "⚠️ HIGH: Trade closed with -₹1,500 loss"

**Response:**
1. Review trade details
2. Check if stop-loss worked correctly
3. Verify no system malfunction
4. Document if unusual

#### Consecutive Losses

**Alert:** "⚠️ HIGH: 3 consecutive losses - size reduced"

**Response:**
1. Review last 3 trades
2. Check market conditions
3. Verify strategy is appropriate
4. System will auto-recover after 30 min pause

```powershell
# Check kill switch status
curl http://localhost:8007/killswitch/status

# View recent trades
curl "http://localhost:8015/signals/history?limit=5"
```

### MEDIUM Alerts

#### Position Closed

**Alert:** "📊 Position closed: Bull Call Spread - P&L: +₹750"

**Response:**
- Informational, log for daily review

#### Daily Summary

**Alert:** "📈 Daily Summary: P&L +₹1,250 (0.625%), Trades: 2, Win Rate: 100%"

**Response:**
- Review for records
- Note any anomalies

---

## Incident Response

### Incident Classification

| Severity | Description | Response Time | Example |
|----------|-------------|---------------|---------|
| P1 | Trading halted, capital at risk | 5 minutes | Kill switch triggered during position |
| P2 | Degraded service, no capital risk | 30 minutes | Feature engine slow |
| P3 | Minor issue, workaround available | 2 hours | Dashboard not loading |
| P4 | Cosmetic/improvement | Next day | Log formatting issue |

### Incident Response Procedure

#### 1. Detection

- Alert received (Telegram, Grafana, manual check)
- Document time and initial symptoms

#### 2. Assessment

```powershell
# Quick system assessment
python scripts/pre_live_check.py

# Check specific failing component
docker-compose ps
docker-compose logs --tail=50 <service>
```

#### 3. Containment

For P1 incidents:
```powershell
# Activate emergency stop (if not already triggered)
curl -X POST -u admin:password http://localhost:8007/killswitch/activate -H "Content-Type: application/json" -d '{"reason":"Manual containment"}'
```

#### 4. Resolution

- Fix the issue
- Test the fix
- Document the fix

#### 5. Recovery

```powershell
# Reset kill switch (if appropriate)
curl -X POST -u admin:password http://localhost:8007/killswitch/reset -H "Content-Type: application/json" -d '{"switch_type":"EMERGENCY_STOP"}'

# Verify system health
python scripts/pre_live_check.py
```

#### 6. Post-Incident

- Complete incident report
- Identify root cause
- Implement preventive measures
- Update runbook if needed

### Incident Report Template

```markdown
# Incident Report: [Brief Title]

**Date:** YYYY-MM-DD
**Severity:** P1/P2/P3/P4
**Duration:** HH:MM - HH:MM (X minutes)

## Summary
[One paragraph summary]

## Timeline
- HH:MM - Initial detection
- HH:MM - Investigation started
- HH:MM - Root cause identified
- HH:MM - Fix applied
- HH:MM - Service restored

## Root Cause
[What caused the incident]

## Impact
- Trading hours affected: X minutes
- P&L impact: ₹X
- Trades affected: X

## Resolution
[What was done to fix it]

## Prevention
[What will prevent recurrence]
```

---

## Maintenance Procedures

### Weekly Maintenance (Sunday)

#### 1. System Updates

```powershell
# Pull latest images
docker-compose pull

# Review changes
git pull origin main
```

#### 2. Database Maintenance

```powershell
# PostgreSQL maintenance
docker-compose exec postgres-primary vacuumdb -U mft_admin -d mft_trading -z

# TimescaleDB maintenance
docker-compose exec timescale-primary psql -U mft_admin -d mft_timeseries -c "SELECT compress_chunks(older_than => INTERVAL '7 days');"
```

#### 3. Log Rotation

```powershell
# Archive old logs
$archiveDate = (Get-Date).AddDays(-7).ToString("yyyyMMdd")
Compress-Archive -Path "logs/*$archiveDate*" -DestinationPath "logs/archive_$archiveDate.zip"
```

#### 4. Backup Verification

```powershell
# Create weekly backup
docker-compose exec postgres-primary pg_dump -U mft_admin mft_trading > "backups/weekly_$(Get-Date -Format "yyyyMMdd").sql"

# Test backup restoration (on test DB)
```

### Monthly Maintenance (First Weekend)

#### 1. Security Updates

```powershell
# Update base images
docker-compose build --no-cache
```

#### 2. Performance Review

- Review monthly trading performance
- Analyze system latency trends
- Check resource utilization
- Optimize if needed

#### 3. Configuration Review

- Review and update trading parameters
- Adjust risk limits if needed
- Update kill switch thresholds
- Review alert thresholds

#### 4. Disaster Recovery Test

- Test backup restoration
- Test failover procedures
- Verify documentation accuracy

---

## Emergency Procedures

### Emergency Stop

**When to use:** Immediate halt of all trading required

```powershell
# Via API
curl -X POST -u admin:password http://localhost:8007/killswitch/activate -H "Content-Type: application/json" -d '{"reason":"Emergency stop"}'

# Via Docker (if API unavailable)
docker-compose stop strategy-engine oms broker-adapter
```

### System Restart

**When to use:** Full system refresh needed

```powershell
# Graceful restart
docker-compose restart

# Full restart
docker-compose down
docker-compose up -d

# Verify health
python scripts/pre_live_check.py
```

### Database Recovery

**When to use:** Database corruption or data loss

```powershell
# Stop services
docker-compose stop

# Restore from backup
docker-compose exec postgres-primary psql -U mft_admin mft_trading < backups/latest_backup.sql

# Restart services
docker-compose start
```

### Network Issues

**When to use:** Connectivity problems

```powershell
# Check network
docker network inspect mft_internal
docker network inspect mft_external

# Restart network
docker network rm mft_internal mft_external
docker-compose up -d
```

---

## Contact Information

### Escalation Path

1. **First Response:** Automated alerts → Self-resolution
2. **Second Level:** System operator → Manual intervention
3. **Third Level:** System administrator → Infrastructure issues
4. **Fourth Level:** Development team → Code/logic issues

### Important Links

| Resource | URL |
|----------|-----|
| Grafana | http://localhost:3001 |
| Prometheus | http://localhost:9090 |
| Traefik | http://localhost:8084 |
| Zerodha Kite | https://kite.zerodha.com |
| Zerodha Console | https://console.zerodha.com |

---

## Appendix: Quick Reference

### Service Ports

| Service | Port |
|---------|------|
| Market Data Gateway | 8001 |
| Order Book Service | 8002 |
| Feature Engine | 8003 |
| Prediction Engine | 8004 |
| Strategy Engine | 8015 |
| Simulator Engine | 8006 |
| Risk Engine | 8007 |
| OMS | 8008 |
| Position Sizing | 8009 |
| Broker Adapter | 8010 |
| Monitoring | 8011 |
| External Data | 8012 |
| Backtest | 8013 |
| ML Engine | 8014 |

### Quick Commands

```powershell
# Health check all services
foreach ($port in @(8001,8002,8003,8004,8007,8008,8009,8010,8011,8012,8013,8014,8015)) {
    try {
        $r = Invoke-RestMethod "http://localhost:$port/health" -TimeoutSec 2
        Write-Host "Port ${port}: $($r.status)" -ForegroundColor Green
    } catch {
        Write-Host "Port ${port}: FAILED" -ForegroundColor Red
    }
}

# View logs
docker-compose logs -f --tail=50

# Restart service
docker-compose restart <service>

# Service status
docker-compose ps
```

