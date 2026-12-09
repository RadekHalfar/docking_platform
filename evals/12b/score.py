"""Scoring for Stage 12b's co-dock phrasing eval set (EC11).

The cases and the pass threshold live in ``cases.json``; this module grades one parse per
case and says whether the set passed. It can also run the set itself against the model
``cases.json`` names (MetaCentrum's ``gemma4``) and print the table:

    python3 evals/12b/score.py                      # the model and endpoint cases.json names
    python3 evals/12b/score.py --model gemma3:1b --endpoint http://localhost:11434

The MetaCentrum token comes from ``METACENTRUM_API_KEY``, else from ``LLM_API_KEY`` when
``LLM_PROVIDER`` is ``metacentrum`` -- the process environment first, then the repository's
``.env``. The token is never printed.

Exit code 0 when the set reached its threshold, 1 when it did not, 2 when the model could not
be reached or no token was found (nothing was measured). Never a paid provider: the endpoint
must be the MetaCentrum gateway (free for academic users) or a local model server (Q7).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional
from urllib.parse import urlsplit

CASES_FILE = Path(__file__).with_name("cases.json")
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "host.docker.internal", "ollama"}
# The e-INFRA CZ hosted gateway: free for academic users, so the set may reach it. Every
# other remote host (OpenAI, Anthropic, any other cloud) is refused.
METACENTRUM_HOSTS = {"llm.ai.e-infra.cz"}
# The read timeout this set asks for, so a cold model load cannot turn it into a skip.
READ_TIMEOUT_SECONDS = 180.0


def load(path: Path = CASES_FILE) -> Dict[str, Any]:
    """The committed eval set: its cases, model and threshold."""
    return json.loads(path.read_text(encoding="utf-8"))


def multiplicity(ligand_ids: Any) -> Counter:
    """How many times each ligand is named, case- and space-insensitively."""
    entries = ligand_ids if isinstance(ligand_ids, (list, tuple)) else []
    return Counter(" ".join(str(entry).split()).casefold() for entry in entries)


def grade(
    case: Mapping[str, Any],
    parsed: Optional[Mapping[str, Any]],
    error: Optional[str] = None,
) -> Dict[str, Any]:
    """One case's verdict: both halves must be right for ``passed``.

    *parsed* is the ``parameters`` dict the parser produced (None when the call failed).
    An absent ``co_dock`` counts as false, which is what the runner then does. *error* records
    a call that never answered (a timeout, a transport failure): such a case is not a verdict
    on the prompt, and :func:`errored` finds it so the run can be called inconclusive.
    """
    parameters = parsed if isinstance(parsed, Mapping) else {}
    got_ligands = parameters.get("ligand_ids")
    got_co_dock = parameters.get("co_dock")
    ligand_ids_ok = multiplicity(got_ligands) == multiplicity(case["ligand_ids"])
    co_dock_ok = bool(got_co_dock) == bool(case["co_dock"])
    return {
        "id": case["id"],
        "request": case["request"],
        "ligand_ids_ok": ligand_ids_ok,
        "co_dock_ok": co_dock_ok,
        "passed": bool(ligand_ids_ok and co_dock_ok),
        "expected_ligand_ids": list(case["ligand_ids"]),
        "expected_co_dock": bool(case["co_dock"]),
        "got_ligand_ids": got_ligands,
        "got_co_dock": got_co_dock,
        "error": error,
    }


def passed(grades: Iterable[Mapping[str, Any]], threshold: int) -> bool:
    """Whether the set reached its threshold."""
    return sum(1 for grade_ in grades if grade_["passed"]) >= threshold


def failures(grades: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    return [grade_ for grade_ in grades if not grade_["passed"]]


def errored(grades: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    """The cases whose parse never answered: nothing was measured for them."""
    return [grade_ for grade_ in grades if grade_.get("error")]


def report(grades: List[Mapping[str, Any]], threshold: int) -> str:
    """One line per case, then the score against the threshold."""
    lines = []
    for grade_ in grades:
        mark = "pass" if grade_["passed"] else ("none" if grade_.get("error") else "FAIL")
        lines.append(
            f"{mark} {grade_['id']:<28} ligand_ids={grade_['got_ligand_ids']!r} "
            f"(expected {grade_['expected_ligand_ids']!r}) "
            f"co_dock={grade_['got_co_dock']!r} (expected {grade_['expected_co_dock']!r})"
            + (f" [no answer: {grade_['error']}]" if grade_.get("error") else "")
        )
    score = sum(1 for grade_ in grades if grade_["passed"])
    lines.append(f"score {score}/{len(grades)}, threshold {threshold}")
    return "\n".join(lines)


def _host(endpoint: str) -> str:
    return (urlsplit(endpoint).hostname or "").lower()


def _is_local(endpoint: str) -> bool:
    return _host(endpoint) in LOCAL_HOSTS


def _is_metacentrum(endpoint: str) -> bool:
    return _host(endpoint) in METACENTRUM_HOSTS and urlsplit(endpoint).scheme == "https"


def is_allowed(endpoint: str) -> bool:
    """Whether this set may call *endpoint*: the MetaCentrum gateway or a local server only."""
    return _is_metacentrum(endpoint) or _is_local(endpoint)


class NoToken(RuntimeError):
    """No MetaCentrum token in the environment: nothing can be measured."""


def _dotenv(path: Path = ENV_FILE) -> Dict[str, str]:
    """The ``KEY=VALUE`` lines of the repository's ``.env`` (ignored by git), if it exists."""
    values: Dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        values[key] = value.strip().strip("\"'")
    return values


def metacentrum_token(environ: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """The MetaCentrum token, or None: ``METACENTRUM_API_KEY``, else ``LLM_API_KEY`` when
    ``LLM_PROVIDER`` is ``metacentrum``; the process environment first, then ``.env``.

    The value is returned, never printed or put into a message.
    """
    sources = [environ] if environ is not None else [os.environ, _dotenv()]
    for source in sources:
        token = (source.get("METACENTRUM_API_KEY") or "").strip()
        if token:
            return token
        if (source.get("LLM_PROVIDER") or "").strip().lower() == "metacentrum":
            token = (source.get("LLM_API_KEY") or "").strip()
            if token:
                return token
    return None


def client_for(
    endpoint: str,
    model: str,
    read_timeout: Optional[float] = None,
    api_key: Optional[str] = None,
):
    """The client this set uses, with its own read timeout.

    The MetaCentrum gateway gets the MetaCentrum adapter with the token from
    :func:`metacentrum_token` (or *api_key*); a local server gets the Ollama adapter. Any other
    endpoint is refused, so the set never reaches a provider that charges. The read timeout is
    the one ``cases.json`` records (``read_timeout_seconds``), not the adapter's default.
    """
    if not is_allowed(endpoint):
        raise ValueError(
            f"{endpoint} is neither the MetaCentrum gateway nor a local model server; "
            "this eval set never pays"
        )
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from services.llm_orchestrator.llm_factory import create_llm_client

    if _is_metacentrum(endpoint):
        token = api_key or metacentrum_token()
        if not token:
            raise NoToken(
                "no MetaCentrum token: set METACENTRUM_API_KEY, or LLM_API_KEY with "
                "LLM_PROVIDER=metacentrum"
            )
        client = create_llm_client("metacentrum", "", model, api_key=token, base_url=endpoint)
    else:
        client = create_llm_client("ollama", endpoint, model)
    client.timeout = float(read_timeout if read_timeout is not None else READ_TIMEOUT_SECONDS)
    return client


def run(
    endpoint: str,
    model: str,
    cases: List[Mapping[str, Any]],
    read_timeout: Optional[float] = None,
) -> List[Mapping[str, Any]]:
    """Parse every case's request with the model at *endpoint* and grade each one.

    One ``generate`` call per case, against the MetaCentrum gateway or a local server only.
    """
    client = client_for(endpoint, model, read_timeout)
    from services.llm_orchestrator.llm_base import LLMError
    from services.llm_orchestrator.workflow_llm_parser import LLMReplyError, parse_workflow_with_llm

    graded = []
    for case in cases:
        error = None
        parameters: Dict[str, Any] = {}
        try:
            parameters = parse_workflow_with_llm(client, case["request"]).get("parameters", {})
        except LLMError as exc:  # never answered: a timeout or a transport failure
            error = f"{type(exc).__name__}: {exc}"
            print(f"{case['id']}: the model did not answer ({exc})", file=sys.stderr)
        except (LLMReplyError, ValueError) as exc:  # answered with something unusable: a verdict
            print(f"{case['id']}: the reply was unusable ({exc})", file=sys.stderr)
        graded.append(grade(case, parameters, error))
    return graded


def main(argv: Optional[List[str]] = None) -> int:
    cases = load()
    parser = argparse.ArgumentParser(description="Run Stage 12b's co-dock phrasing eval set.")
    parser.add_argument("--endpoint", default=cases["endpoint"])
    parser.add_argument("--model", default=cases["model"])
    args = parser.parse_args(argv)

    read_timeout = cases.get("read_timeout_seconds", READ_TIMEOUT_SECONDS)
    try:
        client = client_for(args.endpoint, args.model, read_timeout)
    except NoToken as exc:
        print(f"{exc}: nothing measured", file=sys.stderr)
        return 2
    if not client.check_health():
        print(f"no model server at {args.endpoint}: nothing measured", file=sys.stderr)
        return 2

    grades = run(args.endpoint, args.model, cases["cases"], read_timeout)
    print(report(grades, cases["threshold"]))
    if errored(grades):
        print(f"{len(errored(grades))} case(s) never answered: nothing measured", file=sys.stderr)
        return 2
    return 0 if passed(grades, cases["threshold"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
