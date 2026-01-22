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
COPY nse_scraper.py .
COPY economic_calendar.py .
COPY external_data_service.py .

# Create log directory
RUN mkdir -p /app/logs

# Expose port
EXPOSE 8012

# Health check
HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8012/health || exit 1

# Run service
CMD ["python", "external_data_service.py"]

