# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Data writes whose audit receipt shares the owning MongoDB transaction."""

from collections.abc import Iterator
from inspect import signature
from itertools import batched
from typing import Any, Literal

from bson import BSON, ObjectId
from pymongo import InsertOne, ReturnDocument, UpdateMany, UpdateOne
from pymongo.client_session import ClientSession

from coyote_mongo.config.settings import AuditContext
from coyote_mongo.repositories.audit_outbox import enqueue_audit
from coyote_mongo.repositories.mutation_changes import (
    MANIFEST_DOCUMENT_LIMIT,
    Document,
    Image,
    document_change,
    image,
)
from coyote_mongo.repositories.mutation_policy import CREDENTIALS, TRANSPORT, mutation_class
from coyote_mongo.transactions import run_transaction

WriteOperation = Literal[
    "insert_one",
    "insert_many",
    "update_one",
    "update_many",
    "replace_one",
    "delete_one",
    "delete_many",
    "find_one_and_update",
    "find_one_and_delete",
    "find_one_and_replace",
    "bulk_write",
]
_OPERATIONS = {
    "insert_one",
    "insert_many",
    "update_one",
    "update_many",
    "replace_one",
    "delete_one",
    "delete_many",
    "find_one_and_update",
    "find_one_and_delete",
    "find_one_and_replace",
    "bulk_write",
}


def _bulk_preimages(
    collection: Any, requests: list[Any], active_session: ClientSession, read_options: Document
) -> Iterator[Document]:
    """Read candidate preimages, batching exact keys and skipping insert-only requests."""
    # PyMongo write models expose their predicates only on the driver model.
    # Pure insert-once upserts cannot change a previous image. MongoDB returns
    # the actual inserted IDs, even when some requests matched existing rows.
    id_queries = []
    for request in requests:
        if isinstance(request, InsertOne):
            continue  # Insert identities are assigned before the write.
        elif not (
            isinstance(request, (UpdateOne, UpdateMany))
            and isinstance(request._doc, dict)
            and set(request._doc) == {"$setOnInsert"}
        ):
            if set(request._filter) == {"_id"} and isinstance(request._filter["_id"], ObjectId):
                id_queries.append(request._filter["_id"])
                continue
            find_opts = dict(read_options)
            if getattr(request, "_collation", None) is not None:
                find_opts["collation"] = request._collation
            for row in collection.find(request._filter, session=active_session, **find_opts):
                yield row
    for ids in batched(id_queries, 100):
        for row in collection.find({"_id": {"$in": ids}}, session=active_session):
            yield row


def _return_upsert(
    collection: Any, operation: str, call: list[Any], opts: Document, active_session: ClientSession
) -> tuple[Any, Document | None]:
    """Recover a generated upsert ID while preserving BEFORE and AFTER projections."""
    projection = opts.get("projection")
    return_after = opts.get("return_document") == ReturnDocument.AFTER
    # Keep all server-side projection semantics, including computed fields.
    # Only force inclusion of the identity needed to verify the inserted row.
    include_id = not isinstance(projection, dict) or projection.get("_id", 1) == 1
    if not return_after:
        opts["projection"] = {"_id": 1}
    elif isinstance(projection, dict) and not include_id:
        if projection["_id"] not in (0, False):
            raise ValueError("An audited upsert cannot replace the projected document identity")
        opts["projection"] = {k: v for k, v in projection.items() if k != "_id"} or None
    opts["return_document"] = ReturnDocument.AFTER
    upserted = getattr(collection, operation)(*call, session=active_session, **opts)
    identity = upserted["_id"]
    result = upserted if return_after else None
    if result is not None and not include_id:
        result.pop("_id")
    return identity, result


def _driver_counts(result: Any, operation: str, affected: int) -> dict[str, int]:
    """Record driver totals once across all parts of one mutation."""
    counts = {
        k: getattr(result, f"{k}_count")
        for k in ("matched", "modified", "inserted", "deleted", "upserted")
        if isinstance(getattr(result, f"{k}_count", None), int)
    }
    if getattr(result, "upserted_id", None) is not None:
        counts["upserted"] = 1
    if not counts:
        key = (
            "inserted"
            if operation.startswith("insert")
            else "deleted"
            if operation.endswith("delete")
            else "written"
        )
        counts[key] = affected
    return counts


def write_with_audit(
    collection: Any,
    operation: WriteOperation,
    *args: Any,
    context: AuditContext,
    session: ClientSession | None = None,
    record_ids: bool = True,
    actor: str | None = None,
    **options: Any,
) -> Any:
    """Commit a mutation and its bounded receipt, or join an existing transaction.

    Args:
        collection: Owning data collection, never the audit transport itself.
        operation: Supported PyMongo write method.
        *args: Positional arguments for that method. Values are never copied to audit.
        context: Explicit deployment identity and audit destination.
        session: Owning active transaction. None creates a required transaction.
        record_ids: False for credential stores, whose keys may contain token hashes.
        actor: Verified actor for authentication or background operations.
        **options: Driver options other than the owning session.

    Returns:
        The original driver result after commit, or within the supplied transaction.

    Raises:
        ValueError: The operation or supplied transaction is invalid.
        PyMongoError: Either the data mutation or receipt fails; both must roll back.

    Notes:
        Captures operation, counts, policy-projected BSON differences in bounded groups of document identifiers.
        It never captures query values, document bodies, credentials or clinical text.
        Business-level receipts remain distinct from these persistence receipts.
    """
    if operation not in _OPERATIONS:
        raise ValueError("Unsupported audited data operation")
    if not isinstance(context, AuditContext):
        raise ValueError("Data mutations require an explicit audit context")
    if session is not None and (
        not session.in_transaction or session.client is not collection.database.client
    ):
        raise ValueError("Data mutation requires the owning client's active transaction")
    if collection.name in TRANSPORT:
        raise ValueError("Audit stores require their dedicated repository")
    if mutation_class(collection.name, operation) == "internal_telemetry":
        return getattr(collection, operation)(*args, session=session, **options)
    record_ids = record_ids and collection.name not in CREDENTIALS
    arguments = list(args)
    # Materialize generators and identities once so a transaction retry is repeatable.
    if operation in {"insert_one", "insert_many"}:
        documents = [arguments[0]] if operation == "insert_one" else list(arguments[0])
        for document in documents:
            document.setdefault("_id", ObjectId())
        arguments[0] = documents[0] if operation == "insert_one" else documents
    elif operation == "bulk_write":
        arguments[0] = list(arguments[0])

        for request in arguments[0]:
            if isinstance(request, InsertOne):
                request._doc.setdefault("_id", ObjectId())

    def change(active_session: ClientSession) -> Any:
        # Keep each retry independent, including generated upsert identities.
        call = arguments.copy()
        opts = dict(options)
        images: dict[bytes, Image] = {}
        identifiers: dict[bytes, Any] = {}
        resource = collection.name

        def remember(doc: Document) -> None:
            key = BSON.encode({"id": doc["_id"]})
            identifiers[key] = doc["_id"]
            images[key] = image(resource, doc)

        def identify(identity: Any) -> None:
            identifiers[BSON.encode({"id": identity})] = identity

        # Normalize positional driver options so capture and write select the same row.
        if operation.startswith("find_one_and_"):
            method = getattr(collection, operation)
            bound = signature(method).bind(*call, session=active_session, **opts)
            mandatory = 1 if operation == "find_one_and_delete" else 2
            call = call[:mandatory]
            opts = {
                k: v
                for k, v in bound.arguments.items()
                if k not in list(signature(method).parameters)[:mandatory]
                and k not in {"session", "kwargs"}
            }
            opts.update(bound.arguments.get("kwargs", {}))

        read_options = {k: opts[k] for k in ("collation", "hint", "let") if k in opts}
        if operation == "bulk_write":
            for document in _bulk_preimages(collection, call[0], active_session, read_options):
                remember(document)
            for request in call[0]:
                if isinstance(request, InsertOne):
                    identify(request._doc["_id"])
        elif (
            operation in {"update_one", "update_many"}
            and isinstance(call[1], dict)
            and set(call[1]) == {"$setOnInsert"}
        ):
            pass  # An existing record cannot change. The driver reports actual upsert IDs.
        elif operation not in {"insert_one", "insert_many"}:
            cursor = collection.find(call[0], session=active_session, **read_options)
            if opts.get("sort"):
                cursor = cursor.sort(opts["sort"])
            if operation in {"delete_many", "update_many"}:
                for doc in cursor:
                    remember(doc)
            else:
                first = next(iter(cursor.limit(1)), None)
                if first is not None:
                    remember(first)
                    # Bind to the exact selected image, including a sorted claim.
                    call[0] = {"$and": [call[0], {"_id": first["_id"]}]}

        # A find-and-modify upsert returning BEFORE normally hides its generated ID.
        # With no preimage, obtain that ID privately and restore the caller's result.
        capture_upsert = (
            operation in {"find_one_and_update", "find_one_and_replace"}
            and not images
            and opts.get("upsert")
        )
        result: Any
        if capture_upsert:
            identity, result = _return_upsert(collection, operation, call, opts, active_session)
            identify(identity)
        else:
            result = getattr(collection, operation)(*call, session=active_session, **opts)
        if operation == "insert_one":
            identify(result.inserted_id)
        if operation == "insert_many":
            for identity in result.inserted_ids:
                identify(identity)
        if operation == "bulk_write":
            for identity in result.upserted_ids.values():
                identify(identity)
        elif getattr(result, "upserted_id", None) is not None:
            identify(result.upserted_id)
        if not identifiers:
            if any(
                getattr(result, key, 0)
                for key in ("modified_count", "deleted_count", "inserted_count")
            ) or isinstance(result, dict):
                raise RuntimeError("Cannot verify affected identities for audit")
            return result
        if (
            operation in {"update_many", "update_one", "replace_one", "bulk_write"}
            and getattr(result, "upserted_id", None) is None
            and not any(
                getattr(result, field, 0)
                for field in ("modified_count", "inserted_count", "upserted_count", "deleted_count")
            )
        ):
            return result

        mutation_id = str(ObjectId())
        part = 0
        for keys in batched(identifiers, MANIFEST_DOCUMENT_LIMIT):
            # Final images are read in this transaction, after server-side operators,
            # positional updates, validation and upserts. Deleted rows have no image.
            final: dict[bytes, Image] = (
                {}
                if operation in {"delete_many", "delete_one", "find_one_and_delete"}
                else {
                    BSON.encode({"id": d["_id"]}): image(resource, d)
                    for d in collection.find(
                        {"_id": {"$in": [identifiers[k] for k in keys]}}, session=active_session
                    )
                }
            )
            records = []
            for key in keys:
                before, after = images.get(key), final.get(key)
                entry = document_change(
                    resource, identifiers[key], before, after, record_id=record_ids
                )
                if entry is not None:
                    records.append(entry)
            if records:
                part += 1
                ids = [r["id"] for r in records] if record_ids else []
                metadata: Document = {
                    "operation": operation,
                    "counts": _driver_counts(result, operation, len(identifiers))
                    if part == 1
                    else {},
                    "fields": sorted({d["field"] for r in records for d in r["changes"]}),
                }
                if record_ids:
                    metadata.update(
                        document_ids=ids[:50],
                        document_ids_truncated=len(ids) > 50 or len(identifiers) > len(keys),
                    )
                enqueue_audit(
                    collection.database,
                    active_session,
                    context=context,
                    event_type=f"database.{operation}",
                    category="database_mutation",
                    resource_type=resource,
                    resource_id=ids[0] if len(ids) == 1 else mutation_id,
                    actor=actor,
                    metadata=metadata,
                    change_set={
                        "collection": resource,
                        "mutation_id": mutation_id,
                        "part": part,
                        "documents": records,
                    },
                )
        return result

    if session is not None:
        try:
            return change(session)
        except BaseException:
            # A repository may translate the exception into a failed result. Do
            # not let that caller subsequently commit a write without its receipt.
            if session.in_transaction:
                session.abort_transaction()
            raise
    return run_transaction(collection.database.client, change)
