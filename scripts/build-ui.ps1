# =============================================================================
# MFT Trading Dashboard - Build and Deploy Script
# =============================================================================

param(
    [switch]$Build,
    [switch]$Deploy,
    [switch]$Logs,
    [switch]$Stop,
    [switch]$Dev
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$UIDir = Join-Path $ProjectRoot "ui"

Write-Host "======================================" -ForegroundColor Cyan
Write-Host "  MFT Dashboard Build & Deploy" -ForegroundColor Cyan
Write-Host "======================================" -ForegroundColor Cyan
Write-Host ""

# Navigate to UI directory
Set-Location $UIDir

if ($Dev) {
    Write-Host "[DEV] Starting development server..." -ForegroundColor Yellow
    npm run dev
    exit 0
}

if ($Stop) {
    Write-Host "[STOP] Stopping dashboard container..." -ForegroundColor Yellow
    Set-Location $ProjectRoot
    docker-compose stop mft-dashboard
    exit 0
}

if ($Logs) {
    Write-Host "[LOGS] Showing dashboard logs..." -ForegroundColor Yellow
    Set-Location $ProjectRoot
    docker-compose logs -f mft-dashboard
    exit 0
}

if ($Build -or (-not $Deploy)) {
    Write-Host "[BUILD] Installing dependencies..." -ForegroundColor Yellow
    npm ci --legacy-peer-deps
    
    Write-Host "[BUILD] Building Next.js application..." -ForegroundColor Yellow
    npm run build
    
    Write-Host "[BUILD] Building Docker image..." -ForegroundColor Yellow
    Set-Location $ProjectRoot
    docker-compose build mft-dashboard
    
    Write-Host "[BUILD] Build complete!" -ForegroundColor Green
}

if ($Deploy) {
    Write-Host "[DEPLOY] Deploying dashboard..." -ForegroundColor Yellow
    Set-Location $ProjectRoot
    docker-compose up -d mft-dashboard
    
    Write-Host "[DEPLOY] Waiting for service to be healthy..." -ForegroundColor Yellow
    Start-Sleep -Seconds 10
    
    # Check health
    try {
        $response = Invoke-WebRequest -Uri "http://localhost:3000/api/health" -UseBasicParsing -TimeoutSec 5
        if ($response.StatusCode -eq 200) {
            Write-Host "[DEPLOY] Dashboard is healthy!" -ForegroundColor Green
        }
    } catch {
        Write-Host "[DEPLOY] Warning: Health check failed, service may still be starting..." -ForegroundColor Yellow
    }
    
    Write-Host ""
    Write-Host "======================================" -ForegroundColor Cyan
    Write-Host "  Dashboard deployed successfully!" -ForegroundColor Green
    Write-Host "  URL: http://localhost:3000" -ForegroundColor Cyan
    Write-Host "======================================" -ForegroundColor Cyan
}

# Usage help
if (-not ($Build -or $Deploy -or $Logs -or $Stop -or $Dev)) {
    Write-Host ""
    Write-Host "Usage:" -ForegroundColor Yellow
    Write-Host "  .\build-ui.ps1 -Build    # Build the application and Docker image"
    Write-Host "  .\build-ui.ps1 -Deploy   # Deploy to Docker"
    Write-Host "  .\build-ui.ps1 -Build -Deploy  # Build and deploy"
    Write-Host "  .\build-ui.ps1 -Dev      # Start development server"
    Write-Host "  .\build-ui.ps1 -Logs     # Show container logs"
    Write-Host "  .\build-ui.ps1 -Stop     # Stop the container"
}

