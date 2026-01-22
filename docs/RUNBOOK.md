# MFT Trading System - Go-Live Runbook

## Document Information

| Field | Value |
|-------|-------|
| **Version** | 1.0 |
| **Last Updated** | 2026-01-16 |
| **Author** | MFT Team |
| **Status** | Active |

---

## Table of Contents

1. [Pre-Requisites](#pre-requisites)
2. [Go-Live Checklist](#go-live-checklist)
3. [Step-by-Step Procedure](#step-by-step-procedure)
4. [Post Go-Live Verification](#post-go-live-verification)
5. [Rollback Plan](#rollback-plan)
6. [Emergency Contacts](#emergency-contacts)
7. [Troubleshooting Quick Reference](#troubleshooting-quick-reference)

---

## Pre-Requisites

### Technical Requirements

| Requirement | Status | Notes |
|-------------|--------|-------|
| Docker Desktop installed | ☐ | Version 24.0+ |
| 16GB+ RAM available | ☐ | 32GB recommended |
| Stable internet connection | ☐ | Low latency preferred |
| Zerodha Kite Connect subscription | ☐ | ₹2000/month |
| Telegram account | ☐ | For alerts |

### Accounts & Access

| Account | Status | Details |
|---------|--------|---------|
| Zerodha trading account | ☐ | Funds deposited |
| Kite Connect API | ☐ | API key and secret ready |
| Telegram Bot | ☐ | Bot created via @BotFather |

### Documentation Reviewed

| Document | Status |
|----------|--------|
| [Operations Guide](./operations.md) | ☐ |
| [Deployment Guide](./deployment.md) | ☐ |
| [API Reference](./api.md) | ☐ |
| Risk parameters understood | ☐ |

---

## Go-Live Checklist

### ☐ Phase 1: Environment Verification (Day -7)

- [ ] All services running in paper mode
- [ ] Paper trading executed for 5+ days
- [ ] Win rate >40% in paper mode
- [ ] No critical bugs observed
- [ ] Database backups tested

### ☐ Phase 2: Configuration Review (Day -3)

- [ ] `credentials.yaml` has production API keys
- [ ] `production_config.yaml` reviewed
- [ ] Capital limits correct: ₹____________
- [ ] Daily loss limit correct: ₹____________
- [ ] Per-trade risk correct: ₹____________
- [ ] Kill switch thresholds verified
- [ ] Telegram alerts tested

### ☐ Phase 3: Security Audit (Day -1)

- [ ] All default passwords changed
- [ ] `credentials.yaml` permissions set (600)
- [ ] Admin password is strong
- [ ] No credentials in version control
- [ ] Backup encryption enabled

### ☐ Phase 4: Final Preparation (Day 0, Morning)

- [ ] System health check passed
- [ ] Zerodha token refreshed
- [ ] Broker connection verified
- [ ] Funds available in account
- [ ] Emergency stop tested
- [ ] Telegram alerts verified

---

## Step-by-Step Procedure

### Day -7: Paper Trading Validation

1. **Start paper trading**
   ```powershell
   # Ensure paper mode is set
   $env:EXECUTION_MODE = "paper"
   docker-compose up -d
   ```

2. **Monitor for 5 trading days**
   - Track daily P&L
   - Verify strategies execute correctly
   - Test kill switches (manually trigger)
   - Verify alerts are received

3. **Document results**
   ```powershell
   # Generate performance report
   python scripts/report_generator.py --days 5
   ```

### Day -3: Configuration Review

1. **Review production config**
   ```powershell
   notepad config/production_config.yaml
   ```

2. **Verify capital settings**
   - `total_capital`: Must match your Zerodha funds
   - `max_daily_loss`: Should be 1.5% of capital
   - `max_risk_per_trade`: Should be 0.3% of capital

3. **Test Telegram alerts**
   ```powershell
   # Send test alert
   curl -X POST http://localhost:8011/alert -H "Content-Type: application/json" -d '{"level":"HIGH","title":"Test Alert","message":"This is a test"}'
   ```

4. **Verify kill switches**
   ```powershell
   curl http://localhost:8007/killswitch/status
   ```

### Day -1: Security & Final Prep

1. **Security audit**
   ```powershell
   # Check for default passwords in config
   Select-String -Path "config/*.yaml" -Pattern "change_this|default|password123"
   
   # Set file permissions
   icacls config\credentials.yaml /inheritance:r /grant:r "$env:USERNAME:(R)"
   ```

2. **Test backup/restore**
   ```powershell
   # Create backup
   docker-compose exec postgres-primary pg_dump -U mft_admin mft_trading > test_backup.sql
   
   # Verify backup is valid
   # (Restore to test database)
   ```

3. **Document emergency contacts**
   - Update [Emergency Contacts](#emergency-contacts) section

### Day 0: Go-Live

#### T-60 Minutes (Before Market Open: 8:15 AM IST)

1. **System health check**
   ```powershell
   python scripts/pre_live_check.py
   ```

2. **Refresh Zerodha token**
   ```powershell
   .\scripts\refresh-token.ps1
   ```

3. **Verify broker connection**
   ```powershell
   curl http://localhost:8010/api/v1/status
   # Expected: {"connected": true, "authenticated": true}
   ```

#### T-30 Minutes (8:45 AM IST)

4. **Switch to LIVE mode**
   ```powershell
   # Stop services
   docker-compose down
   
   # Set live mode
   $env:EXECUTION_MODE = "live"
   
   # Or edit .env file
   notepad .env
   # Set: EXECUTION_MODE=live
   ```

5. **Start production services**
   ```powershell
   docker-compose -f docker-compose.yml -f docker-compose.prod.yml up -d
   ```

6. **Verify all services healthy**
   ```powershell
   python scripts/pre_live_check.py
   ```

#### T-15 Minutes (9:00 AM IST)

7. **Final verification**
   ```powershell
   # Check risk engine
   curl http://localhost:8007/health
   
   # Check strategy engine
   curl http://localhost:8015/health
   
   # Verify trading enabled
   curl http://localhost:8007/killswitch/status
   ```

8. **Confirm kill switch functionality**
   - Keep emergency stop command ready
   - Have Telegram open for alerts

#### T-0 (9:15 AM IST) - Market Opens

9. **Monitor closely**
   - Watch Grafana dashboard
   - Monitor Telegram for alerts
   - Be ready to intervene

#### First Hour (9:15 - 10:15 AM IST)

10. **Active monitoring**
    - Watch for first trade signal
    - Verify order execution
    - Check position reporting

#### End of Day 1

11. **Review performance**
    ```powershell
    curl http://localhost:8015/stats
    ```

12. **Document any issues**
    - Record all observations
    - Note any adjustments needed

---

## Post Go-Live Verification

### Day 1 Checklist

| Item | Status | Notes |
|------|--------|-------|
| System stayed healthy all day | ☐ | |
| No unexpected kill switch triggers | ☐ | |
| Orders executed correctly | ☐ | |
| P&L reported accurately | ☐ | |
| Alerts received promptly | ☐ | |
| EOD exit at 15:15 worked | ☐ | |

### Week 1 Review

- [ ] Daily P&L within expected range
- [ ] Win rate comparable to paper trading
- [ ] No system outages
- [ ] Latency acceptable (<100ms p99)
- [ ] Kill switches working correctly

### Month 1 Review

- [ ] System stable
- [ ] Performance meets expectations
- [ ] No security incidents
- [ ] Backups verified
- [ ] Documentation updated

---

## Rollback Plan

### Trigger Conditions for Rollback

| Condition | Action |
|-----------|--------|
| 3+ consecutive trade failures | Pause, investigate |
| System latency >500ms sustained | Switch to shadow mode |
| Unexpected kill switch triggers | Investigate before reset |
| Any security concern | Immediate shutdown |

### Rollback Procedure

#### Step 1: Activate Emergency Stop (Immediate)

```powershell
# API method
curl -X POST -u admin:password http://localhost:8007/killswitch/activate -H "Content-Type: application/json" -d '{"reason":"Rollback initiated"}'

# Docker method (if API unavailable)
docker-compose stop strategy-engine oms broker-adapter
```

#### Step 2: Verify Positions Closed

```powershell
curl http://localhost:8007/positions
# Verify empty or all positions closed
```

#### Step 3: Switch to Paper Mode

```powershell
docker-compose down

# Edit .env
# EXECUTION_MODE=paper

docker-compose up -d
```

#### Step 4: Investigate and Document

1. Collect logs
   ```powershell
   docker-compose logs > rollback_logs_$(Get-Date -Format "yyyyMMdd_HHmmss").txt
   ```

2. Document the issue
3. Create incident report
4. Plan remediation

#### Step 5: Re-Go-Live (After Resolution)

- Follow go-live procedure from Day -1
- Extra monitoring for first day back

---

## Emergency Contacts

### Primary Contacts

| Role | Name | Phone | Email | Availability |
|------|------|-------|-------|--------------|
| System Operator | [Your Name] | [Phone] | [Email] | Market Hours |
| Backup Operator | [Backup Name] | [Phone] | [Email] | As needed |

### External Contacts

| Service | Contact | Notes |
|---------|---------|-------|
| Zerodha Support | 080-40402020 | Trading issues |
| Zerodha Tech Support | support@zerodha.com | API issues |
| Internet Provider | [ISP Number] | Connectivity |

### Emergency Procedures Quick Reference

| Emergency | Immediate Action | Contact |
|-----------|------------------|---------|
| System Down | Check Docker, restart | Self |
| Major Loss | Activate kill switch | Self |
| API Failure | Refresh token | Self |
| Security Breach | Full shutdown | Primary + Backup |

---

## Troubleshooting Quick Reference

### Common Issues

#### Token Expired
```powershell
.\scripts\refresh-token.ps1
docker-compose restart broker-adapter market-data-gateway
```

#### Service Not Starting
```powershell
docker-compose logs <service>
docker-compose build --no-cache <service>
docker-compose up -d <service>
```

#### High Memory Usage
```powershell
docker stats
docker-compose stop ml-engine simulator-engine backtest
```

#### Database Connection Error
```powershell
docker-compose restart postgres-primary redis-master timescale-primary
docker-compose restart risk-engine strategy-engine
```

#### Kill Switch Won't Reset
```powershell
# Check current status
curl http://localhost:8007/killswitch/status

# Force reset (use with caution)
curl -X POST -u admin:password http://localhost:8007/killswitch/reset -H "Content-Type: application/json" -d '{"switch_type":"DAILY_LOSS_LIMIT","force":true}'
```

### Quick Health Check Script

```powershell
# Save as quick_check.ps1
$services = @(
    @{name="Risk Engine"; port=8007},
    @{name="Strategy Engine"; port=8015},
    @{name="OMS"; port=8008},
    @{name="Broker Adapter"; port=8010}
)

foreach ($svc in $services) {
    try {
        $r = Invoke-RestMethod "http://localhost:$($svc.port)/health" -TimeoutSec 3
        Write-Host "✓ $($svc.name): $($r.status)" -ForegroundColor Green
    } catch {
        Write-Host "✗ $($svc.name): FAILED" -ForegroundColor Red
    }
}
```

---

## Sign-Off

### Pre-Go-Live Approval

| Role | Name | Signature | Date |
|------|------|-----------|------|
| System Operator | | | |
| Risk Review | | | |

### Go-Live Completion

| Item | Completed By | Date/Time |
|------|--------------|-----------|
| Go-Live Executed | | |
| First Trade Verified | | |
| Day 1 Review | | |
| Week 1 Review | | |

---

## Revision History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-01-16 | Initial version | MFT Team |

---

*This document should be reviewed and updated after each significant system change or incident.*

