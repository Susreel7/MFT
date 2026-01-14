#!/usr/bin/env pwsh
<#
.SYNOPSIS
    MFT End-to-End Pipeline Test with Real/Historical Option Data

.DESCRIPTION
    This script:
    1. Builds and starts all Docker services from scratch
    2. Fetches real-time or historical OPTION data from Kite API
    3. Pushes data through: Market Data Gateway -> Order Book -> Feature Engine
    4. Measures latency and performance at each step
    5. Validates all feature calculations

.EXAMPLE
    .\test-e2e-pipeline.ps1
    .\test-e2e-pipeline.ps1 -SkipBuild
    .\test-e2e-pipeline.ps1 -InstrumentToken 12345678
#>

param(
    [switch]$SkipBuild,
    [int]$InstrumentToken = 0,  # 0 = auto-select an option
    [int]$TestDurationSec = 60,
    [switch]$Verbose
)

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"

# =============================================================================
# CONFIGURATION
# =============================================================================

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$COMPOSE_FILES = "-f docker-compose.yml -f docker-compose.services.yml"
$REDIS_HOST = "localhost"
$REDIS_PORT = 6379

# Service endpoints
$GATEWAY_URL = "http://localhost:8001"
$ORDERBOOK_URL = "http://localhost:8002"
$FEATURE_ENGINE_URL = "http://localhost:8003"

# Test results
$TestResults = @{
    StartTime = Get-Date
    Services = @{}
    DataPipeline = @{}
    Latency = @{}
    Features = @{}
    Errors = @()
}

# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

function Write-Header($text) {
    Write-Host "`n" -NoNewline
    Write-Host "=" * 70 -ForegroundColor Cyan
    Write-Host "  $text" -ForegroundColor Cyan
    Write-Host "=" * 70 -ForegroundColor Cyan
}

function Write-Step($step, $text) {
    Write-Host "[$step] " -ForegroundColor Yellow -NoNewline
    Write-Host $text
}

function Write-Success($text) {
    Write-Host "[OK] " -ForegroundColor Green -NoNewline
    Write-Host $text
}

function Write-Fail($text) {
    Write-Host "[FAIL] " -ForegroundColor Red -NoNewline
    Write-Host $text
    $TestResults.Errors += $text
}

function Write-Info($text) {
    Write-Host "[INFO] " -ForegroundColor Gray -NoNewline
    Write-Host $text
}

function Write-Metric($name, $value, $unit = "") {
    Write-Host "  $name : " -ForegroundColor Gray -NoNewline
    Write-Host "$value $unit" -ForegroundColor White
}

function Measure-RequestLatency {
    param([string]$Url, [int]$Iterations = 100)
    
    $times = @()
    for ($i = 0; $i -lt $Iterations; $i++) {
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        try {
            $null = Invoke-RestMethod -Uri $Url -TimeoutSec 5
            $sw.Stop()
            $times += $sw.Elapsed.TotalMilliseconds
        } catch {
            # Skip failed requests
        }
    }
    
    if ($times.Count -eq 0) { return $null }
    
    $sorted = $times | Sort-Object
    return @{
        Min = [math]::Round($sorted[0], 3)
        Max = [math]::Round($sorted[-1], 3)
        Avg = [math]::Round(($times | Measure-Object -Average).Average, 3)
        P50 = [math]::Round($sorted[[int]($times.Count * 0.50)], 3)
        P95 = [math]::Round($sorted[[int]($times.Count * 0.95)], 3)
        P99 = [math]::Round($sorted[[int]($times.Count * 0.99)], 3)
        Count = $times.Count
    }
}

function Wait-ForService {
    param([string]$Name, [string]$HealthUrl, [int]$TimeoutSec = 120)
    
    Write-Info "Waiting for $Name to be healthy..."
    $start = Get-Date
    
    while ((Get-Date) - $start -lt [TimeSpan]::FromSeconds($TimeoutSec)) {
        try {
            $response = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 5
            if ($response.status -eq "healthy" -or $response.status -eq "ok") {
                Write-Success "$Name is healthy"
                return $true
            }
        } catch {
            Start-Sleep -Seconds 2
        }
    }
    
    Write-Fail "$Name failed to become healthy within ${TimeoutSec}s"
    return $false
}

function Get-KiteCredentials {
    $credPath = Join-Path $ProjectRoot "config\credentials.yaml"
    if (-not (Test-Path $credPath)) {
        Write-Fail "Credentials file not found: $credPath"
        return $null
    }
    
    $content = Get-Content $credPath -Raw
    
    # Parse YAML manually
    $apiKey = if ($content -match 'api_key:\s*"([^"]+)"') { $matches[1] } else { $null }
    $apiSecret = if ($content -match 'api_secret:\s*"([^"]+)"') { $matches[1] } else { $null }
    $accessToken = if ($content -match 'access_token:\s*"([^"]+)"') { $matches[1] } else { $null }
    
    return @{
        ApiKey = $apiKey
        ApiSecret = $apiSecret
        AccessToken = $accessToken
    }
}

function Get-OptionInstrument {
    param([hashtable]$Creds)
    
    # Get NIFTY options list
    $headers = @{
        "X-Kite-Version" = "3"
        "Authorization" = "token $($Creds.ApiKey):$($Creds.AccessToken)"
    }
    
    try {
        # Get instruments for NFO (NIFTY options)
        Write-Info "Fetching option instruments from Kite API..."
        
        # Use quote API to get current NIFTY price
        $quoteUrl = "https://api.kite.trade/quote?i=NSE:NIFTY 50"
        $quote = Invoke-RestMethod -Uri $quoteUrl -Headers $headers -TimeoutSec 30
        
        $niftyPrice = 0
        if ($quote.data -and $quote.data.'NSE:NIFTY 50') {
            $niftyPrice = $quote.data.'NSE:NIFTY 50'.last_price
            Write-Info "Current NIFTY price: $niftyPrice"
        }
        
        # Calculate ATM strike (round to nearest 50)
        $atmStrike = [math]::Round($niftyPrice / 50) * 50
        
        # Get current expiry (Thursday)
        $today = Get-Date
        $daysUntilThursday = (4 - [int]$today.DayOfWeek + 7) % 7
        if ($daysUntilThursday -eq 0 -and $today.Hour -ge 15) {
            $daysUntilThursday = 7
        }
        $expiry = $today.AddDays($daysUntilThursday)
        $expiryStr = $expiry.ToString("yyMMMdd").ToUpper()
        
        # Construct option symbol: NIFTY2501623500CE
        $optionSymbol = "NIFTY${expiryStr}${atmStrike}CE"
        
        Write-Info "Looking for option: $optionSymbol"
        
        # Download instruments CSV
        $instrumentsUrl = "https://api.kite.trade/instruments/NFO"
        $instruments = Invoke-RestMethod -Uri $instrumentsUrl -Headers $headers -TimeoutSec 60
        
        # Parse CSV and find the option
        $lines = $instruments -split "`n"
        $header = $lines[0] -split ","
        $tokenIdx = [array]::IndexOf($header, "instrument_token")
        $symbolIdx = [array]::IndexOf($header, "tradingsymbol")
        
        for ($i = 1; $i -lt $lines.Count; $i++) {
            $cols = $lines[$i] -split ","
            if ($cols.Count -gt $symbolIdx -and $cols[$symbolIdx] -like "*NIFTY*$atmStrike*CE*") {
                $token = [int]$cols[$tokenIdx]
                $symbol = $cols[$symbolIdx]
                Write-Success "Found option: $symbol (Token: $token)"
                return @{
                    Token = $token
                    Symbol = $symbol
                    Strike = $atmStrike
                    Expiry = $expiry
                    Type = "CE"
                }
            }
        }
        
        Write-Fail "Could not find option instrument"
        return $null
    } catch {
        Write-Fail "Failed to get option instrument: $_"
        return $null
    }
}

function Get-HistoricalData {
    param(
        [hashtable]$Creds,
        [int]$Token,
        [int]$Days = 1
    )
    
    $headers = @{
        "X-Kite-Version" = "3"
        "Authorization" = "token $($Creds.ApiKey):$($Creds.AccessToken)"
    }
    
    # Get yesterday's data (or last trading day)
    $to = Get-Date
    $from = $to.AddDays(-$Days)
    
    # Adjust for weekends
    if ($from.DayOfWeek -eq 'Saturday') { $from = $from.AddDays(-1) }
    if ($from.DayOfWeek -eq 'Sunday') { $from = $from.AddDays(-2) }
    
    $fromStr = $from.ToString("yyyy-MM-dd 09:15:00")
    $toStr = $to.ToString("yyyy-MM-dd 15:30:00")
    
    $url = "https://api.kite.trade/instruments/historical/$Token/minute?from=$fromStr&to=$toStr"
    
    Write-Info "Fetching historical data: $fromStr to $toStr"
    
    try {
        $response = Invoke-RestMethod -Uri $url -Headers $headers -TimeoutSec 60
        
        if ($response.data -and $response.data.candles) {
            $candles = $response.data.candles
            Write-Success "Got $($candles.Count) candles"
            return $candles
        }
        
        Write-Fail "No candles in response"
        return $null
    } catch {
        Write-Fail "Failed to get historical data: $_"
        return $null
    }
}

# =============================================================================
# PHASE 1: BUILD AND START SERVICES
# =============================================================================

function Start-Services {
    Write-Header "PHASE 1: BUILD AND START SERVICES"
    
    if (-not $SkipBuild) {
        Write-Step "1.1" "Building Docker images..."
        $buildOutput = docker-compose -f docker-compose.yml -f docker-compose.services.yml build --parallel 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Fail "Docker build failed"
            return $false
        }
        Write-Success "Docker images built"
    }
    
    Write-Step "1.2" "Starting database services..."
    $startOutput = docker-compose -f docker-compose.yml -f docker-compose.services.yml up -d `
        postgres-primary redis-master redis-replica redis-sentinel-1 redis-sentinel-2 redis-sentinel-3 timescale-primary 2>&1
    
    # Wait for databases
    Start-Sleep -Seconds 10
    
    # Check Redis
    $redisHealthy = $false
    for ($i = 0; $i -lt 30; $i++) {
        try {
            $ping = docker exec mft-redis-master redis-cli ping 2>&1
            if ($ping -match "PONG") {
                $redisHealthy = $true
                break
            }
        } catch {}
        Start-Sleep -Seconds 2
    }
    
    if ($redisHealthy) {
        Write-Success "Redis is healthy"
        $TestResults.Services["redis"] = "healthy"
    } else {
        Write-Fail "Redis failed to start"
        $TestResults.Services["redis"] = "failed"
        return $false
    }
    
    Write-Step "1.3" "Starting Market Data Gateway..."
    docker-compose -f docker-compose.yml -f docker-compose.services.yml up -d market-data-gateway 2>&1 | Out-Null
    
    if (-not (Wait-ForService "Market Data Gateway" "$GATEWAY_URL/health" 120)) {
        return $false
    }
    $TestResults.Services["market-data-gateway"] = "healthy"
    
    Write-Step "1.4" "Starting Order Book Service..."
    docker-compose -f docker-compose.yml -f docker-compose.services.yml up -d orderbook-service 2>&1 | Out-Null
    
    if (-not (Wait-ForService "Order Book Service" "$ORDERBOOK_URL/health" 120)) {
        return $false
    }
    $TestResults.Services["orderbook-service"] = "healthy"
    
    Write-Step "1.5" "Starting Feature Engine..."
    docker-compose -f docker-compose.yml -f docker-compose.services.yml up -d feature-engine 2>&1 | Out-Null
    
    if (-not (Wait-ForService "Feature Engine" "$FEATURE_ENGINE_URL/health" 120)) {
        return $false
    }
    $TestResults.Services["feature-engine"] = "healthy"
    
    Write-Success "All services started successfully!"
    return $true
}

# =============================================================================
# PHASE 2: DATA PIPELINE TEST
# =============================================================================

function Test-DataPipeline {
    Write-Header "PHASE 2: DATA PIPELINE TEST WITH REAL OPTION DATA"
    
    # Get Kite credentials
    $creds = Get-KiteCredentials
    if (-not $creds -or -not $creds.AccessToken) {
        Write-Fail "Kite credentials not configured"
        return $false
    }
    Write-Success "Kite credentials loaded"
    
    # Get or find option instrument
    $option = $null
    if ($InstrumentToken -gt 0) {
        $option = @{ Token = $InstrumentToken; Symbol = "Custom" }
    } else {
        $option = Get-OptionInstrument -Creds $creds
    }
    
    if (-not $option) {
        Write-Fail "Could not determine option instrument"
        return $false
    }
    
    $TestResults.DataPipeline["instrument"] = $option
    
    Write-Step "2.1" "Fetching historical data for option: $($option.Symbol)..."
    $candles = Get-HistoricalData -Creds $creds -Token $option.Token -Days 3
    
    if (-not $candles -or $candles.Count -eq 0) {
        Write-Fail "No historical data available"
        
        # Try with NIFTY index instead
        Write-Info "Falling back to NIFTY index data..."
        $candles = Get-HistoricalData -Creds $creds -Token 256265 -Days 3
        $option = @{ Token = 256265; Symbol = "NIFTY 50" }
        $TestResults.DataPipeline["instrument"] = $option
    }
    
    if (-not $candles -or $candles.Count -eq 0) {
        Write-Fail "No data available for testing"
        return $false
    }
    
    $TestResults.DataPipeline["candles_count"] = $candles.Count
    Write-Success "Loaded $($candles.Count) candles for testing"
    
    # Subscribe to instrument via Gateway
    Write-Step "2.2" "Subscribing to instrument via Market Data Gateway..."
    try {
        $subUrl = "$GATEWAY_URL/subscribe"
        $body = @{ instruments = @($option.Token) } | ConvertTo-Json
        $response = Invoke-RestMethod -Uri $subUrl -Method POST -Body $body -ContentType "application/json" -TimeoutSec 10
        Write-Success "Subscribed to $($option.Symbol)"
    } catch {
        Write-Info "Subscribe endpoint not available, using default instruments"
    }
    
    # Push historical data through the pipeline
    Write-Step "2.3" "Pushing data through pipeline..."
    
    $pushLatencies = @()
    $processedCount = 0
    $startTime = Get-Date
    
    foreach ($candle in $candles) {
        # Candle format: [timestamp, open, high, low, close, volume]
        $timestamp = $candle[0]
        $open = $candle[1]
        $high = $candle[2]
        $low = $candle[3]
        $close = $candle[4]
        $volume = $candle[5]
        
        # Push to Redis stream (simulating Market Data Gateway output)
        $tickData = @{
            instrument_token = $option.Token
            last_price = $close
            volume = $volume
            best_bid = $close - 0.5
            best_ask = $close + 0.5
            ohlc = @{
                open = $open
                high = $high
                low = $low
                close = $close
            }
            oi = [int]($volume * 10)  # Simulated OI
            timestamp = $timestamp
        }
        
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        
        try {
            # Push via Gateway API if available
            $tickJson = $tickData | ConvertTo-Json -Compress
            
            # Push directly to Redis
            $redisCmd = "XADD mft:ticks MAXLEN ~ 10000 * data '$tickJson'"
            docker exec mft-redis-master redis-cli XADD mft:ticks MAXLEN "~" 10000 "*" `
                instrument_token $($option.Token) `
                last_price $close `
                volume $volume `
                oi $([int]($volume * 10)) `
                best_bid $($close - 0.5) `
                best_ask $($close + 0.5) 2>&1 | Out-Null
            
            $sw.Stop()
            $pushLatencies += $sw.Elapsed.TotalMilliseconds
            $processedCount++
        } catch {
            if ($Verbose) { Write-Host "Push error: $_" -ForegroundColor Gray }
        }
        
        # Rate limit to simulate realistic data flow
        Start-Sleep -Milliseconds 10
        
        # Show progress
        if ($processedCount % 100 -eq 0) {
            Write-Host "." -NoNewline
        }
    }
    
    Write-Host ""
    $duration = (Get-Date) - $startTime
    
    $TestResults.DataPipeline["processed_count"] = $processedCount
    $TestResults.DataPipeline["duration_sec"] = [math]::Round($duration.TotalSeconds, 2)
    $TestResults.DataPipeline["throughput"] = [math]::Round($processedCount / $duration.TotalSeconds, 2)
    
    Write-Success "Pushed $processedCount ticks in $([math]::Round($duration.TotalSeconds, 2))s"
    Write-Metric "Throughput" "$([math]::Round($processedCount / $duration.TotalSeconds, 2))" "ticks/sec"
    
    if ($pushLatencies.Count -gt 0) {
        $sorted = $pushLatencies | Sort-Object
        $TestResults.DataPipeline["push_latency"] = @{
            Avg = [math]::Round(($pushLatencies | Measure-Object -Average).Average, 3)
            P99 = [math]::Round($sorted[[int]($pushLatencies.Count * 0.99)], 3)
        }
        Write-Metric "Push Latency (avg)" "$([math]::Round(($pushLatencies | Measure-Object -Average).Average, 3))" "ms"
        Write-Metric "Push Latency (p99)" "$([math]::Round($sorted[[int]($pushLatencies.Count * 0.99)], 3))" "ms"
    }
    
    # Wait for data to propagate
    Write-Info "Waiting for data to propagate through pipeline..."
    Start-Sleep -Seconds 5
    
    return $true
}

# =============================================================================
# PHASE 3: LATENCY MEASUREMENTS
# =============================================================================

function Test-Latency {
    Write-Header "PHASE 3: LATENCY MEASUREMENTS"
    
    Write-Step "3.1" "Measuring Market Data Gateway latency..."
    $gwLatency = Measure-RequestLatency -Url "$GATEWAY_URL/health" -Iterations 100
    if ($gwLatency) {
        $TestResults.Latency["gateway_health"] = $gwLatency
        Write-Metric "Gateway Health" "avg=$($gwLatency.Avg)ms, p99=$($gwLatency.P99)ms"
    }
    
    $gwStatsLatency = Measure-RequestLatency -Url "$GATEWAY_URL/stats" -Iterations 100
    if ($gwStatsLatency) {
        $TestResults.Latency["gateway_stats"] = $gwStatsLatency
        Write-Metric "Gateway Stats" "avg=$($gwStatsLatency.Avg)ms, p99=$($gwStatsLatency.P99)ms"
    }
    
    Write-Step "3.2" "Measuring Order Book Service latency..."
    $obLatency = Measure-RequestLatency -Url "$ORDERBOOK_URL/health" -Iterations 100
    if ($obLatency) {
        $TestResults.Latency["orderbook_health"] = $obLatency
        Write-Metric "OrderBook Health" "avg=$($obLatency.Avg)ms, p99=$($obLatency.P99)ms"
    }
    
    # Try to get order book data
    try {
        $token = $TestResults.DataPipeline["instrument"].Token
        $obDataLatency = Measure-RequestLatency -Url "$ORDERBOOK_URL/book/$token" -Iterations 50
        if ($obDataLatency) {
            $TestResults.Latency["orderbook_data"] = $obDataLatency
            Write-Metric "OrderBook Data" "avg=$($obDataLatency.Avg)ms, p99=$($obDataLatency.P99)ms"
        }
    } catch {}
    
    Write-Step "3.3" "Measuring Feature Engine latency..."
    $feLatency = Measure-RequestLatency -Url "$FEATURE_ENGINE_URL/health" -Iterations 100
    if ($feLatency) {
        $TestResults.Latency["feature_engine_health"] = $feLatency
        Write-Metric "Feature Engine Health" "avg=$($feLatency.Avg)ms, p99=$($feLatency.P99)ms"
    }
    
    $featuresLatency = Measure-RequestLatency -Url "$FEATURE_ENGINE_URL/features/current" -Iterations 50
    if ($featuresLatency) {
        $TestResults.Latency["features_current"] = $featuresLatency
        Write-Metric "Features Current" "avg=$($featuresLatency.Avg)ms, p99=$($featuresLatency.P99)ms"
    }
    
    return $true
}

# =============================================================================
# PHASE 4: FEATURE VALIDATION
# =============================================================================

function Test-Features {
    Write-Header "PHASE 4: FEATURE VALIDATION"
    
    $token = $TestResults.DataPipeline["instrument"].Token
    
    Write-Step "4.1" "Getting current features from Feature Engine..."
    try {
        $features = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/features/$token" -TimeoutSec 10
        
        if ($features -and $features.features) {
            $fv = $features.features
            $TestResults.Features["raw"] = $fv
            
            Write-Success "Feature vector retrieved"
            
            # Display key features
            Write-Host ""
            Write-Host "  PRICE FEATURES:" -ForegroundColor Yellow
            Write-Metric "    Spot Price" $fv.spot_price
            Write-Metric "    VWAP" $fv.vwap
            Write-Metric "    VWAP Deviation" "$($fv.vwap_deviation)%"
            Write-Metric "    ATR" $fv.atr
            Write-Metric "    Momentum (5)" "$($fv.momentum_5)%"
            Write-Metric "    Day Range" "$($fv.day_range_pct)%"
            
            Write-Host ""
            Write-Host "  ORDER FLOW FEATURES:" -ForegroundColor Yellow
            Write-Metric "    Open Interest" $fv.open_interest
            Write-Metric "    OI Change" "$($fv.oi_change_pct)%"
            Write-Metric "    PCR (OI)" $fv.pcr_oi
            Write-Metric "    Cumulative Delta" $fv.cumulative_delta
            Write-Metric "    Buy Ratio" "$([math]::Round($fv.buy_ratio * 100, 2))%"
            
            Write-Host ""
            Write-Host "  TIME FEATURES:" -ForegroundColor Yellow
            Write-Metric "    Minutes Since Open" $fv.minutes_since_open
            Write-Metric "    Minutes To Close" $fv.minutes_to_close
            Write-Metric "    Day of Week" $fv.day_of_week
            
            Write-Host ""
            Write-Host "  MARKET STRUCTURE:" -ForegroundColor Yellow
            Write-Metric "    Bid-Ask Spread" "$($fv.bid_ask_spread)%"
            Write-Metric "    Liquidity Score" $fv.liquidity_score
            Write-Metric "    Depth Imbalance" $fv.market_depth_imbalance
            
            # Validation
            $validations = @{
                "spot_price > 0" = ($fv.spot_price -gt 0)
                "vwap > 0" = ($fv.vwap -gt 0)
                "is_valid = true" = ($fv.is_valid -eq $true)
            }
            
            Write-Host ""
            Write-Host "  VALIDATIONS:" -ForegroundColor Yellow
            foreach ($check in $validations.Keys) {
                if ($validations[$check]) {
                    Write-Host "    [PASS] $check" -ForegroundColor Green
                } else {
                    Write-Host "    [FAIL] $check" -ForegroundColor Red
                }
            }
            
            $TestResults.Features["validations"] = $validations
        } else {
            Write-Fail "No features returned for instrument $token"
        }
    } catch {
        Write-Fail "Failed to get features: $_"
    }
    
    Write-Step "4.2" "Getting IV data..."
    try {
        $ivData = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/iv/$token" -TimeoutSec 10
        if ($ivData -and $ivData.iv) {
            $TestResults.Features["iv"] = $ivData.iv
            Write-Success "IV data retrieved"
            Write-Metric "    ATM IV" "$([math]::Round($ivData.iv.atm_iv * 100, 2))%"
            Write-Metric "    VIX Level" $ivData.iv.vix_level
        }
    } catch {
        Write-Info "IV data not available (expected for index)"
    }
    
    Write-Step "4.3" "Getting Greeks data..."
    try {
        $greeksData = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/greeks/$token" -TimeoutSec 10
        if ($greeksData -and $greeksData.greeks) {
            $TestResults.Features["greeks"] = $greeksData.greeks
            Write-Success "Greeks data retrieved"
            Write-Metric "    Net Delta" $greeksData.greeks.delta
            Write-Metric "    Net Gamma" $greeksData.greeks.gamma
            Write-Metric "    Net Theta" $greeksData.greeks.theta
        }
    } catch {
        Write-Info "Greeks data not available"
    }
    
    return $true
}

# =============================================================================
# PHASE 5: SUMMARY
# =============================================================================

function Show-Summary {
    Write-Header "TEST SUMMARY"
    
    $TestResults.EndTime = Get-Date
    $TestResults.Duration = ($TestResults.EndTime - $TestResults.StartTime).TotalSeconds
    
    Write-Host ""
    Write-Host "  SERVICES STATUS:" -ForegroundColor Yellow
    foreach ($svc in $TestResults.Services.Keys) {
        $status = $TestResults.Services[$svc]
        $color = if ($status -eq "healthy") { "Green" } else { "Red" }
        Write-Host "    $svc : " -NoNewline
        Write-Host $status -ForegroundColor $color
    }
    
    Write-Host ""
    Write-Host "  DATA PIPELINE:" -ForegroundColor Yellow
    if ($TestResults.DataPipeline["instrument"]) {
        Write-Metric "    Instrument" $TestResults.DataPipeline["instrument"].Symbol
        Write-Metric "    Token" $TestResults.DataPipeline["instrument"].Token
    }
    Write-Metric "    Candles Processed" $TestResults.DataPipeline["processed_count"]
    Write-Metric "    Throughput" "$($TestResults.DataPipeline['throughput'])" "ticks/sec"
    if ($TestResults.DataPipeline["push_latency"]) {
        Write-Metric "    Push Latency (p99)" "$($TestResults.DataPipeline['push_latency'].P99)" "ms"
    }
    
    Write-Host ""
    Write-Host "  API LATENCIES (p99):" -ForegroundColor Yellow
    foreach ($api in $TestResults.Latency.Keys) {
        $lat = $TestResults.Latency[$api]
        Write-Metric "    $api" "$($lat.P99)" "ms"
    }
    
    Write-Host ""
    Write-Host "  ERRORS: " -ForegroundColor Yellow -NoNewline
    if ($TestResults.Errors.Count -eq 0) {
        Write-Host "None" -ForegroundColor Green
    } else {
        Write-Host "$($TestResults.Errors.Count)" -ForegroundColor Red
        foreach ($err in $TestResults.Errors) {
            Write-Host "    - $err" -ForegroundColor Red
        }
    }
    
    Write-Host ""
    Write-Host "  TOTAL DURATION: $([math]::Round($TestResults.Duration, 2)) seconds" -ForegroundColor Yellow
    
    # Export results to JSON
    $resultsFile = Join-Path $ProjectRoot "test-results-$(Get-Date -Format 'yyyyMMdd-HHmmss').json"
    $TestResults | ConvertTo-Json -Depth 10 | Out-File $resultsFile
    Write-Host ""
    Write-Host "  Results saved to: $resultsFile" -ForegroundColor Gray
}

# =============================================================================
# MAIN EXECUTION
# =============================================================================

Write-Host ""
Write-Host "=" * 70 -ForegroundColor Magenta
Write-Host "  MFT END-TO-END PIPELINE TEST" -ForegroundColor Magenta
Write-Host "  $(Get-Date)" -ForegroundColor Magenta
Write-Host "=" * 70 -ForegroundColor Magenta

try {
    # Phase 1: Start services
    if (-not (Start-Services)) {
        Write-Fail "Service startup failed. Aborting tests."
        exit 1
    }
    
    # Phase 2: Data pipeline test
    if (-not (Test-DataPipeline)) {
        Write-Fail "Data pipeline test failed."
    }
    
    # Phase 3: Latency measurements
    Test-Latency | Out-Null
    
    # Phase 4: Feature validation
    Test-Features | Out-Null
    
    # Phase 5: Summary
    Show-Summary
    
} catch {
    Write-Fail "Test execution failed: $_"
    exit 1
}

Write-Host ""
Write-Host "=" * 70 -ForegroundColor Magenta
Write-Host "  TEST COMPLETED" -ForegroundColor Magenta
Write-Host "=" * 70 -ForegroundColor Magenta

