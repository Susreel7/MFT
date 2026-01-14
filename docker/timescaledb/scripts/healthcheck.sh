#!/bin/bash
# =============================================================================
# TimescaleDB Health Check Script
# MFT Trading System
# =============================================================================

set -e

POSTGRES_USER="${POSTGRES_USER:-mft_admin}"
POSTGRES_DB="${POSTGRES_DB:-mft_timeseries}"

# Check if PostgreSQL is ready
pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" -q

# Check if we can execute a query
psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT 1" > /dev/null 2>&1

# Check TimescaleDB extension is loaded
TSDB_VERSION=$(psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -t -c \
    "SELECT extversion FROM pg_extension WHERE extname = 'timescaledb';" 2>/dev/null | tr -d ' ')

if [ -z "$TSDB_VERSION" ]; then
    echo "WARNING: TimescaleDB extension not loaded"
fi

# For standby, check replication lag
if [ -f "${PGDATA}/standby.signal" ]; then
    LAG=$(psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -t -c \
        "SELECT EXTRACT(EPOCH FROM (now() - pg_last_xact_replay_timestamp()))::int;" 2>/dev/null || echo "999")
    
    # Fail if lag is more than 120 seconds (higher threshold for TimescaleDB due to compression jobs)
    if [ "${LAG}" -gt 120 ]; then
        echo "Replication lag too high: ${LAG} seconds"
        exit 1
    fi
fi

echo "OK"
exit 0

