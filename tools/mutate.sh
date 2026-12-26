#!/usr/bin/env bash
# Mutation testing (mutmut, from the hashed requirements/tools.txt) on the given files, in a
# throwaway container: mutmut 3 needs
# fork(), so it does not run on the Windows host. The repository is mounted read-only and copied
# inside the container, so nothing is written to the working tree.
#
#   tools/mutate.sh [--tag TAG] [--tier NAME] [--acceptance ID]... <file> [<file> ...]
#
# Runs in mcp-docking-base-test:<TAG> (default latest; `./docker_build.sh --test` builds it) with
# the dev lock installed, against the host tier (tests/, acceptance excluded). Prints mutmut's summary and every surviving mutant's diff.
#
# --tier gui|chemistry|receptor runs in that tier's test image against that tier's test files,
# so a mutant only its library can reach is tried; --acceptance ID, repeatable, adds that stage's
# spec folders to the tests. Both come from tools/tiers.py through tools/mutation.py, which is
# the one place that knows what a tier or a stage runs.
set -euo pipefail
TAG=latest
TIER=""
acceptance=()
while [ $# -gt 0 ]; do
    case "$1" in
        --tag) TAG="$2"; shift 2;;
        --tier) TIER="$2"; shift 2;;
        --acceptance) acceptance+=(--acceptance "$2"); shift 2;;
        *) break;;
    esac
done
[ $# -gt 0 ] || { echo "usage: tools/mutate.sh [--tag TAG] [--tier NAME] [--acceptance ID]... <file>..." >&2; exit 2; }
cd "$(dirname "$0")/.."
# One call, so the image and the tests of a tier or a stage are read from tools/tiers.py and the
# repository's own spec folders: the image on the first line, the plan as JSON on the second.
plan_out=$(python3 tools/mutation.py plan --tag "$TAG" ${TIER:+--tier "$TIER"} "${acceptance[@]+"${acceptance[@]}"}")
IMAGE=$(printf '%s\n' "$plan_out" | sed -n 1p)
PLAN=$(printf '%s\n' "$plan_out" | sed -n 2p)
# A service test image runs as its own unprivileged user and already holds the libraries its tier
# needs, so mutmut goes into that user's own site-packages and the host tier's dev tools are left
# out; the base test image runs as root and runs the host tier, which needs them.
if [ -n "$TIER" ]; then
    installs="pip install -q --user --root-user-action=ignore --require-hashes -r requirements/tools.txt
export PATH=\"\$HOME/.local/bin:\$PATH\""
else
    installs="pip install -q --root-user-action=ignore --require-hashes -r requirements/dev.txt
pip install -q --root-user-action=ignore --require-hashes -r requirements/tools.txt"
fi
# Leave out the spec folders of stages without a stage-<id>-start tag, as the host tier skips them
# (acceptance is ignored in pyproject.toml).
unstarted=""
for dir in tests/characterization/*/ tests/contract/*/ evals/*/; do
    [ -d "$dir" ] || continue
    id=$(basename "$dir")
    git rev-parse -q --verify "refs/tags/stage-$id-start" >/dev/null \
        || unstarted="$unstarted --exclude=./${dir%/}"
done

read -r -d '' script <<SCRIPT || true
set -e
# A service image runs as its own unprivileged user, which may not write at the root; mutmut
# needs a writable copy, because it rewrites the files it mutates.
work=\$(mktemp -d)
# Copy without the large ignored folders (reading them over a Docker Desktop bind mount takes hours)
# and without the files .gitignore keeps secrets in (the shared secret, LLM keys, the GUI's
# remembered key, key files): this container has a network. Only the tracked .env.example of the
# .env files comes along. .git comes too: spec tests ask git about the repository, and the spec
# gate reads its tags; its config loses any credential a checkout left there.
tar -C /src --exclude=./mutants --exclude=./orchestrator_output --exclude=./cache \
    --exclude=./demo_output --exclude='./.env*' --exclude=./ui_settings \
    --exclude='*.pem' --exclude='*.key' --exclude=./.claude/settings.local.json \
    --exclude='*/__pycache__'${unstarted} -cf - . | tar -C "\$work" -xf -
[ ! -f /src/.env.example ] || cp /src/.env.example "\$work/"
cd "\$work"
git config --unset-all http.extraheader 2>/dev/null || true
git config --remove-section credential 2>/dev/null || true
for remote in \$(git remote 2>/dev/null); do git remote remove "\$remote"; done
# The working tree is the host's checkout, whose line endings git converts (autocrlf), so a
# copied file compares equal to its committed text.
git config core.autocrlf true
# The paths and the plan arrive as this script's arguments, never as shell text.
python tools/mutation.py apply "\$PLAN" "\$@"
${installs}
export DOCKING_REPO_WRITE_GUARD=off
# mutmut stops early, non-zero, when no selected test covers any mutant. That is a result, not
# a failure: it leaves every mutant "not checked" for exactly the reason a checked one would be
# reported as "no tests", so the summary below says so, and a tier run can be compared with it.
uncovered=""
if ! mutmut run --max-children 4 > /tmp/run.log 2>&1; then
    grep -q "could not find any test case for any mutant" /tmp/run.log || { tail -40 /tmp/run.log; exit 1; }
    uncovered=1
    echo "no test of this selection covers these mutants"
fi
# Plain ASCII output (mutmut's progress line is emoji, which a Windows console cannot decode).
mutmut results --all true 2>/dev/null > /tmp/results.txt
echo "mutants: \$(wc -l < /tmp/results.txt)"
awk -F': ' '{print \$2}' /tmp/results.txt | sort | uniq -c | sed 's/^ */  /' > /tmp/summary.txt
[ -z "\$uncovered" ] || sed -i 's/not checked/no tests/' /tmp/summary.txt
cat /tmp/summary.txt
grep ': survived' /tmp/results.txt || true
for m in \$(mutmut results | awk -F: '/survived/ {print \$1}'); do mutmut show "\$m"; done
SCRIPT
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/src:ro" -e "PLAN=${PLAN}" "${IMAGE}" bash -c "$script" mutate "$@"
