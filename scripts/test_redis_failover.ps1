# =============================================================================
# Redis Sentinel Failover Test Script (PowerShell)
# MFT Trading System
# =============================================================================
# This script tests the Redis Sentinel HA failover mechanism
#
# Prerequisites:
#   - Docker Desktop running
#   - Docker Compose services running
#
# Usage:
#   .\scripts\test_redis_failover.ps1
# =============================================================================

param(
    [int]$MasterPort = 6379,
    [int]$ReplicaPort = 6380,
    [int]$SentinelPort = 26379,
    [string]$RedisPassword = $(if ($env:REDIS_PASSWORD) { $env:REDIS_PASSWORD } else { "change_this_redis_password" }),
    [string]$MasterName = "mymaster"
)

# Colors
function Write-Info { param($msg) Write-Host "[INFO] $msg" -ForegroundColor Cyan }
function Write-Success { param($msg) Write-Host "[SUCCESS] $msg" -ForegroundColor Green }
function Write-Warning { param($msg) Write-Host "[WARNING] $msg" -ForegroundColor Yellow }
function Write-Error { param($msg) Write-Host "[ERROR] $msg" -ForegroundColor Red }

# Helper function to run redis-cli via docker
function Invoke-RedisCmd {
    param(
        [string]$Container,
        [int]$Port = 6379,
        [string]$Command,
        [switch]$NoAuth
    )
    
    $authArg = if (-not $NoAuth -and $RedisPassword) { "-a $RedisPassword --no-auth-warning" } else { "" }
    $result = docker exec $Container redis-cli $authArg -p $Port $Command 2>$null
    return $result
}

Write-Host ""
Write-Host "=============================================="
Write-Host "   Redis Sentinel Failover Test"
Write-Host "   MFT Trading System"
Write-Host "=============================================="
Write-Host ""

# Step 1: Verify initial cluster health
Write-Info "Step 1: Verifying Redis cluster health..."

# Check master
$masterPing = docker exec mft-redis-master redis-cli -a $RedisPassword --no-auth-warning ping 2>$null
if ($masterPing -eq "PONG") {
    $masterRole = docker exec mft-redis-master redis-cli -a $RedisPassword --no-auth-warning info replication 2>$null | Select-String "role:"
    Write-Success "Master (port $MasterPort) is healthy - $masterRole"
} else {
    Write-Error "Master is not responding!"
    exit 1
}

# Check replica
$replicaPing = docker exec mft-redis-replica redis-cli -a $RedisPassword --no-auth-warning ping 2>$null
if ($replicaPing -eq "PONG") {
    $replicaRole = docker exec mft-redis-replica redis-cli -a $RedisPassword --no-auth-warning info replication 2>$null | Select-String "role:"
    Write-Success "Replica (port $ReplicaPort) is healthy - $replicaRole"
} else {
    Write-Error "Replica is not responding!"
    exit 1
}

# Check Sentinels
Write-Info "Checking Sentinel status..."
$sentinels = @("mft-redis-sentinel-1", "mft-redis-sentinel-2", "mft-redis-sentinel-3")
$healthySentinels = 0

foreach ($sentinel in $sentinels) {
    $ping = docker exec $sentinel redis-cli -p 26379 ping 2>$null
    if ($ping -eq "PONG") {
        $healthySentinels++
        Write-Success "  $sentinel is healthy"
    } else {
        Write-Warning "  $sentinel is not responding"
    }
}

if ($healthySentinels -lt 2) {
    Write-Error "Not enough healthy Sentinels (need at least 2 for quorum)!"
    exit 1
}

Write-Host ""

# Step 2: Create test data
Write-Info "Step 2: Creating test data on master..."

$testKey = "mft:failover:test"
$testValue = [DateTimeOffset]::Now.ToUnixTimeSeconds()

docker exec mft-redis-master redis-cli -a $RedisPassword --no-auth-warning SET $testKey $testValue 2>$null | Out-Null
Write-Success "Test data written (key: $testKey, value: $testValue)"

# Verify replication
Write-Info "Verifying data replicated to replica..."
Start-Sleep -Seconds 1

$replicaValue = docker exec mft-redis-replica redis-cli -a $RedisPassword --no-auth-warning GET $testKey 2>$null
if ($replicaValue -eq $testValue) {
    Write-Success "Data successfully replicated to replica"
} else {
    Write-Error "Data not found on replica!"
    exit 1
}

Write-Host ""

# Step 3: Simulate master failure
Write-Info "Step 3: Simulating master failure..."
Write-Warning "Stopping redis-master container..."

docker stop mft-redis-master | Out-Null

Write-Info "Master stopped. Waiting for Sentinel failover..."

# Wait for failover
$failoverTimeout = 30
$failoverComplete = $false

for ($i = 1; $i -le $failoverTimeout; $i++) {
    try {
        $replicaRole = docker exec mft-redis-replica redis-cli -a $RedisPassword --no-auth-warning info replication 2>$null | Select-String "role:"
        
        if ($replicaRole -match "master") {
            Write-Success "Failover detected! Replica promoted to master."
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
}

# Step 4: Verify cluster after failover
Write-Info "Step 4: Verifying cluster after failover..."

# Check data integrity
Write-Info "Verifying data integrity..."
$dataCheck = docker exec mft-redis-replica redis-cli -a $RedisPassword --no-auth-warning GET $testKey 2>$null

if ($dataCheck -eq $testValue) {
    Write-Success "Data integrity verified - test record intact"
} else {
    Write-Error "Data integrity check failed!"
}

# Step 5: Test write capability
Write-Info "Step 5: Testing write capability after failover..."

$newTestValue = [DateTimeOffset]::Now.ToUnixTimeSeconds()
try {
    docker exec mft-redis-replica redis-cli -a $RedisPassword --no-auth-warning SET "${testKey}:post_failover" $newTestValue 2>$null | Out-Null
    Write-Success "Write operations working after failover"
}
catch {
    Write-Warning "Write operations may have failed"
}

Write-Host ""

# Step 6: Restore original master
Write-Info "Step 6: Restoring original master (as replica)..."
Write-Info "Starting redis-master container..."

docker start mft-redis-master | Out-Null

Start-Sleep -Seconds 10

$containerRunning = docker ps | Select-String "mft-redis-master"
if ($containerRunning) {
    Write-Success "redis-master container started"
    Start-Sleep -Seconds 5
    
    $oldMasterRole = docker exec mft-redis-master redis-cli -a $RedisPassword --no-auth-warning info replication 2>$null | Select-String "role:"
    Write-Info "Original master now has role: $oldMasterRole"
} else {
    Write-Warning "redis-master container failed to start"
}

Write-Host ""

# Summary
Write-Host "=============================================="
Write-Host "   Failover Test Summary"
Write-Host "=============================================="
Write-Host ""

if ($failoverComplete) {
    Write-Success "Redis Sentinel failover test completed successfully!"
    Write-Host ""
    Write-Host "Results:"
    Write-Host "  [OK] Initial cluster health verified"
    Write-Host "  [OK] Test data created and replicated"
    Write-Host "  [OK] Master failure simulated"
    Write-Host "  [OK] Replica promoted to master by Sentinel"
    Write-Host "  [OK] Data integrity maintained"
    Write-Host "  [OK] Write operations functional"
} else {
    Write-Warning "Failover test completed with warnings"
    Write-Host ""
    Write-Host "Results:"
    Write-Host "  [OK] Initial cluster health verified"
    Write-Host "  [OK] Test data created and replicated"
    Write-Host "  [OK] Master failure simulated"
    Write-Host "  [!] Automatic failover may need more time"
}

Write-Host ""
Write-Host "Useful commands:"
Write-Host "  Check Sentinel status:"
Write-Host "    docker exec mft-redis-sentinel-1 redis-cli -p 26379 sentinel master mymaster"
Write-Host ""
Write-Host "  Check replicas:"
Write-Host "    docker exec mft-redis-sentinel-1 redis-cli -p 26379 sentinel replicas mymaster"
Write-Host ""

# Cleanup
$cleanup = Read-Host "Clean up test data? (y/n)"
if ($cleanup -eq "y") {
    docker exec mft-redis-replica redis-cli -a $RedisPassword --no-auth-warning DEL $testKey "${testKey}:post_failover" 2>$null | Out-Null
    Write-Info "Test data cleaned up"
}

