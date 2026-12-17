"""Which repository paths make up an image: its Dockerfile chain, the lock files it installs
and every path it copies, read from the build files themselves, plus the two files that decide
what a copy brings in: `.dockerignore` (which files) and `.gitattributes` (their bytes).

A commit that changes none of them cannot change the image, so

    git log --oneline -- $(python3 tools/image_inputs.py mcp-ligand-preparer)

names every commit that did. A test image (`mcp-<service>-test`) is its runtime image plus
the overlay `docker/test.Dockerfile` and what the overlay copies.

    python3 tools/image_inputs.py <image> [--root DIR]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

#: The Dockerfile of each runtime image (docker_build.sh's table).
IMAGE_DOCKERFILES = {
    "mcp-docking-base": "docker/base.Dockerfile",
    "mcp-rcsb-downloader": "docker/rcsb_downloader.Dockerfile",
    "mcp-ligand-preparer": "docker/ligand_preparer.Dockerfile",
    "mcp-protein-preparer": "docker/protein_preparer.Dockerfile",
    "mcp-moldina-runner": "docker/moldina_runner.Dockerfile",
    "mcp-docking-ui": "Dockerfile.ui",
}
#: What decides the contents of any COPY: the build context's ignore list and the checkout's
#: line endings. Inputs of every image.
BUILD_CONTEXT_FILES = (".dockerignore", ".gitattributes")
TEST_DOCKERFILE = "docker/test.Dockerfile"
TEST_SUFFIX = "-test"

_INSTRUCTION = re.compile(r"^(?P<keyword>FROM|COPY|ADD)\s+(?P<args>.*)$", re.IGNORECASE)


def _instructions(text: str) -> list[str]:
    """The Dockerfile's lines with `\\` continuations joined. Comments and blank lines need no
    filtering: they never match an instruction."""
    return [line.strip() for line in re.sub(r"\\\r?\n", " ", text).splitlines()]


def _read_dockerfile(dockerfile: str, root: Path, paths: list[str]) -> str | None:
    """Add *dockerfile* and every repository path it copies to *paths*; return the image it
    builds FROM when that is one of ours, else None."""
    paths.append(dockerfile)
    parent = None
    for line in _instructions((root / dockerfile).read_text(encoding="utf-8")):
        match = _INSTRUCTION.match(line)
        if not match:
            continue
        words = match.group("args").split()
        arguments = [w for w in words if not w.startswith("--")]
        if match.group("keyword").upper() == "FROM":
            name = arguments[0].split("@")[0].split(":")[0]
            parent = name if name in IMAGE_DOCKERFILES else None
            continue
        if any(w.startswith("--from") for w in words):
            continue  # copies from another build stage or image, not from the repository
        # The last argument is the destination; a URL is not a repository path.
        paths.extend(Path(s).as_posix() for s in arguments[:-1] if "://" not in s)
    return parent


def image_inputs(image: str, root: Path = REPO) -> list[Path]:
    """The repository paths that make up *image*, relative to *root*, sorted.

    Raises ValueError for a name that is neither a runtime image nor its `-test` image."""
    runtime = image[: -len(TEST_SUFFIX)] if image.endswith(TEST_SUFFIX) else image
    if runtime not in IMAGE_DOCKERFILES:
        raise ValueError(f"unknown image {image!r}; known: {sorted(IMAGE_DOCKERFILES)} and their -test images")
    root = Path(root)
    paths: list[str] = list(BUILD_CONTEXT_FILES)
    current: str | None = runtime
    while current:  # the FROM chain: a service image, then mcp-docking-base
        current = _read_dockerfile(IMAGE_DOCKERFILES[current], root, paths)
    if image != runtime:
        _read_dockerfile(TEST_DOCKERFILE, root, paths)
    return [Path(p) for p in sorted(set(paths))]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("image")
    parser.add_argument("--root", type=Path, default=REPO)
    args = parser.parse_args(argv)
    try:
        inputs = image_inputs(args.image, root=args.root)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    for path in inputs:
        print(path.as_posix())
    return 0


if __name__ == "__main__":
    sys.exit(main())
