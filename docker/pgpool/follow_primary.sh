#!/bin/bash
# =============================================================================
# Pgpool-II Follow Primary Script
# MFT Trading System
# =============================================================================
# This script is called when a standby needs to follow a new primary
# after failover
#
# Arguments:
#   %d = Node ID to follow
#   %h = Node hostname to follow
#   %p = Node port to follow  
#   %D = Node database directory
#   %m = New primary node ID
#   %H = New primary hostname
#   %M = Old primary node ID
#   %P = Old primary port
#   %r = New primary port
#   %R = New primary database directory
# =============================================================================

set -e

# Arguments
NODE_ID=$1
NODE_HOST=$2
NODE_PORT=$3
NODE_PGDATA=$4
NEW_PRIMARY_ID=$5
NEW_PRIMARY_HOST=$6
OLD_PRIMARY_ID=$7
OLD_PRIMARY_PORT=$8
NEW_PRIMARY_PORT=$9
NEW_PRIMARY_PGDATA=${10}

# Configuration
PGPOOL_LOG="/var/log/pgpool/follow_primary.log"
PG_REPLICATION_USER="${PG_REPLICATION_USER:-replicator}"
PG_REPLICATION_PASSWORD="${PG_REPLICATION_PASSWORD:-repl_password}"

# Logging function
log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$PGPOOL_LOG"
}

log "=========================================="
log "FOLLOW PRIMARY TRIGGERED"
log "=========================================="
log "Node to configure: $NODE_HOST (ID: $NODE_ID)"
log "New Primary: $NEW_PRIMARY_HOST (ID: $NEW_PRIMARY_ID)"
log "=========================================="

# Skip if this is the new primary
if [ "$NODE_ID" = "$NEW_PRIMARY_ID" ]; then
    log "This node is the new primary. Skipping follow_primary."
    exit 0
fi

# Check if node is accessible
if ! pg_isready -h "$NODE_HOST" -p "$NODE_PORT" -q 2>/dev/null; then
    log "Node $NODE_HOST is not accessible. Cannot configure as standby."
    exit 0
fi

# Check if node is already in recovery (standby mode)
IS_STANDBY=$(PGPASSWORD="$PG_REPLICATION_PASSWORD" psql -h "$NODE_HOST" -p "$NODE_PORT" -U "$PG_REPLICATION_USER" -d postgres -t -c "SELECT pg_is_in_recovery();" 2>/dev/null | tr -d ' ')

if [ "$IS_STANDBY" = "t" ]; then
    log "Node is already in standby mode. Updating primary connection..."
    
    # Update primary_conninfo to point to new primary
    # This requires PostgreSQL 12+ with ALTER SYSTEM support
    PGPASSWORD="$PG_REPLICATION_PASSWORD" psql -h "$NODE_HOST" -p "$NODE_PORT" -U "$PG_REPLICATION_USER" -d postgres -c "
        ALTER SYSTEM SET primary_conninfo = 'host=$NEW_PRIMARY_HOST port=$NEW_PRIMARY_PORT user=$PG_REPLICATION_USER password=$PG_REPLICATION_PASSWORD application_name=standby';
    " 2>&1 | tee -a "$PGPOOL_LOG" || log "Failed to update primary_conninfo"
    
    # Reload configuration
    PGPASSWORD="$PG_REPLICATION_PASSWORD" psql -h "$NODE_HOST" -p "$NODE_PORT" -U "$PG_REPLICATION_USER" -d postgres -c "SELECT pg_reload_conf();" 2>&1 | tee -a "$PGPOOL_LOG" || log "Failed to reload config"
    
    log "Standby reconfigured to follow new primary: $NEW_PRIMARY_HOST"
else
    log "Node is not in standby mode. Manual intervention may be required."
    log "To convert this node to standby:"
    log "  1. Stop PostgreSQL on $NODE_HOST"
    log "  2. Clear data directory"
    log "  3. Run pg_basebackup from $NEW_PRIMARY_HOST"
    log "  4. Configure as standby"
    log "  5. Start PostgreSQL"
fi

log "=========================================="
log "FOLLOW PRIMARY COMPLETED"
log "=========================================="

exit 0

