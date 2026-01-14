#!/bin/bash
# =============================================================================
# PostgreSQL Standby Promotion Script
# MFT Trading System
# =============================================================================

set -e

echo "=== Promoting PostgreSQL Standby to Primary ==="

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

echo "=== Promotion Complete ==="
echo "This server is now the PRIMARY"

# Log the event
psql -U "${POSTGRES_USER:-mft_admin}" -d "${POSTGRES_DB:-mft_trading}" -c \
    "INSERT INTO mft.audit_log (event_type, event_data, created_at) 
     VALUES ('FAILOVER', '{\"action\": \"standby_promoted\", \"timestamp\": \"$(date -Iseconds)\"}', NOW());" \
    2>/dev/null || true

exit 0

