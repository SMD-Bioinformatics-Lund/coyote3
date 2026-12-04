"""Container installation rejects wheel drift and invalid production provenance."""

import hashlib
import json
import zipfile

import pytest

from scripts.release.verify_sdk_artifact import verify_compose_artifacts, verify_sdk_artifact


@pytest.fixture
def artifact(tmp_path):
    """Create a synthetic wheel and a matching retained production record."""
    release = tmp_path / "release.toml"
    release.write_text(
        'application_version="4.0.0"\nsdk_version="4.0.0"\nserver_version="1.0.0"\n'
        'relay_version="1.0.0"\n'
        'atlas_version="1.0.0"\ndemo_version="1.0.0"\n'
        "http_api_major=1\ncenter_configuration_format=1\n"
    )
    artifacts = {}
    for package, version in (
        ("coyote-core", "4.0.0"),
        ("coyote-server", "1.0.0"),
        ("coyote-relay", "1.0.0"),
        ("coyote-atlas", "1.0.0"),
        ("coyote-demo", "1.0.0"),
    ):
        wheel = tmp_path / f"{package.replace('-', '_')}-{version}-py3-none-any.whl"
        with zipfile.ZipFile(wheel, "w") as archive:
            archive.writestr(
                f"{package.replace('-', '_')}-{version}.dist-info/METADATA",
                f"Name: {package}\nVersion: {version}\n",
            )
        artifacts[package] = {
            "filename": wheel.name,
            "version": version,
            "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
        }
    wheel = tmp_path / artifacts["coyote-core"]["filename"]
    record = {
        "application_version": "4.0.0",
        "sdk_version": "4.0.0",
        "server_version": "1.0.0",
        "relay_version": "1.0.0",
        "atlas_version": "1.0.0",
        "demo_version": "1.0.0",
        "http_api_major": 1,
        "center_configuration_format": 1,
        "source_commit": "a" * 40,
        "source_dirty": False,
        "release_mode": "production",
        "artifacts": artifacts,
    }
    (tmp_path / "release-record.json").write_text(json.dumps(record))
    return tmp_path, release, wheel, record


def test_image_accepts_the_exact_tested_artifact(artifact):
    directory, release, _, record = artifact
    assert (
        verify_sdk_artifact(directory, release, production=True, source_commit="a" * 40) == record
    )


def test_image_rejects_modified_wheel(artifact):
    directory, release, wheel, _ = artifact
    wheel.write_bytes(wheel.read_bytes() + b"modified")
    with pytest.raises(ValueError, match="checksum"):
        verify_sdk_artifact(directory, release, production=True, source_commit="a" * 40)


@pytest.mark.parametrize("failure", ["missing", "modified"])
@pytest.mark.parametrize("package", ["coyote-relay", "coyote-atlas", "coyote-demo"])
def test_independent_services_are_part_of_verified_deployment_artifacts(artifact, failure, package):
    directory, release, _, record = artifact
    client = record["artifacts"][package]
    if failure == "missing":
        del record["artifacts"][package]
        (directory / "release-record.json").write_text(json.dumps(record))
    else:
        wheel = directory / client["filename"]
        wheel.write_bytes(wheel.read_bytes() + b"modified")
    with pytest.raises(ValueError, match="exactly the selected|checksum"):
        verify_sdk_artifact(directory, release, production=True, source_commit="a" * 40)


@pytest.mark.parametrize(
    "field,value",
    [
        ("source_dirty", True),
        ("release_mode", "development"),
        ("source_commit", "b" * 40),
        ("sdk_version", "2.0.0"),
        ("server_version", "2.0.0"),
        ("relay_version", "2.0.0"),
        ("atlas_version", "2.0.0"),
        ("demo_version", "2.0.0"),
        ("http_api_major", 2),
    ],
)
def test_image_rejects_invalid_production_record(artifact, field, value):
    directory, release, _, record = artifact
    record[field] = value
    (directory / "release-record.json").write_text(json.dumps(record))
    with pytest.raises(ValueError):
        verify_sdk_artifact(directory, release, production=True, source_commit="a" * 40)


def test_development_artifact_requires_an_explicit_development_build(artifact):
    directory, release, _, record = artifact
    record.update(source_dirty=True, release_mode="development")
    (directory / "release-record.json").write_text(json.dumps(record))
    assert verify_sdk_artifact(directory, release, production=False)["source_dirty"]
    with pytest.raises(ValueError, match="production release record"):
        verify_sdk_artifact(directory, release, production=True, source_commit="a" * 40)


@pytest.mark.parametrize("failure", [None, "missing", "checksum", "commit", "development"])
def test_compose_preflight_checks_resolved_context_and_provenance(artifact, failure):
    """Installation checks the same artifact identity and provenance as the image build."""
    directory, release, wheel, record = artifact
    if failure == "missing":
        (directory / "release-record.json").unlink()
    elif failure == "checksum":
        wheel.write_bytes(wheel.read_bytes() + b"changed")
    elif failure in {"commit", "development"}:
        if failure == "commit":
            record["source_commit"] = "b" * 40
        else:
            record.update(release_mode="development", source_dirty=True)
        (directory / "release-record.json").write_text(json.dumps(record))
    config = directory / "compose.json"
    config.write_text(
        json.dumps(
            {
                "services": {
                    "api": {
                        "build": {
                            "additional_contexts": {"sdk_artifact": str(directory)},
                            "args": {"GIT_COMMIT": "a" * 40},
                        }
                    }
                }
            }
        )
    )
    if failure:
        with pytest.raises(ValueError, match="COYOTE4_SDK_ARTIFACT_DIR"):
            verify_compose_artifacts(config, release)
    else:
        verify_compose_artifacts(config, release)


def test_editable_development_build_needs_no_wheel_context(tmp_path):
    """Development overlays without a named SDK context retain their source build path."""
    config = tmp_path / "compose.json"
    config.write_text(json.dumps({"services": {"api": {"build": {"context": "."}}}}))
    verify_compose_artifacts(config, tmp_path / "unused-release.toml")


def test_native_production_installs_only_the_verified_server_distributions(artifact, monkeypatch):
    from unittest.mock import Mock

    from deploy.installer import native
    from deploy.installer.config import Profile
    from deploy.installer.workflow import Options

    directory, release, wheel, _ = artifact
    monkeypatch.setattr(native, "ROOT", release.parent)
    settings = directory / "synthetic.env"
    settings.write_text(
        f"ENV_NAME=production\nCOYOTE4_DB=synthetic\nIDENTITY_DB=synthetic_identity\nPUBLIC_BASE_URL=https://synthetic.invalid\nCOYOTE4_SDK_ARTIFACT_DIR={directory}\n"
    )
    profile = Profile.load(
        settings, mode="native", environment="prod", directory=directory / "runtime"
    )
    runner = Mock()
    runner.production_revision.return_value = "a" * 40
    installer = native.NativeInstaller(profile, Options(), runner=runner)
    installer._build()
    invocation = next(
        c.args[0]
        for c in runner.run.call_args_list
        if c.kwargs.get("label") == "Install verified native wheels"
    )
    assert str(wheel) in invocation
    assert {p for p in invocation if p.endswith(".whl")} == {
        str(path) for path in directory.glob("*.whl") if not path.name.startswith("coyote_demo")
    }
    wheel.write_bytes(b"synthetic mismatched release")
    runner.reset_mock()
    with pytest.raises(ValueError, match="checksum"):
        installer._build()
    assert all(c.args[0][0] != "uv" for c in runner.run.call_args_list)


def test_installed_server_bytes_must_match_the_verified_wheels(artifact, monkeypatch, tmp_path):
    import importlib.metadata
    from types import SimpleNamespace

    from scripts.release.verify_sdk_artifact import verify_installed_server

    directory, _, _, record = artifact
    installed = tmp_path / "installed"
    installed.mkdir()
    for wheel in directory.glob("*.whl"):
        with zipfile.ZipFile(wheel) as archive:
            archive.extractall(installed)
    monkeypatch.setattr(
        importlib.metadata,
        "distribution",
        lambda _: SimpleNamespace(locate_file=installed.joinpath),
    )
    verify_installed_server(directory, record)
    next(installed.glob("coyote_server-*.dist-info/METADATA")).write_text(
        "different installed bytes"
    )
    with pytest.raises(ValueError, match="Installed coyote-server differs"):
        verify_installed_server(directory, record)
