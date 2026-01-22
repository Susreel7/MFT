FROM python:3.11-slim

WORKDIR /app

# Install dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy service code (common is mounted via docker-compose volumes)
COPY backtest_engine.py .
COPY backtest_service.py .

# Create log directory
RUN mkdir -p /app/logs

# Expose port
EXPOSE 8013

# Health check
HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8013/health || exit 1

# Run service
CMD ["python", "backtest_service.py"]

