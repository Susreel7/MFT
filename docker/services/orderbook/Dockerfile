# MFT OrderBook Service Dockerfile
# =================================

FROM python:3.10-slim-buster

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Install build dependencies for numba
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Set work directory
WORKDIR /app

# Copy and install requirements
COPY docker/services/orderbook/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy common modules
COPY config /app/config
COPY docker/services/common /app/common

# Copy application code
COPY docker/services/orderbook/orderbook_service.py .

# Expose port
EXPOSE 8011

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8011/health')" || exit 1

# Run the application
CMD ["uvicorn", "orderbook_service:app", "--host", "0.0.0.0", "--port", "8011"]
