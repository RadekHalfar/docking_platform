"""The surroundings `harness.installer_world` gives `installer.install` in a test: a fake clock,
URL fetches answered from a table, every process routed to the test's `run`, and stand-ins for
the modules the installer calls through (`install.subprocess`, `install.shutil`, ...).

Not a test module. The logic lives here so the harness (which may not branch) only wires it.
"""

from __future__ import annotations

import io
import subprocess
import urllib.error
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping


class Proxy:
    """A module stand-in: the names given in *overrides*, everything else from *real*."""

    def __init__(self, real: Any, **overrides: Any) -> None:
        self._real = real
        self.__dict__.update(overrides)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


class _Response(io.BytesIO):
    """What `urlopen` returns: a readable body with a 200 status, usable as a context manager."""

    status = 200

    def getcode(self) -> int:
        return self.status


class World:
    """One test's installer surroundings; the harness reads `waited`, `fetched`, `temp_dir` and
    `program_files` from it."""

    def __init__(self, root: Path, *, os_name: str, machine: str, run: Callable[..., Any],
                 which: Callable[..., Any], downloads: Mapping[str, bytes]) -> None:
        self.os_name = os_name
        self.machine = machine
        self.run = run
        self.which = which
        self.downloads = {self._key(url): body for url, body in downloads.items()}
        self.waited = 0.0
        self.now = 1_000_000.0
        self.fetched: List[str] = []
        self.temp_dir = Path(root) / "tmp"
        self.program_files = Path(root) / "ProgramFiles"
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.program_files.mkdir(parents=True, exist_ok=True)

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

    # -- module stand-ins --------------------------------------------------------------------
    def modules(self, real: Dict[str, Any]) -> Dict[str, Proxy]:
        """Stand-ins for the installer's `subprocess`, `shutil`, `time`, `urllib`, `platform` and
        `webbrowser`, given the real modules by name."""
        request = Proxy(real["urllib"].request, urlopen=self.urlopen, urlretrieve=self.urlretrieve,
                        build_opener=lambda *a, **k: Proxy(object(), open=self.urlopen))
        return {
            "subprocess": Proxy(real["subprocess"], run=self.run, Popen=self.popen, call=self.call,
                                check_call=self.check_call, check_output=self.check_output),
            "shutil": Proxy(real["shutil"], which=self.which),
            "time": Proxy(real["time"], sleep=self.sleep, time=self.time, monotonic=self.time),
            "urllib": Proxy(real["urllib"], request=request, error=urllib.error),
            "platform": Proxy(real["platform"], machine=lambda: self.machine),
            "webbrowser": Proxy(real["webbrowser"], open=lambda *a, **k: True),
        }
