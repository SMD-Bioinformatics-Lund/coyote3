# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Transactional deletion of sample-owned data, retaining shared clinical knowledge."""

from typing import Any

from coyote.contracts.operations import OperationResult
from coyote.domain.exceptions import AppError

from coyote_mongo.persistence import to_provider_id
from coyote_mongo.repositories.audit_outbox import enqueue_audit
from coyote_mongo.repositories.mutation_changes import domain_change
from coyote_mongo.repositories.report_artifact_erasure import enqueue_report_erasure
from coyote_mongo.results import operation_from_delete
from coyote_mongo.samples_cache import invalidate_samples_cache
from coyote_mongo.transactions import run_transaction


class SampleDeletionRepository:
    """Bind transactional sample deletion and artifact erasure to the owning repositories."""

    def __init__(self, store: Any, *, reports_root: Any) -> None:
        """Bind the deployment repositories and registered report-artifact root.

        Args:
            store: Initialized repositories sharing the application's MongoClient.
            reports_root: Configured directory containing generated report files.
        """
        self.repositories = {
            name: getattr(store, name)
            for name in (
                "sample_repository",
                "variant_repository",
                "copy_number_variant_repository",
                "d4_coverage_repository",
                "coverage_repository",
                "translocation_repository",
                "fusion_repository",
                "biomarker_repository",
                "pgx_repository",
                "rna_expression_repository",
                "rna_classification_repository",
                "rna_quality_repository",
                "sample_comment_repository",
                "finding_comment_repository",
                "report_repository",
                "reported_variant_repository",
            )
        }
        self.reports_root = reports_root

    def delete(self, sample_id: str) -> dict[str, Any]:
        """Delete sample-owned rows and enqueue artifact erasure in the existing transaction.

        Args:
            sample_id: Canonical serialized sample identifier.

        Returns:
            Committed deletion counts, sample name and queued artifact count.
        """
        return delete_all_sample_traces(
            sample_id, **self.repositories, reports_root=self.reports_root
        )


def delete_all_sample_traces(
    sample_id: str,
    *,
    sample_repository,
    variant_repository,
    copy_number_variant_repository,
    d4_coverage_repository,
    coverage_repository,
    translocation_repository,
    fusion_repository,
    biomarker_repository,
    pgx_repository,
    rna_expression_repository,
    rna_classification_repository,
    rna_quality_repository,
    sample_comment_repository,
    finding_comment_repository,
    report_repository,
    reported_variant_repository,
    reports_root=None,
) -> dict[str, object]:
    """Delete the sample anchor and every owned collection in a single commit.

    Shared annotation, reference data and audit records are retained. Generated report
    file erasure jobs commit with the deletion and are processed by the worker.
    ``sample_oid`` contracts permit provider IDs and their serialized representation.
    """
    if reports_root is None:
        reports_root = sample_repository.app.config["REPORTS_BASE_PATH"]
    oid = to_provider_id(sample_id)
    sample_key = {"SAMPLE_ID": str(sample_id)}
    reference_key = {"sample_oid": {"$in": [oid, str(sample_id)]}}
    owned = [
        ("variants", variant_repository, sample_key),
        ("cnvs", copy_number_variant_repository, sample_key),
        ("coverage", d4_coverage_repository, sample_key),
        ("coverage_intervals", coverage_repository, sample_key),
        ("translocs", translocation_repository, sample_key),
        ("fusions", fusion_repository, sample_key),
        ("biomarkers", biomarker_repository, sample_key),
        ("pgx", pgx_repository, sample_key),
        ("expression", rna_expression_repository, sample_key),
        ("classification", rna_classification_repository, sample_key),
        ("qc", rna_quality_repository, sample_key),
        ("comments", sample_comment_repository, reference_key),
        ("finding_comments", finding_comment_repository, reference_key),
        ("reported_variants", reported_variant_repository, reference_key),
        ("reports", report_repository, reference_key),
    ]

    def delete(session):
        """Delete the sample anchor and captured sample-owned collection records.

        Args:
            session: Transaction session shared by the anchor and dependent deletes.

        Returns:
            Deleted sample name and per-collection operation counts.

        Raises:
            AppError: With status 404 if the sample anchor no longer exists.
        """
        sample = sample_repository.get_collection().find_one_and_delete(
            {"_id": oid}, session=session
        )
        if sample is None:
            raise AppError(404, "Sample no longer exists.")
        artifact_count, historical_references = enqueue_report_erasure(
            report_repository.get_collection(),
            reference_key,
            context=sample_repository.audit_context,
            root=reports_root,
            sample_id=str(sample_id),
            session=session,
            migrated_sample=(
                sample.get("legacy") is True
                and sample.get("legacy_source") in ("v2", "v3")
                and sample.get("ingested_by") == "coyote_hop.migration_service"
            ),
        )
        results = []
        for name, repository, selector in owned:
            result = repository.get_collection().delete_many(selector, session=session)
            results.append({"collection": name, **operation_from_delete(result).to_dict()})
        results.append({"collection": "sample", **OperationResult(deleted_count=1).to_dict()})
        enqueue_audit(
            sample_repository.get_collection().database,
            session,
            context=sample_repository.audit_context,
            event_type="sample.deleted",
            resource_type="sample",
            resource_id=oid,
            change_set=domain_change(
                sample_repository.get_collection(), session, oid, before=sample, deleted=True
            ),
            metadata={
                "report_artifacts_queued": artifact_count,
                "historical_report_file_references": historical_references,
                "deleted_counts": [
                    {"collection": row["collection"], "deleted_count": row.get("deleted_count", 0)}
                    for row in results
                ],
            },
        )
        return {
            "sample_name": sample.get("name"),
            "results": results,
            "report_artifacts_queued": artifact_count,
            "historical_report_file_references": historical_references,
        }

    result = run_transaction(sample_repository.adapter.client, delete)
    try:
        invalidate_samples_cache(sample_repository.adapter)
        for repository in [sample_repository, *(item[1] for item in owned)]:
            repository.invalidate_dashboard_metrics()
    except Exception:
        sample_repository.app.logger.exception(
            "Sample deletion committed; cache invalidation failed"
        )
    return result
