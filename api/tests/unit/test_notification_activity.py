"""Committed event delivery, group scoping, and independent inbox state."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import mongomock
import pytest
from api_test_support.mongo_settings import audit_context, mongo_runtime
from api_test_support.permission_catalog import PermissionCatalog
from api_test_support.writes import repository_writes  # noqa: F401
from bson import ObjectId
from coyote.application.notifications.access import SampleNotificationAccess
from coyote.application.notifications.activity import ActivityNotificationService
from coyote.application.notifications.service import NotificationService
from coyote.domain.exceptions import AppError
from coyote_api.security.policy import build_access_policy
from coyote_mongo.repositories.notification_activity import NotificationActivityRepository
from coyote_mongo.repositories.notifications import NotificationsRepository
from coyote_mongo.repositories.samples import SampleRepository
from pymongo.errors import AutoReconnect

pytestmark = pytest.mark.usefixtures("repository_writes")


def principal(username, **overrides):
    return SimpleNamespace(
        **{
            "username": username,
            "roles": ["reader"],
            "asp_groups": ["hematology"],
            "asp_ids": ["panel"],
            "assay_access": [{"asp_id": "panel", "environments": ["production"]}],
            "envs": ["production"],
            **overrides,
        }
    )


def fixture():
    client = mongomock.MongoClient()
    repo = NotificationsRepository(
        SimpleNamespace(app=mongo_runtime(), notifications_collection=client.app.notifications)
    )
    users = Mock()
    users.list_active_users_for_notifications.return_value = [
        {
            "username": "group.reader",
            "asp_groups": ["hematology"],
            "asp_ids": ["panel"],
            "envs": ["production"],
        },
        {
            "username": "other.group",
            "asp_groups": ["solid"],
            "asp_ids": ["panel"],
            "envs": ["production"],
        },
        {
            "username": "wrong.assay",
            "asp_groups": ["hematology"],
            "asp_ids": ["another"],
            "envs": ["production"],
        },
        {
            "username": "wrong.environment",
            "asp_groups": ["hematology"],
            "asp_ids": ["panel"],
            "envs": ["testing"],
        },
    ]
    for user in users.list_active_users_for_notifications.return_value:
        user["roles"] = ["reader"]
        user["assay_access"] = [
            {"asp_id": assay, "environments": user["envs"]} for assay in user["asp_ids"]
        ]
    samples = Mock()
    samples.get_notification_sample.return_value = {
        "name": "DEMO",
        "asp_group": "hematology",
        "asp_id": "panel",
        "environment": "production",
    }
    roles = Mock()
    roles.get_all_roles.return_value = [{"role_id": "reader", "permissions": ["sample:view"]}]
    samples.get_notification_samples.side_effect = lambda ids: {
        key: samples.get_notification_sample.return_value for key in ids
    }
    access = SampleNotificationAccess(
        samples=samples,
        roles=roles,
        permissions=PermissionCatalog(),
        policy_factory=build_access_policy,
    )
    notifications = NotificationService(
        notification_repository=repo,
        user_repository=users,
        retention_days=180,
        sample_access=access,
    )
    activity = NotificationActivityRepository(
        audit_collection=client.identity.audit,
        operational_collection=client.identity.operational_audit_events,
        versions_collection=client.kb.versions,
        notifications=client.app.notifications,
        context=audit_context(),
    )
    service = ActivityNotificationService(
        activity_repository=activity,
        notifications=notifications,
        users=users,
        samples=samples,
        environment="production",
        sample_access=access,
    )
    return client, service, notifications, repo


def event(kind="api.mutation.succeeded", resource="genelist", **extra):
    return {
        "_id": ObjectId(),
        "occurred_at": datetime.now(timezone.utc),
        "source": {"environment": "production"},
        "event_type": kind,
        "outcome": "success",
        "resource": {"type": resource, "id": "demo"},
        **extra,
    }


def test_shared_events_reach_every_user_and_replay_preserves_read_state():
    client, delivery, inbox, repo = fixture()
    source = event(metadata={"action": "created"})
    client.identity.audit.insert_one(source)
    assert delivery.deliver() == 1
    for username in ("group.reader", "other.group", "new.user"):
        assert len(inbox.inbox(user=principal(username))["notifications"]) == 1
    repo.mark_read(str(source["_id"]), "group.reader")
    repo.create({**client.app.notifications.find_one(), "read_by": []})
    assert delivery.deliver() == 0
    assert inbox.inbox(user=principal("group.reader"))["notifications"][0]["read"]
    assert not inbox.inbox(user=principal("other.group"))["notifications"][0]["read"]


def test_inbox_pagination_keeps_read_messages_and_has_no_duplicate_pages():
    client, _, _, repo = fixture()
    now = datetime.now(timezone.utc)
    client.app.notifications.insert_many(
        [{"audience": "all", "created_on": now, "read_by": ["reader"]} for _ in range(205)]
    )
    first = repo.list_for_user("reader", limit=200)
    second = repo.list_for_user("reader", limit=200, offset=200)
    assert len(first) == 200
    assert len(second) == 5
    assert len({row["_id"] for row in first + second}) == 205


def test_dismissed_activity_stays_hidden_after_worker_restart_and_cursor_replay(monkeypatch):
    client, delivery, inbox, repo = fixture()
    monkeypatch.setattr(repo, "update_many_atomic", client.app.notifications.update_many)
    source = event(resource="diagnosis", metadata={"action": "created"})
    client.identity.audit.insert_one(source)
    client.kb.versions.insert_one(
        {
            "source": "vep_metadata",
            "release": "bundled",
            "status": "active",
            "published_at": datetime.now(timezone.utc),
        }
    )
    assert delivery.deliver() == 2
    assert inbox.dismiss_all(username="group.reader")["changed"] == 2
    delivery.activity = NotificationActivityRepository(
        audit_collection=client.identity.audit,
        operational_collection=client.identity.operational_audit_events,
        versions_collection=client.kb.versions,
        notifications=client.app.notifications,
        context=audit_context(),
    )
    delivery.activity.progress.delete_many({})
    assert delivery.deliver() == 0
    assert inbox.inbox(user=principal("group.reader"))["notifications"] == []
    assert len(inbox.inbox(user=principal("other.group"))["notifications"]) == 2


@pytest.mark.parametrize("bulk", [False, True])
def test_recipient_can_hide_broadcast_without_withdrawing_it_for_other_users(monkeypatch, bulk):
    client, _, inbox, repo = fixture()
    monkeypatch.setattr(repo, "update_many_atomic", client.app.notifications.update_many)
    identity = inbox.create_notification(
        audience="all",
        recipients=[],
        tone="info",
        category="application",
        title="Notice",
        message="Synthetic notice",
        source="Operations",
        created_by="sender",
        is_broadcast=True,
    )
    result = (
        inbox.dismiss_all(username="group.reader")
        if bulk
        else inbox.hide(notification_id=identity, username="group.reader")
    )
    assert result["changed"] == 1
    assert inbox.inbox(user=principal("group.reader"))["notifications"] == []
    assert len(inbox.inbox(user=principal("other.group"))["notifications"]) == 1
    assert client.app.notifications.find_one().get("withdrawn_on") is None
    with pytest.raises(AppError):
        inbox.dismiss(notification_id=identity, username="other.group")


def test_report_audience_is_restricted_to_sample_group_and_scope():
    client, delivery, inbox, _ = fixture()
    client.identity.audit.insert_one(
        event("report.saved", "report", metadata={"sample_oid": "sample", "report_num": 2})
    )
    delivery.deliver()
    assert (
        inbox.inbox(user=principal("group.reader"))["notifications"][0]["title"]
        == "Sample reported"
    )
    for username in ("other.group", "wrong.assay", "wrong.environment"):
        assert inbox.inbox(user=principal(username))["notifications"] == []


def test_recipient_dismissal_rejects_notifications_addressed_to_someone_else():
    client, _, inbox, _ = fixture()
    identity = inbox.create_notification(
        audience="selected",
        recipients=["group.reader"],
        tone="info",
        category="application",
        title="Private notice",
        message="Synthetic",
        source="Operations",
        created_by="sender",
    )
    with pytest.raises(AppError) as failure:
        inbox.hide(notification_id=identity, username="other.group")
    assert failure.value.status_code == 404
    assert client.app.notifications.find_one()["dismissed_by"] == []


def test_matching_scope_without_clinical_read_permission_receives_no_report_notice():
    client, delivery, inbox, _ = fixture()
    delivery.users.list_active_users_for_notifications.return_value[0]["roles"] = []
    client.identity.audit.insert_one(
        event("report.saved", "report", metadata={"sample_oid": "sample", "report_num": 2})
    )
    delivery.deliver()
    assert inbox.inbox(user=principal("group.reader", roles=[]))["notifications"] == []
    assert "group.reader" not in client.app.notifications.find_one()["recipients"]


@pytest.mark.parametrize(
    "changes",
    [
        {"roles": []},
        {"assay_access": [{"asp_id": "another", "environments": ["production"]}]},
        {"asp_groups": ["solid"]},
        {"assay_access": [{"asp_id": "panel", "environments": ["testing"]}]},
    ],
)
def test_clinical_notice_is_hidden_after_access_revocation_but_broadcast_remains(changes):
    client, delivery, inbox, _ = fixture()
    client.identity.audit.insert_one(
        event("report.saved", "report", metadata={"sample_oid": "sample", "report_num": 2})
    )
    delivery.deliver()
    inbox.create_notification(
        audience="all",
        recipients=[],
        tone="info",
        category="application",
        title="Maintenance",
        message="Planned maintenance",
        source="Operations",
        created_by="system",
    )
    result = inbox.inbox(user=principal("group.reader", **changes))
    assert [row["title"] for row in result["notifications"]] == ["Maintenance"]
    assert "DEMO" not in str(result)
    assert "sample" not in str(result)


def test_inbox_rechecks_role_grants_and_deleted_sample_on_every_request():
    client, delivery, inbox, _ = fixture()
    client.identity.audit.insert_one(
        event("report.saved", "report", metadata={"sample_oid": "sample"})
    )
    delivery.deliver()
    assert inbox.inbox(user=principal("group.reader"))["notifications"]
    delivery.sample_access.roles.get_all_roles.return_value = []
    assert not inbox.inbox(user=principal("group.reader"))["notifications"]
    delivery.samples.get_notification_sample.return_value = None
    assert not inbox.inbox(user=principal("group.reader", roles=["superuser"]))["notifications"]


def test_inbox_pages_authorized_messages_after_hidden_clinical_rows():
    client, _, inbox, _ = fixture()
    now = datetime.now(timezone.utc)
    client.app.notifications.insert_many(
        [
            {
                "audience": "all",
                "created_on": now,
                "title": str(i),
                "resource": {"type": "sample", "id": "sample"} if i >= 4 else None,
            }
            for i in range(505)
        ]
    )
    first = inbox.inbox(user=principal("group.reader", roles=[]), limit=2)
    second = inbox.inbox(user=principal("group.reader", roles=[]), limit=2, offset=2)
    assert len(first["notifications"]) == len(second["notifications"]) == 2
    assert len({row["id"] for row in first["notifications"] + second["notifications"]}) == 4


def test_unread_total_counts_older_authorized_rows_and_rechecks_revoked_grants():
    client, delivery, inbox, _ = fixture()
    delivery.samples.get_notification_samples.side_effect = lambda ids: {
        key: delivery.samples.get_notification_sample.return_value for key in ids if key == "sample"
    }
    collection = client.app.notifications
    reader = principal("group.reader")
    now = datetime.now(timezone.utc)
    rows = [
        {"resource": {"type": "sample", "id": "sample"}},
        {"resource": {"type": "sample", "id": "missing"}},
        {"resource": None, "read_by": ["group.reader"]},
        {"resource": None},
        {"resource": None, "recipients": ["another"], "audience": "users"},
        {"resource": None, "dismissed_by": ["group.reader"]},
        {"resource": None, "withdrawn_on": now},
    ]
    collection.insert_many([{"created_on": now, "audience": "all", **row} for row in rows])
    assert inbox.inbox(user=reader, limit=1, include_unread_total=True)["unread_total"] == 2
    delivery.sample_access.roles.get_all_roles.return_value = []
    assert inbox.inbox(user=reader, limit=1, include_unread_total=True)["unread_total"] == 1


def test_failures_and_unrelated_private_events_are_not_broadcast():
    client, delivery, _, _ = fixture()
    client.identity.audit.insert_many(
        [
            event(outcome="failure"),
            event(resource="sample"),
            event("auth.password.changed", "user"),
            event(source={"environment": "development"}),
        ]
    )
    assert delivery.deliver() == 0


def test_late_audit_and_successful_knowledgebase_publication_are_delivered_once():
    client, delivery, _, _ = fixture()
    now = datetime.now(timezone.utc)
    client.kb.versions.insert_many(
        [
            {
                "_id": "demo:1",
                "source": "demo",
                "release": "1",
                "status": "active",
                "published_at": now,
            },
            {"_id": "failed:1", "status": "failed", "published_at": now},
        ]
    )
    assert delivery.deliver() == 1
    client.identity.audit.insert_one(event(occurred_at=now - timedelta(days=1)))
    assert delivery.deliver() == 1
    assert delivery.deliver() == 0
    assert client.app.notifications.count_documents({}) == 2


def test_activity_pages_survive_restart_and_reconcile_late_events():
    client, service, _, _ = fixture()
    now = datetime.now(timezone.utc)
    client.identity.audit.insert_many(
        [event(occurred_at=now - timedelta(days=2)) for _ in range(60)]
    )
    assert service.deliver() == 16
    # A fresh repository resumes the persisted page instead of starting at the oldest row.
    service.activity = NotificationActivityRepository(
        audit_collection=client.identity.audit,
        operational_collection=client.identity.operational_audit_events,
        versions_collection=client.kb.versions,
        notifications=client.app.notifications,
        context=audit_context(),
    )
    assert service.deliver() == 16
    assert service.deliver() == 16
    assert service.deliver() == 12
    late = event(occurred_at=now - timedelta(days=3))
    client.identity.audit.insert_one(late)
    for _ in range(4):
        service.deliver()
    assert client.app.notifications.find_one({"_id": late["_id"]})
    assert client.app.notifications.count_documents({}) == 61


def test_unrelated_audit_history_advances_in_bounded_pages():
    client, service, _, _ = fixture()
    now = datetime.now(timezone.utc)
    client.identity.audit.insert_many([event("auth.login", occurred_at=now) for _ in range(60)])
    expected = event(occurred_at=now + timedelta(seconds=1))
    client.identity.audit.insert_one(expected)
    assert service.deliver() == 0
    assert service.deliver() == 0
    assert service.deliver() == 0
    assert service.deliver() == 1
    assert client.app.notifications.find_one({"_id": expected["_id"]})


def test_publication_cursor_handles_mixed_identifier_types_at_the_same_timestamp():
    client, service, _, _ = fixture()
    now = datetime.now(timezone.utc)
    client.kb.versions.insert_many(
        [
            {"_id": f"source-{index:02}", "published_at": now, "status": "active"}
            for index in range(25)
        ]
        + [{"_id": ObjectId(), "published_at": now, "status": "active"}]
    )
    assert service.deliver() == 16
    assert service.deliver() == 10
    assert service.deliver() == 0


def test_mark_unread_is_idempotent_and_recipient_scoped():
    client, delivery, inbox, repo = fixture()
    doc = event("report.saved", "report", metadata={"sample_oid": "sample"})
    client.identity.audit.insert_one(doc)
    delivery.deliver()
    identity = str(doc["_id"])
    repo.mark_read(identity, "group.reader")
    for _ in range(2):
        assert inbox.mark_unread(notification_id=identity, username="group.reader")["changed"] == 1
    assert not inbox.inbox(user=principal("group.reader"))["notifications"][0]["read"]
    with pytest.raises(AppError):
        inbox.mark_unread(notification_id=identity, username="other.group")


def test_missing_sample_never_broadcasts_report_identity():
    client, delivery, inbox, _ = fixture()
    delivery.samples.get_notification_sample.return_value = None
    client.identity.audit.insert_one(
        event("report.saved", "report", metadata={"sample_oid": "deleted"})
    )
    assert delivery.deliver() == 1
    assert inbox.inbox(user=principal("group.reader"))["notifications"] == []


def test_report_notice_uses_current_assay_group_without_a_denormalized_sample_group():
    client, service, inbox, _ = fixture()
    identity = ObjectId()
    client.app.samples.insert_one(
        {
            "_id": identity,
            "name": "DEMO",
            "asp_id": "panel",
            "environment": "production",
            "asp_group": "stale",
        }
    )
    client.app.assays.insert_one({"asp_id": "panel", "asp_group": "hematology", "is_active": True})
    samples = SampleRepository(
        SimpleNamespace(
            app=mongo_runtime(),
            samples_collection=client.app.samples,
            asp_collection=client.app.assays,
        )
    )
    service.samples = samples
    service.sample_access.samples = samples
    client.identity.audit.insert_one(
        event("report.saved", "report", metadata={"sample_oid": str(identity)})
    )
    assert service.deliver() == 1
    assert inbox.inbox(user=principal("group.reader"))["notifications"]
    client.app.assays.update_one({}, {"$set": {"asp_group": "solid"}})
    assert not inbox.inbox(user=principal("group.reader"))["notifications"]
    client.app.assays.update_one({}, {"$set": {"is_active": False}})
    assert not inbox.inbox(user=principal("group.reader", asp_groups=["*"]))["notifications"]


def test_sample_lookup_failure_is_retried_without_losing_the_notification():
    client, delivery, _, _ = fixture()
    client.identity.audit.insert_one(
        event("report.saved", "report", metadata={"sample_oid": "sample"})
    )
    delivery.samples.get_notification_sample.side_effect = AutoReconnect("synthetic outage")
    with pytest.raises(AutoReconnect):
        delivery.deliver()
    assert client.app.notifications.count_documents({}) == 0
    delivery.samples.get_notification_sample.side_effect = None
    assert delivery.deliver() == 1


def test_live_audit_selection_and_replay_preserve_one_notification(monkeypatch):
    """A committed scoped change is deliverable immediately and replay preserves read state."""
    client, delivery, inbox, _ = fixture()
    source = event()
    client.identity.audit.insert_one(source)
    changes = client.mock.changes
    for document in (
        source,
        event(source={"environment": "staging"}),
        event(outcome="failure"),
        event(resource="unrelated"),
    ):
        changes.insert_one({"operationType": "insert", "fullDocument": document})
    monkeypatch.setattr(
        delivery.activity.audit,
        "watch",
        lambda pipeline, **options: changes.aggregate(pipeline),
        raising=False,
    )
    selected = list(delivery.activity.live_sources("production")["audit"]())
    assert len(selected) == 1
    delivery.deliver_event(selected[0]["document"])
    (row,) = inbox.inbox(user=principal("group.reader"))["notifications"]
    assert row["id"] == str(source["_id"])
    inbox.mark_read(notification_id=row["id"], username="group.reader")
    assert delivery.deliver() == 0
    assert inbox.inbox(user=principal("group.reader"))["unread_count"] == 0


def test_committed_report_notifies_its_group_before_audit_replay(monkeypatch):
    """An outbox insert can deliver immediately; another deployment's receipt is ignored."""
    from coyote_mongo.config.operational_collections import OPERATIONAL_COLLECTIONS

    client, delivery, inbox, _ = fixture()
    source = event("report.saved", "report", metadata={"sample_oid": "sample", "report_num": 2})
    changes = client.mock.changes
    correct_route = delivery.activity.audit_context.route
    for route, record in (
        ("different-installation", source),
        (correct_route, {**source, "outcome": "failure"}),
        (correct_route, source),
    ):
        changes.insert_one(
            {"operationType": "insert", "fullDocument": {"route": route, "event": record}}
        )
    monkeypatch.setattr(
        client.app[OPERATIONAL_COLLECTIONS.audit_outbox],
        "watch",
        lambda pipeline, **options: changes.aggregate(pipeline),
        raising=False,
    )
    (change,) = delivery.activity.live_sources("production")["report"]()
    delivery.deliver_event(change["document"])
    assert (
        inbox.inbox(user=principal("group.reader"))["notifications"][0]["title"]
        == "Sample reported"
    )
    assert not inbox.inbox(user=principal("other.group"))["notifications"]
    client.identity.audit.insert_one(source)
    assert delivery.deliver() == 0


def test_live_release_and_reconciliation_share_the_publication_identity(monkeypatch):
    client, delivery, inbox, _ = fixture()
    release = {
        "_id": ObjectId(),
        "status": "active",
        "source": "fixture",
        "release": "v2",
        "published_at": datetime.now(timezone.utc),
    }
    client.kb.versions.insert_one(release)
    changes = client.mock.changes
    for status in ("active", "draft"):
        changes.insert_one(
            {"operationType": "update", "fullDocument": {**release, "status": status}}
        )
    monkeypatch.setattr(
        delivery.activity.versions,
        "watch",
        lambda pipeline, **options: changes.aggregate(pipeline),
        raising=False,
    )
    (change,) = delivery.activity.live_sources("production")["release"]()
    delivery.deliver_event(delivery.activity.release_event(change["document"]))
    assert delivery.deliver() == 0
    (row,) = inbox.inbox(user=principal("group.reader"))["notifications"]
    assert row["title"] == "Knowledgebase updated"


def test_empty_reconciliation_reads_each_source_once_and_skips_destination(monkeypatch):
    client, delivery, _, _ = fixture()
    calls = []
    for collection in (
        client.identity.audit,
        client.identity.operational_audit_events,
        client.kb.versions,
        client.app.notifications,
    ):
        find = collection.find

        def counted(*args, original=find, name=collection.full_name, **kwargs):
            calls.append(name)
            return original(*args, **kwargs)

        monkeypatch.setattr(collection, "find", counted)
    for _ in range(2):
        assert delivery.deliver() == 0
    assert calls == ["identity.audit", "identity.operational_audit_events", "kb.versions"] * 2
    assert delivery.activity.progress.count_documents({}) == 0


def test_clinical_watcher_projects_only_commit_metadata_and_skips_bookkeeping(monkeypatch):
    client, delivery, _, _ = fixture()
    changes = client.mock.changes
    for name in (
        "samples",
        "reports",
        "variants",
        "finding_comments",
        "notifications",
        "audit_outbox",
        "ingest_jobs",
        "notification_activity_progress",
    ):
        changes.insert_one(
            {
                "_id": name,
                "ns": {"coll": name},
                "operationType": "update",
                "txnNumber": 1,
                "fullDocument": {"private": "synthetic"},
                "documentKey": {"_id": "private-key"},
            }
        )
    monkeypatch.setattr(
        client.app, "watch", lambda pipeline, **opts: changes.aggregate(pipeline), raising=False
    )
    assert list(delivery.activity.live_sources("production")["clinical"]()) == [
        {"_id": name, "txnNumber": 1}
        for name in ("samples", "reports", "variants", "finding_comments")
    ]
