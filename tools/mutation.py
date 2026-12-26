#!/usr/bin/env python3
"""The plan of one mutation run: which image it uses, and which tests it runs there.

`tools/mutate.sh` asks for the plan on the host, where `tools/tiers.py` and the repository's
stage folders can be read, and applies it to `pyproject.toml` inside the container, where mutmut
reads its settings. Keeping both halves here means the shell script holds no test selection of
its own.

    python3 tools/mutation.py plan --tag T [--tier chemistry] [--acceptance 3 ...]
    python  tools/mutation.py apply '<plan as JSON>' <file to mutate>...   # in the copy
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path
from typing import Any, Dict, List, Sequence

REPO = Path(__file__).resolve().parent.parent
# Run as `python3 tools/mutation.py`, sys.path starts at tools/, where `tools.tiers` is not
# importable; the repository root is where both this module and the manifest live.
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

BASE_IMAGE = "mcp-docking-base-test"
#: The spec folders a stage can have, in the order `--acceptance` adds them.
SPEC_DIRS = ("tests/acceptance", "tests/characterization", "tests/contract")
#: Arguments of a tier's host command that must not reach mutmut's own pytest runs: a skip is a
#: failed baseline, and the conftest cut-off points at the read-only mount, not at mutmut's copy.
_TIER_ARGS_DROPPED = ("--fail-on-skip",)
_TIER_ARGS_DROPPED_WITH_VALUE = ("--confcutdir",)
#: Top-level entries of the copy that `also_copy` never names: mutmut copies the tests itself, and
#: `mutants/` is its own working folder. `.git` is copied: in `mutants/`, git then answers for the
#: copy the tests run in, so a path a spec test asks about is the tracked path.
_NOT_COPIED = ("tests", "mutants")


def _settings(repo: Path) -> Dict[str, Any]:
    return tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["mutmut"]


def _tier_args(pytest_args: Sequence[str]) -> List[str]:
    args: List[str] = []
    skip_value = False
    for argument in pytest_args:
        if skip_value:
            skip_value = False
        elif argument in _TIER_ARGS_DROPPED_WITH_VALUE:
            skip_value = True
        elif argument not in _TIER_ARGS_DROPPED:
            args.append(argument)
    if "no:cacheprovider" not in args:
        args += ["-p", "no:cacheprovider"]
    return args


def _spec_folders(ids: Sequence[str], repo: Path) -> List[str]:
    """The spec folders of each stage *id*, in SPEC_DIRS order; an id with none is an error."""
    folders = []
    for stage in ids:
        found = [f"{d}/{stage}" for d in SPEC_DIRS if (repo / d / stage).is_dir()]
        if not found:
            raise KeyError(f"no spec folder of stage {stage!r} (looked in {', '.join(SPEC_DIRS)})")
        folders += found
    return folders


def _ignores_for(wanted: Sequence[str], args: Sequence[str], repo: Path) -> List[str]:
    """*args* with the blanket `--ignore=tests/acceptance` replaced by one ignore per stage
    folder that was not asked for, so only the stages named run."""
    others = sorted(p.as_posix() for p in (repo / "tests" / "acceptance").iterdir()
                    if p.is_dir() and p.name != "__pycache__"
                    and f"tests/acceptance/{p.name}" not in wanted)
    others = [f"--ignore=tests/acceptance/{Path(p).name}" for p in others]
    kept = [a for a in args if a != "--ignore=tests/acceptance"]
    return kept + others


def plan(*, tag: str = "latest", tier: str | None = None, acceptance: Sequence[str] = (),
         repo: Path = REPO) -> Dict[str, Any]:
    """What the run needs: its `image`, the `tests_dir` and `pytest_add_cli_args` to write, and
    whether mutmut's copy takes the whole repository (`also_copy_all`).

    Either of the two settings is None when the run takes `pyproject.toml`'s own value, which is
    what a run with neither `--tier` nor `--acceptance` does. A run over spec tests copies
    everything, because they read the docs, the glossary and the playbook's files.
    """
    from tools import tiers

    if tier is not None and tier not in tiers.TIERS:
        raise KeyError(f"unknown tier {tier!r}; the tiers are: {', '.join(tiers.TIERS)}")
    folders = _spec_folders(list(acceptance), repo)

    if tier is not None:
        entry = tiers.TIERS[tier]
        tests_dir = list(entry.files) + folders
        args = _tier_args(entry.pytest_args)
    elif folders:
        settings = _settings(repo)
        tests_dir = list(settings["tests_dir"]) + folders
        args = _ignores_for(folders, settings["pytest_add_cli_args"], repo)
    else:
        tests_dir, args = None, None

    image = tiers.image(tier, tag) if tier is not None else f"{BASE_IMAGE}:{tag}"
    return {"image": image, "tests_dir": tests_dir, "pytest_add_cli_args": args,
            "also_copy_all": bool(folders)}


def apply(settings: Dict[str, Any], paths: Sequence[str], text: str,
          listing: Sequence[str] = ()) -> str:
    """*text* (a `pyproject.toml`) with the plan's settings and *paths* written into it.

    *listing* is the top-level entries of the copy, which become `also_copy` when the plan
    copies everything.

    The file is edited rather than re-serialised: it carries comments that explain why each
    exclusion is there, and a TOML writer would drop them.
    """
    written = {"paths_to_mutate": list(paths),
               "tests_dir": settings.get("tests_dir"),
               "pytest_add_cli_args": settings.get("pytest_add_cli_args"),
               "also_copy": (sorted(set(listing) - set(_NOT_COPIED))
                             if settings.get("also_copy_all") else None)}
    for key, value in written.items():
        if value is None:
            continue
        pattern = rf"(?ms)^{key} = \[.*?\]\s*$"
        replacement = f"{key} = {json.dumps(value)}"
        text, count = re.subn(pattern, lambda _, r=replacement: r, text, count=1)
        if count != 1:
            raise KeyError(f"pyproject.toml has no [tool.mutmut] {key} list to replace")
    return text


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tools/mutation.py",
        description="The plan of one mutation run (tools/mutate.sh asks for it, then applies it).")
    verbs = parser.add_subparsers(dest="verb", required=True)
    ask = verbs.add_parser("plan", help="print the image, then the plan as JSON")
    ask.add_argument("--tag", default="latest")
    ask.add_argument("--tier", default=None)
    ask.add_argument("--acceptance", action="append", default=[], metavar="ID")
    use = verbs.add_parser("apply", help="write the plan into ./pyproject.toml")
    use.add_argument("plan")
    use.add_argument("paths", nargs="+")

    args = parser.parse_args(argv)
    if args.verb == "plan":
        try:
            made = plan(tag=args.tag, tier=args.tier, acceptance=args.acceptance)
        except KeyError as exc:
            parser.error(str(exc.args[0]))
        print(made["image"])
        print(json.dumps(made))
        return 0

    pyproject = Path("pyproject.toml")
    listing = [entry.name for entry in Path.cwd().iterdir()]
    pyproject.write_text(apply(json.loads(args.plan), args.paths,
                               pyproject.read_text(encoding="utf-8"), listing), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
