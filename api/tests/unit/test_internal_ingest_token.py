"""Host-owned authentication and policy for machine sample ingestion."""

from types import SimpleNamespace

import pytest
from coyote.application.operations.ingest_permissions import enforce_sample_ingest_permission
from coyote_api.infra.security.ingest_policy import SampleIngestPolicy
from coyote_api.security import access
from fastapi import HTTPException
from starlette.requests import Request


@pytest.fixture
def token_policy(monkeypatch):
    monkeypatch.setattr(
        access.runtime_app,
        "config",
        {
            "ENV_NAME": "development",
            "INTERNAL_API_TOKEN": "synthetic-internal-token",
            "LEGACY_INGEST_ENABLED": True,
            "LEGACY_INGEST_TOKEN": "synthetic-submit-token",
            "INGEST_SIGNING_KEY": "synthetic-signing-key",
            "LEGACY_INGEST_ASSAYS": ["synthetic"],
            "LEGACY_INGEST_ENVIRONMENTS": ["production", "development"],
        },
    )
    monkeypatch.setattr(
        access, "get_roles_repository", lambda: SimpleNamespace(get_all_roles=lambda: [])
    )
    monkeypatch.setattr(
        access,
        "get_permissions_repository",
        lambda: SimpleNamespace(
            get_all_permissions=lambda **kwargs: [
                {"permission_id": p}
                for p in ["internal.ingest:manage", "sample:edit:own", "user:create"]
            ]
        ),
    )


def request(token):
    headers = [] if token is None else [(b"x-coyote-internal-token", token.encode())]
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/internal/ingest/sample-bundle/upload",
            "headers": headers,
        }
    )


def test_expiring_machine_token_is_accepted_without_login(token_policy):
    from coyote_api.security.ingest_tokens import issue_token

    token = issue_token("synthetic-signing-key", "development")
    req = request(None)
    req.scope["headers"] = [(b"x-coyote-ingest-token", token.encode())]
    dependency = access.require_sample_ingest_access(req)
    user = next(dependency)
    try:
        assert user.username.startswith("ingest-token-")
        assert not user.is_superuser
        enforce_sample_ingest_permission(
            SimpleNamespace(
                policy_factory=lambda actor: SampleIngestPolicy(access.InternalIngestPrincipal)
            ),
            user,
            {"asp_id": "synthetic", "environment": "production"},
        )
        with pytest.raises(HTTPException):
            access._enforce_access(user, permission="user:create")
    finally:
        dependency.close()


def test_machine_principal_is_scoped_without_user_account(token_policy):
    dependency = access.require_sample_ingest_access(request("synthetic-submit-token"))
    user = next(dependency)
    try:
        assert user.username == "internal-ingest"
        assert not user.is_superuser
        enforce_sample_ingest_permission(
            SimpleNamespace(
                policy_factory=lambda actor: SampleIngestPolicy(access.InternalIngestPrincipal)
            ),
            user,
            {"asp_id": "synthetic", "environment": "development"},
        )
        enforce_sample_ingest_permission(
            SimpleNamespace(
                policy_factory=lambda actor: SampleIngestPolicy(access.InternalIngestPrincipal)
            ),
            user,
            {"asp_id": "synthetic", "environment": "production"},
        )
        with pytest.raises(HTTPException):
            access._enforce_access(user, permission="user:create")
    finally:
        dependency.close()


@pytest.mark.parametrize("token", ["", "wrong-token"])
def test_invalid_machine_token_fails_closed(token_policy, token):
    with pytest.raises(HTTPException) as denied:
        next(access.require_sample_ingest_access(request(token)))
    assert denied.value.status_code == 403


def test_user_session_authentication_remains_supported(monkeypatch):
    user = object()

    def dependency(req):
        yield user

    monkeypatch.setattr(access, "require_access", lambda **kwargs: dependency)
    assert list(access.require_sample_ingest_access(request(None))) == [user]


def test_repeated_internal_credentials_are_rejected(token_policy):
    req = request("synthetic-internal-token")
    req.scope["headers"].append((b"x-coyote-internal-token", b"second-test-credential"))
    with pytest.raises(HTTPException) as invalid:
        access._require_internal_token(req)
    assert invalid.value.status_code == 401


def test_legacy_allowlist_and_reference_actor_are_least_privilege(token_policy, monkeypatch):
    monkeypatch.setitem(access.runtime_app.config, "LEGACY_INGEST_ASSAYS", ["synthetic-a"])
    policy = SampleIngestPolicy(access.InternalIngestPrincipal)
    with_user = access.require_sample_ingest_access(request("synthetic-submit-token"))
    try:
        user = next(with_user)
        assert policy.permission_allowed(
            user, "sample:edit:own", context={"asp_id": "synthetic-a", "environment": "production"}
        )
        assert not policy.permission_allowed(
            user, "sample:edit:own", context={"asp_id": "synthetic-b", "environment": "production"}
        )
    finally:
        with_user.close()
    reference = access.internal_reference_actor(request("synthetic-internal-token"))
    assert reference.asp_ids == []
    assert not policy.permission_allowed(reference, "sample:edit:own")


def test_rotated_service_credentials_cannot_cross_operations(token_policy, monkeypatch):
    tokens = {
        None: "synthetic-internal-token",
        "METRICS_API_TOKEN": "synthetic-metrics-token",
        "LEGACY_INGEST_TOKEN": "synthetic-submitter-token",
    }
    for purpose, value in tokens.items():
        if purpose:
            monkeypatch.setitem(access.runtime_app.config, purpose, value)
    for purpose, expected in tokens.items():
        for candidate in tokens.values():
            if candidate == expected:
                access._require_internal_token(request(candidate), dedicated=purpose)
            else:
                with pytest.raises(HTTPException) as error:
                    access._require_internal_token(request(candidate), dedicated=purpose)
                assert error.value.status_code == 403


@pytest.mark.parametrize("enabled", [False, True])
def test_internal_secret_cannot_authorize_ingest_or_metrics(token_policy, monkeypatch, enabled):
    config = access.runtime_app.config
    monkeypatch.setitem(config, "LEGACY_INGEST_ENABLED", enabled)
    monkeypatch.delitem(config, "LEGACY_INGEST_TOKEN")
    monkeypatch.delitem(config, "INGEST_SIGNING_KEY")
    with pytest.raises(HTTPException):
        next(access.require_sample_ingest_access(request(config["INTERNAL_API_TOKEN"])))
    with pytest.raises(HTTPException):
        access._require_internal_token(
            request(config["INTERNAL_API_TOKEN"]), dedicated="METRICS_API_TOKEN"
        )
    with pytest.raises(RuntimeError):
        access.legacy_ingest_signing_key(config)


def test_legacy_rejects_unassigned_environment(token_policy, monkeypatch):
    monkeypatch.setitem(access.runtime_app.config, "LEGACY_INGEST_ENVIRONMENTS", ["development"])
    dependency = access.require_sample_ingest_access(request("synthetic-submit-token"))
    try:
        user = next(dependency)
        policy = SampleIngestPolicy(access.InternalIngestPrincipal)
        assert not policy.permission_allowed(
            user, "sample:edit:own", context={"asp_id": "synthetic", "environment": "production"}
        )
    finally:
        dependency.close()
