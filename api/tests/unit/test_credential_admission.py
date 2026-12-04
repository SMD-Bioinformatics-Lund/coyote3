"""Distributed credential admission using an isolated, socket-only Redis process."""

import logging
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import redis
from coyote_api.infra.cache import RedisCacheBackend


def test_workers_share_admissions_and_expiry(tmp_path):
    executable = shutil.which("redis-server")
    if executable is None:
        pytest.skip("redis-server is required for distributed admission checks")
    socket = tmp_path / "r.sock"
    server = subprocess.Popen(
        [
            executable,
            "--port",
            "0",
            "--unixsocket",
            str(socket),
            "--save",
            "",
            "--appendonly",
            "no",
            "--dir",
            str(tmp_path),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    clients = [redis.Redis(unix_socket_path=str(socket)) for _ in range(2)]
    try:
        for _ in range(100):
            if server.poll() is not None:
                pytest.fail("Isolated Redis exited before becoming ready")
            try:
                if clients[0].ping():
                    break
            except redis.ConnectionError:
                time.sleep(0.02)
        workers = [
            RedisCacheBackend(
                client=c,
                key_prefix="synthetic",
                default_timeout=10,
                logger=logging.getLogger(__name__),
            )
            for c in clients
        ]

        def take(i):
            return workers[i % 2].take_token("shared", capacity=4, window_seconds=2)

        with ThreadPoolExecutor(max_workers=8) as pool:
            burst = list(pool.map(take, range(16)))
        assert burst.count((True, 0)) == 4
        assert burst.count((False, 1)) == 12
        time.sleep(0.55)
        assert take(0) == (True, 0)
        assert take(1) == (False, 1)

        def reserve(i, ip="ip", account="account"):
            return workers[i % 2].reserve_credentials(
                "login", [ip, account, ip + account], limits=[8, 2, 2], window=2
            )

        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(reserve, range(16)))
        assert sum(delay == 0 for delay, _, _ in outcomes) == 2
        assert sum(first for _, first, _ in outcomes) == 1
        assert reserve(0, ip="elsewhere")[0] > 0
        assert reserve(1, account="other")[0] == 0
        time.sleep(2.1)
        delay, _, epochs = reserve(0)
        assert delay == 0
        workers[1].complete_login(["ip", "account", "ipaccount"], epochs, [8, 2, 2])
        assert reserve(0)[0] == 0
        assert reserve(0)[0] == 0
        assert reserve(0)[0] > 0
    finally:
        server.terminate()
        server.wait(timeout=5)
        for client in clients:
            client.close()


def test_saturation_and_redis_outage_do_not_start_verification(monkeypatch):
    from threading import BoundedSemaphore
    from types import SimpleNamespace
    from unittest.mock import Mock

    from coyote_api.security import credential_limit, passwords
    from fastapi import HTTPException
    from starlette.requests import Request

    slot = BoundedSemaphore(1)
    monkeypatch.setattr(passwords, "_slots", slot)
    encoder = Mock(return_value="encoded")
    monkeypatch.setattr(passwords, "_hasher", SimpleNamespace(hash=encoder))
    with slot, pytest.raises(HTTPException) as busy:
        passwords.hash_password("synthetic")
    assert busy.value.status_code == 503
    encoder.assert_not_called()
    assert passwords.hash_password("synthetic") == "encoded"

    store = Mock()
    store.reserve_credentials.side_effect = redis.ConnectionError("unavailable")
    monkeypatch.setattr(credential_limit.runtime_app, "cache", store)
    monkeypatch.setattr(credential_limit.runtime_app, "config", {"SECRET_KEY": "synthetic-only"})
    req = Request({"type": "http", "client": ("192.0.2.1", 1), "headers": []})
    req.state.authenticated_user = SimpleNamespace(username="synthetic-user")
    with pytest.raises(HTTPException) as unavailable:
        credential_limit.password_change_limit(req)
    assert unavailable.value.status_code == 503
    assert int(unavailable.value.headers["Retry-After"]) > 0
    operation, keys = store.reserve_credentials.call_args.args
    assert operation == "password-change" and all("synthetic-user" not in key for key in keys)


@pytest.mark.parametrize(
    "status,work,delay", [(401, 0.02, 0.23), (401, 0.4, None), (503, 0.02, None), (200, 0.02, None)]
)
def test_login_delays_only_fast_credential_denials(monkeypatch, status, work, delay):
    """Timing padding runs before FastAPI returns the denial, without holding a worker."""
    from unittest.mock import AsyncMock

    from coyote_api.security import credential_limit
    from fastapi import Depends, FastAPI, HTTPException
    from fastapi.testclient import TestClient

    clock = iter((0.0, work))
    wait = AsyncMock()
    monkeypatch.setattr(credential_limit, "monotonic", lambda: next(clock))
    monkeypatch.setattr(credential_limit, "sleep", wait)
    monkeypatch.setattr(
        credential_limit.runtime_app,
        "config",
        {
            "TESTING": True,
            "AUTH_FAILURE_FLOOR_MS": 250,
        },
    )
    app = FastAPI()

    @app.post("/session", dependencies=[Depends(credential_limit.login_limit)])
    def login():
        if status != 200:
            raise HTTPException(status, "Invalid credentials")
        return {"authenticated": True}

    with TestClient(app) as client:
        response = client.post(
            "/session",
            json={
                "username": "synthetic",
                "provider": "local",
                "password": "synthetic",
            },
        )
    assert response.status_code == status
    if delay is None:
        wait.assert_not_awaited()
    else:
        wait.assert_awaited_once_with(pytest.approx(delay))
