#!/bin/bash
# =============================================================================
# TimescaleDB Standby Initialization Script
# MFT Trading System
# =============================================================================

set -e

echo "=== TimescaleDB Standby Initialization ==="

PRIMARY_HOST="${POSTGRES_PRIMARY_HOST:-timescale-primary}"
PRIMARY_PORT="${POSTGRES_PRIMARY_PORT:-5432}"

# Wait for primary to be ready
echo "Waiting for primary at ${PRIMARY_HOST}:${PRIMARY_PORT}..."
until PGPASSWORD="${POSTGRES_REPLICATION_PASSWORD}" pg_isready -h "${PRIMARY_HOST}" -p "${PRIMARY_PORT}" -U "${POSTGRES_REPLICATION_USER}"; do
    echo "Primary not ready yet, waiting..."
    sleep 2
done

echo "Primary is ready!"
echo "=== TimescaleDB Standby Initialization Complete ==="
