#!/usr/bin/env pwsh
<#
.SYNOPSIS
    MFT ULTRA-FAST Performance Test with Multiple NIFTY Options
    
.DESCRIPTION
    Comprehensive performance testing suite that:
    - Tests with 5 NIFTY options (ATM ±100, ±200 strikes)
    - Measures internal processing latency
    - Measures API latency
    - Measures end-to-end throughput
    - Generates detailed performance report
    
.PARAMETER RebuildServices
    Rebuild Docker services before testing
    
.PARAMETER TestDuration
    Duration of load test in seconds (default: 30)
#>

param(
    [switch]$RebuildServices,
    [int]$TestDuration = 30
)

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"

$GATEWAY_URL = "http://localhost:8001"
$FEATURE_ENGINE_URL = "http://localhost:8003"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

function Write-Header($text) {
    Write-Host "`n$("=" * 70)" -ForegroundColor Cyan
    Write-Host "  $text" -ForegroundColor Cyan
    Write-Host "$("=" * 70)" -ForegroundColor Cyan
}

function Write-SubHeader($text) {
    Write-Host "`n$("-" * 50)" -ForegroundColor DarkCyan
    Write-Host "  $text" -ForegroundColor DarkCyan
    Write-Host "$("-" * 50)" -ForegroundColor DarkCyan
}

function Write-OK($text) { Write-Host "[PASS] " -ForegroundColor Green -NoNewline; Write-Host $text }
function Write-FAIL($text) { Write-Host "[FAIL] " -ForegroundColor Red -NoNewline; Write-Host $text }
function Write-WARN($text) { Write-Host "[WARN] " -ForegroundColor Yellow -NoNewline; Write-Host $text }
function Write-INFO($text) { Write-Host "[INFO] " -ForegroundColor Gray -NoNewline; Write-Host $text }

function Test-APILatency {
    param([string]$Name, [string]$Url, [int]$Iterations = 100)
    
    $times = @()
    $sw = [System.Diagnostics.Stopwatch]::new()
    
    # Warm-up
    for ($i = 0; $i -lt 5; $i++) {
        try { $null = Invoke-RestMethod -Uri $Url -TimeoutSec 1 } catch {}
    }
    
    # Measurement
    for ($i = 0; $i -lt $Iterations; $i++) {
        $sw.Restart()
        try {
            $null = Invoke-RestMethod -Uri $Url -TimeoutSec 1
            $sw.Stop()
            $times += $sw.Elapsed.TotalMilliseconds
        } catch {}
    }
    
    if ($times.Count -eq 0) { return $null }
    
    $sorted = $times | Sort-Object
    return @{
        Name = $Name
        Min = [math]::Round($sorted[0], 3)
        Avg = [math]::Round(($times | Measure-Object -Average).Average, 3)
        P50 = [math]::Round($sorted[[int]($times.Count * 0.50)], 3)
        P99 = [math]::Round($sorted[[int]([math]::Min($times.Count * 0.99, $times.Count - 1))], 3)
        Max = [math]::Round($sorted[-1], 3)
    }
}

# =============================================================================
# PHASE 0: REBUILD SERVICES (if requested)
# =============================================================================

if ($RebuildServices) {
    Write-Header "REBUILDING SERVICES"
    
    Write-INFO "Rebuilding Market Data Gateway..."
    docker-compose -f docker-compose.yml -f docker-compose.services.yml build market-data-gateway --no-cache 2>&1 | Out-Null
    
    Write-INFO "Rebuilding Feature Engine..."
    docker-compose -f docker-compose.yml -f docker-compose.services.yml build feature-engine --no-cache 2>&1 | Out-Null
    
    Write-INFO "Restarting services..."
    docker-compose -f docker-compose.yml -f docker-compose.services.yml up -d market-data-gateway feature-engine --force-recreate 2>&1 | Out-Null
    
    Write-INFO "Waiting for services to be healthy..."
    Start-Sleep -Seconds 20
}

# =============================================================================
# PHASE 1: SERVICE HEALTH CHECK
# =============================================================================

Write-Header "PHASE 1: SERVICE HEALTH CHECK"

$services = @(
    @{ Name = "Redis"; Check = { docker exec mft-redis-master redis-cli -a change_this_redis_password ping 2>&1 } },
    @{ Name = "Gateway"; Url = "$GATEWAY_URL/health" },
    @{ Name = "Feature Engine"; Url = "$FEATURE_ENGINE_URL/health" }
)

$allHealthy = $true
foreach ($svc in $services) {
    if ($svc.Url) {
        try {
            $health = Invoke-RestMethod -Uri $svc.Url -TimeoutSec 5
            Write-OK "$($svc.Name): $($health.status)"
        } catch {
            Write-FAIL "$($svc.Name): Not responding"
            $allHealthy = $false
        }
    } elseif ($svc.Check) {
        $result = & $svc.Check
        if ($result -match "PONG") {
            Write-OK "$($svc.Name): PONG"
        } else {
            Write-FAIL "$($svc.Name): $result"
            $allHealthy = $false
        }
    }
}

if (-not $allHealthy) {
    Write-Host "`n[!] Some services are unhealthy. Please fix before testing." -ForegroundColor Red
    exit 1
}

# =============================================================================
# PHASE 2: NIFTY OPTIONS SETUP
# =============================================================================

Write-Header "PHASE 2: NIFTY OPTIONS SETUP"

# Define 5 test options (simulated tokens for testing)
$testOptions = @(
    @{ Token = 256265; Symbol = "NIFTY 50"; Type = "Index"; Strike = 0 },
    @{ Token = 260105; Symbol = "NIFTY BANK"; Type = "Index"; Strike = 0 },
    @{ Token = 12345001; Symbol = "NIFTY25700CE"; Type = "CE"; Strike = 25700 },
    @{ Token = 12345002; Symbol = "NIFTY25700PE"; Type = "PE"; Strike = 25700 },
    @{ Token = 12345003; Symbol = "NIFTY25800CE"; Type = "CE"; Strike = 25800 }
)

Write-INFO "Test instruments: $($testOptions.Count)"
foreach ($opt in $testOptions) {
    Write-Host "  - $($opt.Symbol) (Token: $($opt.Token))" -ForegroundColor Gray
}

# Subscribe instruments to gateway
try {
    $body = @{ instruments = ($testOptions | ForEach-Object { $_.Token }) } | ConvertTo-Json
    $null = Invoke-RestMethod -Uri "$GATEWAY_URL/subscribe" -Method POST -Body $body -ContentType "application/json" -TimeoutSec 5
    Write-OK "Subscribed $($testOptions.Count) instruments"
} catch {
    Write-WARN "Subscribe failed (using defaults): $_"
}

# Wait for data to flow
Write-INFO "Waiting for data flow to stabilize..."
Start-Sleep -Seconds 5

# =============================================================================
# PHASE 3: INTERNAL LATENCY MEASUREMENT
# =============================================================================

Write-Header "PHASE 3: INTERNAL PROCESSING LATENCY"

Write-SubHeader "Target: <1000 μs (1 ms) for all internal operations"

# Gateway stats
try {
    $gwStats = Invoke-RestMethod -Uri "$GATEWAY_URL/stats" -TimeoutSec 5
    
    if ($gwStats.data_source.latency) {
        $lat = $gwStats.data_source.latency
        $status = if ($lat.p99_us -lt 1000) { "PASS" } else { "FAIL" }
        $color = if ($status -eq "PASS") { "Green" } else { "Red" }
        
        Write-Host "[$status] Gateway Tick Processing:" -ForegroundColor $color
        Write-Host "        Min: $($lat.min_us) μs" -ForegroundColor Gray
        Write-Host "        Avg: $([math]::Round($lat.avg_us, 1)) μs" -ForegroundColor Gray
        Write-Host "        P50: $($lat.p50_us) μs" -ForegroundColor Gray
        Write-Host "        P95: $($lat.p95_us) μs" -ForegroundColor Gray
        Write-Host "        P99: $($lat.p99_us) μs" -ForegroundColor $(if ($lat.p99_us -lt 1000) { "Green" } else { "Red" })
    }
    
    if ($gwStats.publisher.latency) {
        $lat = $gwStats.publisher.latency
        $status = if ($lat.p99_us -lt 1000) { "PASS" } else { "FAIL" }
        $color = if ($status -eq "PASS") { "Green" } else { "Red" }
        
        Write-Host "[$status] Gateway Redis Publish (Pipelined):" -ForegroundColor $color
        Write-Host "        Min: $($lat.min_us) μs" -ForegroundColor Gray
        Write-Host "        Avg: $([math]::Round($lat.avg_us, 1)) μs" -ForegroundColor Gray
        Write-Host "        P99: $($lat.p99_us) μs" -ForegroundColor $(if ($lat.p99_us -lt 1000) { "Green" } else { "Red" })
        
        if ($gwStats.publisher.avg_batch_size) {
            Write-Host "        Avg Batch Size: $($gwStats.publisher.avg_batch_size)" -ForegroundColor Gray
        }
    }
    
    Write-INFO "Tick Rate: $($gwStats.data_source.ticks_per_second) ticks/sec"
    Write-INFO "Total Ticks: $($gwStats.data_source.tick_count)"
} catch {
    Write-FAIL "Cannot get Gateway stats: $_"
}

# Feature Engine stats
try {
    $feStats = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/stats" -TimeoutSec 5
    
    $calcMs = $feStats.stats.last_calculation_ms
    $status = if ($calcMs -lt 1.0) { "PASS" } else { "FAIL" }
    $color = if ($status -eq "PASS") { "Green" } else { "Red" }
    
    Write-Host "[$status] Feature Engine Calculation:" -ForegroundColor $color
    Write-Host "        Last Calc: $([math]::Round($calcMs * 1000, 1)) μs ($([math]::Round($calcMs, 3)) ms)" -ForegroundColor Gray
    
    if ($feStats.stats.calculation_times_us) {
        $times = $feStats.stats.calculation_times_us
        $avg = ($times | Measure-Object -Average).Average
        Write-Host "        Avg Calc: $([math]::Round($avg, 1)) μs" -ForegroundColor $(if ($avg -lt 1000) { "Green" } else { "Red" })
        Write-Host "        Recent: $($times -join ', ') μs" -ForegroundColor Gray
    }
    
    Write-INFO "Features Calculated: $($feStats.stats.features_calculated)"
} catch {
    Write-FAIL "Cannot get Feature Engine stats: $_"
}

# =============================================================================
# PHASE 4: API LATENCY MEASUREMENT
# =============================================================================

Write-Header "PHASE 4: API LATENCY MEASUREMENT"

Write-SubHeader "Measuring 100 calls per endpoint"

$apiResults = @()

# Test endpoints
$endpoints = @(
    @{ Name = "Gateway /health"; Url = "$GATEWAY_URL/health" },
    @{ Name = "Gateway /stats"; Url = "$GATEWAY_URL/stats" },
    @{ Name = "Gateway /latency"; Url = "$GATEWAY_URL/latency" },
    @{ Name = "Feature /health"; Url = "$FEATURE_ENGINE_URL/health" },
    @{ Name = "Feature /stats"; Url = "$FEATURE_ENGINE_URL/stats" },
    @{ Name = "Feature /features/256265"; Url = "$FEATURE_ENGINE_URL/features/256265" }
)

foreach ($ep in $endpoints) {
    $result = Test-APILatency -Name $ep.Name -Url $ep.Url
    if ($result) {
        $apiResults += $result
        $status = if ($result.P99 -lt 10) { "FAST" } elseif ($result.P99 -lt 50) { "OK" } else { "SLOW" }
        $color = if ($status -eq "FAST") { "Green" } elseif ($status -eq "OK") { "Yellow" } else { "Red" }
        
        Write-Host "[$status] $($result.Name)" -ForegroundColor $color
        Write-Host "        Min: $($result.Min) ms, Avg: $($result.Avg) ms, P99: $($result.P99) ms" -ForegroundColor Gray
    }
}

# =============================================================================
# PHASE 5: FEATURE VALUES FOR ALL OPTIONS
# =============================================================================

Write-Header "PHASE 5: FEATURE VALUES FOR TEST OPTIONS"

foreach ($opt in $testOptions | Select-Object -First 3) {
    try {
        $features = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/features/$($opt.Token)" -TimeoutSec 5
        
        if ($features.features -and $features.features.is_valid) {
            $fv = $features.features
            Write-OK "$($opt.Symbol) (Token: $($opt.Token))"
            Write-Host "    Spot: $($fv.spot_price)" -ForegroundColor Gray
            Write-Host "    VWAP: $($fv.vwap), Deviation: $($fv.vwap_deviation)%" -ForegroundColor Gray
            Write-Host "    Momentum: 5m=$($fv.momentum_5)%, 10m=$($fv.momentum_10)%, 20m=$($fv.momentum_20)%" -ForegroundColor Gray
            Write-Host "    Order Flow: Delta=$($fv.cumulative_delta), Imbalance=$($fv.order_imbalance)" -ForegroundColor Gray
            Write-Host "    Calc Time: $($fv.calculation_time_us) μs" -ForegroundColor $(if ($fv.calculation_time_us -lt 500) { "Green" } else { "Yellow" })
        } else {
            Write-WARN "$($opt.Symbol): No valid features"
        }
    } catch {
        Write-WARN "$($opt.Symbol): $_"
    }
}

# =============================================================================
# PHASE 6: THROUGHPUT TEST
# =============================================================================

Write-Header "PHASE 6: THROUGHPUT METRICS"

try {
    $gwStats = Invoke-RestMethod -Uri "$GATEWAY_URL/stats" -TimeoutSec 5
    $feStats = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/stats" -TimeoutSec 5
    
    Write-Host ""
    Write-Host "  GATEWAY THROUGHPUT:" -ForegroundColor Yellow
    Write-Host "    Tick Rate: $($gwStats.data_source.ticks_per_second) ticks/sec" -ForegroundColor Gray
    Write-Host "    Total Ticks: $($gwStats.data_source.tick_count)" -ForegroundColor Gray
    Write-Host "    Subscriptions: $($gwStats.data_source.subscription_count)" -ForegroundColor Gray
    
    if ($gwStats.publisher.pipeline_count) {
        Write-Host "    Pipeline Batches: $($gwStats.publisher.pipeline_count)" -ForegroundColor Gray
        Write-Host "    Avg Batch Size: $($gwStats.publisher.avg_batch_size)" -ForegroundColor Gray
    }
    
    Write-Host ""
    Write-Host "  FEATURE ENGINE THROUGHPUT:" -ForegroundColor Yellow
    Write-Host "    Features Calculated: $($feStats.stats.features_calculated)" -ForegroundColor Gray
    Write-Host "    Instruments: $($feStats.instruments)" -ForegroundColor Gray
    
    if ($feStats.stats.features_calculated -gt 0 -and $gwStats.data_source.tick_count -gt 0) {
        $ratio = [math]::Round($feStats.stats.features_calculated / $gwStats.data_source.tick_count, 2)
        Write-Host "    Feature/Tick Ratio: $ratio" -ForegroundColor Gray
    }
} catch {}

# =============================================================================
# SUMMARY REPORT
# =============================================================================

Write-Header "PERFORMANCE SUMMARY REPORT"

Write-Host ""
Write-Host "  +----------------------------------------------------------------+" -ForegroundColor Magenta
Write-Host "  |                    MFT PERFORMANCE REPORT                      |" -ForegroundColor Magenta
Write-Host "  +----------------------------------------------------------------+" -ForegroundColor Magenta

# Gateway metrics
$gwPassed = $false
$pubPassed = $false
$fePassed = $false

try {
    $gwStats = Invoke-RestMethod -Uri "$GATEWAY_URL/stats" -TimeoutSec 5
    $lat = $gwStats.data_source.latency
    $pubLat = $gwStats.publisher.latency
    
    if ($lat.p99_us -lt 1000) { $gwPassed = $true }
    if ($pubLat.p99_us -lt 1000) { $pubPassed = $true }
    
    $gwStatus = if ($gwPassed) { "PASS" } else { "FAIL" }
    $gwColor = if ($gwPassed) { "Green" } else { "Red" }
    Write-Host "  | Gateway Tick P99: $($lat.p99_us) us " -ForegroundColor Magenta -NoNewline
    Write-Host "[$gwStatus]" -ForegroundColor $gwColor
    
    $pubStatus = if ($pubPassed) { "PASS" } else { "FAIL" }
    $pubColor = if ($pubPassed) { "Green" } else { "Red" }
    Write-Host "  | Gateway Redis P99: $($pubLat.p99_us) us " -ForegroundColor Magenta -NoNewline
    Write-Host "[$pubStatus]" -ForegroundColor $pubColor
}
catch {
    Write-Host "  | Gateway: Error getting stats" -ForegroundColor Red
}

# Feature Engine metrics
try {
    $feStats = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/stats" -TimeoutSec 5
    $times = $feStats.stats.calculation_times_us
    if ($times -and $times.Count -gt 0) {
        $avgCalc = [math]::Round(($times | Measure-Object -Average).Average, 1)
        if ($avgCalc -lt 1000) { $fePassed = $true }
        
        $feStatus = if ($fePassed) { "PASS" } else { "FAIL" }
        $feColor = if ($fePassed) { "Green" } else { "Red" }
        Write-Host "  | Feature Calc Avg: $avgCalc us " -ForegroundColor Magenta -NoNewline
        Write-Host "[$feStatus]" -ForegroundColor $feColor
    }
}
catch {
    Write-Host "  | Feature Engine: Error getting stats" -ForegroundColor Red
}

Write-Host "  +----------------------------------------------------------------+" -ForegroundColor Magenta
Write-Host "  | TARGET: <1000 us (1 ms) for all internal operations           |" -ForegroundColor Yellow
Write-Host "  +----------------------------------------------------------------+" -ForegroundColor Magenta

$totalPassed = @($gwPassed, $pubPassed, $fePassed) | Where-Object { $_ } | Measure-Object | Select-Object -ExpandProperty Count
$totalTests = 3
Write-Host ""
Write-Host "  OVERALL: $totalPassed/$totalTests tests passed" -ForegroundColor $(if ($totalPassed -eq $totalTests) { "Green" } else { "Yellow" })

Write-Host ""
$timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
Write-Host "Test completed at $timestamp" -ForegroundColor Gray
Write-Host ""

