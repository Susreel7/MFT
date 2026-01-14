#!/bin/bash
# =============================================================================
# Pgpool-II Online Recovery Script (1st Stage)
# MFT Trading System
# =============================================================================
# This script performs online recovery of a failed node
# Called when a node needs to be brought back as standby
#
# Arguments:
#   $1 = Primary node hostname
#   $2 = Primary node port
#   $3 = Recovering node hostname
#   $4 = Recovering node database directory
#   $5 = Recovering node port
# =============================================================================

set -e

PRIMARY_HOST=$1
PRIMARY_PORT=$2
RECOVERY_HOST=$3
RECOVERY_PGDATA=$4
RECOVERY_PORT=$5

# Configuration
PGPOOL_LOG="/var/log/pgpool/recovery.log"
PG_REPLICATION_USER="${PG_REPLICATION_USER:-replicator}"
PG_REPLICATION_PASSWORD="${PG_REPLICATION_PASSWORD:-repl_password}"

# Logging function
log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$PGPOOL_LOG"
}

log "=========================================="
log "ONLINE RECOVERY - STAGE 1"
log "=========================================="
log "Primary: $PRIMARY_HOST:$PRIMARY_PORT"
log "Recovery Target: $RECOVERY_HOST:$RECOVERY_PORT"
log "Recovery PGDATA: $RECOVERY_PGDATA"
log "=========================================="

# Verify primary is accessible
if ! pg_isready -h "$PRIMARY_HOST" -p "$PRIMARY_PORT" -q; then
    log "ERROR: Primary node is not accessible"
    exit 1
fi

# Check if primary is actually a primary (not in recovery)
IS_PRIMARY=$(PGPASSWORD="$PG_REPLICATION_PASSWORD" psql -h "$PRIMARY_HOST" -p "$PRIMARY_PORT" -U "$PG_REPLICATION_USER" -d postgres -t -c "SELECT NOT pg_is_in_recovery();" | tr -d ' ')

if [ "$IS_PRIMARY" != "t" ]; then
    log "ERROR: $PRIMARY_HOST is not the primary node"
    exit 1
fi

log "Primary node verified."

# Create replication slot if not exists
log "Ensuring replication slot exists..."
PGPASSWORD="$PG_REPLICATION_PASSWORD" psql -h "$PRIMARY_HOST" -p "$PRIMARY_PORT" -U "$PG_REPLICATION_USER" -d postgres -c "
    SELECT pg_create_physical_replication_slot('standby_${RECOVERY_HOST//-/_}_slot', true)
    WHERE NOT EXISTS (SELECT FROM pg_replication_slots WHERE slot_name = 'standby_${RECOVERY_HOST//-/_}_slot');
" 2>&1 | tee -a "$PGPOOL_LOG" || log "Slot may already exist"

# Stage 1 complete - stage 2 would be the actual pg_basebackup
# In our setup, the standby initialization handles this

log "=========================================="
log "ONLINE RECOVERY - STAGE 1 COMPLETED"
log "=========================================="
log "Ready for base backup on $RECOVERY_HOST"

exit 0

