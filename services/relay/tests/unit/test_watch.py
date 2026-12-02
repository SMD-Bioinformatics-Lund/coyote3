"""Directory service discovery, delivery, recovery and marker ownership."""

import argparse
import hashlib
import json
import subprocess
import threading
import zipfile
from pathlib import Path
from unittest.mock import Mock

import pytest

from coyote_relay import submit, watch


@pytest.fixture
def settings(tmp_path):
    directory = tmp_path / "mount"
    directory.mkdir()
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    (state / "spool").mkdir()
    return argparse.Namespace(
        directory=directory,
        state_dir=state,
        pattern="*coyote4.yaml",
        input_roots=(directory,),
        remote_host=None,
        remote_root=None,
        ssh_port=22,
        base_url="https://coyote.example.test",
        token="synthetic",
        token_file=None,
        token_env=None,
        timeout=30,
    )


def scan(settings):
    watch.scan(settings, threading.Event())


def journal(settings, manifest):
    key = hashlib.sha256(bytes(manifest)).hexdigest()
    return json.loads((settings.state_dir / f"{key}.json").read_text())


def test_recursive_upload_and_restart_poll_only(settings, monkeypatch):
    folder = settings.directory / "run"
    folder.mkdir()
    manifest = folder / "example.coyote4.yaml"
    manifest.write_text("name: example\nvcf_files: called.vcf\ncase:\n  bam: reads.bam\n")
    (folder / "called.vcf").write_bytes(b"synthetic variant file")
    (folder / "other.yaml").write_text("name: ignored")
    (folder / "previous.coyote4.yaml.failed").write_text("name: ignored")
    (folder / "reads.bam").write_bytes(b"metadata only")

    def upload(args, snapshot, token):
        assert token == "synthetic"
        assert snapshot.read_bytes() == manifest.read_bytes()
        with zipfile.ZipFile(args.archive) as archive:
            assert archive.namelist() == ["called.vcf"]
            assert archive.read("called.vcf") == b"synthetic variant file"
        return {"status": "accepted", "task_id": "job1"}

    uploads = Mock(side_effect=upload)
    polls = Mock(
        side_effect=[
            {"state": "STARTED"},
            OSError("interrupted"),
            {"state": "SUCCESS", "result": {"sample_id": "s1"}},
        ]
    )
    monkeypatch.setattr(submit, "upload", uploads)
    monkeypatch.setattr(submit, "fetch_job_status", polls)
    scan(settings)
    assert journal(settings, manifest)["acknowledgement"]["task_id"] == "job1"
    assert not list((settings.state_dir / "spool").iterdir())
    (folder / "called.vcf").unlink()
    scan(settings)
    assert manifest.exists()
    scan(settings)
    assert (folder / "example.coyote4.yaml.done").exists()
    assert journal(settings, manifest)["task_id"] == "job1"
    scan(settings)
    assert uploads.call_count == 1
    assert polls.call_count == 3


def test_remote_only_for_terminal_marker_and_retry(settings, tmp_path, monkeypatch):
    settings.remote_host = "test@host"
    settings.remote_root = tmp_path / "server path"
    settings.remote_root.mkdir()
    local = settings.directory / "example.coyote4.yaml"
    remote = settings.remote_root / local.name
    local.write_text(f"name: example\ncov: '{settings.remote_root}/depth.tsv'\n")
    remote.write_bytes(local.read_bytes())
    (settings.directory / "depth.tsv").write_text("synthetic depth")

    def upload(args, snapshot, token):
        with zipfile.ZipFile(args.archive) as archive:
            assert archive.read("depth.tsv") == b"synthetic depth"
        return {"status": "accepted", "task_id": "job2"}

    def remote_marker(args, script, source, destination, digest):
        assert source == str(remote) and destination == str(remote) + ".failed"
        assert args.remote_host == "test@host"
        if command.call_count == 1:
            raise OSError("SSH unavailable")
        subprocess.run(
            ["sh", "-s", "--", source, destination, digest], input=script, text=True, check=True
        )

    command = Mock(side_effect=remote_marker)
    uploads = Mock(side_effect=upload)
    polls = Mock(side_effect=[{"state": "PENDING"}, {"state": "FAILURE", "error": "invalid"}])
    monkeypatch.setattr(submit, "remote_command", command)
    monkeypatch.setattr(submit, "fetch_remote", lambda *args: pytest.fail("unexpected SSH fetch"))
    monkeypatch.setattr(submit, "upload", uploads)
    monkeypatch.setattr(submit, "fetch_job_status", polls)
    scan(settings)
    command.assert_not_called()
    scan(settings)
    assert journal(settings, local)["state"] == "terminal"
    scan(settings)
    assert local.exists()
    assert not remote.exists()
    assert Path(str(remote) + ".failed").read_bytes() == local.read_bytes()
    scan(settings)  # Simulate a read-only mount still displaying its old directory contents.
    assert (uploads.call_count, polls.call_count, command.call_count) == (1, 2, 2)


def test_missing_file_waits_while_invalid_manifest_is_acknowledged(settings, monkeypatch):
    missing = settings.directory / "missing-coyote4.yaml"
    invalid = settings.directory / "invalid-coyote4.yaml"
    missing.write_text("name: example\nvcf_files: missing.vcf")
    invalid.write_text("[]")
    uploads = Mock(return_value={"status": "accepted", "task_id": "j"})
    monkeypatch.setattr(submit, "upload", uploads)
    monkeypatch.setattr(submit, "fetch_job_status", lambda *a, **k: {"state": "PENDING"})
    scan(settings)
    uploads.assert_not_called()
    assert missing.exists()
    assert Path(str(invalid) + ".failed").exists()
    (settings.directory / "missing.vcf").touch()
    scan(settings)
    assert journal(settings, missing)["state"] == "accepted"
    uploads.assert_called_once()


@pytest.mark.parametrize(
    "failure,expected",
    [
        (submit.UploadResponseError(401, "expired"), "retry"),
        (submit.UploadConnectionError("offline"), "retry"),
        (submit.UploadResponseError(422, "invalid"), "marked"),
        (submit.UploadResponseError(500, "uncertain"), "pending"),
        (ValueError("connection lost after upload"), "pending"),
    ],
)
def test_retry_only_when_delivery_is_known(settings, monkeypatch, failure, expected):
    manifest = settings.directory / "case-coyote4.yaml"
    manifest.write_text("name: example")
    uploads = Mock(side_effect=[failure, {"status": "accepted", "task_id": "j"}])
    monkeypatch.setattr(submit, "upload", uploads)
    monkeypatch.setattr(submit, "fetch_job_status", lambda *a, **k: {"state": "PENDING"})
    scan(settings)
    assert journal(settings, manifest)["state"] == expected
    scan(settings)
    assert uploads.call_count == (2 if expected == "retry" else 1)
    assert Path(str(manifest) + ".failed").exists() == (expected == "marked")


def test_replaced_yaml_cannot_acknowledge_an_earlier_job(settings, monkeypatch):
    manifest = settings.directory / "case-coyote4.yaml"
    manifest.write_text("name: first")
    uploads = Mock(return_value={"status": "accepted", "task_id": "first"})
    polls = Mock(return_value={"state": "STARTED"})
    monkeypatch.setattr(submit, "upload", uploads)
    monkeypatch.setattr(submit, "fetch_job_status", polls)
    scan(settings)
    manifest.write_text("name: second")
    scan(settings)
    assert manifest.exists()
    assert journal(settings, manifest)["acknowledgement"]["task_id"] == "first"
    polls.assert_called_once()
    uploads.assert_called_once()


@pytest.mark.parametrize("path", ["../private.json", "link/private.json", "linked.json"])
def test_inputs_cannot_escape_allowed_mounts(settings, tmp_path, monkeypatch, path):
    private = tmp_path / "private.json"
    private.write_bytes(b"synthetic credential")
    (settings.directory / "link").symlink_to(tmp_path, target_is_directory=True)
    (settings.directory / "linked.json").symlink_to(private)
    manifest = settings.directory / "case-coyote4.yaml"
    manifest.write_text(f"name: example\nbiomarkers: {path}\n")
    uploads = Mock()
    monkeypatch.setattr(submit, "upload", uploads)
    scan(settings)
    uploads.assert_not_called()
    assert not Path(str(manifest) + ".done").exists()
    assert not list((settings.state_dir / "spool").iterdir())


def test_start_rejects_token_in_input_root(settings, capsys):
    token = settings.directory / "token"
    token.write_text("synthetic")
    with pytest.raises(SystemExit) as exc:
        watch.main(
            [
                "--directory",
                str(settings.directory),
                "--state-dir",
                str(settings.state_dir),
                "--base-url",
                settings.base_url,
                "--token-file",
                str(token),
            ]
        )
    assert exc.value.code == 2
    assert "Keep credentials outside" in capsys.readouterr().err
