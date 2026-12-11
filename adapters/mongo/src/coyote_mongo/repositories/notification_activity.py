# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Read committed activity for retry-safe notification delivery across database endpoints."""

import logging
from collections.abc import Callable
from contextvars import ContextVar
from datetime import datetime
from hashlib import sha256
from typing import Any

from bson import ObjectId
from pymongo.change_stream import ChangeStream
from pymongo.errors import DuplicateKeyError
from pymongo.write_concern import WriteConcern

from coyote_mongo.config.collections import load_collection_section
from coyote_mongo.config.operational_collections import (
    OPERATIONAL_COLLECTIONS,
    get_audit_events_collection_name,
)
from coyote_mongo.config.settings import AuditContext
from coyote_mongo.repositories.mutations import write_with_audit

_ACTIVITY_EVENTS = ("report.saved", "knowledgebase.oncokb_public.refresh.completed")
_CONFIGURATION_TYPES = ("asp", "aspc", "assay_group", "diagnosis", "assay_diagnosis", "genelist")


class NotificationActivityRepository:
    """Read audit events and knowledgebase releases without modifying either source."""

    @classmethod
    def from_store(cls, store: Any, *, config: dict[str, Any]) -> "NotificationActivityRepository":
        """Resolve configured source and destination collections on their owning clients.

        Args:
            store: Initialized repository store with independent database handles.
            config: Runtime settings containing collection mappings.

        Returns:
            Read-only activity source with a notification delivery lookup.
        """
        return cls(
            audit_collection=store.identity_db[get_audit_events_collection_name(config)],
            operational_collection=store.identity_db[
                OPERATIONAL_COLLECTIONS.operational_audit_events
            ],
            versions_collection=store.knowledgebase_db[
                load_collection_section("knowledgebase")["knowledgebase_versions_collection"]
            ],
            notifications=store.notification_repository.get_collection(),
            context=store.app.audit,
        )

    def __init__(
        self,
        *,
        audit_collection: Any,
        operational_collection: Any,
        versions_collection: Any,
        notifications: Any,
        context: AuditContext,
    ):
        """Bind explicitly selected source collections and the destination collection.

        Args:
            audit_collection: Identity database audit collection.
            operational_collection: New operational events, separate from retained history.
            versions_collection: Knowledgebase release registry.
            notifications: Application database notification collection.
            context: Owning deployment's transactional audit identity.
        """
        self.audit = audit_collection
        self.operational = operational_collection
        self.versions = versions_collection
        self.notifications = notifications
        self.audit_context = context
        self.progress = notifications.database[
            OPERATIONAL_COLLECTIONS.notification_activity_progress
        ].with_options(write_concern=WriteConcern("majority", j=True))
        self._pending_progress: ContextVar[tuple[dict | None, dict] | None] = ContextVar(
            "notification_pending_progress", default=None
        )

    def pending(
        self, *, since: datetime, environment: str, limit: int = 100
    ) -> list[dict[str, Any]]:
        """Find undelivered committed events, including late audit-outbox arrivals.

        Args:
            since: Oldest event within the notification retention interval.
            environment: Deployment environment; excludes other deployments' audit events.
            limit: Scan budget, split between forward and reconciliation readers for each source.
                At least six records are scanned per call.

        Returns:
            Events without a notification bearing the same stable identifier.

        Notes:
            Separate reads support independent MongoDB servers. No cross-client session
            or cross-database lookup is used. Insert-only destination writes handle races.
        """
        query = {
            "occurred_at": {"$gte": since},
            "source.environment": environment,
            "category": {"$ne": "database_mutation"},
        }
        self._pending_progress.set(None)
        previous = self.progress.find_one({"_id": environment})
        state = dict(previous or {"_id": environment})
        result = []
        budget = max(1, limit // 6)
        events = self._scan_source(self.audit, query, "occurred_at", "audit", state, budget)
        events.extend(
            self._scan_source(
                self.operational, query, "occurred_at", "operational_audit", state, budget
            )
        )
        releases = self._scan_source(
            self.versions,
            {
                "published_at": {"$gte": since},
            },
            "published_at",
            "knowledgebase",
            state,
            budget,
        )
        events = [
            event
            for event in events
            if event.get("outcome") == "success"
            and (
                event.get("event_type") in _ACTIVITY_EVENTS
                or event.get("event_type") == "api.mutation.succeeded"
                and (event.get("resource") or {}).get("type") in _CONFIGURATION_TYPES
            )
        ]
        for release in releases:
            if release.get("status") not in {"active", "retired"}:
                continue
            events.append(self.release_event(release))
        seen = set()
        if events:
            seen.update(
                row["_id"]
                for row in self.notifications.find(
                    {"_id": {"$in": [event["_id"] for event in events]}}, {"_id": 1}
                )
            )
        for event in events:
            if event["_id"] not in seen:
                result.append(event)
                seen.add(event["_id"])
        if any(state.get(key) != (previous or {}).get(key) for key in state if key != "_id"):
            self._pending_progress.set((previous, state))
        return result

    @staticmethod
    def release_event(release: dict[str, Any]) -> dict[str, Any]:
        """Use the same release identity for live updates and scheduled reconciliation."""
        identity = f"knowledgebase:{release['_id']}:{release['published_at'].isoformat()}"
        return {
            "_id": ObjectId(sha256(identity.encode()).hexdigest()[:24]),
            "event_type": "knowledgebase.release.published",
            "occurred_at": release["published_at"],
            "resource": {
                "type": "knowledgebase",
                "id": str(release["_id"]),
                "name": str(release.get("source") or release["_id"]),
            },
            "metadata": {"release": str(release.get("release") or "")},
        }

    def live_sources(
        self, environment: str
    ) -> dict[str, Callable[[], ChangeStream[dict[str, Any]]]]:
        """Return committed clinical, inbox and notification activity streams."""

        def watch(
            collection: Any, match: dict[str, Any], fields: dict[str, Any], *, updates: bool = False
        ) -> Callable[[], ChangeStream[dict[str, Any]]]:
            pipeline = [{"$match": match}, {"$project": {"_id": 1, **fields}}]
            return lambda: collection.watch(
                pipeline,
                full_document="updateLookup" if updates else None,
                # MongoDB wakes a waiting reader on a matching change. This bounds
                # empty replies and shutdown latency when a collection is quiet.
                max_await_time_ms=5000,
            )

        audit = {
            "operationType": "insert",
            "fullDocument.source.environment": environment,
            "fullDocument.outcome": "success",
            "fullDocument.category": {"$ne": "database_mutation"},
            "$or": [
                {"fullDocument.event_type": {"$in": _ACTIVITY_EVENTS}},
                {
                    "fullDocument.event_type": "api.mutation.succeeded",
                    "fullDocument.resource.type": {"$in": _CONFIGURATION_TYPES},
                },
            ],
        }
        fields = {
            key: "$fullDocument." + key
            for key in (
                "_id",
                "event_type",
                "occurred_at",
                "resource",
                "metadata",
                "actor",
            )
        }
        # Preserve the MongoDB resume token in _id; the business event lives under document.
        audit_fields = {"document": fields}
        db = self.notifications.database
        # Watch the source documents (including worker/import writes). Project out all
        # document contents. Operational inbox, jobs, locks and audit writes cannot
        # feed clinical refreshes back into this stream.
        primary = load_collection_section("primary")
        clinical = [
            primary[f"{key}_collection"]
            for key in (
                "samples",
                "sample_comments",
                "finding_comments",
                "reports",
                "reported_variants",
                "variants",
                "anno_vep",
                "cnvs",
                "fusions",
                "transloc",
                "biomarkers",
                "pgx",
                "d4_coverage",
                "d4_coverage_blacklist",
                "coverage",
                "rna_expression",
                "rna_qc",
                "rna_classification",
                "annotations",
                "blacklist",
                "clinical_rule_sets",
                "clinical_rule_revisions",
                "query_rule_sets",
                "query_rule_revisions",
                "aspc",
                "asp",
                "insilico_genelist",
                "assay_groups",
                "diagnoses",
                "diagnosis_associations",
                "configuration_profiles",
            )
        ]
        return {
            "clinical": watch(
                db,
                {
                    "$or": [{"ns.coll": {"$in": clinical}}, {"to.coll": {"$in": clinical}}],
                    "operationType": {
                        "$in": ["insert", "update", "replace", "delete", "drop", "rename"]
                    },
                },
                {"lsid": 1, "txnNumber": 1},
            ),
            "inbox": watch(
                self.notifications,
                {
                    "$or": [
                        {"operationType": {"$in": ["insert", "replace"]}},
                        {
                            "operationType": "update",
                            "updateDescription.updatedFields.withdrawn_on": {"$exists": True},
                        },
                    ],
                },
                {"audience": "$fullDocument.audience", "recipients": "$fullDocument.recipients"},
                updates=True,
            ),
            "audit": watch(self.audit, audit, audit_fields),
            "operational": watch(self.operational, audit, audit_fields),
            "report": watch(
                db[OPERATIONAL_COLLECTIONS.audit_outbox],
                {
                    "operationType": "insert",
                    "fullDocument.route": self.audit_context.route,
                    "fullDocument.event.source.environment": environment,
                    "fullDocument.event.event_type": "report.saved",
                    "fullDocument.event.outcome": "success",
                },
                {"document": {key: "$fullDocument.event." + key for key in fields}},
            ),
            "release": watch(
                self.versions,
                {
                    "operationType": {"$in": ["insert", "update", "replace"]},
                    "fullDocument.status": {"$in": ["active", "retired"]},
                    "fullDocument.published_at": {"$type": "date"},
                },
                {
                    "document": {
                        key: "$fullDocument." + key
                        for key in (
                            "_id",
                            "published_at",
                            "release",
                            "source",
                        )
                    }
                },
                updates=True,
            ),
        }

    def _scan_source(
        self,
        collection: Any,
        query: dict[str, Any],
        timestamp: str,
        name: str,
        state: dict[str, Any],
        budget: int,
    ) -> list[dict[str, Any]]:
        """Read bounded forward and cyclic reconciliation pages using stable compound cursors.

        Reconciliation catches delayed outbox events older than the forward watermark.
        It advances a page each poll and restarts at the retention boundary after EOF.
        Source documents remain immutable; cursors are acknowledged only after delivery.

        Args:
            collection: Source collection on its owning MongoDB client.
            query: Deployment/retention predicate applied before cursor positions.
            timestamp: Stored BSON datetime field used for primary ordering.
            name: Source key separating its two cursor lanes in progress state.
            state: Pending environment-scoped cursor document, updated only in memory here.
            budget: Maximum records per lane; both lanes may read the same records.

        Returns:
            At most twice the budget in source rows, in lane/page order.
        """
        rows = []
        batch = []
        forward = state.get(f"{name}_forward")
        fields = (
            ("published_at", "release", "source", "status")
            if name == "knowledgebase"
            else (
                "occurred_at",
                "event_type",
                "outcome",
                "resource.type",
                "resource.id",
                "resource.name",
                "metadata.sample_oid",
                "metadata.report_num",
                "metadata.action",
                "metadata.release",
                "actor.username",
            )
        )
        for lane in ("forward", "reconcile"):
            key = f"{name}_{lane}"
            position = state.get(key)
            selector = query
            if position:
                selector = {
                    "$and": [
                        query,
                        {
                            "$or": [
                                {timestamp: {"$gt": position["time"]}},
                                {
                                    timestamp: position["time"],
                                    "$expr": {
                                        "$gt": ["$_id", {"$literal": position["id"]}],
                                    },
                                },
                            ]
                        },
                    ]
                }
            if lane == "forward" or position != forward:
                batch = list(
                    collection.find(selector, dict.fromkeys(fields, 1))
                    .sort([(timestamp, 1), ("_id", 1)])
                    .limit(budget)
                )
                rows.extend(batch)
            if batch:
                state[key] = {"time": batch[-1][timestamp], "id": batch[-1]["_id"]}
            if len(batch) < budget and lane == "reconcile":
                state[key] = None
        return rows

    def acknowledge(self) -> None:
        """Persist scan positions only after all returned events have been written.

        Retrying a failed write replays the page using stable notification identifiers.
        Compare-and-swap prevents a stale scan from overwriting a newer checkpoint.
        A lost race replays from the winner's position on the next poll.
        """
        pending = self._pending_progress.get()
        if pending is None:
            return
        previous, state = pending
        revision = (previous or {}).get("revision", 0)
        state["revision"] = revision + 1
        raced = False
        if previous is None:
            try:
                write_with_audit(self.progress, "insert_one", state, context=self.audit_context)
            except DuplicateKeyError as exc:
                if (exc.details or {}).get("keyPattern") != {"_id": 1}:
                    raise
                raced = True
        else:
            result = write_with_audit(
                self.progress,
                "replace_one",
                {"_id": state["_id"], "revision": previous.get("revision")},
                state,
                context=self.audit_context,
            )
            raced = result.matched_count == 0
        if raced:
            logging.getLogger(__name__).debug("Notification checkpoint advanced by another worker")
        self._pending_progress.set(None)
