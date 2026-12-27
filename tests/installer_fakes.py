"""The surroundings `harness.installer_world` gives `installer.install` in a test: a fake clock,
URL fetches answered from a table, every process routed to the test's `run`, and the machine the
installer believes it runs on.

`World` is a host: `installer.install.main(argv, host=world)` takes it, and so does every step
function. Because the frozen checks of stage 19 call `main([...])` and `install_docker(...)`
with no host, a world also makes itself the installer's current host while it exists
(`install.use_host`); `tests/conftest.py` puts the real host back after each test. Nothing patches
a module attribute.

Not a test module. The logic lives here so the harness (which may not branch) only wires it.
"""

from __future__ import annotations

import io
import subprocess
import urllib.error
from pathlib import Path
from typing import Any, Callable, List, Mapping

from installer import install


class _Response(io.BytesIO):
    """What `urlopen` returns: a readable body with a 200 status, usable as a context manager."""

    status = 200

    def getcode(self) -> int:
        return self.status


#: What `platform.system()` answers on each system the installer knows.
SYSTEM_NAMES = {"windows": "Windows", "mac": "Darwin", "linux": "Linux"}
#: A kernel release with and without the mark a WSL distribution carries.
RELEASES = {True: "5.15.167.4-microsoft-standard-WSL2", False: "6.8.0-51-generic"}


class World:
    """One test's installer surroundings, and the host the installer reaches them through; the
    harness reads `waited`, `fetched`, `temp_dir` and `program_files` from it."""

    def __init__(self, root: Path, *, os_name: str, machine: str, run: Callable[..., Any],
                 which: Callable[..., Any], downloads: Mapping[str, bytes], wsl: bool = False) -> None:
        self.os_name = os_name
        self.cpu = machine
        self.wsl = wsl
        self.run = run
        self.which = which
        self.downloads = {self._key(url): body for url, body in downloads.items()}
        self.waited = 0.0
        self.now = 1_000_000.0
        self.fetched: List[str] = []
        #: The `timeout` each fetch was given (None when it gave none).
        self.timeouts: List[Any] = []
        self.opened: List[str] = []
        self.temp_dir = Path(root) / "tmp"
        self.program_files = Path(root) / "ProgramFiles"
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.program_files.mkdir(parents=True, exist_ok=True)
        self.environ = {"ProgramFiles": str(self.program_files)}
        self._made = 0
        install.use_host(self)

    @staticmethod
    def _key(url: str) -> str:
        return url.rstrip("/")

    # -- clock -------------------------------------------------------------------------------
    def sleep(self, seconds: float) -> None:
        self.waited += seconds
        self.now += seconds

    def time(self) -> float:
        return self.now

    # -- downloads ---------------------------------------------------------------------------
    def urlopen(self, url: Any, *args: Any, **kwargs: Any) -> _Response:
        address = url if isinstance(url, str) else url.full_url
        self.fetched.append(address)
        self.timeouts.append(kwargs.get("timeout"))
        key = self._key(address)
        if key not in self.downloads:
            raise urllib.error.URLError(f"no route to {address} in this test")
        return _Response(self.downloads[key])

    def urlretrieve(self, url: str, filename: Any = None, *args: Any, **kwargs: Any) -> tuple:
        with self.urlopen(url) as response:
            Path(filename).write_bytes(response.read())
        return str(filename), {}

    # -- processes ---------------------------------------------------------------------------
    def popen(self, args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
        return self.run(args, **kwargs)

    def call(self, args: Any, **kwargs: Any) -> int:
        return self.run(args, **kwargs).returncode

    def check_call(self, args: Any, **kwargs: Any) -> int:
        return self.run(args, check=True, **kwargs).returncode

    def check_output(self, args: Any, **kwargs: Any) -> Any:
        return self.run(args, check=True, **kwargs).stdout

    # -- the machine -------------------------------------------------------------------------
    def system(self) -> str:
        return SYSTEM_NAMES[self.os_name]

    def machine(self) -> str:
        return self.cpu

    def release(self) -> str:
        return RELEASES[bool(self.wsl)]

    def getenv(self, name: str, default: str = "") -> str:
        return self.environ.get(name, default)

    def make_temp_dir(self, prefix: str) -> Path:
        folder = self.temp_dir / f"{prefix}{self._made}"
        self._made += 1
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)  # as the real host's `mkdtemp`
        return folder

    # -- the desktop -------------------------------------------------------------------------
    def open_browser(self, url: str) -> None:
        self.opened.append(url)
