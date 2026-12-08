# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Resolve deployment profiles without executing an environment file."""

from __future__ import annotations

import os
import re
import shlex
import stat
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
KB_MAINTENANCE_URI = "COYOTE_INSTALL_KB_URI"
ENVIRONMENTS = {"production": "prod", "development": "dev", "staging": "stage", "testing": "test"}
STEPS = ("network", "directories", "build", "validate", "indexes", "bootstrap", "start", "health")
DEFAULT_STEPS = tuple(step for step in STEPS if step != "indexes")


def read_environment(path: Path) -> dict[str, str]:
    """Read single-line dotenv settings as data, without shell evaluation.

    Args:
        path: Explicit environment file.

    Returns:
        Literal values; Compose remains responsible for interpolation at execution.

    Raises:
        ValueError: A line is malformed or a key is repeated.
    """
    settings = {}
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.fullmatch(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)\s*=(.*)", line)
        if not match:
            raise ValueError(f"Invalid environment assignment on line {number}")
        key, value = match.groups()
        if key in settings:
            raise ValueError(f"Duplicate environment key: {key}")
        value = value.strip()
        try:
            # Compose treats a hash inside an unquoted value literally unless
            # preceded by whitespace. Preserve backslashes in unquoted paths too.
            settings[key] = (
                " ".join(shlex.split(value, comments=True))
                if value.startswith(("'", '"'))
                else re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
            )
        except ValueError:
            raise ValueError(f"Invalid quoting for {key} on line {number}") from None
    return settings


def validate_secrets(settings: dict[str, str]) -> None:
    """Reject missing, placeholder or unsafe deployment secrets without displaying values.

    Args:
        settings: Explicit file values or the environment resolved by Compose.

    Raises:
        ValueError: Required credentials are absent or unsafe.
    """
    required = (
        "SECRET_KEY",
        "INTERNAL_API_TOKEN",
        "PASSWORD_TOKEN_SALT",
        "COYOTE4_MONGO_URI",
    )
    errors = []
    if (
        settings.get("COYOTE4_NGINX_PUBLIC_SCHEME") == "https"
        or settings.get("COYOTE4_NGINX_TRUSTED_PROXIES")
    ) and not settings.get("FORWARDED_ALLOW_IPS", "").strip():
        errors.append("set FORWARDED_ALLOW_IPS to the immediate trusted API proxy for this ingress")
    for key in required:
        value = str(settings.get(key) or "")
        path = settings.get(key + "_FILE") if key != "COYOTE4_MONGO_URI" else None
        if path:
            if value or not Path(path).is_absolute():
                errors.append(f"configure only {key}_FILE with an absolute path")
            continue
        if not value:
            errors.append(f"missing required key: {key}")
        elif "CHANGE_ME" in value or "${" in value:
            errors.append(f"placeholder or unresolved value for {key}")
        elif key != "COYOTE4_MONGO_URI" and len(value) < 16:
            errors.append(f"{key} must contain at least 16 characters")
    for key in ("IDENTITY_MONGO_URI", "KNOWLEDGEBASE_MONGO_URI", "BAM_MONGO_URI", "LDAP_SECRET"):
        value = str(settings.get(key) or "")
        if "CHANGE_ME" in value or "${" in value:
            errors.append(f"placeholder or unresolved value for {key}")
    for key in ("CACHE_REDIS_URL", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND"):
        value = str(settings.get(key) or "")
        try:
            endpoint = urlsplit(value)
            valid = (
                endpoint.scheme in {"redis", "rediss"} and endpoint.hostname and endpoint.port != 0
            )
        except ValueError:
            valid = False
        if not valid or "CHANGE_ME" in value or "${" in value:
            errors.append(f"{key} must contain an explicit Redis URL without placeholders")
    if errors:
        raise ValueError("; ".join(errors))


def environment_name(value: str) -> str:
    """Normalize a short or full deployment name, independently of sample profiles.

    Args:
        value: Deployment name from the command line or ENV_NAME.

    Returns:
        The short deployment label used for Compose files, projects and image tags.

    Raises:
        ValueError: The name is not a supported deployment environment.
    """
    value = value.strip().lower()
    value = ENVIRONMENTS.get(value, value)
    if value not in ENVIRONMENTS.values():
        choices = ", ".join(f"{short}/{full}" for full, short in ENVIRONMENTS.items())
        raise ValueError(
            f"Deployment environment must select {choices}; use the demo command for isolation"
        )
    return value


@dataclass(frozen=True)
class Profile:
    """Explicit deployment selections, with version metadata from this checkout."""

    env_file: Path
    environment: str
    project: str
    files: tuple[Path, ...]
    process_env: dict[str, str]
    service_profiles: tuple[str, ...] = ()
    mode: str = "docker"
    directory: Path | None = None
    compose_directory: Path | None = None

    @classmethod
    def load(
        cls,
        env_file: Path,
        *,
        environment: str | None = None,
        project: str | None = None,
        files: list[Path] | None = None,
        overlays: list[Path] | None = None,
        legacy: bool = False,
        service_profiles: list[str] | None = None,
        mode: str = "docker",
        directory: Path | None = None,
        process_environment: Mapping[str, str] | None = None,
    ) -> Profile:
        """Resolve one target, rejecting profile mismatches before any subprocess runs.

        Args:
            env_file: Reviewed deployment settings.
            environment: Optional explicit profile; must agree with ENV_NAME when set.
            project: Stable Compose project identity for this installation.
            files: Complete ordered Compose file selection instead of the defaults.
            overlays: Additional ordered files appended to the selection.
            legacy: Select the maintained Compose definitions for older Docker hosts.
            service_profiles: Optional Compose service groups such as mongo or docs.
            process_environment: Explicit child environment for isolated server operations.
                None retains ordinary Compose shell overrides.

        Returns:
            Resolved metadata and child environment without changing the parent process.

        Raises:
            ValueError: The environment, log level or project name is invalid.
            OSError: An explicitly selected file cannot be read.
        """
        if mode not in {"docker", "native"}:
            raise ValueError("Deployment mode must be docker or native")
        if mode == "native" and (files or overlays or legacy or service_profiles):
            raise ValueError("Native deployment does not accept Compose files or profiles")
        if mode == "docker" and directory:
            raise ValueError("--directory selects native application state only")
        env_file = env_file.expanduser().resolve(strict=True)
        values = read_environment(env_file)
        process_env = (
            native_environment(env_file)
            if mode == "native"
            else dict(os.environ if process_environment is None else process_environment)
        )
        process_env.pop(KB_MAINTENANCE_URI, None)
        configured = process_env.get("ENV_NAME", values.get("ENV_NAME"))
        selected = environment_name(environment or configured or "production")
        if environment and configured and selected != environment_name(configured):
            raise ValueError(
                "--environment disagrees with ENV_NAME; select the matching environment file"
            )
        project = project or f"coyote4-{selected}"
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project):
            raise ValueError(
                "Project names must use lowercase letters, digits, underscores or hyphens"
            )
        version = tomllib.loads((ROOT / "release.toml").read_text())["application_version"]
        process_env.update(
            COYOTE4_VERSION=version,
            COYOTE4_IMAGE_TAG=version if selected == "prod" else f"{version}-{selected}",
        )
        process_env["ENV_NAME"] = selected
        for key in ("LOG_LEVEL", "CELERY_LOG_LEVEL"):
            fallback = process_env.get("LOG_LEVEL", "INFO" if selected == "prod" else "DEBUG")
            level = (process_env.get(key) or values.get(key) or fallback).upper()
            if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "FATAL", "WARN"}:
                raise ValueError(f"{key} must be a literal logging level name")
            process_env[key] = level
        if mode == "native":
            selected_files = []
        elif files:
            selected_files = files
        else:
            folder = ROOT / "deploy" / ("legacy" if legacy else "compose")
            selected_files = [folder / "docker-compose.yml"]
            if selected != "prod":
                selected_files.append(folder / f"docker-compose.{selected}.yml")
        resolved = tuple(
            path.expanduser().resolve(strict=True) for path in [*selected_files, *(overlays or [])]
        )
        return cls(
            env_file,
            selected,
            project,
            resolved,
            process_env,
            tuple(service_profiles or ()),
            mode,
            (directory or ROOT / ".runtime" / project).expanduser().absolute()
            if mode == "native"
            else None,
        )

    def validate(self) -> None:
        """Check selected file credentials with Compose's process-environment precedence."""
        validate_secrets(read_environment(self.env_file) | self.process_env)

    def knowledgebase_maintenance_uri(self) -> str:
        """Read the optional installer credential from the operator-selected profile."""
        uri = read_environment(self.env_file).get(KB_MAINTENANCE_URI, "").strip()
        if uri:
            mode = self.env_file.stat().st_mode
            if not stat.S_ISREG(mode) or mode & 0o077:
                raise ValueError(
                    f"{KB_MAINTENANCE_URI} requires an owner-only --env-file (chmod 600)"
                )
            if (
                not uri.startswith(("mongodb://", "mongodb+srv://"))
                or "${" in uri
                or "CHANGE_ME" in uri
            ):
                raise ValueError(f"Set {KB_MAINTENANCE_URI} to a complete MongoDB maintenance URI")
        return uri

    def arguments(self) -> list[str]:
        """Return global Compose selections without including secret values."""
        args = ["--project-name", self.project, "--env-file", str(self.env_file)]
        if self.compose_directory is not None:
            args.extend(["--project-directory", str(self.compose_directory)])
        for path in self.files:
            args.extend(["--file", str(path)])
        for name in self.service_profiles:
            args.extend(["--profile", name])
        return args


def native_environment(path: Path) -> dict[str, str]:
    """Load an explicit native profile without inheriting another application's settings.

    Only process/tool settings are inherited. References resolve against the selected
    file and repository PWD, never against ambient database credentials. Shell commands
    are not evaluated.
    """
    inherited = {
        key: value
        for key, value in os.environ.items()
        if key
        in {
            "PATH",
            "HOME",
            "USER",
            "LOGNAME",
            "LANG",
            "LC_ALL",
            "XDG_RUNTIME_DIR",
            "DBUS_SESSION_BUS_ADDRESS",
            "SSL_CERT_FILE",
            "SSL_CERT_DIR",
            "UV_CACHE_DIR",
        }
    }
    values = read_environment(path)
    values.pop(KB_MAINTENANCE_URI, None)
    pattern = re.compile(r"\$\{([A-Za-z_][A-Za-z_0-9]*)(?::-([^}]*))?\}")

    def resolve(key: str, pending: frozenset[str] = frozenset()) -> str:
        if key == "PWD":
            return str(ROOT)
        if key in pending:
            raise ValueError(f"Cyclic environment reference involving {key}")
        if key not in values:
            raise ValueError(f"Undefined environment reference: {key}")

        def replace(match: re.Match[str]) -> str:
            name, default = match.groups()
            if default is not None and not values.get(name) and name != "PWD":
                return default
            return resolve(name, pending | {key})

        value = pattern.sub(replace, values[key])
        if "${" in value or "\n" in value or "\r" in value or "\x00" in value:
            raise ValueError(f"Unsupported environment value for {key}")
        return value

    return inherited | {key: resolve(key) for key in values} | {"PWD": str(ROOT)}
