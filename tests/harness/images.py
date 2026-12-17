"""Image helpers for the spec tests (Stage 18): sizes, what an image has installed and on its
PATH, a throwaway container of it, its repository inputs, and a throwaway stack of any services.

Every Docker call takes `runner` (default `subprocess.run`), so its command line is checked on
the host tier without Docker. Containers run with `--rm --network none`: an image is only
inspected, never given work or a network.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Callable, Dict, List, Optional

from tools import image_inputs as _image_inputs
from tools.stack_harness import ThrowawayStack

Runner = Callable[..., subprocess.CompletedProcess]

#: Prints `<program>=<path>` for each argument, an empty path when the program is missing.
_WHICH = 'for p in "$@"; do printf "%s=%s\\n" "$p" "$(command -v "$p")"; done'


def _docker(runner: Runner, *argv: str, timeout: float = 600) -> subprocess.CompletedProcess:
    return runner(["docker", *argv], check=False, capture_output=True, text=True,
                  encoding="utf-8", errors="replace", timeout=timeout)


def image_size(ref: str, *, runner: Runner = subprocess.run) -> int:
    """The image's size in bytes, as `docker image inspect` reports it."""
    done = _docker(runner, "image", "inspect", "--format", "{{.Size}}", ref, timeout=120)
    return int(done.stdout.strip())


def run_in_image(ref: str, *argv: str, runner: Runner = subprocess.run) -> subprocess.CompletedProcess:
    """`argv` in a throwaway container of *ref* (`--rm --network none`, entrypoint `argv[0]`)."""
    return _docker(runner, "run", "--rm", "--network", "none", "--entrypoint", argv[0], ref, *argv[1:])


def installed_packages(ref: str, *, runner: Runner = subprocess.run) -> Dict[str, str]:
    """`{name: version}` of the Python packages installed in *ref* (`pip list`)."""
    done = run_in_image(ref, "python", "-m", "pip", "list", "--format=json", runner=runner)
    return {entry["name"]: entry["version"] for entry in json.loads(done.stdout)}


def which(ref: str, *programs: str, runner: Runner = subprocess.run) -> Dict[str, Optional[str]]:
    """`{program: path on the image's PATH, or None}`."""
    done = run_in_image(ref, "sh", "-c", _WHICH, "sh", *programs, runner=runner)
    pairs = [line.split("=", 1) for line in done.stdout.splitlines()]
    return {name: (path or None) for name, path in pairs}


def image_inputs(image: str) -> List[Path]:
    """The repository paths *image* is made of (tools/image_inputs.py), relative to the repo."""
    return _image_inputs.image_inputs(image)


def stack_of(tag: str, *services: str) -> ThrowawayStack:
    """A throwaway stack of *services* (compose names, `ui` included) at image tag *tag*, not
    started: `with stack_of(...) as stack:` starts it and takes it down."""
    return ThrowawayStack(tag=tag, services=services)
