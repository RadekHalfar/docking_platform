# Moldina Runner Service Docker Image
# Copies the repository's prebuilt Moldina binary (Moldina/moldina; provenance in
# Moldina/README.md). It links only libstdc++, libgcc_s, libm and libc, which the base has.
#
# Build with: docker build -f docker/moldina_runner.Dockerfile -t mcp-moldina-runner:latest .
# Run with: docker run -p 8004:8004 -v ./cache:/app/cache mcp-moldina-runner:latest

ARG BASE_TAG=latest
FROM mcp-docking-base:${BASE_TAG}

LABEL service="moldina_runner"
LABEL port="8004"

# The prebuilt Linux binary from the repository
COPY Moldina/moldina /usr/local/bin/moldina
RUN chmod +x /usr/local/bin/moldina

# Fail the build when a library the binary links is missing, or when the binary does not run
RUN ! ldd /usr/local/bin/moldina | grep -q "not found" && moldina --help > /dev/null

# Copy service code
WORKDIR /app
COPY services/moldina_runner/ /app/services/moldina_runner/
COPY services/__init__.py /app/services/__init__.py

# Set Moldina path environment variable
ENV MOLDINA_PATH=/usr/local/bin/moldina

# Expose service port
EXPOSE 8004

# Health check for this specific service
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8004/health || exit 1

# All root-level setup (copying and chmodding the Moldina binary) is
# above this point -- run the actual service as the non-root user created
# in base.Dockerfile. /usr/local/bin/moldina is root-owned but world-
# executable (chmod +x above), so appuser can still run it.
USER appuser

# Run the server with Moldina path
CMD ["python", "-m", "services.moldina_runner.server", \
     "--host", "0.0.0.0", \
     "--port", "8004", \
     "--moldina-path", "/usr/local/bin/moldina"]
