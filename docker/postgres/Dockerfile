# =============================================================================
# PostgreSQL Dockerfile for MFT Trading System
# Base: postgres:15-alpine with replication support
# =============================================================================

FROM postgres:15-alpine

LABEL maintainer="MFT Trading System"
LABEL description="PostgreSQL 15 with streaming replication for MFT"

# Install additional tools
RUN apk add --no-cache \
    bash \
    curl \
    jq \
    pgbackrest \
    && rm -rf /var/cache/apk/*

# Create directories
RUN mkdir -p /var/lib/postgresql/archive \
    && mkdir -p /var/log/postgresql \
    && mkdir -p /scripts \
    && chown -R postgres:postgres /var/lib/postgresql/archive \
    && chown -R postgres:postgres /var/log/postgresql \
    && chown -R postgres:postgres /scripts

# Copy configuration files
COPY postgresql.conf /etc/postgresql/postgresql.conf
COPY pg_hba.conf /etc/postgresql/pg_hba.conf

# Copy initialization scripts
COPY primary/init-primary.sh /docker-entrypoint-initdb.d/01-init-primary.sh
COPY scripts/healthcheck.sh /scripts/healthcheck.sh
COPY scripts/promote.sh /scripts/promote.sh
COPY scripts/backup.sh /scripts/backup.sh

# Make scripts executable
RUN chmod +x /docker-entrypoint-initdb.d/*.sh \
    && chmod +x /scripts/*.sh

# Set ownership
RUN chown -R postgres:postgres /etc/postgresql

# Health check
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=3 \
    CMD /scripts/healthcheck.sh

# Expose PostgreSQL port
EXPOSE 5432

# Default command with custom config
CMD ["postgres", "-c", "config_file=/etc/postgresql/postgresql.conf", "-c", "hba_file=/etc/postgresql/pg_hba.conf"]

