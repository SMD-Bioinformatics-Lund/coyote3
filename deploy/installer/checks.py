# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Read-only installation gates used by the deployment shell orchestrator."""

import argparse
import logging
import os
import re
from contextlib import ExitStack

from coyote.application.errors import diagnostic_line, field_issues
from coyote.config.policy import get_runtime_environment
from coyote.domain.common.diagnostics import redact_text
from coyote_mongo.config.collections import load_collection_section
from coyote_mongo.config.endpoints import MONGO_SERVICES, MongoEndpoint, mongo_endpoints
from coyote_mongo.config.operational_collections import OPERATIONAL_COLLECTIONS
from coyote_mongo.runtime_roles import verify_runtime_audit_permissions
from pydantic import ValidationError
from pymongo import MongoClient

from .config import KB_MAINTENANCE_URI

_MIN_REDIS_BROKER_VERSION = (6, 2, 0)  # Kombu binding expiry uses ZADD GT.


class IndexReadinessError(ValueError):
    """The index inventory was read successfully and contains an unavailable definition."""


def has_documents(database, *, allow_index_receipts: bool = False) -> bool:
    """Return whether a selected database contains any non-system documents.

    Args:
        database: Explicit database handle; empty collections do not count as installed data.
        allow_index_receipts: Accept only pending system index-maintenance receipts in the identity outbox before first installation.

    Returns:
        True on the first populated collection, without reading document contents.
    """
    for name in database.list_collection_names():
        if name.startswith("system."):
            continue
        query = {}
        if allow_index_receipts and name == OPERATIONAL_COLLECTIONS.audit_outbox:
            query = {
                "$nor": [
                    {
                        "event.event_type": {
                            "$in": [
                                "maintenance.started",
                                "maintenance.completed",
                                "maintenance.failed",
                            ]
                        },
                        "event.actor.username": "system",
                        "event.metadata.operation": "apply_indexes",
                    }
                ]
            }
        if database[name].find_one(query, {"_id": 1}) is not None:
            return True
    return False


def installation_state(primary, identity) -> str:
    """Distinguish empty targets from established or partially initialized installations.

    Args:
        primary: Selected application database.
        identity: Selected identity database, never inferred from a database name.

    Returns:
        fresh for empty databases or recognized index receipts alone; existing when the identity
        baseline is complete, including before authenticated application seeding.

    Raises:
        ValueError: Only part of the required baseline exists; automatic bootstrap is unsafe.
    """
    populated = has_documents(primary), has_documents(identity, allow_index_receipts=True)
    if not any(populated):
        return "fresh"
    mapping = load_collection_section("identity")
    users = identity[mapping["users_collection"]]
    complete = (
        populated[1]
        and users.find_one({"roles": "superuser"}, {"_id": 1}) is not None
        and users.find_one({"roles": "sys_admin"}, {"_id": 1}) is not None
        and identity[mapping["roles_collection"]].find_one({}, {"_id": 1}) is not None
        and identity[mapping["permissions_collection"]].find_one({}, {"_id": 1}) is not None
    )
    if not complete:
        raise ValueError(
            "Partial or unrecognized installation: automatic bootstrap refused. "
            "Inspect the selected application and identity databases; do not reset them."
        )
    return "existing"


def validate_configuration() -> None:
    """Validate mounted center definitions without connecting to any database."""
    from coyote_api.config.bootstrap import configure_center_from_environment

    # Select the host profile before any vocabulary-dependent module freezes it.
    configure_center_from_environment()

    from coyote.config.clinical_vocabulary import load_clinical_vocabulary
    from coyote.config.loaders.filter_flags import load_filter_flag_metadata
    from coyote_api.config.contact import load_contact_config
    from coyote_api.config.paths import CONTACT_CONFIG_PATH
    from coyote_api.config.report_presentation import load_report_presentation

    load_clinical_vocabulary()
    load_filter_flag_metadata()
    load_report_presentation()
    load_contact_config(
        CONTACT_CONFIG_PATH, organization_name="Validation", public_base_url="", script_name=""
    )


def check_endpoints() -> str:
    """Validate four configured transaction-capable endpoints and inspect target state.

    Returns:
        fresh or existing after all servers pass read-only connectivity checks.

    Raises:
        ValueError: Endpoint authentication, topology or installation state is unsuitable.
    """
    endpoints = mongo_endpoints(os.environ)
    with ExitStack() as stack:
        databases = {}
        for service, endpoint in endpoints.items():
            try:
                client = stack.enter_context(
                    MongoClient(endpoint.uri, serverSelectionTimeoutMS=7000)
                )
                hello = client.admin.command("hello")
                if not hello.get("isWritablePrimary") or not (
                    hello.get("setName") or hello.get("msg") == "isdbgrid"
                ):
                    raise ValueError("Writable replica-set primary or mongos required")
                databases[service] = client[endpoint.database]
                # Verify database read access as well as server reachability.
                databases[service].list_collection_names()
                if service != "identity":
                    status = client.admin.command("connectionStatus")
                    if not status.get("authInfo", {}).get("authenticatedUsers"):
                        logging.getLogger(__name__).warning(
                            "%s MongoDB connection is unauthenticated; continuing. "
                            "Application login and role permissions still apply.",
                            service,
                        )
            except Exception as error:
                uri_key, database_key = MONGO_SERVICES[service]
                raise ValueError(
                    f"{service} endpoint check failed ({type(error).__name__}). "
                    f"Review {uri_key} and {database_key}: application reachability, "
                    "replica-set discovery, authSource/credentials, and database read grants."
                ) from None
        verify_runtime_audit_permissions(
            databases["identity"].client,
            endpoints["identity"].database,
            require_enforcement=get_runtime_environment(os.environ) in {"production", "prod"},
        )
        return installation_state(databases["primary"], databases["identity"])


def validate_maintenance_endpoint() -> None:
    """Reject maintenance credentials that select a different knowledgebase server.

    Raises:
        ValueError: The maintenance URI changes the configured server or replica set.
    """
    runtime = mongo_endpoints(os.environ)["knowledgebase"]
    maintenance = MongoEndpoint(os.environ.get(KB_MAINTENANCE_URI, ""), runtime.database)
    if runtime.namespace != maintenance.namespace:
        raise ValueError("Knowledgebase maintenance URI must use the runtime hosts and replica set")


def check_indexes(*, require_present: bool = False, scope: str = "application") -> None:
    """Summarize index state and identify contracts that block installation.

    Args:
        require_present: Also reject missing indexes after index application.
        scope: application, knowledgebase or all index ownership groups.

    Raises:
        ValueError: Indexes conflict, a build is underway, or required indexes remain missing.
    """
    from scripts.database.manage_mongo_indexes import _adapter

    adapter = _adapter(scope)
    try:
        # The host must select the center before repository imports bind Core's vocabulary.
        from coyote_mongo.index_management import INDEX_STATES, build_index_plan

        plan = build_index_plan(adapter, include_security=scope != "knowledgebase")
    finally:
        adapter.close()
    counts = {state: sum(item["state"] == state for item in plan) for state in INDEX_STATES}
    print("[indexes] " + " ".join(f"{state}={count}" for state, count in counts.items()))
    failures = [
        item
        for item in plan
        if item["state"] in {"conflict", "building"}
        or (require_present and item["state"] == "missing")
    ]
    for item in failures:
        print(
            f"[{item['state']}] repository={item['repository']} "
            f"collection={item['collection']} index={item['name']} {item.get('reason', '')}".rstrip()
        )
    if failures:
        states = {item["state"] for item in failures}
        actions = []
        if "conflict" in states:
            actions.append(
                "Inspect the conflicting definitions with install.sh indexes status and resolve the listed conflicts."
            )
        if "building" in states:
            actions.append("Wait for the current builds to finish, then recheck status.")
        if "missing" in states:
            actions.append(
                "Build the missing definitions with install.sh indexes apply or deploy --ensure-indexes."
            )
        raise IndexReadinessError("Required indexes are not ready. " + " ".join(actions))


def check_redis() -> None:
    """Verify Redis connectivity and the broker's command compatibility.

    Raises:
        ValueError: The Redis transport cannot load, a required URL is missing or
            PING fails; broker INFO is unavailable or reports an unsupported version.
            Messages identify dependencies or settings without credentials.
    """
    import redis

    try:
        from kombu.transport import get_transport_cls

        get_transport_cls("redis")
    except ImportError as error:
        raise ValueError(
            f"Celery Redis transport cannot load (missing {error.name or 'dependency'}). "
            "Install the API dependencies with celery[redis] and rebuild the API image."
        ) from None

    for key in ("CACHE_REDIS_URL", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND"):
        url = os.environ.get(key)
        if not url:
            raise ValueError(f"{key} is required for the Redis connectivity check")
        operation = "PING"
        server_info = None
        try:
            with redis.Redis.from_url(url, socket_connect_timeout=3, socket_timeout=3) as client:
                client.ping()
                if key == "CELERY_BROKER_URL":
                    operation = "INFO server"
                    server_info = client.info("server")
        except Exception as error:
            if operation == "INFO server":
                raise ValueError(
                    f"{key} INFO server failed ({type(error).__name__}). "
                    "Allow the broker account to read INFO so the installer can verify "
                    "Redis command compatibility. See docs/operations/troubleshooting.md."
                ) from None
            raise ValueError(
                f"{key} PING failed ({type(error).__name__}). "
                "Redis must be reachable from the application runtime, not only from its own "
                "health check. Check credentials for authentication errors; for connection "
                "timeouts inspect Docker bridge forwarding and host firewall policy. "
                "See docs/operations/troubleshooting.md."
            ) from None
        if key == "CELERY_BROKER_URL":
            version_text = (
                server_info.get("redis_version") if isinstance(server_info, dict) else None
            )
            version_match = (
                re.fullmatch(r"([0-9]+)\.([0-9]+)\.([0-9]+)(?:[-+][\w.-]+)?", version_text)
                if isinstance(version_text, str)
                else None
            )
            if version_match is None:
                raise ValueError(
                    "CELERY_BROKER_URL INFO server did not report a valid redis_version; "
                    "broker command compatibility could not be verified."
                )
            version = tuple(int(part) for part in version_match.groups())
            if version < _MIN_REDIS_BROKER_VERSION:
                found = ".".join(map(str, version))
                minimum = ".".join(map(str, _MIN_REDIS_BROKER_VERSION))
                raise ValueError(
                    f"CELERY_BROKER_URL uses Redis {found}; Redis {minimum}+ is required "
                    "by the installed Celery transport (ZADD GT). Upgrade the broker "
                    "separately before deploying the application. "
                    "See docs/operations/troubleshooting.md."
                )
    print("[ok] Redis endpoints are reachable and the broker version is compatible")


def main() -> int:
    """Run one installation gate; suppress connection details in error messages.

    Returns:
        Zero on success or one on failure. State is printed only after all checks pass.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation",
        choices=("configuration", "state", "maintenance", "indexes", "indexes-ready", "redis"),
    )
    parser.add_argument(
        "--scope", choices=("application", "knowledgebase", "all"), default="application"
    )
    args = parser.parse_args()
    try:
        if args.operation == "configuration":
            validate_configuration()
        elif args.operation == "state":
            print(check_endpoints())
        elif args.operation == "maintenance":
            validate_maintenance_endpoint()
        elif args.operation == "redis":
            check_redis()
        else:
            check_indexes(require_present=args.operation == "indexes-ready", scope=args.scope)
    except IndexReadinessError as error:
        print(redact_text(str(error)))
        return 1
    except Exception as error:
        # Driver errors may contain credentials or operational addresses.
        print(f"Installation {args.operation} check failed ({type(error).__name__}).")
        if args.operation in {"indexes", "indexes-ready"} and not isinstance(error, ValueError):
            print(
                f"Index inspection did not finish. Run install.sh indexes plan --scope {args.scope} "
                "with the same mode and environment file for diagnostics."
            )
        if args.operation == "configuration":
            if isinstance(error, ValidationError):
                print(
                    field_issues(
                        error.errors(include_input=False, include_context=False, include_url=False)
                    )
                )
            elif isinstance(error, (ValueError, RuntimeError, OSError)):
                print(diagnostic_line(str(error), 1500))
        if isinstance(error, ValueError) and args.operation in {
            "state",
            "maintenance",
            "indexes",
            "indexes-ready",
            "redis",
        }:
            print(diagnostic_line(str(error), 1500))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
