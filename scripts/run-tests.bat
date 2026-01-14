@echo off
setlocal enabledelayedexpansion

REM =============================================================================
REM MFT Trading System - Test Runner
REM =============================================================================
REM 
REM Usage:
REM   run-tests.bat [type]
REM
REM Test Types:
REM   all          - Run all tests (default)
REM   unit         - Run unit tests only (no Docker required)
REM   integration  - Run integration tests (requires Docker)
REM   load         - Run load/performance tests
REM   api          - Test Kite API connectivity
REM   db           - Test database connectivity
REM   services     - Test service health
REM
REM =============================================================================

cd /d "%~dp0.."

if "%1"=="" goto :run_all
if "%1"=="all" goto :run_all
if "%1"=="unit" goto :run_unit
if "%1"=="integration" goto :run_integration
if "%1"=="load" goto :run_load
if "%1"=="api" goto :run_api
if "%1"=="db" goto :run_db
if "%1"=="services" goto :run_services
if "%1"=="python" goto :run_python
if "%1"=="help" goto :show_help
if "%1"=="--help" goto :show_help

echo [ERROR] Unknown test type: %1
goto :show_help

:show_help
echo.
echo MFT Trading System - Test Runner
echo =================================
echo.
echo Usage: run-tests.bat [type]
echo.
echo Test Types:
echo   all          Run all tests (default)
echo   unit         Run unit tests only
echo   integration  Run integration tests
echo   load         Run load/performance tests
echo   api          Test Kite API connectivity
echo   db           Test database connectivity
echo   services     Test service health
echo   python       Run Python test suite
echo.
goto :eof

:run_all
echo.
echo ============================================================
echo   MFT Trading System - Full Test Suite
echo ============================================================
echo.

echo [1/4] Running database tests...
call :run_db_internal

echo [2/4] Running service health tests...
call :run_services_internal

echo [3/4] Running Python unit tests...
call :run_python_internal

echo [4/4] Running comprehensive system tests...
powershell -ExecutionPolicy Bypass -File "scripts\test-mft-system.ps1"

echo.
echo ============================================================
echo   All Tests Complete!
echo ============================================================
goto :eof

:run_unit
echo.
echo [INFO] Running unit tests (no Docker required)...
echo.
call :run_python_unit
goto :eof

:run_integration
echo.
echo [INFO] Running integration tests (Docker required)...
echo.
call :run_python_integration
goto :eof

:run_load
echo.
echo [INFO] Running load tests...
echo.
powershell -ExecutionPolicy Bypass -File "scripts\test-mft-system.ps1" -TickBurstCount 1000
goto :eof

:run_api
echo.
echo [INFO] Testing Kite API connectivity...
echo.
powershell -ExecutionPolicy Bypass -File "scripts\test-zerodha-api.ps1"
goto :eof

:run_db
call :run_db_internal
goto :eof

:run_db_internal
echo.
echo ============================================================
echo   Database Connectivity Tests
echo ============================================================
echo.

echo [TEST] PostgreSQL Primary...
docker exec mft-postgres-primary pg_isready -U mft_admin -d mft_trading >nul 2>&1
if %errorlevel%==0 (echo [PASS] PostgreSQL Primary) else (echo [FAIL] PostgreSQL Primary)

echo [TEST] PostgreSQL Standby...
docker exec mft-postgres-standby pg_isready -U mft_admin -d mft_trading >nul 2>&1
if %errorlevel%==0 (echo [PASS] PostgreSQL Standby) else (echo [FAIL] PostgreSQL Standby)

echo [TEST] Redis Master...
docker exec mft-redis-master redis-cli ping 2>nul | findstr "PONG" >nul
if %errorlevel%==0 (echo [PASS] Redis Master) else (echo [FAIL] Redis Master)

echo [TEST] Redis Sentinel...
docker exec mft-redis-sentinel-1 redis-cli -p 26379 ping 2>nul | findstr "PONG" >nul
if %errorlevel%==0 (echo [PASS] Redis Sentinel) else (echo [FAIL] Redis Sentinel)

echo [TEST] TimescaleDB...
docker exec mft-timescale-primary pg_isready -U mft_admin -d mft_timeseries >nul 2>&1
if %errorlevel%==0 (echo [PASS] TimescaleDB) else (echo [FAIL] TimescaleDB)

echo.
goto :eof

:run_services
call :run_services_internal
goto :eof

:run_services_internal
echo.
echo ============================================================
echo   Service Health Tests
echo ============================================================
echo.

echo [TEST] Market Data Gateway...
curl -s -f http://localhost:8001/health >nul 2>&1
if %errorlevel%==0 (echo [PASS] Market Data Gateway) else (echo [FAIL] Market Data Gateway)

echo [TEST] Order Book Service...
curl -s -f http://localhost:8002/health >nul 2>&1
if %errorlevel%==0 (echo [PASS] Order Book Service) else (echo [FAIL] Order Book Service)

echo.
goto :eof

:run_python
call :run_python_internal
goto :eof

:run_python_internal
echo.
echo ============================================================
echo   Python Test Suite
echo ============================================================
echo.

REM Check if pytest is installed
python -c "import pytest" >nul 2>&1
if %errorlevel% neq 0 (
    echo [INFO] Installing test dependencies...
    pip install -r tests\python\requirements.txt
)

echo [INFO] Running pytest...
cd tests\python
python -m pytest -v --tb=short
cd ..\..
goto :eof

:run_python_unit
echo.
echo [INFO] Running Python unit tests...
cd tests\python
python -m pytest -v -m "unit or not integration" --tb=short
cd ..\..
goto :eof

:run_python_integration
echo.
echo [INFO] Running Python integration tests...
cd tests\python
python -m pytest -v -m "integration" --tb=short
cd ..\..
goto :eof

endlocal

