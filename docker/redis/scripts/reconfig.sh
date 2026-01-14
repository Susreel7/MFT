#!/bin/bash
# =============================================================================
# Redis Sentinel Reconfig Script
# MFT Trading System
# =============================================================================
# Called by Sentinel after failover to notify clients of the new master
#
# Arguments:
#   $1 = Master name
#   $2 = Role (leader or observer)
#   $3 = State (start or end)
#   $4 = From IP
#   $5 = From port
#   $6 = To IP
#   $7 = To port
# =============================================================================

set -e

MASTER_NAME="$1"
ROLE="$2"
STATE="$3"
FROM_IP="$4"
FROM_PORT="$5"
TO_IP="$6"
TO_PORT="$7"

LOG_FILE="/var/log/redis/sentinel-reconfig.log"
ALERT_WEBHOOK="${ALERT_WEBHOOK:-}"

# Logging function
log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

log "=========================================="
log "SENTINEL RECONFIG EVENT"
log "=========================================="
log "Master: $MASTER_NAME"
log "Role: $ROLE"
log "State: $STATE"
log "From: $FROM_IP:$FROM_PORT"
log "To: $TO_IP:$TO_PORT"
log "=========================================="

# Only process if this is a failover completion (state=end)
if [ "$STATE" = "end" ]; then
    log "Failover completed successfully"
    log "New master: $TO_IP:$TO_PORT"
    
    # Send notification
    if [ -n "$ALERT_WEBHOOK" ]; then
        log "Sending failover notification..."
        
        PAYLOAD=$(cat <<EOF
{
    "event": "REDIS_FAILOVER_COMPLETE",
    "master_name": "$MASTER_NAME",
    "role": "$ROLE",
    "old_master": {
        "ip": "$FROM_IP",
        "port": "$FROM_PORT"
    },
    "new_master": {
        "ip": "$TO_IP",
        "port": "$TO_PORT"
    },
    "timestamp": "$(date -Iseconds)",
    "severity": "CRITICAL",
    "message": "Redis failover completed. New master: $TO_IP:$TO_PORT"
}
EOF
)
        
        curl -X POST \
            -H "Content-Type: application/json" \
            -d "$PAYLOAD" \
            "$ALERT_WEBHOOK" 2>&1 | tee -a "$LOG_FILE" || log "Failed to send webhook"
    fi
    
    # Update any local configuration files if needed
    # For example, update application config to point to new master
    
    log "Client applications should now connect to: $TO_IP:$TO_PORT"
    log "Or use Sentinel-aware clients for automatic discovery"
fi

log "Reconfig event processing complete"

exit 0

