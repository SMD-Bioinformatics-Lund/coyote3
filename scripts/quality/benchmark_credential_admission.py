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
                    backend.increment_window("preauth:local", window_seconds=60)
                    backend.increment_window("user:synthetic", window_seconds=60)

                print(
                    f"Redis {client.info('server')['redis_version']}, Unix socket, 3000 sequential calls per workload"
                )
                _measure(
                    "Original authenticated quota",
                    lambda: backend.increment_window("user:synthetic", window_seconds=60),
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


if __name__ == "__main__":
    main()
