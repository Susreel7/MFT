#!/usr/bin/env pwsh
<#
.SYNOPSIS
    MFT Performance Test with Multiple Options
.DESCRIPTION
    Tests the MFT system with 7 instruments (2 indices + 5 options)
#>

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"

$GATEWAY_URL = "http://localhost:8001"
$FEATURE_ENGINE_URL = "http://localhost:8003"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

function Write-Header($text) {
    Write-Host "`n$("=" * 70)" -ForegroundColor Cyan
    Write-Host "  $text" -ForegroundColor Cyan
    Write-Host "$("=" * 70)" -ForegroundColor Cyan
}

function Write-OK($text) { Write-Host "[PASS] " -ForegroundColor Green -NoNewline; Write-Host $text }
function Write-FAIL($text) { Write-Host "[FAIL] " -ForegroundColor Red -NoNewline; Write-Host $text }
function Write-INFO($text) { Write-Host "[INFO] " -ForegroundColor Gray -NoNewline; Write-Host $text }

# =============================================================================
# TEST OPTIONS
# =============================================================================

$testInstruments = @(
    @{ Token = 256265; Name = "NIFTY 50"; Type = "Index" },
    @{ Token = 260105; Name = "NIFTY BANK"; Type = "Index" },
    @{ Token = 12345001; Name = "NIFTY25700CE"; Type = "CE" },
    @{ Token = 12345002; Name = "NIFTY25700PE"; Type = "PE" },
    @{ Token = 12345003; Name = "NIFTY25800CE"; Type = "CE" },
    @{ Token = 12345004; Name = "NIFTY25600PE"; Type = "PE" },
    @{ Token = 12345005; Name = "NIFTY25900CE"; Type = "CE" }
)

# =============================================================================
# PHASE 1: SERVICE HEALTH
# =============================================================================

Write-Header "PHASE 1: SERVICE HEALTH CHECK"

$services = @(
    @{ Name = "Market Data Gateway"; Url = "$GATEWAY_URL/health" },
    @{ Name = "Feature Engine"; Url = "$FEATURE_ENGINE_URL/health" }
)

$allHealthy = $true
foreach ($svc in $services) {
    try {
        $health = Invoke-RestMethod -Uri $svc.Url -TimeoutSec 5
        Write-OK "$($svc.Name): $($health.status)"
    } catch {
        Write-FAIL "$($svc.Name): Not responding"
        $allHealthy = $false
    }
}

if (-not $allHealthy) {
    Write-Host "[!] Some services unhealthy. Exiting." -ForegroundColor Red
    exit 1
}

# =============================================================================
# PHASE 2: SUBSCRIBE INSTRUMENTS
# =============================================================================

Write-Header "PHASE 2: SUBSCRIBE $($testInstruments.Count) INSTRUMENTS"

$tokens = $testInstruments | ForEach-Object { $_.Token }
Write-INFO "Subscribing: $($tokens -join ', ')"

try {
    $body = @{ instruments = $tokens } | ConvertTo-Json
    $response = Invoke-RestMethod -Uri "$GATEWAY_URL/subscribe" -Method POST -Body $body -ContentType "application/json" -TimeoutSec 5
    Write-OK "Subscribed $($response.total) instruments"
} catch {
    Write-FAIL "Subscribe failed: $_"
}

# Wait for data flow
Write-INFO "Waiting 10 seconds for data to flow..."
Start-Sleep -Seconds 10

# =============================================================================
# PHASE 3: INTERNAL LATENCY
# =============================================================================

Write-Header "PHASE 3: INTERNAL PROCESSING LATENCY"

# Gateway
try {
    $gwStats = Invoke-RestMethod -Uri "$GATEWAY_URL/latency" -TimeoutSec 5
    
    $tickLat = $gwStats.tick_processing
    $pubLat = $gwStats.redis_publish
    
    $tickStatus = if ($tickLat.p99_us -lt 1000) { "PASS" } else { "FAIL" }
    $tickColor = if ($tickStatus -eq "PASS") { "Green" } else { "Red" }
    
    Write-Host "[$tickStatus] Gateway Tick Processing:" -ForegroundColor $tickColor
    Write-Host "        P50: $($tickLat.p50_us) us, P95: $($tickLat.p95_us) us, P99: $($tickLat.p99_us) us" -ForegroundColor Gray
    
    $pubStatus = if ($pubLat.p99_us -lt 10000) { "OK" } else { "SLOW" }
    $pubColor = if ($pubStatus -eq "OK") { "Yellow" } else { "Red" }
    Write-Host "[$pubStatus] Gateway Redis Publish:" -ForegroundColor $pubColor
    Write-Host "        Avg Batch: $($pubLat.avg_us) us, P99: $($pubLat.p99_us) us" -ForegroundColor Gray
} catch {
    Write-FAIL "Cannot get Gateway latency: $_"
}

# Feature Engine
try {
    $feStats = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/stats" -TimeoutSec 5
    
    $calcLat = $feStats.stats.calculation_latency
    
    $calcStatus = if ($calcLat.p99_us -lt 1000) { "PASS" } else { "FAIL" }
    $calcColor = if ($calcStatus -eq "PASS") { "Green" } else { "Red" }
    
    Write-Host "[$calcStatus] Feature Calculation:" -ForegroundColor $calcColor
    Write-Host "        P50: $($calcLat.p50_us) us, P95: $($calcLat.p95_us) us, P99: $($calcLat.p99_us) us" -ForegroundColor Gray
    Write-Host "        Features calculated: $($feStats.stats.features_calculated)" -ForegroundColor Gray
    Write-Host "        Numba JIT: $($feStats.stats.numba_enabled)" -ForegroundColor Gray
} catch {
    Write-FAIL "Cannot get Feature Engine stats: $_"
}

# =============================================================================
# PHASE 4: FEATURE VALUES
# =============================================================================

Write-Header "PHASE 4: FEATURE VALUES FOR ALL INSTRUMENTS"

foreach ($inst in $testInstruments) {
    try {
        $features = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/features/$($inst.Token)" -TimeoutSec 5
        
        if ($features.features -and $features.features.is_valid) {
            $fv = $features.features
            Write-OK "$($inst.Name) (Token: $($inst.Token))"
            Write-Host "    Spot: $($fv.spot_price), VWAP: $($fv.vwap), Deviation: $($fv.vwap_deviation)%" -ForegroundColor Gray
            Write-Host "    Momentum: 5m=$($fv.momentum_5)%, 10m=$($fv.momentum_10)%, 20m=$($fv.momentum_20)%" -ForegroundColor Gray
            Write-Host "    Order Flow: Delta=$($fv.cumulative_delta), Imbalance=$($fv.order_imbalance)" -ForegroundColor Gray
            Write-Host "    Calc Time: $($fv.calculation_time_us) us" -ForegroundColor $(if ($fv.calculation_time_us -lt 200) { "Green" } else { "Yellow" })
        } else {
            Write-INFO "$($inst.Name): Waiting for data..."
        }
    } catch {
        Write-FAIL "$($inst.Name): $_"
    }
}

# =============================================================================
# PHASE 5: THROUGHPUT
# =============================================================================

Write-Header "PHASE 5: THROUGHPUT METRICS"

try {
    $gwStats = Invoke-RestMethod -Uri "$GATEWAY_URL/stats" -TimeoutSec 5
    
    Write-Host "  Gateway:" -ForegroundColor Yellow
    Write-Host "    Tick Rate: $($gwStats.data_source.ticks_per_second) ticks/sec" -ForegroundColor Gray
    Write-Host "    Total Ticks: $($gwStats.data_source.tick_count)" -ForegroundColor Gray
    Write-Host "    Subscriptions: $($gwStats.data_source.subscription_count)" -ForegroundColor Gray
    Write-Host "    Pipeline Batches: $($gwStats.publisher.pipeline_count)" -ForegroundColor Gray
    Write-Host "    Avg Batch Size: $($gwStats.publisher.avg_batch_size)" -ForegroundColor Gray
} catch {}

try {
    $feStats = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/stats" -TimeoutSec 5
    
    Write-Host ""
    Write-Host "  Feature Engine:" -ForegroundColor Yellow
    Write-Host "    Features Calculated: $($feStats.stats.features_calculated)" -ForegroundColor Gray
    Write-Host "    Instruments: $($feStats.instruments)" -ForegroundColor Gray
    Write-Host "    Errors: $($feStats.stats.errors)" -ForegroundColor Gray
} catch {}

# =============================================================================
# SUMMARY
# =============================================================================

Write-Header "PERFORMANCE SUMMARY"

Write-Host ""
Write-Host "+------------------------------------------------------------------+" -ForegroundColor Magenta
Write-Host "|                    MFT PERFORMANCE REPORT                        |" -ForegroundColor Magenta
Write-Host "+------------------------------------------------------------------+" -ForegroundColor Magenta

# Get final stats
try {
    $gwLat = Invoke-RestMethod -Uri "$GATEWAY_URL/latency" -TimeoutSec 5
    $feLat = (Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/stats" -TimeoutSec 5).stats.calculation_latency
    
    $tickP99 = $gwLat.tick_processing.p99_us
    $calcP99 = $feLat.p99_us
    
    $tickStatus = if ($tickP99 -lt 1000) { "PASS" } else { "FAIL" }
    $calcStatus = if ($calcP99 -lt 1000) { "PASS" } else { "FAIL" }
    
    Write-Host "| Gateway Tick P99:     $tickP99 us " -ForegroundColor Magenta -NoNewline
    Write-Host "[$tickStatus]" -ForegroundColor $(if ($tickStatus -eq "PASS") { "Green" } else { "Red" })
    
    Write-Host "| Feature Calc P99:     $calcP99 us " -ForegroundColor Magenta -NoNewline
    Write-Host "[$calcStatus]" -ForegroundColor $(if ($calcStatus -eq "PASS") { "Green" } else { "Red" })
    
    Write-Host "+------------------------------------------------------------------+" -ForegroundColor Magenta
    Write-Host "| TARGET: <1000 us (1 ms) for all internal operations             |" -ForegroundColor Yellow
    Write-Host "+------------------------------------------------------------------+" -ForegroundColor Magenta
    
    $passed = @($tickP99 -lt 1000, $calcP99 -lt 1000) | Where-Object { $_ } | Measure-Object | Select-Object -ExpandProperty Count
    Write-Host ""
    Write-Host "  RESULT: $passed/2 tests passed" -ForegroundColor $(if ($passed -eq 2) { "Green" } else { "Yellow" })
} catch {
    Write-Host "| Error getting final stats" -ForegroundColor Red
}

Write-Host ""
$ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
Write-Host "Test completed at $ts" -ForegroundColor Gray
Write-Host ""

