# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Configuration and readiness for deployments using Docker Compose 1.29."""

from __future__ import annotations

import time

from .process import Runner


def _volume(value: str) -> dict:
    """Convert a resolved Linux mount, including anonymous and named volumes."""
    location, separator, mode = value.rpartition(":")
    if not separator or mode.startswith("/"):
        location, mode = value, ""
    source, _, target = location.rpartition(":")
    if not target.startswith("/"):
        raise ValueError("Invalid container mount target in Compose configuration")
    mount = {
        "type": "bind" if source.startswith("/") else "volume",
        "target": target,
        "read_only": "ro" in mode.split(","),
    }
    if source:
        mount["source"] = source
    return mount


def _port(value: str | int) -> dict:
    """Read a published port, including the unbracketed IPv6 emitted by v1."""
    address, _, protocol = str(value).partition("/")
    *binding, target = address.rsplit(":", 2)
    port = {"target": target, "protocol": protocol or "tcp"}
    if binding:
        port["published"] = binding[-1]
    if len(binding) == 2:
        port["host_ip"] = binding[0].strip("[]")
    return port


def load_config(text: str) -> dict:
    """Return the resolved model consumed by the shared deployment and storage checks."""
    try:
        import yaml
    except ImportError:
        raise RuntimeError("Compose 1.29 requires PyYAML in the installer interpreter") from None
    try:
        model = yaml.safe_load(text)
    except yaml.YAMLError:
        # YAML diagnostics may quote lines containing resolved credentials.
        raise ValueError("Compose returned invalid configuration YAML") from None
    if not isinstance(model, dict) or not isinstance(model.get("services"), dict):
        raise ValueError("Resolved Compose configuration must contain a services mapping")
    for service in model["services"].values():
        if not isinstance(service, dict):
            raise ValueError("Resolved Compose services must be mappings")
        if "volumes" in service:
            service["volumes"] = [
                _volume(item) if isinstance(item, str) else item for item in service["volumes"]
            ]
        if "ports" in service:
            service["ports"] = [
                _port(item) if isinstance(item, (str, int)) else item for item in service["ports"]
            ]
    return model


def wait_for_containers(runner: Runner, containers: list[str], *, timeout: int) -> None:
    """Wait up to timeout seconds for each selected container's running and health states."""
    template = (
        "{{.Name}} {{.State.Status}} "
        "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}"
    )
    deadline = time.monotonic() + timeout
    while True:
        result = runner.run(
            ["docker", "inspect", "--type", "container", "--format", template, *containers],
            label="Container readiness",
            capture=True,
        )
        rows = result.splitlines()
        if len(rows) != len(containers):
            raise RuntimeError("Missing container state during Compose startup")
        failures = []
        pending = []
        for row in rows:
            name, state, health = row.split()
            if state in {"exited", "dead", "removing", "paused"} or health == "unhealthy":
                failures.append(f"{name} ({state}, {health})")
            elif state != "running" or health not in {"healthy", "none"}:
                pending.append(f"{name} ({state}, {health})")
        if failures:
            message = "Containers failed startup: " + ", ".join(failures)
            if pending:
                message += ". Still waiting for: " + ", ".join(pending)
            raise RuntimeError(message)
        if not pending:
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError(f"Timed out waiting for containers: {', '.join(pending)}")
        time.sleep(min(1, remaining))
