# =============================================================================
# TimescaleDB Dockerfile for MFT Trading System
# Optimized for time-series market data storage
# =============================================================================

FROM timescale/timescaledb:2.11.0-pg15

LABEL maintainer="MFT Trading System"
LABEL description="TimescaleDB 2.11 with PostgreSQL 15 for time-series data"

# Install additional tools
RUN apk add --no-cache \
    bash \
    curl \
    jq \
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

# Copy initialization scripts (run in alphabetical order)
COPY primary/init-primary.sh /docker-entrypoint-initdb.d/01-init-primary.sh
COPY primary/init-hypertables.sql /docker-entrypoint-initdb.d/02-init-hypertables.sql

# Copy utility scripts
COPY scripts/healthcheck.sh /scripts/healthcheck.sh
COPY scripts/promote.sh /scripts/promote.sh
COPY scripts/backup.sh /scripts/backup.sh

# Make scripts executable
RUN chmod +x /docker-entrypoint-initdb.d/*.sh \
    && chmod +x /scripts/*.sh 2>/dev/null || true

# Set ownership
RUN chown -R postgres:postgres /etc/postgresql \
    && chown -R postgres:postgres /docker-entrypoint-initdb.d

# Health check
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=3 \
    CMD /scripts/healthcheck.sh

# Expose PostgreSQL port
EXPOSE 5432

# Default command with custom config
CMD ["postgres", "-c", "config_file=/etc/postgresql/postgresql.conf", "-c", "hba_file=/etc/postgresql/pg_hba.conf"]

