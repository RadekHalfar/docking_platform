#!/usr/bin/env python3
"""Build a standalone, double-clickable copy of the development-status page.

`docs/status/index.html` reads `docs/status/status.json` with `fetch`, which a browser
refuses for a `file://` page. This inlines the data so the result opens anywhere:

    python3 tools/build_status_page.py        # writes docs/status/status.html

Edit `docs/status/status.json` only; this script never edits it.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

STATUS_DIR = Path(__file__).resolve().parent.parent / "docs" / "status"
TEMPLATE = STATUS_DIR / "index.html"
DATA = STATUS_DIR / "status.json"
OUTPUT = STATUS_DIR / "status.html"

#: The template's own script opens with this line; the inlined data goes in front of it.
ANCHOR = "const LABEL ="


def build() -> Path:
    template = TEMPLATE.read_text(encoding="utf-8")
    # Parsed, not pasted: a malformed data file fails here rather than in the browser.
    data = json.loads(DATA.read_text(encoding="utf-8"))
    if ANCHOR not in template:
        raise SystemExit(f"{TEMPLATE} no longer starts its script with {ANCHOR!r}")

    # `</script>` inside a string would end the block early; `<` escapes cover it.
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    inlined = template.replace(ANCHOR, f"window.__STATUS__ = {payload};\n{ANCHOR}", 1)
    OUTPUT.write_text(inlined, encoding="utf-8")
    return OUTPUT


def main(argv: list[str] | None = None) -> int:
    """Build the page. Arguments are parsed first, so `--help` answers without writing."""
    parser = argparse.ArgumentParser(
        prog="tools/build_status_page.py",
        description="Write docs/status/status.html: index.html with status.json inlined, so the "
                    "page opens from the file system. Edit status.json only.")
    parser.parse_args(argv)
    written = build()
    stages = len(json.loads(DATA.read_text(encoding="utf-8"))["stages"])
    print(f"wrote {written} ({stages} stages)", file=sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
