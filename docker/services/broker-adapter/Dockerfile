# MFT Broker Adapter Service Dockerfile
# =====================================

FROM python:3.10-slim-buster

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Set work directory
WORKDIR /app

# Install dependencies
COPY docker/services/broker-adapter/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy common modules
COPY config /app/config
COPY docker/services/common /app/common

# Copy application code
COPY docker/services/broker-adapter/broker_adapter_service.py .

# Expose port
EXPOSE 8010

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8010/health')" || exit 1

# Run the application
CMD ["uvicorn", "broker_adapter_service:app", "--host", "0.0.0.0", "--port", "8010"]
