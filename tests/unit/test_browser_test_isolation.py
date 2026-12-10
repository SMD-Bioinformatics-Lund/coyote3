# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Reject browser-test configurations that could reach or reuse clinical storage."""

from copy import deepcopy
from unittest.mock import Mock

import pytest

from deploy.installer.browser_tests import _idle_resources, validate_stack
from deploy.installer.demo import load_settings, prepare


def test_idle_sampling_cannot_observe_other_containers_when_the_owned_stack_is_gone():
    runner = Mock()
    runner.run.return_value = ""
    with pytest.raises(RuntimeError, match="no running containers"):
        _idle_resources(runner, ["docker", "compose", "--project-name", "fixture"])
    assert runner.run.call_count == 1
    assert runner.run.call_args.args[0][-2:] == ["ps", "--quiet"]


@pytest.fixture
def isolated_stack(tmp_path):
    """Use the demo's generated credentials and independently owned Compose resources."""
    prepare(tmp_path / "fresh", mode="docker", port=43111)
    record = load_settings(tmp_path / "fresh")
    project = record["compose"]["COYOTE_DEMO_PROJECT"]
    services = {
        name: {"networks": {"demo": {}}}
        for name in (
            "demo-mongo",
            "demo-replica",
            "demo-redis",
            "demo-storage",
            "demo-bootstrap",
            "api",
            "worker",
            "maintenance-worker",
            "beat",
            "frontend",
        )
    }
    for name in ("demo-storage", "demo-bootstrap", "api", "worker", "maintenance-worker", "beat"):
        services[name]["environment"] = deepcopy(record["environment"])
    services["frontend"]["networks"]["browser"] = {}
    services["frontend"]["ports"] = [{"host_ip": "127.0.0.1", "published": "43111", "target": 3000}]
    services["demo-mongo"]["volumes"] = [{"type": "volume", "source": "data", "target": "/data/db"}]
    return {
        "name": project,
        "services": services,
        "networks": {
            "demo": {"internal": True, "name": project + "_demo"},
            "browser": {"name": project + "_browser"},
        },
        "volumes": {"data": {"name": project + "_data"}},
    }


def validate(config):
    validate_stack(config, config["name"], 43111)


def test_new_demo_stack_is_accepted(isolated_stack):
    validate(isolated_stack)


@pytest.mark.parametrize(
    "service", ["api", "worker", "maintenance-worker", "beat", "demo-bootstrap"]
)
def test_every_database_writer_must_use_demo_storage(isolated_stack, service):
    isolated_stack["services"][service]["environment"]["COYOTE4_DB"] = "coyote4_production"
    with pytest.raises(ValueError):
        validate(isolated_stack)


@pytest.mark.parametrize(
    "uri",
    [
        "mongodb://user:secret@production.example.test:27017/",
        "mongodb://user:secret@127.0.0.1:28801/",
    ],
)
def test_remote_database_and_local_tunnel_are_both_rejected(isolated_stack, uri):
    isolated_stack["services"]["api"]["environment"]["COYOTE4_MONGO_URI"] = uri
    with pytest.raises(ValueError):
        validate(isolated_stack)


def test_existing_host_data_cannot_be_mounted(isolated_stack):
    isolated_stack["services"]["demo-mongo"]["volumes"][0].update(
        type="bind", source="/existing-data"
    )
    with pytest.raises(ValueError, match="mount host"):
        validate(isolated_stack)


def test_external_volume_cannot_be_selected(isolated_stack):
    isolated_stack["volumes"]["data"]["external"] = True
    with pytest.raises(ValueError, match="existing networks or volumes"):
        validate(isolated_stack)


def test_volume_with_another_projects_name_is_rejected(isolated_stack):
    isolated_stack["volumes"]["data"]["name"] = "ordinary_mongo"
    with pytest.raises(ValueError, match="existing networks or volumes"):
        validate(isolated_stack)


def test_database_cannot_publish_a_host_port(isolated_stack):
    isolated_stack["services"]["demo-mongo"]["ports"] = [{"published": "27017", "target": 27017}]
    with pytest.raises(ValueError, match="cannot publish"):
        validate(isolated_stack)


def test_frontend_cannot_be_exposed_to_the_network(isolated_stack):
    isolated_stack["services"]["frontend"]["ports"][0]["host_ip"] = "0.0.0.0"
    with pytest.raises(ValueError, match="loopback"):
        validate(isolated_stack)


def test_worker_cannot_join_the_host_network(isolated_stack):
    isolated_stack["services"]["worker"]["network_mode"] = "host"
    with pytest.raises(ValueError, match="host networks"):
        validate(isolated_stack)


def test_idle_window_requires_distinct_successes_from_both_scheduled_tasks():
    from deploy.installer.browser_tests import _completed_scheduled_tasks

    prefix = "Task coyote_api.tasks.maintenance."
    logs = "\n".join(
        prefix + event
        for event in (
            "export_audit_checkpoint[abc-1] received",
            "export_audit_checkpoint[abc-1] succeeded in 0.1s: {'status': 'exported'}",
            "export_audit_checkpoint[abc-1] succeeded in 0.1s: {'status': 'exported'}",
            "export_audit_checkpoint[abc-3] succeeded in 0.1s: {'status': 'not_configured'}",
            "run_retention_maintenance[abc-2] raised unexpected",
            "run_retention_maintenance[abc-4] succeeded in 0.1s: {'status': 'disabled'}",
        )
    )
    assert _completed_scheduled_tasks(logs) == {
        "export_audit_checkpoint": 1,
        "run_retention_maintenance": 0,
    }


def test_bulk_benchmark_archives_preserve_paired_genotypes_and_disjoint_variant_positions(tmp_path):
    import io
    import zipfile

    import yaml

    from deploy.installer.browser_tests import _prepare_bundles
    from scripts.quality.benchmark_analysts import _archive

    bundles = tmp_path / "bundles"
    _prepare_bundles(bundles)
    positions = set()
    for level in (1, 25):
        files = _archive(bundles, level, 8)
        manifest = yaml.safe_load(files["yaml_file"][1])
        assert manifest["paired"] and manifest["name"] == f"DEMO_CAPACITY_{level}"
        with zipfile.ZipFile(io.BytesIO(files["data_archive"][1])) as zip_file:
            vcf = zip_file.read(manifest["vcf_files"]).splitlines()
            assert any(line.startswith(b"#CHROM") for line in vcf)
            records = [line.split(b"\t") for line in vcf if not line.startswith(b"#")]
            assert len(records) == 8 and all(len(row) == 11 for row in records)
            submitted = {int(row[1]) for row in records}
            assert len(submitted) == 8 and positions.isdisjoint(submitted)
            positions.update(submitted)
