#!/bin/bash
# =============================================================================
# PostgreSQL Standby Initialization Script
# MFT Trading System
# =============================================================================

set -e

echo "=== Initializing PostgreSQL Standby ==="

# Wait for primary to be ready
until pg_isready -h "${POSTGRES_PRIMARY_HOST:-postgres-primary}" -p "${POSTGRES_PRIMARY_PORT:-5432}" -U "${POSTGRES_REPLICATION_USER:-replicator}"
do
    echo "Waiting for primary to be ready..."
    sleep 2
done

# Check if data directory is empty (first run)
if [ -z "$(ls -A ${PGDATA})" ]; then
    echo "Data directory is empty. Performing base backup..."
    
    # Perform base backup from primary
    PGPASSWORD="${POSTGRES_REPLICATION_PASSWORD:-repl_password}" pg_basebackup \
        -h "${POSTGRES_PRIMARY_HOST:-postgres-primary}" \
        -p "${POSTGRES_PRIMARY_PORT:-5432}" \
        -U "${POSTGRES_REPLICATION_USER:-replicator}" \
        -D "${PGDATA}" \
        -Fp -Xs -P -R \
        --slot=standby_slot \
        --checkpoint=fast
    
    # Create standby.signal file
    touch "${PGDATA}/standby.signal"
    
    # Configure primary connection
    cat >> "${PGDATA}/postgresql.auto.conf" <<EOF

# Standby configuration
primary_conninfo = 'host=${POSTGRES_PRIMARY_HOST:-postgres-primary} port=${POSTGRES_PRIMARY_PORT:-5432} user=${POSTGRES_REPLICATION_USER:-replicator} password=${POSTGRES_REPLICATION_PASSWORD:-repl_password} application_name=standby'
primary_slot_name = 'standby_slot'
hot_standby = on
hot_standby_feedback = on
EOF

    echo "Base backup complete. Standby configured."
else
    echo "Data directory exists. Standby already initialized."
fi

echo "=== PostgreSQL Standby Initialization Complete ==="

