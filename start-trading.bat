@echo off
REM ============================================================
REM MFT TRADING SYSTEM - STARTUP SCRIPT
REM ============================================================
REM Run this file to start all trading services
REM 
REM Prerequisites:
REM   1. Docker Desktop must be running
REM   2. Update access_token in .env file before market opens
REM   3. Update credentials.yaml with your Telegram bot token
REM ============================================================

echo.
echo ============================================================
echo    MFT TRADING SYSTEM - STARTING ALL SERVICES
echo ============================================================
echo.

cd /d "%~dp0"

REM Check if Docker is running
docker info >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Docker is not running! Please start Docker Desktop first.
    pause
    exit /b 1
)

echo [1/6] Stopping any existing containers...
docker-compose down

echo.
echo [2/6] Building/rebuilding service images (includes latest code changes)...
docker-compose build strategy-engine market-data-gateway

echo.
echo [3/6] Starting infrastructure services (Redis, TimescaleDB)...
docker-compose up -d redis-master timescale-primary

echo.
echo [4/6] Waiting for databases to be ready (15 seconds)...
timeout /t 15 /nobreak >nul

echo.
echo [5/6] Starting market data gateway...
docker-compose up -d market-data-gateway

echo.
echo [6/6] Starting strategy engine (with Telegram notifications)...
docker-compose up -d strategy-engine

echo.
echo ============================================================
echo    ALL SERVICES STARTED SUCCESSFULLY!
echo ============================================================
echo.
echo    Trading Console: http://localhost:8015/console
echo    Health Check:    http://localhost:8015/health
echo    API Docs:        http://localhost:8015/docs
echo.
echo    To view logs:    docker logs -f mft-strategy-engine
echo    To stop:         docker-compose down
echo.
echo ============================================================
echo.

REM Wait for strategy engine to initialize
echo Waiting for strategy engine to initialize (10 seconds)...
timeout /t 10 /nobreak >nul

REM Open the console in default browser
echo Opening trading console in browser...
start http://localhost:8015/console

echo.
echo System is ready. Press any key to close this window...
pause >nul
