# =============================================================================
# MFT Trading System - Paper Trading Startup Script
# =============================================================================
# This script starts the complete MFT paper trading system for NIFTY options.
#
# What it does:
# 1. Validates Kite API credentials
# 2. Starts all Docker services (databases, Redis, trading services)
# 3. Waits for services to become healthy
# 4. Initializes paper trading with NIFTY option chain
# 5. Opens the dashboard in browser
#
# Usage:
#   .\scripts\start-mft-paper-trading.ps1
#   .\scripts\start-mft-paper-trading.ps1 -SkipCredentialCheck
#   .\scripts\start-mft-paper-trading.ps1 -ServicesOnly
# =============================================================================

param(
    [switch]$SkipCredentialCheck,
    [switch]$ServicesOnly,
    [switch]$NoUI,
    [int]$Strikes = 5,
    [string]$Expiry = "weekly"
)

$ErrorActionPreference = "Stop"
$Script:ProjectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

# =============================================================================
# Helper Functions
# =============================================================================

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $timestamp = Get-Date -Format "HH:mm:ss"
    $color = switch ($Level) {
        "INFO"    { "White" }
        "SUCCESS" { "Green" }
        "WARNING" { "Yellow" }
        "ERROR"   { "Red" }
        default   { "White" }
    }
    Write-Host "[$timestamp] [$Level] $Message" -ForegroundColor $color
}

function Test-KiteCredentials {
    Write-Log "Validating Kite API credentials..." "INFO"
    
    $credentialsPath = Join-Path $Script:ProjectRoot "config\credentials.yaml"
    
    if (-not (Test-Path $credentialsPath)) {
        Write-Log "credentials.yaml not found at $credentialsPath" "ERROR"
        Write-Log "Please copy config/credentials.yaml.example to config/credentials.yaml and fill in your Kite credentials" "INFO"
        return $false
    }
    
    # Run Python validation
    $pythonScript = @"
import sys
import yaml
try:
    from kiteconnect import KiteConnect
except ImportError:
    print("ERROR: kiteconnect not installed. Run: pip install kiteconnect")
    sys.exit(1)

with open('$($credentialsPath -replace '\\', '/')') as f:
    creds = yaml.safe_load(f)

zerodha = creds.get('zerodha', {})
api_key = zerodha.get('api_key', '')
access_token = zerodha.get('access_token', '')

if not api_key or not access_token:
    print("ERROR: API key or access token missing in credentials.yaml")
    sys.exit(1)

try:
    kite = KiteConnect(api_key=api_key)
    kite.set_access_token(access_token)
    profile = kite.profile()
    print(f"SUCCESS: Authenticated as {profile.get('user_name', 'Unknown')} ({profile.get('user_id', '')})")
    sys.exit(0)
except Exception as e:
    print(f"ERROR: Authentication failed: {e}")
    print("Please refresh your access token by running: python scripts/start_paper_trading.py")
    sys.exit(1)
"@
    
    try {
        $result = python -c $pythonScript 2>&1
        if ($LASTEXITCODE -eq 0) {
            Write-Log $result "SUCCESS"
            return $true
        } else {
            Write-Log $result "ERROR"
            return $false
        }
    } catch {
        Write-Log "Failed to validate credentials: $_" "ERROR"
        return $false
    }
}

function Start-DockerServices {
    Write-Log "Starting Docker services..." "INFO"
    
    Set-Location $Script:ProjectRoot
    
    # Start infrastructure first
    Write-Log "Starting infrastructure (Redis, PostgreSQL, TimescaleDB)..." "INFO"
    docker-compose up -d redis-master postgres-primary timescale-primary 2>&1 | Out-Null
    
    Start-Sleep -Seconds 5
    
    # Start trading services
    Write-Log "Starting trading services..." "INFO"
    docker-compose up -d `
        market-data-gateway `
        orderbook-service `
        feature-engine `
        prediction-engine `
        strategy-engine `
        risk-engine `
        oms `
        websocket-bridge `
        2>&1 | Out-Null
    
    Start-Sleep -Seconds 3
    
    # Start dashboard if not NoUI
    if (-not $NoUI) {
        Write-Log "Starting dashboard..." "INFO"
        docker-compose up -d mft-dashboard 2>&1 | Out-Null
    }
    
    return $true
}

function Wait-ForServices {
    param([int]$TimeoutSeconds = 120)
    
    Write-Log "Waiting for services to become healthy..." "INFO"
    
    $services = @(
        @{ Name = "Market Data Gateway"; Url = "http://localhost:8001/health" },
        @{ Name = "Feature Engine"; Url = "http://localhost:8003/health" },
        @{ Name = "Strategy Engine"; Url = "http://localhost:8005/health" },
        @{ Name = "Risk Engine"; Url = "http://localhost:8007/health" },
        @{ Name = "WebSocket Bridge"; Url = "http://localhost:8020/health" }
    )
    
    $startTime = Get-Date
    $allHealthy = $false
    
    while (((Get-Date) - $startTime).TotalSeconds -lt $TimeoutSeconds) {
        $healthyCount = 0
        
        foreach ($service in $services) {
            try {
                $response = Invoke-RestMethod -Uri $service.Url -TimeoutSec 3 -ErrorAction SilentlyContinue
                if ($response.status -eq "healthy") {
                    $healthyCount++
                }
            } catch {
                # Service not ready yet
            }
        }
        
        if ($healthyCount -eq $services.Count) {
            $allHealthy = $true
            break
        }
        
        Write-Host "." -NoNewline
        Start-Sleep -Seconds 2
    }
    
    Write-Host ""
    
    if ($allHealthy) {
        Write-Log "All services are healthy!" "SUCCESS"
        foreach ($service in $services) {
            Write-Log "  [OK] $($service.Name)" "SUCCESS"
        }
        return $true
    } else {
        Write-Log "Some services failed to start. Checking status..." "WARNING"
        foreach ($service in $services) {
            try {
                $response = Invoke-RestMethod -Uri $service.Url -TimeoutSec 3 -ErrorAction SilentlyContinue
                if ($response.status -eq "healthy") {
                    Write-Log "  [OK] $($service.Name)" "SUCCESS"
                } else {
                    Write-Log "  [!!] $($service.Name): unhealthy" "WARNING"
                }
            } catch {
                Write-Log "  [!!] $($service.Name): not reachable" "ERROR"
            }
        }
        return $false
    }
}

function Initialize-PaperTrading {
    Write-Log "Initializing paper trading..." "INFO"
    
    Set-Location $Script:ProjectRoot
    
    # Run the paper trading initialization script
    $result = python scripts/start_paper_trading.py --strikes $Strikes --expiry $Expiry 2>&1
    
    if ($LASTEXITCODE -eq 0) {
        Write-Log "Paper trading initialized successfully!" "SUCCESS"
        return $true
    } else {
        Write-Log "Paper trading initialization failed. Check logs." "WARNING"
        Write-Host $result
        return $false
    }
}

function Show-Status {
    Write-Log "=" * 70 "INFO"
    Write-Log "MFT PAPER TRADING SYSTEM STATUS" "INFO"
    Write-Log "=" * 70 "INFO"
    
    # Check gateway status
    try {
        $gatewayStats = Invoke-RestMethod -Uri "http://localhost:8001/stats" -TimeoutSec 5
        $dataSource = $gatewayStats.data_source
        
        Write-Log "" "INFO"
        Write-Log "DATA SOURCE:" "INFO"
        Write-Log "  Mode: $($dataSource.mode)" "INFO"
        Write-Log "  Connected: $($dataSource.connected)" "INFO"
        Write-Log "  Subscriptions: $($dataSource.subscription_count)" "INFO"
        Write-Log "  Ticks: $($dataSource.tick_count)" "INFO"
        Write-Log "  TPS: $($dataSource.ticks_per_second)" "INFO"
    } catch {
        Write-Log "Could not fetch gateway status" "WARNING"
    }
    
    # Check strategy engine
    try {
        $strategyHealth = Invoke-RestMethod -Uri "http://localhost:8005/health" -TimeoutSec 5
        
        Write-Log "" "INFO"
        Write-Log "STRATEGY ENGINE:" "INFO"
        Write-Log "  Running: $($strategyHealth.running)" "INFO"
        Write-Log "  Strategies: $($strategyHealth.strategies)" "INFO"
        Write-Log "  Enabled: $($strategyHealth.enabled)" "INFO"
        Write-Log "  Daily Trades: $($strategyHealth.daily_trades)" "INFO"
        Write-Log "  In Position: $($strategyHealth.in_position)" "INFO"
    } catch {
        Write-Log "Could not fetch strategy status" "WARNING"
    }
    
    Write-Log "" "INFO"
    Write-Log "ENDPOINTS:" "INFO"
    Write-Log "  Dashboard: http://localhost:3000" "INFO"
    Write-Log "  Gateway Stats: http://localhost:8001/stats" "INFO"
    Write-Log "  Features: http://localhost:8003/features/current" "INFO"
    Write-Log "  Strategy Signals: http://localhost:8005/signals" "INFO"
    Write-Log "  WebSocket: ws://localhost:8020/ws" "INFO"
    Write-Log "" "INFO"
    Write-Log "=" * 70 "INFO"
}

# =============================================================================
# Main Script
# =============================================================================

Write-Host ""
Write-Log "=" * 70 "INFO"
Write-Log "MFT PAPER TRADING SYSTEM - STARTUP" "INFO"
Write-Log "=" * 70 "INFO"
Write-Log "Project Root: $Script:ProjectRoot" "INFO"
Write-Log "Strike Range: $Strikes on each side of ATM" "INFO"
Write-Log "Expiry: $Expiry" "INFO"
Write-Log "=" * 70 "INFO"
Write-Host ""

# Step 1: Validate credentials
if (-not $SkipCredentialCheck) {
    Write-Log "[STEP 1/5] Validating Kite API credentials..." "INFO"
    if (-not (Test-KiteCredentials)) {
        Write-Log "Credential validation failed. Please update your access token." "ERROR"
        Write-Log "Run: python scripts/start_paper_trading.py to refresh token" "INFO"
        exit 1
    }
} else {
    Write-Log "[STEP 1/5] Skipping credential check..." "WARNING"
}

# Step 2: Start Docker services
Write-Log "[STEP 2/5] Starting Docker services..." "INFO"
if (-not (Start-DockerServices)) {
    Write-Log "Failed to start Docker services" "ERROR"
    exit 1
}

# Step 3: Wait for services to become healthy
Write-Log "[STEP 3/5] Waiting for services..." "INFO"
if (-not (Wait-ForServices)) {
    Write-Log "Services did not become healthy. Check docker-compose logs for details." "WARNING"
    Write-Log "Continuing anyway..." "WARNING"
}

# Step 4: Initialize paper trading
if (-not $ServicesOnly) {
    Write-Log "[STEP 4/5] Initializing paper trading..." "INFO"
    Initialize-PaperTrading | Out-Null
} else {
    Write-Log "[STEP 4/5] Skipping paper trading initialization (ServicesOnly mode)..." "INFO"
}

# Step 5: Show status and open dashboard
Write-Log "[STEP 5/5] Finalizing..." "INFO"
Start-Sleep -Seconds 2

Show-Status

# Open dashboard in browser
if (-not $NoUI) {
    Write-Log "Opening dashboard in browser..." "INFO"
    Start-Process "http://localhost:3000"
}

Write-Host ""
Write-Log "MFT Paper Trading System is now running!" "SUCCESS"
Write-Log "Press Ctrl+C to stop watching logs, services will continue running." "INFO"
Write-Log "To stop all services: docker-compose down" "INFO"
Write-Host ""

# Optionally tail logs
Write-Log "Showing live logs (Gateway + Strategy Engine)..." "INFO"
docker-compose logs -f market-data-gateway strategy-engine --tail=50

