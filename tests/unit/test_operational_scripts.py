from __future__ import annotations

import gzip
import os
import subprocess
from pathlib import Path

import pytest
import yaml

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "definition",
    [
        "deploy/compose/docker-compose.yml",
        "deploy/legacy/docker-compose.yml",
        "deploy/legacy/docker-compose.dev.yml",
    ],
)
def test_proxy_serves_packaged_policy_and_error_page_in_every_stack(definition: str) -> None:
    """The shipped profiles must run the same proxy policy exercised by Nginx integration tests."""
    proxy = yaml.safe_load((REPOSITORY_ROOT / definition).read_text())["services"]["proxy"]
    assert proxy["build"]["target"] == "coyote4_proxy"
    policy_files = [
        Path("/etc/nginx") / resource
        for resource in (
            "nginx.conf",
            "render-config.sh",
            "error-pages/unavailable.html",
        )
    ]
    for mount in proxy.get("volumes", []):
        target = Path(mount.split(":")[1] if isinstance(mount, str) else mount["target"])
        assert all(not resource.is_relative_to(target) for resource in policy_files)


def _run_script(script: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    folder = "database" if script.startswith("mongo_") else "deployment"
    return subprocess.run(
        ["bash", str(REPOSITORY_ROOT / "scripts" / folder / script), *arguments],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def test_backup_requires_source_and_destination() -> None:
    missing_result = _run_script("mongo_backup_archive.sh")
    assert missing_result.returncode == 2
    assert "--mongo-uri and --out-dir are required" in missing_result.stdout


def test_restore_script_requires_explicit_patient_data_confirmation(tmp_path: Path) -> None:
    archive = tmp_path / "backup.archive.gz"
    archive.write_bytes(b"not a real archive")

    result = _run_script(
        "mongo_restore_archive.sh",
        "--mongo-uri",
        "mongodb://example.invalid:27017",
        "--archive",
        str(archive),
    )

    assert result.returncode == 3
    assert "restore blocked" in result.stdout
    assert "starting restore" not in result.stdout


def test_public_proxy_applies_browser_security_headers() -> None:
    script = (REPOSITORY_ROOT / "deploy/compose/nginx/render-config.sh").read_text(encoding="utf-8")

    assert 'add_header X-Content-Type-Options "nosniff" always;' in script
    assert 'add_header X-Frame-Options "DENY" always;' in script
    assert "add_header Content-Security-Policy" in script
    assert "Strict-Transport-Security" in script
    assert r"proxy_set_header X-Forwarded-Proto \$forwarded_proto;" in script


def test_root_proxy_preserves_frontend_asset_and_route_paths(tmp_path: Path) -> None:
    """Render a root deployment without replacing every frontend request URI with slash."""
    output = tmp_path / "nginx.conf"
    result = subprocess.run(
        ["sh", str(REPOSITORY_ROOT / "deploy/compose/nginx/render-config.sh")],
        env={
            **os.environ,
            "SCRIPT_NAME": "",
            "COYOTE4_NGINX_OUTPUT_PATH": str(output),
            "COYOTE4_NGINX_FRONTEND_UPSTREAM": "http://frontend:3000",
            "COYOTE4_NGINX_API_UPSTREAM": "http://api:8001",
            "COYOTE4_NGINX_DOCS_UPSTREAM": "http://docs:8080",
        },
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    frontend_location = output.read_text().split("    location / {", 1)[1]
    assert "proxy_pass $frontend_target;" in frontend_location
    assert "proxy_pass $frontend_target/;" not in frontend_location


def test_restore_does_not_print_database_credentials(tmp_path: Path, monkeypatch) -> None:
    """Exercise restore logging without contacting Docker or a database."""
    archive = tmp_path / "synthetic.archive.gz"
    archive.write_bytes(gzip.compress(b"synthetic archive"))
    docker = tmp_path / "docker"
    docker.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    docker.chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    uri = "mongodb://restore-user:synthetic-password@example.invalid:27017/admin"
    result = _run_script(
        "mongo_restore_archive.sh",
        "--mongo-uri",
        uri,
        "--archive",
        str(archive),
        "--confirm",
        "RESTORE_PATIENT_DATA",
    )
    assert result.returncode == 0, result.stderr
    assert "restore complete" in result.stdout
    assert uri not in result.stdout + result.stderr
    assert "synthetic-password" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    "relative_path",
    [
        "deploy/compose/docker-compose.yml",
        "deploy/legacy/docker-compose.yml",
        "deploy/legacy/docker-compose.dev.yml",
    ],
)
def test_deployments_start_ingest_and_maintenance_from_their_own_apps(relative_path) -> None:
    """Both deployment variants keep ingestion and maintenance on their owning task apps."""
    services = yaml.safe_load((REPOSITORY_ROOT / relative_path).read_text())["services"]
    assert "coyote-relay-worker" in services["worker"]["command"]
    assert "--queues=ingest " in services["worker"]["command"]
    assert "coyote_api.celery_app:celery_app" in services["maintenance-worker"]["command"]
    assert "--queues=default " in services["maintenance-worker"]["command"]
    assert "coyote_api.celery_app:celery_app beat" in services["beat"]["command"]
