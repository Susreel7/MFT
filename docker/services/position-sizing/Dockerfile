FROM python:3.11-slim

WORKDIR /app

# Install curl for health checks
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

# Copy service code
COPY position_sizing_service.py .

# Create log directory
RUN mkdir -p /app/logs

# Environment variables
ENV POSITION_HOST=0.0.0.0
ENV POSITION_PORT=8009
ENV RISK_PER_TRADE=0.01
ENV MAX_POSITION=50
ENV LOG_LEVEL=INFO

# Expose port
EXPOSE 8009

# Health check
HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8009/health || exit 1

# Run service
CMD ["python", "-u", "position_sizing_service.py"]
