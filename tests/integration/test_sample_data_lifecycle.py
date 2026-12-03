"""Required transaction boundaries tested against a disposable MongoDB replica set."""

import os
from concurrent.futures import ThreadPoolExecutor
from types import MappingProxyType, SimpleNamespace
from uuid import uuid4

import pytest
from bson import ObjectId
from coyote.application.common.release_resources import capture_assay_resource
from coyote.application.ingest.service import InternalIngestService
from coyote_mongo.knowledgebase.oncokb_public_cache import OncoKbPublicCacheRepository
from coyote_mongo.repositories.base import BaseRepository
from coyote_mongo.repositories.ingest_gateway import IngestCollectionGateway
from coyote_mongo.repositories.ingest_jobs import IngestJobsRepository
from coyote_mongo.repositories.revision_rotation import rotate_active_revision
from coyote_mongo.repositories.sample_deletion import delete_all_sample_traces
from coyote_mongo.repositories.samples import SampleRepository
from pymongo import MongoClient

from tests.fixtures.mongo_settings import audit_context, mongo_runtime


def test_bulk_update_failure_aborts_all_documents(database, monkeypatch):
    repository = BaseRepository(SimpleNamespace(app=mongo_runtime()))
    collection = database.values
    repository.set_collection(collection)
    collection.insert_many([{"value": 0}, {"value": 0}])
    original = collection.update_many

    def fail(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("synthetic post-write failure")

    monkeypatch.setattr(collection, "update_many", fail)
    with pytest.raises(RuntimeError, match="post-write failure"):
        repository.update_many_atomic({}, {"$set": {"value": 1}})
    assert collection.count_documents({"value": 0}) == 2
    assert database.audit_outbox.count_documents({}) == 0


def test_bulk_insert_copies_input_mappings_and_audits_stored_ids(database):
    repository = BaseRepository(SimpleNamespace(app=mongo_runtime()))
    repository.set_collection(database.values)
    document = MappingProxyType({"value": "synthetic"})

    result = repository.insert_many_atomic(iter([document]))

    assert "_id" not in document
    assert database.values.find_one()["_id"] == result.inserted_ids[0]
    receipt = database.audit_outbox.find_one()["event"]
    assert receipt["metadata"]["document_ids"] == [str(result.inserted_ids[0])]


def test_public_catalogue_refresh_failure_restores_both_products(database, monkeypatch):
    repository = OncoKbPublicCacheRepository(
        SimpleNamespace(
            app=mongo_runtime(),
            oncokb_public_collection=database.oncokb_public,
            oncokb_genes_public_collection=database.oncokb_genes_public,
            oncokb_cancer_genes_public_collection=database.oncokb_cancer_genes_public,
        )
    )
    repository.gene_collection.insert_one({"gene": "OLD"})
    repository.cancer_gene_collection.insert_one({"gene": "OLD"})

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic pruning failure")

    monkeypatch.setattr(repository.gene_collection, "delete_many", fail)
    with pytest.raises(RuntimeError, match="pruning failure"):
        repository.refresh_gene_markers([{"gene": "NEW"}], [{"gene": "NEW"}])
    assert [doc["gene"] for doc in repository.gene_collection.find()] == ["OLD"]
    assert [doc["gene"] for doc in repository.cancer_gene_collection.find()] == ["OLD"]


def test_concurrent_revision_rotation_has_one_winner(database):
    collection = database.asp
    collection.insert_one({"asp_id": "synthetic", "version": 1, "is_active": True})

    def rotate(index):
        try:
            rotate_active_revision(
                collection,
                context=audit_context(),
                selector={"asp_id": "synthetic"},
                expected_version=1,
                new_document={"asp_id": "synthetic", "version": 2, "is_active": True},
                retire_fields={},
            )
            return "committed"
        except RuntimeError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(rotate, range(2))) == ["committed", "conflict"]
    assert collection.count_documents({"is_active": True}) == 1
    assert collection.count_documents({"version": 2}) == 1


@pytest.fixture
def database():
    uri = os.getenv("LIFECYCLE_TEST_MONGO_URI")
    if not uri:
        pytest.skip("Set LIFECYCLE_TEST_MONGO_URI for disposable transaction tests")
    client = MongoClient(uri, serverSelectionTimeoutMS=3000)
    database = client[f"coyote4_lifecycle_test_{uuid4().hex}"]
    try:
        yield database
    finally:
        client.drop_database(database.name)
        client.close()


@pytest.fixture
def service(database, monkeypatch):
    gateway = IngestCollectionGateway(
        context=audit_context(),
        collections={
            name: database[name]
            for name in (
                "samples",
                "variants",
                "cnvs",
                "anno_vep",
                "asp_configs",
                "assay_specific_panels",
                "assay_groups",
            )
        },
    )
    database.assay_groups.insert_one({"group_id": "demo", "is_active": True})
    panel = {
        "asp_id": "synthetic",
        "asp_group": "demo",
        "asp_category": "dna",
        "asp_family": "panel-dna",
        "version": 1,
        "is_active": True,
    }
    database.assay_specific_panels.insert_one(panel)
    database.asp_configs.insert_one(
        {
            "asp_id": "synthetic",
            "asp_group": "demo",
            "aspc_id": "synthetic::base::production",
            "diagnosis_id": "base",
            "environment": "production",
            "is_active": True,
            "version": 1,
            "analysis_types": ["SNV", "CNV"],
            "analysis_intents": ["somatic"],
            "filters": {},
            "assay_resource_release": capture_assay_resource(panel),
        }
    )
    service = InternalIngestService(
        collection_gateway=gateway,
        anno_vep_repository=SimpleNamespace(upsert_many=lambda *args, **kwargs: None),
        invalidate_dashboard_metrics=lambda: None,
    )
    monkeypatch.setattr(service, "_validate_payload_file_keys", lambda payload: payload)
    monkeypatch.setattr(service, "_validate_declared_file_resources", lambda payload: set())
    monkeypatch.setattr(service, "_validate_preload_matches_declared_files", lambda **kwargs: None)
    monkeypatch.setattr(service, "_normalize_collection_docs", lambda name, docs: docs)
    monkeypatch.setattr(
        service,
        "_parse_preload",
        lambda payload: {
            "snvs": [{"simple_id": "1:100:A:T"}],
            "cnvs": [{"genes": ["SYNTHETIC"]}],
        },
    )
    return service


def payload(**changes):
    return {
        "name": "SYNTHETIC",
        "asp_id": "synthetic",
        "diagnosis_id": "base",
        "environment": "production",
        "case_id": "synthetic-case",
        "sample_no": 1,
        "paired": False,
        "asp_family": "panel-dna",
        "asp_category": "dna",
        "pipeline": "SyntheticPipeline",
        "pipeline_version": "1.0.0",
        "files": {"vcf_files": {"path": "/synthetic/input.vcf"}},
        "case": {"id": "synthetic-case", "ffpe": False},
        **changes,
    }


def test_create_failure_aborts_all_writes(database, service, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("synthetic CNV failure")

    monkeypatch.setattr(service.collection_gateway.collection("cnvs"), "insert_many", fail)
    with pytest.raises(RuntimeError, match="CNV failure"):
        service.ingest_sample_bundle(payload())
    for name in ("samples", "variants", "cnvs"):
        assert database[name].count_documents({}) == 0


def test_update_failure_restores_original_evidence_and_metadata(database, service):
    created = service.ingest_sample_bundle(payload())
    before = {name: list(database[name].find()) for name in ("samples", "variants", "cnvs")}

    def fail_receipt(result, session):
        assert result["sample_id"] == created["sample_id"]
        raise RuntimeError("synthetic receipt failure")

    with pytest.raises(RuntimeError, match="receipt failure"):
        service.ingest_sample_bundle(
            payload(pipeline_version="2.0.0"), allow_update=True, record_completion=fail_receipt
        )
    assert before == {name: list(database[name].find()) for name in before}


def test_update_success_replaces_evidence_and_metadata_together(database, service):
    created = service.ingest_sample_bundle(payload())
    old_id = database.variants.find_one()["_id"]
    result = service.ingest_sample_bundle(payload(pipeline_version="2.0.0"), allow_update=True)
    assert result["sample_id"] == created["sample_id"]
    assert database.samples.find_one()["pipeline_version"] == "2.0.0"
    assert database.samples.find_one()["ingest_status"] == "ready"
    assert database.variants.count_documents({}) == 1
    assert database.variants.find_one()["_id"] != old_id


def test_job_receipt_is_atomic_with_bundle_and_fences_stale_worker(database, service):
    jobs = IngestJobsRepository(
        SimpleNamespace(app=mongo_runtime(), ingest_jobs_collection=database.ingest_jobs)
    )
    job_id = jobs.submit(source_payload=payload(), submitted_by="synthetic")
    job = jobs.claim(job_id, lease_seconds=10)
    with pytest.raises(RuntimeError, match="lease changed"):
        service.ingest_sample_bundle(
            payload(),
            record_completion=lambda result, session: jobs.complete(
                job_id, "stale-token", result, session
            ),
        )
    assert database.samples.count_documents({}) == 0
    assert jobs.get(job_id)["state"] == "running"
    result = service.ingest_sample_bundle(
        payload(),
        record_completion=lambda result, session: jobs.complete(
            job_id, job["lease_token"], result, session
        ),
    )
    assert jobs.get(job_id)["result"] == result
    assert jobs.get(job_id)["state"] == "succeeded"
    assert jobs.get(job_id)["source_payload"] is None


def test_ignored_duplicates_do_not_allow_partial_batch_failure(database):
    gateway = IngestCollectionGateway(
        context=audit_context(),
        collections={"samples": database.samples, "values": database.values},
    )
    database.values.insert_one({"_id": "existing"})
    result = gateway.insert_documents(
        "values", [{"_id": "first"}, {"_id": "existing"}, {"_id": "last"}], ignore_duplicates=True
    )
    assert result["inserted_count"] == 2
    assert database.values.count_documents({}) == 3
    with pytest.raises(Exception):
        gateway.insert_documents("values", [{"_id": "rolled-back"}, {"_id": "existing"}])
    assert database.values.find_one({"_id": "rolled-back"}) is None


def test_revision_rotation_failure_keeps_original_active(database, monkeypatch):
    collection = database.asp
    collection.insert_one({"asp_id": "synthetic", "version": 1, "is_active": True})
    monkeypatch.setattr(
        collection,
        "insert_one",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("synthetic failure")),
    )
    with pytest.raises(RuntimeError, match="synthetic failure"):
        rotate_active_revision(
            collection,
            context=audit_context(),
            selector={"asp_id": "synthetic"},
            expected_version=1,
            new_document={"asp_id": "synthetic", "version": 2, "is_active": True},
            retire_fields={},
        )
    assert database.asp.find_one()["is_active"] is True


@pytest.mark.parametrize(
    ("legacy_source", "fail"), [(None, False), ("v2", False), ("v3", False), ("v2", True)]
)
def test_sample_deletion_is_atomic_and_preserves_other_owners(
    database, monkeypatch, legacy_source, fail, tmp_path
):
    oid = ObjectId()
    sample = {"_id": oid, "name": "SYNTHETIC_DELETE"}
    if legacy_source:
        sample.update(
            legacy=True, legacy_source=legacy_source, ingested_by="coyote_hop.migration_service"
        )
    database.samples.insert_one(sample)
    specs = {
        "variant": "variants",
        "copy_number_variant": "cnvs",
        "d4_coverage": "d4_coverage",
        "coverage": "coverage",
        "translocation": "translocations",
        "fusion": "fusions",
        "biomarker": "biomarkers",
        "pgx": "pgx",
        "rna_expression": "rna_expression",
        "rna_classification": "rna_classification",
        "rna_quality": "rna_qc",
        "sample_comment": "sample_comments",
        "finding_comment": "finding_comments",
        "report": "reports",
        "reported_variant": "reported_variants",
    }
    repositories = {}
    for key, name in specs.items():
        field = (
            "sample_oid"
            if key in {"sample_comment", "finding_comment", "report", "reported_variant"}
            else "SAMPLE_ID"
        )
        database[name].insert_many(
            [{field: oid if field == "sample_oid" else str(oid)}, {field: "other-owner"}]
        )
        repositories[f"{key}_repository"] = SimpleNamespace(
            app=mongo_runtime(),
            get_collection=lambda collection=database[name]: collection,
            invalidate_dashboard_metrics=lambda: None,
        )
    artifact = tmp_path / "synthetic.html"
    artifact.write_text("synthetic report")
    database.reports.update_one(
        {"sample_oid": oid}, {"$set": {"filepath": str(artifact), "sample_version": 1}}
    )
    if legacy_source:
        database.reports.insert_one({"sample_oid": oid, "filepath": "static/reports/archived.pdf"})
    samples = SampleRepository(
        SimpleNamespace(
            app=mongo_runtime(),
            client=database.client,
            samples_collection=database.samples,
        )
    )
    monkeypatch.setattr(
        "coyote_mongo.repositories.sample_deletion.invalidate_samples_cache",
        lambda adapter: None,
    )
    if fail:
        monkeypatch.setattr(
            repositories["report_repository"].get_collection(),
            "delete_many",
            lambda *args, **kwargs: (_ for _ in ()).throw(
                RuntimeError("synthetic deletion failure")
            ),
        )
        with pytest.raises(RuntimeError, match="deletion failure"):
            delete_all_sample_traces(
                str(oid), sample_repository=samples, reports_root=tmp_path, **repositories
            )
    else:
        assert (
            delete_all_sample_traces(
                str(oid), sample_repository=samples, reports_root=tmp_path, **repositories
            )["sample_name"]
            == "SYNTHETIC_DELETE"
        )
    assert database.samples.count_documents({}) == (1 if fail else 0)
    assert database.report_artifact_erasure.count_documents({}) == (0 if fail else 1)
    assert database.audit_outbox.count_documents({}) == (0 if fail else 1)
    if not fail:
        erasure = database.report_artifact_erasure.find_one()
        receipt = database.audit_outbox.find_one()
        assert erasure["route"] == receipt["route"] == samples.audit_context.route
        assert receipt["event"]["event_type"] == "sample.deleted"
        assert receipt["event"]["resource"]["id"] == str(oid)
        assert receipt["event"]["metadata"]["report_artifacts_queued"] == 1
        assert receipt["event"]["metadata"]["historical_report_file_references"] == int(
            bool(legacy_source)
        )
    assert artifact.exists()
    for name in specs.values():
        expected = 1 if not fail else 2 + int(name == "reports" and bool(legacy_source))
        assert database[name].count_documents({}) == expected
