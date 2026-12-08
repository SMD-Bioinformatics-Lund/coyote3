# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Shared JSON reporting and exit status for reviewed database migration commands."""

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from coyote.application.errors import diagnostic_line
from pymongo.errors import PyMongoError


def run_migration_command(
    operation: Callable[[], dict[str, Any]], *, report_path: Path | None, label: str, apply: bool
) -> int:
    """Execute a migration operation and print or save its result.

    Args:
        operation: Guarded migration or dry-run operation selected by the caller.
        report_path: Optional path for the JSON report; parent directories are created.
        label: Static name of the migration, suitable for operator output.
        apply: Whether the command was authorized to change the database.

    Returns:
        Zero after successful reporting, or two for an operation or report-file error.

    Raises:
        TypeError: Its result cannot be serialized as JSON.
    """
    try:
        report = operation()
    except (RuntimeError, ValueError, PyMongoError, OSError) as exc:
        if isinstance(exc, PyMongoError):
            reason = f"Database request failed ({type(exc).__name__}). Check database connectivity, access and logs."
        elif isinstance(exc, OSError):
            reason = (
                "Could not access a required file. Check the configuration file and permissions."
            )
        else:
            reason = diagnostic_line(str(exc)) or "Check migration settings."
        mode = "apply" if apply else "dry-run"
        recovery = " Verify the target with a dry-run before repeating --apply." if apply else ""
        print(f"ERROR: {label} ({mode}): {reason}{recovery}", file=sys.stderr)
        return 2
    rendered = json.dumps(report, indent=2, default=str)
    print(rendered)
    if report_path:
        try:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(f"{rendered}\n", encoding="utf-8")
        except OSError:
            print(
                f"ERROR: {label} completed, but its report file could not be saved. "
                "The JSON result is on standard output. Check the report directory and free space.",
                file=sys.stderr,
            )
            return 2
    return 0
