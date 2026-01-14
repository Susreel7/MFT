#!/bin/bash
# =============================================================================
# TimescaleDB Standby Docker Entrypoint
# MFT Trading System
# =============================================================================

set -e

# Configuration
PRIMARY_HOST="${POSTGRES_PRIMARY_HOST:-timescale-primary}"
PRIMARY_PORT="${POSTGRES_PRIMARY_PORT:-5432}"
REPLICATION_USER="${POSTGRES_REPLICATION_USER:-ts_replicator}"
REPLICATION_PASSWORD="${POSTGRES_REPLICATION_PASSWORD:-ts_repl_password}"
PGDATA="${PGDATA:-/var/lib/postgresql/data/pgdata}"

echo "=== TimescaleDB Standby Initialization ==="
echo "Primary host: ${PRIMARY_HOST}:${PRIMARY_PORT}"

# Wait for primary to be ready
echo "Waiting for primary to be ready..."
until PGPASSWORD="${REPLICATION_PASSWORD}" pg_isready -h "${PRIMARY_HOST}" -p "${PRIMARY_PORT}" -U "${REPLICATION_USER}"
do
    echo "Primary not ready yet, waiting..."
    sleep 2
done
echo "Primary is ready!"

# Check if data directory needs initialization
if [ -z "$(ls -A ${PGDATA} 2>/dev/null)" ]; then
    echo "Data directory is empty. Performing base backup from primary..."
    
    # Create data directory
    mkdir -p "${PGDATA}"
    chown postgres:postgres "${PGDATA}"
    chmod 700 "${PGDATA}"
    
    # Perform base backup
    PGPASSWORD="${REPLICATION_PASSWORD}" pg_basebackup \
        -h "${PRIMARY_HOST}" \
        -p "${PRIMARY_PORT}" \
        -U "${REPLICATION_USER}" \
        -D "${PGDATA}" \
        -Fp -Xs -P -R \
        --checkpoint=fast
    
    # Create standby.signal
    touch "${PGDATA}/standby.signal"
    chown postgres:postgres "${PGDATA}/standby.signal"
    
    # Configure replication in postgresql.auto.conf
    cat >> "${PGDATA}/postgresql.auto.conf" <<EOF

# Streaming Replication Configuration (auto-generated)
primary_conninfo = 'host=${PRIMARY_HOST} port=${PRIMARY_PORT} user=${REPLICATION_USER} password=${REPLICATION_PASSWORD} application_name=ts_standby'
hot_standby = on
hot_standby_feedback = on
EOF
    
    chown postgres:postgres "${PGDATA}/postgresql.auto.conf"
    
    echo "Base backup complete. TimescaleDB Standby configured."
else
    echo "Data directory exists. Checking standby configuration..."
    
    # Ensure standby.signal exists
    if [ ! -f "${PGDATA}/standby.signal" ]; then
        echo "Creating standby.signal..."
        touch "${PGDATA}/standby.signal"
        chown postgres:postgres "${PGDATA}/standby.signal"
    fi
fi

echo "Starting TimescaleDB in standby mode..."

# Execute the original entrypoint with postgres command
exec docker-entrypoint.sh "$@"

