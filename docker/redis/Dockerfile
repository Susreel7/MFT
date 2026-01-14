# =============================================================================
# Redis Dockerfile for MFT Trading System
# Optimized for low-latency trading cache with Sentinel HA
# =============================================================================

FROM redis:7-alpine

LABEL maintainer="MFT Trading System"
LABEL description="Redis 7 with Sentinel HA support for MFT"

# Install additional tools
RUN apk add --no-cache \
    bash \
    curl \
    jq \
    procps \
    && rm -rf /var/cache/apk/*

# Create directories
RUN mkdir -p /var/log/redis \
    && mkdir -p /var/run/redis \
    && mkdir -p /scripts \
    && mkdir -p /data \
    && chown -R redis:redis /var/log/redis \
    && chown -R redis:redis /var/run/redis \
    && chown -R redis:redis /scripts \
    && chown -R redis:redis /data

# Copy scripts
COPY scripts/docker-entrypoint.sh /scripts/docker-entrypoint.sh
COPY scripts/healthcheck.sh /scripts/healthcheck.sh
COPY scripts/notify.sh /scripts/notify.sh
COPY scripts/reconfig.sh /scripts/reconfig.sh

# Make scripts executable
RUN chmod +x /scripts/*.sh

# Set proper permissions
RUN chown -R redis:redis /scripts

# Switch to redis user
USER redis

# Expose ports
# 6379 - Redis server
# 26379 - Sentinel
EXPOSE 6379 26379

# Health check
HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=3 \
    CMD /scripts/healthcheck.sh

# Default entrypoint
ENTRYPOINT ["/scripts/docker-entrypoint.sh"]
CMD ["redis-server"]

