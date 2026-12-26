#!/usr/bin/env bash
# Compile requirements/<lock>.in into requirements/<lock>.txt: every package pinned exactly, with
# sha256 hashes for every published file of that version and environment markers (--universal),
# so the same lock installs with `pip install --require-hashes` on Linux, macOS and Windows,
# amd64 and arm64. Runs uv in a throwaway container of the image below; writes only requirements/.
#
#   tools/lock_requirements.sh            # all locks
#   tools/lock_requirements.sh ui dev     # some
#   tools/lock_requirements.sh tools      # uv's own lock, which this script installs from
set -euo pipefail
# The image is pinned by the same digest docker/base.Dockerfile uses, and uv comes from the hashed
# tools lock: the script that compiles the locks is itself installed from one.
IMAGE=python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
cd "$(dirname "$0")/.."
locks=("$@")
[ ${#locks[@]} -gt 0 ] || locks=(base ligand-preparer protein-preparer ui dev test installer tools)
# base first: the others are constrained by it (-c base.txt); test after every lock it is
# constrained by.
script="pip install -q --root-user-action=ignore --require-hashes -r /repo/requirements/tools.txt"
script+=" && cd /repo/requirements"
for lock in "${locks[@]}"; do
  script+=" && uv pip compile --quiet --universal --python-version 3.12 --generate-hashes"
  script+=" --no-header --output-file ${lock}.txt ${lock}.in"
done
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/repo" -w /repo "$IMAGE" sh -c "$script"
echo "locked: ${locks[*]}"
