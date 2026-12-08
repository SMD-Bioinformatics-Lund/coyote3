#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Move external knowledgebase collections into a dedicated MongoDB database."""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import tomllib
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from bson import BSON
from pymongo import ASCENDING, MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from coyote_mongo.config.collections import COLLECTIONS_CONFIG_PATH  # noqa: E402
from coyote_mongo.config.endpoints import configured_mongo_uri  # noqa: E402
from coyote_mongo.config.settings import AuditContext  # noqa: E402
from coyote_mongo.repositories.maintenance_audit import audit_maintenance  # noqa: E402
from coyote_mongo.repositories.mutations import write_with_audit  # noqa: E402

from scripts.database.migration_report import run_migration_command  # noqa: E402

ONCOKB_PUBLIC_COLLECTION_KEY = "oncokb_public_collection"
FORBIDDEN_ONCOKB_FIELDS = ("sample_ids", "sample_names")
STAGING_PREFIX = "__coyote4_knowledgebase_migration__"
COPY_BATCH_SIZE = 1_000


def assert_distinct_databases(source: Database, target: Database) -> None:
    """Prevent self-copy through different credentials or aliases of one deployment."""
    if source.name != target.name:
        return
    if source.client is target.client:
        raise ValueError("Source and target must be different database namespaces")

    def deployment(client):
        """Identify a replica set or standalone server using MongoDB's hello response.

        Args:
            client: Connected MongoClient whose deployment identity is required.

        Returns:
            A replica tag, set name, and frozen member set, or a standalone tag and
            topology process ID.

        Raises:
            ValueError: The response describes a router or lacks sufficient identity data.
            pymongo.errors.PyMongoError: The hello command fails.
        """
        hello = client.admin.command("hello")
        if hello.get("setName") and hello.get("hosts"):
            members = set(hello["hosts"])
            members.update(hello.get("passives", []))
            members.update(hello.get("arbiters", []))
            return "replica", hello["setName"], frozenset(members)
        if hello.get("msg") != "isdbgrid":
            process_id = (hello.get("topologyVersion") or {}).get("processId")
            if process_id is not None:
                return "standalone", process_id
        raise ValueError(
            "Cannot prove source and target deployments differ for identical database names; "
            "use distinct destination names or a cluster-aware migration procedure"
        )

    source_deployment = deployment(source.client)
    target_deployment = deployment(target.client)
    same_replica_members = source_deployment[0] == target_deployment[0] == "replica" and bool(
        source_deployment[2] & target_deployment[2]
    )
    if source_deployment == target_deployment or same_replica_members:
        raise ValueError("Source and target must be different database namespaces")


def knowledgebase_collections(config_path: Path) -> dict[str, str]:
    """Return logical-to-physical collection names from the knowledgebase mapping."""
    with config_path.open("rb") as handle:
        config = tomllib.load(handle)
    mapping = config.get("knowledgebase")
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError(f"[knowledgebase] is missing or empty in {config_path}")
    values = [str(value) for value in mapping.values()]
    if len(values) != len(set(values)):
        raise ValueError("Knowledgebase collection names must be unique")
    return {str(key): str(value) for key, value in mapping.items()}


def transformed_documents(
    collection_key: str, documents: Iterable[dict[str, Any]]
) -> Iterator[dict[str, Any]]:
    """Remove fields that are forbidden in the dedicated knowledgebase database."""
    for document in documents:
        result = dict(document)
        if collection_key == ONCOKB_PUBLIC_COLLECTION_KEY:
            for field in FORBIDDEN_ONCOKB_FIELDS:
                result.pop(field, None)
        yield result


def collection_digest(collection: Collection, collection_key: str) -> tuple[int, str]:
    """Hash transformed documents in MongoDB's deterministic ObjectId order."""
    digest = hashlib.sha256()
    count = 0
    cursor = collection.find({}).sort("_id", ASCENDING)
    for document in transformed_documents(collection_key, cursor):
        encoded = BSON.encode(document)
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
        count += 1
    return count, digest.hexdigest()


def source_collection_options(database: Database, collection_name: str) -> dict[str, Any]:
    """Return portable collection creation options, including validators."""
    metadata = next(database.list_collections(filter={"name": collection_name}), None)
    if not metadata:
        return {}
    if metadata.get("type") != "collection":
        raise ValueError(
            f"Knowledgebase namespace is not a collection: {database.name}.{collection_name}"
        )
    options = dict(metadata.get("options") or {})
    allowed = {
        "capped",
        "changeStreamPreAndPostImages",
        "collation",
        "max",
        "size",
        "storageEngine",
        "validationAction",
        "validationLevel",
        "validator",
    }
    return {key: value for key, value in options.items() if key in allowed}


def copy_indexes(source: Collection, target: Collection) -> int:
    """Copy all non-_id indexes from source to a staging collection."""
    copied = 0
    for index in source.list_indexes():
        if index.get("name") == "_id_":
            continue
        keys = list(index["key"].items())
        options = {
            key: value
            for key, value in dict(index).items()
            if key not in {"key", "name", "ns", "v"}
        }
        target.create_index(keys, name=index["name"], **options)
        copied += 1
    return copied


def copy_documents(
    source: Collection, target: Collection, collection_key: str, *, context: AuditContext
) -> int:
    """Stream transformed documents into the staging collection in bounded batches."""
    copied = 0
    batch: list[dict[str, Any]] = []
    for document in transformed_documents(collection_key, source.find({}).sort("_id", ASCENDING)):
        batch.append(document)
        if len(batch) == COPY_BATCH_SIZE:
            write_with_audit(
                target,
                "insert_many",
                batch,
                ordered=True,
                context=context,
                record_ids=collection_key
                not in {"api_sessions_collection", "service_tokens_collection"},
            )
            copied += len(batch)
            batch = []
    if batch:
        write_with_audit(
            target,
            "insert_many",
            batch,
            ordered=True,
            context=context,
            record_ids=collection_key
            not in {"api_sessions_collection", "service_tokens_collection"},
        )
        copied += len(batch)
    return copied


def verify_pair(
    source: Collection,
    target: Collection,
    collection_key: str,
) -> dict[str, Any]:
    """Verify transformed source and target counts and complete content digests."""
    source_count, source_digest = collection_digest(source, collection_key)
    target_count, target_digest = collection_digest(target, collection_key)
    result = {
        "source_count": source_count,
        "target_count": target_count,
        "source_sha256": source_digest,
        "target_sha256": target_digest,
        "verified": source_count == target_count and source_digest == target_digest,
    }
    if collection_key == ONCOKB_PUBLIC_COLLECTION_KEY:
        result["forbidden_target_documents"] = target.count_documents(
            {"$or": [{field: {"$exists": True}} for field in FORBIDDEN_ONCOKB_FIELDS]}
        )
        result["verified"] = result["verified"] and result["forbidden_target_documents"] == 0
    return result


def migrate_collection(
    source_db: Database,
    target_db: Database,
    collection_key: str,
    collection_name: str,
    *,
    apply: bool,
    context: AuditContext | None = None,
    staging_prefix: str = STAGING_PREFIX,
) -> dict[str, Any]:
    """Inspect, copy, and verify one configured knowledgebase collection."""
    source_names = set(source_db.list_collection_names())
    target_names = set(target_db.list_collection_names())
    result: dict[str, Any] = {"collection": collection_name, "logical_key": collection_key}
    if collection_name not in source_names:
        result.update(status="missing_source", source_count=0)
        return result

    source = source_db[collection_name]
    result["source_count"] = source.count_documents({})
    if collection_key == ONCOKB_PUBLIC_COLLECTION_KEY:
        result["source_documents_with_sample_fields"] = source.count_documents(
            {"$or": [{field: {"$exists": True}} for field in FORBIDDEN_ONCOKB_FIELDS]}
        )

    if collection_name in target_names:
        verification = verify_pair(source, target_db[collection_name], collection_key)
        result.update(verification)
        if not verification["verified"]:
            raise RuntimeError(f"Target differs from source: {target_db.name}.{collection_name}")
        result["status"] = "verified_existing"
        return result

    if not apply:
        result["status"] = "ready"
        return result

    if context is None:
        raise ValueError("Applying a migration requires an explicit audit destination")

    staging_name = f"{staging_prefix}{collection_name}"
    if staging_name in target_names:
        raise RuntimeError(
            f"Staging collection already exists and requires operator review: "
            f"{target_db.name}.{staging_name}"
        )

    options = source_collection_options(source_db, collection_name)
    with audit_maintenance(
        target_db, context=context, operation="create_staging", resource=staging_name
    ):
        target_db.create_collection(staging_name, **options)
    staging = target_db[staging_name]
    try:
        result["copied_count"] = copy_documents(source, staging, collection_key, context=context)
        with audit_maintenance(
            target_db, context=context, operation="copy_indexes", resource=staging_name
        ):
            result["copied_indexes"] = copy_indexes(source, staging)
        verification = verify_pair(source, staging, collection_key)
        result.update(verification)
        if not verification["verified"]:
            raise RuntimeError(f"Staging verification failed for {collection_name}")
        with audit_maintenance(
            target_db, context=context, operation="publish_collection", resource=collection_name
        ):
            staging.rename(collection_name, dropTarget=False)
    except Exception:
        result["status"] = "failed_staging_retained"
        raise
    result["status"] = "migrated"
    return result


def parse_args() -> argparse.Namespace:
    """Parse migration arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mongo-uri", default="", help="Explicit shared URI for both endpoints")
    parser.add_argument("--source-mongo-uri", default="")
    parser.add_argument("--target-mongo-uri", default="")
    parser.add_argument("--source-db", default=os.getenv("COYOTE4_DB", ""))
    parser.add_argument("--target-db", default=os.getenv("KNOWLEDGEBASE_DB", ""))
    parser.add_argument("--collections-config", type=Path, default=COLLECTIONS_CONFIG_PATH)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--apply", action="store_true", help="Copy and verify collections.")
    parser.add_argument(
        "--drop-source",
        action="store_true",
        help="Drop source collections only after every present source verifies in the target.",
    )
    parser.add_argument(
        "--confirm-drop-source",
        default="",
        metavar="DATABASE",
        help="Required source database name confirmation when --drop-source is used.",
    )
    return parser.parse_args()


def run(args: argparse.Namespace) -> dict[str, Any]:
    """Execute the guarded migration and return its non-sensitive report."""
    source_uri = (
        args.source_mongo_uri or args.mongo_uri or configured_mongo_uri(os.environ, "primary")
    )
    target_uri = (
        args.target_mongo_uri or args.mongo_uri or configured_mongo_uri(os.environ, "knowledgebase")
    )
    if not source_uri or not target_uri or not args.source_db or not args.target_db:
        raise ValueError("Source/target MongoDB URIs and database names are required")
    if args.drop_source and not args.apply:
        raise ValueError("--drop-source requires --apply")
    if args.drop_source and args.confirm_drop_source != args.source_db:
        raise ValueError("--confirm-drop-source must exactly match --source-db")

    from coyote_api.config.backend import audit_context_from_runtime

    context = audit_context_from_runtime(os.environ) if args.apply else None
    mapping = knowledgebase_collections(args.collections_config)
    client = MongoClient(source_uri, serverSelectionTimeoutMS=10_000)
    target_client = client
    try:
        if target_uri != source_uri:
            target_client = MongoClient(target_uri, serverSelectionTimeoutMS=10_000)
        client.admin.command("ping")
        target_client.admin.command("ping")
        source_db = client[args.source_db]
        target_db = target_client[args.target_db]
        assert_distinct_databases(source_db, target_db)
        results = [
            migrate_collection(source_db, target_db, key, name, apply=args.apply, context=context)
            for key, name in mapping.items()
        ]

        present_results = [result for result in results if result["status"] != "missing_source"]
        all_verified = bool(present_results) and all(
            result.get("verified") for result in present_results
        )
        dropped: list[str] = []
        if args.drop_source:
            if not all_verified:
                raise RuntimeError(
                    "Source cleanup blocked because not every present collection verified"
                )
            for result in present_results:
                collection_name = str(result["collection"])
                with audit_maintenance(
                    target_db, context=context, operation="drop_source", resource=collection_name
                ):
                    source_db.drop_collection(collection_name)
                dropped.append(collection_name)

        return {
            "mode": "apply" if args.apply else "dry-run",
            "source_database": args.source_db,
            "target_database": args.target_db,
            "all_present_collections_verified": all_verified,
            "source_collections_dropped": dropped,
            "collections": results,
        }
    finally:
        if target_client is not client:
            target_client.close()
        client.close()


def main() -> int:
    """Run the command and optionally persist its report."""
    args = parse_args()
    return run_migration_command(
        lambda: run(args),
        report_path=args.report,
        label="Knowledgebase migration",
        apply=args.apply,
    )


if __name__ == "__main__":
    raise SystemExit(main())
