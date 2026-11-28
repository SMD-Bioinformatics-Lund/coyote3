# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Collection-level ingest helpers and contract validation flows."""

from __future__ import annotations

from typing import Any

from coyote.application.common.protected_records import reject_system_managed_change
from coyote.application.common.record_attribution import attribute_record
from coyote.contracts.schemas.registry import normalize_collection_document, supported_collections


def list_supported_collections() -> list[str]:
    """List collection names that can be validated and inserted by ingest APIs."""
    return supported_collections()


def upsert_collection_document(
    service: Any,
    *,
    collection: str,
    match: dict[str, Any],
    document: dict[str, Any],
    upsert: bool = False,
    ingested_by: str | None = None,
    session: Any = None,
) -> dict[str, Any]:
    """Validate and replace a document, preserving existing sample entry attribution.

    Args:
        service: Ingest service providing collection access.
        collection: Logical destination collection.
        match: Nonempty selector identifying the document to replace.
        document: Replacement content; client-supplied sample attribution is ignored.
        upsert: Whether an absent document may be inserted; defaults to False.
        ingested_by: Trusted actor for a newly inserted sample, or None if unknown.
        session: Optional transaction session belonging to the destination client.

    Returns:
        Status and replacement counts, including the new ID for an upsert.

    Raises:
        ValueError: The selector is empty or document validation fails.
        AppError: An existing system-managed identity record cannot be replaced.
    """
    if not isinstance(match, dict) or not match:
        raise ValueError("match must be a non-empty object")
    # Vault upserts only insert. Actor metadata belongs to the new evidence.
    existing = (
        service.collection_gateway.find_document(collection, match, session=session)
        if collection != "anno_vep"
        else None
    )
    if isinstance(existing, dict):
        reject_system_managed_change(existing, resource=collection)
    document = attribute_record(
        document, actor=ingested_by, previous=existing, collection=collection
    )
    if collection == "samples":
        document = {**document, "ingested_by": ingested_by, "ingest_source": "collection_import"}
        if existing is not None:
            for field in ("ingested_by", "ingest_source"):
                document[field] = existing.get(field)
    normalized_doc = normalize_collection_document(collection, document)
    result = service.collection_gateway.replace_document(
        collection,
        match,
        dict(normalized_doc),
        upsert=bool(upsert),
        session=session,
    )
    return {"status": "ok", "collection": collection, **result.model_dump()}


def attribute_sample_import(
    collection: str, document: dict[str, Any], actor: str | None
) -> dict[str, Any]:
    """Assign trusted record actors and initial sample attribution for collection imports.

    Args:
        collection: Logical collection being imported.
        document: Client-supplied document, which is never mutated.
        actor: Authenticated submitter or None when no identity was recorded.

    Returns:
        A copy with server-owned actors; samples also receive initial ingest attribution.
    """
    document = attribute_record(document, actor=actor, collection=collection)
    if collection != "samples":
        return document
    return {**document, "ingested_by": actor, "ingest_source": "collection_import"}
