# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Audit persistence, durable fallback and replay on the owning MongoDB client."""

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bson import ObjectId
from pymongo.errors import PyMongoError

from coyote_mongo.audit_checkpoints import archive_checkpoint
from coyote_mongo.audit_spool import AuditSpool
from coyote_mongo.config.operational_collections import OPERATIONAL_COLLECTIONS
from coyote_mongo.repositories.audit_integrity import append_event, verify_chain
from coyote_mongo.repositories.audit_outbox import AuditOutboxRepository
from coyote_mongo.transactions import run_transaction


def expire_operational_events(identity_db: Any, cutoff: datetime) -> int:
    """Apply the configured exclusive occurrence cutoff to the dedicated expiring store.

    The collection and retention class are fixed. The maintenance service records
    the outcome once. Routing each expired event through the mutation outbox
    would generate new audit work from retention itself.
    """
    collection = identity_db[OPERATIONAL_COLLECTIONS.operational_audit_events]
    result = run_transaction(
        identity_db.client,
        lambda session: collection.delete_many(
            {"retention_class": "operational", "occurred_at": {"$lt": cutoff}},
            session=session,
        ),
    )
    return int(result.deleted_count)


class AuditRepository:
    """Keep database writes and recovery transports outside audit event construction."""

    def __init__(
        self,
        collection: Any,
        *,
        operational_collection: Any,
        spool_directory: Path | None = None,
        outboxes: tuple[AuditOutboxRepository, ...] = (),
        outbox_route: str | None = None,
    ) -> None:
        """Bind the destination, business outboxes and optional persistent retry volume.

        Args:
            collection: Audit destination with acknowledged write concern.
            operational_collection: Separate expiring operational event collection.
            spool_directory: Persistent fallback directory; None disables disk fallback.
            outboxes: Business database queues belonging to this deployment.
            outbox_route: Credential-independent destination namespace.
        """
        self.collection = collection
        self.operational_collection = operational_collection
        self.spool = AuditSpool(spool_directory) if spool_directory is not None else None
        self.outboxes = outboxes
        self.outbox_route = outbox_route
        self.logger = logging.getLogger("coyote4.audit")

    def persist(self, document: dict[str, Any]) -> str | None:
        """Store a sanitized event, retaining failed inserts on the configured retry volume.

        Args:
            document: Redacted event with an explicit retention class. A stable ID
                is allocated once here when the application has not supplied one.

        Returns:
            Stable event ID when accepted by MongoDB or disk; None when MongoDB fails
            and no spool is configured.

        Raises:
            OSError: MongoDB and the configured retry volume are both unavailable.
        """
        document = dict(document)
        document.setdefault("_id", ObjectId())
        try:
            target = (
                self.collection
                if document["retention_class"] == "traceability"
                else self.operational_collection
            )
            return str(append_event(target, document))
        except PyMongoError:
            if self.spool is None:
                self.logger.critical("Failed to persist audit event", exc_info=True)
                return None
            try:
                self.spool.persist(document)
            except OSError:
                self.logger.critical("Audit database and retry volume unavailable", exc_info=True)
                raise
            self.logger.critical(
                "Audit event queued for retry",
                extra={
                    "audit_event_id": str(document["_id"]),
                    "event_type": document["event_type"],
                },
            )
            return str(document["_id"])

    def replay_pending(self, *, environment: str) -> int:
        """Deliver bounded outbox and disk batches; retain failed database deliveries.

        Args:
            environment: Deployment source label attached to outbox events.

        Returns:
            Number of accepted events across all configured retry sources.
        """
        delivered = 0
        for outbox in self.outboxes:
            try:
                delivered += outbox.deliver(
                    self.collection,
                    environment=environment,
                    route=self.outbox_route,
                    limit=500,
                    work_seconds=5,
                )
            except PyMongoError:
                self.logger.error("Audit outbox delivery failed; events retained", exc_info=True)
        if self.spool is not None:
            delivered += self.spool.replay(
                self.collection, operational_collection=self.operational_collection
            )
        return delivered

    def recent_events(self, *, limit: int, ingestion_only: bool = False) -> dict[str, Any]:
        """Return newest matching events and their total across both audit stores.

        Args:
            limit: Positive event limit already bounded by the application service.
            ingestion_only: Restrict the database query to ingestion event identifiers.

        Returns:
            Events ordered newest first and the total matching stored event count.
        """
        events = []
        total = 0
        query = {"event_type": {"$regex": "^ingest\\."}} if ingestion_only else {}
        for collection in (self.collection, self.operational_collection):
            events.extend(
                collection.find(query).sort([("occurred_at", -1), ("_id", -1)]).limit(limit)
            )
            total += collection.count_documents(query)
        events.sort(key=_event_order, reverse=True)
        return {"events": events[:limit], "total": total}

    def export_checkpoint(self, directory: Path) -> dict[str, Any]:
        """Verify the retained chain and durably export a checkpoint to archival storage.

        Args:
            directory: Existing dedicated storage whose retention is enforced externally.

        Returns:
            Archive filename and number of verified chains, without event payloads.

        Raises:
            ValueError: Chain verification fails or the configured destination is invalid.
            OSError: The archive cannot durably accept the new checkpoint.
            PyMongoError: A consistent verification snapshot cannot be read.
        """
        checkpoint = verify_chain(self.collection)
        path = archive_checkpoint(checkpoint, directory)
        return {"status": "exported", "file": path.name, "chains": len(checkpoint["chains"])}


def _event_order(event: dict[str, Any]) -> tuple[datetime, str]:
    """Sort legacy and new events consistently despite MongoDB timezone decoding settings.

    Args:
        event: Stored event with an optional UTC occurrence timestamp.

    Returns:
        UTC timestamp and stable identity for deterministic ordering of timestamp ties.
    """
    occurred = event.get("occurred_at") or datetime.min.replace(tzinfo=timezone.utc)
    if occurred.tzinfo is None:
        occurred = occurred.replace(tzinfo=timezone.utc)
    return occurred, str(event.get("_id", ""))
