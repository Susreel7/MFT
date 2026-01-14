#!/bin/bash
# =============================================================================
# PostgreSQL Health Check Script
# MFT Trading System
# =============================================================================

set -e

# Check if PostgreSQL is ready
pg_isready -U "${POSTGRES_USER:-mft_admin}" -d "${POSTGRES_DB:-mft_trading}" -q

# Check if we can execute a simple query
psql -U "${POSTGRES_USER:-mft_admin}" -d "${POSTGRES_DB:-mft_trading}" -c "SELECT 1" > /dev/null 2>&1

# For standby, check replication lag
if [ -f "${PGDATA}/standby.signal" ]; then
    LAG=$(psql -U "${POSTGRES_USER:-mft_admin}" -d "${POSTGRES_DB:-mft_trading}" -t -c \
        "SELECT EXTRACT(EPOCH FROM (now() - pg_last_xact_replay_timestamp()))::int;" 2>/dev/null || echo "999")
    
    # Fail if lag is more than 60 seconds
    if [ "${LAG}" -gt 60 ]; then
        echo "Replication lag too high: ${LAG} seconds"
        exit 1
    fi
fi

exit 0

