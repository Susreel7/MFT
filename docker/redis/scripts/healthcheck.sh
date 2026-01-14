#!/bin/bash
# =============================================================================
# Redis Health Check Script
# MFT Trading System
# =============================================================================

set -e

REDIS_PASSWORD="${REDIS_PASSWORD:-}"
REDIS_PORT="${REDIS_PORT:-6379}"
SENTINEL_PORT="${SENTINEL_PORT:-26379}"
REDIS_MODE="${REDIS_MODE:-standalone}"

# Build auth argument
AUTH_ARG=""
if [ -n "$REDIS_PASSWORD" ]; then
    AUTH_ARG="-a $REDIS_PASSWORD"
fi

# Check based on mode
if [ "$REDIS_MODE" = "sentinel" ]; then
    # Sentinel health check
    response=$(redis-cli -p $SENTINEL_PORT ping 2>/dev/null)
    if [ "$response" = "PONG" ]; then
        echo "OK: Sentinel is healthy"
        exit 0
    else
        echo "CRITICAL: Sentinel not responding"
        exit 1
    fi
else
    # Redis server health check
    response=$(redis-cli $AUTH_ARG -p $REDIS_PORT ping 2>/dev/null)
    if [ "$response" = "PONG" ]; then
        # Additional check: verify we can get/set
        redis-cli $AUTH_ARG -p $REDIS_PORT set health:check "$(date +%s)" EX 60 > /dev/null 2>&1
        echo "OK: Redis is healthy"
        exit 0
    else
        echo "CRITICAL: Redis not responding"
        exit 1
    fi
fi

