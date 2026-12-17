# Test image: a runtime image plus the test runner, for the image test tiers, compose's
# script-runner and tools/mutate.sh. Runtime images carry no pytest and no git; this overlay adds
# git and the hashed requirements/test.txt, which is constrained by every image lock, so it moves no
# package the runtime image pins.
#
# Build with (docker_build.sh --test / docker_build.ps1 -Test do this for every image they build):
#   docker build -f docker/test.Dockerfile --build-arg IMAGE=mcp-ligand-preparer:<tag> \
#       --build-arg RUN_AS=appuser -t mcp-ligand-preparer-test:<tag> .
# RUN_AS is the user the runtime image runs as (root for mcp-docking-base, appuser otherwise).

ARG IMAGE
FROM ${IMAGE}
ARG RUN_AS=appuser

USER root
# git: the host tier (script-runner, tools/mutate.sh) reads the repository's history.
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
COPY requirements/test.txt /app/requirements/test.txt
RUN pip install --no-cache-dir --require-hashes -r /app/requirements/test.txt
USER ${RUN_AS}
