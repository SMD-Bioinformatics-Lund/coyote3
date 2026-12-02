from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import mongomock
from coyote_mongo.repositories.samples import SampleRepository
from mongo_test_support.settings import audit_context


def _handler_with_docs(*docs: dict) -> SampleRepository:
    client = mongomock.MongoClient()
    collection = client["coyote4_test"]["samples"]
    if docs:
        collection.insert_many(list(docs))
    adapter = SimpleNamespace(
        samples_collection=collection,
        app=SimpleNamespace(
            audit=audit_context(), config={}, logger=SimpleNamespace(debug=lambda *a, **k: None)
        ),
    )
    return SampleRepository(adapter)


def test_recent_samples_are_reported_with_a_flag_or_a_linked_report() -> None:
    handler = _handler_with_docs(
        {"name": "issued", "reported": True, "ingest_status": "ready"},
        {"name": "linked", "latest_report_id": "report-1", "ingest_status": "ready"},
        {"name": "pending", "reported": False, "latest_report_id": None, "ingest_status": "ready"},
    )
    rows = {row["name"]: row for row in handler.get_dashboard_sample_rollup()["recent_samples"]}

    assert rows["issued"]["reported"] is True
    assert rows["linked"]["reported"] is True
    assert rows["pending"]["reported"] is False
    assert rows["pending"]["ingest_status"] == "ready"


def test_get_samples_returns_only_ready_docs() -> None:
    handler = _handler_with_docs(
        {
            "name": "ready-live",
            "asp_id": "ASP1",
            "environment": "production",
            "ingest_status": "ready",
            "report_num": 0,
        },
        {
            "name": "loading-live",
            "asp_id": "ASP1",
            "environment": "production",
            "ingest_status": "loading",
            "report_num": 0,
        },
        {
            "name": "failed-live",
            "asp_id": "ASP1",
            "environment": "production",
            "ingest_status": "failed",
            "report_num": 0,
        },
    )

    rows = handler.get_samples(
        user_assays=["ASP1"],
        user_envs=["production"],
        report=False,
        use_cache=False,
    )

    assert [row["name"] for row in rows] == ["ready-live"]


def test_get_samples_does_not_restrict_the_omics_layer() -> None:
    handler = _handler_with_docs(
        {
            "name": "ready-dna",
            "environment": "production",
            "ingest_status": "ready",
            "reported": False,
            "asp_category": "dna",
        },
        {
            "name": "ready-rna",
            "environment": "production",
            "ingest_status": "ready",
            "reported": False,
            "asp_category": "rna",
        },
    )

    rows = handler.get_samples(
        user_assays=None,
        user_envs=["production"],
        report=False,
        use_cache=False,
    )

    assert {row["name"] for row in rows} == {"ready-dna", "ready-rna"}


def test_gene_cohort_samples_are_ready_samples_in_user_scope() -> None:
    handler = _handler_with_docs(
        {
            "name": "eligible-dna",
            "asp_id": "demo-solid_gmsv3",
            "environment": "production",
            "ingest_status": "ready",
            "asp_category": "dna",
            "latest_report_id": "report-1",
        },
        {
            "name": "other-environment",
            "asp_id": "demo-solid_gmsv3",
            "environment": "testing",
            "ingest_status": "ready",
            "asp_category": "dna",
        },
        {
            "name": "rna-sample",
            "asp_id": "demo-solid_gmsv3",
            "environment": "production",
            "ingest_status": "ready",
            "asp_category": "rna",
        },
        {
            "name": "loading-dna",
            "asp_id": "demo-solid_gmsv3",
            "environment": "production",
            "ingest_status": "loading",
            "asp_category": "dna",
        },
    )

    rows = handler.get_gene_cohort_samples(
        asp_ids=["demo-solid_gmsv3"],
        environments=["production"],
    )

    assert [row["name"] for row in rows] == ["eligible-dna", "rna-sample"]


def test_get_samples_filters_by_added_utc_range() -> None:
    boundary = datetime(2026, 8, 19, 0, 0, tzinfo=timezone.utc)
    handler = _handler_with_docs(
        {
            "name": "before-range",
            "environment": "production",
            "ingest_status": "ready",
            "reported": False,
            "time_added": boundary - timedelta(seconds=1),
        },
        {
            "name": "inside-range",
            "environment": "production",
            "ingest_status": "ready",
            "reported": False,
            "time_added": boundary + timedelta(hours=2),
        },
        {
            "name": "at-exclusive-end",
            "environment": "production",
            "ingest_status": "ready",
            "reported": False,
            "time_added": boundary + timedelta(days=1),
        },
    )

    rows = handler.get_samples(
        user_assays=None,
        user_envs=["production"],
        report=False,
        added_from=boundary,
        added_until=boundary + timedelta(days=1),
        use_cache=False,
    )

    assert [row["name"] for row in rows] == ["inside-range"]


def test_admin_search_includes_displayed_metadata_and_preserves_access_scope() -> None:
    """Extra searchable columns cannot expand assay or environment permissions."""
    handler = _handler_with_docs(
        {
            "name": "synthetic",
            "asp_id": "allowed",
            "environment": "testing",
            "ingest_status": "ready",
            "asp_group": "myeloid",
            "asp_category": "rna",
            "case": {"clarity_id": "synthetic-lab-id"},
            "updated_by": "synthetic-editor",
        },
        {
            "name": "restricted",
            "asp_id": "other",
            "environment": "production",
            "ingest_status": "ready",
            "asp_group": "myeloid",
            "asp_category": "rna",
            "case": {"clarity_id": "synthetic-lab-id"},
            "updated_by": "synthetic-editor",
        },
    )
    for term in ("MYELOID", "rna", "synthetic-lab-id", "synthetic-editor", "ready"):
        rows, total = handler.search_samples_for_admin(
            asp_ids=["allowed"], environments=["testing"], search_str=term
        )
        assert total == 1
        assert [row["name"] for row in rows] == ["synthetic"]


def test_search_samples_for_admin_returns_only_ready_docs_by_default() -> None:
    handler = _handler_with_docs(
        {
            "name": "ready-report",
            "asp_id": "ASP1",
            "environment": "production",
            "ingest_status": "ready",
            "report_num": 1,
        },
        {
            "name": "loading-report",
            "asp_id": "ASP1",
            "environment": "production",
            "ingest_status": "loading",
            "report_num": 1,
        },
    )

    rows, total = handler.search_samples_for_admin(
        asp_ids=["ASP1"], search_str="", page=1, per_page=30
    )

    assert total == 1
    assert [row["name"] for row in rows] == ["ready-report"]


def test_search_samples_for_admin_can_include_non_ready_docs() -> None:
    handler = _handler_with_docs(
        {
            "name": "ready-report",
            "asp_id": "ASP1",
            "environment": "production",
            "ingest_status": "ready",
            "report_num": 1,
        },
        {
            "name": "loading-report",
            "asp_id": "ASP1",
            "environment": "production",
            "ingest_status": "loading",
            "report_num": 1,
        },
    )

    rows, total = handler.search_samples_for_admin(
        asp_ids=["ASP1"],
        search_str="",
        page=1,
        per_page=30,
        ready_only=False,
    )

    assert total == 2
    assert [row["name"] for row in rows] == ["ready-report", "loading-report"]


def test_search_samples_for_admin_filters_environment_and_diagnosis_scope() -> None:
    handler = _handler_with_docs(
        {
            "name": "base-explicit",
            "asp_id": "ASP1",
            "diagnosis_id": "base",
            "environment": "production",
            "ingest_status": "ready",
        },
        {
            "name": "base-legacy",
            "asp_id": "ASP1",
            "environment": "production",
            "ingest_status": "ready",
        },
        {
            "name": "other-diagnosis",
            "asp_id": "ASP1",
            "diagnosis_id": "myeloid",
            "environment": "production",
            "ingest_status": "ready",
        },
        {
            "name": "other-environment",
            "asp_id": "ASP1",
            "diagnosis_id": "base",
            "environment": "testing",
            "ingest_status": "ready",
        },
    )

    rows, total = handler.search_samples_for_admin(
        asp_ids=["ASP1"],
        environments=["production"],
        diagnosis_id="base",
        search_str="base",
        page=1,
        per_page=30,
    )

    assert total == 2
    assert {row["name"] for row in rows} == {"base-explicit", "base-legacy"}


def test_search_samples_for_admin_with_empty_assay_scope_returns_no_documents() -> None:
    handler = _handler_with_docs(
        {
            "name": "ready-report",
            "asp_id": "ASP1",
            "environment": "production",
            "ingest_status": "ready",
        }
    )

    rows, total = handler.search_samples_for_admin(
        asp_ids=[], search_str="", page=1, per_page=30, ready_only=False
    )

    assert rows == []
    assert total == 0
