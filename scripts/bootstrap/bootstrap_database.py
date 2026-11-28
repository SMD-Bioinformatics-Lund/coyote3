#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Install initial accounts, application catalogs and references on fresh targets.

This is an operator-run deployment step. It connects directly to MongoDB and
never starts Compose services, calls the Coyote4 API, or queues ingest work.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from coyote_api.config.bootstrap import configure_center_from_environment  # noqa: E402

# Bind the host profile before importing vocabulary-dependent contracts.
configure_center_from_environment()

from coyote.config.governance_catalog import RBAC_CATALOG_DIR  # noqa: E402
from coyote.contracts.schemas.registry import normalize_collection_document  # noqa: E402
from coyote_api.bootstrap.paths import REFERENCE_CATALOG_DIR  # noqa: E402
from coyote_api.infra.seed.documents import build_seed_documents  # noqa: E402
from coyote_mongo.config.collections import load_collection_section  # noqa: E402
from coyote_mongo.config.endpoints import configured_mongo_uri  # noqa: E402
from pymongo import MongoClient  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

SUPERUSER_USERNAME = "coyote4.superuser"
SYSADMIN_USERNAME = "coyote4.sysadmin"


def parse_args() -> argparse.Namespace:
    """Parse database, first-user and selected baseline installation settings.

    Returns:
        Process command-line options with bundled seed directories as defaults.

    Raises:
        SystemExit: Required options are missing, arguments are invalid, or help is requested.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--require-empty-target",
        action="store_true",
        help="Refuse all bootstrap writes if application or identity documents already exist",
    )
    parser.add_argument("--mongo-uri", default=configured_mongo_uri(os.environ, "primary"))
    parser.add_argument("--identity-mongo-uri", default=os.getenv("IDENTITY_MONGO_URI", ""))
    parser.add_argument("--db", required=True, help="Application database name")
    parser.add_argument("--identity-db", required=True, help="Identity database name")
    superuser = parser.add_argument_group(
        "Initial emergency superuser (superuser)",
        "Privileged account for initial setup and controlled recovery; login and role are fixed.",
    )
    superuser.add_argument(
        "--superuser-username", default=SUPERUSER_USERNAME, choices=[SUPERUSER_USERNAME]
    )
    superuser.add_argument(
        "--superuser-email",
        default="superuser@coyote4.invalid",
        help="Emergency superuser contact email",
    )
    superuser.add_argument(
        "--superuser-password", help="Temporary emergency superuser password; omit to generate one"
    )
    system_admin = parser.add_argument_group(
        "Initial system administrator (sys_admin)",
        "Manages accounts, access and system operations; the clinical admin role is separate.",
    )
    system_admin.add_argument(
        "--system-admin-username", default=SYSADMIN_USERNAME, choices=[SYSADMIN_USERNAME]
    )
    system_admin.add_argument(
        "--system-admin-email",
        default="sysadmin@coyote4.invalid",
        help="System administrator contact email",
    )
    system_admin.add_argument(
        "--system-admin-password",
        help="Temporary system administrator password; omit to generate one",
    )
    parser.add_argument(
        "--rbac-dir",
        default=str(RBAC_CATALOG_DIR),
        help="Core permission and role catalog directory",
    )
    parser.add_argument(
        "--reference-dir",
        default=str(REFERENCE_CATALOG_DIR),
        help="Bundled application catalog directory; Atlas supplies reference datasets",
    )
    for module in ("users", "application", "knowledgebase"):
        parser.add_argument(f"--skip-{module}", action="store_true")
    return parser.parse_args()


def _fail_if_placeholder_values(args: argparse.Namespace) -> None:
    """Reject string options containing the deployment placeholder ``change_me``.

    Args:
        args: Parsed options to scan case-insensitively; non-string values are ignored.

    Raises:
        SystemExit: At least one option contains the placeholder; only option names
            are included in the error.
    """
    fields = [
        key
        for key, value in vars(args).items()
        if isinstance(value, str) and "change_me" in value.lower()
    ]
    if fields:
        raise SystemExit(
            "Refusing bootstrap because placeholder values were supplied for: "
            + ", ".join(sorted(fields))
        )


def _deployment_is_initialized(db, collection_names: tuple[str, ...]) -> bool:
    """Return whether governance data exists in the target database."""
    return any(db[name].count_documents({}, limit=1) > 0 for name in collection_names)


def _superuser_exists(db, users_collection: str) -> bool:
    """Return whether the target database already has a superuser."""
    return db[users_collection].count_documents({"roles": "superuser"}, limit=1) > 0


def _prepare_initial_credentials(args: argparse.Namespace) -> list[tuple[str, str]]:
    """Set fixed initial logins and generate independent temporary passwords when omitted.

    Args:
        args: Mutable bootstrap options, including optional passwords and contact emails.

    Returns:
        Login/password pairs generated in this invocation, to display only after
        account insertion succeeds. Supplied passwords are never included.

    Raises:
        SystemExit: Contact emails or temporary passwords collide, or a password is too short.
    """
    args.superuser_username = SUPERUSER_USERNAME
    args.system_admin_username = SYSADMIN_USERNAME
    if args.superuser_email.strip().lower() == args.system_admin_email.strip().lower():
        raise SystemExit("Use distinct email addresses for the two bootstrap accounts")
    generated = []
    for field, username in (
        ("superuser_password", SUPERUSER_USERNAME),
        ("system_admin_password", SYSADMIN_USERNAME),
    ):
        if not getattr(args, field):
            password = secrets.token_urlsafe(18)
            setattr(args, field, password)
            generated.append((username, password))
        if len(getattr(args, field)) < 12:
            raise SystemExit("Temporary passwords must contain at least 12 characters")
    if args.superuser_password == args.system_admin_password:
        raise SystemExit("Use different temporary passwords for the two bootstrap accounts")
    return generated


def _print_initial_credentials(credentials: list[tuple[str, str]]) -> None:
    """Display newly generated credentials once, after successful account creation.

    Args:
        credentials: Generated login/password pairs, empty when passwords were supplied.
    """
    if not credentials:
        return
    print("\nInitial local accounts - temporary passwords")
    print("-" * 72)
    for username, password in credentials:
        print(f"  {username:<24} {password}")
    print("-" * 72)
    print("Change each password at first sign-in. Store this output privately.\n", flush=True)


def _resolve_directory(value: str, *, label: str) -> Path:
    """Expand and resolve a seed directory, rejecting missing or non-directory paths.

    Args:
        value: Directory path, optionally containing a home-directory prefix.
        label: Operator-facing name used in the failure message.

    Returns:
        Absolute, resolved directory path.

    Raises:
        SystemExit: The resolved path is not a directory.
    """
    path = Path(value).expanduser().resolve()
    if not path.is_dir():
        raise SystemExit(f"{label} directory was not found: {path}")
    return path


def _make_bootstrap_user(args: argparse.Namespace, *, actor: str) -> dict:
    """Build a validated local bootstrap user with a hashed password.

    Args:
        args: Options containing username, email, role_id, and plaintext password.
        actor: Identity recorded in creation and update audit fields.

    Returns:
        Normalized user document with lowercase identifiers, the selected role,
        current UTC timestamps, and a required password change.

    Raises:
        pydantic.ValidationError: The user does not satisfy the collection contract.
    """
    username = str(args.username).strip().lower()
    email = str(args.email).strip().lower()
    role_id = str(args.role_id).strip().lower()
    full_name = " ".join(part.capitalize() for part in username.split(".")) or username
    now_utc = datetime.now(timezone.utc)
    return normalize_collection_document(
        "users",
        {
            "email": email,
            "username": username,
            "fullname": full_name,
            "firstname": full_name.split(" ")[0],
            "lastname": " ".join(full_name.split(" ")[1:]),
            "job_title": "Center Bootstrap User",
            "auth_type": ["local"],
            "password": generate_password_hash(args.password, method="pbkdf2:sha256"),
            "roles": [role_id],
            "system_managed": True,
            "is_active": True,
            "must_change_password": True,
            "environments": ["production", "development", "testing", "validation"],
            "asp_groups": [],
            "asp_ids": [],
            "created_by": actor,
            "created_on": now_utc,
            "updated_by": actor,
            "updated_on": now_utc,
        },
    )


def _initialize_governance(
    db,
    *,
    seed: dict[str, list[dict]],
    user_document: dict,
    system_admin_document: dict,
    users_collection: str,
    roles_collection: str,
    permissions_collection: str,
    context,
) -> str:
    """Populate empty governance collections with RBAC and two distinct initial accounts.

    Args:
        db: Identity MongoDB database receiving governance records.
        seed: Seed mapping containing permissions and roles document lists.
        user_document: Validated first-user document with at least one assigned role.
        system_admin_document: Validated named system-administrator document.
        users_collection: Physical user collection name.
        roles_collection: Physical role collection name.
        permissions_collection: Physical permission collection name.
        context: Explicit deployment audit destination.

    Returns:
        ``skipped`` when governance data and a superuser already exist, or ``loaded``
        after inserting permissions, roles, and both initial accounts.

    Raises:
        SystemExit: Governance is partially populated without a superuser, or the
            user's first role is absent from the seed catalog.
        pymongo.errors.PyMongoError: Governance reads or writes fail.

    Notes:
        Verifies governance indexes, then commits permissions, roles, and both accounts
        in one identity-database transaction. Concurrent initialization cannot create
        duplicate role or user identifiers.
    """
    collection_names = (users_collection, roles_collection, permissions_collection)
    if _deployment_is_initialized(db, collection_names):
        if _superuser_exists(db, users_collection):
            return "skipped"
        raise SystemExit(
            "Governance collections are partially initialized but no superuser exists. "
            "Inspect the database before retrying; bootstrap will not overwrite it."
        )

    if user_document["username"] == system_admin_document["username"]:
        raise SystemExit("Superuser and system administrator must be different accounts")
    if user_document["roles"] != ["superuser"] or system_admin_document["roles"] != ["sys_admin"]:
        raise SystemExit("Bootstrap requires exactly one superuser and one system administrator")
    role_ids = {str(document.get("role_id") or "").lower() for document in seed["roles"]}
    if "sys_admin" not in role_ids:
        raise SystemExit("The bundled system administrator role is missing")
    assigned_role = str(user_document["roles"][0]).lower()
    if assigned_role not in role_ids:
        raise SystemExit(
            f"Bootstrap role '{assigned_role}' is not present in the bundled RBAC catalog."
        )

    from coyote_mongo.repositories.audit_outbox import enqueue_audit
    from coyote_mongo.transactions import run_transaction

    def initialize(session):
        """Commit both accounts and their permission definitions together."""
        if any(db[name].count_documents({}, limit=1, session=session) for name in collection_names):
            raise SystemExit("Governance changed during bootstrap; no records were overwritten")
        db[permissions_collection].insert_many(seed["permissions"], ordered=True, session=session)
        db[roles_collection].insert_many(seed["roles"], ordered=True, session=session)
        db[users_collection].insert_many([user_document, system_admin_document], session=session)
        enqueue_audit(
            db,
            session,
            context=context,
            event_type="identity.bootstrapped",
            resource_type="identity",
            resource_id="bootstrap",
            actor="system",
            metadata={
                "accounts": 2,
                "permissions": len(seed["permissions"]),
                "roles": len(seed["roles"]),
            },
        )

    from coyote_mongo.index_management import inspect_indexes
    from coyote_mongo.repositories.permissions import PermissionsRepository
    from coyote_mongo.repositories.roles import RolesRepository
    from coyote_mongo.repositories.users import UsersRepository

    adapter = SimpleNamespace(
        users_collection=db[users_collection],
        roles_collection=db[roles_collection],
        permissions_collection=db[permissions_collection],
    )
    adapter.iter_repositories = lambda: (
        ("users", UsersRepository(adapter)),
        ("roles", RolesRepository(adapter)),
        ("permissions", PermissionsRepository(adapter)),
    )
    indexes = inspect_indexes(adapter, include_security=False)
    if any(entry["state"] != "present" for entry in indexes.entries()):
        raise SystemExit(
            "Governance indexes are incomplete. Run install.sh indexes apply before bootstrap."
        )
    run_transaction(db.client, initialize)
    return "loaded"


def _install_initial_data(databases: dict, seed: dict, args: argparse.Namespace) -> None:
    """Install selected packaged modules only after this invocation created the accounts.

    Args:
        databases: Explicit primary, identity and knowledgebase database handles.
        seed: Validated documents attributed to the system actor.
        args: Initial installation module skip flags.
    """
    from coyote_api.bootstrap.references import reference_bundle
    from coyote_api.config.backend import audit_context_from_runtime
    from coyote_mongo.repositories.deployment_data import DeploymentDataRepository

    repository = DeploymentDataRepository(
        databases["primary"],
        databases["knowledgebase"],
        databases["identity"],
        context=audit_context_from_runtime(os.environ),
    )
    for module in ("application", "knowledgebase"):
        if not getattr(args, f"skip_{module}", False):
            results = repository.install(
                seed,
                scope=module,
                actor="system",
                **(
                    {"reference_metadata": reference_bundle().plan().model_dump(mode="json")}
                    if module == "knowledgebase"
                    else {}
                ),
            )
            for name, status in results.items():
                print(f"[{status}] {name}")


def main() -> int:
    """Install the selected default modules once on a fresh deployment.

    Returns:
        Zero after installation or after preserving an existing deployment.

    Raises:
        SystemExit: Inputs conflict, the target is partial, or a dependency was skipped.
        ValueError: Seed validation, namespace checks or database operations fail.

    Notes:
        Only the invocation that creates initial governance may seed without API login.
        Once accounts exist, later additions and repairs use install.sh data.
    """
    from coyote_mongo.connections import MongoConnections

    from deploy.installer.checks import has_documents, installation_state

    args = parse_args()
    _fail_if_placeholder_values(args)
    if getattr(args, "skip_users", False) and not all(
        getattr(args, f"skip_{module}", False) for module in ("application", "knowledgebase")
    ):
        raise SystemExit("--skip-users requires skipping application and knowledgebase data")
    config = {
        **os.environ,
        "COYOTE4_MONGO_URI": args.mongo_uri or "",
        "IDENTITY_MONGO_URI": args.identity_mongo_uri or args.mongo_uri or "",
        "COYOTE4_DB": args.db,
        "IDENTITY_DB": args.identity_db,
    }
    from coyote_api.config.extensions import validate_runtime_extensions

    validate_runtime_extensions(config)
    connections = MongoConnections(config, client_factory=MongoClient)
    try:
        databases = connections.databases
        primary, identity = databases["primary"], databases["identity"]
        state = installation_state(primary, identity)
        if state == "existing":
            print(
                "[skipped] Existing deployment; use install.sh data for authenticated additions or repairs."
            )
            return 0
        if getattr(args, "skip_users", False):
            print("[skipped] Initial users and deployment data were disabled.")
            return 0
        generated_credentials = _prepare_initial_credentials(args)
        _fail_if_placeholder_values(args)
        seed = build_seed_documents(
            rbac_dir=_resolve_directory(args.rbac_dir, label="RBAC seed"),
            reference_dir=_resolve_directory(args.reference_dir, label="Reference seed"),
            actor="system",
            include_knowledgebase=not getattr(args, "skip_knowledgebase", False),
        )
        if not getattr(args, "skip_knowledgebase", False):
            from coyote_api.bootstrap.references import reference_bundle

            seed["vep_diagrams"] = reference_bundle().load_diagrams()
        if has_documents(primary) or has_documents(identity, allow_index_receipts=True):
            raise SystemExit(
                "Target changed during installation; no bootstrap writes were performed"
            )
        mapping = load_collection_section("identity")
        from coyote_api.config.backend import audit_context_from_runtime

        governance = _initialize_governance(
            identity,
            context=audit_context_from_runtime(config),
            seed=seed,
            user_document=_make_bootstrap_user(
                argparse.Namespace(
                    username=args.superuser_username,
                    email=args.superuser_email,
                    password=args.superuser_password,
                    role_id="superuser",
                ),
                actor="system",
            ),
            system_admin_document=_make_bootstrap_user(
                argparse.Namespace(
                    username=args.system_admin_username,
                    email=args.system_admin_email,
                    password=args.system_admin_password,
                    role_id="sys_admin",
                ),
                actor="system",
            ),
            users_collection=mapping["users_collection"],
            roles_collection=mapping["roles_collection"],
            permissions_collection=mapping["permissions_collection"],
        )
        print(f"[{governance}] governance: permissions, roles, superuser and system administrator")
        if governance == "loaded":
            _print_initial_credentials(generated_credentials)
            audit_environment = {
                "IDENTITY_DB": args.identity_db,
                "IDENTITY_MONGO_URI": config["IDENTITY_MONGO_URI"],
            }
            previous_environment = {key: os.environ.get(key) for key in audit_environment}
            try:
                os.environ.update(audit_environment)
                _install_initial_data(databases, seed, args)
            except Exception:
                print(
                    "Initial accounts exist. Complete missing modules through install.sh data "
                    "after starting the API.",
                    file=sys.stderr,
                )
                raise
            finally:
                for key, value in previous_environment.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
    finally:
        connections.close()
    print("[ok] Initial installation completed; change temporary passwords at first sign-in.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
