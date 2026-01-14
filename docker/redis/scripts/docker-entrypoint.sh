#!/bin/bash
# =============================================================================
# Redis Docker Entrypoint Script
# MFT Trading System
# =============================================================================
# This script configures Redis with authentication and starts the server
# =============================================================================

set -e

# Configuration from environment
REDIS_PASSWORD="${REDIS_PASSWORD:-}"
REDIS_MASTER_HOST="${REDIS_MASTER_HOST:-redis-master}"
REDIS_MASTER_PORT="${REDIS_MASTER_PORT:-6379}"
REDIS_MODE="${REDIS_MODE:-standalone}"  # standalone, replica, sentinel

CONFIG_FILE="${CONFIG_FILE:-/usr/local/etc/redis/redis.conf}"

echo "=========================================="
echo "Redis Entrypoint"
echo "=========================================="
echo "Mode: $REDIS_MODE"
echo "Config: $CONFIG_FILE"

# Create a working copy of the config file
RUNTIME_CONFIG="/tmp/redis-runtime.conf"

if [ -f "$CONFIG_FILE" ]; then
    cp "$CONFIG_FILE" "$RUNTIME_CONFIG"
else
    echo "# Runtime generated config" > "$RUNTIME_CONFIG"
fi

# Add authentication if password is set
if [ -n "$REDIS_PASSWORD" ]; then
    echo "Setting up authentication..."
    
    # Add requirepass
    if ! grep -q "^requirepass" "$RUNTIME_CONFIG"; then
        echo "requirepass $REDIS_PASSWORD" >> "$RUNTIME_CONFIG"
    else
        sed -i "s/^requirepass.*/requirepass $REDIS_PASSWORD/" "$RUNTIME_CONFIG"
    fi
    
    # Add masterauth for replication
    if ! grep -q "^masterauth" "$RUNTIME_CONFIG"; then
        echo "masterauth $REDIS_PASSWORD" >> "$RUNTIME_CONFIG"
    else
        sed -i "s/^masterauth.*/masterauth $REDIS_PASSWORD/" "$RUNTIME_CONFIG"
    fi
fi

# Configure replica mode
if [ "$REDIS_MODE" = "replica" ]; then
    echo "Configuring as replica of $REDIS_MASTER_HOST:$REDIS_MASTER_PORT..."
    
    # Add replicaof directive
    if ! grep -q "^replicaof" "$RUNTIME_CONFIG"; then
        echo "replicaof $REDIS_MASTER_HOST $REDIS_MASTER_PORT" >> "$RUNTIME_CONFIG"
    else
        sed -i "s/^replicaof.*/replicaof $REDIS_MASTER_HOST $REDIS_MASTER_PORT/" "$RUNTIME_CONFIG"
    fi
fi

# Configure Sentinel mode
if [ "$REDIS_MODE" = "sentinel" ]; then
    echo "Configuring as Sentinel..."
    
    SENTINEL_CONFIG="/tmp/sentinel-runtime.conf"
    
    # Wait for master to be resolvable
    echo "Waiting for master $REDIS_MASTER_HOST to be resolvable..."
    until getent hosts "$REDIS_MASTER_HOST" > /dev/null 2>&1; do
        echo "  Waiting for DNS resolution of $REDIS_MASTER_HOST..."
        sleep 1
    done
    
    # Get the master IP address
    MASTER_IP=$(getent hosts "$REDIS_MASTER_HOST" | awk '{ print $1 }')
    echo "Master IP: $MASTER_IP"
    
    if [ -f "$CONFIG_FILE" ]; then
        cp "$CONFIG_FILE" "$SENTINEL_CONFIG"
        # Replace hostname with IP in sentinel monitor line
        sed -i "s/sentinel monitor mymaster redis-master/sentinel monitor mymaster $MASTER_IP/" "$SENTINEL_CONFIG"
    else
        echo "# Sentinel runtime config" > "$SENTINEL_CONFIG"
        echo "port 26379" >> "$SENTINEL_CONFIG"
        echo "sentinel monitor mymaster $MASTER_IP $REDIS_MASTER_PORT 2" >> "$SENTINEL_CONFIG"
        echo "sentinel down-after-milliseconds mymaster 5000" >> "$SENTINEL_CONFIG"
        echo "sentinel failover-timeout mymaster 60000" >> "$SENTINEL_CONFIG"
        echo "sentinel parallel-syncs mymaster 1" >> "$SENTINEL_CONFIG"
    fi
    
    # Add auth-pass if password is set
    if [ -n "$REDIS_PASSWORD" ]; then
        if ! grep -q "^sentinel auth-pass mymaster" "$SENTINEL_CONFIG"; then
            echo "sentinel auth-pass mymaster $REDIS_PASSWORD" >> "$SENTINEL_CONFIG"
        fi
    fi
    
    # Add notification script
    if [ -f "/scripts/notify.sh" ]; then
        echo "sentinel notification-script mymaster /scripts/notify.sh" >> "$SENTINEL_CONFIG"
    fi
    
    # Add reconfig script
    if [ -f "/scripts/reconfig.sh" ]; then
        echo "sentinel client-reconfig-script mymaster /scripts/reconfig.sh" >> "$SENTINEL_CONFIG"
    fi
    
    echo "Starting Redis Sentinel..."
    exec redis-sentinel "$SENTINEL_CONFIG"
fi

echo "Starting Redis Server..."
echo "=========================================="

# Start Redis with the runtime config
exec redis-server "$RUNTIME_CONFIG"

