#!/bin/bash
# =============================================================================
# TimescaleDB Standby Promotion Script
# MFT Trading System
# =============================================================================

set -e

echo "=== Promoting TimescaleDB Standby to Primary ==="

# Check if this is actually a standby
if [ ! -f "${PGDATA}/standby.signal" ]; then
    echo "ERROR: This is not a standby server"
    exit 1
fi

# Promote the standby
pg_ctl promote -D "${PGDATA}"

# Wait for promotion to complete
while [ -f "${PGDATA}/standby.signal" ]; do
    echo "Waiting for promotion to complete..."
    sleep 1
done

echo "=== TimescaleDB Promotion Complete ==="
echo "This server is now the PRIMARY"

exit 0

