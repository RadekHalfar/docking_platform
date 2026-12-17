"""Which repository paths make up an image: its Dockerfile chain, the lock files it installs
and every path it copies, read from the build files themselves.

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
TEST_DOCKERFILE = "docker/test.Dockerfile"
TEST_SUFFIX = "-test"

_INSTRUCTION = re.compile(r"^(?P<keyword>FROM|COPY|ADD)\s+(?P<args>.*)$", re.IGNORECASE)


def _instructions(text: str) -> list[str]:
    """The Dockerfile's instructions, `\\` continuations joined and comments dropped."""
    joined = re.sub(r"\\\r?\n", " ", text)
    return [line.strip() for line in joined.splitlines() if line.strip() and not line.strip().startswith("#")]


def _read_dockerfile(dockerfile: str, root: Path, paths: list[str], pending: list[str]) -> None:
    paths.append(dockerfile)
    for line in _instructions((root / dockerfile).read_text(encoding="utf-8")):
        match = _INSTRUCTION.match(line)
        if not match:
            continue
        words = match.group("args").split()
        flags = [w for w in words if w.startswith("--")]
        arguments = [w for w in words if not w.startswith("--")]
        if match.group("keyword").upper() == "FROM":
            parent = arguments[0].split(":")[0].split("@")[0] if arguments else ""
            if parent in IMAGE_DOCKERFILES:
                pending.append(parent)
            continue
        if any(flag.startswith("--from") for flag in flags):
            continue  # copies from another build stage or image, not from the repository
        for source in arguments[:-1]:  # the last argument is the destination
            if "://" not in source:
                paths.append(source.rstrip("/"))


def image_inputs(image: str, root: Path = REPO) -> list[Path]:
    """The repository paths that make up *image*, relative to *root*, sorted.

    Raises ValueError for a name that is neither a runtime image nor its `-test` image."""
    runtime = image[: -len(TEST_SUFFIX)] if image.endswith(TEST_SUFFIX) else image
    if runtime not in IMAGE_DOCKERFILES:
        raise ValueError(f"unknown image {image!r}; known: {sorted(IMAGE_DOCKERFILES)} and their -test images")
    root = Path(root)
    paths: list[str] = []
    pending = [runtime]
    seen: set[str] = set()
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        _read_dockerfile(IMAGE_DOCKERFILES[current], root, paths, pending)
    if image != runtime:
        _read_dockerfile(TEST_DOCKERFILE, root, paths, pending)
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
