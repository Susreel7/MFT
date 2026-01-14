# MFT Prediction Engine - Dockerfile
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
    onnxruntime==1.16.3 \
    joblib==1.3.2 \
    pyyaml==6.0.1 \
    xgboost==2.0.2 \
    scikit-learn==1.3.2

# Copy application
COPY prediction_engine.py .

# Create models directory
RUN mkdir -p models

# Expose port
EXPOSE 8004

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8004/health || exit 1

# Run
CMD ["python", "prediction_engine.py"]
