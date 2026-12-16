# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Manage session-scoped native application jobs on macOS."""

from __future__ import annotations

import os
import plistlib
import stat
import time
from pathlib import Path

from .config import ROOT
from .native_services import private_write, service_arguments
from .process import CommandFailure, Runner


class LaunchdServices:
    """Load private plists explicitly, without installing login items or system daemons."""

    def __init__(self, project: str, directory: Path, runner: Runner) -> None:
        self.project, self.directory, self.runner = project, directory, runner
        self.domain = f"gui/{os.getuid()}"

    def _label(self, service: str) -> str:
        return f"org.coyote4.{self.project}.{service}"

    def _plist(self, service: str) -> Path:
        return self.directory / f"{self._label(service)}.plist"

    def _inspect(self, service: str) -> str:
        """Distinguish an absent job from an inaccessible domain or a foreign installation."""
        target = f"{self.domain}/{self._label(service)}"
        try:
            output = self.runner.run(
                ["launchctl", "print", target],
                label="Inspect native launchd job",
                capture=True,
            )
        except CommandFailure as error:
            if error.returncode == 113:
                return "inactive"
            raise
        # Limit parsing to the job's own fields, excluding nested environment entries.
        fields = dict(
            line.strip().split(" = ", 1)
            for line in output.splitlines()
            if line.startswith("\t") and not line.startswith("\t\t") and " = " in line
        )
        if fields.get("path") != str(self._plist(service)):
            raise ValueError(f"Native service {service} belongs to another installation")
        if fields.get("state") == "running":
            return "active"
        return "failed" if fields.get("last exit code", "").isdigit() else "activating"

    def status(self, names: list[str]) -> dict[str, str]:
        """Return the state of each owned job without displaying launchd environment data."""
        return {name: self._inspect(name) for name in names}

    def assert_stopped(self, names: list[str]) -> None:
        """A failed but still loaded job can restart and must also be unloaded first."""
        if any(state != "inactive" for state in self.status(names).values()):
            raise ValueError("Stop this native application before deploying or starting it again")

    def _log(self, service: str) -> Path:
        path = self.directory / f"{service}.log"
        if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
            raise ValueError("Native service logs must not be symbolic links")
        if path.exists():
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError("Native service logs must be owner-only regular files")
        return path

    def start(
        self, service: str, command: list[str], *, environment_file: Path | None = None
    ) -> None:
        """Bootstrap one job and unload it if launchd cannot start its process."""
        self.assert_stopped([service])
        log = self._log(service)
        log.touch(mode=0o600, exist_ok=True)
        job = {
            "Label": self._label(service),
            "WorkingDirectory": str(ROOT),
            "ProgramArguments": service_arguments(self.directory, environment_file, command),
            "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},
            "ThrottleInterval": 15,
            "ExitTimeOut": 7500,
            "Umask": 0o077,
            "StandardOutPath": str(log),
            "StandardErrorPath": str(log),
        }
        path = self._plist(service)
        private_write(path, plistlib.dumps(job).decode())
        self.runner.run(
            ["launchctl", "bootstrap", self.domain, str(path)], label=f"Start native {service}"
        )
        try:
            self._wait(service, "active", 10)
        except BaseException:
            self.stop([service])
            raise

    def _wait(self, service: str, expected: str, seconds: int) -> None:
        deadline = time.monotonic() + seconds
        while (state := self._inspect(service)) != expected:
            if time.monotonic() >= deadline or (expected == "active" and state == "failed"):
                raise RuntimeError(f"Native {service} did not become {expected}; check app logs")
            time.sleep(0.2)

    def stop(self, names: list[str]) -> None:
        """Check all job owners before unloading in reverse dependency order."""
        states = self.status(names)
        for name in reversed(names):
            if states[name] != "inactive":
                self.runner.run(
                    ["launchctl", "bootout", f"{self.domain}/{self._label(name)}"],
                    label=f"Stop native {name}",
                )
                self._wait(name, "inactive", 7510)

    def logs(self, names: list[str]) -> None:
        """Display recent output through the installer's redacting runner."""
        self.status(names)
        paths = [self._log(name) for name in names]
        existing = [str(path) for path in paths if path.exists()]
        if existing:
            self.runner.run(["tail", "-n", "100", *existing], label="Native application logs")
