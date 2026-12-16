"""Exercise mixed native/container deployment boundaries without contacting services."""

import json
import plistlib
import shutil
import socket
import subprocess
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from deploy.installer import cli, infrastructure, native, native_process
from deploy.installer.config import Profile, native_environment
from deploy.installer.launchd import LaunchdServices
from deploy.installer.native import NativeInstaller
from deploy.installer.native_services import (
    UserServices,
    operation_lock,
    prepare_directory,
    write_environment,
)
from deploy.installer.process import CommandFailure
from deploy.installer.workflow import Options


@pytest.fixture
def profile(tmp_path, monkeypatch):
    """Select synthetic application targets; no database credentials are inherited."""
    for key in ("ENV_NAME", "LOG_LEVEL", "CELERY_LOG_LEVEL"):
        monkeypatch.delenv(key, raising=False)
    path = tmp_path / "application.env"
    values = {
        "ENV_NAME": "stage",
        "SECRET_KEY": "synthetic-private-key",
        "INTERNAL_API_TOKEN": "synthetic-private-token",
        "PASSWORD_TOKEN_SALT": "synthetic-private-salt",
        "COYOTE4_MONGO_URI": "mongodb://127.0.0.1:29017/?replicaSet=synthetic",
        "IDENTITY_MONGO_URI": "mongodb://127.0.0.1:29017/?replicaSet=synthetic",
        "COYOTE4_DB": "synthetic_application",
        "IDENTITY_DB": "synthetic_identity",
        "PUBLIC_BASE_URL": "http://localhost:6801",
        "CACHE_REDIS_URL": "redis://127.0.0.1:29079/0",
        "CELERY_BROKER_URL": "redis://127.0.0.1:29079/1",
        "CELERY_RESULT_BACKEND": "redis://127.0.0.1:29079/2",
    }
    path.write_text("".join(f"{key}={value}\n" for key, value in values.items()))
    return Profile.load(path, mode="native", directory=tmp_path / "runtime")


def test_native_profile_does_not_inherit_another_deployments_connections(profile, monkeypatch):
    monkeypatch.setenv("COYOTE4_MONGO_URI", "mongodb://unrelated.invalid")
    monkeypatch.setenv("LDAP_SECRET", "unrelated-secret")
    monkeypatch.setenv("ENV_NAME", "production")
    selected = Profile.load(profile.env_file, mode="native", environment="staging")
    assert selected.environment == "stage"
    assert selected.process_env["COYOTE4_MONGO_URI"].startswith("mongodb://127.0.0.1:29017/")
    assert "LDAP_SECRET" not in selected.process_env


def test_explicit_environment_references_never_execute_shell_or_read_ambient_keys(
    tmp_path, monkeypatch
):
    path = tmp_path / "settings.env"
    marker = tmp_path / "unwanted"
    path.write_text(f"ROOT=${{PWD}}/data\nCOPY=${{ROOT}}\nCOMMAND=$(touch {marker})\n")
    values = native_environment(path)
    assert values["ROOT"] == values["COPY"]
    assert values["COMMAND"].startswith("$(touch ")
    assert not marker.exists()
    monkeypatch.setenv("PRIVATE_VALUE", "ambient-secret")
    path.write_text("COPY=${PRIVATE_VALUE}\n")
    with pytest.raises(ValueError, match="Undefined environment reference"):
        native_environment(path)


def test_native_plan_is_read_only_and_never_contacts_systemd_or_databases(profile, monkeypatch):
    process = Mock(side_effect=AssertionError("Unexpected service operation"))
    monkeypatch.setattr(subprocess, "run", process)
    monkeypatch.setattr(subprocess, "Popen", process)
    NativeInstaller(profile, Options()).plan()
    assert not profile.directory.exists()
    process.assert_not_called()


def test_native_port_check_accepts_closed_server_with_connection_still_closing(profile):
    """A stopped proxy can restart while its former client finishes closing TCP."""
    installer = NativeInstaller(profile, Options())
    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        address = server.getsockname()
        installer.ports = {"proxy": address[1]}
        with socket.create_connection(address, timeout=2) as client:
            connection, _ = server.accept()
            with connection:
                connection.shutdown(socket.SHUT_WR)
            server.close()
            assert client.recv(1) == b""
            installer._check_ports()


def test_native_port_check_still_rejects_an_active_listener(profile):
    """Address reuse must not allow deployment over another running server."""
    installer = NativeInstaller(profile, Options())
    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        installer.ports = {"proxy": server.getsockname()[1]}
        with pytest.raises(ValueError, match="Native proxy port .* is unavailable"):
            installer._check_ports()


def test_native_nginx_validation_needs_no_system_log_access(profile):
    """Validate private configuration without opening the system error log or starting a server."""
    if not shutil.which("nginx"):
        pytest.skip("Native Nginx is unavailable")
    installer = NativeInstaller(profile, Options())
    try:
        installer._validate_nginx_version()
    except ValueError as error:
        pytest.skip(str(error))
    profile.directory.mkdir(mode=0o700)
    (profile.directory / "nginx.conf").write_text(
        f'error_log "{profile.directory / "nginx-error.log"}";\n'
        f'pid "{profile.directory / "nginx.pid"}";\nevents {{}}\n'
    )
    result = subprocess.run(
        [*installer.commands()["proxy"], "-t"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "could not open error log file" not in result.stderr
    assert "[alert]" not in result.stderr


@pytest.mark.parametrize(
    "version,supported", [("1.18.0", False), ("1.19.4", False), ("1.19.5", True), ("1.26.3", True)]
)
def test_native_nginx_checks_startup_logging_support(profile, monkeypatch, version, supported):
    monkeypatch.setattr(
        native.subprocess,
        "run",
        Mock(
            return_value=subprocess.CompletedProcess(
                ["nginx", "-v"], 0, "", f"nginx version: nginx/{version}"
            )
        ),
    )
    installer = NativeInstaller(profile, Options())
    if supported:
        installer._validate_nginx_version()
    else:
        with pytest.raises(ValueError, match="Native deployment requires Nginx 1.19.5"):
            installer._validate_nginx_version()


@pytest.mark.parametrize(
    "service,mode",
    [("mongo", "docker"), ("redis", "docker"), ("mongo", "native"), ("redis", "native")],
)
def test_infrastructure_plan_needs_no_application_secrets(tmp_path, monkeypatch, service, mode):
    settings = tmp_path / "server.env"
    settings.write_text("ENV_NAME=stage\n")
    execute = Mock(side_effect=AssertionError("No process allowed during plan"))
    monkeypatch.setattr(subprocess, "run", execute)
    monkeypatch.setattr(subprocess, "Popen", execute)
    args = [service, "plan", "--mode", mode, "--env-file", str(settings)]
    if mode == "native":
        args.extend(["--unit", "synthetic.service"])
    assert cli.main(args) == 0
    execute.assert_not_called()


@pytest.mark.parametrize("service", ["mongo", "redis"])
def test_native_infrastructure_controls_only_the_explicit_unit(tmp_path, monkeypatch, service):
    settings = tmp_path / "server.env"
    settings.write_text("ENV_NAME=stage\n")
    run = Mock(return_value="")
    monkeypatch.setattr(infrastructure.Runner, "run", run)
    assert (
        cli.main(
            [
                service,
                "start",
                "--mode",
                "native",
                "--unit",
                "synthetic.service",
                "--env-file",
                str(settings),
            ]
        )
        == 0
    )
    assert run.call_args.args[0] == ["systemctl", "start", "--", "synthetic.service"]
    assert run.call_count == 1


@pytest.mark.parametrize("service", ["mongo", "redis"])
def test_docker_infrastructure_starts_only_its_server_and_initializer(
    tmp_path, monkeypatch, service
):
    monkeypatch.setenv("ENV_NAME", "production")
    path = tmp_path / "server.env"
    path.write_text("ENV_NAME=stage\n")
    engine = Mock()
    monkeypatch.setattr(infrastructure, "InfrastructureCompose", Mock(return_value=engine))
    assert cli.main([service, "start", "--mode", "docker", "--env-file", str(path)]) == 0
    engine.up_and_wait.assert_called_once_with(service)
    calls = [call.args[0] for call in engine.run.call_args_list]
    assert calls == ([["run", "--rm", "--no-deps", "mongo_init"]] if service == "mongo" else [])


@pytest.mark.parametrize(
    "server,initializer", [("mongo", "mongo_init"), ("mongo-kb", "mongo_kb_init")]
)
def test_legacy_mongo_preflight_ignores_inactive_credentials_and_mounts(
    tmp_path, monkeypatch, server, initializer
):
    env_file = tmp_path / "mongo.env"
    env_file.write_text("ENV_NAME=stage\n")
    # Legacy Compose config can return all four services, even with one profile selected.
    missing_mount = {"type": "bind", "source": str(tmp_path / "absent"), "target": "/data/db"}
    services = {
        name: {"environment": {}, "volumes": [missing_mount]}
        for name in ("mongo", "mongo_init", "mongo-kb", "mongo_kb_init")
    }
    credentials = {
        "MONGO_INITDB_ROOT_USERNAME": "test-root",
        "MONGO_INITDB_ROOT_PASSWORD": "synthetic-root-password",
        "MONGO_APP_USER": "test-app",
        "MONGO_APP_PASSWORD": "synthetic-app-password",
    }
    services[server] = {"environment": credentials}
    services[initializer] = {
        "environment": {
            "MONGO_ROOT_USERNAME": "test-root",
            "MONGO_ROOT_PASSWORD": "synthetic-root-password",
        }
    }
    for service in services.values():
        service.update(mem_limit="8g", memswap_limit="8g")
    engine = infrastructure.InfrastructureCompose
    monkeypatch.setattr(engine, "config", lambda self: {"services": services})
    # Exercise preflight through the CLI; replace only the external container operations.
    monkeypatch.setattr(engine, "up_and_wait", lambda self, name: self.prepare_storage())
    monkeypatch.setattr(engine, "run", lambda self, args: None)
    args = ["start", "--legacy", "--mode", "docker", "--env-file", str(env_file)]
    if server == "mongo-kb":
        args.append("--knowledgebase")
    assert infrastructure.main("mongo", args) == 0
    services[initializer]["volumes"] = [missing_mount]
    with pytest.raises(ValueError, match="Provision the server bind mount"):
        infrastructure.main("mongo", args)
    del credentials["MONGO_INITDB_ROOT_USERNAME"]
    with pytest.raises(ValueError, match=f"{server}: set MONGO_INITDB_ROOT_USERNAME"):
        infrastructure.main("mongo", args)


def test_native_application_retains_external_urls_and_independent_worker_queues(profile):
    installer = NativeInstaller(profile, Options())
    commands = installer.commands()
    assert not {"mongo", "redis"} & commands.keys()
    assert "--queues=ingest" in commands["worker"]
    assert "--queues=default" in commands["maintenance-worker"]
    assert "watchdog.watchmedo" not in commands["api"]
    assert installer.environment["CELERY_BROKER_URL"] == "redis://127.0.0.1:29079/1"
    assert str(profile.directory / "beat-schedule") in commands["beat"]


@pytest.mark.parametrize("environment", ["stage", "test", "dev"])
def test_native_build_refreshes_local_wheels_or_keeps_editable_development(profile, environment):
    """Rebuilding must pick up local source even when its package version is unchanged."""
    runner = Mock()
    installer = NativeInstaller(replace(profile, environment=environment), Options(), runner=runner)
    installer._build()
    installation = next(
        call
        for call in runner.run.call_args_list
        if call.kwargs.get("label") == "Native Python installation"
    )
    command = installation.args[0]
    refreshed = [
        command[index + 1]
        for index, argument in enumerate(command)
        if argument == "--reinstall-package"
    ]
    assert installation.kwargs["extra_env"] == {
        "UV_PROJECT_ENVIRONMENT": str(profile.directory / "venv")
    }
    assert "--frozen" in command
    assert "--reinstall" not in command
    if environment == "dev":
        assert "--no-editable" not in command
        assert refreshed == []
        assert "watch" in command
    else:
        assert "--no-editable" in command
        assert set(refreshed) == {"coyote-server", "coyote-core", "coyote-relay"}
        assert "watch" not in command


def test_native_frontend_receives_no_backend_credentials(profile):
    installer = NativeInstaller(profile, Options())
    environment = installer.public_environment()
    assert environment["ENV_NAME"] == "stage"
    assert environment["PUBLIC_BASE_URL"] == "http://localhost:6801"
    assert (
        not {"SECRET_KEY", "COYOTE4_MONGO_URI", "IDENTITY_MONGO_URI", "CELERY_BROKER_URL"}
        & environment.keys()
    )


def test_native_startup_failure_stops_only_processes_it_started(profile, monkeypatch):
    runner = Mock(redactions={}, run=Mock(return_value=""))
    installer = NativeInstaller(profile, Options(), runner=runner)
    prepare_directory(profile.directory)
    monkeypatch.setattr(installer, "_web_configuration", Mock())
    installer.services = Mock(spec=UserServices)
    installer.services.start.side_effect = [None, None, RuntimeError("synthetic worker failure")]
    with pytest.raises(RuntimeError, match="synthetic worker failure"):
        installer._start()
    installer.services.stop.assert_called_once_with(["monitor", "api"])
    assert (profile.directory / "runtime.json").stat().st_mode & 0o777 == 0o600


def test_redis_failure_prevents_native_bootstrap_and_start(profile, monkeypatch):
    runner = Mock(redactions={}, run=Mock(return_value=""))
    installer = NativeInstaller(profile, Options(steps=("validate", "start")), runner=runner)
    monkeypatch.setattr(native.shutil, "which", lambda name: f"/synthetic/{name}")
    monkeypatch.setattr(installer, "_validate_nginx_version", Mock())
    installer.services = Mock(spec=UserServices)
    monkeypatch.setattr(installer, "_check", Mock(side_effect=ValueError("Redis unavailable")))
    monkeypatch.setattr(installer, "_check_ports", Mock())
    apply = Mock()
    monkeypatch.setattr(installer, "_apply", apply)
    with pytest.raises(ValueError, match="Redis unavailable"):
        installer.run()
    apply.assert_not_called()
    installer.services.start.assert_not_called()


def test_native_indexes_can_be_prebuilt_while_services_are_running(profile, monkeypatch):
    runner = Mock(redactions={}, run=Mock(return_value=""))
    installer = NativeInstaller(profile, Options(steps=("indexes",)), runner=runner)
    monkeypatch.setattr(native.shutil, "which", lambda name: f"/synthetic/{name}")
    monkeypatch.setattr(installer, "_validate_nginx_version", Mock())
    installer.services = Mock(spec=UserServices)
    checks = Mock(side_effect=lambda name, **kwargs: "existing" if name == "state" else "")
    monkeypatch.setattr(installer, "_check", checks)
    execute = Mock()
    monkeypatch.setattr(installer, "_execute", execute)
    installer.run()
    assert [call.args[0] for call in checks.call_args_list] == ["configuration", "state"]
    assert execute.call_args.args[0] == [
        "scripts/database/manage_mongo_indexes.py",
        "apply",
        "--summary",
    ]
    installer.services.assert_stopped.assert_not_called()
    installer.services.start.assert_not_called()
    installer.services.stop.assert_not_called()


def test_native_service_owner_check_prevents_stopping_unrelated_processes(profile):
    runner = Mock(
        redactions={},
        run=Mock(
            return_value=f"{profile.project}-api.service loaded active running Other application\n"
        ),
    )
    manager = UserServices(profile.project, profile.directory, runner)
    with pytest.raises(ValueError, match="another installation"):
        manager.stop(["api"])
    assert runner.run.call_count == 1
    assert "stop" not in runner.run.call_args.args[0]


def test_macos_web_job_uses_only_the_public_snapshot_and_unloads_after_failure(
    profile, monkeypatch
):
    """A failed startup must release the label without publishing backend credentials."""
    monkeypatch.setattr(native.sys, "platform", "darwin")
    runner = Mock(redactions={})
    installer = NativeInstaller(profile, Options(), runner=runner)
    prepare_directory(profile.directory)
    public = profile.directory / "public-runtime.json"
    write_environment(public, installer.public_environment())
    loaded = False

    def launch(command, **kwargs):
        nonlocal loaded
        assert command[0] == "launchctl"
        if command[1] == "bootstrap":
            assert not loaded
            path = Path(command[3])
            job = plistlib.loads(path.read_bytes())
            assert path.stat().st_mode & 0o777 == 0o600
            assert str(public) in job["ProgramArguments"]
            assert installer.environment["SECRET_KEY"] not in path.read_text()
            loaded = True
        elif command[1] == "bootout":
            assert loaded
            loaded = False
        elif command[1] == "print":
            if not loaded:
                raise CommandFailure(113, "No such service")
            return (
                f"\tpath = {profile.directory}/{command[2].split('/')[-1]}.plist\n"
                "\tstate = waiting\n\tlast exit code = 1\n"
            )
        return ""

    runner.run.side_effect = launch
    with pytest.raises(RuntimeError, match="did not become active"):
        installer.services.start("proxy", installer.commands()["proxy"], environment_file=public)
    assert not loaded


def test_macos_stop_checks_all_job_owners_before_unloading(profile):
    """A matching label from another checkout must not authorize a bootout."""
    runner = Mock()
    manager = LaunchdServices(profile.project, profile.directory, runner)
    runner.run.side_effect = [
        f"\tpath = {profile.directory}/org.coyote4.{profile.project}.api.plist\n\tstate = running",
        "\tpath = /unrelated/worker.plist\n\tstate = running",
    ]
    with pytest.raises(ValueError, match="another installation"):
        manager.stop(["api", "worker"])
    assert runner.run.call_count == 2
    assert all(call.args[0][1] == "print" for call in runner.run.call_args_list)


def test_launchd_access_denied_does_not_mean_stopped(profile):
    runner = Mock()
    runner.run.side_effect = CommandFailure(1, "Permission denied")
    manager = LaunchdServices(profile.project, profile.directory, runner)
    with pytest.raises(CommandFailure, match="Permission denied"):
        manager.assert_stopped(["api"])


def test_macos_nginx_uses_configured_mime_directory(profile, monkeypatch):
    """Resolve a non-system Nginx prefix, including paths containing spaces."""
    configuration = profile.directory / "nginx configuration"
    configuration.mkdir(parents=True)
    types = configuration / "mime.types"
    types.touch()
    result = subprocess.CompletedProcess(
        ["nginx", "-V"],
        0,
        "",
        f"configure arguments: --prefix='{configuration}' --conf-path=nginx.conf",
    )
    monkeypatch.setattr(native.sys, "platform", "darwin")
    monkeypatch.setattr(native.subprocess, "run", Mock(return_value=result))
    installer = NativeInstaller(profile, Options())
    assert installer._mime_types() == types
    types.unlink()
    with pytest.raises(ValueError, match="mime.types"):
        installer._mime_types()


def test_absent_native_services_are_safe_to_inspect_and_stop(profile):
    runner = Mock(redactions={}, run=Mock(return_value=""))
    manager = UserServices(profile.project, profile.directory, runner)
    assert manager.status(["api"]) == {"api": "inactive"}
    manager.stop(["api"])
    assert all("stop" not in call.args[0] for call in runner.run.call_args_list)


def test_native_stop_checks_all_owners_before_stopping_any_service(profile):
    runner = Mock(redactions={})
    manager = UserServices(profile.project, profile.directory, runner)
    runner.run.side_effect = [
        f"{profile.project}-api.service loaded active running {manager.description('api')}\n",
        f"{profile.project}-worker.service loaded active running Other owner\n",
    ]
    with pytest.raises(ValueError, match="another installation"):
        manager.stop(["api", "worker"])
    assert all("stop" not in call.args[0] for call in runner.run.call_args_list)


def test_native_operations_cannot_replace_each_others_runtime_settings(profile):
    with operation_lock(profile.directory):
        with pytest.raises(RuntimeError, match="operation is in progress"):
            with operation_lock(profile.directory):
                pytest.fail("Second deployment acquired an active operation lock")
    with operation_lock(profile.directory):
        assert (profile.directory / "operation.lock").exists()


def test_private_runtime_file_preserves_literal_secrets_and_refuses_symlinks(tmp_path):
    path = tmp_path / "runtime.json"
    write_environment(path, {"SECRET": 'synthetic "$value`\\quoted'})
    assert path.stat().st_mode & 0o777 == 0o600
    previous = path.read_text()
    alias = tmp_path / "alias.env"
    alias.symlink_to(path)
    with pytest.raises(ValueError, match="symbolic links"):
        write_environment(alias, {"SECRET": "replacement"})
    assert path.read_text() == previous


def test_native_service_replaces_systemd_manager_environment(tmp_path, monkeypatch):
    path = tmp_path / "runtime.json"
    selected = {"SECRET_KEY": 'synthetic "$literal`\\value', "PATH": "/synthetic"}
    write_environment(path, selected)
    monkeypatch.setenv("COYOTE4_MONGO_URI", "mongodb://unrelated.invalid")
    execute = Mock()
    monkeypatch.setattr(native_process.os, "execvpe", execute)
    native_process.main([str(path), "synthetic-service", "argument"])
    execute.assert_called_once_with(
        "synthetic-service", ["synthetic-service", "argument"], selected
    )


def test_native_prepare_preserves_existing_data_and_checks_installation_identity(profile):
    installer = NativeInstaller(profile, Options())
    installer._prepare()
    data = Path(installer.environment["COYOTE4_DATA_ROOT"])
    document = data / "retained.txt"
    document.write_text("synthetic retained artifact")
    installer._prepare()
    assert document.read_text() == "synthetic retained artifact"
    metadata = profile.directory / "installation.json"
    metadata.write_text(json.dumps({"workspace": "another installation"}))
    with pytest.raises(ValueError, match="different installation"):
        installer._prepare()
    assert document.read_text() == "synthetic retained artifact"
