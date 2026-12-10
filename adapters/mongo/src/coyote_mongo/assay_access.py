# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Compile exact clinical grants into MongoDB predicates before pagination/aggregation."""

from collections.abc import Iterator
from contextlib import closing, nullcontext
from typing import Literal

from coyote_mongo.connections import supports_snapshot_reads


def restrict_assay_access(query: dict, grants: list[dict] | None) -> dict:
    """Intersect a query with paired grants; an empty grant list matches no records.

    Args:
        query: Existing repository criteria, which are never broadened or mutated.
        grants: Exact assay/environment rows; None denotes an explicitly unscoped operation.

    Returns:
        Original criteria intersected with the union of authorized pairs.
    """
    if grants is None:
        return query
    clauses = [
        {"asp_id": row["asp_id"], "environment": {"$in": list(row["environments"])}}
        for row in grants
        if row.get("asp_id") and row.get("environments")
    ]
    scope = {"$or": clauses} if clauses else {"_id": {"$in": []}}
    return {"$and": [query, scope]} if query else scope


def finding_scope_queries(
    adapter,
    grants: list[dict] | None,
    field: Literal["SAMPLE_ID", "sample_name"] = "SAMPLE_ID",
    *,
    session=None,
) -> Iterator[dict]:
    """Yield disjoint, bounded predicates for exact scoped dashboard counts.

    Group the stored join identities on the server. This deduplicates historical
    sample names and serialized IDs without building one distinct result document.
    Unknown or missing sample names cannot establish access to a report snapshot.
    """
    if grants is None:
        yield {}
        return
    if not grants:
        return
    identity = {"$toString": "$_id"} if field == "SAMPLE_ID" else "$name"
    criteria = {} if field == "SAMPLE_ID" else {"name": {"$type": "string", "$ne": ""}}
    pipeline = [
        {"$match": restrict_assay_access(criteria, grants)},
        {"$group": {"_id": identity}},
    ]
    identities: list[str] = []
    size = 0
    with closing(
        adapter.samples_collection.aggregate(pipeline, allowDiskUse=True, session=session)
    ) as cursor:
        for row in cursor:
            value = row["_id"]
            # A MongoDB query type test can match elements in a malformed legacy array.
            # Only a scalar persisted identity establishes a sample-to-finding join.
            if not isinstance(value, str) or not value:
                continue
            # BSON string bytes plus a conservative allowance for the array key.
            cost = len(value.encode("utf-8")) + 16
            if identities and (len(identities) == 500 or size + cost > 512 * 1024):
                yield {field: {"$in": identities}}
                identities = []
                size = 0
            identities.append(value)
            size += cost
    if identities:
        yield {field: {"$in": identities}}


def scoped_finding_rows(adapter, collection, grants, stages, field="SAMPLE_ID"):
    """Read each disjoint aggregate at one cluster time on majority-read replicas."""
    if grants == []:
        return
    context = (
        collection.database.client.start_session(snapshot=True)
        if grants is not None and supports_snapshot_reads(collection)
        else nullcontext()
    )
    with context as session:
        for scope in finding_scope_queries(adapter, grants, field, session=session):
            pipeline = [{"$match": scope}, *stages] if scope else stages
            with closing(
                collection.aggregate(pipeline, allowDiskUse=True, session=session)
            ) as cursor:
                yield from cursor


def count_scoped_findings(adapter, collection, grants) -> int:
    """Count findings across disjoint authorized identities, including an empty scope."""
    return sum(
        row["count"]
        for row in scoped_finding_rows(adapter, collection, grants, [{"$count": "count"}])
    )
