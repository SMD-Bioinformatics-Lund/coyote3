# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Manage MongoDB and Redis independently from application installation."""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from .compose import Compose
from .config import ROOT, Profile, environment_name, native_environment
from .process import Console, Runner


def _mongo_memory_limits(memory: str | int, combined: str | int) -> None:
    """Validate positive Docker byte sizes and a bounded combined RAM and swap budget."""

    def byte_size(value: str | int, name: str) -> int:
        match = re.fullmatch(r"([0-9]+)(b|[kmg]b?)?", str(value).strip().lower())
        if not match or int(match[1]) == 0:
            raise ValueError(f"{name} must be a positive finite Docker memory size, e.g. 8g")
        return int(match[1]) * 1024 ** {"": 0, "b": 0, "k": 1, "m": 2, "g": 3}[(match[2] or "")[:1]]

    physical = byte_size(memory, "MONGO_CONTAINER_MEM_LIMIT")
    if byte_size(combined, "MONGO_CONTAINER_MEMSWAP_LIMIT") < physical:
        raise ValueError("MONGO_CONTAINER_MEMSWAP_LIMIT must be at least MONGO_CONTAINER_MEM_LIMIT")


def _mongo_ports(environment: dict[str, str], prefix: str, default_port: int) -> list[str]:
    """Build Docker host publications with one TCP port per configured interface."""
    raw_port = environment.get(f"{prefix}_PORT") or str(default_port)
    if not re.fullmatch(r"[0-9]{1,5}", raw_port) or not 1 <= int(raw_port) <= 65535:
        raise ValueError(f"{prefix}_PORT must be an integer from 1 to 65535")
    addresses = []
    for value in (environment.get(f"{prefix}_BIND_ADDRESS") or "127.0.0.1").split(","):
        value = value.strip()
        if value.startswith("[") and value.endswith("]") and ":" in value:
            value = value[1:-1]
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            raise ValueError(
                f"{prefix}_BIND_ADDRESS must contain comma-separated IP addresses"
            ) from None
        if getattr(address, "scope_id", None):
            raise ValueError(f"{prefix}_BIND_ADDRESS requires IPv6 addresses without zone IDs")
        if address in addresses:
            continue
        if any(
            a.version == address.version and (a.is_unspecified or address.is_unspecified)
            for a in addresses
        ):
            raise ValueError(
                f"{prefix}_BIND_ADDRESS mixes a wildcard with a specific address of the same family"
            )
        addresses.append(address)
    hosts = [f"[{address}]" if address.version == 6 else str(address) for address in addresses]
    return [f"{host}:{int(raw_port)}:27017" for host in hosts]


@contextmanager
def _mongo_profile(profile: Profile, publications: dict[str, list[str]]) -> Iterator[Profile]:
    """Expand Mongo port lists before Compose parses them, preserving source-relative mounts.

    The private transient manifest contains only the shipped template and validated
    bindings. Compose resolves credentials from the selected env file at execution.
    """
    prefixes = {"mongo": "COYOTE4_MONGO", "mongo-kb": "KNOWLEDGEBASE_MONGO"}
    if all(len(ports) == 1 for ports in publications.values()):
        environment = dict(profile.process_env)
        for service, ports in publications.items():
            address, port, _ = ports[0].rsplit(":", 2)
            environment[f"{prefixes[service]}_BIND_ADDRESS"] = address
            environment[f"{prefixes[service]}_PORT"] = port
        yield replace(profile, process_env=environment)
        return
    try:
        import yaml
    except ImportError:
        raise RuntimeError(
            "Multiple MongoDB bind addresses require PyYAML in the installer interpreter"
        ) from None
    source, *overlays = profile.files
    template = yaml.safe_load(source.read_text())
    for service, ports in publications.items():
        template["services"][service]["ports"] = ports
    with TemporaryDirectory(prefix="coyote-mongo-compose-") as directory:
        manifest = Path(directory) / source.name
        manifest.write_text(json.dumps(template))
        yield replace(profile, files=(manifest, *overlays), compose_directory=source.parent)


class InfrastructureCompose(Compose):
    """Validate server credentials without requiring application secrets or an API service."""

    def __init__(self, profile: Profile, runner: Runner, selected: tuple[str, ...]) -> None:
        super().__init__(profile, runner)
        self.selected = selected

    def _selected_services(self) -> dict:
        """Resolve only the server and initializer this operation will run, even on Compose v1."""
        services = self.config()["services"]
        if set(services) - {"mongo", "mongo_init", "mongo-kb", "mongo_kb_init", "redis"}:
            raise ValueError("Infrastructure commands accept MongoDB or Redis services only")
        missing = set(self.selected).difference(services)
        if missing:
            raise ValueError(f"Compose is missing selected services: {', '.join(sorted(missing))}")
        return {name: services[name] for name in self.selected}

    def validate(self) -> None:
        """Reject incomplete server configuration before startup."""
        for name, service in self._selected_services().items():
            if name != "redis":
                _mongo_memory_limits(service.get("mem_limit", ""), service.get("memswap_limit", ""))
            environment = service.get("environment") or {}
            required = (
                ("REDIS_PASSWORD",)
                if name == "redis"
                else ("MONGO_ROOT_USERNAME", "MONGO_ROOT_PASSWORD")
                if name.endswith("init")
                else (
                    "MONGO_INITDB_ROOT_USERNAME",
                    "MONGO_INITDB_ROOT_PASSWORD",
                    "MONGO_APP_USER",
                    "MONGO_APP_PASSWORD",
                )
            )
            for key in required:
                value = str(environment.get(key) or "")
                if not value or "CHANGE_ME" in value or "${" in value:
                    raise ValueError(f"{name}: set {key} in the server environment file")
                if "PASSWORD" in key and len(value) < 16:
                    raise ValueError(f"{name}: {key} must contain at least 16 characters")

    def prepare_storage(self) -> None:
        """Require provisioned server bind mounts; never create root-owned database storage."""
        for service in self._selected_services().values():
            for mount in service.get("volumes", []):
                if mount.get("type") == "bind" and not Path(mount["source"]).exists():
                    raise ValueError(
                        f"Provision the server bind mount for {mount['target']} before startup"
                    )


def main(service: str, argv: list[str]) -> int:
    """Run one explicitly selected server lifecycle operation, preserving its data.

    Native mode controls a provisioned systemd service and never installs database
    software or changes its users. Docker mode uses the independent server Compose
    definitions, including the existing MongoDB replica-set initialization.
    """
    parser = argparse.ArgumentParser(prog=f"install.sh {service}", description=__doc__)
    parser.add_argument("operation", choices=("plan", "start", "stop", "restart", "status", "logs"))
    parser.add_argument("--mode", choices=("native", "docker"), required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--environment", type=environment_name)
    parser.add_argument("--project", help="Independent Docker project name")
    parser.add_argument(
        "--legacy", action="store_true", help="Use maintained older-host Docker runtime definitions"
    )
    parser.add_argument("--unit", help="Existing native systemd service name")
    parser.add_argument("--user", action="store_true", help="Use the native user's systemd manager")
    parser.add_argument(
        "--knowledgebase",
        action="store_true",
        help="Select the separate MongoDB knowledgebase server",
    )
    parser.add_argument(
        "--overlay", type=Path, action="append", help="Docker server overlay, for example Redis TLS"
    )
    args = parser.parse_args(argv)
    if args.knowledgebase and service != "mongo":
        parser.error("--knowledgebase applies only to MongoDB")
    if args.mode == "docker" and (args.unit or args.user):
        parser.error("--unit and --user apply only to native services")
    if args.mode == "native" and (args.project or args.overlay or args.legacy):
        parser.error("--project, --overlay and --legacy apply only to Docker services")
    environment = native_environment(args.env_file.resolve(strict=True))
    selected = environment_name(args.environment or environment.get("ENV_NAME", "production"))
    if (
        args.environment
        and environment.get("ENV_NAME")
        and selected != environment_name(environment["ENV_NAME"])
    ):
        raise ValueError("--environment disagrees with ENV_NAME")
    runner = Runner(environment)
    console = Console()
    if args.mode == "native":
        key = (
            "KNOWLEDGEBASE_MONGO_UNIT" if args.knowledgebase else f"COYOTE4_{service.upper()}_UNIT"
        )
        unit = args.unit or environment.get(key)
        if not unit or not re.fullmatch(r"[A-Za-z0-9_@.:-]+\.service", unit):
            raise ValueError(f"Select the provisioned native service with --unit or {key}")
        console.log(f"Native {service}: {args.operation} / {unit}")
        if args.operation == "plan":
            return 0
        user = ["--user"] if args.user else []
        if args.operation == "logs":
            command = ["journalctl", *user, "--unit", unit, "--lines=100", "--no-pager"]
        else:
            command = ["systemctl", *user, args.operation, "--", unit]
        runner.run(
            command,
            label=f"Native {service} {args.operation}; systemd access must already be provisioned",
        )
        return 0

    name = "mongo-kb" if args.knowledgebase else service
    folder = "legacy" if service == "mongo" and args.legacy else "compose"
    overlays = (
        [ROOT / "deploy/legacy/docker-compose.redis.yml"]
        if service == "redis" and args.legacy
        else []
    ) + (args.overlay or [])
    if service == "mongo":
        memory = environment.get("MONGO_CONTAINER_MEM_LIMIT") or "8g"
        combined = environment.get("MONGO_CONTAINER_MEMSWAP_LIMIT") or memory
        if args.operation in {"plan", "start", "restart"}:
            _mongo_memory_limits(memory, combined)
        environment["MONGO_CONTAINER_MEMSWAP_LIMIT"] = combined
    profile = Profile.load(
        args.env_file,
        environment=selected,
        project=args.project
        or environment.get("COMPOSE_PROJECT_NAME")
        or f"coyote4-{selected}-{name}",
        files=[ROOT / "deploy" / folder / f"docker-compose.{service}.yml"],
        overlays=overlays,
        service_profiles=[name] if service == "mongo" else [],
        process_environment=environment,
    )
    console.log(f"Docker {name}: {args.operation} / {profile.project}")
    publications = {}
    if service == "mongo":
        publications = {
            "mongo": _mongo_ports(environment, "COYOTE4_MONGO", 27017),
            "mongo-kb": _mongo_ports(environment, "KNOWLEDGEBASE_MONGO", 27018),
        }
        console.log(f"Published TCP bindings (host to container): {', '.join(publications[name])}")
    if args.operation == "plan":
        console.log("Plan only: no service connections or filesystem changes")
        return 0
    if publications:
        with _mongo_profile(profile, publications) as selected_profile:
            return _operate(selected_profile, args.operation, name)
    return _operate(profile, args.operation, name)


def _operate(profile: Profile, operation: str, name: str) -> int:
    """Run the selected service lifecycle against the same manifest throughout."""
    initializer = {"mongo": "mongo_init", "mongo-kb": "mongo_kb_init"}.get(name)
    selected = (name, initializer) if initializer else (name,)
    engine = InfrastructureCompose(profile, Runner(profile.process_env), selected)
    if operation == "start":
        engine.validate()
        engine.up_and_wait(name)
        if initializer:
            engine.run(["run", "--rm", "--no-deps", initializer])
    elif operation == "status":
        engine.run(["ps", name])
    elif operation == "logs":
        engine.run(["logs", "--tail=100", name])
    else:
        engine.run([operation, name])
    return 0
