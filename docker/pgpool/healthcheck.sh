#!/bin/bash
# =============================================================================
# Pgpool-II Health Check Script
# MFT Trading System
# =============================================================================

set -e

# Configuration
PGPOOL_PORT="${PGPOOL_PORT:-5432}"
PCP_PORT="${PCP_PORT:-9898}"
HEALTH_CHECK_USER="${HEALTH_CHECK_USER:-mft_admin}"
HEALTH_CHECK_DB="${HEALTH_CHECK_DB:-mft_trading}"

# Check if pgpool process is running
if ! pgrep -x "pgpool" > /dev/null 2>&1; then
    echo "CRITICAL: pgpool process is not running"
    exit 1
fi

# Check if pgpool is accepting connections
if ! psql -h localhost -p "$PGPOOL_PORT" -U "$HEALTH_CHECK_USER" -d "$HEALTH_CHECK_DB" -c "SELECT 1" > /dev/null 2>&1; then
    echo "CRITICAL: pgpool is not accepting connections"
    exit 1
fi

# Check PCP connection (Pgpool Control Protocol)
if ! pcp_node_count -h localhost -p "$PCP_PORT" -U pgpool_admin -w > /dev/null 2>&1; then
    echo "WARNING: PCP not responding, but pgpool may still be functional"
    # Don't exit with error for PCP issues
fi

# Check backend status
BACKEND_STATUS=$(pcp_node_info -h localhost -p "$PCP_PORT" -U pgpool_admin -w 0 2>/dev/null || echo "unknown")

if echo "$BACKEND_STATUS" | grep -q "down"; then
    echo "WARNING: Some backends may be down"
    # Don't fail health check if at least one backend is up
fi

echo "OK: pgpool is healthy"
exit 0

