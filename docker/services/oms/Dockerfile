FROM python:3.11-slim

WORKDIR /app

# Install curl for health checks
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

# Copy service code
COPY oms_service.py .

# Create log directory
RUN mkdir -p /app/logs

# Environment variables
ENV OMS_HOST=0.0.0.0
ENV OMS_PORT=8008
ENV EXECUTION_MODE=paper
ENV LOG_LEVEL=INFO

# Expose port
EXPOSE 8008

# Health check
HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8008/health || exit 1

# Run service
CMD ["python", "-u", "oms_service.py"]
