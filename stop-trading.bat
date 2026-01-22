@echo off
REM ============================================================
REM MFT TRADING SYSTEM - STOP SCRIPT
REM ============================================================

echo.
echo ============================================================
echo    MFT TRADING SYSTEM - STOPPING ALL SERVICES
echo ============================================================
echo.

cd /d "%~dp0"

echo Stopping all containers...
docker-compose down

echo.
echo ============================================================
echo    ALL SERVICES STOPPED
echo ============================================================
echo.

pause
