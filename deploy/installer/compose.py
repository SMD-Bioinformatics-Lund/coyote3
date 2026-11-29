# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Version-aware Compose execution shared by installation and lifecycle commands."""

from __future__ import annotations

import json
import shutil
from collections.abc import Mapping, Sequence
from functools import cached_property

from scripts.release.build_sdk import EXTERNAL_DISTRIBUTIONS, ExternalArtifact

from . import compose_v1
from .config import ROOT, Profile, read_environment, validate_secrets
from .process import Runner
from .storage import prepare


class Compose:
    """Resolve one Compose configuration and preserve its storage before execution."""

    def __init__(self, profile: Profile, runner: Runner) -> None:
        self.profile = profile
        self.runner = runner
        self.runner.redactions.update(read_environment(profile.env_file))
        self._executable: list[str] | None = None
        self._config: dict | None = None

    @property
    def executable(self) -> list[str]:
        """Select the Compose plugin, with the maintained older-host executable fallback."""
        if self._executable is None:
            try:
                self.runner.run(
                    ["docker", "compose", "version"], label="Compose availability", capture=True
                )
                self._executable = ["docker", "compose"]
            except (RuntimeError, FileNotFoundError):
                if not shutil.which("docker-compose"):
                    raise RuntimeError(
                        "Docker Compose is required; install the plugin before deployment"
                    ) from None
                self._executable = ["docker-compose"]
        return self._executable

    @cached_property
    def _standalone_v1(self) -> bool:
        """Identify Compose v1 independently of the selected image definitions."""
        if self.executable != ["docker-compose"]:
            return False
        version = self.runner.run(
            [*self.executable, "version", "--short"], label="Compose version", capture=True
        )
        return version.strip().lstrip("v").partition(".")[0] == "1"

    def config(self) -> dict:
        """Render settings in memory; resolved secrets are never written to a file."""
        if self._config is None:
            command = [*self.executable, *self.profile.arguments(), "config"]
            if not self._standalone_v1:
                command.extend(["--format", "json"])
            text = self.runner.run(
                command,
                label="Compose configuration",
                capture=True,
            )
            model = compose_v1.load_config(text) if self._standalone_v1 else json.loads(text)
            if not isinstance(model, dict) or not isinstance(model.get("services"), dict):
                raise ValueError("Resolved Compose configuration must contain a services mapping")
            for service in model["services"].values():
                if not isinstance(service, dict):
                    raise ValueError("Resolved Compose services must be mappings")
                self.runner.redactions.update(
                    {
                        key: str(value)
                        for key, value in (service.get("environment") or {}).items()
                        if value is not None
                    }
                )
            self._config = model
        return self._config

    def validate(self) -> None:
        """Validate actual API credentials and Redis settings after Compose interpolation."""
        config = self.config()
        if "api" not in config["services"]:
            raise ValueError("Selected Compose files must define the API service")
        settings = dict(config["services"]["api"]["environment"])
        self.profile.validate()
        validate_secrets(settings)

    def run(
        self,
        arguments: Sequence[str],
        *,
        capture: bool = False,
        extra_env: Mapping[str, str] | None = None,
    ) -> str:
        """Execute a top-level Compose operation, preserving named volumes and bind storage.

        Args:
            arguments: Compose command followed by its own arguments.
            capture: Capture machine-readable output instead of displaying it.
            extra_env: Overrides limited to one maintenance container.

        Returns:
            Captured output when requested.

        Raises:
            ValueError: The operation would remove persistent volumes.
            RuntimeError: A subprocess fails.
        """
        if not arguments:
            raise ValueError("A Compose command is required")
        operation = arguments[0]
        if operation == "build" or (operation == "up" and "--build" in arguments):
            source_targets = {
                "coyote4_source_api",
                "coyote4_dev_api",
                "coyote4_dev_all",
                "demo_source",
            }
            if any(
                isinstance(service.get("build"), dict)
                and service["build"].get("target") in source_targets
                for service in self.config()["services"].values()
            ):
                for distribution in EXTERNAL_DISTRIBUTIONS:
                    ExternalArtifact(ROOT, distribution).prepare()
        if operation == "down" and any(
            arg in {"-v", "--volumes"}
            or arg.startswith("--volumes=")
            or (arg.startswith("-") and not arg.startswith("--") and "v" in arg[1:])
            for arg in arguments[1:]
        ):
            raise ValueError(
                "Refusing down -v/--volumes: installation commands never remove deployment data"
            )
        if operation in {"up", "start", "create", "run"}:
            if operation in {"up", "start"}:
                self.validate()
            self.prepare_storage()
        return self.runner.run(
            [*self.executable, *self.profile.arguments(), *arguments],
            label=f"Compose {operation}",
            capture=capture,
            extra_env=extra_env,
        )

    def prepare_storage(self) -> None:
        """Prepare application bind mounts before a container can write to them."""
        prepare(self.config())

    def up_and_wait(self, *services: str, no_build: bool = False, timeout: int = 180) -> None:
        """Start selected services and wait for running containers and healthy checks."""
        command = ["up", "-d"]
        if no_build:
            command.append("--no-build")
        if not self._standalone_v1:
            self.run([*command, "--wait", "--wait-timeout", str(timeout), *services])
            return
        if services:
            expected = services
        else:
            configured = read_environment(self.profile.env_file) | self.profile.process_env
            profiles = set(self.profile.service_profiles) | set(
                configured.get("COMPOSE_PROFILES", "").split(",")
            )
            expected = tuple(
                name
                for name, model in self.config()["services"].items()
                if not model.get("profiles")
                or "*" in profiles
                or profiles.intersection(model["profiles"])
            )
        self.run([*command, *services])
        containers = []
        for name in expected:
            ids = self.run(["ps", "-q", name], capture=True).split()
            if not ids:
                raise RuntimeError(f"Compose did not start service {name}")
            containers.extend(ids)
        if not containers:
            raise RuntimeError("No Compose services selected for startup")
        compose_v1.wait_for_containers(self.runner, containers, timeout=timeout)
