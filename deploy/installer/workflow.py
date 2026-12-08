# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Ordered installation with explicit checks before database writes and application startup."""

from __future__ import annotations

import stat
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from scripts.release.verify_sdk_artifact import verify_compose_artifacts

from .compose import Compose
from .config import DEFAULT_STEPS, KB_MAINTENANCE_URI, ROOT, STEPS, Profile
from .process import CommandFailure, Console, Runner
from .storage import prepare


@dataclass(frozen=True)
class Options:
    """Operator-selected installation scope; omitted stages do not bypass startup checks."""

    steps: tuple[str, ...] = DEFAULT_STEPS
    collection: str | None = None
    skip_build: bool = False
    skip_users: bool = False
    skip_application: bool = False
    skip_knowledgebase: bool = False
    with_knowledgebase_indexes: bool = False
    identity_maintenance_uri_file: Path | None = None
    knowledgebase_maintenance_uri_file: Path | None = None
    system_admin_username: str | None = None
    system_admin_email: str | None = None
    superuser_username: str | None = None
    superuser_email: str | None = None

    def validate(self) -> None:
        """Reject contradictory selections before any service is contacted."""
        if (
            not self.steps
            or set(self.steps) - set(STEPS)
            or len(set(self.steps)) != len(self.steps)
        ):
            raise ValueError("Invalid or repeated --steps selection")
        if self.skip_users and not (self.skip_application and self.skip_knowledgebase):
            raise ValueError("--skip-users requires --skip-application --skip-knowledgebase")
        if self.collection is not None and (
            "indexes" not in self.steps or not self.collection.strip()
        ):
            raise ValueError("--collection requires a collection name and --ensure-indexes")
        if self.identity_maintenance_uri_file and not set(self.steps) & {
            "validate",
            "bootstrap",
            "indexes",
            "start",
        }:
            raise ValueError(
                "Identity role upgrade requires validation, bootstrap, indexes or startup"
            )
        if (
            self.knowledgebase_maintenance_uri_file
            and self.skip_knowledgebase
            and not self.with_knowledgebase_indexes
        ):
            raise ValueError(
                "Maintenance URI override requires knowledgebase installation or indexes"
            )


@dataclass(frozen=True)
class Target:
    """Nonsecret installation values resolved from Compose."""

    network: str
    application_db: str
    identity_db: str
    public_url: str
    local_url: str

    @classmethod
    def from_config(cls, config: dict) -> Target:
        """Reject invalid network and proxy selections before using a deployment target."""
        network = config["networks"]["app"]
        if network.get("external") is not True:
            raise ValueError(
                "Application network must be external and provisioned before installation"
            )
        env = config["services"]["api"]["environment"]
        ports = [
            port
            for port in config["services"]["proxy"].get("ports", [])
            if int(port["target"]) == 8088 and port.get("protocol", "tcp") == "tcp"
        ]
        if not ports or not ports[0].get("published"):
            raise ValueError("Proxy HTTP port 8088 must have a published host port")
        port = ports[0]
        host = port.get("host_ip") or "127.0.0.1"
        host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
        if ":" in host:
            host = f"[{host}]"
        return cls.from_settings(
            env, network=network["name"], local_origin=f"http://{host}:{int(port['published'])}"
        )

    @classmethod
    def from_settings(cls, env: dict, *, network: str = "", local_origin: str) -> Target:
        """Validate browser URLs and explicit database selections for either runtime."""
        prefix = (env.get("SCRIPT_NAME") or "").rstrip("/")
        if prefix and (not prefix.startswith("/") or any(char in prefix for char in "?#\r\n")):
            raise ValueError("SCRIPT_NAME must be an absolute URL path without a query or fragment")
        public = urlsplit(env.get("PUBLIC_BASE_URL") or "")
        if (
            public.scheme not in {"http", "https"}
            or not public.hostname
            or public.path not in {"", "/"}
            or public.query
            or public.fragment
            or public.username
            or public.password
        ):
            raise ValueError(
                "PUBLIC_BASE_URL must be an http(s) origin; put the application prefix in SCRIPT_NAME"
            )
        values = [
            env.get("COYOTE4_DB"),
            env.get("IDENTITY_DB"),
            env["PUBLIC_BASE_URL"].rstrip("/") + prefix,
            local_origin + prefix,
        ]
        if any(
            not isinstance(value, str) or not value or "\n" in value or "\r" in value
            for value in values
        ):
            raise ValueError("Invalid installation settings")
        return cls(network, *values)


def reject_infrastructure(config: dict) -> None:
    """Keep application lifecycle operations independent of database server services."""
    if set(config.get("services", {})) & {
        "mongo",
        "mongo_init",
        "mongo-kb",
        "mongo_kb_init",
        "redis",
    }:
        raise ValueError(
            "Application deployment must not include MongoDB or Redis; use the separate mongo and redis commands"
        )


def private_uri(path: Path) -> str:
    """Read one explicitly selected owner-only credential file without following symlinks."""
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
        raise ValueError("Maintenance credentials must be in an owner-only regular file")
    value = path.read_text().strip()
    if not value or "\n" in value or "\r" in value:
        raise ValueError("Maintenance URI file must contain one nonempty URI")
    return value


def _includes_knowledgebase(scope: str, collection: str | None) -> bool:
    """Return whether the selected index operations can reach a knowledgebase collection."""
    return scope != "application" and not (collection or "").startswith(
        ("primary.", "identity.", "bam.")
    )


class Installer:
    """Build, validate and start a selected installation without resetting existing data."""

    def __init__(
        self,
        profile: Profile,
        options: Options,
        *,
        console: Console | None = None,
        runner: Runner | None = None,
    ) -> None:
        self.profile = profile
        self.options = options
        self.console = console or Console()
        self.runner = runner or Runner(profile.process_env)
        self.compose = Compose(profile, self.runner)

    def plan(self) -> None:
        """Describe selected stages using local metadata only; perform no writes or subprocesses."""
        self.options.validate()
        self.profile.validate()
        self.console.log(
            f"Environment: {self.profile.environment}; project: {self.profile.project}; image: {self.profile.process_env['COYOTE4_IMAGE_TAG']}"
        )
        for path in self.profile.files:
            self.console.log(
                f"Compose: {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path.name}"
            )
        selected = [
            step
            for step in STEPS
            if step in self.options.steps and not (step == "build" and self.options.skip_build)
        ]
        self.console.log("Stages: " + " → ".join(selected))
        if self.options.collection:
            self.console.log(f"Index collection: {self.options.collection}")
        self.console.log(
            "Existing databases are preserved. Partial installations and index conflicts stop deployment."
        )
        self.console.log("Plan only: no Docker, service connections or filesystem changes.")

    def _check(
        self, name: str, *arguments: str, capture: bool = False, maintenance: str = ""
    ) -> str:
        return self._execute(
            ["-m", "deploy.installer.checks", name, *arguments],
            capture=capture,
            maintenance=maintenance,
        )

    def _execute(
        self,
        arguments: list[str],
        *,
        capture: bool = False,
        maintenance: str = "",
        extra_env: dict[str, str] | None = None,
    ) -> str:
        extra = dict(extra_env or {})
        if maintenance:
            extra["KNOWLEDGEBASE_MONGO_URI"] = maintenance
        options = [argument for key in extra for argument in ("-e", key)]
        return self.compose.run(
            ["run", "--rm", "--no-deps", "-T", *options, "api", "python3", *arguments],
            capture=capture,
            extra_env=extra,
        )

    def run(self) -> None:
        """Execute selected stages in order, preserving required gates and stopping on failure."""
        self.options.validate()
        self.profile.validate()
        options = self.options
        selected = set(options.steps)
        identity_uri = (
            private_uri(options.identity_maintenance_uri_file)
            if options.identity_maintenance_uri_file
            else ""
        )
        knowledge_uri = (
            private_uri(options.knowledgebase_maintenance_uri_file)
            if options.knowledgebase_maintenance_uri_file
            else ""
        )
        self.console.log(
            f"Coyote4 installation — {self.profile.environment} / {self.profile.project}"
        )
        if self.profile.environment == "prod" and "build" in selected and not options.skip_build:
            self.runner.environment["GIT_COMMIT"] = self.runner.production_revision()
        elif not self.runner.environment.get("GIT_COMMIT"):
            self.runner.environment["GIT_COMMIT"] = self.runner.run(
                ["git", "rev-parse", "HEAD"], label="Source revision", capture=True
            ).strip()
        config = self.compose.config()
        reject_infrastructure(config)
        self.compose.validate()
        target = Target.from_config(config)
        if "build" in selected and not options.skip_build:
            verify_compose_artifacts(config, ROOT / "release.toml")
        if (
            selected & {"network", "validate", "bootstrap", "indexes", "start"}
            or options.with_knowledgebase_indexes
            or knowledge_uri
        ):
            self._check_network(target.network)
        if "directories" in selected:
            self.console.log("Preparing application storage", "STEP")
            prepare(config)
        if "build" in selected and not options.skip_build:
            self.console.log("Building versioned application images", "STEP")
            self.compose.run(["build"])
        if self.profile.environment == "prod" and selected & {
            "validate",
            "bootstrap",
            "indexes",
            "start",
        }:
            self.compose.verify_installed_image()
        if "start" in selected:
            self.console.log("Checking Redis connectivity from the API container", "STEP")
            self._check("redis")
        self._apply(target, identity_uri=identity_uri, knowledge_uri=knowledge_uri)
        self.console.complete()

    def _apply(self, target: Target, *, identity_uri: str = "", knowledge_uri: str = "") -> None:
        """Apply the shared configuration, bootstrap and index gates to either runtime."""
        options = self.options
        selected = set(options.steps)
        state = "unchecked"
        if selected & {"validate", "bootstrap", "indexes", "start"}:
            self.console.log(
                "Validating configuration, database access and installation state", "STEP"
            )
            if identity_uri:
                self._execute(
                    [
                        "-m",
                        "scripts.database.manage_mongo_roles",
                        "--maintenance-uri-env",
                        "COYOTE_INSTALL_IDENTITY_URI",
                        "--apply",
                    ],
                    extra_env={"COYOTE_INSTALL_IDENTITY_URI": identity_uri},
                )
            self._check("configuration")
            output = self._check("state", capture=True).strip().splitlines()
            state = output[-1] if output else ""
            if state not in {"fresh", "existing"}:
                raise ValueError("Unrecognized target state; stopping before bootstrap")
        install_knowledgebase = (
            state == "fresh" and "bootstrap" in selected and not options.skip_knowledgebase
        )
        kb_indexes = options.with_knowledgebase_indexes and _includes_knowledgebase(
            "all", options.collection
        )
        if not knowledge_uri and (install_knowledgebase or kb_indexes):
            knowledge_uri = self.profile.knowledgebase_maintenance_uri()
        if knowledge_uri:
            self._check_index_credential(knowledge_uri)
        if "indexes" in selected:
            if options.with_knowledgebase_indexes and options.collection:
                self._indexes(knowledge_uri, "all", collection=options.collection)
            else:
                self._indexes(collection=options.collection)
        if options.with_knowledgebase_indexes and not options.collection:
            self._indexes(knowledge_uri, "knowledgebase")
        full_plan_applied = "indexes" in selected and not options.collection
        initializing = state == "fresh" and "bootstrap" in selected and not options.skip_users
        if initializing and not full_plan_applied:
            self._check("indexes-ready")
        if "bootstrap" in selected:
            if state == "fresh":
                self.console.log(
                    "Installing factory records into the verified empty target", "STEP"
                )
                arguments = [
                    "scripts/bootstrap/bootstrap_database.py",
                    "--require-empty-target",
                    "--db",
                    target.application_db,
                    "--identity-db",
                    target.identity_db,
                ]
                for name in (
                    "system_admin_username",
                    "system_admin_email",
                    "superuser_username",
                    "superuser_email",
                ):
                    if value := getattr(options, name):
                        arguments.extend(["--" + name.replace("_", "-"), value])
                for name in ("skip_users", "skip_application", "skip_knowledgebase"):
                    if getattr(options, name):
                        arguments.append("--" + name.replace("_", "-"))
                self._execute(arguments, maintenance=knowledge_uri if install_knowledgebase else "")
                if not options.skip_users:
                    state = "existing"
            else:
                self.console.log(
                    "Existing deployment: factory bootstrap skipped; accounts and data preserved"
                )
        if "start" in selected:
            if state != "existing" and not options.skip_users:
                raise ValueError("Initial accounts are missing; run bootstrap first")
            if not full_plan_applied and not initializing:
                self._check("indexes-ready")
            self._start()
        if "health" in selected:
            self.console.log("Checking the API and frontend through the published proxy", "STEP")
            self._check_http(target.local_url + "/api/v1/health", label="API health check")
            self._check_http(
                target.local_url + "/", label="Frontend health check", discard_body=True
            )
            self.console.log(f"Local application (published proxy port): {target.local_url}/")
            self.console.log(f"Public application (PUBLIC_BASE_URL): {target.public_url}/")

    def _check_http(
        self,
        url: str,
        *,
        label: str,
        retries: int = 6,
        timeout: int = 15,
        discard_body: bool = False,
    ) -> None:
        """Probe one local URL, allowing startup time for its listener and transient HTTP errors."""
        for remaining in range(retries, -1, -1):
            try:
                self.runner.run(
                    [
                        "curl",
                        "--fail",
                        "--silent",
                        "--show-error",
                        "--retry",
                        str(remaining),
                        "--retry-delay",
                        "2",
                        "--max-time",
                        str(timeout),
                        *(["--output", "/dev/null"] if discard_body else []),
                        url,
                    ],
                    label=label,
                )
                return
            except CommandFailure as error:
                # Older curl releases do not retry a refused connection (exit 7).
                if error.returncode != 7 or not remaining:
                    raise
                time.sleep(2)

    def _start(self) -> None:
        self.console.log("Starting application services and waiting for health", "STEP")
        self.compose.up_and_wait(no_build=True)
        self.compose.run(["ps"])

    def _check_network(self, network: str) -> None:
        driver = self.runner.run(
            ["docker", "network", "inspect", network, "--format", "{{.Driver}}"],
            label="External network inspection (provision the bridge first)",
            capture=True,
        ).strip()
        if driver != "bridge":
            raise ValueError("Application network must use the bridge driver")

    def _check_index_credential(self, uri: str) -> None:
        self._execute(
            ["-m", "deploy.installer.checks", "maintenance"],
            extra_env={KB_MAINTENANCE_URI: uri},
        )

    def manage_indexes(
        self,
        operation: str,
        scope: str,
        collection: str | None,
        credential_file: Path | None,
        *,
        retire_index: str | None = None,
    ) -> None:
        """Run index maintenance in the prepared release without deploying application services."""
        self.profile.validate()
        if self.profile.mode == "docker":
            config = self.compose.config()
            reject_infrastructure(config)
            self.compose.validate()
            self._check_network(Target.from_config(config).network)
        uri = private_uri(credential_file) if credential_file else ""
        if (
            not credential_file
            and operation in {"apply", "retire"}
            and _includes_knowledgebase(scope, collection)
        ):
            uri = self.profile.knowledgebase_maintenance_uri()
        if uri:
            self._check_index_credential(uri)
        self._indexes(
            uri, scope, collection=collection, operation=operation, retire_index=retire_index
        )

    def _indexes(
        self,
        maintenance: str = "",
        scope: str = "",
        *,
        collection: str | None = None,
        operation: str = "apply",
        retire_index: str | None = None,
    ) -> None:
        arguments = ["--scope", scope] if scope else []
        if collection is not None:
            arguments.extend(["--collection", collection])
        if operation == "apply":
            arguments.append("--summary")
        if operation == "retire" and retire_index is not None:
            arguments.extend(["--index", retire_index, "--confirm-index-name", retire_index])
        self.console.log(
            f"MongoDB indexes: {operation} {scope or 'application'}"
            + (f" / {collection}" if collection else ""),
            "STEP",
        )
        self._execute(
            [
                "scripts/database/manage_mongo_indexes.py",
                operation,
                *arguments,
            ],
            maintenance=maintenance,
        )
