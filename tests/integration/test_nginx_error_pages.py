"""Exercise browser error pages through an isolated local Nginx proxy."""

import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
IMAGE = os.environ.get("COYOTE4_TEST_PROXY_IMAGE", "coyote4-proxy:tested")


@pytest.fixture(scope="module", params=["", "/coyote4"])
def error_proxy(request, tmp_path_factory):
    """Start a synthetic proxy on loopback without touching application services."""
    if not shutil.which("docker"):
        pytest.skip("Local Docker is required for Nginx integration checks")
    context = subprocess.run(
        ["docker", "context", "inspect", "--format", '{{(index .Endpoints "docker").Host}}'],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    ).stdout.strip()
    if not context.startswith("unix://"):
        pytest.skip("Nginx checks require a local Unix Docker socket")
    docker = ["docker", "--host", context]
    available = subprocess.run(
        [*docker, "image", "inspect", IMAGE], capture_output=True, timeout=10
    )
    if available.returncode:
        pytest.skip("The local Nginx test image is unavailable; no images are pulled")
    directory = tmp_path_factory.mktemp("nginx-errors")
    output = directory / "proxy.conf"
    prefix = request.param
    subprocess.run(
        ["sh", str(ROOT / "deploy/compose/nginx/render-config.sh")],
        env={
            **os.environ,
            "SCRIPT_NAME": prefix,
            "COYOTE4_NGINX_OUTPUT_PATH": str(output),
            "COYOTE4_NGINX_FRONTEND_UPSTREAM": "http://127.0.0.1:8090",
            "COYOTE4_NGINX_API_UPSTREAM": "http://127.0.0.1:8090",
            "COYOTE4_NGINX_DOCS_UPSTREAM": "http://127.0.0.1:1",
            "COYOTE4_NGINX_PUBLIC_SCHEME": "https",
            "COYOTE4_NGINX_TRUSTED_PROXIES": "127.0.0.1,127.0.0.2",
        },
        capture_output=True,
        check=True,
        timeout=10,
    )
    rendered = output.read_text()
    rendered = rendered.replace(
        "access_log syslog:server=monitor:5514,tag=proxy,severity=info coyote_access;",
        "access_log off;",
    ).replace("error_log syslog:server=monitor:5514,tag=proxy error;", "error_log /dev/stderr;")
    synthetic_locations = "\n".join(
        f'location ~ /fault/{code}$ {{ return {code} "synthetic upstream"; }}'
        for code in [401, 403, 404, 500, 502, 503, 504]
    )
    output.write_text(
        rendered + "server { listen 8090;\n"
        "location = /api/v1/buffer-test { alias /tmp/upload-check.bin; dav_methods PUT; }\n"
        'location = /api/v1/test-peer { return 200 "$http_x_forwarded_for|$http_x_real_ip|$http_x_forwarded_proto"; }\n'
        'location = /api/v1/test-hop { proxy_set_header X-Forwarded-For "192.0.2.14, 198.51.100.8, 127.0.0.2"; '
        f"proxy_pass http://127.0.0.1:8088{prefix}/api/v1/test-peer; }}\n"
        "location = /api/v1/docs { add_header Content-Security-Policy \"script-src 'nonce-syntheticNonce'\"; return 200 'docs'; }\n"
        'location /api/ { default_type application/json; return 503 \'{"detail":"synthetic API error"}\'; }\n'
        'location ~ /healthy$ { return 200 "synthetic healthy page"; }\n'
        f'{synthetic_locations}\nlocation / {{ return 503 "synthetic upstream"; }}\n}}\n'
    )
    container = subprocess.run(
        [
            *docker,
            "run",
            "--rm",
            "--detach",
            "--user=nginx",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--tmpfs=/tmp:size=32m,mode=1777",
            "--pull=never",
            "--publish",
            "127.0.0.1::8088",
            "--mount",
            f"type=bind,src={output},dst=/tmp/coyote4-proxy.conf,readonly",
            IMAGE,
            "nginx",
            "-g",
            "daemon off;",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
    ).stdout.strip()
    try:
        published = subprocess.run(
            [*docker, "port", container, "8088/tcp"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
        origin = f"http://{published}"
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"{origin}{prefix}/healthy", timeout=1) as response:
                    if response.status == 200:
                        break
            except (OSError, urllib.error.URLError):
                time.sleep(0.1)
        else:
            pytest.fail("Synthetic Nginx did not become ready")
        yield origin, prefix
    finally:
        subprocess.run([*docker, "stop", "--time=1", container], capture_output=True, timeout=10)


def _response(origin, path, *, method="GET", headers=None):
    """Return status, headers and body for success and HTTP error responses."""
    request = urllib.request.Request(f"{origin}{path}", method=method, headers=headers or {})
    try:
        response = urllib.request.urlopen(request, timeout=5)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, response.headers, response.read().decode()


def test_proxy_reconstructs_client_identity_across_trusted_hops(error_proxy):
    """Direct and multi-proxy requests use the same verified address for both IP headers."""
    origin, prefix = error_proxy
    status, _, body = _response(
        origin,
        f"{prefix}/api/v1/test-peer",
        headers={
            "X-Forwarded-For": "192.0.2.14",
            "X-Real-IP": "192.0.2.15",
            "X-Forwarded-Proto": "http",
        },
    )
    forwarded, actual, scheme = body.split("|")
    assert status == 200 and forwarded == actual
    assert actual and actual not in {"192.0.2.14", "192.0.2.15"} and scheme == "https"
    status, _, body = _response(origin, f"{prefix}/api/v1/test-hop")
    assert status == 200 and body == "198.51.100.8|198.51.100.8|https"


@pytest.mark.parametrize("code", [500, 502, 503, 504])
def test_browser_errors_keep_status_and_security_headers(error_proxy, code):
    """Replace only browser server-error bodies, without caching or leaking the request."""
    origin, prefix = error_proxy
    status, headers, body = _response(origin, f"{prefix}/fault/{code}?private=synthetic")
    assert status == code
    assert "Service temporarily unavailable" in body
    assert "Coyote4" in body
    assert "synthetic upstream" not in body
    assert "private=synthetic" not in body
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Cache-Control"] == "no-store"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert "max-age=31536000" in headers["Strict-Transport-Security"]


def test_connection_failure_and_stripped_prefix_use_local_error_page(error_proxy):
    """Render a real refused upstream connection and the supported outer-proxy prefix path."""
    origin, prefix = error_proxy
    status, _, body = _response(origin, f"{prefix}/docs-site/")
    assert status == 502
    assert "Service temporarily unavailable" in body
    if prefix:
        status, _, body = _response(origin, "/fault/503", headers={"X-Forwarded-Prefix": prefix})
        assert status == 503
        assert "Service temporarily unavailable" in body
        status, _, body = _response(origin, prefix)
        assert status == 503
        assert "Service temporarily unavailable" in body


def test_api_and_non_server_errors_pass_through(error_proxy):
    """Keep API JSON, frontend authorization failures and missing pages unchanged."""
    origin, prefix = error_proxy
    status, headers, body = _response(origin, f"{prefix}/api/fault")
    assert status == 503
    assert headers["Content-Type"] == "application/json"
    assert json.loads(body) == {"detail": "synthetic API error"}
    assert "no-store" != headers.get("Cache-Control")
    for code in [401, 403, 404]:
        status, _, body = _response(origin, f"{prefix}/fault/{code}")
        assert status == code
        assert body == "synthetic upstream"
    status, _, body = _response(origin, "/_coyote4_unavailable.html")
    assert status == 404
    assert "Coyote4" not in body


def test_error_page_handles_head_and_post_without_redirecting_browser(error_proxy):
    """Keep method-specific error responses at the original URL and preserve the status."""
    origin, prefix = error_proxy
    status, _, body = _response(origin, f"{prefix}/fault/504", method="HEAD")
    assert status == 504
    assert body == ""
    status, headers, body = _response(origin, f"{prefix}/fault/500", method="POST")
    assert status == 500
    assert headers.get("Location") is None
    assert "Service temporarily unavailable" in body


def test_docs_proxy_preserves_only_the_upstream_script_nonce(error_proxy):
    origin, prefix = error_proxy
    status, headers, _ = _response(origin, f"{prefix}/api/v1/docs")
    assert status == 200
    policies = headers.get_all("Content-Security-Policy")
    assert len(policies) == 2
    assert all("'nonce-syntheticNonce'" in policy for policy in policies)
    assert all(
        "'unsafe-inline'" not in policy.split("script-src ")[1].split(";")[0] for policy in policies
    )


def test_proxy_buffers_uploads_with_a_read_only_root(error_proxy):
    """Round-trip a body larger than Nginx's in-memory request buffer."""
    origin, prefix = error_proxy
    url = f"{origin}{prefix}/api/v1/buffer-test"
    payload = bytes(range(256)) * 1024
    request = urllib.request.Request(url, data=payload, method="PUT")
    with urllib.request.urlopen(request, timeout=5) as response:
        assert response.status == 201
    with urllib.request.urlopen(url, timeout=5) as response:
        assert response.read() == payload
