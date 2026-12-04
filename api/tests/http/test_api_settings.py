"""Security-sensitive API settings behavior tests."""

from __future__ import annotations

import pytest
from coyote_api.config import security


def test_production_requires_explicit_secret_key():
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ENV_NAME", "production")
        with pytest.raises(RuntimeError, match="SECRET_KEY"):
            security.get_api_secret_key({})


def test_production_requires_explicit_internal_api_token():
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ENV_NAME", "production")
        with pytest.raises(RuntimeError, match="INTERNAL_API_TOKEN"):
            security.get_internal_api_token({"SECRET_KEY": "x"})


def test_non_production_allows_dev_fallbacks():
    config = {"ENV_NAME": "testing"}

    assert security.get_api_secret_key(config) == "coyote4-api-dev-only"
    assert security.get_internal_api_token(config) == ""
    assert security.get_api_session_cookie_secure(config) is False


def test_production_session_cookie_secure_defaults_true():
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ENV_NAME", "production")
        assert security.get_api_session_cookie_secure({}) is True


def test_session_cookie_secure_follows_browser_facing_scheme():
    """HTTPS uses a secure cookie while explicit local HTTP can proceed."""
    assert security.get_api_session_cookie_secure({}, request_scheme="https") is True
    assert (
        security.get_api_session_cookie_secure({"ENV_NAME": "dev"}, request_scheme="http") is False
    )
    assert (
        security.get_api_session_cookie_secure({"ENV_NAME": "prod"}, request_scheme="http") is True
    )


def test_production_rejects_placeholder_secret_and_token():
    """Production mode rejects known CI/dev placeholder values."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ENV_NAME", "production")
        with pytest.raises(RuntimeError, match="Insecure production setting for SECRET_KEY"):
            security.get_api_secret_key({"SECRET_KEY": "ci-test-secret-key"})

        with pytest.raises(
            RuntimeError, match="Insecure production setting for INTERNAL_API_TOKEN"
        ):
            security.get_internal_api_token({"INTERNAL_API_TOKEN": "ci-test-internal-token"})


@pytest.mark.parametrize(
    "mode,peers,origin,scheme,valid",
    [
        ("direct", "", "https://example.invalid", "", True),
        ("direct", None, "https://example.invalid", "", False),
        ("trusted-proxy", "127.0.0.1,::1", "https://example.invalid", "", True),
        ("docker-proxy", "127.0.0.1", "https://example.invalid", "https", False),
        ("docker-proxy", "192.0.2.3", "https://example.invalid", "https", True),
        ("docker-proxy", "192.0.2.3", "https://example.invalid", "http", False),
        ("docker-proxy", "192.0.2.3", "http://example.invalid", "https", False),
        ("trusted-proxy", "::/0", "https://example.invalid", "", False),
        ("", "192.0.2.3", "https://example.invalid", "", False),
    ],
)
def test_production_ingress_configuration(monkeypatch, mode, peers, origin, scheme, valid):
    from coyote_api.config.runtime_settings import _validate_forwarded_peers

    monkeypatch.setenv("ENV_NAME", "production")
    monkeypatch.setenv("COYOTE4_INGRESS_MODE", mode)
    monkeypatch.setenv("PUBLIC_BASE_URL", origin)
    monkeypatch.setenv("COYOTE4_NGINX_PUBLIC_SCHEME", scheme)
    if peers is None:
        monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    else:
        monkeypatch.setenv("FORWARDED_ALLOW_IPS", peers)
    if valid:
        _validate_forwarded_peers()
    else:
        with pytest.raises(RuntimeError):
            _validate_forwarded_peers()
