#!/usr/bin/env bash
# Compile requirements/<lock>.in into requirements/<lock>.txt: every package pinned exactly, with
# sha256 hashes for every published file of that version and environment markers (--universal),
# so the same lock installs with `pip install --require-hashes` on Linux, macOS and Windows,
# amd64 and arm64. Runs uv in a throwaway python:3.12-slim container; writes only requirements/.
#
#   tools/lock_requirements.sh            # all locks
#   tools/lock_requirements.sh ui dev     # some
set -euo pipefail
UV_VERSION=0.13.10
cd "$(dirname "$0")/.."
locks=("$@")
[ ${#locks[@]} -gt 0 ] || locks=(base ligand-preparer protein-preparer ui dev test installer)
# base first: the others are constrained by it (-c base.txt); test after every lock it is
# constrained by.
script="pip install -q --root-user-action=ignore uv==${UV_VERSION} && cd /repo/requirements"
for lock in "${locks[@]}"; do
  script+=" && uv pip compile --quiet --universal --python-version 3.12 --generate-hashes"
  script+=" --no-header --output-file ${lock}.txt ${lock}.in"
done
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/repo" -w /repo python:3.12-slim sh -c "$script"
echo "locked: ${locks[*]}"
