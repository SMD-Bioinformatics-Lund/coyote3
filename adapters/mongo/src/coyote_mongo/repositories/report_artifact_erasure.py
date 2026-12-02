# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Durable removal of generated report files after committed sample deletion."""

import logging
import os
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from coyote.domain.exceptions import AppError

from coyote_mongo.config.operational_collections import OPERATIONAL_COLLECTIONS
from coyote_mongo.config.settings import AuditContext
from coyote_mongo.repositories.audit_outbox import enqueue_audit
from coyote_mongo.repositories.mutations import write_with_audit
from coyote_mongo.transactions import run_transaction

logger = logging.getLogger(__name__)


def enqueue_report_erasure(
    reports: Any,
    selector: dict[str, Any],
    *,
    context: AuditContext,
    root: str | Path,
    sample_id: str,
    session: Any,
    migrated_sample: bool = False,
) -> tuple[int, int]:
    """Capture owned HTML/PDF paths in the same transaction as sample deletion.

    Args:
        reports: Primary report collection containing the soon-to-be-deleted records.
        selector: Exact sample ownership predicate.
        root: Configured generated-report directory.
        sample_id: Deleted sample's internal identifier for audit correlation.
        session: Owning sample deletion transaction.
        context: Deployment identity owning the erasure queue and audit receipts.
        migrated_sample: The sample was imported from v2 or v3 by HOP. A v4
            report saved later on this sample still owns its generated files.

    Returns:
        Counts of distinct generated paths queued and historical file references retained.

    Raises:
        AppError: A path escapes the report root, has an unexpected suffix, or is shared.
    """
    fields = {"filepath": 1, "pdf_filepath": 1, "artifacts": 1, "sample_version": 1}
    paths: set[str] = set()
    historical: set[str] = set()
    for report in reports.find(selector, fields, session=session):
        final = {report[k] for k in ("filepath", "pdf_filepath") if report.get(k)}
        artifacts = report.get("artifacts") or []
        # HOP copied the report metadata only. Every v4 report save records the
        # sample revision, including when a new report is saved on a migrated sample.
        if migrated_sample and report.get("sample_version") is None and not artifacts:
            historical.update(final)
            continue
        paths.update(final)
        paths.update(
            artifact[key]
            for artifact in artifacts
            for key in ("path", "staging_path")
            if artifact.get(key)
        )
    if not paths:
        return 0, len(historical)
    if paths & historical:
        raise AppError(
            409,
            "A generated report file is also referenced by a historical report.",
            hint="Ask an administrator to verify which report owns the file.",
        )
    base = Path(root).resolve()
    queue = reports.database[OPERATIONAL_COLLECTIONS.report_artifact_erasure]
    if not base.is_dir():
        raise AppError(
            409,
            "Report storage must be available before sample deletion.",
            hint="Ask an administrator to check the report storage mount.",
        )
    for path in sorted(paths):
        absolute = Path(path)
        if (
            not absolute.is_absolute()
            or ".." in absolute.parts
            or not absolute.is_relative_to(base)
            or not _report_artifact_path(absolute)
            or not absolute.resolve().is_relative_to(base)
        ):
            raise AppError(
                409,
                "Report artifact requires reconciliation before sample deletion.",
                hint="Ask an administrator to check the saved file path against the configured report directory.",
            )
        if reports.find_one(
            {
                "$and": [
                    {"$nor": [selector]},
                    _references_path(path),
                ]
            },
            {"_id": 1},
            session=session,
        ):
            raise AppError(
                409,
                "Report artifact is referenced by another sample.",
                hint="Ask an administrator to review the shared file reference.",
            )
        # The owning deletion records these jobs in its sample.deleted receipt.
        queue.insert_one(
            {
                "sample_id": sample_id,
                "route": context.route,
                "root": str(base),
                "root_device": base.stat().st_dev,
                "root_inode": base.stat().st_ino,
                "path": str(absolute.relative_to(base)),
                "source_path": path,
                "created_at": datetime.now(timezone.utc),
            },
            session=session,
        )
    return len(paths), len(historical)


def _references_path(path: str) -> dict:
    """Match saved and staged file references during deletion and worker retries."""
    return {
        "$or": [
            {field: path}
            for field in ("filepath", "pdf_filepath", "artifacts.path", "artifacts.staging_path")
        ]
    }


def _report_artifact_path(path: Path) -> bool:
    """Recognize final and staged report filenames eligible for owned-file erasure."""
    return path.name.lower().endswith((".html", ".pdf", ".html.pending", ".pdf.pending"))


def _unlink_report(root: Path, relative: str) -> None:
    """Unlink one directory entry without traversing symlinked parent directories.

    Missing files are already erased. Directory descriptors prevent path replacement
    from redirecting traversal outside the configured root. Only the final entry is
    unlinked; a final symlink's target is never followed.
    """
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or not _report_artifact_path(path):
        raise ValueError("Invalid queued report path")
    try:
        with ExitStack() as stack:
            directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            stack.callback(os.close, directory)
            for component in path.parts[:-1]:
                directory = os.open(
                    component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory
                )
                stack.callback(os.close, directory)
            os.unlink(path.name, dir_fd=directory)
    except FileNotFoundError:
        return


def erase_pending_reports(
    reports: Any, *, context: AuditContext, root: str | Path, limit: int = 100
) -> dict[str, int]:
    """Retry committed erasures, retaining failed jobs and recording successful completion.

    Args:
        reports: Primary report collection used to check remaining references.
        root: Current configured report directory; must match the queued root.
        limit: Maximum pending file jobs attempted per invocation.
        context: Deployment identity restricting queue selection and audit ownership.

    Returns:
        Completed and pending-on-error counts for attempted jobs. Paths are not logged.
    """
    base = Path(root).resolve()
    queue = reports.database[OPERATIONAL_COLLECTIONS.report_artifact_erasure]
    completed = failed = 0
    for job in queue.find({"route": context.route}).sort("last_attempt", 1).limit(limit):
        reason = "io_error"
        try:
            if not base.is_dir():
                reason = "storage_unavailable"
                raise OSError("Configured report directory is unavailable")
            if job["root"] != str(base):
                reason = "root_changed"
                raise ValueError("Configured report root changed")
            if (job["root_device"], job["root_inode"]) != (base.stat().st_dev, base.stat().st_ino):
                reason = "storage_identity_changed"
                raise ValueError("Report storage identity changed")
            if reports.find_one(
                _references_path(job["source_path"]),
                {"_id": 1},
            ):
                reason = "still_referenced"
                raise ValueError("Report path is still referenced")
            _unlink_report(base, job["path"])

            def finish(session: Any) -> None:
                """Acknowledge the file job and its audit receipt atomically."""
                if queue.find_one_and_delete({"_id": job["_id"]}, session=session):
                    enqueue_audit(
                        reports.database,
                        session,
                        context=context,
                        event_type="sample.report_artifact_erased",
                        resource_type="sample",
                        resource_id=job["sample_id"],
                        metadata={"artifact_count": 1},
                    )

            run_transaction(reports.database.client, finish)
            completed += 1
        except (OSError, ValueError) as exc:
            if isinstance(exc, PermissionError):
                reason = "permission_denied"
            elif isinstance(exc, ValueError) and reason == "io_error":
                reason = "invalid_path"
            write_with_audit(
                queue,
                "update_one",
                {"_id": job["_id"]},
                {
                    "$set": {
                        "last_attempt": datetime.now(timezone.utc),
                        "status": "retry_required",
                        "last_error": reason,
                    },
                    "$inc": {"attempts": 1},
                },
                context=context,
            )
            logger.warning("Report artifact erasure deferred: reason=%s job=%s", reason, job["_id"])
            failed += 1
    return {
        "completed": completed,
        "retry_required": failed,
        **report_erasure_backlog(reports.database, context=context),
    }


def report_erasure_backlog(database: Any, *, context: AuditContext) -> dict[str, int]:
    """Measure this deployment's pending erasures without exposing artifact paths.

    Args:
        database: Application database that owns the committed erasure queue.
        context: Deployment identity whose pending jobs are counted.

    Returns:
        Pending job count, jobs requiring retry and oldest job age in seconds.
        An empty queue has zero age. Reads never bypass mount or ownership checks.
    """
    queue = database[OPERATIONAL_COLLECTIONS.report_artifact_erasure]
    selector = {"route": context.route}
    oldest = queue.find_one(selector, {"created_at": 1}, sort=[("created_at", 1)])
    age = 0
    if oldest and isinstance(oldest.get("created_at"), datetime):
        created = oldest["created_at"]
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        age = max(0, int((datetime.now(timezone.utc) - created).total_seconds()))
    return {
        "pending": queue.count_documents(selector),
        "oldest_age_seconds": age,
        "failed_pending": queue.count_documents({**selector, "status": "retry_required"}),
    }
