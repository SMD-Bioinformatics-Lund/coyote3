"""Exercise deployment environment selection without creating containers."""

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "definitions,legacy",
    [
        (["deploy/legacy/docker-compose.yml"], True),
        (["deploy/legacy/docker-compose.yml", "deploy/legacy/docker-compose.stage.yml"], True),
        (["deploy/legacy/docker-compose.yml", "deploy/legacy/docker-compose.test.yml"], True),
        (["deploy/legacy/docker-compose.dev.yml"], True),
        (["deploy/compose/docker-compose.yml"], False),
        (["deploy/compose/docker-compose.yml", "deploy/compose/docker-compose.dev.yml"], False),
    ],
)
def test_old_host_build_compatibility_is_confined_to_legacy_compose(definitions, legacy):
    """Merged build selections keep Bullseye archives away from modern deployments."""
    if not shutil.which("docker"):
        pytest.skip("Docker Compose CLI required; no Docker daemon is used")
    command = ["docker", "compose", "--profile", "*", "--env-file", "deploy/env/example.env"]
    for definition in definitions:
        command.extend(["-f", definition])
    result = subprocess.run(
        [*command, "config", "--format", "json"],
        cwd=ROOT,
        env={**os.environ, "COYOTE4_IMAGE_TAG": "synthetic-compatibility-test"},
        capture_output=True,
        text=True,
        check=True,
    )
    services = json.loads(result.stdout)["services"]
    assert {
        "api",
        "worker",
        "maintenance-worker",
        "beat",
        "monitor",
        "frontend",
        "docs",
        "proxy",
    } <= services.keys()
    assert not {"mongo", "redis"} & services.keys()
    assert services["proxy"]["build"]["target"] == "coyote4_proxy"
    assert services["proxy"]["build"]["dockerfile"] == "docker/Dockerfile.frontend"
    builds = {
        name: service["build"]
        for name, service in services.items()
        if service.get("build") and name not in {"frontend", "proxy"}
    }
    assert "api" in builds and "docs" in builds
    for name, build in builds.items():
        dockerfile = build["dockerfile"]
        if legacy:
            assert dockerfile.endswith(".legacy")
            if name != "docs":
                # The classic builder executes the entire prefix through the selected target.
                # Check the artifacts an operator must stage, including unrelated earlier stages.
                release_inputs = set()
                reached_target = False
                for line in (ROOT / dockerfile).read_text().splitlines():
                    if line.startswith("FROM "):
                        if reached_target:
                            break
                        reached_target = line.split()[-1] == build["target"]
                    elif line.startswith("COPY "):
                        release_inputs.update(
                            path.rstrip("/")
                            for path in shlex.split(line)[1:-1]
                            if path.startswith(".release/")
                        )
                assert reached_target, build["target"]
                production = definitions == ["deploy/legacy/docker-compose.yml"]
                assert release_inputs == ({".release/sdk"} if production else {".release/atlas"})
            tag, digest = build["args"]["PYTHON_BASE_IMAGE"].split("@sha256:")
            assert tag == "python:3.12-slim-bullseye"
            assert len(bytes.fromhex(digest)) == 32
            assert build["network"] == "host"
        else:
            assert build.get("network") != "host"
            assert ".legacy" not in dockerfile
            source = (ROOT / dockerfile).read_text()
            image = source.splitlines()[0].removeprefix("ARG PYTHON_BASE_IMAGE=")
            tag, digest = image.split("@sha256:")
            expected_family = "alpine" if dockerfile == "docker/Dockerfile" else "slim-bookworm"
            assert tag.startswith("python:") and expected_family in tag
            assert len(bytes.fromhex(digest)) == 32
            assert "archive.debian.org" not in source


@pytest.mark.parametrize(
    "label,suffix,level",
    [
        ("development", "dev", "DEBUG"),
        ("test", "test", "DEBUG"),
        ("staging", "stage", "DEBUG"),
        ("production", "prod", "INFO"),
        ("prod", "prod", "INFO"),
    ],
)
@pytest.mark.parametrize("explicit", [False, True])
def test_wrapper_selects_environment(tmp_path, label, suffix, level, explicit):
    """The wrapper derives defaults and never overwrites explicit logging settings."""
    binary = tmp_path / "docker"
    binary.write_text(
        "#!/usr/bin/env python3\nimport os,json,sys\n"
        "if sys.argv[-1] != 'version':\n"
        " print(json.dumps({k:os.environ.get(k) for k in "
        "['COYOTE4_IMAGE_TAG','CELERY_LOG_LEVEL','LOG_LEVEL']}))\n"
    )
    binary.chmod(0o755)
    env_file = tmp_path / "settings.env"
    env_file.write_text(
        f"ENV_NAME='{label}' # deployment\n"
        + ("LOG_LEVEL='INFO'\nCELERY_LOG_LEVEL='WARNING'\n" if explicit else "")
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"ENV_NAME", "LOG_LEVEL", "CELERY_LOG_LEVEL"}
    }
    env["PATH"] = str(tmp_path) + os.pathsep + env["PATH"]
    result = subprocess.run(
        [
            "bash",
            str(ROOT / "install.sh"),
            "compose",
            "--env-file",
            str(env_file),
            "config",
        ],
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    settings = json.loads(result.stdout.splitlines()[-1])
    from coyote_api.version import APPLICATION_VERSION

    assert settings["COYOTE4_IMAGE_TAG"] == (
        APPLICATION_VERSION if suffix == "prod" else f"{APPLICATION_VERSION}-{suffix}"
    )
    assert settings["LOG_LEVEL"] == ("INFO" if explicit else level)
    assert settings["CELERY_LOG_LEVEL"] == ("WARNING" if explicit else level)


def test_center_preflight_resolves_image_tag_without_exported_version(tmp_path):
    """A fresh operator shell can validate production Compose through the wrapper."""
    binary = tmp_path / "docker"
    binary.write_text(
        "#!/usr/bin/env python3\nimport os,sys,json,shlex\n"
        "if 'config' in sys.argv:\n"
        " assert os.environ.get('COYOTE4_IMAGE_TAG'), 'Missing image tag'\n"
        " assert os.environ.get('LOG_LEVEL') == 'INFO'\n"
        " source=sys.argv[sys.argv.index('--env-file')+1]\n"
        " settings=dict(shlex.split(line)[0].split('=',1) for line in open(source) if line.strip())\n"
        " api={'build':{'target':'coyote4_api'},'image':'synthetic-api','environment':settings,'user':settings['COYOTE4_UID']+':'+settings['COYOTE4_GID']}\n"
        f" center={str(ROOT / 'api/src/coyote_api/config/examples/center')!r}\n"
        " api['volumes']=[{'type':'bind','target':target,'source':path} for target,path in "
        "[('/app/center-config',center),('/data',settings['COYOTE4_DATA_HOST_ROOT']),"
        "('/app/logs',settings['COYOTE4_LOGS_HOST_ROOT'])]]\n"
        " print(json.dumps({'services':{'api':api}}))\n"
    )
    binary.chmod(0o755)
    values = {
        "ENV_NAME": "production",
        "SECRET_KEY": "synthetic-preflight-secret",
        "INTERNAL_API_TOKEN": "synthetic-preflight-token",
        "PASSWORD_TOKEN_SALT": "synthetic-preflight-salt",
        "REDIS_PASSWORD": "a" * 64,
        "CACHE_REDIS_URL": "redis://:synthetic_redis_password@127.0.0.1:6379/0",
        "CELERY_BROKER_URL": "redis://:synthetic_redis_password@127.0.0.1:6379/1",
        "CELERY_RESULT_BACKEND": "redis://:synthetic_redis_password@127.0.0.1:6379/2",
        "COYOTE4_MONGO_URI": "mongodb://127.0.0.1:27017/",
        "COYOTE4_DB": "preflight_app",
        "IDENTITY_DB": "preflight_identity",
        "KNOWLEDGEBASE_DB": "preflight_kb",
        "BAM_DB": "preflight_bam",
        "COYOTE4_APP_NETWORK": "preflight-net",
        "COYOTE4_UID": str(os.getuid()),
        "COYOTE4_GID": str(os.getgid()),
        "COYOTE4_DATA_HOST_ROOT": str(tmp_path),
        "COYOTE4_LOGS_HOST_ROOT": str(tmp_path),
    }
    env_file = tmp_path / "settings.env"
    env_file.write_text("".join(f"{key}='{value}'\n" for key, value in values.items()))
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"ENV_NAME", "LOG_LEVEL", "CELERY_LOG_LEVEL", "COYOTE4_IMAGE_TAG"}
    }
    env.update(PATH=str(tmp_path) + os.pathsep + env["PATH"], PYTHON_BIN=sys.executable)
    result = subprocess.run(
        [
            "bash",
            str(ROOT / "install.sh"),
            "check",
            "--resolved",
            "--env-file",
            str(env_file),
            "--compose-file",
            "deploy/compose/docker-compose.yml",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "passed local validation" in result.stderr
