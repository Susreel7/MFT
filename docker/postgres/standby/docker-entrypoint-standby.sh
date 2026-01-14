#!/bin/bash
# =============================================================================
# PostgreSQL Standby Docker Entrypoint
# MFT Trading System
# =============================================================================

set -e

# Configuration
PRIMARY_HOST="${POSTGRES_PRIMARY_HOST:-postgres-primary}"
PRIMARY_PORT="${POSTGRES_PRIMARY_PORT:-5432}"
REPLICATION_USER="${POSTGRES_REPLICATION_USER:-replicator}"
REPLICATION_PASSWORD="${POSTGRES_REPLICATION_PASSWORD:-repl_password}"
PGDATA="${PGDATA:-/var/lib/postgresql/data/pgdata}"

echo "=== PostgreSQL Standby Initialization ==="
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
primary_conninfo = 'host=${PRIMARY_HOST} port=${PRIMARY_PORT} user=${REPLICATION_USER} password=${REPLICATION_PASSWORD} application_name=standby'
hot_standby = on
hot_standby_feedback = on
max_connections = 200
EOF
    
    chown postgres:postgres "${PGDATA}/postgresql.auto.conf"
    
    echo "Base backup complete. Standby configured."
else
    echo "Data directory exists. Checking standby configuration..."
    
    # Ensure standby.signal exists
    if [ ! -f "${PGDATA}/standby.signal" ]; then
        echo "Creating standby.signal..."
        touch "${PGDATA}/standby.signal"
        chown postgres:postgres "${PGDATA}/standby.signal"
    fi
    
    # Ensure max_connections matches primary
    if ! grep -q "max_connections = 200" "${PGDATA}/postgresql.auto.conf" 2>/dev/null; then
        echo "max_connections = 200" >> "${PGDATA}/postgresql.auto.conf"
        chown postgres:postgres "${PGDATA}/postgresql.auto.conf"
    fi
fi

echo "Starting PostgreSQL in standby mode..."

# Execute the original entrypoint with postgres command
exec docker-entrypoint.sh "$@"

