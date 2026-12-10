"""Tests for the read-only Mongo capacity snapshot command."""

from types import SimpleNamespace

from scripts.database.inspect_mongo_capacity import collection_snapshot, snapshot
from tests.fixtures.mongo_settings import audit_context, mongo_runtime


class FakeDatabase:
    name = "coyote4_test"

    def command(self, command: str, collection_name: str):
        assert command == "collStats"
        return {"storageSize": 20, "size": 12, "totalIndexSize": 8}


class FakeCollection:
    name = "variants"
    database = FakeDatabase()

    def estimated_document_count(self):
        return 7

    def list_indexes(self):
        return [{"name": "_id_"}, {"name": "sample_id_1"}]


class FakeMongoDatabase:
    def __init__(self, name: str) -> None:
        self.name = name

    def __getitem__(self, collection_name: str):
        if collection_name == "variants":
            return FakeCollection()
        return type(
            "Collection",
            (),
            {
                "name": collection_name,
                "database": FakeDatabase(),
                "estimated_document_count": lambda self: 1,
                "list_indexes": lambda self: [{"name": "_id_"}],
            },
        )()


def fake_adapter(*, repositories: list[tuple[str, object]]) -> SimpleNamespace:
    return SimpleNamespace(
        app=SimpleNamespace(
            audit=audit_context(),
            config={
                "COYOTE4_DB": "coyote4_test",
                "IDENTITY_DB": "identity_test",
                "KNOWLEDGEBASE_DB": "knowledgebase_test",
                "BAM_DB": "coyote4_bam_test",
                "DB_COLLECTIONS_CONFIG": {
                    "primary": {
                        "variants_collection": "variants",
                        "samples_collection": "samples",
                    },
                    "identity": {"users_collection": "users"},
                    "knowledgebase": {},
                    "bam": {},
                },
            },
        ),
        coyote_db=FakeMongoDatabase("coyote4_test"),
        identity_db=FakeMongoDatabase("identity_test"),
        knowledgebase_db=FakeMongoDatabase("knowledgebase_test"),
        bam_db=FakeMongoDatabase("coyote4_bam_test"),
        iter_repositories=lambda: iter(repositories),
    )


def test_collection_snapshot_uses_metadata_only() -> None:
    result = collection_snapshot(FakeCollection())

    assert result["collection"] == "variants"
    assert result["estimated_document_count"] == 7
    assert result["storage_bytes"] == 20
    assert result["data_bytes"] == 12
    assert result["index_bytes"] == 8
    assert result["indexes"] == ["_id_", "sample_id_1"]


def test_snapshot_filters_and_sorts_managed_collections() -> None:
    variants = FakeCollection()
    adapter = fake_adapter(
        repositories=[
            ("variants", SimpleNamespace(app=mongo_runtime(), get_collection=lambda: variants))
        ]
    )
    variants.database = adapter.coyote_db
    adapter.coyote_db.command = FakeDatabase().command

    assert [item["collection"] for item in snapshot(adapter, set())] == [
        "users",
        "samples",
        "variants",
    ]
    assert [item["collection"] for item in snapshot(adapter, {"variants"})] == ["variants"]


def test_snapshot_rejects_unknown_collection() -> None:
    variants = FakeCollection()
    adapter = fake_adapter(
        repositories=[
            ("variants", SimpleNamespace(app=mongo_runtime(), get_collection=lambda: variants))
        ]
    )
    variants.database = adapter.coyote_db

    try:
        snapshot(adapter, {"not_a_managed_collection"})
    except ValueError as error:
        assert str(error) == "Unknown configured collection(s): not_a_managed_collection"
    else:  # pragma: no cover - explicit assertion makes the command contract clear
        raise AssertionError("Expected unknown collections to be rejected")


def test_idle_window_reports_deltas_and_detects_server_change(monkeypatch):
    from unittest.mock import Mock

    from scripts.database import inspect_mongo_capacity as capacity

    monkeypatch.setattr(capacity.time, "sleep", lambda _: None)
    sample = {
        "host": "synthetic",
        "pid": 1,
        "uptimeMillis": 1,
        "metrics": {"commands": {"find": {"total": 2}, "serverStatus": {"total": 41}}},
    }
    end = {**sample, "uptimeMillis": 2, "metrics": {"commands": {"find": {"total": 5}}}}
    status = Mock(side_effect=[sample, end, sample, {**end, "pid": 2}])
    assert capacity.idle_snapshot(status, 1)["server_counter_deltas"] == {"find": 3}
    assert capacity.idle_snapshot(status, 1)["available"] is False


def test_optional_index_and_idle_diagnostics_tolerate_restricted_account():
    from unittest.mock import Mock

    from pymongo.errors import OperationFailure

    from scripts.database.inspect_mongo_capacity import idle_snapshot

    forbidden = OperationFailure("Not authorized", code=13)
    col = FakeCollection()
    col.aggregate = Mock(side_effect=forbidden)
    stats = collection_snapshot(col, index_usage=True)
    assert stats["estimated_document_count"] == 7
    assert stats["index_usage_unavailable"] == {"mongo_code": 13}
    assert idle_snapshot(Mock(side_effect=forbidden), 1) == {
        "available": False,
        "reason": "serverStatus unavailable",
        "mongo_code": 13,
    }


def test_capacity_failures_keep_the_driver_code_without_echoing_server_data():
    from unittest.mock import Mock

    from pymongo.errors import OperationFailure

    col = FakeCollection()
    denied = OperationFailure("access denied with private synthetic context", code=13)
    col.database = Mock(name="test_db")
    col.database.command.side_effect = denied
    col.estimated_document_count = Mock(side_effect=denied)
    col.list_indexes = Mock(side_effect=denied)
    result = collection_snapshot(col)
    for key in ("count_error", "stats_error", "indexes_error"):
        assert result[key] == "OperationFailure (MongoDB code 13)"
