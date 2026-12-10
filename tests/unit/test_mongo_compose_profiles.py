"""Offline Compose rendering: MongoDB must be opt-in, with independent storage."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def render(*profiles, backup_mount=False, backup_root=None):
    if not shutil.which("docker"):
        pytest.skip("Docker Compose is required for offline profile rendering")
    command = [
        "docker",
        "compose",
        "--env-file",
        "deploy/env/example.env",
        "--env-file",
        "deploy/env/example.mongo-server.env",
        "--env-file",
        "deploy/env/example.mongo-split.env",
        "-f",
        "deploy/compose/docker-compose.yml",
        "-f",
        "deploy/compose/docker-compose.mongo.yml",
    ]
    if backup_mount:
        command.extend(["-f", "deploy/compose/docker-compose.mongo-backup.yml"])
    environment = {
        **{
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("COYOTE4_", "IDENTITY_", "KNOWLEDGEBASE_", "BAM_", "MONGO_"))
        },
        "COYOTE4_VERSION": "4.0.0",
        "COYOTE4_IMAGE_TAG": "4.0.0-prod",
        "MONGO_UID": "12345",
        "MONGO_GID": "23456",
    }
    if backup_root is not None:
        environment["COYOTE4_MONGO_BACKUP_HOST_ROOT"] = backup_root
    for profile in profiles:
        command.extend(["--profile", profile])
    result = subprocess.run(
        command + ["config", "--format", "json"],
        cwd=ROOT,
        env=environment,
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(result.stdout)


@pytest.mark.parametrize(
    "profiles,expected",
    [
        ((), set()),
        (("mongo",), {"mongo", "mongo_init"}),
        (("mongo-kb",), {"mongo-kb", "mongo_kb_init"}),
        (("mongo", "mongo-kb"), {"mongo", "mongo_init", "mongo-kb", "mongo_kb_init"}),
    ],
)
def test_mongo_services_are_selected_only_by_profile(profiles, expected):
    services = render(*profiles)["services"]
    assert {name for name in services if name.startswith("mongo")} == expected


def test_split_profile_has_independent_replica_sets_and_one_dbpath_per_instance():
    services = render("mongo", "mongo-kb")["services"]
    assert "coyote4-rs" in services["mongo"]["command"]
    assert "coyote4-kb-rs" in services["mongo-kb"]["command"]
    sources = []
    for name in ("mongo", "mongo-kb"):
        service = services[name]
        assert service["environment"]["MONGO_UID"] == "12345"
        assert int(service["memswap_limit"]) == int(service["mem_limit"]) == 8 * 1024**3
        assert float(service["cpus"]) == 4.0
        assert service["environment"]["MONGO_GID"] == "23456"
        assert service["environment"]["HOME"] == "/tmp"
        assert service["command"][-1] == "/run/coyote4-mongo/keyfile"
        assert service["tmpfs"] == ["/run/coyote4-mongo"]
        assert service["healthcheck"]["test"][1].startswith('gosu "$$MONGO_UID:$$MONGO_GID"')
        assert "security_opt" not in service
        paths = [v for v in services[name]["volumes"] if v["target"] == "/data/db"]
        assert len(paths) == 1
        sources.append(paths[0]["source"])
    assert sources[0] != sources[1]
    for name in ("mongo_init", "mongo_kb_init"):
        assert services[name]["user"] == "12345:23456"
    for name in ("api", "worker", "maintenance-worker", "beat"):
        env = services[name]["environment"]
        assert "mongo-app:27017" in env["COYOTE4_MONGO_URI"]
        assert "mongo-kb:27017" in env["KNOWLEDGEBASE_MONGO_URI"]


@pytest.mark.parametrize("backup_root", ["", "/synthetic/backups"])
def test_backup_mount_is_absent_without_overlay(backup_root):
    services = render("mongo", "mongo-kb", backup_root=backup_root)["services"]
    for name in ("mongo", "mongo-kb"):
        assert all(volume["target"] != "/backup" for volume in services[name]["volumes"])


def test_backup_overlay_preserves_other_mounts_and_knowledgebase_service():
    baseline = render("mongo", "mongo-kb")["services"]
    services = render("mongo", "mongo-kb", backup_mount=True, backup_root="/synthetic/backups")[
        "services"
    ]
    mounts = services["mongo"]["volumes"]
    assert [v for v in mounts if v["target"] != "/backup"] == baseline["mongo"]["volumes"]
    backup = [v for v in mounts if v["target"] == "/backup"]
    assert len(backup) == 1
    assert backup[0]["source"] == "/synthetic/backups"
    # Compose may omit false-valued fields from its normalized JSON output.
    assert backup[0].get("bind", {}).get("create_host_path", False) is False
    assert services["mongo-kb"] == baseline["mongo-kb"]


def test_backup_overlay_requires_explicit_directory():
    with pytest.raises(subprocess.CalledProcessError) as error:
        render("mongo", backup_mount=True, backup_root="")
    assert "COYOTE4_MONGO_BACKUP_HOST_ROOT" in error.value.stderr


@pytest.mark.parametrize(
    "legacy,kb,addresses,hosts",
    [
        (False, False, "127.0.0.1, 192.0.2.10,127.0.0.1", {"127.0.0.1", "192.0.2.10"}),
        (True, False, "127.0.0.1,192.0.2.10", {"127.0.0.1", "192.0.2.10"}),
        (True, True, "::1,2001:db8::2", {"::1", "2001:db8::2"}),
        (False, True, "[::1]", {"::1"}),
    ],
)
def test_installer_creates_exact_host_bindings_and_preserves_mounts(
    tmp_path, monkeypatch, legacy, kb, addresses, hosts
):
    """Render the profile passed to startup without connecting to a container runtime."""
    from deploy.installer import infrastructure

    if not shutil.which("docker"):
        pytest.skip("Offline Compose rendering requires Docker Compose")
    name = "mongo-kb" if kb else "mongo"
    prefix = "KNOWLEDGEBASE_MONGO" if kb else "COYOTE4_MONGO"
    env_file = tmp_path / "mongo.env"
    env_file.write_text(
        f"{prefix}_BIND_ADDRESS='{addresses}'\n{prefix}_PORT=8802\n"
        "COYOTE4_APP_NETWORK=synthetic-network\nMONGO_UID=12345\nMONGO_GID=23456\n"
        "COMPOSE_PROJECT_NAME=synthetic-mongo\n"
    )

    def render_start(profile, operation, service):
        assert (operation, service, profile.project) == ("start", name, "synthetic-mongo")
        result = subprocess.run(
            ["docker", "compose", *profile.arguments(), "config", "--format", "json"],
            env=profile.process_env,
            check=True,
            text=True,
            capture_output=True,
        )
        model = json.loads(result.stdout)["services"][name]
        assert {(p["host_ip"], int(p["published"]), p["target"]) for p in model["ports"]} == {
            (host, 8802, 27017) for host in hosts
        }
        assert any(
            mount["source"] == str(ROOT / "deploy/compose/mongo-init/mongo-entrypoint.sh")
            for mount in model["volumes"]
        )
        return 0

    monkeypatch.setattr(infrastructure, "_operate", render_start)
    args = ["start", "--mode", "docker", "--env-file", str(env_file)]
    if kb:
        args.append("--knowledgebase")
    if legacy:
        args.append("--legacy")
    assert infrastructure.main("mongo", args) == 0


@pytest.mark.parametrize(
    "addresses,port",
    [
        ("127.0.0.1,", "8802"),
        ("127.0.0.1,localhost", "8802"),
        ("0.0.0.0,192.0.2.1", "8802"),
        ("::1", "0"),
        ("::1", "65536"),
    ],
)
def test_bad_publication_fails_plan_before_compose(tmp_path, addresses, port):
    from deploy.installer import infrastructure

    path = tmp_path / "mongo.env"
    path.write_text(f"COYOTE4_MONGO_BIND_ADDRESS={addresses}\nCOYOTE4_MONGO_PORT={port}\n")
    with pytest.raises(ValueError, match="COYOTE4_MONGO_"):
        infrastructure.main("mongo", ["plan", "--mode", "docker", "--env-file", str(path)])


@pytest.mark.parametrize(
    "memory,combined,valid",
    [
        ("8g", "8192m", True),
        ("8GB", "10g", True),
        (1024, 1024, True),
        ("8g", "7g", False),
        ("8g", "-1", False),
        ("0", "8g", False),
        ("8g", "bb", False),
    ],
)
def test_mongo_budget_is_finite_and_covers_ram(memory, combined, valid):
    from deploy.installer.infrastructure import _mongo_memory_limits

    if valid:
        _mongo_memory_limits(memory, combined)
    else:
        with pytest.raises(ValueError, match="MONGO_CONTAINER"):
            _mongo_memory_limits(memory, combined)
