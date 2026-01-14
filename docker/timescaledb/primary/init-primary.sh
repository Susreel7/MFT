#!/bin/bash
# =============================================================================
# TimescaleDB Primary Initialization Script
# MFT Trading System
# =============================================================================

set -e

echo "=== TimescaleDB Primary Initialization ==="

# Wait for PostgreSQL to be ready
until pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"; do
    echo "Waiting for PostgreSQL to start..."
    sleep 2
done

echo "PostgreSQL is ready."

# Create replication user
echo "Creating replication user..."
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${POSTGRES_REPLICATION_USER}') THEN
            CREATE USER ${POSTGRES_REPLICATION_USER} WITH REPLICATION ENCRYPTED PASSWORD '${POSTGRES_REPLICATION_PASSWORD}';
        END IF;
    END
    \$\$;
EOSQL

# Create application user
echo "Creating application user..."
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'mft_user') THEN
            CREATE USER mft_user WITH PASSWORD 'mft_user_password';
        END IF;
    END
    \$\$;
    
    GRANT CONNECT ON DATABASE ${POSTGRES_DB} TO mft_user;
EOSQL

# Create replication slot
echo "Creating replication slot..."
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    SELECT * FROM pg_create_physical_replication_slot('ts_standby_slot', true)
    WHERE NOT EXISTS (
        SELECT 1 FROM pg_replication_slots WHERE slot_name = 'ts_standby_slot'
    );
EOSQL

echo "=== TimescaleDB Primary Initialization Complete ==="
