# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Explicit MongoDB index inspection and maintenance operations."""

from __future__ import annotations

import logging
from copy import copy
from dataclasses import asdict, dataclass, field
from typing import Any

from pymongo import IndexModel
from pymongo.errors import OperationFailure, PyMongoError

from coyote_mongo.repositories.anno_vep import VEP_IDENTITY_FIELDS, VEP_IDENTITY_INDEX
from coyote_mongo.security_indexes import security_index_contracts

INDEX_STATES = ("present", "missing", "building", "conflict")


@dataclass(frozen=True)
class IndexContract:
    """Describe the expected keys and options alongside the observed build state."""

    repository: str
    collection: str
    name: str
    keys: tuple[tuple[str, int], ...]
    options: dict[str, Any]
    state: str


RETIRED_INDEXES: dict[str, tuple[str, ...]] = {
    "anno_vep": ("simple_id_hash_1_vep_version_1",),
    "roles": ("role_id_active_1",),
    "notifications": ("created_on_-1",),
    "permissions": ("permission_id_active_1",),
    "aspc": ("aspc_id_1", "asp_diagnosis_environment_unique"),
    "asp": ("asp_id_1",),
    "isgl": ("isgl_id_1", "assays_1"),
}


@dataclass
class _CollectionIndexes:
    """One collection's server inventory and its missing definitions for this inspection."""

    collection: Any
    existing: dict[str, dict]
    building: set[str] = field(default_factory=set)
    missing: dict[str, IndexModel] = field(default_factory=dict)

    @classmethod
    def inspect(cls, collection: Any) -> _CollectionIndexes:
        """List indexes on the primary, distinguishing unfinished builds from usable indexes."""
        inventory = cls(collection, {})
        command = {"listIndexes": collection.name, "cursor": {}, "includeBuildUUIDs": True}
        try:
            with collection.database.cursor_command(command) as cursor:
                for item in cursor:
                    spec = item.get("spec", item)
                    inventory.existing[spec["name"]] = spec
                    if "buildUUID" in item:
                        inventory.building.add(spec["name"])
        except OperationFailure as error:
            if error.code != 26:  # NamespaceNotFound is normal on first install.
                raise
        return inventory


class IndexPlan:
    """A single inspection of the selected databases, with the exact targets for index creation."""

    def __init__(self, collection_name: str | None = None, database: Any = None) -> None:
        self.collection_name = collection_name
        self._database = database
        self.contracts: list[IndexContract] = []
        self.blockers: list[dict[str, Any]] = []
        self._collections: dict[tuple[int, str], _CollectionIndexes] = {}

    def selects(self, collection: Any) -> bool:
        """Match one physical collection within the selected database service."""
        if self.collection_name is None:
            return True
        return self.collection_name == collection.name and (
            self._database is None
            or (
                self._database.client is collection.database.client
                and self._database.name == collection.database.name
            )
        )

    def validate_target(self) -> None:
        if self.collection_name is None:
            return
        if not self._collections:
            raise ValueError(
                f"No managed indexes for collection {self.collection_name!r} in the selected scope"
            )
        if len(self._collections) > 1:
            raise ValueError(
                f"Ambiguous collection {self.collection_name!r}. Qualify the name with its service, for example primary.{self.collection_name}."
            )

    def inventory(self, collection: Any) -> _CollectionIndexes:
        """Read index metadata once per client and fully qualified collection name."""
        key = (id(collection.database.client), collection.full_name)
        if key not in self._collections:
            self._collections[key] = _CollectionIndexes.inspect(collection)
        return self._collections[key]

    def entries(self) -> list[dict[str, Any]]:
        """Return serializable contract states and any obsolete unique indexes blocking startup."""
        return [asdict(contract) for contract in self.contracts] + self.blockers

    def needs_build(self) -> bool:
        """Allow new builds once required definitions are free of conflicts and active builds."""
        return any(target.missing for target in self._collections.values()) and not any(
            contract.state in {"building", "conflict"} for contract in self.contracts
        )

    def create_missing(self) -> None:
        """Submit one build per affected collection, keeping keys and all declared options."""
        if not self.needs_build():
            return
        for target in self._collections.values():
            if target.missing:
                names = ", ".join(target.missing)
                logging.getLogger(__name__).info(
                    "Building indexes on %s: %s", target.collection.full_name, names
                )
                try:
                    target.collection.create_indexes(list(target.missing.values()))
                except PyMongoError as exc:
                    code = getattr(exc, "code", None)
                    hint = (
                        " The MongoDB account needs createIndex on this collection."
                        if code == 13
                        else ""
                    )
                    raise RuntimeError(
                        f"Index build failed on {target.collection.full_name} ({names}): "
                        f"{type(exc).__name__} (code {code}).{hint}"
                    ) from None


class _ContractCollection:
    """Record create-index calls while exposing the current index inventory."""

    def __init__(self, collection: Any, repository: str, plan: IndexPlan):
        """Bind a collection for read-only index contract recording.

        Args:
            collection: Live collection whose index inventory is inspected.
            repository: Repository label attached to recorded contracts.
            plan: Shared snapshot for this inspection.
        """
        self._collection = collection
        self.repository = repository
        self.name = collection.name
        self._plan = plan

    def list_indexes(self):
        """Iterate the collection's captured index definitions."""
        if not self._plan.selects(self._collection):
            return iter(())
        return iter(self._plan.inventory(self._collection).existing.values())

    def create_index(self, keys, *, name: str, **options):
        """Record an expected index and compare it with the live named index.

        Args:
            keys: Ordered field and integer-direction pairs.
            name: Expected index name.
            **options: Index options; only semantic options affect comparison.

        Returns:
            The supplied index name, without creating or changing a database index.

        Notes:
            Appends a contract with the observed index state.
        """
        if not self._plan.selects(self._collection):
            return name
        inventory = self._plan.inventory(self._collection)
        existing = inventory.existing.get(name)
        expected_keys = tuple((str(field), int(direction)) for field, direction in keys)
        expected_options = _semantic_options(options)
        state = "missing"
        if existing is not None:
            state = (
                "present"
                if tuple(existing["key"].items()) == expected_keys
                and _semantic_options(existing) == expected_options
                else "conflict"
            )
            if state == "present" and name in inventory.building:
                state = "building"
        elif any(
            tuple(index["key"].items()) == expected_keys
            and _semantic_options(index) == expected_options
            for index in inventory.existing.values()
        ):
            # MongoDB rejects creating an equivalent index under a second name.
            state = "conflict"
        else:
            inventory.missing[name] = IndexModel(list(expected_keys), name=name, **options)
        self._plan.contracts.append(
            IndexContract(
                repository=self.repository,
                collection=self.name,
                name=name,
                keys=expected_keys,
                options=expected_options,
                state=state,
            )
        )
        return name


class _ContractAdapter:
    """Intercept secondary collection handles used by repository index definitions."""

    def __init__(self, adapter: Any, repository: str, plan: IndexPlan):
        """Bind read-only index recording for secondary collections.

        Args:
            adapter: Live adapter supplying repository collection handles.
            repository: Repository label included in each recorded contract.
            plan: Inspection shared by primary and secondary collection handles.
        """
        self._adapter = adapter
        self._repository = repository
        self._plan = plan
        self._collections: dict[str, _ContractCollection] = {}

    def __getattr__(self, name: str):
        """Wrap collection handles while forwarding other adapter configuration.

        Args:
            name: Adapter attribute requested by the repository.

        Returns:
            A read-only index recorder for collection handles, or the original value.
        """
        value = getattr(self._adapter, name)
        if not name.endswith("_collection"):
            return value
        if name not in self._collections:
            self._collections[name] = _ContractCollection(value, self._repository, self._plan)
        return self._collections[name]


def _target_plan(adapter: Any, collection_name: str | None) -> IndexPlan:
    """Resolve a service-qualified collection against the configured database handle."""
    service, dot, name = (collection_name or "").partition(".")
    services = {
        "primary": "coyote_db",
        "identity": "identity_db",
        "bam": "bam_db",
        "knowledgebase": "knowledgebase_db",
    }
    if dot and service in services:
        return IndexPlan(name, getattr(adapter, services[service]))
    return IndexPlan(collection_name)


def _legacy_vep_index(spec: dict) -> bool:
    return bool(spec.get("unique")) and set(spec["key"]) == {"simple_id_hash", "vep_version"}


def inspect_indexes(
    adapter: Any, *, include_security: bool = True, collection_name: str | None = None
) -> IndexPlan:
    """Compare selected repository contracts with existing indexes without writes.

    Args:
        adapter: Adapter exposing the repositories selected for inspection.
        include_security: Include identity/security contracts; disable for knowledgebase-only plans.
        collection_name: Physical collection name, optionally prefixed by its logical database service.

    Returns:
        Index definitions and the bound collection handles needed to build missing indexes.
    """
    plan = _target_plan(adapter, collection_name)
    for repository_name, repository in adapter.iter_repositories():
        original = repository.get_collection()
        inspection_repository = copy(repository)
        inspection_repository.set_collection(_ContractCollection(original, repository_name, plan))
        if hasattr(repository, "adapter"):
            inspection_repository.adapter = _ContractAdapter(
                repository.adapter, repository_name, plan
            )
        inspection_repository.ensure_indexes()
        if repository_name == "anno_vep" and plan.selects(original):
            for name, index in plan.inventory(original).existing.items():
                if _legacy_vep_index(index):
                    plan.blockers.append(
                        {
                            "repository": repository_name,
                            "collection": original.name,
                            "name": name,
                            "keys": tuple(index["key"].items()),
                            "options": _semantic_options(index),
                            "state": "conflict",
                            "reason": (
                                "The old unique index prevents storing the allele in two genome builds. "
                                f"Verify {VEP_IDENTITY_INDEX} is present, then use "
                                f"install.sh indexes retire with the same profile, --collection "
                                f"primary.{original.name}, --index and --confirm-index-name."
                            ),
                        }
                    )
    for contract in security_index_contracts(adapter.app.config) if include_security else ():
        database = adapter.identity_db if contract.database == "identity" else adapter.coyote_db
        recorder = _ContractCollection(database[contract.collection], "security", plan)
        recorder.create_index(list(contract.fields), name=contract.name, **contract.options)
    plan.validate_target()
    return plan


def build_index_plan(adapter: Any, *, include_security: bool = True) -> list[dict[str, Any]]:
    """Describe required indexes without modifying any selected database."""
    return inspect_indexes(adapter, include_security=include_security).entries()


def _semantic_options(options: dict[str, Any]) -> dict[str, Any]:
    """Keep options that alter index behavior and ignore driver command options."""
    meaningful = ("expireAfterSeconds", "partialFilterExpression", "collation")
    result = {key: options[key] for key in meaningful if key in options}
    result.update({key: True for key in ("unique", "sparse", "hidden") if options.get(key)})
    return result


def known_retired_indexes(
    adapter: Any, inspection: IndexPlan | None = None
) -> list[dict[str, str]]:
    """Return obsolete indexes that are still present and require explicit retirement."""
    found: list[dict[str, str]] = []
    if inspection is None:
        inspection = IndexPlan()
    repositories = dict(adapter.iter_repositories())
    for repository_name, names in RETIRED_INDEXES.items():
        repository = repositories.get(repository_name)
        if repository is None:
            continue
        collection = repository.get_collection()
        if not inspection.selects(collection):
            continue
        existing = inspection.inventory(collection).existing
        for name in names:
            if name in existing:
                found.append(
                    {"repository": repository_name, "collection": collection.name, "name": name}
                )
    return found


def retire_index(
    adapter: Any, *, collection_name: str, index_name: str, repository_name: str | None = None
) -> None:
    """Drop one exact non-system index after caller-side confirmation."""
    if index_name == "_id_":
        raise ValueError("The MongoDB _id index cannot be retired")
    selection = _target_plan(adapter, collection_name)
    matches = [
        (name, repository.get_collection())
        for name, repository in adapter.iter_repositories()
        if selection.selects(repository.get_collection())
        and (repository_name is None or name == repository_name)
    ]
    if not matches:
        raise ValueError(f"Unknown managed collection: {collection_name}")
    if len(matches) > 1:
        raise ValueError("Collection name is ambiguous; specify --repository from the index plan")
    repository, collection = matches[0]
    inventory = selection.inventory(collection)
    if index_name not in inventory.existing:
        raise ValueError(f"Index {index_name!r} does not exist on {collection_name!r}")
    if repository == "anno_vep":
        if index_name == VEP_IDENTITY_INDEX:
            raise ValueError(f"The current VEP identity index {VEP_IDENTITY_INDEX} is required")
        old = inventory.existing[index_name]
        old_identity = _legacy_vep_index(old)
        if index_name in RETIRED_INDEXES["anno_vep"] and (
            tuple(old["key"].items()) != VEP_IDENTITY_FIELDS[1:]
            or _semantic_options(old) != {"unique": True}
        ):
            raise ValueError(f"Index {index_name!r} differs from the legacy VEP definition")
        if old_identity:
            replacement = inventory.existing.get(VEP_IDENTITY_INDEX, {})
            if (
                tuple(replacement.get("key", {}).items()) != VEP_IDENTITY_FIELDS
                or _semantic_options(replacement) != {"unique": True}
                or VEP_IDENTITY_INDEX in inventory.building
                or index_name in inventory.building
            ):
                raise ValueError(
                    f"Retirement requires the completed unique {VEP_IDENTITY_INDEX} on "
                    f"{collection.full_name}. Inspect its status before retrying."
                )
    collection.drop_index(index_name)
