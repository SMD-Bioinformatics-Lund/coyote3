"""Validate native web artifacts with disposable, network-disabled Nginx containers."""

import os
import shutil
import subprocess

import pytest

from deploy.installer.config import ROOT, Profile
from deploy.installer.native import NativeInstaller
from deploy.installer.process import Runner
from deploy.installer.workflow import Options


def test_edge_proxy_requires_literal_addresses_and_restricted_networks(tmp_path):
    """Reject DNS names and invalid network masks before writing a proxy policy."""
    config = tmp_path / "edge.conf"
    env = {
        "COYOTE4_NGINX_OUTPUT_PATH": str(config),
        "COYOTE4_NGINX_FRONTEND_UPSTREAM": "http://127.0.0.1:3000",
        "COYOTE4_NGINX_API_UPSTREAM": "http://127.0.0.1:8001",
        "COYOTE4_NGINX_DOCS_UPSTREAM": "http://127.0.0.1:8080",
    }
    renderer = ["sh", str(ROOT / "deploy/compose/nginx/render-config.sh")]
    for invalid in ("dead.beef", "300.0.0.1", "2001:db8::/129", "192.0.2.0/0000"):
        result = subprocess.run(
            renderer, env={**env, "COYOTE4_NGINX_TRUSTED_PROXIES": invalid}, capture_output=True
        )
        assert result.returncode != 0
        assert not config.exists()
    subprocess.run(
        renderer,
        env={**env, "COYOTE4_NGINX_TRUSTED_PROXIES": "192.0.2.10,2001:db8::/48"},
        check=True,
    )
    assert "set_real_ip_from 192.0.2.10;" in config.read_text()
    assert "set_real_ip_from 2001:db8::/48;" in config.read_text()


@pytest.mark.parametrize("prefix", ["", "/synthetic"])
def test_native_web_configuration_is_accepted_by_nginx(tmp_path, prefix, monkeypatch):
    """Catch conflicts when frontend, documentation and proxy share one Nginx process."""
    if not shutil.which("docker"):
        pytest.skip("Local Docker CLI is unavailable")
    # This test cannot use a remote Docker context, pull an image or connect to a DB.
    docker = ["docker", "--host", "unix:///var/run/docker.sock"]
    available = subprocess.run(
        [*docker, "image", "inspect", "coyote4-proxy:tested"],
        capture_output=True,
        timeout=10,
        check=False,
    )
    if available.returncode:
        pytest.skip("Local disposable Nginx image/daemon unavailable")
    monkeypatch.delenv("ENV_NAME", raising=False)
    settings = tmp_path / "application.env"
    settings.write_text(
        "ENV_NAME=stage\nCOYOTE4_DB=synthetic_app\nIDENTITY_DB=synthetic_identity\n"
        f"PUBLIC_BASE_URL=http://127.0.0.1:6801\nSCRIPT_NAME={prefix}\n"
    )
    profile = Profile.load(settings, mode="native", directory=tmp_path / "runtime")

    class ValidationRunner(Runner):
        """Run renderers locally and only the Nginx syntax check inside the container."""

        def run(self, command, **kwargs):
            if command[0] == "nginx":
                command = [
                    *docker,
                    "run",
                    "--rm",
                    "--network=none",
                    "--pull=never",
                    "--user",
                    f"{os.getuid()}:{os.getgid()}",
                    "--mount",
                    f"type=bind,src={profile.directory},dst={profile.directory}",
                    "--mount",
                    f"type=bind,src={ROOT / 'deploy/compose/nginx/error-pages'},dst={ROOT / 'deploy/compose/nginx/error-pages'},readonly",
                    "coyote4-proxy:tested",
                    *command,
                ]
            return super().run(command, **kwargs)

    installer = NativeInstaller(profile, Options(), runner=ValidationRunner(profile.process_env))
    installer._prepare()
    installer._web_configuration()
