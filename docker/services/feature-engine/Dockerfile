# =============================================================================
# MFT Feature Engine Service - Dockerfile
# =============================================================================
# High-performance feature calculation service
# Target: <100 μs per feature calculation
# =============================================================================

FROM python:3.11-slim

RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies with Numba for JIT compilation
# Added kiteconnect and pyyaml for option chain fetching
RUN pip install --no-cache-dir redis numpy orjson numba kiteconnect pyyaml

# Copy single clean service file
COPY feature_engine.py ./feature_engine.py

EXPOSE 8003

HEALTHCHECK --interval=10s --timeout=2s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8003/health || exit 1

CMD ["python", "-OO", "-u", "feature_engine.py"]
