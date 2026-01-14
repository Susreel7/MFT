# =============================================================================
# MFT Trading System - Order Book Service Dockerfile
# =============================================================================
# Multi-stage build for optimized production image
# =============================================================================

# -----------------------------------------------------------------------------
# Stage 1: Build Environment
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
    libpq-dev \
    libpqxx-dev \
    python3-pip \
    && rm -rf /var/lib/apt/lists/*

# Install Conan for dependency management
RUN pip3 install conan

# Set up Conan profile
RUN conan profile detect

# Create build directory
WORKDIR /build

# Copy source code
COPY CMakeLists.txt conanfile.txt ./
COPY src/ ./src/
COPY config/ ./config/

# Install dependencies via Conan
RUN conan install . --output-folder=build --build=missing -s build_type=Release || true

# Build the service
ARG BUILD_TYPE=Release

RUN cmake -B build \
    -DCMAKE_BUILD_TYPE=${BUILD_TYPE} \
    -DCMAKE_CXX_STANDARD=20 \
    -DCMAKE_CXX_FLAGS="-O3 -march=native -DNDEBUG" \
    -G Ninja \
    && cmake --build build --target orderbook_service -j$(nproc)

# -----------------------------------------------------------------------------
# Stage 2: Runtime Environment
# -----------------------------------------------------------------------------
FROM ubuntu:22.04 AS runtime

# Prevent interactive prompts
ENV DEBIAN_FRONTEND=noninteractive

# Install runtime dependencies
RUN apt-get update && apt-get install -y \
    libssl3 \
    libboost-system1.74.0 \
    libboost-thread1.74.0 \
    libhiredis0.14 \
    libpq5 \
    libpqxx-6.4 \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean

# Create non-root user for security
RUN groupadd -r mft && useradd -r -g mft mft

# Create directories
RUN mkdir -p /app/bin /app/config /var/log/mft \
    && chown -R mft:mft /app /var/log/mft

# Copy built binary
COPY --from=builder /build/build/orderbook_service /app/bin/

# Copy config files
COPY --from=builder /build/config/ /app/config/

# Set working directory
WORKDIR /app

# Switch to non-root user
USER mft

# Environment variables
ENV PATH="/app/bin:${PATH}"

# HTTP port
EXPOSE 8002

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8002/health || exit 1

# Entry point
ENTRYPOINT ["orderbook_service"]

# Default command (can be overridden)
CMD []

# Labels
LABEL maintainer="MFT Trading System"
LABEL version="1.0"
LABEL description="High-performance Order Book Service for MFT"

