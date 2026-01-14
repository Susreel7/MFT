# =============================================================================
# MFT Trading System - Daily EOD Data Collection
# =============================================================================
# 
# This script runs daily after market close (6 PM IST) to collect:
# 1. Today's spot OHLCV data (NIFTY, BANKNIFTY, VIX)
# 2. Today's options EOD data (via Kite API)
#
# Schedule this script to run daily at 6:30 PM IST via Windows Task Scheduler
#
# Usage:
#   .\scripts\daily_eod_collection.ps1
#
# =============================================================================

$ErrorActionPreference = "Continue"
$ScriptPath = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptPath

# Log file
$LogDir = Join-Path $ProjectRoot "logs"
if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
}
$LogFile = Join-Path $LogDir "eod_collection_$(Get-Date -Format 'yyyy-MM-dd').log"

function Write-Log {
    param([string]$Message)
    $Timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $LogMessage = "[$Timestamp] $Message"
    Write-Host $LogMessage
    Add-Content -Path $LogFile -Value $LogMessage
}

Write-Log "============================================================"
Write-Log "MFT Daily EOD Data Collection"
Write-Log "============================================================"
Write-Log "Date: $(Get-Date -Format 'yyyy-MM-dd')"
Write-Log "Time: $(Get-Date -Format 'HH:mm:ss')"
Write-Log "============================================================"

# Check if today is a trading day (not weekend)
$DayOfWeek = (Get-Date).DayOfWeek
if ($DayOfWeek -eq "Saturday" -or $DayOfWeek -eq "Sunday") {
    Write-Log "Today is $DayOfWeek - skipping collection (market closed)"
    exit 0
}

# Change to project directory
Set-Location $ProjectRoot
Write-Log "Working directory: $ProjectRoot"

# Verify Python and dependencies
try {
    $PythonVersion = python --version 2>&1
    Write-Log "Python: $PythonVersion"
} catch {
    Write-Log "ERROR: Python not found in PATH"
    exit 1
}

# Step 1: Collect today's spot OHLCV data
Write-Log ""
Write-Log "Step 1: Collecting spot OHLCV data..."
Write-Log "============================================================"

try {
    $SpotOutput = python "$ProjectRoot\scripts\collect_historical_data.py" --days 1 --interval 5minute 2>&1
    $SpotOutput | ForEach-Object { Write-Log $_ }
    
    if ($LASTEXITCODE -eq 0) {
        Write-Log "Spot data collection: SUCCESS"
    } else {
        Write-Log "Spot data collection: FAILED (exit code: $LASTEXITCODE)"
    }
} catch {
    Write-Log "ERROR collecting spot data: $_"
}

# Step 2: Collect today's options EOD data
Write-Log ""
Write-Log "Step 2: Collecting options EOD data..."
Write-Log "============================================================"

try {
    $OptOutput = python "$ProjectRoot\scripts\collect_options_eod.py" --today --kite 2>&1
    $OptOutput | ForEach-Object { Write-Log $_ }
    
    if ($LASTEXITCODE -eq 0) {
        Write-Log "Options EOD collection: SUCCESS"
    } else {
        Write-Log "Options EOD collection: FAILED (exit code: $LASTEXITCODE)"
    }
} catch {
    Write-Log "ERROR collecting options data: $_"
}

# Step 3: Verify data
Write-Log ""
Write-Log "Step 3: Verifying collected data..."
Write-Log "============================================================"

try {
    $VerifyOutput = python "$ProjectRoot\scripts\collect_historical_data.py" --verify-only 2>&1
    $VerifyOutput | ForEach-Object { Write-Log $_ }
} catch {
    Write-Log "ERROR during verification: $_"
}

Write-Log ""
Write-Log "============================================================"
Write-Log "Daily EOD Collection Complete"
Write-Log "============================================================"
Write-Log "Log saved to: $LogFile"

