#!/bin/bash
# =============================================================================
# Redis Sentinel Notification Script
# MFT Trading System
# =============================================================================
# Called by Sentinel on various events:
#   +sdown, -sdown, +odown, -odown, +switch-master, etc.
#
# Arguments:
#   $1 = Event type
#   $2 = Event description
# =============================================================================

set -e

EVENT_TYPE="$1"
EVENT_DESC="$2"

LOG_FILE="/var/log/redis/sentinel-events.log"
ALERT_WEBHOOK="${ALERT_WEBHOOK:-}"

# Logging function
log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

log "=========================================="
log "SENTINEL EVENT: $EVENT_TYPE"
log "Description: $EVENT_DESC"
log "=========================================="

# Determine severity based on event type
case "$EVENT_TYPE" in
    "+switch-master")
        SEVERITY="CRITICAL"
        MESSAGE="Redis master failover completed"
        ;;
    "+sdown")
        SEVERITY="WARNING"
        MESSAGE="Redis instance entered SDOWN (subjectively down)"
        ;;
    "+odown")
        SEVERITY="CRITICAL"
        MESSAGE="Redis instance entered ODOWN (objectively down)"
        ;;
    "-sdown")
        SEVERITY="INFO"
        MESSAGE="Redis instance recovered from SDOWN"
        ;;
    "-odown")
        SEVERITY="INFO"
        MESSAGE="Redis instance recovered from ODOWN"
        ;;
    "+failover-state-reconf-slaves")
        SEVERITY="WARNING"
        MESSAGE="Sentinel reconfiguring replicas after failover"
        ;;
    "+slave")
        SEVERITY="INFO"
        MESSAGE="New replica detected"
        ;;
    "-slave")
        SEVERITY="WARNING"
        MESSAGE="Replica removed"
        ;;
    "+sentinel")
        SEVERITY="INFO"
        MESSAGE="New Sentinel detected"
        ;;
    *)
        SEVERITY="INFO"
        MESSAGE="Sentinel event occurred"
        ;;
esac

log "Severity: $SEVERITY"
log "Message: $MESSAGE"

# Send webhook notification if configured
if [ -n "$ALERT_WEBHOOK" ]; then
    log "Sending alert to webhook..."
    
    PAYLOAD=$(cat <<EOF
{
    "event": "REDIS_SENTINEL_EVENT",
    "event_type": "$EVENT_TYPE",
    "severity": "$SEVERITY",
    "message": "$MESSAGE",
    "description": "$EVENT_DESC",
    "timestamp": "$(date -Iseconds)",
    "source": "redis-sentinel"
}
EOF
)
    
    curl -X POST \
        -H "Content-Type: application/json" \
        -d "$PAYLOAD" \
        "$ALERT_WEBHOOK" 2>&1 | tee -a "$LOG_FILE" || log "Failed to send webhook"
fi

# For critical events, also log to stderr
if [ "$SEVERITY" = "CRITICAL" ]; then
    echo "CRITICAL ALERT: $MESSAGE - $EVENT_DESC" >&2
fi

log "Event processing complete"

exit 0

