# Protein Preparer Service Docker Image
# Requires chemistry libraries for protein processing
#
# Build with: docker build -f docker/protein_preparer.Dockerfile -t mcp-protein-preparer:latest .
# Run with: docker run -p 8003:8003 -v ./cache:/app/cache mcp-protein-preparer:latest

ARG BASE_TAG=latest
FROM mcp-docking-base:${BASE_TAG}

# The system libraries this image's wheels link and do not bundle (RDKit's drawing code and
# Open Babel: X11, Xext, Xrender; expat). `ldd` over site-packages lists them.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libx11-6 \
    libxext6 \
    libxrender1 \
    libexpat1 \
    && rm -rf /var/lib/apt/lists/*

# This image's extras on top of the base, from its hashed lock.
COPY requirements/protein-preparer.txt /app/requirements/protein-preparer.txt
RUN pip install --require-hashes -r /app/requirements/protein-preparer.txt
# Fail the build when a native extension cannot load.
RUN python -c "from rdkit.Chem import AllChem, Draw; import meeko, gemmi, pdb2pqr, propka"

LABEL service="protein_preparer"
LABEL port="8003"

# Copy service code
COPY services/protein_preparer/ /app/services/protein_preparer/
COPY services/__init__.py /app/services/__init__.py

# Set working directory
WORKDIR /app

# Expose service port
EXPOSE 8003

# Health check for this specific service
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8003/health || exit 1

# No further root-level setup needed after this point -- run as the
# non-root user created in base.Dockerfile.
USER appuser

# Run the server
CMD ["python", "-m", "services.protein_preparer.server", "--host", "0.0.0.0", "--port", "8003"]
