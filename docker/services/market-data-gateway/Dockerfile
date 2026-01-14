# =============================================================================
# MFT Trading System - Market Data Gateway Dockerfile
# =============================================================================
# Multi-stage build for C++ Market Data Gateway service
# =============================================================================

# -----------------------------------------------------------------------------
# Stage 1: Build environment
# -----------------------------------------------------------------------------
FROM ubuntu:22.04 AS builder

# Prevent interactive prompts
ENV DEBIAN_FRONTEND=noninteractive

# Install build dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    cmake \
    ninja-build \
    git \
    wget \
    curl \
    pkg-config \
    libssl-dev \
    libboost-all-dev \
    libhiredis-dev \
    && rm -rf /var/lib/apt/lists/*

# Install conan for dependency management (optional)
RUN pip3 install conan || true

# Set up working directory
WORKDIR /build

# Copy source code
COPY CMakeLists.txt ./
COPY conanfile.txt ./
COPY src/ ./src/
COPY third_party/ ./third_party/
COPY config/ ./config/

# Download dependencies if needed (cpp-httplib, nlohmann_json, spdlog)
RUN mkdir -p third_party/nlohmann && \
    wget -q https://github.com/nlohmann/json/releases/download/v3.11.2/json.hpp \
         -O third_party/nlohmann/json.hpp

RUN mkdir -p third_party/spdlog && \
    git clone --depth 1 --branch v1.12.0 \
        https://github.com/gabime/spdlog.git /tmp/spdlog && \
    cp -r /tmp/spdlog/include/spdlog third_party/spdlog/

# Configure and build
RUN cmake -B build -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_CXX_STANDARD=20 \
    -DBUILD_MARKET_DATA_GATEWAY=ON

RUN cmake --build build --target market_data_gateway -j$(nproc)

# -----------------------------------------------------------------------------
# Stage 2: Runtime environment
# -----------------------------------------------------------------------------
FROM ubuntu:22.04 AS runtime

# Install runtime dependencies
RUN apt-get update && apt-get install -y \
    ca-certificates \
    libssl3 \
    libboost-system1.74.0 \
    libboost-thread1.74.0 \
    libhiredis0.14 \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN groupadd -r mft && useradd -r -g mft mft

# Set up directories
WORKDIR /app
RUN mkdir -p /app/logs /app/config && \
    chown -R mft:mft /app

# Copy binary from builder
COPY --from=builder /build/build/bin/market_data_gateway /app/
COPY --from=builder /build/config/credentials.yaml.example /app/config/

# Set permissions
RUN chmod +x /app/market_data_gateway

# Switch to non-root user
USER mft

# Environment variables
ENV KITE_API_KEY=""
ENV KITE_ACCESS_TOKEN=""
ENV REDIS_HOST="redis-master"
ENV REDIS_PORT="6379"
ENV REDIS_PASSWORD=""
ENV API_PORT="8001"
ENV LOG_LEVEL="info"

# Expose API port
EXPOSE 8001

# Health check
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8001/health || exit 1

# Entry point
ENTRYPOINT ["/app/market_data_gateway"]
CMD ["-l", "info"]


