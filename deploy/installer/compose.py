# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Version-aware Compose execution shared by installation and lifecycle commands."""

from __future__ import annotations

import json
import re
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
        if self.profile.environment == "prod":
            api = config["services"]["api"]
            build = api.get("build")
            if build is None:
                if not re.fullmatch(r"[^\s@]+@sha256:[0-9a-f]{64}", api.get("image", "")):
                    raise ValueError(
                        "A prebuilt production API image requires an immutable registry digest"
                    )
            elif (
                not isinstance(build, dict)
                or build.get("target") not in {"coyote4_api", "coyote4_verified_api"}
                or (
                    (build.get("args") or {}).get("COYOTE4_ARTIFACT_MODE", "production")
                    != "production"
                )
            ):
                raise ValueError("Production API builds require a verified production wheel target")
            for name in ("worker", "maintenance-worker", "beat", "monitor"):
                service = config["services"].get(name)
                if service and (service.get("build") or service.get("image") != api.get("image")):
                    raise ValueError(f"Production {name} must use the verified API image")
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

    def verify_installed_image(self) -> str:
        """Verify retained wheels inside the local production image before using it."""
        image = self.config()["services"]["api"]["image"]
        revision = self.runner.production_revision()
        inspected = self.runner.run(
            [
                "docker",
                "image",
                "inspect",
                "--format",
                '{{.Id}} {{index .Config.Labels "coyote4.artifact.mode"}}',
                image,
            ],
            label="Installed artifact mode",
            capture=True,
        ).strip()
        image_id, _, mode = inspected.partition(" ")
        if mode != "production" or not image_id.startswith("sha256:"):
            raise ValueError(
                "The installed API image must be built from verified production wheels"
            )
        self.runner.run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                image_id,
                "python",
                "scripts/release/verify_sdk_artifact.py",
                "--directory",
                "/opt/coyote4-sdk",
                "--release",
                "/app/release.toml",
                "--mode",
                "production",
                "--source-commit",
                revision,
                "--installed-server",
            ],
            label="Verify installed production wheel record",
        )
        return image_id

    def verify_existing_containers(self, image_id: str) -> None:
        """Check stopped containers before a command that reuses their original image."""
        names = [
            name
            for name in ("api", "worker", "maintenance-worker", "beat", "monitor")
            if name in self.config()["services"]
        ]
        containers = self.run(["ps", "-a", "-q", *names], capture=True).split()
        if containers:
            images = self.runner.run(
                ["docker", "inspect", "--format", "{{.Image}}", *containers],
                label="Installed application containers",
                capture=True,
            )
            if set(images.split()) != {image_id}:
                raise ValueError(
                    "Recreate the application containers with the verified release image"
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
