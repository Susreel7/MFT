#!/usr/bin/env pwsh
<#
.SYNOPSIS
    MFT End-to-End Pipeline Test - Tests running services with real option data
#>

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"

# Configuration
$GATEWAY_URL = "http://localhost:8001"
$ORDERBOOK_URL = "http://localhost:8002"
$FEATURE_ENGINE_URL = "http://localhost:8003"
$REDIS_PASSWORD = "change_this_redis_password"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

# Results tracking
$Results = @{
    Latencies = @{}
    Throughput = @{}
    Features = @{}
    Errors = @()
}

function Write-Header($text) {
    Write-Host "`n" -NoNewline
    Write-Host ("=" * 70) -ForegroundColor Cyan
    Write-Host "  $text" -ForegroundColor Cyan
    Write-Host ("=" * 70) -ForegroundColor Cyan
}

function Write-Success($text) {
    Write-Host "[OK] " -ForegroundColor Green -NoNewline
    Write-Host $text
}

function Write-Fail($text) {
    Write-Host "[FAIL] " -ForegroundColor Red -NoNewline
    Write-Host $text
    $Results.Errors += $text
}

function Write-Info($text) {
    Write-Host "[INFO] " -ForegroundColor Gray -NoNewline
    Write-Host $text
}

function Write-Metric($name, $value, $unit = "") {
    Write-Host "  $name : " -ForegroundColor Gray -NoNewline
    Write-Host "$value $unit" -ForegroundColor White
}

# =============================================================================
# PHASE 1: Check Services
# =============================================================================
Write-Header "PHASE 1: SERVICE HEALTH CHECK"

$services = @(
    @{ Name = "Market Data Gateway"; Url = "$GATEWAY_URL/health" },
    @{ Name = "Order Book Service"; Url = "$ORDERBOOK_URL/health" },
    @{ Name = "Feature Engine"; Url = "$FEATURE_ENGINE_URL/health" }
)

foreach ($svc in $services) {
    try {
        $response = Invoke-RestMethod -Uri $svc.Url -TimeoutSec 5
        if ($response.status -eq "healthy" -or $response.status -eq "ok") {
            Write-Success "$($svc.Name) is healthy"
        } else {
            Write-Fail "$($svc.Name) status: $($response.status)"
        }
    } catch {
        Write-Fail "$($svc.Name) is not responding: $_"
    }
}

# Check Redis
Write-Info "Checking Redis..."
$redisPing = docker exec mft-redis-master redis-cli -a $REDIS_PASSWORD ping 2>&1
if ($redisPing -match "PONG") {
    Write-Success "Redis is responding"
} else {
    Write-Fail "Redis not responding: $redisPing"
}

# =============================================================================
# PHASE 2: Get Kite Credentials and Fetch Option Data
# =============================================================================
Write-Header "PHASE 2: FETCH OPTION DATA FROM KITE API"

# Load credentials
$credPath = Join-Path $ProjectRoot "config\credentials.yaml"
$content = Get-Content $credPath -Raw
$apiKey = if ($content -match 'api_key:\s*"([^"]+)"') { $matches[1] } else { $null }
$accessToken = if ($content -match 'access_token:\s*"([^"]+)"') { $matches[1] } else { $null }

if (-not $apiKey -or -not $accessToken) {
    Write-Fail "Kite credentials not found"
    exit 1
}
Write-Success "Kite credentials loaded"

$headers = @{
    "X-Kite-Version" = "3"
    "Authorization" = "token ${apiKey}:${accessToken}"
}

# Get NIFTY quote to find ATM strike
Write-Info "Fetching NIFTY quote..."
try {
    $quoteUrl = "https://api.kite.trade/quote?i=NSE:NIFTY 50"
    $quote = Invoke-RestMethod -Uri $quoteUrl -Headers $headers -TimeoutSec 30
    $niftyPrice = $quote.data.'NSE:NIFTY 50'.last_price
    Write-Success "NIFTY Price: $niftyPrice"
    $Results.Features["nifty_price"] = $niftyPrice
} catch {
    Write-Fail "Failed to get NIFTY quote: $_"
    $niftyPrice = 23500  # Default
}

# Calculate ATM strike
$atmStrike = [math]::Round($niftyPrice / 50) * 50
Write-Info "ATM Strike: $atmStrike"

# Get historical data for NIFTY (as option data may not be available)
Write-Info "Fetching historical data..."
$instrumentToken = 256265  # NIFTY 50

$yesterday = (Get-Date).AddDays(-1)
if ($yesterday.DayOfWeek -eq 'Saturday') { $yesterday = $yesterday.AddDays(-1) }
if ($yesterday.DayOfWeek -eq 'Sunday') { $yesterday = $yesterday.AddDays(-2) }

$fromStr = $yesterday.ToString("yyyy-MM-dd 09:15:00")
$toStr = $yesterday.ToString("yyyy-MM-dd 15:30:00")

try {
    $histUrl = "https://api.kite.trade/instruments/historical/$instrumentToken/minute?from=$fromStr&to=$toStr"
    $histData = Invoke-RestMethod -Uri $histUrl -Headers $headers -TimeoutSec 60
    $candles = $histData.data.candles
    Write-Success "Got $($candles.Count) candles for NIFTY"
    $Results.Features["candles_count"] = $candles.Count
} catch {
    Write-Fail "Failed to get historical data: $_"
    $candles = @()
}

# =============================================================================
# PHASE 3: Push Data Through Pipeline
# =============================================================================
Write-Header "PHASE 3: PUSH DATA THROUGH PIPELINE"

if ($candles.Count -gt 0) {
    Write-Info "Pushing $($candles.Count) candles to Redis stream..."
    
    $pushLatencies = @()
    $processedCount = 0
    $startTime = Get-Date
    
    # Take only first 100 candles for speed
    $testCandles = $candles | Select-Object -First 100
    
    foreach ($candle in $testCandles) {
        $timestamp = $candle[0]
        $open = $candle[1]
        $high = $candle[2]
        $low = $candle[3]
        $close = $candle[4]
        $volume = $candle[5]
        
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        
        # Push to Redis stream
        $result = docker exec mft-redis-master redis-cli -a $REDIS_PASSWORD XADD mft:ticks MAXLEN "~" 10000 "*" `
            instrument_token $instrumentToken `
            last_price $close `
            volume $volume `
            oi ([int]($volume * 10)) `
            best_bid ($close - 0.5) `
            best_ask ($close + 0.5) `
            total_buy_quantity ([int]($volume * 2)) `
            total_sell_quantity ([int]($volume * 1.8)) 2>&1
        
        $sw.Stop()
        $pushLatencies += $sw.Elapsed.TotalMilliseconds
        $processedCount++
        
        if ($processedCount % 20 -eq 0) {
            Write-Host "." -NoNewline
        }
    }
    Write-Host ""
    
    $duration = ((Get-Date) - $startTime).TotalSeconds
    
    $Results.Throughput["push_count"] = $processedCount
    $Results.Throughput["push_duration_sec"] = [math]::Round($duration, 2)
    $Results.Throughput["push_rate"] = [math]::Round($processedCount / $duration, 2)
    
    Write-Success "Pushed $processedCount ticks in $([math]::Round($duration, 2))s"
    Write-Metric "Throughput" "$([math]::Round($processedCount / $duration, 2))" "ticks/sec"
    
    if ($pushLatencies.Count -gt 0) {
        $sorted = $pushLatencies | Sort-Object
        $Results.Latencies["push_avg_ms"] = [math]::Round(($pushLatencies | Measure-Object -Average).Average, 3)
        $Results.Latencies["push_p99_ms"] = [math]::Round($sorted[[int]($pushLatencies.Count * 0.99)], 3)
        Write-Metric "Push Latency (avg)" "$($Results.Latencies['push_avg_ms'])" "ms"
        Write-Metric "Push Latency (p99)" "$($Results.Latencies['push_p99_ms'])" "ms"
    }
    
    # Wait for data to propagate
    Write-Info "Waiting 3 seconds for data to propagate..."
    Start-Sleep -Seconds 3
}

# =============================================================================
# PHASE 4: Measure API Latencies
# =============================================================================
Write-Header "PHASE 4: API LATENCY MEASUREMENTS"

function Measure-API {
    param([string]$Name, [string]$Url, [int]$Iterations = 50)
    
    $times = @()
    for ($i = 0; $i -lt $Iterations; $i++) {
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        try {
            $null = Invoke-RestMethod -Uri $Url -TimeoutSec 5
            $sw.Stop()
            $times += $sw.Elapsed.TotalMilliseconds
        } catch {}
    }
    
    if ($times.Count -eq 0) { return $null }
    
    $sorted = $times | Sort-Object
    $result = @{
        Avg = [math]::Round(($times | Measure-Object -Average).Average, 3)
        P50 = [math]::Round($sorted[[int]($times.Count * 0.50)], 3)
        P99 = [math]::Round($sorted[[int]($times.Count * 0.99)], 3)
        Min = [math]::Round($sorted[0], 3)
        Max = [math]::Round($sorted[-1], 3)
    }
    
    Write-Metric "$Name" "avg=$($result.Avg)ms, p50=$($result.P50)ms, p99=$($result.P99)ms"
    return $result
}

$Results.Latencies["gateway_health"] = Measure-API "Gateway /health" "$GATEWAY_URL/health"
$Results.Latencies["gateway_stats"] = Measure-API "Gateway /stats" "$GATEWAY_URL/stats"
$Results.Latencies["orderbook_health"] = Measure-API "OrderBook /health" "$ORDERBOOK_URL/health"
$Results.Latencies["orderbook_stats"] = Measure-API "OrderBook /stats" "$ORDERBOOK_URL/stats"
$Results.Latencies["feature_health"] = Measure-API "Feature /health" "$FEATURE_ENGINE_URL/health"
$Results.Latencies["feature_current"] = Measure-API "Feature /features/current" "$FEATURE_ENGINE_URL/features/current"

# =============================================================================
# PHASE 5: Validate Feature Engine Output
# =============================================================================
Write-Header "PHASE 5: FEATURE ENGINE VALIDATION"

Write-Info "Getting current features..."
try {
    $features = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/features/$instrumentToken" -TimeoutSec 10
    
    if ($features -and $features.features) {
        $fv = $features.features
        Write-Success "Feature vector retrieved for instrument $instrumentToken"
        
        Write-Host ""
        Write-Host "  PRICE FEATURES:" -ForegroundColor Yellow
        Write-Metric "    Spot Price" $fv.spot_price
        Write-Metric "    VWAP" $fv.vwap
        Write-Metric "    VWAP Deviation" "$([math]::Round($fv.vwap_deviation, 4))%"
        Write-Metric "    ATR" $fv.atr
        Write-Metric "    ATR %" "$([math]::Round($fv.atr_pct, 4))%"
        Write-Metric "    Momentum (5)" "$([math]::Round($fv.momentum_5, 4))%"
        Write-Metric "    Momentum (10)" "$([math]::Round($fv.momentum_10, 4))%"
        Write-Metric "    Day Range" "$([math]::Round($fv.day_range_pct, 4))%"
        Write-Metric "    Position in Range" "$([math]::Round($fv.position_in_range, 4))"
        
        Write-Host ""
        Write-Host "  ORDER FLOW FEATURES:" -ForegroundColor Yellow
        Write-Metric "    Open Interest" $fv.open_interest
        Write-Metric "    OI Change" "$([math]::Round($fv.oi_change_pct, 4))%"
        Write-Metric "    OI Direction" $fv.oi_direction
        Write-Metric "    PCR (OI)" $([math]::Round($fv.pcr_oi, 4))
        Write-Metric "    Cumulative Delta" $([math]::Round($fv.cumulative_delta, 4))
        Write-Metric "    Buy Ratio" "$([math]::Round($fv.buy_ratio * 100, 2))%"
        Write-Metric "    Sell Ratio" "$([math]::Round($fv.sell_ratio * 100, 2))%"
        Write-Metric "    Order Imbalance" $([math]::Round($fv.order_imbalance, 4))
        
        if ($fv.long_buildup) { Write-Host "    [FLAG] Long Buildup" -ForegroundColor Green }
        if ($fv.short_buildup) { Write-Host "    [FLAG] Short Buildup" -ForegroundColor Red }
        if ($fv.long_unwinding) { Write-Host "    [FLAG] Long Unwinding" -ForegroundColor Yellow }
        if ($fv.short_covering) { Write-Host "    [FLAG] Short Covering" -ForegroundColor Yellow }
        
        Write-Host ""
        Write-Host "  MARKET STRUCTURE:" -ForegroundColor Yellow
        Write-Metric "    Bid-Ask Spread" "$([math]::Round($fv.bid_ask_spread, 4))%"
        Write-Metric "    Liquidity Score" $([math]::Round($fv.liquidity_score, 4))
        Write-Metric "    Depth Imbalance" $([math]::Round($fv.market_depth_imbalance, 4))
        
        Write-Host ""
        Write-Host "  TIME FEATURES:" -ForegroundColor Yellow
        Write-Metric "    Minutes Since Open" $fv.minutes_since_open
        Write-Metric "    Minutes To Close" $fv.minutes_to_close
        Write-Metric "    Day of Week" $fv.day_of_week
        Write-Metric "    Is Expiry Day" $fv.is_expiry_day
        
        Write-Host ""
        Write-Host "  VALIDITY:" -ForegroundColor Yellow
        Write-Metric "    Is Valid" $fv.is_valid
        Write-Metric "    Has Volatility" $fv.has_volatility
        Write-Metric "    Has Greeks" $fv.has_greeks
        Write-Metric "    Has Order Flow" $fv.has_orderflow
        
        $Results.Features["feature_vector"] = $fv
    } else {
        Write-Fail "No features returned"
    }
} catch {
    Write-Fail "Failed to get features: $_"
}

# =============================================================================
# PHASE 6: Check Order Book State
# =============================================================================
Write-Header "PHASE 6: ORDER BOOK STATE"

try {
    $obStats = Invoke-RestMethod -Uri "$ORDERBOOK_URL/stats" -TimeoutSec 10
    Write-Success "Order Book stats retrieved"
    Write-Metric "  Books" $obStats.books
    Write-Metric "  Updates Processed" $obStats.updates_processed
    Write-Metric "  Uptime" "$([math]::Round($obStats.uptime_seconds, 0)) sec"
    $Results.Features["orderbook_stats"] = $obStats
} catch {
    Write-Info "Could not get order book stats: $_"
}

try {
    $book = Invoke-RestMethod -Uri "$ORDERBOOK_URL/book/$instrumentToken" -TimeoutSec 10
    if ($book) {
        Write-Success "Order book data for $instrumentToken"
        Write-Metric "  Best Bid" $book.best_bid
        Write-Metric "  Best Ask" $book.best_ask
        Write-Metric "  Spread" "$([math]::Round($book.spread_bps, 2)) bps"
        Write-Metric "  Mid Price" $book.mid_price
        $Results.Features["orderbook_data"] = $book
    }
} catch {
    Write-Info "Order book not available for $instrumentToken"
}

# =============================================================================
# PHASE 7: Check Redis Stream State
# =============================================================================
Write-Header "PHASE 7: REDIS STREAM STATE"

$streamLen = docker exec mft-redis-master redis-cli -a $REDIS_PASSWORD XLEN mft:ticks 2>&1
if ($streamLen -match '\d+') {
    $len = [int]($streamLen -replace '\D', '')
    Write-Success "mft:ticks stream length: $len"
    $Results.Features["ticks_stream_length"] = $len
}

$featuresStreamLen = docker exec mft-redis-master redis-cli -a $REDIS_PASSWORD XLEN mft:features 2>&1
if ($featuresStreamLen -match '\d+') {
    $len = [int]($featuresStreamLen -replace '\D', '')
    Write-Success "mft:features stream length: $len"
    $Results.Features["features_stream_length"] = $len
}

# =============================================================================
# SUMMARY
# =============================================================================
Write-Header "TEST SUMMARY"

Write-Host ""
Write-Host "  LATENCY RESULTS:" -ForegroundColor Yellow
foreach ($key in $Results.Latencies.Keys) {
    if ($Results.Latencies[$key]) {
        $lat = $Results.Latencies[$key]
        if ($lat -is [hashtable]) {
            Write-Host "    $key : avg=$($lat.Avg)ms, p99=$($lat.P99)ms" -ForegroundColor White
        } else {
            Write-Host "    $key : $lat ms" -ForegroundColor White
        }
    }
}

Write-Host ""
Write-Host "  THROUGHPUT:" -ForegroundColor Yellow
Write-Host "    Data Push Rate: $($Results.Throughput['push_rate']) ticks/sec" -ForegroundColor White
Write-Host "    Total Ticks Pushed: $($Results.Throughput['push_count'])" -ForegroundColor White

Write-Host ""
Write-Host "  ERRORS: " -ForegroundColor Yellow -NoNewline
if ($Results.Errors.Count -eq 0) {
    Write-Host "None" -ForegroundColor Green
} else {
    Write-Host "$($Results.Errors.Count)" -ForegroundColor Red
    foreach ($err in $Results.Errors) {
        Write-Host "    - $err" -ForegroundColor Red
    }
}

# Export results
$resultsFile = Join-Path $ProjectRoot "test-results-$(Get-Date -Format 'yyyyMMdd-HHmmss').json"
$Results | ConvertTo-Json -Depth 10 | Out-File $resultsFile -Encoding utf8
Write-Host ""
Write-Host "  Results saved to: $resultsFile" -ForegroundColor Gray

Write-Host ""
Write-Host ("=" * 70) -ForegroundColor Magenta
Write-Host "  TEST COMPLETED" -ForegroundColor Magenta
Write-Host ("=" * 70) -ForegroundColor Magenta

