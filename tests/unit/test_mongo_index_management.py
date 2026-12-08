"""Tests for explicit MongoDB index planning and retirement."""

import logging
from collections import Counter
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import mongomock
import pytest
from coyote_mongo.config.collections import load_collection_mapping
from coyote_mongo.index_management import build_index_plan, inspect_indexes, retire_index
from coyote_mongo.knowledgebase.oncokb_public_cache import OncoKbPublicCacheRepository
from coyote_mongo.repositories.anno_vep import AnnoVepRepository
from coyote_mongo.repositories.query_rules import QueryRuleRepository
from coyote_mongo.runtime_adapter import MongoAdapter
from coyote_mongo.security_indexes import ensure_security_indexes
from pymongo.errors import DuplicateKeyError, OperationFailure, WriteConcernError

from scripts.database import manage_mongo_indexes
from tests.fixtures.mongo_settings import audit_context, mongo_runtime
from tests.support.mongo_indexes import (
    FakeCollection,
    FakeRepository,
    adapter_for,
    mongo_index_cursor,  # noqa: F401
)

pytestmark = pytest.mark.usefixtures("mongo_index_cursor")


class FakeDatabase(dict):
    """Expose a collection inventory without any database write methods."""

    def __missing__(self, name):
        self[name] = FakeCollection(name, [])
        return self[name]

    def list_collection_names(self):
        return list(self)


@pytest.fixture
def batches(monkeypatch):
    """Record batch requests and retain index options mongomock's batch API discards."""
    calls = []

    def create_indexes(collection, models):
        names = []
        for model in models:
            spec = dict(model.document)
            keys = list(spec.pop("key").items())
            names.append(collection.create_index(keys, **spec))
        calls.append((collection.full_name, names))
        return names

    monkeypatch.setattr(mongomock.Collection, "create_indexes", create_indexes)
    return calls


def test_index_plan_reports_present_and_missing_contracts():
    collection = FakeCollection(
        "samples", [{"name": "sample_id_1", "key": {"sample_id": 1}, "unique": True}]
    )
    adapter = adapter_for(FakeRepository(collection))
    plan = build_index_plan(adapter)

    assert [(entry["name"], entry["state"]) for entry in plan[:2]] == [
        ("sample_id_1", "present"),
        ("updated_on_desc_1", "missing"),
    ]
    assert "ttl_api_session_expiry" in {entry["name"] for entry in plan}
    assert {"idx_service_tokens_hash", "idx_service_tokens_id"} <= {entry["name"] for entry in plan}
    assert collection.index_reads == 1
    assert adapter.identity_db["audit_events"].index_reads == 1


def test_index_plan_reports_option_conflicts():
    collection = FakeCollection(
        "samples",
        [{"name": "sample_id_1", "key": {"sample_id": 1}, "unique": False}],
    )

    plan = build_index_plan(adapter_for(FakeRepository(collection)))

    assert plan[0]["state"] == "conflict"


def test_index_created_by_another_deployment_must_finish_before_readiness():
    collection = FakeCollection(
        "samples",
        [
            {
                "spec": {"name": "sample_id_1", "key": {"sample_id": 1}, "unique": True},
                "buildUUID": "synthetic-build",
            }
        ],
    )
    inspection = inspect_indexes(adapter_for(FakeRepository(collection)), include_security=False)
    assert [entry["state"] for entry in inspection.entries()] == ["building", "missing"]
    assert not inspection.needs_build()


def test_first_install_accepts_an_absent_collection_but_inspection_requires_permission():
    collection = FakeCollection("samples", [])
    adapter = adapter_for(FakeRepository(collection))
    collection.database.cursor_command = Mock(side_effect=OperationFailure("not created", code=26))
    assert all(
        item["state"] == "missing" for item in build_index_plan(adapter, include_security=False)
    )
    collection.database.cursor_command.side_effect = OperationFailure("not authorized", code=13)
    with pytest.raises(OperationFailure) as error:
        inspect_indexes(adapter, include_security=False)
    assert error.value.code == 13


def test_equal_database_names_on_separate_connections_have_independent_inventories():
    first = mongomock.MongoClient().test.samples
    second = mongomock.MongoClient().test.samples
    first.create_index("sample_id", unique=True, name="sample_id_1")
    adapter = SimpleNamespace(
        iter_repositories=lambda: [
            ("primary", FakeRepository(first)),
            ("secondary", FakeRepository(second)),
        ]
    )
    plan = build_index_plan(adapter, include_security=False)
    assert {
        item["repository"]: item["state"] for item in plan if item["name"] == "sample_id_1"
    } == {
        "primary": "present",
        "secondary": "missing",
    }


@pytest.mark.parametrize("existing", [False, True])
def test_query_rule_index_plan_preserves_existing_index_names(existing):
    """Inspect all query-rule indexes without writes or renaming deployed indexes."""
    import mongomock

    collection = mongomock.MongoClient().application.query_rule_sets
    repository = QueryRuleRepository(
        SimpleNamespace(
            app=mongo_runtime(),
            query_rule_sets_collection=collection,
            query_rule_revisions_collection=collection.database.query_rule_revisions,
        )
    )
    repository.ensure_indexes()
    indexes = list(collection.list_indexes())
    readonly = FakeCollection("query_rule_sets", indexes if existing else [])
    repository.set_collection(readonly)

    plan = build_index_plan(adapter_for(repository))

    assert [(item["name"], item["state"]) for item in plan[:3]] == [
        ("query_rule_scope_version", "present" if existing else "missing"),
        ("query_rule_published_scope", "present" if existing else "missing"),
        (
            "status_1_scope.assay_group_1_scope.analysis_1_scope.intent_1",
            "present" if existing else "missing",
        ),
    ]
    assert repository.get_collection() is readonly


def test_all_registered_repository_indexes_can_be_planned_without_writes():
    """Cover the complete installation plan using collections that cannot create indexes."""
    mapping = load_collection_mapping()
    adapter = MongoAdapter()
    adapter.app = SimpleNamespace(audit=audit_context(), config={"DB_COLLECTIONS_CONFIG": mapping})
    for service, attribute in (
        ("primary", "coyote_db"),
        ("identity", "identity_db"),
        ("knowledgebase", "knowledgebase_db"),
        ("bam", "bam_db"),
    ):
        setattr(
            adapter,
            attribute,
            FakeDatabase({name: FakeCollection(name, []) for name in mapping[service].values()}),
        )
    adapter.setup()
    adapter._setup_repositories(ensure_indexes=False)

    plan = build_index_plan(adapter)

    assert plan
    assert all(item["state"] == "missing" for item in plan)
    assert "query_rule_scope_version" in {item["name"] for item in plan}


def test_full_index_installation_and_rerun_preserve_records(batches):
    """Install required indexes, leave existing data intact and rebuild only a missing index."""
    adapter = MongoAdapter()
    adapter.app = SimpleNamespace(
        audit=audit_context(),
        config={"DB_COLLECTIONS_CONFIG": load_collection_mapping()},
        logger=logging.getLogger("test.index_installation"),
    )
    client = mongomock.MongoClient()
    for attribute in ("coyote_db", "identity_db", "knowledgebase_db", "bam_db"):
        setattr(adapter, attribute, client[attribute])
    adapter.setup()
    adapter._setup_repositories(ensure_indexes=False)
    adapter.brcaexchange_collection.insert_one({"id": "synthetic", "chr": "17", "pos": 1})
    # Existing reference releases need not contain GRCh38 coordinates.
    adapter.brcaexchange_collection.create_index(
        [("chr38", 1), ("pos38", 1), ("ref38", 1), ("alt38", 1)],
        name="chr38_pos38_ref38_alt38",
        sparse=True,
    )
    before = list(adapter.brcaexchange_collection.find())
    first = inspect_indexes(adapter)
    assert first.needs_build()
    first.create_missing()
    assert all(count == 1 for count in Counter(name for name, _ in batches).values())
    assert "chr38_pos38_ref38_alt38" not in dict(batches)[adapter.brcaexchange_collection.full_name]
    builds = len(batches)
    second = inspect_indexes(adapter)
    assert all(item["state"] == "present" for item in second.entries())
    second.create_missing()
    assert len(batches) == builds
    collection = adapter.knowledgebase_versions_collection
    assert list(collection.index_information()["status_source"]["key"]) == [
        ("status", 1),
        ("source", 1),
    ]
    collection.drop_index("status_source")
    inspect_indexes(adapter).create_missing()
    assert batches[builds:] == [(collection.full_name, ["status_source"])]
    assert list(adapter.brcaexchange_collection.find()) == before


@pytest.fixture
def index_command(monkeypatch):
    client = mongomock.MongoClient()
    monkeypatch.setattr(client.admin, "command", Mock(return_value={"setName": "synthetic-rs"}))

    def receipts():
        return [row["event"] for row in client.identity.audit_outbox.find().sort("_id", 1)]

    collection = client.primary.anno_vep
    ensure_security_indexes(
        primary_db=client.primary,
        identity_db=client.identity,
        config={},
        logger=logging.getLogger("test.index_command"),
    )
    repo = AnnoVepRepository(SimpleNamespace(app=mongo_runtime(), anno_vep_collection=collection))
    adapter = SimpleNamespace(
        iter_repositories=lambda: [("anno_vep", repo)],
        close=Mock(),
        coyote_db=client.primary,
        identity_db=client.identity,
        app=SimpleNamespace(audit=audit_context(), config={}),
    )
    monkeypatch.setattr(manage_mongo_indexes, "_adapter", lambda scope: adapter)

    def run(*flags, action="apply"):
        monkeypatch.setattr("sys.argv", ["indexes", action, *flags])
        return manage_mongo_indexes.main()

    return collection, run, receipts


@pytest.mark.parametrize("phase", ["started", "completed"])
def test_uncertain_audit_acknowledgement_never_starts_or_repeats_a_build(
    index_command, batches, monkeypatch, phase
):
    collection, run, receipts = index_command
    insert = mongomock.Collection.insert_one

    def lose_acknowledgement(queue, document, **options):
        result = insert(queue, document, **options)
        if queue.full_name == "identity.audit_outbox":
            assert queue.write_concern.document == {"w": "majority", "j": True}
            if document["event"]["event_type"] == f"maintenance.{phase}":
                raise WriteConcernError("synthetic acknowledgement failure", code=64)
        return result

    with monkeypatch.context() as interrupted:
        interrupted.setattr(mongomock.Collection, "insert_one", lose_acknowledgement)
        with pytest.raises(WriteConcernError) as error:
            run("--collection", "primary.anno_vep")
    assert f"maintenance.{phase}" in error.value.__notes__[0]
    assert len(batches) == (0 if phase == "started" else 1)
    assert receipts()[-1]["event_type"] == f"maintenance.{phase}"
    assert run("--collection", "primary.anno_vep") == 0
    assert [name for name, _ in batches] == [collection.full_name]


def test_standalone_audit_database_blocks_index_apply(index_command, batches):
    collection, run, receipts = index_command
    collection.database.client.admin.command.return_value = {"ok": 1, "isWritablePrimary": True}
    with pytest.raises(RuntimeError, match="replica set"):
        run("--collection", "primary.anno_vep")
    assert batches == []
    assert receipts() == []


@pytest.mark.parametrize("flags", [[], ["--summary"]])
def test_index_apply_requires_verified_builds_in_both_output_modes(
    index_command, monkeypatch, flags
):
    collection, run, receipts = index_command
    monkeypatch.setattr(collection, "create_indexes", lambda models: [])
    assert run(*flags) == 1
    assert [event["outcome"] for event in receipts()] == ["pending", "failure"]
    assert receipts()[0]["resource"]["id"] == receipts()[1]["resource"]["id"]


@pytest.mark.parametrize("alternate_name", [False, True])
def test_conflicting_indexes_block_other_builds_before_audited_writes(
    index_command, batches, alternate_name
):
    collection, run, receipts = index_command
    name = "csq_feature_1_vep_version_1"
    keys = [("CSQ.Feature", 1), ("vep_version", 1)]
    collection.create_index(
        keys if alternate_name else "other", name="existing" if alternate_name else name
    )
    assert run("--summary") == 1
    assert batches == []
    assert receipts() == []


def test_vep_upgrade_builds_replacement_and_requires_explicit_retirement(
    index_command, batches, capsys
):
    collection, run, receipts = index_command
    old = collection.create_index(
        [("simple_id_hash", 1), ("vep_version", 1)], unique=True, name="legacy_unique"
    )
    evidence = {"simple_id_hash": "allele", "vep_version": "103"}
    collection.insert_one({**evidence, "genome_build": 37})
    assert run("--summary") == 1
    assert old in capsys.readouterr().out
    assert old in collection.index_information()
    assert collection.index_information()["genome_build_1_simple_id_hash_1_vep_version_1"]["unique"]
    assert (
        run(
            "--collection",
            "primary.anno_vep",
            "--index",
            old,
            "--confirm-index-name",
            old,
            action="retire",
        )
        == 0
    )
    assert run("--summary") == 0
    assert len(batches) == 1
    assert [event["outcome"] for event in receipts()] == ["pending", "success"] * 2
    assert receipts()[-1]["resource"]["type"] == f"primary.anno_vep/{old}"
    assert collection.count_documents(evidence) == 1
    collection.insert_one({**evidence, "genome_build": 38})
    with pytest.raises(DuplicateKeyError):
        collection.insert_one({**evidence, "genome_build": 37})


@pytest.mark.parametrize(
    "replacement", ["missing", "nonunique", "wrong_order", "building", "partial"]
)
def test_legacy_vep_retirement_preserves_uniqueness_until_replacement_is_usable(replacement):
    name = "genome_build_1_simple_id_hash_1_vep_version_1"
    old = "simple_id_hash_1_vep_version_1"
    old_keys = {"simple_id_hash": 1, "vep_version": 1}
    keys = (
        {**old_keys, "genome_build": 1}
        if replacement == "wrong_order"
        else {"genome_build": 1, **old_keys}
    )
    spec = {"name": name, "key": keys, "unique": replacement != "nonunique"}
    if replacement == "partial":
        spec["partialFilterExpression"] = {"genome_build": 38}
    indexes = [{"name": old, "key": old_keys, "unique": True}]
    if replacement != "missing":
        indexes.append(
            {"spec": spec, "buildUUID": "in-progress"} if replacement == "building" else spec
        )
    collection = FakeCollection("anno_vep", indexes)
    adapter = SimpleNamespace(iter_repositories=lambda: [("anno_vep", FakeRepository(collection))])
    with pytest.raises(ValueError, match="requires the completed unique"):
        retire_index(adapter, collection_name="anno_vep", index_name=old)
    assert collection.dropped == []


def test_vep_retirement_keeps_a_custom_index_using_the_obsolete_name():
    old = "simple_id_hash_1_vep_version_1"
    keys = {"simple_id_hash": 1, "vep_version": 1}
    collection = FakeCollection(
        "anno_vep",
        [
            {"name": old, "key": keys, "unique": True, "partialFilterExpression": {"site": "A"}},
            {
                "name": "genome_build_1_simple_id_hash_1_vep_version_1",
                "key": {"genome_build": 1, **keys},
                "unique": True,
            },
        ],
    )
    adapter = SimpleNamespace(iter_repositories=lambda: [("anno_vep", FakeRepository(collection))])
    with pytest.raises(ValueError, match="differs from the legacy VEP definition"):
        retire_index(adapter, collection_name="anno_vep", index_name=old)
    assert collection.dropped == []


@pytest.mark.parametrize("code", [11000, 13])
def test_failed_build_propagates_without_logging_record_values(index_command, monkeypatch, code):
    collection, run, receipts = index_command
    monkeypatch.setattr(
        collection,
        "create_indexes",
        Mock(side_effect=OperationFailure("sensitive value", code=code)),
    )
    with pytest.raises(RuntimeError, match=rf"anno_vep.*{code}") as error:
        run("--summary")
    assert "sensitive value" not in str(error.value)
    assert ("createIndex" in str(error.value)) == (code == 13)
    assert [event["outcome"] for event in receipts()] == ["pending", "failure"]


def test_retry_builds_only_the_remaining_collection(index_command, batches, monkeypatch):
    collection, run, receipts = index_command
    tokens = collection.database.client.identity.service_tokens
    tokens.drop_index("idx_service_tokens_id")
    create_indexes = mongomock.Collection.create_indexes

    def interrupt(target, models):
        if target.full_name == tokens.full_name:
            raise OperationFailure("interrupted", code=11601)
        return create_indexes(target, models)

    with monkeypatch.context() as worker:
        worker.setattr(mongomock.Collection, "create_indexes", interrupt)
        with pytest.raises(RuntimeError, match="11601"):
            run("--summary")
    assert [name for name, _ in batches] == [collection.full_name]
    assert run("--summary") == 0
    assert batches[1:] == [(tokens.full_name, ["idx_service_tokens_id"])]
    assert [event["outcome"] for event in receipts()] == [
        "pending",
        "failure",
        "pending",
        "success",
    ]


@pytest.mark.parametrize(
    ("scope", "separate_client"),
    [
        ("application", False),
        ("knowledgebase", False),
        ("all", False),
        ("application", True),
        ("knowledgebase", True),
    ],
)
def test_standalone_index_scope_isolates_database_writes(
    monkeypatch, scope, separate_client, batches
):
    """Exercise the real CLI and repository registry against isolated synthetic databases."""
    # This test checks index selection/results; journal durability has real-database coverage.
    monkeypatch.setattr(
        "coyote_mongo.repositories.maintenance_audit.audit_maintenance",
        lambda *args, **kwargs: nullcontext(),
    )

    client = mongomock.MongoClient()
    reference = mongomock.MongoClient().coyote_db if separate_client else client.knowledgebase_db

    def connect(adapter, settings, *, logger=None, cache=None):
        from coyote_mongo.runtime_adapter import MongoRuntime

        adapter.app = MongoRuntime(settings.runtime_values(), logger, settings.audit, cache)
        for attribute in ("coyote_db", "identity_db", "bam_db"):
            setattr(adapter, attribute, client[attribute])
        adapter.knowledgebase_db = reference

    monkeypatch.setattr(MongoAdapter, "connect", connect)
    monkeypatch.setattr(
        manage_mongo_indexes.runtime_settings,
        "deployment_config",
        lambda: SimpleNamespace(
            DB_COLLECTIONS_CONFIG=load_collection_mapping(),
            COYOTE4_MONGO_URI="mongodb://synthetic-mongo:27017",
            COYOTE4_DB="application",
            IDENTITY_DB="identity",
            KNOWLEDGEBASE_DB="reference",
            BAM_DB="alignments",
        ),
    )
    monkeypatch.setattr(
        "sys.argv", ["manage_mongo_indexes.py", "apply", "--summary", "--scope", scope]
    )
    assert manage_mongo_indexes.main() == 0
    assert bool(reference.list_collection_names()) == (scope != "application")
    for name in ("coyote_db", "identity_db", "bam_db"):
        assert bool(client[name].list_collection_names()) == (scope != "knowledgebase")


def test_oncokb_index_plan_only_reads_all_three_collections():
    collections = SimpleNamespace(
        app=mongo_runtime(),
        oncokb_public_collection=FakeCollection("oncokb_public", []),
        oncokb_genes_public_collection=FakeCollection("oncokb_genes_public", []),
        oncokb_cancer_genes_public_collection=FakeCollection("oncokb_cancer_genes_public", []),
    )
    repository = OncoKbPublicCacheRepository(collections)
    # FakeCollection deliberately has no create_index: any database write fails.
    plan = build_index_plan(adapter_for(repository))
    assert {item["collection"] for item in plan if item["repository"] == "samples"} == {
        "oncokb_public",
        "oncokb_genes_public",
        "oncokb_cancer_genes_public",
    }
    scoped = inspect_indexes(
        adapter_for(repository), include_security=False, collection_name="oncokb_genes_public"
    )
    assert {entry["collection"] for entry in scoped.entries()} == {"oncokb_genes_public"}
    assert collections.oncokb_public_collection.index_reads == 1
    assert collections.oncokb_genes_public_collection.index_reads == 2
    assert repository.adapter is collections
    assert repository.get_collection() is collections.oncokb_public_collection
    assert all(item["state"] == "missing" for item in plan)


def test_retire_index_requires_a_known_collection_and_exact_existing_name():
    collection = FakeCollection("samples", [{"name": "legacy_1", "key": {"legacy": 1}}])
    adapter = adapter_for(FakeRepository(collection))

    retire_index(adapter, collection_name="samples", index_name="legacy_1")
    assert collection.dropped == ["legacy_1"]

    with pytest.raises(ValueError, match="cannot be retired"):
        retire_index(adapter, collection_name="samples", index_name="_id_")
    with pytest.raises(ValueError, match="Unknown managed collection"):
        retire_index(adapter, collection_name="other", index_name="legacy_1")
    with pytest.raises(ValueError, match="does not exist"):
        retire_index(adapter, collection_name="samples", index_name="missing_1")


def test_index_retirement_rejects_ambiguous_cross_service_collection_names():
    app = FakeCollection("samples", [{"name": "legacy_1", "key": {"legacy": 1}}])
    bam = FakeCollection("samples", [{"name": "legacy_1", "key": {"legacy": 1}}])
    adapter = SimpleNamespace(
        iter_repositories=lambda: iter(
            [
                ("samples", FakeRepository(app)),
                ("bam", FakeRepository(bam)),
            ]
        )
    )
    with pytest.raises(ValueError, match="ambiguous"):
        retire_index(adapter, collection_name="samples", index_name="legacy_1")
    assert app.dropped == bam.dropped == []
    retire_index(adapter, collection_name="samples", index_name="legacy_1", repository_name="bam")
    assert app.dropped == []
    assert bam.dropped == ["legacy_1"]


def test_collection_target_selects_one_database_and_refuses_ambiguous_or_unknown_names(batches):
    client = mongomock.MongoClient()
    primary = FakeRepository(client.primary.samples)
    bam = FakeRepository(client.alignments.samples)
    adapter = SimpleNamespace(
        coyote_db=client.primary,
        bam_db=client.alignments,
        iter_repositories=lambda: [("clinical", primary), ("bam", bam)],
    )
    for target, message in [("samples", "Ambiguous"), ("unknown", "No managed indexes")]:
        with pytest.raises(ValueError, match=message):
            inspect_indexes(adapter, include_security=False, collection_name=target)
    target = inspect_indexes(adapter, include_security=False, collection_name="primary.samples")
    target.create_missing()
    assert len(batches) == 1
    assert batches[0][0] == "primary.samples"
    assert not client.alignments.list_collection_names()
    assert all(
        entry["state"] == "present"
        for entry in inspect_indexes(
            adapter, include_security=False, collection_name="primary.samples"
        ).entries()
    )


def test_scoped_apply_writes_only_the_selected_indexes_and_audits_the_target(
    index_command, batches
):
    collection, run, receipts = index_command
    assert run("--collection", "primary.anno_vep", "--summary") == 0
    assert {name for name, _ in batches} == {collection.full_name}
    assert [event["resource"]["type"] for event in receipts()] == [
        "application/primary.anno_vep"
    ] * 2
    assert run("--collection", "primary.anno_vep", "--summary") == 0
    assert len(receipts()) == 2
