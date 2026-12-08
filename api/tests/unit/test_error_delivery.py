"""Public error contracts and durable, redacted audit delivery."""

import json
import logging
from unittest.mock import Mock

import pytest
from coyote_api.infra.observability.logging import JsonFormatter, request_context_from_request
from coyote_api.interfaces.http.errors import error_response, http_exception_handler
from fastapi import HTTPException
from starlette.requests import Request


def request(headers=()):
    """Build an isolated synthetic HTTP request."""
    return Request({"type": "http", "method": "GET", "path": "/synthetic", "headers": headers})


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "authentication_required"),
        (409, "conflict"),
        (422, "validation_failed"),
        (503, "service_unavailable"),
        (599, "request_failed"),
    ],
)
def test_error_contract_has_actionable_hint_and_support_reference(status, code):
    req = request()
    response = error_response(req, status, "Example", details="password=synthetic-secret")
    body = json.loads(response.body)
    assert response.status_code == body["status"] == status
    assert body["code"] == code
    assert body["hint"]
    assert body["request_id"] == response.headers["x-request-id"]
    assert response.headers["cache-control"] == "no-store"
    if status == 401:
        assert response.headers["www-authenticate"] == "Bearer"
    assert "synthetic-secret" not in response.body.decode()
    if status >= 500:
        assert body["details"] is None
        assert body["error"] != "Example"


@pytest.mark.asyncio
async def test_http_exception_preserves_protocol_headers():
    result = await http_exception_handler(
        request(),
        HTTPException(
            405, detail="Unsupported method", headers={"Allow": "GET", "Retry-After": "10"}
        ),
    )
    assert result.headers["allow"] == "GET"
    assert result.headers["retry-after"] == "10"


def test_logging_redacts_credentials_in_messages_exceptions_and_nested_fields():
    pem_label = "PRIVATE KEY"
    record = logging.makeLogRecord(
        {
            "msg": "mongodb://synthetic-user:synthetic-password@mongo/db token=synthetic-token",
            "levelno": logging.ERROR,
            "levelname": "ERROR",
            "exc_text": "Authorization: Bearer synthetic-bearer",
            "diagnostics": {
                "password": "synthetic-password",
                "private_key": "synthetic-key-bytes",
                "session_id": "synthetic-session",
                "detail": f"-----BEGIN {pem_label}-----\nsynthetic-pem\n-----END {pem_label}-----",
            },
            "failure": ValueError("password=synthetic-object-secret"),
        }
    )
    rendered = JsonFormatter().format(record)
    for secret in ("synthetic-user", "synthetic-password", "synthetic-token", "synthetic-bearer"):
        assert secret not in rendered
    assert "[redacted]" in rendered
    assert "synthetic-object-secret" not in rendered
    for private in ("synthetic-key-bytes", "synthetic-session", "synthetic-pem"):
        assert private not in rendered


@pytest.mark.parametrize("identity", ["x" * 129, "bad\nheader", "", "token=secret"])
def test_untrusted_request_ids_are_replaced(identity):
    context = request_context_from_request(request([(b"x-request-id", identity.encode())]))
    assert context.request_id != identity
    assert len(context.request_id) == 36


@pytest.mark.asyncio
async def test_unhandled_error_preserves_actor_and_context_and_survives_audit_failure(monkeypatch):
    from coyote.application.common.request_context import current_request_context
    from coyote_api.app.main import unhandled_exception_handler

    req = request()
    req.state.request_id = "failure-reference"
    req.state.authenticated_user = "synthetic-user"
    recorder = Mock()

    def record(*args, **kwargs):
        assert kwargs["actor"] == "synthetic-user"
        assert current_request_context().request_id == "failure-reference"
        raise OSError("synthetic disk failure")

    recorder.record.side_effect = record
    monkeypatch.setattr("coyote_api.app.deps.services.get_audit_service", lambda: recorder)
    response = await unhandled_exception_handler(req, RuntimeError("private diagnostic"))
    assert response.status_code == 500
    assert response.headers["x-request-id"] == "failure-reference"
    assert b"private diagnostic" not in response.body
    recorder.record.assert_called_once()


def test_registered_operation_and_read_recovery_exclude_private_request_values():
    from types import SimpleNamespace

    req = request()
    req.scope.update(
        path="/samples/private-record",
        route=SimpleNamespace(name="get_sample", summary="Load sample"),
    )
    body = json.loads(error_response(req, 503, "internal database details").body)
    assert body["operation"] == "Load sample"
    assert "loading" in body["hint"]
    assert "private-record" not in str(body) and "internal database details" not in str(body)
    req.scope["method"] = "PATCH"
    assert "operation status" in json.loads(error_response(req, 503).body)["hint"]


def test_worker_failure_log_carries_task_identity_without_task_arguments():
    from coyote.application.common.execution_context import current_task_audit
    from coyote_api.infra.observability.logging import ServiceFilter

    token = current_task_audit.set(
        {"id": "test-job", "name": "maintenance.refresh", "root_id": "test-run"}
    )
    try:
        record = logging.makeLogRecord({"msg": "Refresh unavailable"})
        ServiceFilter("worker").filter(record)
        event = json.loads(JsonFormatter().format(record))
        assert (event["task_name"], event["task_id"], event["root_task_id"]) == (
            "maintenance.refresh",
            "test-job",
            "test-run",
        )
    finally:
        current_task_audit.reset(token)


def test_upstream_response_is_bounded_and_correlated_through_http():
    from coyote.application.errors import upstream_error

    req = request()
    req.state.request_id = "upstream-test"
    failure = upstream_error(
        507,
        "Load public evidence",
        '{"detail":"Capacity reached token=test-only","record":"unrelated document"}',
        content_type="application/problem+json",
    )
    response = error_response(
        req,
        failure.status_code,
        failure.message,
        details=failure.details,
        category=failure.category,
    )
    body = json.loads(response.body)
    assert body["details"] == "Capacity reached token=[redacted]"
    assert body["request_id"] == response.headers["X-Request-ID"] == "upstream-test"
    assert b"unrelated document" not in response.body


@pytest.mark.asyncio
@pytest.mark.parametrize("detail", ["Index is warming up", {"reason": "Index is warming up"}])
async def test_custom_http_failure_preserves_its_public_response(detail):
    response = await http_exception_handler(request(), HTTPException(529, detail))
    body = json.loads(response.body)
    assert response.status_code == 529
    assert body["details"] == "Index is warming up"
    assert body["request_id"] == response.headers["X-Request-ID"]
