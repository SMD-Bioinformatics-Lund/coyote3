"""Registered artifact paths cannot escape the mounted sample data root."""

import pytest
from coyote.domain.exceptions import AppError
from coyote_api.infra.artifact_paths import resolve_sample_file_path


def test_artifact_root_rejects_external_paths_and_symlinks(tmp_path, monkeypatch):
    """Existing files outside the data mount remain inaccessible through symlinks."""
    root = tmp_path / "data"
    root.mkdir()
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"synthetic")
    inside = root / "inside.png"
    inside.write_bytes(b"synthetic")
    link = root / "link.png"
    link.symlink_to(outside)
    monkeypatch.setattr("coyote_api.infra.artifact_paths.DATA_CONTAINER_ROOT", root)
    assert resolve_sample_file_path(str(inside)) == inside
    for candidate in (outside, link, root / "missing.png"):
        with pytest.raises(AppError):
            resolve_sample_file_path(str(candidate))


@pytest.mark.parametrize("kind", ["broken", "loop", "traversal", "permission"])
def test_path_errors_are_private_and_diagnosable(tmp_path, monkeypatch, caplog, kind):
    import errno
    from pathlib import Path

    monkeypatch.setattr("coyote_api.infra.artifact_paths.DATA_CONTAINER_ROOT", tmp_path)
    path = tmp_path / "plot.png"
    reason = {
        "broken": "missing_file",
        "loop": "path_resolution_failed",
        "traversal": "invalid_registered_path",
        "permission": "permission_denied",
    }[kind]
    if kind == "broken":
        path.symlink_to(tmp_path / "missing")
    elif kind == "loop":
        path.symlink_to(path)
    elif kind == "traversal":
        path = tmp_path / "subdir" / ".." / "plot.png"
    else:

        def denied(*args, **kwargs):
            raise PermissionError(errno.EACCES, "denied")

        monkeypatch.setattr(Path, "resolve", denied)
    with pytest.raises(AppError) as error:
        resolve_sample_file_path(str(path))
    assert error.value.status_code == 404 and str(path) not in str(error.value)
    assert caplog.records[-1].artifact_reason == reason
