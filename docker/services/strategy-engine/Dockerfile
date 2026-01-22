# MFT Strategy Engine - Dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

# Install Python dependencies (including websockets for live console)
RUN pip install --no-cache-dir \
    fastapi==0.104.1 \
    "uvicorn[standard]==0.24.0" \
    redis==5.0.1 \
    numpy==1.26.2 \
    pyyaml==6.0.1 \
    requests==2.31.0 \
    websockets==12.0 \
    kiteconnect==5.0.1 \
    asyncpg==0.29.0

# Copy application files
COPY base_strategy.py .
COPY strategy_engine.py .
COPY momentum_breakout.py .
COPY range_trading.py .
COPY expiry_day.py .
COPY option_subscription_manager.py .
COPY scalping_strategy.py .
COPY console_ui.py .
COPY trade_persistence.py .

# Copy new strategies module
COPY strategies/ ./strategies/

# Expose port
EXPOSE 8005

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8005/health || exit 1

# Run
CMD ["python", "strategy_engine.py"]
