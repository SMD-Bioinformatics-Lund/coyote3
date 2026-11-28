# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Record reference-maintenance publications in the knowledgebase release registry."""

from datetime import datetime, timezone
from typing import Any

from coyote_mongo.config.collections import load_collection_section
from coyote_mongo.config.settings import AuditContext
from coyote_mongo.repositories.mutations import write_with_audit


def record_reference_publication(
    database: Any,
    *,
    context: AuditContext,
    source: str,
    release: str,
    session: Any = None,
    bundle: dict[str, Any] | None = None,
    collection_counts: dict[str, int] | None = None,
) -> None:
    """Record a successfully installed or replaced reference release for notification delivery.

    Args:
        database: Knowledgebase database owning both reference records and versions.
        context: Owning deployment's transactional audit identity.
        source: Stable reference collection or maintenance operation name.
        release: Producer release identifier, or bundled for the packaged baseline.
        session: Owning reference-write transaction when available; never another client's session.
        bundle: Validated reference-bundle provenance, or None for an external publication.
        collection_counts: Measured document counts by collection for this publication.

    Notes:
        Replacing a release advances published_at, producing a distinct activity event.
        Call only after successful writes, and inside their transaction when one is used.
    """
    collection = database[
        load_collection_section("knowledgebase")["knowledgebase_versions_collection"]
    ]
    write_with_audit(
        collection,
        "update_one",
        {"source": source, "release": release},
        {
            "$set": {
                "status": "active",
                "published_at": datetime.now(timezone.utc),
                "updated_by": "system",
                "collections": [
                    {"name": name, "documents": count}
                    for name, count in (collection_counts or {}).items()
                ],
                **({"bundle": bundle} if bundle is not None else {}),
            },
            "$setOnInsert": {"created_by": "system"},
        },
        upsert=True,
        session=session,
        context=context,
    )
