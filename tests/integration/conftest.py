"""Isolate transaction audit routing for explicitly configured disposable test databases."""

import os
import re

import pytest


@pytest.fixture(autouse=True)
def transaction_audit_destination(monkeypatch):
    """Supply a synthetic audit destination when replica-set tests are enabled."""
    names = (
        "AUDIT_TEST_MONGO_URI",
        "ASSAY_RESOURCE_TEST_MONGO_URI",
        "CLINICAL_RULE_TEST_MONGO_URI",
        "REPORT_TEST_MONGO_URI",
        "LIFECYCLE_TEST_MONGO_URI",
        "CATALOG_TEST_MONGO_URI",
    )
    uri = next((os.environ[name] for name in names if os.getenv(name)), None)
    if uri:
        monkeypatch.setenv("ENV_NAME", "test")
        monkeypatch.setenv("IDENTITY_MONGO_URI", uri)
        monkeypatch.setenv("IDENTITY_DB", "coyote4_audit_integration")


@pytest.fixture
def replica_uri():
    """Allow failpoints and fixture deletion only on the runner's named loopback replica."""
    if os.getenv("COYOTE4_RUN_DISPOSABLE_TESTS") != "1":
        pytest.skip("Run with scripts/quality/run_transaction_tests.py")
    uri = os.getenv("MONGO_TOPOLOGY_TEST_URI", "")
    if not re.fullmatch(
        r"mongodb://127\.0\.0\.1:[0-9]+/\?replicaSet=coyote-validation-[0-9a-f]{10}-primary", uri
    ):
        pytest.fail("Expected the loopback primary created by run_transaction_tests.py")
    return uri
