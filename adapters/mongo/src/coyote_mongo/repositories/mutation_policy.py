# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Audit policy for physical MongoDB resources. Unknown writes retain a receipt."""

from typing import Any

from coyote_mongo.config.operational_collections import OPERATIONAL_COLLECTIONS as C

TRANSPORT = {C.audit_outbox, C.audit_chain_heads, C.audit_events, C.operational_audit_events}
CREDENTIALS = {C.api_sessions, C.service_tokens}
SECURITY = CREDENTIALS | {"users", "roles", "permissions", C.edit_leases}
OPERATIONAL = {
    "notifications",
    "ingest_jobs",
    "deployment_data",
    "demo_configuration",
    C.notification_activity_progress,
    C.report_artifact_erasure,
    C.app_controls,
}
FINDINGS = {"variants", "cnvs", "translocations", "fusions", "reported_variants"}


def mutation_class(resource: str, operation: str) -> str:
    """Only cursor initialization and advancement are internal bookkeeping."""
    if resource == C.notification_activity_progress and operation in {
        "insert_one",
        "update_one",
        "replace_one",
    }:
        return "internal_telemetry"
    if operation.startswith("maintenance."):
        return "operational"
    if resource in SECURITY:
        return "security"
    if resource in OPERATIONAL:
        return "operational"
    return "clinical_traceability"


def domain_action(resource: str, changes: list[dict[str, Any]]) -> str | None:
    """Identify business decisions only when the committed changes establish them."""
    if len(changes) != 1:
        return None
    document = changes[0]
    fields = {difference["field"] for difference in document["changes"]}
    if resource == "annotation" and "class" in fields:
        return "variant.classification." + (
            "removed" if document["operation"] == "delete" else "updated"
        )
    if resource in {"annotation", "finding_comments"} and "text" in fields:
        return "finding.interpretation." + (
            "removed" if document["operation"] == "delete" else "updated"
        )
    if resource == "blacklist":
        return {
            "insert": "variant.blacklist.added",
            "update": "variant.blacklist.updated",
            "delete": "variant.blacklist.removed",
        }[document["operation"]]
    if resource in {"users", "roles"} and fields.intersection(
        {"roles", "permissions", "assay_access", "asp_groups", "asp_ids", "environments"}
    ):
        return "user.access.updated" if resource == "users" else "role.permissions.updated"
    return None
