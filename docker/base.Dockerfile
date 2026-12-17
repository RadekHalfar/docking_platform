# Base Docker image for MCP Docking System services
# Python and the shared core (requirements/base.txt); no chemistry, no UI packages.
#
# Build with: docker build -f docker/base.Dockerfile -t mcp-docking-base:latest .

# python:3.12-slim, pinned by its multi-arch index digest (resolved 2026-12-17). To move it:
#   docker buildx imagetools inspect python:3.12-slim   (the Digest line)
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

LABEL maintainer="MCP Docking System"
LABEL description="Base image with Python and scientific computing libraries"

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DEBIAN_FRONTEND=noninteractive

# Install system dependencies required by scientific libraries
RUN apt-get update && apt-get install -y --no-install-recommends \
    # Build tools
    gcc \
    g++ \
    make \
    cmake \
    # Required for RDKit and chemistry libraries
    libboost-all-dev \
    libcairo2-dev \
    libeigen3-dev \
    # Required for OpenBabel
    libxml2-dev \
    zlib1g-dev \
    # Utilities
    curl \
    wget \
    git \
    && rm -rf /var/lib/apt/lists/*

# Create application directory
WORKDIR /app

# The shared core only, from its hashed lock; each service image installs its own extras.
COPY requirements/base.txt /app/requirements/base.txt
RUN pip install --require-hashes -r /app/requirements/base.txt

# Copy common modules
COPY common/ /app/common/

# The orchestrator_output and demo_output mount points exist in the image, owned by appuser, so a
# fresh named volume mounted there (a throwaway stack, docker/compose.harness.yml) is writable
# by the services; a bind mount replaces them as before.
# Non-root user for services that don't need extra root-level setup after
# this point. Not switched to by default here -- a derived image that needs
# its own root-level apt-get/conda installs can do them first; services
# opt in with `USER appuser` near the end of their own Dockerfile.
# Root still bypasses these permission bits entirely, so tightening 777 to
# 755 (owned by appuser) doesn't affect images that stay root -- it only
# stops it being world-writable for images that switch to appuser.
RUN useradd --uid 1000 --create-home --shell /usr/sbin/nologin appuser && \
    mkdir -p /app/cache /app/data /app/output /app/orchestrator_output /app/demo_output && \
    chown -R appuser:appuser /app/cache /app/data /app/output /app/orchestrator_output /app/demo_output && \
    chmod -R 755 /app/cache /app/data /app/output /app/orchestrator_output /app/demo_output

# Health check disabled in base image; each service image or compose stanza provides its own.
HEALTHCHECK NONE

# Default command (override in service-specific images)
CMD ["python", "-m", "flask", "run"]
