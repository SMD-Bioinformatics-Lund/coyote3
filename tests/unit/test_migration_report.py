"""Migration CLI reporting preserves output files and failure exit statuses."""

import json
from datetime import datetime, timezone

import pytest
from pymongo.errors import OperationFailure

from scripts.database.migration_report import run_migration_command


@pytest.mark.parametrize("save_report", [False, True])
def test_migration_report_matches_stdout_with_optional_file(tmp_path, capsys, save_report):
    """Successful commands serialize dates consistently and terminate files with a newline."""
    path = tmp_path / "results" / "migration.json" if save_report else None
    report = {"mode": "dry-run", "checked_on": datetime(2026, 1, 1, tzinfo=timezone.utc)}
    assert (
        run_migration_command(lambda: report, report_path=path, label="Migration", apply=False) == 0
    )
    output = capsys.readouterr()
    assert json.loads(output.out) == {"mode": "dry-run", "checked_on": "2026-01-01 00:00:00+00:00"}
    assert output.err == ""
    if path is not None:
        assert path.read_text() == output.out
        assert path.read_text().endswith("\n")


@pytest.mark.parametrize("error_type", [RuntimeError, ValueError])
def test_failed_operation_does_not_replace_a_previous_report(tmp_path, capsys, error_type):
    """A rejected operation reports its error without overwriting successful evidence."""
    path = tmp_path / "report.json"
    path.write_text('{"previous": true}\n')

    def fail():
        raise error_type("source and target overlap")

    assert run_migration_command(fail, report_path=path, label="Migration", apply=False) == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "dry-run" in output.err and "source and target overlap" in output.err
    assert path.read_text() == '{"previous": true}\n'


def test_database_failure_during_apply_protects_driver_details(capsys):
    def fail():
        raise OperationFailure("private document in driver exception")

    assert (
        run_migration_command(fail, report_path=None, label="Identity migration", apply=True) == 2
    )
    message = capsys.readouterr().err
    assert "Identity migration" in message and "OperationFailure" in message
    assert "dry-run" in message and "private document" not in message


def test_report_write_error_preserves_successful_operation_result(tmp_path, capsys):
    result = {"mode": "apply", "verified": True}
    assert (
        run_migration_command(lambda: result, report_path=tmp_path, label="Migration", apply=True)
        == 2
    )
    output = capsys.readouterr()
    assert json.loads(output.out) == result
    assert "completed" in output.err and "standard output" in output.err
