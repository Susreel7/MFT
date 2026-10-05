#!/bin/bash
# =============================================================================
# Pgpool-II Failover Script
# MFT Trading System
# =============================================================================
# This script is called by pgpool when a node fails
# 
# Arguments:
#   %d = Failed node ID
#   %h = Failed node hostname
#   %p = Failed node port
#   %D = Failed node database directory
#   %m = New primary node ID
#   %H = New primary node hostname
#   %M = Old primary node ID
#   %P = Old primary node port
#   %r = New primary node port
#   %R = New primary node database directory
#   %N = Old primary node hostname
#   %S = Old primary node port (same as %P)
# =============================================================================

set -e

# Arguments
FAILED_NODE_ID=$1
FAILED_NODE_HOST=$2
FAILED_NODE_PORT=$3
FAILED_NODE_PGDATA=$4
NEW_PRIMARY_NODE_ID=$5
NEW_PRIMARY_HOST=$6
OLD_PRIMARY_NODE_ID=$7
OLD_PRIMARY_PORT=$8
NEW_PRIMARY_PORT=$9
NEW_PRIMARY_PGDATA=${10}
OLD_PRIMARY_HOST=${11}
OLD_PRIMARY_PORT2=${12}

# Configuration
PGPOOL_LOG="/var/log/pgpool/failover.log"
ALERT_WEBHOOK="${ALERT_WEBHOOK:-}"
PG_REPLICATION_USER="${PG_REPLICATION_USER:-replicator}"

# Logging function
log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$PGPOOL_LOG"
}

log "=========================================="
log "FAILOVER TRIGGERED"
log "=========================================="
log "Failed Node ID: $FAILED_NODE_ID"
log "Failed Node Host: $FAILED_NODE_HOST"
log "Failed Node Port: $FAILED_NODE_PORT"
log "New Primary Node ID: $NEW_PRIMARY_NODE_ID"
log "New Primary Host: $NEW_PRIMARY_HOST"
log "Old Primary Node ID: $OLD_PRIMARY_NODE_ID"
log "=========================================="

# Check if failover is needed
if [ "$FAILED_NODE_ID" = "$NEW_PRIMARY_NODE_ID" ]; then
    log "Failed node is the same as new primary. No failover needed."
    exit 0
fi

# If old primary failed and we need to promote standby
if [ "$FAILED_NODE_ID" = "$OLD_PRIMARY_NODE_ID" ]; then
    log "Primary node failed. Promoting standby to primary..."
    
    # Promote standby to primary
    if [ -n "$NEW_PRIMARY_HOST" ]; then
        log "Promoting $NEW_PRIMARY_HOST to primary..."
        
        # Using pg_ctl promote via psql
        PGPASSWORD="${PG_REPLICATION_PASSWORD:-repl_password}" psql -h "$NEW_PRIMARY_HOST" -p "$NEW_PRIMARY_PORT" -U "$PG_REPLICATION_USER" -d postgres -c "SELECT pg_promote();" 2>&1 | tee -a "$PGPOOL_LOG" || {
            log "pg_promote() failed, trying alternative method..."
            
            # Alternative: touch trigger file (if configured)
            # ssh postgres@$NEW_PRIMARY_HOST "touch $NEW_PRIMARY_PGDATA/promote.trigger" 2>&1 | tee -a "$PGPOOL_LOG"
        }
        
        log "Standby promotion initiated."
        
        # Wait for promotion to complete
        sleep 5
        
        # Verify new primary is accepting writes
        for i in {1..30}; do
            if PGPASSWORD="${PG_REPLICATION_PASSWORD:-repl_password}" psql -h "$NEW_PRIMARY_HOST" -p "$NEW_PRIMARY_PORT" -U "$PG_REPLICATION_USER" -d postgres -c "SELECT pg_is_in_recovery();" 2>/dev/null | grep -q "f"; then
                log "New primary is accepting writes."
                break
            fi
            log "Waiting for promotion to complete... ($i/30)"
            sleep 2
        done
    else
        log "ERROR: No new primary host specified!"
        exit 1
    fi
else
    log "Standby node failed. Primary remains active."
    log "No promotion needed."
fi

# Send alert notification
if [ -n "$ALERT_WEBHOOK" ]; then
    log "Sending alert notification..."
    
    ALERT_PAYLOAD=$(cat <<EOF
{
    "event": "POSTGRESQL_FAILOVER",
    "timestamp": "$(date -Iseconds)",
    "failed_node": {
        "id": "$FAILED_NODE_ID",
        "host": "$FAILED_NODE_HOST",
        "port": "$FAILED_NODE_PORT"
    },
    "new_primary": {
        "id": "$NEW_PRIMARY_NODE_ID",
        "host": "$NEW_PRIMARY_HOST",
        "port": "$NEW_PRIMARY_PORT"
    },
    "severity": "CRITICAL",
    "message": "PostgreSQL failover completed. Failed node: $FAILED_NODE_HOST. New primary: $NEW_PRIMARY_HOST"
}
EOF
)
    
    curl -X POST -H "Content-Type: application/json" -d "$ALERT_PAYLOAD" "$ALERT_WEBHOOK" 2>&1 | tee -a "$PGPOOL_LOG" || log "Failed to send alert"
fi

# Log to audit system (if available)
if [ -n "$NEW_PRIMARY_HOST" ]; then
    PGPASSWORD="${PG_ADMIN_PASSWORD:-change_this_postgres_password}" psql -h "$NEW_PRIMARY_HOST" -p "$NEW_PRIMARY_PORT" -U "mft_admin" -d "mft_trading" -c "
        INSERT INTO mft.audit_log (event_type, action, event_data, created_at)
        VALUES (
            'FAILOVER',
            'postgresql_failover',
            '{\"failed_node\": \"$FAILED_NODE_HOST\", \"new_primary\": \"$NEW_PRIMARY_HOST\", \"timestamp\": \"$(date -Iseconds)\"}'::jsonb,
            NOW()
        );
    " 2>&1 | tee -a "$PGPOOL_LOG" || log "Failed to log to audit table"
fi

log "=========================================="
log "FAILOVER COMPLETED"
log "=========================================="

exit 0

