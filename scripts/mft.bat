@echo off
setlocal enabledelayedexpansion

REM =============================================================================
REM MFT Trading System - Master Control Script
REM =============================================================================
REM 
REM Usage:
REM   mft.bat [command] [options]
REM
REM Commands:
REM   DOCKER OPERATIONS:
REM     start           - Start all services (databases + apps)
REM     start-db        - Start only database services
REM     start-apps      - Start only application services
REM     stop            - Stop all services
REM     restart         - Restart all services
REM     status          - Show service status
REM     logs [service]  - Show logs (all or specific service)
REM     clean           - Stop and remove all containers, volumes, networks
REM     rebuild         - Rebuild all Docker images
REM
REM   TESTING:
REM     test            - Run comprehensive test suite
REM     test-db         - Test database connectivity only
REM     test-api        - Test Kite API connectivity
REM     test-services   - Test service health and communication
REM
REM   UTILITIES:
REM     token           - Refresh Kite API access token
REM     ports           - Show all service ports
REM     health          - Quick health check all services
REM     shell [service] - Open shell in container
REM
REM =============================================================================

cd /d "%~dp0.."

set "COMPOSE_FILES=-f docker-compose.yml -f docker-compose.services.yml"
set "PROJECT_NAME=mft"

REM Parse command
if "%1"=="" goto :show_help
if "%1"=="help" goto :show_help
if "%1"=="--help" goto :show_help
if "%1"=="-h" goto :show_help

if "%1"=="start" goto :start_all
if "%1"=="start-db" goto :start_db
if "%1"=="start-apps" goto :start_apps
if "%1"=="stop" goto :stop
if "%1"=="restart" goto :restart
if "%1"=="status" goto :status
if "%1"=="logs" goto :logs
if "%1"=="clean" goto :clean
if "%1"=="rebuild" goto :rebuild
if "%1"=="test" goto :test_full
if "%1"=="test-db" goto :test_db
if "%1"=="test-api" goto :test_api
if "%1"=="test-services" goto :test_services
if "%1"=="token" goto :refresh_token
if "%1"=="ports" goto :show_ports
if "%1"=="health" goto :health_check
if "%1"=="shell" goto :open_shell

echo [ERROR] Unknown command: %1
goto :show_help

REM =============================================================================
REM HELP
REM =============================================================================
:show_help
echo.
echo ============================================================
echo   MFT Trading System - Master Control Script
echo ============================================================
echo.
echo DOCKER OPERATIONS:
echo   mft start           Start all services
echo   mft start-db        Start databases only
echo   mft start-apps      Start apps only (requires DBs running)
echo   mft stop            Stop all services
echo   mft restart         Restart all services
echo   mft status          Show service status
echo   mft logs [service]  Show logs
echo   mft clean           Remove everything (containers, volumes)
echo   mft rebuild         Rebuild all images
echo.
echo TESTING:
echo   mft test            Run full test suite
echo   mft test-db         Test database connectivity
echo   mft test-api        Test Kite API
echo   mft test-services   Test service health
echo.
echo UTILITIES:
echo   mft token           Refresh Kite access token
echo   mft ports           Show all service ports
echo   mft health          Quick health check
echo   mft shell [service] Open container shell
echo.
goto :eof

REM =============================================================================
REM START ALL SERVICES
REM =============================================================================
:start_all
echo.
echo ============================================================
echo   Starting MFT Trading System (Full Stack)
echo ============================================================
echo.

REM Check/create .env
if not exist ".env" (
    echo [INFO] Creating .env from template...
    copy "docker\env.template" ".env" >nul
)

echo [1/5] Building images...
docker-compose %COMPOSE_FILES% build --parallel

echo [2/5] Starting database services...
docker-compose %COMPOSE_FILES% up -d ^
    postgres-primary postgres-standby pgpool ^
    redis-master redis-replica redis-sentinel-1 redis-sentinel-2 redis-sentinel-3 ^
    timescale-primary

echo [3/5] Waiting for databases to be healthy...
call :wait_for_health postgres-primary 60
call :wait_for_health redis-master 30
call :wait_for_health redis-sentinel-1 30
call :wait_for_health timescale-primary 60

echo [4/6] Starting application services...
docker-compose %COMPOSE_FILES% up -d market-data-gateway
call :wait_for_health market-data-gateway 60

docker-compose %COMPOSE_FILES% up -d orderbook-service
call :wait_for_health orderbook-service 60

echo [5/6] Starting Feature Engine...
docker-compose %COMPOSE_FILES% up -d feature-engine
call :wait_for_health feature-engine 60

echo [6/6] Verifying all services...
docker-compose %COMPOSE_FILES% ps

echo.
echo ============================================================
echo   MFT Trading System Started Successfully!
echo ============================================================
call :show_ports
goto :eof

REM =============================================================================
REM START DATABASE SERVICES ONLY
REM =============================================================================
:start_db
echo.
echo [INFO] Starting database services only...
docker-compose %COMPOSE_FILES% up -d ^
    postgres-primary postgres-standby pgpool ^
    redis-master redis-replica redis-sentinel-1 redis-sentinel-2 redis-sentinel-3 ^
    timescale-primary

echo [INFO] Waiting for databases...
call :wait_for_health postgres-primary 60
call :wait_for_health redis-master 30
call :wait_for_health timescale-primary 60

echo.
echo [SUCCESS] Database services started!
goto :eof

REM =============================================================================
REM START APPLICATION SERVICES ONLY
REM =============================================================================
:start_apps
echo.
echo [INFO] Starting application services...
docker-compose %COMPOSE_FILES% up -d market-data-gateway orderbook-service feature-engine

call :wait_for_health market-data-gateway 60
call :wait_for_health orderbook-service 60
call :wait_for_health feature-engine 60

echo.
echo [SUCCESS] Application services started!
goto :eof

REM =============================================================================
REM STOP ALL SERVICES
REM =============================================================================
:stop
echo.
echo [INFO] Stopping all services...
docker-compose %COMPOSE_FILES% down
echo [SUCCESS] All services stopped.
goto :eof

REM =============================================================================
REM RESTART ALL SERVICES
REM =============================================================================
:restart
echo.
echo [INFO] Restarting all services...
docker-compose %COMPOSE_FILES% restart
echo [SUCCESS] All services restarted.
goto :eof

REM =============================================================================
REM STATUS
REM =============================================================================
:status
echo.
echo ============================================================
echo   MFT Service Status
echo ============================================================
echo.
docker-compose %COMPOSE_FILES% ps
goto :eof

REM =============================================================================
REM LOGS
REM =============================================================================
:logs
if "%2"=="" (
    echo [INFO] Showing logs for all services (Ctrl+C to exit)...
    docker-compose %COMPOSE_FILES% logs -f --tail=100
) else (
    echo [INFO] Showing logs for %2 (Ctrl+C to exit)...
    docker-compose %COMPOSE_FILES% logs -f --tail=100 %2
)
goto :eof

REM =============================================================================
REM CLEAN - Remove everything
REM =============================================================================
:clean
echo.
echo ============================================================
echo   CLEANING MFT SYSTEM
echo ============================================================
echo.
echo [WARNING] This will remove ALL containers, volumes, and networks!
echo.
set /p "confirm=Are you sure? (y/N): "
if /i not "%confirm%"=="y" (
    echo [INFO] Cancelled.
    goto :eof
)

echo.
echo [1/4] Stopping all containers...
docker-compose %COMPOSE_FILES% down --remove-orphans

echo [2/4] Removing volumes...
docker volume rm mft_postgres_data mft_postgres_standby_data 2>nul
docker volume rm mft_redis_data mft_redis_replica_data 2>nul
docker volume rm mft_timescale_data mft_timescale_standby_data 2>nul
docker volume rm mft_logs mft_models mft_config mft_backtest_data 2>nul

echo [3/4] Removing networks...
docker network rm mft_external mft_internal 2>nul

echo [4/4] Removing images...
docker rmi mft-postgres:15 mft-postgres-standby:15 2>nul
docker rmi mft-redis:7 2>nul
docker rmi mft-timescaledb:2.11-pg15 mft-timescaledb-standby:2.11-pg15 2>nul
docker rmi mft/market-data-gateway:latest mft/market-data-gateway-py:latest 2>nul
docker rmi mft/orderbook-service:latest mft/orderbook-service-py:latest 2>nul

echo.
echo [SUCCESS] MFT system cleaned!
goto :eof

REM =============================================================================
REM REBUILD
REM =============================================================================
:rebuild
echo.
echo [INFO] Rebuilding all Docker images...
docker-compose %COMPOSE_FILES% build --no-cache --parallel
echo [SUCCESS] All images rebuilt!
goto :eof

REM =============================================================================
REM TEST - Full test suite
REM =============================================================================
:test_full
echo.
echo [INFO] Running comprehensive test suite...
powershell -ExecutionPolicy Bypass -File "scripts\test-mft-system.ps1"
goto :eof

REM =============================================================================
REM TEST-DB
REM =============================================================================
:test_db
echo.
echo ============================================================
echo   Database Connectivity Tests
echo ============================================================
echo.

echo [TEST] PostgreSQL Primary...
docker exec mft-postgres-primary pg_isready -U mft_admin -d mft_trading && echo [PASS] PostgreSQL Primary || echo [FAIL] PostgreSQL Primary

echo [TEST] PostgreSQL Standby...
docker exec mft-postgres-standby pg_isready -U mft_admin -d mft_trading && echo [PASS] PostgreSQL Standby || echo [FAIL] PostgreSQL Standby

echo [TEST] Redis Master...
docker exec mft-redis-master redis-cli ping | findstr "PONG" >nul && echo [PASS] Redis Master || echo [FAIL] Redis Master

echo [TEST] TimescaleDB...
docker exec mft-timescale-primary pg_isready -U mft_admin -d mft_timeseries && echo [PASS] TimescaleDB || echo [FAIL] TimescaleDB

goto :eof

REM =============================================================================
REM TEST-API
REM =============================================================================
:test_api
echo.
echo [INFO] Testing Kite API connectivity...
powershell -ExecutionPolicy Bypass -File "scripts\test-zerodha-api.ps1"
goto :eof

REM =============================================================================
REM TEST-SERVICES
REM =============================================================================
:test_services
echo.
echo ============================================================
echo   Service Health Tests
echo ============================================================
echo.

echo [TEST] Market Data Gateway...
curl -s http://localhost:8001/health >nul 2>&1 && echo [PASS] Market Data Gateway || echo [FAIL] Market Data Gateway

echo [TEST] Order Book Service...
curl -s http://localhost:8002/health >nul 2>&1 && echo [PASS] Order Book Service || echo [FAIL] Order Book Service

goto :eof

REM =============================================================================
REM REFRESH TOKEN
REM =============================================================================
:refresh_token
echo.
echo [INFO] Opening Kite login for token refresh...
echo.
if defined KITE_API_KEY (
    echo 1. Login at: https://kite.zerodha.com/connect/login?api_key=%KITE_API_KEY%^&v=3
) else (
    echo 1. Login at: https://kite.zerodha.com/connect/login?api_key=YOUR_API_KEY^&v=3
)
echo 2. Copy the request_token from the redirect URL
echo 3. Run: scripts\test-zerodha-api.ps1 -RequestToken "YOUR_TOKEN"
echo 4. Set KITE_ACCESS_TOKEN in .env or config\credentials.yaml
echo 5. Restart gateway: mft restart
echo.
goto :eof

REM =============================================================================
REM SHOW PORTS
REM =============================================================================
:show_ports
echo.
echo ============================================================
echo   MFT Service Ports
echo ============================================================
echo.
echo   DATABASES:
echo     PostgreSQL Primary:     localhost:5432
echo     PostgreSQL Standby:     localhost:5433
echo     PostgreSQL Pgpool:      localhost:5430
echo     Redis Master:           localhost:6379
echo     Redis Replica:          localhost:6380
echo     Redis Sentinel 1:       localhost:26379
echo     Redis Sentinel 2:       localhost:26380
echo     Redis Sentinel 3:       localhost:26381
echo     TimescaleDB Primary:    localhost:5434
echo     TimescaleDB Standby:    localhost:5435
echo     TimescaleDB Pgpool:     localhost:5436
echo.
echo   APPLICATIONS:
echo     Market Data Gateway:    http://localhost:8001
echo     Order Book Service:     http://localhost:8002
echo     Feature Engine:         http://localhost:8003
echo.
echo   HEALTH ENDPOINTS:
echo     Gateway Health:         http://localhost:8001/health
echo     Gateway Stats:          http://localhost:8001/stats
echo     OrderBook Health:       http://localhost:8002/health
echo     OrderBook Stats:        http://localhost:8002/stats
echo     Feature Engine Health:  http://localhost:8003/health
echo     Feature Engine Stats:   http://localhost:8003/stats
echo.
echo   API ENDPOINTS:
echo     Quote API:              http://localhost:8001/api/quote?i=256265
echo     Features API:           http://localhost:8003/features/current
echo     IV API:                 http://localhost:8003/iv/256265
echo     Greeks API:             http://localhost:8003/greeks/256265
echo     Historical API:         http://localhost:8001/api/historical/{token}
echo     OrderBook Snapshot:     http://localhost:8002/book/{instrument}
echo     VWAP:                   http://localhost:8002/vwap/{instrument}
echo.
goto :eof

REM =============================================================================
REM HEALTH CHECK
REM =============================================================================
:health_check
echo.
echo ============================================================
echo   Quick Health Check
echo ============================================================
echo.

REM Databases
for %%s in (postgres-primary redis-master timescale-primary) do (
    docker inspect --format="{{.State.Health.Status}}" mft-%%s 2>nul | findstr "healthy" >nul
    if !errorlevel!==0 (
        echo [OK]   %%s
    ) else (
        echo [FAIL] %%s
    )
)

REM Applications
for %%s in (market-data-gateway orderbook-service feature-engine) do (
    docker inspect --format="{{.State.Health.Status}}" mft-%%s 2>nul | findstr "healthy" >nul
    if !errorlevel!==0 (
        echo [OK]   %%s
    ) else (
        echo [FAIL] %%s
    )
)

goto :eof

REM =============================================================================
REM OPEN SHELL
REM =============================================================================
:open_shell
if "%2"=="" (
    echo [ERROR] Please specify a service name.
    echo Usage: mft shell [postgres-primary^|redis-master^|market-data-gateway^|orderbook-service]
    goto :eof
)

echo [INFO] Opening shell in mft-%2...
docker exec -it mft-%2 /bin/sh
goto :eof

REM =============================================================================
REM HELPER: Wait for health
REM =============================================================================
:wait_for_health
set "service=%1"
set "timeout=%2"
set "elapsed=0"

:wait_loop
if %elapsed% geq %timeout% (
    echo [TIMEOUT] %service% did not become healthy in %timeout%s
    goto :eof
)

docker inspect --format="{{.State.Health.Status}}" mft-%service% 2>nul | findstr "healthy" >nul
if %errorlevel%==0 (
    echo [OK] %service% is healthy
    goto :eof
)

timeout /t 5 /nobreak >nul
set /a elapsed+=5
goto :wait_loop

endlocal

