#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Move identity and security collections into the dedicated MongoDB database."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

from pymongo import MongoClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from coyote_mongo.config.collections import (  # noqa: E402
    COLLECTIONS_CONFIG_PATH,
    load_collection_section,  # noqa: E402
)
from coyote_mongo.config.endpoints import MongoEndpoint, configured_mongo_uri  # noqa: E402
from coyote_mongo.config.settings import AuditContext  # noqa: E402
from coyote_mongo.repositories.maintenance_audit import audit_maintenance  # noqa: E402

from scripts.database.migration_report import run_migration_command  # noqa: E402
from scripts.knowledgebase.migrate_knowledgebase_database import (  # noqa: E402
    assert_distinct_databases,
    migrate_collection,
)

STAGING_PREFIX = "__coyote4_identity_migration__"


def identity_collections(config_path: Path) -> dict[str, str]:
    """Return the configured identity and security collection mapping."""
    mapping = load_collection_section("identity", config_path=config_path)
    values = list(mapping.values())
    if len(values) != len(set(values)):
        raise ValueError("Identity collection names must be unique")
    return mapping


def parse_args() -> argparse.Namespace:
    """Parse migration arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mongo-uri", default="", help="Explicit shared URI for both endpoints")
    parser.add_argument("--source-mongo-uri", default="")
    parser.add_argument("--target-mongo-uri", default="")
    parser.add_argument("--source-db", default=os.getenv("COYOTE4_DB", ""))
    parser.add_argument("--target-db", default=os.getenv("IDENTITY_DB", ""))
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
    """Execute the guarded identity migration and return a non-sensitive report."""
    source_uri = (
        args.source_mongo_uri or args.mongo_uri or configured_mongo_uri(os.environ, "primary")
    )
    target_uri = (
        args.target_mongo_uri or args.mongo_uri or configured_mongo_uri(os.environ, "identity")
    )
    if not source_uri or not target_uri or not args.source_db or not args.target_db:
        raise ValueError("Source/target MongoDB URIs and database names are required")
    if args.drop_source and not args.apply:
        raise ValueError("--drop-source requires --apply")
    if args.drop_source and args.confirm_drop_source != args.source_db:
        raise ValueError("--confirm-drop-source must exactly match --source-db")

    context = (
        AuditContext.for_endpoint(
            os.environ.get("ENV_NAME", "production"), MongoEndpoint(target_uri, args.target_db)
        )
        if args.apply
        else None
    )
    mapping = identity_collections(args.collections_config)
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
            migrate_collection(
                source_db,
                target_db,
                key,
                name,
                apply=args.apply,
                context=context,
                staging_prefix=STAGING_PREFIX,
            )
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
        lambda: run(args), report_path=args.report, label="Identity migration", apply=args.apply
    )


if __name__ == "__main__":
    raise SystemExit(main())
