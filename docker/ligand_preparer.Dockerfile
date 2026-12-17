# Ligand Preparer Service Docker Image
# Requires RDKit and Meeko for ligand processing
#
# Build with: docker build -f docker/ligand_preparer.Dockerfile -t mcp-ligand-preparer:latest .
# Run with: docker run -p 8002:8002 -v ./cache:/app/cache mcp-ligand-preparer:latest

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
COPY requirements/ligand-preparer.txt /app/requirements/ligand-preparer.txt
RUN pip install --require-hashes -r /app/requirements/ligand-preparer.txt
# Fail the build when a native extension cannot load.
RUN python -c "from rdkit.Chem import AllChem, Draw; import meeko, gemmi, dimorphite_dl; from openbabel import openbabel"

LABEL service="ligand_preparer"
LABEL port="8002"

# Copy service code
COPY services/ligand_preparer/ /app/services/ligand_preparer/
COPY services/__init__.py /app/services/__init__.py

# Set working directory
WORKDIR /app

# Expose service port
EXPOSE 8002

# Health check for this specific service
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8002/health || exit 1

# No further root-level setup needed after this point -- run as the
# non-root user created in base.Dockerfile.
USER appuser

# Run the server
CMD ["python", "-m", "services.ligand_preparer.server", "--host", "0.0.0.0", "--port", "8002"]
