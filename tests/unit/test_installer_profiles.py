"""Verify deployment planning, command boundaries and credential-safe failures."""

import subprocess
from unittest.mock import Mock

import pytest

from deploy.installer import cli, compose, compose_v1, config
from deploy.installer.config import Profile
from deploy.installer.native import NativeInstaller
from deploy.installer.process import CommandFailure, Runner
from deploy.installer.workflow import Installer, Options, Target


@pytest.fixture
def environment_file(tmp_path, monkeypatch):
    """Supply an explicit synthetic target without inheriting operator selections."""
    settings = {
        "SECRET_KEY": "synthetic-secret-key",
        "INTERNAL_API_TOKEN": "synthetic-internal-token",
        "PASSWORD_TOKEN_SALT": "synthetic-password-salt",
        "REDIS_PASSWORD": "synthetic_redis_password",
        "CACHE_REDIS_URL": "redis://:synthetic_redis_password@127.0.0.1:6379/0",
        "CELERY_BROKER_URL": "redis://:synthetic_redis_password@127.0.0.1:6379/1",
        "CELERY_RESULT_BACKEND": "redis://:synthetic_redis_password@127.0.0.1:6379/2",
        "COYOTE4_MONGO_URI": "mongodb://synthetic.invalid",
    }
    for key in (*settings, "ENV_NAME", "LOG_LEVEL", "CELERY_LOG_LEVEL"):
        monkeypatch.delenv(key, raising=False)
    path = tmp_path / "settings.env"
    path.write_text("".join(f"{key}={value}\n" for key, value in settings.items()))
    return path


def test_native_index_writes_use_profile_maintenance_login_only_for_knowledgebase(
    environment_file, tmp_path, monkeypatch
):
    reader = "mongodb://reader@synthetic.invalid/"
    builder = "mongodb://index-builder@synthetic.invalid/"
    monkeypatch.setenv("COYOTE_INSTALL_KB_URI", "mongodb://ambient.invalid/")
    with environment_file.open("a") as profile_file:
        profile_file.write(
            "PUBLIC_BASE_URL=http://synthetic.invalid\nCOYOTE4_DB=app\nIDENTITY_DB=identity\n"
            f"KNOWLEDGEBASE_MONGO_URI={reader}\nCOYOTE_INSTALL_KB_URI={builder}\n"
        )
    environment_file.chmod(0o600)
    runner = Mock(redactions={})
    installer = NativeInstaller(
        Profile.load(environment_file, mode="native"), Options(), runner=runner
    )
    assert "COYOTE_INSTALL_KB_URI" not in installer.environment
    for action, scope, collection, expected in (
        ("apply", "knowledgebase", "knowledgebase.cosmic_copy_number", builder),
        ("plan", "knowledgebase", "knowledgebase.cosmic_copy_number", None),
        ("status", "knowledgebase", "knowledgebase.cosmic_copy_number", None),
        ("apply", "all", "primary.samples", None),
    ):
        runner.reset_mock()
        installer.manage_indexes(action, scope, collection, None)
        overrides = [call.kwargs["extra_env"] for call in runner.run.call_args_list]
        assert overrides == (
            [{"COYOTE_INSTALL_KB_URI": expected}, {"KNOWLEDGEBASE_MONGO_URI": expected}]
            if expected
            else [{}]
        )
        assert installer.environment["KNOWLEDGEBASE_MONGO_URI"] == reader

    environment_file.chmod(0o640)
    runner.reset_mock()
    with pytest.raises(ValueError, match="owner-only"):
        installer.manage_indexes("apply", "knowledgebase", "cosmic_copy_number", None)
    runner.run.assert_not_called()
    override = tmp_path / "one-time-login"
    override.write_text("mongodb://other-builder@synthetic.invalid/")
    override.chmod(0o600)
    installer.manage_indexes("apply", "knowledgebase", "cosmic_copy_number", override)
    assert runner.run.call_args.kwargs["extra_env"] == {
        "KNOWLEDGEBASE_MONGO_URI": override.read_text()
    }


@pytest.mark.parametrize(("responses", "failure"), [([7, 0], None), ([7, 7, 7], 7), ([22], 22)])
def test_health_check_with_legacy_curl(environment_file, tmp_path, monkeypatch, responses, failure):
    """A late listener can recover; persistent refusal and HTTP errors still fail deployment."""
    statuses = tmp_path / "responses"
    statuses.write_text("".join(f"{code}\n" for code in responses))
    curl = tmp_path / "curl"
    curl.write_text(
        '#!/bin/sh\nfor arg do [ "$arg" != "--retry-connrefused" ] || exit 2; done\n'
        'read -r code < "$RESPONSES" || exit 1\n'
        'sed "1d" "$RESPONSES" > "$RESPONSES.next" && mv "$RESPONSES.next" "$RESPONSES" || exit 1\n'
        'exit "$code"\n'
    )
    curl.chmod(0o700)
    profile = Profile.load(environment_file)
    runner = Runner(
        {**profile.process_env, "PATH": f"{tmp_path}:/usr/bin:/bin", "RESPONSES": str(statuses)}
    )
    installer = Installer(profile, Options(), runner=runner)
    monkeypatch.setattr("deploy.installer.workflow.time.sleep", lambda seconds: None)
    if failure is None:
        installer._check_http("http://localhost/api/v1/health", label="API", retries=2)
    else:
        with pytest.raises(CommandFailure) as error:
            installer._check_http("http://localhost/api/v1/health", label="API", retries=2)
        assert error.value.returncode == failure
    assert not statuses.read_text()


def test_compose_129_uses_resolved_mounts_ports_and_waits_for_every_active_service(
    environment_file, monkeypatch
):
    """V1 emits short bind syntax and lacks a native readiness wait."""
    rendered = """
networks: {app: {external: true, name: staging-net}}
services:
  api:
    environment: {COYOTE4_DB: stage, IDENTITY_DB: id_stage, PUBLIC_BASE_URL: 'http://example.invalid'}
    volumes: ['/source:/app/center-config:ro', '/logs:/app/logs:rw', 'state:/persist:rw', '/anonymous']
  proxy:
    ports: [8080, '::1:8804:8088/tcp']
  optional:
    profiles: [other]
"""
    runner = Mock(redactions={})
    checks = iter(
        (
            "/api running starting\n/proxy running none",
            "/api running healthy\n/proxy running none",
        )
    )
    services = []

    def command(args, **kwargs):
        if args == ["docker", "compose", "version"]:
            raise RuntimeError("plugin unavailable")
        if args == ["docker-compose", "version", "--short"]:
            return "1.29.2"
        if args[-1] == "config":
            return rendered
        if args[-3:] == ["up", "-d", "--no-build"]:
            return ""
        if "ps" in args:
            services.append(args[-1])
            return f"container-{args[-1]}"
        if args[:2] == ["docker", "inspect"]:
            assert args[-2:] == ["container-api", "container-proxy"]
            return next(checks)
        raise AssertionError(args)

    runner.run.side_effect = command
    monkeypatch.setattr(compose.shutil, "which", lambda _: "/bin/docker-compose")
    monkeypatch.setattr(compose_v1.time, "sleep", lambda _: None)
    engine = compose.Compose(Profile.load(environment_file), runner)
    model = engine.config()
    assert Target.from_config(model).local_url == "http://[::1]:8804"
    mounts = model["services"]["api"]["volumes"]
    assert mounts[0] == {
        "type": "bind",
        "source": "/source",
        "target": "/app/center-config",
        "read_only": True,
    }
    assert mounts[1]["read_only"] is False
    assert mounts[2]["type"] == "volume" and mounts[2]["source"] == "state"
    assert "source" not in mounts[3]
    # This check exercises Compose selection and health without touching host storage.
    monkeypatch.setattr(engine, "prepare_storage", lambda: None)
    monkeypatch.setattr(engine, "validate", lambda: None)
    engine.up_and_wait(no_build=True)
    assert services == ["api", "proxy"]
    assert next(checks, None) is None


@pytest.mark.parametrize(
    ("state", "failure"),
    [
        ("exited none", "failed startup"),
        ("running unhealthy", "failed startup"),
        ("running starting", "Timed out"),
        ("", "Missing container state"),
    ],
)
def test_compose_129_cannot_report_failed_or_unready_container_as_ready(state, failure):
    runner = Mock()
    runner.run.return_value = f"/stage-api {state}" if state else ""
    with pytest.raises(RuntimeError, match=failure):
        compose_v1.wait_for_containers(runner, ["container-api"], timeout=0)


def test_compose_129_reports_every_failed_or_pending_service_in_one_snapshot():
    runner = Mock()
    runner.run.return_value = "/docs running healthy\n/frontend restarting unhealthy\n/proxy exited none\n/api running starting"
    with pytest.raises(RuntimeError) as error:
        compose_v1.wait_for_containers(runner, ["docs", "frontend", "proxy", "api"], timeout=0)
    message = str(error.value)
    assert "/frontend (restarting, unhealthy)" in message
    assert "/proxy (exited, none)" in message
    assert "/api (running, starting)" in message
    assert "/docs" not in message


def test_modern_standalone_compose_uses_native_json_and_wait(environment_file, monkeypatch):
    """A Compose v2 executable can also be installed under the hyphenated name."""
    runner = Mock(redactions={})
    runner.run.side_effect = [
        RuntimeError("plugin unavailable"),
        "v2.39.4",
        '{"services": {"api": {}}}',
    ]
    monkeypatch.setattr(compose.shutil, "which", lambda _: "/bin/docker-compose")
    engine = compose.Compose(Profile.load(environment_file, legacy=True), runner)
    assert engine.config() == {"services": {"api": {}}}
    assert runner.run.call_args.args[0][-3:] == ["config", "--format", "json"]
    command = Mock()
    monkeypatch.setattr(engine, "run", command)
    engine.up_and_wait("redis")
    command.assert_called_once_with(["up", "-d", "--wait", "--wait-timeout", "180", "redis"])


@pytest.mark.parametrize("environment", ["prod", "dev", "stage", "test"])
@pytest.mark.parametrize("legacy", [False, True])
def test_profiles_select_matching_files_and_versioned_images(environment_file, environment, legacy):
    profile = Profile.load(environment_file, environment=environment, legacy=legacy)
    directory = config.ROOT / "deploy" / ("legacy" if legacy else "compose")
    expected = [directory / "docker-compose.yml"]
    if environment != "prod":
        expected.append(directory / f"docker-compose.{environment}.yml")
    assert list(profile.files) == expected
    version = profile.process_env["COYOTE4_VERSION"]
    assert profile.process_env["COYOTE4_IMAGE_TAG"] == (
        version if environment == "prod" else f"{version}-{environment}"
    )


@pytest.mark.parametrize(
    "short,full",
    [("prod", "production"), ("dev", "development"), ("stage", "staging"), ("test", "testing")],
)
@pytest.mark.parametrize("full_argument", [False, True])
def test_cli_accepts_equivalent_deployment_spellings(
    environment_file, monkeypatch, capsys, short, full, full_argument
):
    """CLI names and ENV_NAME may use different spellings of the same deployment."""
    argument, configured = (full, short) if full_argument else (short, full)
    environment_file.write_text(environment_file.read_text() + f"ENV_NAME={configured}\n")
    process = Mock(side_effect=AssertionError("No subprocess may run"))
    monkeypatch.setattr(subprocess, "run", process)
    monkeypatch.setattr(subprocess, "Popen", process)

    assert cli.main(["plan", "--env-file", str(environment_file), "--environment", argument]) == 0

    output = capsys.readouterr().err
    assert f"Environment: {short}; project: coyote4-{short};" in output
    if short != "prod":
        assert f"deploy/compose/docker-compose.{short}.yml" in output
    process.assert_not_called()


@pytest.mark.parametrize("environment", ["stage", "staging"])
def test_mismatched_profile_stops_before_any_process(environment_file, monkeypatch, environment):
    environment_file.write_text(environment_file.read_text() + "ENV_NAME=production\n")
    run = Mock(side_effect=AssertionError("No subprocess may run"))
    monkeypatch.setattr(subprocess, "run", run)
    assert (
        cli.main(["deploy", "--env-file", str(environment_file), "--environment", environment]) == 1
    )
    run.assert_not_called()


@pytest.mark.parametrize("source", ["argument", "file"])
def test_clinical_validation_is_rejected_as_a_deployment(environment_file, monkeypatch, source):
    """A sample validation profile must never select deployment files or services."""
    process = Mock(side_effect=AssertionError("No subprocess may run"))
    monkeypatch.setattr(subprocess, "run", process)
    monkeypatch.setattr(subprocess, "Popen", process)
    arguments = ["plan", "--env-file", str(environment_file)]
    if source == "argument":
        with pytest.raises(SystemExit) as error:
            cli.main([*arguments, "--environment", "validation"])
        assert error.value.code == 2
    else:
        environment_file.write_text(environment_file.read_text() + "ENV_NAME=validation\n")
        assert cli.main(arguments) == 1
    process.assert_not_called()


def test_plan_never_executes_or_prepares_storage(environment_file, monkeypatch, capsys):
    profile = Profile.load(environment_file, environment="stage")
    process = Mock(side_effect=AssertionError("No subprocess may run"))
    storage = Mock(side_effect=AssertionError("No storage may be prepared"))
    monkeypatch.setattr(subprocess, "run", process)
    monkeypatch.setattr(subprocess, "Popen", process)
    monkeypatch.setattr(compose, "prepare", storage)
    before = {
        path: path.read_bytes() for path in environment_file.parent.rglob("*") if path.is_file()
    }
    Installer(profile, Options()).plan()
    after = {
        path: path.read_bytes() for path in environment_file.parent.rglob("*") if path.is_file()
    }
    assert after == before
    assert "synthetic-secret-key" not in capsys.readouterr().err
    process.assert_not_called()
    storage.assert_not_called()


@pytest.mark.parametrize("flag", ["-v", "--volumes", "--volumes=true", "-v=true", "-vt30"])
def test_volume_removal_is_rejected_before_compose(environment_file, flag):
    runner = Mock(redactions={})
    engine = compose.Compose(Profile.load(environment_file), runner)
    with pytest.raises(ValueError, match="never remove deployment data"):
        engine.run(["down", flag])
    runner.run.assert_not_called()


def test_run_arguments_are_not_parsed_as_installer_flags(environment_file, monkeypatch):
    runner = Mock()
    runner.production_revision.return_value = "a" * 40
    runner.environment = {}
    monkeypatch.setattr(cli, "Runner", lambda _: runner)
    engine = Mock()
    monkeypatch.setattr(cli, "Compose", Mock(return_value=engine))
    assert (
        cli.main(
            [
                "compose",
                "--env-file",
                str(environment_file),
                "run",
                "--rm",
                "api",
                "echo",
                "down",
                "-v",
                "--env-file",
                "unrelated",
            ]
        )
        == 0
    )
    engine.run.assert_called_once_with(
        ["run", "--rm", "api", "echo", "down", "-v", "--env-file", "unrelated"]
    )


def test_environment_files_are_data_and_duplicate_keys_are_rejected(tmp_path):
    path = tmp_path / "literal.env"
    marker = tmp_path / "unwanted"
    path.write_text(f"VALUE=$(touch {marker})\nOTHER=value#fragment # comment\n")
    assert config.read_environment(path) == {
        "VALUE": f"$(touch {marker})",
        "OTHER": "value#fragment",
    }
    assert not marker.exists()
    path.write_text("ENV_NAME=prod\nENV_NAME=dev\n")
    with pytest.raises(ValueError, match="Duplicate environment key"):
        config.read_environment(path)


def test_process_failure_redacts_known_secrets_and_uri_credentials(monkeypatch):
    environment = {"SECRET_KEY": "synthetic-private-key"}
    result = subprocess.CompletedProcess(
        [], 1, stderr="synthetic-private-key mongodb://operator:unknown-password@synthetic.invalid"
    )
    monkeypatch.setattr(subprocess, "run", Mock(return_value=result))
    with pytest.raises(RuntimeError) as failure:
        Runner(environment).run(["fake"], label="Validation", capture=True)
    assert "synthetic-private-key" not in str(failure.value)
    assert "unknown-password" not in str(failure.value)
    assert "Validation failed" in str(failure.value)


def test_compose_service_profiles_and_overlay_order_are_preserved(environment_file):
    overlay = config.ROOT / "deploy/compose/docker-compose.redis-tls.yml"
    profile = Profile.load(
        environment_file, environment="stage", overlays=[overlay], service_profiles=["docs"]
    )
    assert profile.files[-1] == overlay
    arguments = profile.arguments()
    assert arguments[-2:] == ["--profile", "docs"]
    assert arguments[arguments.index("--env-file") + 1] == str(environment_file)


def test_production_refuses_source_build_even_with_a_custom_overlay(environment_file, monkeypatch):
    profile = Profile.load(environment_file, environment="prod")
    engine = compose.Compose(profile, Mock(redactions={}))
    monkeypatch.setattr(
        engine,
        "config",
        lambda: {
            "services": {"api": {"environment": {}, "build": {"target": "coyote4_source_api"}}}
        },
    )
    with pytest.raises(ValueError, match="verified production wheel"):
        engine.validate()


def test_production_image_only_overlay_requires_an_immutable_digest(environment_file, monkeypatch):
    profile = Profile.load(environment_file, environment="prod")
    engine = compose.Compose(profile, Mock(redactions={}))
    settings = compose.read_environment(environment_file)
    api = {"image": "example.invalid/server:stable", "environment": settings}
    monkeypatch.setattr(engine, "config", lambda: {"services": {"api": api}})
    with pytest.raises(ValueError, match="immutable registry digest"):
        engine.validate()
    api["image"] = "example.invalid/server@sha256:" + "a" * 64
    engine.validate()
