#!/bin/bash
# =============================================================================
# TimescaleDB Backup Script
# MFT Trading System
# =============================================================================

set -e

BACKUP_DIR="${BACKUP_DIR:-/var/lib/postgresql/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_NAME="mft_timescale_backup_${TIMESTAMP}"

echo "=== Starting TimescaleDB Backup ==="
echo "Timestamp: ${TIMESTAMP}"
echo "Backup directory: ${BACKUP_DIR}"

# Create backup directory if not exists
mkdir -p "${BACKUP_DIR}"

# Perform base backup
pg_basebackup \
    -D "${BACKUP_DIR}/${BACKUP_NAME}" \
    -Ft -z -P \
    -U "${POSTGRES_USER:-mft_admin}" \
    --checkpoint=fast \
    --wal-method=stream

echo "Backup created: ${BACKUP_DIR}/${BACKUP_NAME}"

# Cleanup old backups
echo "Cleaning up backups older than ${RETENTION_DAYS} days..."
find "${BACKUP_DIR}" -name "mft_timescale_backup_*" -type d -mtime +${RETENTION_DAYS} -exec rm -rf {} \; 2>/dev/null || true

echo "=== TimescaleDB Backup Complete ==="

exit 0

