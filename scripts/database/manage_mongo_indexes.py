#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Inspect, apply, or explicitly retire Coyote4 MongoDB indexes."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from coyote_api.config import runtime_settings  # noqa: E402
from coyote_mongo.index_management import (  # noqa: E402
    INDEX_STATES,
    inspect_indexes,
    known_retired_indexes,
    retire_index,
)
from coyote_mongo.runtime_adapter import MongoAdapter  # noqa: E402


class _IncompleteBuild(RuntimeError):
    """MongoDB acknowledged creation but the resulting required definitions are incomplete."""


def _config() -> object:
    """Select application configuration from the normalized ``ENV_NAME`` variable.

    Returns:
        Test, stage, or production configuration for recognized aliases;
        development configuration for an absent or unrecognized environment.
    """
    env = os.getenv("ENV_NAME", "development").strip().lower()
    if env in {"test", "testing"}:
        return runtime_settings.TestConfig()
    if env in {"stage", "staging"}:
        return runtime_settings.StageConfig()
    if env in {"prod", "production"}:
        return runtime_settings.ProductionConfig()
    return runtime_settings.DevelopmentConfig()


def _adapter(scope: str = "application") -> MongoAdapter:
    """Connect and initialize MongoDB repositories without ensuring their indexes.

    Args:
        scope: application excludes knowledgebases; knowledgebase selects only their repositories;
            all selects both. Index inspection contacts the selected collections.

    Returns:
        Configured MongoAdapter using the environment-selected configuration.

    Raises:
        ValueError: MongoDB endpoint or numeric connection settings are invalid.
        pymongo.errors.PyMongoError: Client configuration or the connectivity check fails.

    Notes:
        The caller owns the returned adapter.
    """
    config_obj = _config()
    config = {name: getattr(config_obj, name) for name in dir(config_obj) if name.isupper()}
    app = SimpleNamespace(config=config, logger=logging.getLogger("coyote.mongo_indexes"))
    adapter = MongoAdapter()
    from coyote_api.config.backend import BackendSettings

    try:
        adapter.connect(BackendSettings.from_runtime(config).mongo, logger=app.logger)
        adapter.setup()
        adapter._setup_repositories(ensure_indexes=False)
        repositories = []
        reference = adapter.knowledgebase_db
        for name, repository in adapter.iter_repositories():
            database = repository.get_collection().database
            is_knowledgebase = (
                database.client is reference.client and database.name == reference.name
            )
            if scope == "all" or is_knowledgebase == (scope == "knowledgebase"):
                repositories.append((name, repository))
        adapter.iter_repositories = lambda: iter(repositories)
    except Exception:
        adapter.close()
        raise
    return adapter


def _parser() -> argparse.ArgumentParser:
    """Define index inspection, application, and explicitly confirmed retirement commands.

    Returns:
        Parser requiring one subcommand; retirement requires collection, index,
        and confirmation names and optionally accepts a repository discriminator.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="Show contract state and known obsolete indexes")
    sub.add_parser("plan", help="Show missing, building and conflicting indexes")
    apply = sub.add_parser("apply", help="Create missing compatible indexes; never drops indexes")
    apply.add_argument("--summary", action="store_true", help="Print counts instead of full JSON")
    retire = sub.add_parser("retire", help="Drop one exact index during a maintenance window")
    retire.add_argument("--collection", required=True)
    retire.add_argument("--repository", help="Disambiguate equal collection names across services")
    retire.add_argument("--index", required=True)
    retire.add_argument("--confirm-index-name", required=True)
    for name, command in sub.choices.items():
        if name != "retire":
            command.add_argument(
                "--collection",
                help="Physical collection name, optionally qualified by database service",
            )
        command.add_argument(
            "--scope",
            choices=("application", "knowledgebase", "all"),
            default="application",
            help="Index ownership; default: application",
        )
    return parser


def main() -> int:
    """Execute the selected index command and print the resulting contract state as JSON.

    Returns:
        Zero after printing index state and known retired indexes still present.
        The plan command omits entries already present. Apply with ``--summary``
        prints state counts. Apply returns one if any required index remains unavailable.

    Raises:
        SystemExit: CLI parsing exits or the retirement confirmation differs from the index.
        ValueError: Retirement targets an unknown or ambiguous collection, a missing
            index, or the protected ``_id_`` index.
        pymongo.errors.PyMongoError: Index inspection or retirement fails.
        RuntimeError: MongoDB rejects an index build.

    Notes:
        Only missing indexes are built. Retire drops the explicitly selected index.
    """
    args = _parser().parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.command == "retire" and args.confirm_index_name != args.index:
        raise SystemExit("--confirm-index-name must exactly match --index")
    with closing(_adapter(args.scope)) as adapter:
        return _run_command(adapter, args)


def _run_command(adapter: MongoAdapter, args: argparse.Namespace) -> int:
    """Inspect once on an unchanged deployment and verify again after any builds."""
    from coyote_mongo.repositories.maintenance_audit import audit_maintenance

    if args.command == "retire":
        with audit_maintenance(
            adapter.identity_db,
            context=adapter.app.audit,
            operation="retire_index",
            resource=f"{args.collection}/{args.index}",
        ):
            retire_index(
                adapter,
                collection_name=args.collection,
                index_name=args.index,
                repository_name=args.repository,
            )
    include_security = args.scope != "knowledgebase"
    target = args.collection if args.command != "retire" or not args.repository else None
    inspection = inspect_indexes(adapter, include_security=include_security, collection_name=target)
    if args.command == "apply" and inspection.needs_build():
        try:
            with audit_maintenance(
                adapter.identity_db,
                context=adapter.app.audit,
                operation="apply_indexes",
                resource=f"{args.scope}/{target}" if target else args.scope,
            ):
                inspection.create_missing()
                inspection = inspect_indexes(
                    adapter, include_security=include_security, collection_name=target
                )
                if any(contract.state != "present" for contract in inspection.contracts):
                    raise _IncompleteBuild("Index verification failed after creation")
        except _IncompleteBuild as error:
            # The failed receipt is durable. Report the individual definitions below.
            logging.getLogger(__name__).error("%s", error)
    plan = inspection.entries()
    incomplete = [entry for entry in plan if entry["state"] != "present"]
    if args.command == "apply" and args.summary:
        for state in INDEX_STATES:
            print(f"[indexes] {state}={sum(item['state'] == state for item in plan)}")
        for item in incomplete:
            print(
                f"[{item['state']}] {item['repository']}.{item['collection']} index={item['name']} "
                f"{item.get('reason', '')}".rstrip()
            )
        return int(bool(incomplete))
    if args.command == "plan":
        plan = incomplete
    print(
        json.dumps(
            {
                "indexes": plan,
                "retired_indexes_present": known_retired_indexes(adapter, inspection),
            },
            indent=2,
            default=str,
        )
    )
    return int(args.command == "apply" and bool(incomplete))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as error:
        raise SystemExit(str(error)) from None
