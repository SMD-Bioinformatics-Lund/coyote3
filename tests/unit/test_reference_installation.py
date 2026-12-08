"""Verify packaged seed loading and API-only deployment data maintenance."""

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from coyote.config.governance_catalog import RBAC_CATALOG_DIR
from coyote_api.bootstrap.paths import REFERENCE_CATALOG_DIR
from coyote_api.infra.seed.bundle import load_reference_seed_pack

from deploy.installer import data as manage_data
from scripts.bootstrap.bootstrap_database import (
    build_seed_documents,
)


def test_application_seed_loading_does_not_read_reference_snapshots(tmp_path):
    """Malformed large reference files must not affect application-only bootstrap."""
    (tmp_path / "hgnc_genes.seed.ndjson").write_text("not json")
    (tmp_path / "vep_metadata.seed.ndjson").write_text("not json")
    (tmp_path / "assay_groups.seed.ndjson").write_text('{"group_id":"synthetic"}\n')
    assert load_reference_seed_pack(tmp_path, include_knowledgebase=False) == {
        "assay_groups": [{"group_id": "synthetic"}]
    }
    seed = build_seed_documents(
        rbac_dir=RBAC_CATALOG_DIR,
        reference_dir=REFERENCE_CATALOG_DIR,
        actor="synthetic.admin",
        include_knowledgebase=False,
    )
    assert {"roles", "permissions", "assay_groups", "query_rule_sets"} <= seed.keys()
    assert not {"hgnc_genes", "vep_metadata", "vep_diagrams"} & seed.keys()


@pytest.fixture
def api_transport(monkeypatch):
    """Mock HTTP only, keeping the real shared API login and session handling."""
    requests = []
    monkeypatch.delenv("API_SESSION_COOKIE_NAME", raising=False)
    responses = {
        "login_status": 200,
        "install_status": 200,
        "change_status": 200,
        "temporary": False,
        "cookie_name": "coyote4_api_session",
    }
    login_count = 0

    def handle(request):
        nonlocal login_count
        requests.append(request)
        if request.url.path.endswith("/auth/sessions"):
            login_count += 1
            return httpx.Response(
                responses["login_status"],
                json={
                    "user": {
                        "username": "admin",
                        "must_change_password": responses["temporary"] and login_count == 1,
                    }
                },
                headers=[
                    ("set-cookie", f"{responses['cookie_name']}=synthetic-{login_count}; Path=/"),
                    ("set-cookie", "other_cookie=unrelated; Path=/"),
                ],
            )
        if request.url.path.endswith("/auth/password/change"):
            return httpx.Response(responses["change_status"], json={"status": "ok"})
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(
            responses["install_status"], json={"collections": {"hgnc_genes": "loaded"}}
        )

    client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: client(**{**kwargs, "transport": httpx.MockTransport(handle)}),
    )
    monkeypatch.setattr(manage_data.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", Mock(return_value="admin"))
    monkeypatch.setattr(manage_data.getpass, "getpass", Mock(return_value="synthetic-password"))
    return requests, responses


def test_client_uses_existing_login_and_revokes_its_session(api_transport):
    requests, _ = api_transport
    assert manage_data.manage_data(
        api_url="https://synthetic.invalid/coyote4/", modules=["knowledgebase"], force=True
    ) == {"hgnc_genes": "loaded"}
    assert [request.method for request in requests] == ["POST", "POST", "DELETE"]
    assert requests[0].url.path == "/coyote4/api/v1/auth/sessions"
    assert json.loads(requests[0].content) == {
        "username": "admin",
        "password": "synthetic-password",
        "provider": "local",
    }
    assert json.loads(requests[1].content) == {"modules": ["knowledgebase"], "force": True}
    assert requests[1].headers["Authorization"] == "Bearer synthetic-1"
    assert requests[2].url.path.endswith("/auth/sessions/current")


@pytest.mark.parametrize("provider", ["local", "ldap"])
def test_maintenance_provider_is_explicit_even_for_email_logins(api_transport, provider):
    """A local account named with an email must not be redirected to LDAP."""
    requests, _ = api_transport
    manage_data.manage_data(
        api_url="https://synthetic.invalid",
        modules=["application"],
        username="synthetic@example.invalid",
        provider=provider,
    )
    assert json.loads(requests[0].content)["provider"] == provider


@pytest.mark.parametrize("cookie_name", ["coyote4_api_session", "custom_stage_session"])
def test_temporary_password_is_changed_and_reauthenticated_before_data(
    api_transport, monkeypatch, cookie_name
):
    requests, responses = api_transport
    responses["temporary"] = True
    responses["cookie_name"] = cookie_name
    monkeypatch.setenv("API_SESSION_COOKIE_NAME", cookie_name)
    monkeypatch.setattr(
        manage_data.getpass,
        "getpass",
        Mock(side_effect=["temporary-example", "PermanentExample!123", "PermanentExample!123"]),
    )
    manage_data.manage_data(
        api_url="https://synthetic.invalid", modules=["knowledgebase"], force=True
    )
    assert [request.url.path for request in requests] == [
        "/api/v1/auth/sessions",
        "/api/v1/auth/password/change",
        "/api/v1/auth/sessions",
        "/api/v1/admin/installation/data",
        "/api/v1/auth/sessions/current",
    ]
    assert json.loads(requests[1].content) == {
        "current_password": "temporary-example",
        "new_password": "PermanentExample!123",
        "confirm_password": "PermanentExample!123",
    }
    assert json.loads(requests[2].content)["password"] == "PermanentExample!123"
    assert requests[3].headers["Authorization"] == "Bearer synthetic-2"
    assert requests[4].headers["Authorization"] == "Bearer synthetic-2"


def test_unexpected_session_cookie_stops_before_installation(api_transport, monkeypatch):
    requests, _ = api_transport
    monkeypatch.setenv("API_SESSION_COOKIE_NAME", "required_stage_cookie")
    with pytest.raises(ValueError, match="required_stage_cookie"):
        manage_data.manage_data(api_url="https://synthetic.invalid", modules=["application"])
    assert len(requests) == 1


@pytest.mark.parametrize("status", [401, 403])
def test_rejected_login_cannot_submit_data(api_transport, status):
    requests, responses = api_transport
    responses["login_status"] = status
    with pytest.raises(httpx.HTTPStatusError):
        manage_data.manage_data(api_url="https://synthetic.invalid", modules=["application"])
    assert len(requests) == 1


def test_denied_ordinary_user_cannot_bypass_api_and_session_is_revoked(api_transport):
    requests, responses = api_transport
    responses["install_status"] = 403
    with pytest.raises(httpx.HTTPStatusError):
        manage_data.manage_data(
            api_url="https://synthetic.invalid", modules=["application"], force=True
        )
    assert requests[-1].method == "DELETE"


def test_failed_password_change_cannot_submit_data(api_transport, monkeypatch):
    requests, responses = api_transport
    responses.update(temporary=True, change_status=400)
    monkeypatch.setattr(manage_data.getpass, "getpass", Mock(side_effect=["old", "new", "new"]))
    with pytest.raises(httpx.HTTPStatusError):
        manage_data.manage_data(api_url="https://synthetic.invalid", modules=["application"])
    assert not any("installation/data" in request.url.path for request in requests)
    assert requests[-1].method == "DELETE"


def test_password_confirmation_mismatch_keeps_data_untouched(api_transport, monkeypatch):
    requests, responses = api_transport
    responses["temporary"] = True
    monkeypatch.setattr(
        manage_data.getpass, "getpass", Mock(side_effect=["old", "first", "second"])
    )
    with pytest.raises(ValueError, match="confirmation"):
        manage_data.manage_data(api_url="https://synthetic.invalid", modules=["knowledgebase"])
    assert len(requests) == 2
    assert requests[-1].method == "DELETE"


def test_missing_terminal_cannot_bypass_authentication(api_transport, monkeypatch):
    requests, _ = api_transport
    monkeypatch.setattr(manage_data.sys.stdin, "isatty", lambda: False)
    with pytest.raises(PermissionError, match="Run interactively"):
        manage_data.manage_data(api_url="https://synthetic.invalid", modules=["application"])
    assert not requests


def test_general_data_maintenance_rejects_demo_before_http(api_transport):
    """Synthetic installation belongs to the isolated Demo workflow, not general maintenance."""
    requests, _ = api_transport
    with pytest.raises(ValueError):
        manage_data.manage_data(api_url="https://synthetic.invalid", modules=["demo"])
    assert not requests


@pytest.mark.parametrize("entry", [("deploy.installer", "data"), ("deploy.installer.data",)])
def test_force_requires_explicit_modules_with_configured_center(entry, monkeypatch):
    """The CLI must load the mounted center before validating a data request."""
    center = Path(__file__).resolve().parents[2] / "api/src/coyote_api/config/examples/center"
    monkeypatch.setenv("COYOTE4_CENTER_CONFIG_DIR", str(center))
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            *entry,
            "--api-url",
            "https://synthetic.invalid",
            "--force",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "--modules" in result.stderr


@pytest.mark.parametrize("status", [422, 503])
def test_data_command_explains_the_failed_stage_without_dumping_response(
    status, monkeypatch, capsys
):
    request = httpx.Request("POST", "https://synthetic.invalid/api/v1/admin/installation/data")
    response = httpx.Response(
        status,
        request=request,
        headers={"X-Request-ID": "test-ref", "Retry-After": "15"},
        json={
            "error": "Invalid catalog",
            "details": [
                {"field": "modules", "message": "Unknown choice", "input": "private-input"}
            ],
            "hint": "Select an installed module.",
            "debug": "private-debug",
        },
    )
    monkeypatch.setattr(
        manage_data,
        "manage_data",
        Mock(
            side_effect=httpx.HTTPStatusError("private-debug", request=request, response=response)
        ),
    )
    assert (
        manage_data.main(["--api-url", "https://synthetic.invalid", "--modules", "application"])
        == 1
    )
    error = capsys.readouterr().err
    assert all(
        value in error
        for value in ("Bundled data maintenance", str(status), "test-ref", "15 seconds")
    )
    assert "private-input" not in error and "private-debug" not in error
    assert ("modules: Unknown choice" in error) == (status == 422)
    assert ("before resubmitting" in error) == (status == 503)


@pytest.mark.parametrize(
    ("status", "text", "media", "visible"),
    [
        (507, "Archive volume is full", "text/plain", True),
        (422, "Catalog is still being published", "text/plain", True),
        (507, "Archive volume is full", "text/html", False),
        (503, "Traceback (most recent call last):", "text/plain", False),
        (403, "Restricted account name", "text/plain", False),
    ],
)
def test_installer_fallback_uses_public_response_text(status, text, media, visible):
    from deploy.installer.transport import maintenance_http_failure

    request = httpx.Request("POST", "https://synthetic.invalid/admin/installation/data")
    reply = httpx.Response(
        status,
        content=text,
        headers={"Content-Type": media, "X-Request-ID": "test-ref"},
        request=request,
    )
    message = maintenance_http_failure(
        httpx.HTTPStatusError("private-debug", request=request, response=reply)
    )
    assert (text in message) is visible
    assert str(status) in message and "test-ref" in message and "private-debug" not in message


def test_installer_filters_upstream_excerpt_even_for_a_known_client_status():
    from coyote.application.errors import response_failure

    message = response_failure(
        "Install catalog",
        422,
        {"error": "Catalog rejected", "category": "upstream_response", "details": "/private/file"},
    )
    assert "Catalog rejected" in message and "/private/file" not in message
