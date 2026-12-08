"""Data and audit receipts are inseparable on an owned disposable MongoDB replica."""

import pytest
from coyote_mongo.repositories.mutations import write_with_audit
from coyote_mongo.transactions import run_transaction
from pymongo.errors import OperationFailure

from tests.fixtures.mongo_settings import audit_context
from tests.integration.test_ingest_job_recovery import database as _database

database = _database


def test_mutations_retain_receipts_without_copying_values(database):
    db, _, _ = database
    context = audit_context()
    created = write_with_audit(
        db.records,
        "insert_one",
        {"name": "synthetic-private", "password": "synthetic-secret"},
        context=context,
    )
    write_with_audit(
        db.records,
        "update_one",
        {"_id": created.inserted_id},
        {"$set": {"name": "synthetic-updated"}},
        context=context,
    )
    write_with_audit(db.records, "delete_one", {"_id": created.inserted_id}, context=context)
    receipts = list(db.audit_outbox.find())
    assert db.records.count_documents({}) == 0
    assert [row["event"]["metadata"]["operation"] for row in receipts] == [
        "insert_one",
        "update_one",
        "delete_one",
    ]
    assert all(row["event"]["resource"]["id"] == str(created.inserted_id) for row in receipts)
    assert "synthetic-private" not in str(receipts)
    assert "synthetic-secret" not in str(receipts)
    assert "synthetic-updated" not in str(receipts)


@pytest.mark.parametrize("outer_transaction", [False, True])
def test_unwritable_audit_aborts_data_even_when_caller_catches_failure(database, outer_transaction):
    db, _, _ = database
    db.create_collection("audit_outbox", validator={"must_never_exist": {"$exists": True}})
    context = audit_context()
    if outer_transaction:
        with db.client.start_session() as session:
            session.start_transaction()
            db.records.insert_one({"_id": "earlier-write"}, session=session)
            with pytest.raises(OperationFailure):
                write_with_audit(
                    db.records, "insert_one", {"_id": "rejected"}, context=context, session=session
                )
            assert not session.in_transaction
    else:
        with pytest.raises(OperationFailure):
            write_with_audit(db.records, "insert_one", {"_id": "rejected"}, context=context)
    assert db.records.count_documents({}) == 0
    assert db.audit_outbox.count_documents({}) == 0


def test_owning_transaction_rolls_back_all_receipts_and_records(database):
    db, _, _ = database

    def change(session):
        write_with_audit(
            db.samples, "insert_one", {"_id": "sample"}, context=audit_context(), session=session
        )
        write_with_audit(
            db.findings,
            "insert_many",
            [{"_id": "finding", "SAMPLE_ID": "sample"}],
            context=audit_context(),
            session=session,
        )
        raise ValueError("synthetic downstream validation failure")

    with pytest.raises(ValueError, match="downstream"):
        run_transaction(db.client, change)
    assert db.samples.count_documents({}) == 0
    assert db.findings.count_documents({}) == 0
    assert db.audit_outbox.count_documents({}) == 0


def test_credential_keys_and_values_never_enter_audit(database):
    db, _, _ = database
    write_with_audit(
        db.sessions,
        "insert_one",
        {"_id": "synthetic-token-hash", "csrf_token": "synthetic-csrf"},
        context=audit_context(),
        record_ids=False,
    )
    receipt = db.audit_outbox.find_one()
    assert receipt is not None
    assert "synthetic-token-hash" not in str(receipt)
    assert "synthetic-csrf" not in str(receipt)


def test_sorted_claim_receipt_names_the_claimed_record(database):
    from pymongo import ReturnDocument

    db, _, _ = database
    db.jobs.insert_many([{"_id": "later", "priority": 2}, {"_id": "first", "priority": 1}])
    row = write_with_audit(
        db.jobs,
        "find_one_and_update",
        {},
        {"$set": {"claimed": True}},
        sort=[("priority", 1)],
        return_document=ReturnDocument.AFTER,
        context=audit_context(),
    )
    assert row["_id"] == "first"
    assert db.audit_outbox.find_one()["event"]["resource"]["id"] == "first"


def test_repository_password_change_rolls_back_when_audit_is_rejected(database):
    from types import SimpleNamespace

    from coyote_mongo.repositories.users import UsersRepository

    from tests.fixtures.mongo_settings import mongo_runtime

    db, _, _ = database
    db.users.insert_one({"username": "synthetic", "password": "original-hash"})
    repository = UsersRepository(SimpleNamespace(app=mongo_runtime(), users_collection=db.users))
    db.create_collection("audit_outbox", validator={"must_never_exist": {"$exists": True}})
    with pytest.raises(OperationFailure):
        repository.update_password("synthetic", "replacement-hash")
    assert db.users.find_one()["password"] == "original-hash"


def test_session_is_not_issued_without_its_audit_receipt(database):
    from types import SimpleNamespace

    from coyote_mongo.sessions import MongoApiSessionRepository

    db, _, _ = database
    user = SimpleNamespace(username="synthetic")
    repository = MongoApiSessionRepository(
        db.sessions, user_loader=lambda _: user, ttl_seconds=60, context=audit_context()
    )
    db.create_collection("audit_outbox", validator={"must_never_exist": {"$exists": True}})
    with pytest.raises(OperationFailure):
        repository.create(user)
    assert db.sessions.count_documents({}) == 0


def test_mutation_receipt_reaches_retained_audit_exactly_once(database):
    from coyote_mongo.repositories.audit_outbox import AuditOutboxRepository

    db, _, _ = database
    context = audit_context()
    write_with_audit(db.records, "insert_one", {"_id": "synthetic"}, context=context)
    outbox = AuditOutboxRepository(db)
    assert (
        outbox.deliver(db.audit_events, environment=context.environment, route=context.route) == 1
    )
    assert (
        outbox.deliver(db.audit_events, environment=context.environment, route=context.route) == 0
    )
    assert db.audit_events.count_documents({"event_type": "database.insert_one"}) == 1
    event = db.audit_events.find_one()
    assert event["retention_class"] == "traceability"
    assert event["immutable"] is True


def test_namespace_maintenance_records_intent_and_failed_outcome(database):
    from coyote_mongo.repositories.maintenance_audit import audit_maintenance

    db, _, _ = database
    with pytest.raises(ValueError, match="synthetic"):
        with audit_maintenance(db, context=audit_context(), operation="rename", resource="records"):
            raise ValueError("synthetic private error detail")
    events = [row["event"] for row in db.audit_outbox.find().sort("_id", 1)]
    assert [row["outcome"] for row in events] == ["pending", "failure"]
    assert events[0]["resource"]["id"] == events[1]["resource"]["id"]
    assert events[1]["metadata"]["error_type"] == "ValueError"
    assert "private error detail" not in str(events)


def test_index_maintenance_while_a_separate_clinical_transaction_is_open(database):
    from coyote_mongo.repositories.maintenance_audit import audit_maintenance
    from pymongo import timeout

    db, commits, _ = database
    context = audit_context()
    db.create_collection("variants")
    db.create_collection("audit_outbox")
    db.cosmic_copy_number.insert_one({"gene_symbol": "SYNTH", "chromosome": "1"})
    with db.client.start_session() as writer, writer.start_transaction():
        write_with_audit(
            db.variants,
            "insert_many",
            [{"position": i} for i in range(32)],
            context=context,
            session=writer,
        )
        with (
            timeout(15),
            audit_maintenance(
                db, context=context, operation="apply_indexes", resource="cosmic_copy_number"
            ),
        ):
            assert db.audit_outbox.count_documents({"event.event_type": "maintenance.started"}) == 1
            db.cosmic_copy_number.create_index(
                [("gene_symbol", 1), ("chromosome", 1)], name="gene_interval"
            )
        assert "gene_interval" in db.cosmic_copy_number.index_information()
        assert commits.count == 0
        assert db.variants.count_documents({}) == 0
        receipts = list(db.audit_outbox.find().sort("_id", 1))
        assert [row["event"]["outcome"] for row in receipts] == ["pending", "success"]
        start, end = [row["event"] for row in receipts]
        assert start["resource"]["id"] == end["resource"]["id"]
        assert start["source"]["correlation_id"] == end["source"]["correlation_id"]
    assert commits.count == 1
    assert db.variants.count_documents({}) == 32
    assert db.audit_outbox.count_documents({"event.event_type": "database.insert_many"}) == 1


def test_ingest_replacement_uses_same_transaction_as_its_receipt(database):
    from coyote_mongo.repositories.ingest_gateway import IngestCollectionGateway

    db, _, _ = database
    db.records.insert_one({"_id": "synthetic", "value": "before"})
    gateway = IngestCollectionGateway(context=audit_context(), collections={"records": db.records})
    result = run_transaction(
        db.client,
        lambda session: gateway.replace_document(
            "records",
            {"_id": "synthetic"},
            {"_id": "synthetic", "value": "after"},
            upsert=False,
            session=session,
        ),
    )
    assert result.modified_count == 1
    assert db.records.find_one()["value"] == "after"
    assert db.audit_outbox.find_one()["event"]["event_type"] == "database.replace_one"


def test_reconciliation_of_retained_page_never_feeds_the_audit_outbox(database):
    """Two retained source records repeatedly cycle a one-record reconciliation page."""
    from datetime import datetime, timezone

    from coyote_mongo.repositories.audit_outbox import AuditOutboxRepository
    from coyote_mongo.repositories.notification_activity import NotificationActivityRepository

    db, _, _ = database
    context = audit_context()
    since = datetime(2020, 1, 1, tzinfo=timezone.utc)
    db.audit_events.insert_many(
        [
            {
                "occurred_at": since,
                "source": {"environment": context.environment},
                "category": "authentication",
                "event_type": "auth.login",
            }
            for _ in range(2)
        ]
    )
    activity = NotificationActivityRepository(
        audit_collection=db.audit_events,
        operational_collection=db.operational_audit_events,
        versions_collection=db.versions,
        notifications=db.notifications,
        context=context,
    )
    delivered = []
    for _ in range(6):
        assert activity.pending(since=since, environment=context.environment, limit=6) == []
        activity.acknowledge()
        delivered.append(
            AuditOutboxRepository(db).deliver(
                db.audit_events, environment=context.environment, route=context.route
            )
        )
    assert delivered == [0] * 6
    assert db.audit_events.count_documents({}) == 2


def test_clinical_worker_changes_capture_real_bson_images_and_context(database):
    from datetime import datetime, timezone

    from bson import ObjectId
    from coyote.application.common.execution_context import current_task_audit

    db, _, _ = database
    oid = ObjectId()
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    db.variants.insert_one(
        {
            "_id": oid,
            "SAMPLE_ID": "sample",
            "genome_build": "GRCh38",
            "classification": {"tier": 3},
            "interesting": None,
            "name": "withheld before",
        }
    )
    token = current_task_audit.set(
        {
            "id": "task-2",
            "name": "coyote_api.tasks.example",
            "root_id": "task-1",
            "parent_id": "task-1",
        }
    )
    try:
        write_with_audit(
            db.variants,
            "update_one",
            {"_id": oid},
            {
                "$inc": {"classification.tier": -1},
                "$unset": {"interesting": 1},
                "$set": {"fp": None, "time_updated": now, "name": "withheld after"},
            },
            context=audit_context(),
            actor="celery-maintenance",
        )
    finally:
        current_task_audit.reset(token)
    event = db.audit_outbox.find_one()["event"]
    assert event["schema_version"] == 2 and event["audit_class"] == "clinical_traceability"
    assert event["actor"]["type"] == "worker"
    assert event["source"]["collection"] == "variants"
    assert event["source"]["task_id"] == "task-2"
    assert event["source"]["correlation_id"] == event["source"]["causation_id"] == "task-1"
    (entry,) = event["change_set"]["documents"]
    assert entry["id"] == str(oid) and entry["context"] == {
        "SAMPLE_ID": "sample",
        "genome_build": "GRCh38",
    }
    changes = {d["field"]: d for d in entry["changes"]}
    assert changes["classification.tier"] == {
        "field": "classification.tier",
        "operation": "replace",
        "before": 3,
        "after": 2,
    }
    assert changes["interesting"] == {"field": "interesting", "operation": "remove", "before": None}
    assert changes["fp"] == {"field": "fp", "operation": "add", "after": None}
    assert changes["time_updated"]["after"]["$date"]["$numberLong"] == "1767225600000"
    assert changes["name"]["before"] == changes["name"]["after"] == {"redacted": True}
    assert "withheld" not in str(event)


def test_security_arrays_noops_and_mixed_bulk_manifest(database):
    from pymongo import DeleteOne, InsertOne, ReplaceOne, UpdateOne

    db, _, _ = database
    ctx = audit_context()
    db.users.insert_many(
        [{"_id": "existing", "roles": ["read"]}, {"_id": "remove", "is_active": False}]
    )
    result = write_with_audit(
        db.users,
        "bulk_write",
        [
            InsertOne({"_id": "transient", "password": "private-hash"}),
            UpdateOne({"_id": "existing"}, {"$addToSet": {"roles": "curate"}}),
            ReplaceOne({"_id": "created"}, {"is_active": True}, upsert=True),
            DeleteOne({"_id": "remove"}),
            DeleteOne({"_id": "transient"}),
        ],
        context=ctx,
    )
    assert result.modified_count == 1
    write_with_audit(
        db.users,
        "find_one_and_update",
        {"_id": "existing"},
        {"$addToSet": {"roles": "curate"}},
        context=ctx,
    )
    assert db.audit_outbox.count_documents({}) == 1
    event = db.audit_outbox.find_one()["event"]
    assert event["audit_class"] == "security" and "private-hash" not in str(event)
    rows = {r["id"]: r for r in event["change_set"]["documents"]}
    assert {k: v["operation"] for k, v in rows.items()} == {
        "created": "insert",
        "existing": "update",
        "remove": "delete",
    }
    assert rows["existing"]["changes"] == [
        {"field": "roles", "operation": "replace", "before": ["read"], "after": ["read", "curate"]}
    ]


def test_large_manifest_keeps_every_changed_id_and_omits_large_private_payload(database):
    from bson import BSON

    db, _, _ = database
    ctx = audit_context()
    result = write_with_audit(
        db.variants,
        "insert_many",
        ({"_id": i, "GT": [{"private": "x" * 4000}], "tier": 3} for i in range(203)),
        context=ctx,
    )
    assert len(result.inserted_ids) == 203
    events = [r["event"] for r in db.audit_outbox.find().sort("_id", 1)]
    parts = [event["change_set"] for event in events]
    assert events[0]["metadata"]["document_ids_truncated"]
    assert len(events[0]["metadata"]["document_ids"]) == 50
    for part in parts[:2]:
        assert {field["field"] for field in part["shared_changes"]} == {"tier", "GT"}
        for row in part["documents"]:
            assert not row["changes"]
    assert [part["part"] for part in parts] == [1, 2, 3]
    assert len({part["mutation_id"] for part in parts}) == 1
    assert {d["id"] for p in parts for d in p["documents"]} == {str(i) for i in range(203)}
    assert all(len(BSON.encode(e)) < 100_000 and "x" * 50 not in str(e) for e in events)


def test_concurrent_increments_have_contiguous_committed_images(database):
    from concurrent.futures import ThreadPoolExecutor

    db, _, _ = database
    db.samples.insert_one({"_id": "sample", "version": 1})
    db.create_collection("audit_outbox")

    def increment(_):
        write_with_audit(
            db.samples,
            "update_one",
            {"_id": "sample"},
            {"$inc": {"version": 1}},
            context=audit_context(),
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(increment, range(9)))
    deltas = [
        r["event"]["change_set"]["documents"][0]["changes"][0] for r in db.audit_outbox.find()
    ]
    assert sorted((c["before"], c["after"]) for c in deltas) == [(i, i + 1) for i in range(1, 10)]
    assert db.samples.find_one()["version"] == 10


def test_upserts_preserve_return_projection_and_falsy_ids(database):
    from pymongo import ReturnDocument

    db, _, _ = database
    ctx = audit_context()
    assert (
        write_with_audit(
            db.samples,
            "find_one_and_update",
            {"_id": 0},
            {"$set": {"version": 2}},
            upsert=True,
            context=ctx,
        )
        is None
    )
    result = write_with_audit(
        db.samples,
        "find_one_and_replace",
        {"_id": 1},
        {"version": 3},
        projection={"_id": 0, "version": 1},
        return_document=ReturnDocument.AFTER,
        upsert=True,
        context=ctx,
    )
    assert result == {"version": 3}
    write_with_audit(
        db.users,
        "update_one",
        {"_id": 0},
        {"$setOnInsert": {"roles": ["read"]}},
        upsert=True,
        context=ctx,
    )
    assert sorted(r["event"]["resource"]["id"] for r in db.audit_outbox.find()) == ["0", "0", "1"]


def test_stale_checkpoint_cannot_rewind_and_idle_ack_performs_no_write(database):
    from datetime import datetime, timedelta, timezone
    from unittest.mock import patch

    from coyote_mongo.repositories import notification_activity
    from coyote_mongo.repositories.notification_activity import NotificationActivityRepository
    from pymongo.errors import AutoReconnect

    db, _, _ = database
    ctx = audit_context()

    def reader():
        return NotificationActivityRepository(
            audit_collection=db.audit_events,
            operational_collection=db.op,
            versions_collection=db.versions,
            notifications=db.notifications,
            context=ctx,
        )

    old, new = reader(), reader()
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def poll(repo):
        repo.pending(since=start, environment=ctx.environment, limit=60)

    poll(new)
    new.acknowledge()
    assert db.notification_activity_progress.count_documents({}) == 0

    def add(i):
        db.audit_events.insert_one(
            {
                "_id": i,
                "occurred_at": start + timedelta(seconds=i),
                "source": {"environment": ctx.environment},
            }
        )

    add(1)
    poll(old)
    add(2)
    poll(new)
    new.acknowledge()
    old.acknowledge()
    add(3)
    poll(old)
    add(4)
    poll(new)
    new.acknowledge()
    old.acknowledge()
    doc = db.notification_activity_progress.find_one()
    assert doc["audit_forward"]["id"] == 4 and doc["revision"] == 2
    with patch.object(notification_activity, "write_with_audit", wraps=write_with_audit) as writes:
        poll(old)
        old.acknowledge()
        writes.assert_not_called()
    add(5)
    poll(old)
    with patch.object(
        notification_activity,
        "write_with_audit",
        side_effect=AutoReconnect("synthetic checkpoint outage"),
    ):
        with pytest.raises(AutoReconnect, match="checkpoint outage"):
            old.acknowledge()
    assert db.notification_activity_progress.find_one() == doc
    old.acknowledge()
    assert db.notification_activity_progress.find_one()["audit_forward"]["id"] == 5
    assert db.audit_outbox.count_documents({}) == 0


def test_long_permission_list_retains_changed_grant_beyond_summary(database):
    db, _, _ = database
    db.roles.insert_one({"_id": "reviewer", "permissions": [f"scope:{i}" for i in range(99)]})
    write_with_audit(
        db.roles,
        "update_one",
        {"_id": "reviewer"},
        {"$push": {"permissions": "sample:edit"}},
        context=audit_context(),
    )
    event = db.audit_outbox.find_one()["event"]
    assert event["domain_event"] == "role.permissions.updated"
    changes = {d["field"]: d for d in event["change_set"]["documents"][0]["changes"]}
    assert changes["permissions"]["after"]["count"] == 100
    assert changes["permissions[99]"] == {
        "field": "permissions[99]",
        "operation": "add",
        "after": "sample:edit",
    }


def test_operational_job_receipt_preserves_transition_without_lease_material(database):
    db, _, _ = database
    db.ingest_jobs.insert_one({"_id": "bundle", "state": "pending", "attempts": 0})
    write_with_audit(
        db.ingest_jobs,
        "find_one_and_update",
        {"_id": "bundle", "state": "pending"},
        {"$set": {"state": "running", "lease_token": "withheld-lease"}, "$inc": {"attempts": 1}},
        context=audit_context(),
        actor="celery-maintenance",
    )
    event = db.audit_outbox.find_one()["event"]
    assert event["audit_class"] == "operational" and event["transaction_outcome"] == "committed"
    changes = {d["field"]: d for d in event["change_set"]["documents"][0]["changes"]}
    assert changes["state"]["before"] == "pending" and changes["state"]["after"] == "running"
    assert changes["attempts"]["after"] == 1
    assert "withheld-lease" not in str(event)


def test_bootstrap_grants_keep_one_business_event_and_deliver_every_fragment(database):
    from coyote_mongo.repositories.audit_integrity import verify_chain
    from coyote_mongo.repositories.audit_outbox import AuditOutboxRepository
    from coyote_mongo.repositories.deployment_data import DeploymentDataRepository

    db, _, _ = database
    ctx = audit_context()
    repo = DeploymentDataRepository(db, db, db, context=ctx)
    repo.install(
        {"roles": [{"role_id": f"group-{i}", "permissions": ["sample:read"]} for i in range(165)]},
        scope="identity",
        actor="installer",
    )
    events = [r["event"] for r in db.audit_outbox.find().sort("_id", 1)]
    assert [r["event_type"] for r in events] == [
        "deployment.data.installed",
        "database.change_manifest",
    ]
    assert {e["audit_class"] for e in events} == {"security"}
    assert events[1]["source"]["causation_id"] == str(events[0]["_id"])
    assert [len(r["change_set"]["documents"]) for r in events] == [100, 65]
    assert (
        AuditOutboxRepository(db).deliver(
            db.audit_events, environment=ctx.environment, route=ctx.route
        )
        == 2
    )
    assert verify_chain(db.audit_events)["valid"]
