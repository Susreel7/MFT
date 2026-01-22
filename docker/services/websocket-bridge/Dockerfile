# MFT WebSocket Bridge Service
FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY websocket_bridge.py .

# Expose port
EXPOSE 8020

# Run
CMD ["python", "websocket_bridge.py"]

