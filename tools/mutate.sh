#!/usr/bin/env bash
# Mutation testing (mutmut 3.9.0) on the given files, in a throwaway container: mutmut 3 needs
# fork(), so it does not run on the Windows host. The repository is mounted read-only and copied
# inside the container, so nothing is written to the working tree.
#
#   tools/mutate.sh [--tag TAG] <file> [<file> ...]      # e.g. common/http_retry.py
#
# Runs in mcp-docking-base-test:<TAG> (default latest; `./docker_build.sh --test` builds it) with
# the dev lock installed, against the host tier (tests/, acceptance excluded). Prints mutmut's summary and every surviving mutant's diff.
set -euo pipefail
MUTMUT_VERSION=3.9.0
TAG=latest
if [ "${1:-}" = "--tag" ]; then TAG="$2"; shift 2; fi
[ $# -gt 0 ] || { echo "usage: tools/mutate.sh [--tag TAG] <file>..." >&2; exit 2; }
cd "$(dirname "$0")/.."
# The copy has no .git, so the playbook's spec gate cannot see which stages have started and would
# run every stage's spec tests. Leave out the spec folders of stages without a stage-<id>-start
# tag, as the host tier skips them (acceptance is ignored in pyproject.toml).
unstarted=""
for dir in tests/characterization/*/ tests/contract/*/ evals/*/; do
    [ -d "$dir" ] || continue
    id=$(basename "$dir")
    git rev-parse -q --verify "refs/tags/stage-$id-start" >/dev/null \
        || unstarted="$unstarted --exclude=./${dir%/}"
done

read -r -d '' script <<SCRIPT || true
set -e
mkdir /work
# Copy without the large ignored folders (reading them over a Docker Desktop bind mount takes hours)
# and without the files holding the shared secret and LLM keys: this container has a network.
tar -C /src --exclude=./.git --exclude=./mutants --exclude=./orchestrator_output --exclude=./cache \
    --exclude=./demo_output --exclude=./.env --exclude=./ui_settings \
    --exclude='*/__pycache__'${unstarted} -cf - . | tar -C /work -xf -
cd /work
# The paths arrive as this script's arguments, never as shell text, and are written as a TOML list.
python -c 'import json, pathlib, re, sys; p = pathlib.Path("pyproject.toml"); p.write_text(re.sub(r"(?m)^paths_to_mutate = .*\$", lambda m: "paths_to_mutate = " + json.dumps(sys.argv[1:]), p.read_text()))' "\$@"
pip install -q --root-user-action=ignore --require-hashes -r requirements/dev.txt
pip install -q --root-user-action=ignore mutmut==${MUTMUT_VERSION}
export DOCKING_REPO_WRITE_GUARD=off
mutmut run --max-children 4 > /tmp/run.log 2>&1 || { tail -40 /tmp/run.log; exit 1; }
# Plain ASCII output (mutmut's progress line is emoji, which a Windows console cannot decode).
mutmut results --all true 2>/dev/null > /tmp/results.txt
echo "mutants: \$(wc -l < /tmp/results.txt)"
awk -F': ' '{print \$2}' /tmp/results.txt | sort | uniq -c | sed 's/^ */  /'
grep ': survived' /tmp/results.txt || true
for m in \$(mutmut results | awk -F: '/survived/ {print \$1}'); do mutmut show "\$m"; done
SCRIPT
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/src:ro" "mcp-docking-base-test:${TAG}" bash -c "$script" mutate "$@"
