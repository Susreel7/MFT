# MFT Simulator Engine - Dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
RUN pip install --no-cache-dir \
    fastapi==0.104.1 \
    uvicorn==0.24.0 \
    redis==5.0.1 \
    numpy==1.26.2 \
    pandas==2.1.3 \
    psycopg2-binary==2.9.9 \
    pyyaml==6.0.1 \
    aiohttp==3.9.1

# Copy strategies module (shared with strategy-engine)
COPY strategies/ ./strategies/

# Copy simulator files
COPY simulator_engine.py .

# Create reports directory
RUN mkdir -p /app/reports

# Expose port
EXPOSE 8006

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8006/health || exit 1

# Run
CMD ["python", "simulator_engine.py"]
