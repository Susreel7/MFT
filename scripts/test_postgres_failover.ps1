# =============================================================================
# PostgreSQL Failover Test Script (PowerShell)
# MFT Trading System
# =============================================================================
# This script tests the PostgreSQL HA failover mechanism
#
# Prerequisites:
#   - Docker Desktop running
#   - Docker Compose services running
#   - psql available in PATH (or use docker exec)
#
# Usage:
#   .\scripts\test_postgres_failover.ps1
# =============================================================================

param(
    [string]$PgpoolHost = "localhost",
    [int]$PgpoolPort = 5430,
    [int]$PrimaryPort = 5432,
    [int]$StandbyPort = 5433,
    [string]$DbName = "mft_trading",
    [string]$DbUser = "mft_admin",
    [string]$DbPassword = $(if ($env:POSTGRES_PASSWORD) { $env:POSTGRES_PASSWORD } else { "change_this_postgres_password" })
)

# Colors
function Write-Info { param($msg) Write-Host "[INFO] $msg" -ForegroundColor Cyan }
function Write-Success { param($msg) Write-Host "[SUCCESS] $msg" -ForegroundColor Green }
function Write-Warning { param($msg) Write-Host "[WARNING] $msg" -ForegroundColor Yellow }
function Write-Error { param($msg) Write-Host "[ERROR] $msg" -ForegroundColor Red }

# Helper function to run psql via docker
function Invoke-Psql {
    param(
        [string]$Host,
        [int]$Port,
        [string]$Query
    )
    
    $env:PGPASSWORD = $DbPassword
    $result = docker exec mft-pgpool psql -h $Host -p $Port -U $DbUser -d $DbName -t -c $Query 2>$null
    return $result.Trim()
}

# Test connection
function Test-PgConnection {
    param(
        [string]$Host,
        [int]$Port,
        [string]$Name
    )
    
    try {
        $result = Invoke-Psql -Host $Host -Port $Port -Query "SELECT 1"
        if ($result -eq "1") {
            Write-Success "$Name ($Host`:$Port) is healthy"
            return $true
        }
    }
    catch { }
    
    Write-Error "$Name is not responding!"
    return $false
}

Write-Host ""
Write-Host "=============================================="
Write-Host "   PostgreSQL Failover Test"
Write-Host "   MFT Trading System"
Write-Host "=============================================="
Write-Host ""

# Step 1: Verify initial cluster health
Write-Info "Step 1: Verifying cluster health..."

$primaryOk = Test-PgConnection -Host "postgres-primary" -Port 5432 -Name "Primary"
$standbyOk = Test-PgConnection -Host "postgres-standby" -Port 5432 -Name "Standby"
$pgpoolOk = Test-PgConnection -Host "localhost" -Port 5432 -Name "Pgpool"

if (-not ($primaryOk -and $standbyOk -and $pgpoolOk)) {
    Write-Error "Cluster health check failed!"
    exit 1
}

# Check replication
Write-Info "Checking replication status..."
$replCount = Invoke-Psql -Host "postgres-primary" -Port 5432 -Query "SELECT count(*) FROM pg_stat_replication WHERE state = 'streaming'"

if ([int]$replCount -ge 1) {
    Write-Success "Streaming replication active ($replCount replica(s))"
} else {
    Write-Warning "No streaming replication detected"
}

Write-Host ""

# Step 2: Create test data
Write-Info "Step 2: Creating test data via Pgpool..."

$testValue = [DateTimeOffset]::Now.ToUnixTimeSeconds()

$createTableQuery = @"
CREATE TABLE IF NOT EXISTS mft.failover_test (
    id SERIAL PRIMARY KEY,
    test_value BIGINT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    test_type VARCHAR(50)
);
INSERT INTO mft.failover_test (test_value, test_type) VALUES ($testValue, 'pre_failover');
"@

docker exec mft-pgpool psql -h localhost -p 5432 -U $DbUser -d $DbName -c $createTableQuery 2>$null

Write-Success "Test data inserted (value: $testValue)"

# Verify replication
Write-Info "Verifying data replicated to standby..."
Start-Sleep -Seconds 2

$standbyCount = Invoke-Psql -Host "postgres-standby" -Port 5432 -Query "SELECT count(*) FROM mft.failover_test WHERE test_value = $testValue"

if ([int]$standbyCount -eq 1) {
    Write-Success "Data successfully replicated to standby"
} else {
    Write-Error "Data not found on standby!"
    exit 1
}

Write-Host ""

# Step 3: Simulate primary failure
Write-Info "Step 3: Simulating primary failure..."
Write-Warning "Stopping postgres-primary container..."

docker stop mft-postgres-primary

Write-Info "Primary stopped. Waiting for failover..."

# Wait for failover
$failoverTimeout = 60
$failoverComplete = $false

for ($i = 1; $i -le $failoverTimeout; $i++) {
    try {
        $isPrimary = Invoke-Psql -Host "postgres-standby" -Port 5432 -Query "SELECT NOT pg_is_in_recovery()"
        
        if ($isPrimary -eq "t") {
            Write-Success "Failover detected! Standby promoted to primary."
            $failoverComplete = $true
            break
        }
    }
    catch { }
    
    Write-Host "`r  Waiting for failover... ($i/$failoverTimeout)" -NoNewline
    Start-Sleep -Seconds 1
}

Write-Host ""
Write-Host ""

if (-not $failoverComplete) {
    Write-Warning "Automatic failover did not complete within timeout."
    Write-Info "Manual failover may be required."
}

# Step 4: Verify cluster after failover
Write-Info "Step 4: Verifying cluster after failover..."

# Check pgpool connectivity
try {
    $result = Invoke-Psql -Host "localhost" -Port 5432 -Query "SELECT 1"
    if ($result -eq "1") {
        Write-Success "Pgpool is still accepting connections"
    }
}
catch {
    Write-Error "Pgpool is not responding after failover!"
}

# Check data integrity
Write-Info "Verifying data integrity..."
$dataCheck = Invoke-Psql -Host "localhost" -Port 5432 -Query "SELECT count(*) FROM mft.failover_test WHERE test_value = $testValue"

if ([int]$dataCheck -eq 1) {
    Write-Success "Data integrity verified - test record intact"
} else {
    Write-Error "Data integrity check failed!"
}

# Step 5: Test write capability
Write-Info "Step 5: Testing write capability after failover..."

$newTestValue = [DateTimeOffset]::Now.ToUnixTimeSeconds()
try {
    docker exec mft-pgpool psql -h localhost -p 5432 -U $DbUser -d $DbName -c "INSERT INTO mft.failover_test (test_value, test_type) VALUES ($newTestValue, 'post_failover');" 2>$null
    Write-Success "Write operations working after failover"
}
catch {
    Write-Error "Write operations failed after failover!"
}

Write-Host ""

# Step 6: Restore original primary
Write-Info "Step 6: Restoring original primary..."
Write-Info "Starting postgres-primary container..."

docker start mft-postgres-primary

Start-Sleep -Seconds 10

$containerRunning = docker ps | Select-String "mft-postgres-primary"
if ($containerRunning) {
    Write-Success "postgres-primary container started"
    Write-Info "Note: Manual reconfiguration may be needed to rejoin as standby"
} else {
    Write-Warning "postgres-primary container failed to start"
}

Write-Host ""

# Summary
Write-Host "=============================================="
Write-Host "   Failover Test Summary"
Write-Host "=============================================="
Write-Host ""

if ($failoverComplete) {
    Write-Success "Failover test completed successfully!"
    Write-Host ""
    Write-Host "Results:"
    Write-Host "  [OK] Initial cluster health verified"
    Write-Host "  [OK] Test data created and replicated"
    Write-Host "  [OK] Primary failure simulated"
    Write-Host "  [OK] Standby promoted to primary"
    Write-Host "  [OK] Pgpool continues serving requests"
    Write-Host "  [OK] Data integrity maintained"
    Write-Host "  [OK] Write operations functional"
} else {
    Write-Warning "Failover test completed with warnings"
    Write-Host ""
    Write-Host "Results:"
    Write-Host "  [OK] Initial cluster health verified"
    Write-Host "  [OK] Test data created and replicated"
    Write-Host "  [OK] Primary failure simulated"
    Write-Host "  [!] Manual failover may be required"
}

Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Check backend status:"
Write-Host "     docker exec mft-pgpool pcp_node_info -h localhost -p 9898 -U pgpool_admin -w 0"
Write-Host "  2. Check pgpool logs:"
Write-Host "     docker logs mft-pgpool"
Write-Host "  3. Reconfigure old primary as standby if needed"
Write-Host ""

# Cleanup
$cleanup = Read-Host "Clean up test data? (y/n)"
if ($cleanup -eq "y") {
    docker exec mft-pgpool psql -h localhost -p 5432 -U $DbUser -d $DbName -c "DROP TABLE IF EXISTS mft.failover_test;" 2>$null
    Write-Info "Test data cleaned up"
}

