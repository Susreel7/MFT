# MFT ML Engine - Dockerfile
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
    scikit-learn==1.3.2 \
    xgboost==2.0.2 \
    joblib==1.3.2 \
    onnxruntime==1.16.3

# Create models directory
RUN mkdir -p models

# Copy application files
COPY ml_engine.py .

# Expose port
EXPOSE 8007

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8007/health || exit 1

# Run
CMD ["python", "ml_engine.py"]

