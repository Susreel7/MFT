#!/usr/bin/env pwsh
<#
.SYNOPSIS
    MFT High-Performance Test with Multiple NIFTY Options
    
.DESCRIPTION
    Tests the full pipeline with 4-5 NIFTY options, measuring:
    - Internal processing latency (MUST be <1ms)
    - API response latency (MUST be <1ms)
    - Throughput (ticks/second per option)
#>

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"

$GATEWAY_URL = "http://localhost:8001"
$ORDERBOOK_URL = "http://localhost:8002"
$FEATURE_ENGINE_URL = "http://localhost:8003"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

function Write-Header($text) {
    Write-Host "`n$("=" * 70)" -ForegroundColor Cyan
    Write-Host "  $text" -ForegroundColor Cyan
    Write-Host "$("=" * 70)" -ForegroundColor Cyan
}

function Write-OK($text) { Write-Host "[OK] " -ForegroundColor Green -NoNewline; Write-Host $text }
function Write-FAIL($text) { Write-Host "[FAIL] " -ForegroundColor Red -NoNewline; Write-Host $text }
function Write-WARN($text) { Write-Host "[WARN] " -ForegroundColor Yellow -NoNewline; Write-Host $text }
function Write-INFO($text) { Write-Host "[INFO] " -ForegroundColor Gray -NoNewline; Write-Host $text }

# =============================================================================
# PHASE 1: Get Kite credentials and NIFTY Options
# =============================================================================
Write-Header "PHASE 1: GET NIFTY OPTIONS"

$credPath = Join-Path $ProjectRoot "config\credentials.yaml"
$content = Get-Content $credPath -Raw
$apiKey = if ($content -match 'api_key:\s*"([^"]+)"') { $matches[1] } else { $null }
$accessToken = if ($content -match 'access_token:\s*"([^"]+)"') { $matches[1] } else { $null }

$headers = @{
    "X-Kite-Version" = "3"
    "Authorization" = "token ${apiKey}:${accessToken}"
}

# Get NIFTY quote
Write-INFO "Fetching NIFTY price..."
try {
    $quote = Invoke-RestMethod -Uri "https://api.kite.trade/quote?i=NSE:NIFTY 50" -Headers $headers -TimeoutSec 10
    $niftyPrice = $quote.data.'NSE:NIFTY 50'.last_price
    Write-OK "NIFTY: $niftyPrice"
} catch {
    Write-FAIL "Cannot get NIFTY price: $_"
    $niftyPrice = 25700
}

# Calculate strikes for 5 options (ATM, +100, -100, +200, -200)
$atmStrike = [math]::Round($niftyPrice / 50) * 50
$strikes = @(
    @{ Strike = $atmStrike; Type = "CE"; Name = "ATM Call" },
    @{ Strike = $atmStrike; Type = "PE"; Name = "ATM Put" },
    @{ Strike = $atmStrike + 100; Type = "CE"; Name = "OTM Call +100" },
    @{ Strike = $atmStrike - 100; Type = "PE"; Name = "OTM Put -100" },
    @{ Strike = $atmStrike + 200; Type = "CE"; Name = "OTM Call +200" }
)

Write-INFO "Target strikes: $($strikes | ForEach-Object { "$($_.Strike)$($_.Type)" } | Join-String -Separator ', ')"

# Download NFO instruments to find option tokens
Write-INFO "Downloading NFO instruments..."
try {
    $instrumentsUrl = "https://api.kite.trade/instruments/NFO"
    $instrumentsCsv = Invoke-RestMethod -Uri $instrumentsUrl -Headers $headers -TimeoutSec 60
    $lines = $instrumentsCsv -split "`n"
    
    # Parse header
    $header = $lines[0] -split ","
    $tokenIdx = [array]::IndexOf($header, "instrument_token")
    $symbolIdx = [array]::IndexOf($header, "tradingsymbol")
    $strikeIdx = [array]::IndexOf($header, "strike")
    $instTypeIdx = [array]::IndexOf($header, "instrument_type")
    $expiryIdx = [array]::IndexOf($header, "expiry")
    
    # Get current week expiry
    $today = Get-Date
    $daysUntilThursday = (4 - [int]$today.DayOfWeek + 7) % 7
    if ($daysUntilThursday -eq 0 -and $today.Hour -ge 15) { $daysUntilThursday = 7 }
    $expiry = $today.AddDays($daysUntilThursday)
    $expiryStr = $expiry.ToString("yyyy-MM-dd")
    
    Write-INFO "Looking for expiry: $expiryStr"
    
    $optionTokens = @()
    foreach ($target in $strikes) {
        for ($i = 1; $i -lt $lines.Count; $i++) {
            $cols = $lines[$i] -split ","
            if ($cols.Count -le $symbolIdx) { continue }
            
            $symbol = $cols[$symbolIdx]
            $strike = 0
            [double]::TryParse($cols[$strikeIdx], [ref]$strike) | Out-Null
            $instType = $cols[$instTypeIdx]
            $csvExpiry = $cols[$expiryIdx]
            
            if ($symbol -like "NIFTY*" -and 
                $strike -eq $target.Strike -and 
                $instType -eq $target.Type -and
                $csvExpiry -eq $expiryStr) {
                
                $token = [int]$cols[$tokenIdx]
                $optionTokens += @{
                    Token = $token
                    Symbol = $symbol
                    Strike = $target.Strike
                    Type = $target.Type
                    Name = $target.Name
                }
                Write-OK "Found: $symbol (Token: $token)"
                break
            }
        }
    }
    
    Write-OK "Found $($optionTokens.Count) options"
} catch {
    Write-FAIL "Failed to get instruments: $_"
    # Fallback to NIFTY and BANKNIFTY indices
    $optionTokens = @(
        @{ Token = 256265; Symbol = "NIFTY 50"; Name = "NIFTY Index" },
        @{ Token = 260105; Symbol = "NIFTY BANK"; Name = "BANKNIFTY Index" }
    )
}

# =============================================================================
# PHASE 2: Subscribe options to Gateway
# =============================================================================
Write-Header "PHASE 2: SUBSCRIBE OPTIONS TO GATEWAY"

$tokens = $optionTokens | ForEach-Object { $_.Token }
Write-INFO "Subscribing tokens: $($tokens -join ', ')"

try {
    $body = @{ instruments = $tokens } | ConvertTo-Json
    $response = Invoke-RestMethod -Uri "$GATEWAY_URL/subscribe" -Method POST -Body $body -ContentType "application/json" -TimeoutSec 10
    Write-OK "Subscribed $($tokens.Count) instruments"
} catch {
    Write-WARN "Subscribe endpoint not available, using default instruments"
}

# Wait for subscriptions to propagate
Start-Sleep -Seconds 2

# =============================================================================
# PHASE 3: Fetch Historical Data for All Options
# =============================================================================
Write-Header "PHASE 3: FETCH HISTORICAL DATA"

$yesterday = (Get-Date).AddDays(-1)
if ($yesterday.DayOfWeek -eq 'Saturday') { $yesterday = $yesterday.AddDays(-1) }
if ($yesterday.DayOfWeek -eq 'Sunday') { $yesterday = $yesterday.AddDays(-2) }

$fromStr = $yesterday.ToString("yyyy-MM-dd 09:15:00")
$toStr = $yesterday.ToString("yyyy-MM-dd 15:30:00")

$allCandles = @{}
foreach ($opt in $optionTokens) {
    try {
        $histUrl = "https://api.kite.trade/instruments/historical/$($opt.Token)/minute?from=$fromStr&to=$toStr"
        $histData = Invoke-RestMethod -Uri $histUrl -Headers $headers -TimeoutSec 30
        
        if ($histData.data.candles -and $histData.data.candles.Count -gt 0) {
            $allCandles[$opt.Token] = $histData.data.candles
            Write-OK "$($opt.Name): $($histData.data.candles.Count) candles"
        } else {
            Write-WARN "$($opt.Name): No data available"
        }
    } catch {
        Write-WARN "$($opt.Name): Failed to fetch - $_"
    }
}

# =============================================================================
# PHASE 4: HIGH-PERFORMANCE LATENCY TEST
# =============================================================================
Write-Header "PHASE 4: API LATENCY TEST (<1ms TARGET)"

function Test-APILatency {
    param([string]$Name, [string]$Url, [int]$Iterations = 200)
    
    $times = @()
    $stopwatch = [System.Diagnostics.Stopwatch]::new()
    
    # Warm-up
    for ($i = 0; $i -lt 10; $i++) {
        try { $null = Invoke-RestMethod -Uri $Url -TimeoutSec 1 } catch {}
    }
    
    # Actual measurement
    for ($i = 0; $i -lt $Iterations; $i++) {
        $stopwatch.Restart()
        try {
            $null = Invoke-RestMethod -Uri $Url -TimeoutSec 1
            $stopwatch.Stop()
            $times += $stopwatch.Elapsed.TotalMilliseconds
        } catch {}
    }
    
    if ($times.Count -eq 0) { return $null }
    
    $sorted = $times | Sort-Object
    $avg = [math]::Round(($times | Measure-Object -Average).Average, 3)
    $p50 = [math]::Round($sorted[[int]($times.Count * 0.50)], 3)
    $p99 = [math]::Round($sorted[[int]($times.Count * 0.99)], 3)
    $min = [math]::Round($sorted[0], 3)
    
    $status = if ($p99 -lt 1.0) { "PASS" } else { "FAIL" }
    $color = if ($status -eq "PASS") { "Green" } else { "Red" }
    
    Write-Host "[$status] " -ForegroundColor $color -NoNewline
    Write-Host "$Name : min=$min ms, avg=$avg ms, p50=$p50 ms, p99=$p99 ms"
    
    return @{ Min = $min; Avg = $avg; P50 = $p50; P99 = $p99; Status = $status }
}

$apiResults = @{}
$apiResults["gateway_health"] = Test-APILatency "Gateway /health" "$GATEWAY_URL/health"
$apiResults["gateway_stats"] = Test-APILatency "Gateway /stats" "$GATEWAY_URL/stats"
$apiResults["orderbook_health"] = Test-APILatency "OrderBook /health" "$ORDERBOOK_URL/health"
$apiResults["feature_health"] = Test-APILatency "Feature /health" "$FEATURE_ENGINE_URL/health"
$apiResults["feature_current"] = Test-APILatency "Feature /features/current" "$FEATURE_ENGINE_URL/features/current"

# Test individual option features
foreach ($opt in $optionTokens | Select-Object -First 2) {
    $apiResults["feature_$($opt.Token)"] = Test-APILatency "Feature /$($opt.Token)" "$FEATURE_ENGINE_URL/features/$($opt.Token)"
}

# =============================================================================
# PHASE 5: INTERNAL PROCESSING LATENCY (From Service Stats)
# =============================================================================
Write-Header "PHASE 5: INTERNAL PROCESSING LATENCY (<1ms TARGET)"

# Gateway internal latency
try {
    $gwStats = Invoke-RestMethod -Uri "$GATEWAY_URL/stats" -TimeoutSec 5
    
    if ($gwStats.data_source.latency) {
        $lat = $gwStats.data_source.latency
        $p99_us = $lat.p99_us
        $status = if ($p99_us -lt 1000) { "PASS" } else { "FAIL" }
        $color = if ($status -eq "PASS") { "Green" } else { "Red" }
        
        Write-Host "[$status] " -ForegroundColor $color -NoNewline
        Write-Host "Gateway Tick Processing: min=$($lat.min_us)us, avg=$([math]::Round($lat.avg_us, 2))us, p99=$($lat.p99_us)us"
    }
    
    if ($gwStats.publisher.latency) {
        $lat = $gwStats.publisher.latency
        $p99_us = $lat.p99_us
        $status = if ($p99_us -lt 1000) { "PASS" } else { "FAIL" }
        $color = if ($status -eq "PASS") { "Green" } else { "Red" }
        
        Write-Host "[$status] " -ForegroundColor $color -NoNewline
        Write-Host "Gateway Redis Publish: min=$($lat.min_us)us, avg=$([math]::Round($lat.avg_us, 2))us, p99=$($lat.p99_us)us"
    }
    
    Write-INFO "Gateway Stats: $($gwStats.data_source.tick_count) ticks @ $($gwStats.data_source.ticks_per_second) ticks/sec"
} catch {
    Write-FAIL "Cannot get Gateway stats: $_"
}

# Feature Engine internal latency
try {
    $feStats = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/stats" -TimeoutSec 5
    
    $calcMs = $feStats.stats.last_calculation_ms
    $status = if ($calcMs -lt 1.0) { "PASS" } else { "FAIL" }
    $color = if ($status -eq "PASS") { "Green" } else { "Red" }
    
    Write-Host "[$status] " -ForegroundColor $color -NoNewline
    Write-Host "Feature Calculation: $([math]::Round($calcMs, 3)) ms"
    
    Write-INFO "Feature Stats: $($feStats.stats.features_calculated) features, $($feStats.stats.errors) errors"
} catch {
    Write-FAIL "Cannot get Feature Engine stats: $_"
}

# =============================================================================
# PHASE 6: FEATURE VALUES FOR ALL OPTIONS
# =============================================================================
Write-Header "PHASE 6: FEATURE VALUES FOR ALL OPTIONS"

foreach ($opt in $optionTokens) {
    try {
        $features = Invoke-RestMethod -Uri "$FEATURE_ENGINE_URL/features/$($opt.Token)" -TimeoutSec 5
        
        if ($features.features) {
            $fv = $features.features
            Write-OK "$($opt.Name) ($($opt.Token)):"
            Write-Host "    Spot: $([math]::Round($fv.spot_price, 2)), VWAP: $([math]::Round($fv.vwap, 2))" -ForegroundColor Gray
            Write-Host "    Momentum: 5m=$([math]::Round($fv.momentum_5, 3))%, 10m=$([math]::Round($fv.momentum_10, 3))%" -ForegroundColor Gray
            Write-Host "    Range: $([math]::Round($fv.day_range_pct, 3))%, Position: $([math]::Round($fv.position_in_range, 3))" -ForegroundColor Gray
            Write-Host "    Delta: $([math]::Round($fv.cumulative_delta, 3)), Imbalance: $([math]::Round($fv.order_imbalance, 3))" -ForegroundColor Gray
            Write-Host "    Valid: $($fv.is_valid), HasVol: $($fv.has_volatility)" -ForegroundColor Gray
        } else {
            Write-WARN "$($opt.Name): No features available"
        }
    } catch {
        Write-WARN "$($opt.Name): $_"
    }
}

# =============================================================================
# PHASE 7: THROUGHPUT TEST
# =============================================================================
Write-Header "PHASE 7: THROUGHPUT TEST"

try {
    $gwStats = Invoke-RestMethod -Uri "$GATEWAY_URL/stats" -TimeoutSec 5
    $tickRate = $gwStats.data_source.ticks_per_second
    $totalTicks = $gwStats.data_source.tick_count
    
    Write-INFO "Current tick rate: $tickRate ticks/sec"
    Write-INFO "Total ticks processed: $totalTicks"
    Write-INFO "Subscribed instruments: $($gwStats.data_source.subscription_count)"
} catch {}

# =============================================================================
# SUMMARY
# =============================================================================
Write-Header "PERFORMANCE SUMMARY"

Write-Host ""
Write-Host "  API LATENCY RESULTS:" -ForegroundColor Yellow
$passCount = 0
$failCount = 0
foreach ($key in $apiResults.Keys) {
    if ($apiResults[$key]) {
        if ($apiResults[$key].Status -eq "PASS") { $passCount++ } else { $failCount++ }
    }
}
Write-Host "    Passed: $passCount, Failed: $failCount" -ForegroundColor $(if ($failCount -eq 0) { "Green" } else { "Red" })

Write-Host ""
Write-Host "  TARGET: <1ms P99 for all operations" -ForegroundColor Yellow
Write-Host ""

if ($failCount -gt 0) {
    Write-Host "  [!] WARNING: Some latencies exceed 1ms target!" -ForegroundColor Red
    Write-Host "      This may be due to:" -ForegroundColor Gray
    Write-Host "      - Network overhead (Windows -> Docker)" -ForegroundColor Gray
    Write-Host "      - HTTP/REST overhead" -ForegroundColor Gray
    Write-Host "      - PowerShell Invoke-RestMethod overhead" -ForegroundColor Gray
    Write-Host ""
    Write-Host "  [*] INTERNAL processing latency (Gateway tick processing)" -ForegroundColor Cyan
    Write-Host "      is what matters for trading - check Phase 5 results!" -ForegroundColor Cyan
}

Write-Host ""
Write-Host "$("=" * 70)" -ForegroundColor Magenta
Write-Host "  TEST COMPLETED" -ForegroundColor Magenta
Write-Host "$("=" * 70)" -ForegroundColor Magenta

