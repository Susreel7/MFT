#!/bin/bash
# =============================================================================
# PostgreSQL Primary Initialization Script
# MFT Trading System
# =============================================================================

set -e

echo "=== Initializing PostgreSQL Primary ==="
echo "Database: ${POSTGRES_DB:-mft_trading}"
echo "User: ${POSTGRES_USER:-mft_admin}"

# Create replication user and initial setup
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    -- =========================================================================
    -- Create replication user for streaming replication
    -- =========================================================================
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${POSTGRES_REPLICATION_USER:-replicator}') THEN
            CREATE ROLE ${POSTGRES_REPLICATION_USER:-replicator} WITH REPLICATION LOGIN PASSWORD '${POSTGRES_REPLICATION_PASSWORD:-repl_password}';
            RAISE NOTICE 'Created replication user: ${POSTGRES_REPLICATION_USER:-replicator}';
        ELSE
            RAISE NOTICE 'Replication user already exists';
        END IF;
    END
    \$\$;
    
    -- =========================================================================
    -- Create replication slot for standby
    -- =========================================================================
    SELECT pg_create_physical_replication_slot('standby_slot', true)
    WHERE NOT EXISTS (SELECT FROM pg_replication_slots WHERE slot_name = 'standby_slot');
    
    -- =========================================================================
    -- Create application user
    -- =========================================================================
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'mft_user') THEN
            CREATE ROLE mft_user WITH LOGIN PASSWORD '${MFT_USER_PASSWORD:-mft_user_password}';
            RAISE NOTICE 'Created application user: mft_user';
        ELSE
            RAISE NOTICE 'Application user already exists';
        END IF;
    END
    \$\$;
    
    -- Grant connect privilege
    GRANT CONNECT ON DATABASE ${POSTGRES_DB:-mft_trading} TO mft_user;
    
    -- =========================================================================
    -- Create archive directory if needed
    -- =========================================================================
    -- Note: This is done via Docker volume mount
    
EOSQL

echo "=== Running Database Migrations ==="

# Run migrations if migrations directory exists
MIGRATIONS_DIR="/migrations"
if [ -d "$MIGRATIONS_DIR" ]; then
    for migration in "$MIGRATIONS_DIR"/*.sql; do
        if [ -f "$migration" ]; then
            echo "Applying migration: $(basename $migration)"
            psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f "$migration"
            echo "Migration applied successfully: $(basename $migration)"
        fi
    done
else
    echo "No migrations directory found at $MIGRATIONS_DIR"
    echo "Attempting to run inline migration..."
fi

# Run the initial schema migration if not already applied
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-'EOSQL'

    -- Check if schema already exists
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM information_schema.schemata WHERE schema_name = 'mft') THEN
            RAISE NOTICE 'Creating MFT schema...';
            
            -- Enable required extensions
            CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
            CREATE EXTENSION IF NOT EXISTS "pg_stat_statements";
            CREATE EXTENSION IF NOT EXISTS "btree_gin";
            CREATE EXTENSION IF NOT EXISTS "btree_gist";
            
            -- Create schema
            CREATE SCHEMA mft;
            
            RAISE NOTICE 'MFT schema created successfully';
        ELSE
            RAISE NOTICE 'MFT schema already exists';
        END IF;
    END
    $$;

    -- Grant privileges on schema
    GRANT ALL ON SCHEMA mft TO mft_user;
    GRANT USAGE ON SCHEMA mft TO mft_user;
    
    -- Set default search path
    ALTER ROLE mft_user SET search_path TO mft, public;

EOSQL

echo "=== Creating Performance Monitoring Views ==="

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-'EOSQL'

    -- =========================================================================
    -- Performance monitoring views
    -- =========================================================================
    
    -- View for monitoring replication status
    CREATE OR REPLACE VIEW mft.v_replication_status AS
    SELECT 
        client_addr,
        state,
        sent_lsn,
        write_lsn,
        flush_lsn,
        replay_lsn,
        pg_wal_lsn_diff(sent_lsn, replay_lsn) AS replication_lag_bytes,
        sync_state
    FROM pg_stat_replication;
    
    -- View for monitoring database size
    CREATE OR REPLACE VIEW mft.v_database_size AS
    SELECT 
        current_database() as database_name,
        pg_size_pretty(pg_database_size(current_database())) as database_size,
        pg_size_pretty(pg_total_relation_size('mft.trades')) as trades_size,
        pg_size_pretty(pg_total_relation_size('mft.orders')) as orders_size,
        pg_size_pretty(pg_total_relation_size('mft.positions')) as positions_size,
        pg_size_pretty(pg_total_relation_size('mft.audit_log')) as audit_log_size;
    
    -- View for slow queries (if pg_stat_statements is enabled)
    CREATE OR REPLACE VIEW mft.v_slow_queries AS
    SELECT 
        queryid,
        LEFT(query, 100) as query_preview,
        calls,
        round(total_exec_time::numeric, 2) as total_time_ms,
        round(mean_exec_time::numeric, 2) as avg_time_ms,
        round(max_exec_time::numeric, 2) as max_time_ms,
        rows
    FROM pg_stat_statements
    WHERE mean_exec_time > 100  -- queries averaging > 100ms
    ORDER BY mean_exec_time DESC
    LIMIT 20;
    
    -- Grant access to monitoring views
    GRANT SELECT ON mft.v_replication_status TO mft_user;
    GRANT SELECT ON mft.v_database_size TO mft_user;

EOSQL

echo "=== PostgreSQL Primary Initialization Complete ==="
echo "Database: ${POSTGRES_DB:-mft_trading}"
echo "Replication slot: standby_slot"
echo "Application user: mft_user"
