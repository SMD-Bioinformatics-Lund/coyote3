"""Opt-in namespace routing against disposable MongoDB databases only."""

import os
import socket
from contextlib import closing
from uuid import uuid4

import pytest
from coyote_mongo.connections import MongoConnections


def test_primary_capacity_probe_with_unreachable_knowledgebase(monkeypatch):
    """A primary-only measurement completes while a separate endpoint is unavailable."""
    if os.getenv("COYOTE4_RUN_DISPOSABLE_TESTS") != "1":
        pytest.skip("Run with scripts/quality/run_transaction_tests.py")
    from scripts.database import inspect_mongo_capacity as capacity

    settings = capacity.runtime_settings.deployment_config()
    with socket.socket() as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        settings.KNOWLEDGEBASE_MONGO_URI = f"mongodb://127.0.0.1:{unavailable.getsockname()[1]}"
        settings.MONGO_SERVER_SELECTION_TIMEOUT_MS = 1000
        monkeypatch.setattr(capacity.runtime_settings, "deployment_config", lambda: settings)
        with closing(capacity.build_adapter()) as adapter:
            observation = capacity.idle_snapshot(
                lambda: adapter.coyote_db.client.admin.command("serverStatus"), 1
            )
        assert observation["available"]
        assert "find" in observation["server_counter_deltas"]


def test_configured_services_write_only_to_their_own_database():
    uri = os.getenv("MONGO_TOPOLOGY_TEST_URI")
    if not uri:
        pytest.skip("Set MONGO_TOPOLOGY_TEST_URI for disposable service-routing tests")
    prefix = f"coyote4_topology_test_{uuid4().hex}_"
    pool = MongoConnections(
        {
            "ENV_NAME": "testing",
            "COYOTE4_MONGO_URI": uri,
            "KNOWLEDGEBASE_MONGO_URI": os.getenv("MONGO_TOPOLOGY_TEST_KB_URI") or uri,
            "COYOTE4_DB": prefix + "app",
            "IDENTITY_DB": prefix + "identity",
            "KNOWLEDGEBASE_DB": prefix + "kb",
            "BAM_DB": prefix + "bam",
            "MONGO_SERVER_SELECTION_TIMEOUT_MS": 3000,
        }
    )
    try:
        pool.ping()
        for service, database in pool.databases.items():
            database.routing_probe.insert_one({"_id": service, "synthetic": True})
        for service, database in pool.databases.items():
            assert list(database.routing_probe.find({}, {"_id": 1})) == [{"_id": service}]
        assert pool.databases["primary"].client is pool.databases["identity"].client
    finally:
        try:
            for database in pool.databases.values():
                assert database.name.startswith(prefix)
                database.client.drop_database(database.name)
        finally:
            pool.close()
