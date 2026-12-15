"""Check the interchange contracts: each schema, the producer's examples and each consumer's copies.

    python3 tools/check_contracts.py [ROOT]      (ROOT defaults to the repository root)

Layout (docs/contracts/_template.md):
    ROOT/contracts/<name>/<name>.v<N>.schema.json      JSON Schema Draft 2020-12, one per version
    ROOT/contracts/<name>/examples/*.json              producer examples, checked against the highest N
    ROOT/tests/fixtures/contracts/<name>/*.json        a consumer's pinned copies, checked against
    ROOT/tests/fixtures/contracts/<name>/PINNED_VERSION   the version named here (one integer)

Exit 0 when everything is valid; otherwise 1, with one line per failure:
    <file>: <json pointer>: <message>
An example or copy named `<def>.<case>.json`, where `<def>` is a key of the schema's `$defs`, is
checked against that definition; any other name, against the whole schema.
A ROOT with no contracts/ folder, and a schema with no producer example, are failures.
--help prints this text; any other option is a usage error (exit 2).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Optional

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

REPO = Path(__file__).resolve().parents[1]
_SCHEMA_NAME = re.compile(r"^(?P<name>.+)\.v(?P<version>\d+)\.schema\.json$")


def _pointer(path) -> str:
    return "/" + "/".join(str(part) for part in path)


def _load(path: Path, root: Path, failures: list[str]):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        failures.append(f"{path.relative_to(root).as_posix()}: {exc}")
        return None


def _schemas(folder: Path) -> dict[int, Path]:
    found = {}
    for path in folder.glob("*.schema.json"):
        match = _SCHEMA_NAME.match(path.name)
        if match and match.group("name") == folder.name:
            found[int(match.group("version"))] = path
    return found


def _validator_for(doc_path: Path, schema: dict) -> Optional[Draft202012Validator]:
    """The `$defs` entry the file's name (`<def>.<case>.json`) names, or the whole *schema* for a
    name of one part (`<case>.json`). None when a two-part name names no definition: the root of a
    contract with `$defs` is an `anyOf` of them all and accepts nearly any object, so falling back
    to it would check such a file against almost nothing."""
    parts = doc_path.name.split(".")
    definition = parts[0]
    definitions = schema.get("$defs", {})
    if definition in definitions:
        kept = {key: schema[key] for key in ("$schema", "$id", "$defs") if key in schema}
        return Draft202012Validator({**kept, "$ref": f"#/$defs/{definition}"})
    if definitions and len(parts) > 2:
        return None
    return Draft202012Validator(schema)


def _validate(documents: list[Path], schema: dict, root: Path, failures: list[str],
              schema_name: str) -> None:
    for doc_path in sorted(documents):
        document = _load(doc_path, root, failures)
        if document is None:
            continue
        rel = doc_path.relative_to(root).as_posix()
        validator = _validator_for(doc_path, schema)
        if validator is None:
            failures.append(f"{rel}: /: no definition '{doc_path.name.split('.')[0]}' in "
                            f"{schema_name}'s $defs")
            continue
        for error in sorted(validator.iter_errors(document), key=lambda e: list(e.absolute_path)):
            failures.append(f"{rel}: {_pointer(error.absolute_path)}: {error.message}")


def check(root: Path = REPO) -> list[str]:
    """Every failure under ``root``, as `<file>: <json pointer>: <message>` lines."""
    failures: list[str] = []
    contracts = root / "contracts"
    if not contracts.is_dir():
        return [f"{root.as_posix()}: no contracts/ folder; is this the repository root?"]
    names = sorted(p.name for p in contracts.iterdir() if p.is_dir()) if contracts.is_dir() else []
    consumers = root / "tests" / "fixtures" / "contracts"
    names += sorted(p.name for p in consumers.iterdir() if p.is_dir() and p.name not in names) \
        if consumers.is_dir() else []

    for name in names:
        schemas: dict[int, dict] = {}
        for version, path in sorted(_schemas(contracts / name).items()):
            schema = _load(path, root, failures)
            if schema is None:
                continue
            try:
                Draft202012Validator.check_schema(schema)
            except SchemaError as exc:
                failures.append(f"{path.relative_to(root).as_posix()}: "
                                f"{_pointer(exc.absolute_path)}: {exc.message}")
                continue
            schemas[version] = schema
        if not schemas and not _schemas(contracts / name):
            failures.append(f"contracts/{name}: no schema `{name}.v<N>.schema.json`")
            continue

        examples = list((contracts / name / "examples").glob("*.json"))
        if not examples:
            failures.append(f"contracts/{name}/examples: no producer example; each schema "
                            "ships at least one real one")
        elif schemas:
            _validate(examples, schemas[max(schemas)], root, failures,
                      f"{name}.v{max(schemas)}.schema.json")

        copies = list((consumers / name).glob("*.json")) if (consumers / name).is_dir() else []
        if copies:
            pin_file = consumers / name / "PINNED_VERSION"
            pin_rel = pin_file.relative_to(root).as_posix()
            if not pin_file.exists():
                failures.append(f"{pin_rel}: missing; a consumer's copies need a pinned version")
                continue
            text = pin_file.read_text(encoding="utf-8").strip()
            if not text.isdigit() or int(text) not in schemas:
                failures.append(f"{pin_rel}: pins v{text}, but contracts/{name} has "
                                f"{', '.join(f'v{v}' for v in sorted(schemas)) or 'no valid schema'}")
                continue
            _validate(copies, schemas[int(text)], root, failures,
                      f"{name}.v{int(text)}.schema.json")
    return failures


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if args and args[0].startswith("-"):
        print(f"usage: python3 tools/check_contracts.py [ROOT] (unknown option {args[0]})",
              file=sys.stderr)
        return 2
    root = Path(args[0]).resolve() if args else REPO
    failures = check(root)
    for line in failures:
        print(line)
    if not failures:
        print(f"contracts: all valid under {root}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
