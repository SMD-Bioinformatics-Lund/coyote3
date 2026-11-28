"""Synthetic reusable fixtures for package-owned behavior tests."""

from contextlib import nullcontext
from types import SimpleNamespace

import mongomock
import pytest
from bson.codec_options import CodecOptions

from tests.fixtures.mongo_settings import audit_context


@pytest.fixture
def mongo_index_cursor(monkeypatch):
    """Use mongomock's index catalog for the server's listIndexes cursor command."""

    def cursor(database, command):
        return nullcontext(database[command["listIndexes"]].list_indexes())

    monkeypatch.setattr(mongomock.Database, "cursor_command", cursor, raising=False)


class FakeCollection:
    def __init__(self, name: str, indexes: list[dict]):
        self.name = name
        self.full_name = f"synthetic.{name}"
        self.database = SimpleNamespace(client=object(), cursor_command=self._index_cursor)
        self.indexes = indexes
        self.index_reads = 0
        self.dropped: list[str] = []
        self.codec_options = CodecOptions()

    def with_options(self, *, codec_options):
        """Support read-only codec selection without permitting index writes."""
        self.codec_options = codec_options
        return self

    def list_indexes(self):
        self.index_reads += 1
        return list(self.indexes)

    def _index_cursor(self, command):
        assert command["listIndexes"] == self.name
        indexes = self.list_indexes()
        if not command.get("includeBuildUUIDs"):
            indexes = [item.get("spec", item) for item in indexes]
        return nullcontext(indexes)

    def drop_index(self, name: str):
        self.dropped.append(name)


class FakeRepository:
    def __init__(self, collection: FakeCollection):
        self.collection = collection

    def get_collection(self):
        return self.collection

    def set_collection(self, collection):
        self.collection = collection

    def ensure_indexes(self):
        self.collection.create_index([("sample_id", 1)], name="sample_id_1", unique=True)
        self.collection.create_index([("updated_on", -1)], name="updated_on_desc_1")


def adapter_for(repository: FakeRepository):
    security_collections = {
        "api_sessions": FakeCollection("api_sessions", []),
        "service_tokens": FakeCollection("service_tokens", []),
        "audit_events": FakeCollection("audit_events", []),
        "operational_audit_events": FakeCollection("operational_audit_events", []),
        "app_controls": FakeCollection("app_controls", []),
        "report_artifact_erasure": FakeCollection("report_artifact_erasure", []),
    }
    primary_database = type(
        "FakeDatabase", (), {"__getitem__": lambda self, key: security_collections[key]}
    )()
    identity_database = type(
        "FakeIdentityDatabase", (), {"__getitem__": lambda self, key: security_collections[key]}
    )()
    return SimpleNamespace(
        iter_repositories=lambda: iter([("samples", repository)]),
        app=SimpleNamespace(audit=audit_context(), config={}),
        coyote_db=primary_database,
        identity_db=identity_database,
    )


def prepare_governance_indexes(database):
    """Provision identity indexes before exercising initial account creation."""
    from coyote_mongo.repositories.permissions import PermissionsRepository
    from coyote_mongo.repositories.roles import RolesRepository
    from coyote_mongo.repositories.users import UsersRepository

    collections = SimpleNamespace(
        users_collection=database.users,
        roles_collection=database.roles,
        permissions_collection=database.permissions,
    )
    for repository in (
        UsersRepository(collections),
        RolesRepository(collections),
        PermissionsRepository(collections),
    ):
        repository.ensure_indexes()
