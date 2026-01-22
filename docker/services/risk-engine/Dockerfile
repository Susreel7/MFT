# MFT Risk Engine Service
FROM python:3.11-slim

WORKDIR /app

# Install curl for healthcheck
RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY *.py ./

# Create config directory
RUN mkdir -p /app/config

# Environment
ENV PYTHONUNBUFFERED=1
ENV REDIS_HOST=redis-master
ENV REDIS_PORT=6379
ENV PORT=8007
ENV TELEGRAM_ENABLED=false
# Admin credentials - MUST override these in production via env vars or secrets
ENV ADMIN_USERNAME=${ADMIN_USERNAME:-admin}
ENV ADMIN_PASSWORD=${ADMIN_PASSWORD:-}

# Expose main port
EXPOSE 8007

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8007/health || exit 1

# Run unified risk engine service
CMD ["python", "risk_engine.py"]

