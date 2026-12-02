"""Dependency-provider wiring at the application composition boundary."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from coyote_api.app.deps import services


@pytest.fixture(autouse=True)
def clear_provider_caches() -> None:
    """Keep cached dependency providers isolated between tests."""
    for value in vars(services).values():
        cache_clear = getattr(value, "cache_clear", None)
        if callable(cache_clear):
            cache_clear()


def test_api_session_repository_loads_only_active_users(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    users = {
        "active": {"username": "active", "is_active": True},
        "inactive": {"username": "inactive", "is_active": False},
    }
    store = SimpleNamespace(
        identity_db={"sessions": object()},
        user_repository=SimpleNamespace(user_with_id=lambda username: users.get(username)),
    )
    captured: dict[str, object] = {}

    def repository(collection: object, **kwargs: object) -> object:
        captured.update(collection=collection, **kwargs)
        return captured

    monkeypatch.setattr(services, "get_store", lambda: store)
    monkeypatch.setattr(services, "get_api_sessions_collection_name", lambda config: "sessions")
    monkeypatch.setattr(services, "get_api_session_ttl_seconds", lambda config: 3600)
    monkeypatch.setattr(services, "MongoApiSessionRepository", repository)
    monkeypatch.setattr(
        "coyote_api.security.access.api_user_from_user_doc",
        lambda user: {"loaded": user["username"]},
    )

    monkeypatch.setattr(
        services.runtime_app,
        "config",
        {
            "COYOTE4_MONGO_URI": "mongodb://localhost:27017",
            "IDENTITY_DB": "synthetic_identity",
            "ENV_NAME": "testing",
        },
    )
    assert services.get_api_session_repository() is captured
    loader = captured["user_loader"]
    assert callable(loader)
    assert loader("active") == {"loaded": "active"}
    assert loader("inactive") is None
    assert loader("missing") is None
    assert captured["ttl_seconds"] == 3600


def test_audit_service_requires_database_and_uses_runtime_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = SimpleNamespace(coyote_db=object(), identity_db=None)
    monkeypatch.setattr(services, "get_store", lambda: store)
    assert services.get_audit_service() is None

    from unittest.mock import ANY, MagicMock

    store.identity_db = MagicMock()
    store.coyote_db = MagicMock()
    store.knowledgebase_db = None
    monkeypatch.setitem(
        services.runtime_app.config, "IDENTITY_MONGO_URI", "mongodb://identity.test:27017"
    )
    monkeypatch.setitem(services.runtime_app.config, "IDENTITY_DB", "identity_test")
    store.identity_db.name = "identity_test"
    constructor = Mock(return_value="audit-service")
    monkeypatch.setattr(services, "AuditService", constructor)
    monkeypatch.setattr(services, "get_audit_events_collection_name", lambda config: "audit")
    monkeypatch.setattr(services, "effective_audit_retention_days", lambda db, config: 90)
    monkeypatch.setattr(services, "get_runtime_environment", lambda config: "testing")

    assert services.get_audit_service() == "audit-service"
    constructor.assert_called_once_with(
        ANY,
        retention_days=90,
        environment="testing",
        request_context=services.current_request_context,
    )
    repository = constructor.call_args.args[0]
    assert repository.collection is store.identity_db["audit"].with_options.return_value
    assert repository.spool is not None
    assert len(repository.outboxes) == 2


def test_notification_and_controls_providers_include_runtime_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = Mock(
        coyote_db={},
        identity_db={},
        _adapter=SimpleNamespace(index_setup_conflicts=[{"name": "conflict"}]),
    )
    monkeypatch.setattr(services, "get_store", lambda: store)
    monkeypatch.setattr(services, "get_audit_service", lambda: "audit")
    notification_factory = Mock(return_value="notifications")
    controls_factory = Mock(
        return_value=SimpleNamespace(
            get_controls=lambda: SimpleNamespace(email=SimpleNamespace(enabled=False))
        )
    )
    monkeypatch.setattr(services.NotificationService, "from_store", notification_factory)
    monkeypatch.setattr(services, "AppControlsService", controls_factory)
    monkeypatch.setattr(services, "get_app_controls_repository", lambda: "controls-repository")

    assert services.get_notification_service() == "notifications"
    assert services.get_app_controls_service() is controls_factory.return_value
    assert notification_factory.call_args.kwargs["audit_service"] == "audit"
    provider = controls_factory.call_args.kwargs["index_conflicts_provider"]
    assert provider() == [{"name": "conflict"}]
    assert controls_factory.call_args.args[0] == "controls-repository"
