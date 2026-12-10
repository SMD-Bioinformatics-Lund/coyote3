#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Emit a read-only MongoDB collection-capacity snapshot for a maintenance record."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pymongo.errors import OperationFailure

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from coyote_api.config import runtime_settings  # noqa: E402
from coyote_mongo.runtime_adapter import MongoAdapter  # noqa: E402


def build_adapter() -> MongoAdapter:
    """Connect an adapter without creating, changing, or retiring indexes."""
    configuration = runtime_settings.deployment_config()
    config = {name: getattr(configuration, name) for name in dir(configuration) if name.isupper()}
    adapter = MongoAdapter()
    from coyote_api.config.backend import BackendSettings

    try:
        adapter.connect(
            BackendSettings.from_runtime(config).mongo,
            logger=logging.getLogger("coyote.mongo_capacity"),
        )
        adapter.setup()
        adapter._setup_repositories(ensure_indexes=False)
    except Exception:
        adapter.close()
        raise
    return adapter


def diagnostic_error(error: Exception) -> str:
    """Keep the driver failure class and code without retaining server-supplied payloads."""
    kind = type(error).__name__
    if isinstance(error, OperationFailure) and error.code is not None:
        return f"{kind} (MongoDB code {error.code})"
    return kind


def collection_snapshot(collection: Any, *, index_usage: bool = False) -> dict[str, Any]:
    """Measure metadata for one collection without reading clinical documents."""
    started = time.perf_counter()
    result: dict[str, Any] = {
        "database": collection.database.name,
        "collection": collection.name,
    }
    try:
        result["estimated_document_count"] = collection.estimated_document_count()
        result["count_duration_ms"] = round((time.perf_counter() - started) * 1000, 2)
    except Exception as error:  # pragma: no cover - exercised against restricted Mongo roles
        result["count_error"] = diagnostic_error(error)

    try:
        stats = collection.database.command("collStats", collection.name)
        if index_usage:
            result["index_sizes_bytes"] = stats.get("indexSizes", {})
        result.update(
            {
                "storage_bytes": stats.get("storageSize"),
                "data_bytes": stats.get("size"),
                "index_bytes": stats.get("totalIndexSize"),
            }
        )
    except Exception as error:  # pragma: no cover - depends on deployed Mongo privileges
        result["stats_error"] = diagnostic_error(error)

    try:
        result["indexes"] = [index["name"] for index in collection.list_indexes()]
    except Exception as error:  # pragma: no cover - depends on deployed Mongo privileges
        result["indexes_error"] = diagnostic_error(error)
    if index_usage:
        try:
            result["index_usage"] = [
                {
                    "name": row["name"],
                    "operations": row["accesses"]["ops"],
                    "since": row["accesses"]["since"].isoformat(),
                }
                for row in collection.aggregate([{"$indexStats": {}}])
            ]
        except OperationFailure as exc:
            result["index_usage_unavailable"] = {"mongo_code": exc.code}

    return result


def snapshot(
    adapter: Any, requested_collections: set[str], *, index_usage: bool = False
) -> list[dict[str, Any]]:
    """Return deterministic snapshots for all configured MongoDB collections."""
    collections: dict[tuple[str, str], Any] = {}
    database_bindings = (
        ("primary", adapter.coyote_db),
        ("identity", adapter.identity_db),
        ("knowledgebase", adapter.knowledgebase_db),
        ("bam", adapter.bam_db),
    )
    mappings = adapter.app.config.get("DB_COLLECTIONS_CONFIG", {})
    for service, database in database_bindings:
        for collection_name in mappings.get(service, {}).values():
            collections[(service, collection_name)] = database[collection_name]

    # Repositories can expose an enabled plugin collection that is not present
    # in the static mapping. Include it while preserving the same read-only flow.
    for _repository_name, repository in adapter.iter_repositories():
        collection = repository.get_collection()
        service = next(
            name for name, database in database_bindings if collection.database == database
        )
        collections[(service, collection.name)] = collection

    if requested_collections:
        collections = {
            identity: collection
            for identity, collection in collections.items()
            if identity[1] in requested_collections
        }
    known_names = {identity[1] for identity in collections}
    unknown = requested_collections.difference(known_names)
    if unknown:
        raise ValueError(f"Unknown configured collection(s): {', '.join(sorted(unknown))}")
    return [
        {"service": identity[0], **collection_snapshot(collection, index_usage=index_usage)}
        for identity, collection in sorted(collections.items())
    ]


def idle_snapshot(read_status: Callable[[], dict[str, Any]], seconds: int) -> dict[str, Any]:
    """Sample cumulative data commands and storage-engine counters on one server twice.

    Server-wide values are attributable to Coyote only on a dedicated test instance.
    Unsupported counters are omitted; restarts and counter resets invalidate the run.
    """

    def read():
        stats = read_status()
        counts = {
            name: info["total"]
            for name, info in stats.get("metrics", {}).get("commands", {}).items()
            if name
            in {
                "find",
                "getMore",
                "aggregate",
                "count",
                "distinct",
                "insert",
                "update",
                "delete",
                "findAndModify",
            }
            and "total" in info
        }
        cache = stats.get("wiredTiger", {}).get("cache", {})
        for key in ("bytes read into cache", "bytes written from cache", "pages read into cache"):
            if key in cache:
                counts[key] = cache[key]
        return (stats.get("host"), stats.get("pid")), stats["uptimeMillis"], counts

    try:
        node, uptime, before = read()
        started = time.monotonic()
        time.sleep(seconds)
        current_node, current_uptime, after = read()
        elapsed = time.monotonic() - started
    except OperationFailure as exc:
        return {"available": False, "reason": "serverStatus unavailable", "mongo_code": exc.code}
    if (
        current_node != node
        or current_uptime < uptime
        or any(after.get(key, -1) < value for key, value in before.items())
    ):
        return {"available": False, "reason": "server changed or counters reset"}
    return {
        "available": True,
        "elapsed_seconds": round(elapsed, 3),
        "server_counter_deltas": {key: after[key] - before[key] for key in before},
    }


def parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument(
        "--collection",
        action="append",
        default=[],
        help="Inspect one managed collection by its MongoDB collection name. Repeat as needed.",
    )
    command.add_argument(
        "--index-usage",
        action="store_true",
        help="Include optional per-index sizes and node-local access counters.",
    )
    command.add_argument(
        "--idle-seconds",
        type=int,
        help="Observe server-wide counters on an isolated primary over this interval.",
    )
    command.add_argument("--output", help="Write the JSON snapshot to this file instead of stdout.")
    return command


def main() -> int:
    """Run the read-only capacity snapshot command."""
    args = parser().parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.idle_seconds is not None and (
        args.idle_seconds < 1 or args.collection or args.index_usage
    ):
        parser().error(
            "--idle-seconds requires a positive interval and excludes --collection and --index-usage"
        )
    adapter = build_adapter()
    try:
        payload = {
            "environment": os.getenv("ENV_NAME", "development"),
            "database": adapter.get_db_name(),
            "generated_at": datetime.now(UTC).isoformat(),
        }
        if args.idle_seconds is None:
            payload["collections"] = snapshot(
                adapter, set(args.collection), index_usage=args.index_usage
            )
        else:
            payload["idle"] = idle_snapshot(
                lambda: adapter.coyote_db.client.admin.command("serverStatus"), args.idle_seconds
            )
    except ValueError as error:
        parser().error(str(error))
    finally:
        adapter.close()
    rendered = json.dumps(payload, indent=2, sort_keys=True)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as output:
            output.write(f"{rendered}\n")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
