# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Measure API admission round trips on a private, socket-only Redis process."""

import logging
import shutil
import statistics
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

import redis
from coyote_api.infra.cache import RedisCacheBackend


def _measure(label: str, operation: Callable[[], object]) -> None:
    """Report median and 95th-percentile microseconds after warming the connection."""
    for _ in range(100):
        operation()
    durations = []
    for _ in range(3000):
        start = time.perf_counter_ns()
        operation()
        durations.append((time.perf_counter_ns() - start) / 1000)
    p95 = statistics.quantiles(durations, n=100, method="inclusive")[94]
    print(f"{label}: median={statistics.median(durations):.1f} us p95={p95:.1f} us")


def main() -> None:
    """Benchmark the same global quota with and without pre-authentication admission."""
    executable = shutil.which("redis-server")
    if not executable:
        raise SystemExit("Install redis-server locally to run this synthetic benchmark")
    cache_dir = Path(".cache")
    cache_dir.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="auth-bench-", dir=cache_dir) as directory:
        private_dir = Path(directory).resolve()
        socket = private_dir / "redis.sock"
        with (
            subprocess.Popen(
                [
                    executable,
                    "--port",
                    "0",
                    "--unixsocket",
                    str(socket),
                    "--unixsocketperm",
                    "700",
                    "--dir",
                    str(private_dir),
                    "--save",
                    "",
                    "--appendonly",
                    "no",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ) as server,
            redis.Redis(unix_socket_path=str(socket)) as client,
        ):
            try:
                for _ in range(100):
                    if server.poll() is not None:
                        raise RuntimeError("Private Redis failed to start")
                    try:
                        if client.ping():
                            break
                    except redis.ConnectionError:
                        time.sleep(0.02)
                else:
                    raise RuntimeError("Private Redis did not become ready")
                backend = RedisCacheBackend(
                    client=client,
                    key_prefix="bench",
                    default_timeout=60,
                    logger=logging.getLogger(__name__),
                )

                def authenticated() -> None:
                    backend.take_token("preauth:local", window_seconds=60, capacity=100000)
                    backend.take_token("user:synthetic", window_seconds=60, capacity=100000)

                print(
                    f"Redis {client.info('server')['redis_version']}, Unix socket, 3000 sequential calls per workload"
                )
                _measure(
                    "Single token-bucket admission",
                    lambda: backend.take_token(
                        "user:synthetic", window_seconds=60, capacity=100000
                    ),
                )
                _measure("Pre-authentication and authenticated quotas", authenticated)
                _measure(
                    "Three-dimension credential reservation",
                    lambda: backend.reserve_credentials(
                        "login",
                        ["ip", "identity", "pair"],
                        limits=[10000, 10000, 10000],
                        window=60,
                    ),
                )
            finally:
                server.terminate()


def measure_login_denials() -> None:
    """Compare HTTP denial paths with in-memory synthetic identities and a local LDAP double."""
    from types import SimpleNamespace
    from unittest.mock import patch

    from coyote_api.app.deps import services
    from coyote_api.interfaces.http.v1.operations import auth
    from coyote_api.security import auth_service, credential_limit, passwords
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    password_hash = passwords.hash_password("synthetic original credential")
    identities = {
        "local": {"password": password_hash, "auth_type": ["local"]},
        "inactive": {"is_active": False, "auth_type": ["local"]},
        "directory@example.invalid": {"auth_type": ["ldap"]},
        "wrong-provider": {"auth_type": ["ldap"]},
    }
    inputs = {
        "local": "local",
        "unknown": "local",
        "inactive": "local",
        "wrong-provider": "local",
        "directory@example.invalid": "ldap",
        "absent@example.invalid": "ldap",
    }
    durations: dict[str, list[float]] = {name: [] for name in inputs}
    app = FastAPI()
    app.include_router(auth.router)
    with (
        patch.object(
            credential_limit.runtime_app, "config", {"TESTING": True, "AUTH_FAILURE_FLOOR_MS": 250}
        ),
        patch.object(auth_service, "_lookup_user_doc", lambda name, **_: identities.get(name)),
        patch.object(auth_service, "_ldap_authenticate", return_value=False),
        patch.object(auth, "ldap_manager", SimpleNamespace(is_configured=True)),
        patch.object(services, "get_audit_service", return_value=None),
        TestClient(app) as client,
    ):
        for iteration in range(13):
            for name, provider in inputs.items():
                start = time.perf_counter()
                response = client.post(
                    "/api/v1/auth/sessions",
                    json={
                        "username": name,
                        "provider": provider,
                        "password": "synthetic incorrect credential",
                    },
                )
                if (
                    response.status_code != 401
                    or response.json()["detail"]["error"] != "Invalid credentials"
                ):
                    raise RuntimeError("Unexpected authentication response")
                if iteration:
                    durations[name].append((time.perf_counter() - start) * 1000)
    for name, values in durations.items():
        p95 = statistics.quantiles(values, n=100, method="inclusive")[94]
        print(f"{name}: n={len(values)} median={statistics.median(values):.1f} ms p95={p95:.1f} ms")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--login-denials", action="store_true", help="Measure the synthetic HTTP denial paths"
    )
    if parser.parse_args().login_denials:
        measure_login_denials()
    else:
        main()
