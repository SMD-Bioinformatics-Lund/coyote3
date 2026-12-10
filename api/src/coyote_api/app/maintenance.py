# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Composition of maintenance worker capabilities and committed report artifact recovery."""

from typing import TYPE_CHECKING, Any

from coyote.application.operations import ApplicationRuntime
from coyote.application.operations.runtime import AccessEvent

if TYPE_CHECKING:
    from coyote.application.operations.maintenance import MaintenanceExecution


def maintenance_executor(logger: Any) -> "MaintenanceExecution":
    """Compose restricted background workflows without granting interactive administration.

    Args:
        logger: Host operational logger used for execution decisions and scope refresh failures.

    Returns:
        Fixed maintenance capability; task scheduling, gating and process locks remain host-owned.
    """
    from coyote.application.operations.maintenance import MaintenanceExecution, MaintenanceServices

    from coyote_api.app.deps.services import (
        get_activity_notification_service,
        get_app_controls_service,
        get_audit_service,
        get_dashboard_service,
        get_notification_service,
        get_public_oncokb_refresh_service,
    )
    from coyote_api.infra.security.maintenance_policy import (
        MaintenanceWorkerIdentity,
        MaintenanceWorkerPolicy,
    )
    from coyote_api.security.access import api_user_from_user_doc

    def audit(event: AccessEvent) -> None:
        """Record worker access without making audit recovery depend on an unavailable queue."""
        logger.info(
            "application_worker_access operation=%s allowed=%s worker=celery-maintenance correlation_id=%s",
            event.operation,
            event.allowed,
            event.correlation_id,
        )

    def replay() -> int:
        """Replay pending audit delivery when the existing delivery service is available."""
        service = get_audit_service()
        return int(service.replay_pending()) if service is not None else 0

    def checkpoint() -> dict[str, Any]:
        """Export verified audit hashes when a dedicated archive mount is configured."""
        from pathlib import Path

        from coyote_api.app.runtime_state import app

        directory = str(app.config.get("AUDIT_CHECKPOINT_DIRECTORY") or "").strip()
        if not directory:
            return {"status": "not_configured"}
        service = get_audit_service()
        if service is None:
            raise RuntimeError("Audit repository is unavailable for checkpoint export")
        return dict(service.repository.export_checkpoint(Path(directory)))

    def dashboard_users(username: str | None) -> list[dict[str, Any]]:
        """Load the requesting account, or all accounts for an explicit full refresh."""
        repository = get_dashboard_service().user_repository
        if username is None:
            return list(repository.get_all_users())
        return list(repository.dashboard_accounts(username))

    runtime = ApplicationRuntime(
        authenticate=MaintenanceWorkerIdentity,
        policy_factory=lambda actor: MaintenanceWorkerPolicy(),
        sample_loader=lambda identity: None,
        assay_loader=lambda identity: None,
        audit_access=audit,
        allowed_operations=frozenset(
            {
                "maintenance.erase_reports",
                "maintenance.finalize_reports",
                "maintenance.replay_audit",
                "maintenance.export_audit_checkpoint",
                "maintenance.deliver_emails",
                "maintenance.retention",
                "maintenance.refresh_public_oncokb",
                "maintenance.refresh_dashboard",
            }
        ),
    )
    services = MaintenanceServices(
        erase_reports=erase_committed_report_files,
        finalize_reports=finalize_committed_report_files,
        replay_audit=replay,
        checkpoint=checkpoint,
        deliver_activity=lambda: get_activity_notification_service().deliver(),
        deliver_emails=lambda: dict(get_notification_service().deliver_emails(limit=10)),
        retention=lambda: dict(get_app_controls_service().run_maintenance()),
        oncokb=lambda: dict(get_public_oncokb_refresh_service().refresh()),
        dashboard=get_dashboard_service,
        users=dashboard_users,
        identity=api_user_from_user_doc,
        logger=logger,
    )
    return MaintenanceExecution(runtime, services)


def erase_committed_report_files() -> dict[str, int]:
    """Erase only files queued by committed sample deletions through the storage adapter."""
    from coyote_mongo.repositories.report_artifact_erasure import erase_pending_reports

    from coyote_api.app.container import store
    from coyote_api.config.paths import REPORTS_BASE_PATH

    repository = store.report_repository
    return dict(
        erase_pending_reports(
            repository.get_collection(),
            context=repository.app.audit,
            root=repository.app.config.get("REPORTS_BASE_PATH", REPORTS_BASE_PATH),
        )
    )


def finalize_committed_report_files() -> dict[str, int]:
    """Resume checksum-verified publication for committed report artifacts."""
    from coyote.application.reporting.artifact_finalization import finalize_pending_reports

    from coyote_api.app.container import store
    from coyote_api.config.paths import REPORTS_BASE_PATH

    repository = store.report_repository
    return dict(
        finalize_pending_reports(
            repository, root=repository.app.config.get("REPORTS_BASE_PATH", REPORTS_BASE_PATH)
        )
    )
