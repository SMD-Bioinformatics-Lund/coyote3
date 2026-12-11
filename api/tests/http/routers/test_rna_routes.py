"""Behavior tests for RNA API routes using collection-shaped fixtures."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from api_test_support import application_sdk as sdk_fixtures
from api_test_support import mock_collections as fx
from coyote.application.common.change_payload import change_payload
from coyote.application.rna import expression_analysis as rna_service_module
from coyote.application.rna.expression_analysis import RnaService
from coyote.domain.exceptions import AppError
from coyote_api.app.container import store
from coyote_api.app.main import app as api_app
from coyote_api.interfaces.http.v1.clinical.common.analysis_query import analysis_query_from_request
from coyote_api.interfaces.http.v1.clinical.rna import fusions as rna
from fastapi.routing import iter_route_contexts


class _Req:
    """Provide  Req behavior."""

    class _URL:
        """Provide  URL behavior."""

        path = "/api/v1/samples/S1/fusions"

    url = _URL()
    query_params = {}


def _rna_service() -> RnaService:
    return RnaService(
        assay_panel_repository=store.assay_panel_repository,
        gene_list_repository=store.gene_list_repository,
        diagnosis_repository=store.assay_diagnosis_repository,
        sample_repository=store.sample_repository,
        fusion_repository=store.fusion_repository,
        rna_expression_repository=store.rna_expression_repository,
        rna_classification_repository=store.rna_classification_repository,
        rna_quality_repository=store.rna_quality_repository,
        annotation_repository=store.annotation_repository,
        reported_variant_repository=store.reported_variant_repository,
        report_repository=store.report_repository,
        cosmic_repository=SimpleNamespace(
            get_fusion_evidence=lambda _fusion: {
                "kind": "fusion",
                "match_count": 0,
                "records": [],
                "hallmarks": [],
                "actionability": [],
            }
        ),
    )


def test_rna_runtime_factory_binds_diagnoses_and_governed_queries():
    """Runtime RNA listing shares the diagnosis and query repositories used by reports."""
    service = RnaService.from_store(store)
    assert service.workflow.diagnosis_repository is store.assay_diagnosis_repository
    assert service.workflow.query_rule_service.repository is store.query_rule_repository


def test_change_payload_shape():
    payload = change_payload(sample_id="S1", resource="fusion", resource_id="F1", action="flag")
    assert payload["status"] == "ok"
    assert payload["resource"] == "fusion"
    assert payload["resource_id"] == "F1"


@pytest.mark.parametrize("paginate", [True, False])
def test_list_rna_fusions_success(monkeypatch, paginate):
    sample = {**fx.sample_doc(), "asp_category": "rna"}
    assay_config = {
        **fx.assay_config_doc(asp_group="rna", asp_category="rna"),
        "analysis_types": ["FUSION"],
    }
    merged_sample = {**sample, "filters": {"min_spanning_reads": 3, "min_spanning_pairs": 2}}
    filter_context = {
        "checked_fusionlists": ["gl1"],
        "genes_covered_in_panel": {"gl1": ["EML4", "ALK"]},
        "filter_genes": ["EML4", "ALK"],
    }
    fusions = [fx.fusion_doc()]
    service = _rna_service()

    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: sample)
    monkeypatch.setattr(
        rna_service_module, "get_formatted_assay_config", lambda s, **kwargs: assay_config
    )
    monkeypatch.setattr(
        rna_service_module.RNAWorkflowService,
        "merge_and_normalize_sample_filters",
        lambda self, s, a, sid, lists: (merged_sample, merged_sample["filters"]),
    )
    monkeypatch.setattr(
        store.assay_panel_repository,
        "get_asp",
        lambda asp_name: {"asp_id": "asp1", "asp_group": "rna"},
    )
    monkeypatch.setattr(
        store.gene_list_repository,
        "get_isgl_by_asp",
        lambda assay, is_active=True, list_type=None, adhoc=None: [fx.isgl_doc()],
    )
    monkeypatch.setattr(
        store.gene_list_repository,
        "get_isgl_by_ids",
        lambda identifiers: {"gl1": fx.isgl_doc()},
    )
    monkeypatch.setattr(store.sample_repository, "hidden_sample_comments", lambda oid: False)
    monkeypatch.setattr(
        rna_service_module.RNAWorkflowService,
        "compute_filter_context",
        lambda self, sample, sample_filters, assay_panel_doc, selected_list_docs: filter_context,
    )
    monkeypatch.setattr(
        rna_service_module.RNAWorkflowService,
        "build_fusion_list_query",
        lambda self, **kwargs: {"query": "ok"},
    )
    monkeypatch.setattr(store.fusion_repository, "get_sample_fusions", lambda query: fusions)
    monkeypatch.setattr(
        store.fusion_repository,
        "hydrate_finding_comments_many",
        lambda findings: findings,
    )
    monkeypatch.setattr(
        rna_service_module,
        "add_global_annotations",
        lambda fusions, assay_group, diagnosis, annotation_repository=None, **kwargs: (
            fusions,
            fusions,
        ),
    )
    monkeypatch.setattr(
        rna_service_module.RNAWorkflowService,
        "attach_rna_analysis_sections",
        lambda self, s: s,
    )
    evaluator = Mock(side_effect=ValueError("No active published clinical rule set"))
    service.clinical_rule_service = SimpleNamespace(evaluate=evaluator)
    monkeypatch.setattr(rna, "convert_to_serializable", lambda payload: payload)

    payload = service.list_fusions_payload(
        query=analysis_query_from_request(_Req()), sample=sample, paginate=paginate
    )
    assert payload["meta"]["count"] == 1
    assert payload["fusions"][0]["gene1"] == fusions[0]["gene1"]
    assert payload["ai_text"] == ""
    evaluator.assert_not_called()
    with pytest.raises(ValueError, match="No active published clinical rule set"):
        service.list_fusions_payload(
            query=analysis_query_from_request(_Req()),
            sample=sample,
            paginate=False,
            include_report_context=True,
        )


def test_list_rna_fusions_rejects_dna_samples(monkeypatch):
    """RNA fusion endpoints return a clear client error for DNA samples."""
    service = _rna_service()
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: fx.sample_doc())

    with pytest.raises(AppError) as exc:
        rna.list_rna_fusions(
            _Req(),
            "S1",
            user=fx.api_user(),
            service=sdk_fixtures.finding_operations(service, "fusion", fx.api_user()),
        )

    assert exc.value.status_code == 422
    assert exc.value.detail["error"] == "RNA fusion analysis is unavailable for this sample"


def test_rna_sample_comment_suggestion_uses_filtered_summary(monkeypatch):
    """The sample-comment suggestion exposes the existing filtered RNA summary."""
    sample = {**fx.sample_doc(), "_id": "sample-1", "name": "S1", "asp_category": "rna"}
    captured = {}
    service = SimpleNamespace(
        list_fusions_payload=lambda **kwargs: (
            captured.update(kwargs) or {"sample": sample, "ai_text": "Filtered fusion summary"}
        )
    )
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: sample)
    monkeypatch.setattr(rna, "convert_to_serializable", lambda payload: payload)

    payload = rna.rna_sample_comment_suggestion(
        request=_Req(),
        sample_id="S1",
        user=fx.api_user(),
        service=sdk_fixtures.finding_operations(service, "fusion", fx.api_user()),
    )

    assert captured["paginate"] is False
    assert captured["include_report_context"] is True
    assert payload == {
        "sample_id": "sample-1",
        "sample_name": "S1",
        "analysis": "rna",
        "suggested_text": "Filtered fusion summary",
    }


def test_show_rna_fusion_not_found_raises_404(monkeypatch):
    service = _rna_service()
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: fx.sample_doc())
    monkeypatch.setattr(store.fusion_repository, "get_fusion", lambda fusion_id: None)

    with pytest.raises(AppError) as exc:
        rna.show_rna_fusion(
            "S1",
            "F404",
            user=fx.api_user(),
            service=sdk_fixtures.finding_operations(service, "fusion", fx.api_user()),
        )

    assert exc.value.status_code == 404
    assert exc.value.detail["error"] == "Fusion not found"


def test_restful_rna_mutation_routes_are_registered():
    paths = {route.path for route in iter_route_contexts(api_app.routes)}
    assert "/api/v1/samples/{sample_id}/fusions/{fusion_id}/flags/false-positive" in paths
    assert (
        "/api/v1/samples/{sample_id}/fusions/{fusion_id}/selection/{callidx}/{num_calls}" in paths
    )
    assert "/api/v1/samples/{sample_id}/fusions/{fusion_id}/comments/{comment_id}/hidden" in paths
    assert "/api/v1/samples/{sample_id}/fusions/flags/false-positive" in paths
    assert "/api/v1/samples/{sample_id}/fusions/flags/irrelevant" in paths
    assert "/api/v1/samples/{sample_id}/fusions/flags/blacklisted" in paths
    assert "/api/v1/samples/{sample_id}/fusions/{fusion_id}/flags/blacklisted" in paths
    assert "/api/v1/samples/{sample_id}/fusions/comment-suggestion" in paths
    assert "/api/v1/samples/{sample_id}/rna-analysis" in paths


def test_read_rna_analysis_returns_independent_records(monkeypatch):
    """The WTS views read expression, classification, and QC by sample ObjectId."""
    sample = {**fx.sample_doc(), "_id": "sample-oid", "name": "RNA_1", "asp_category": "rna"}
    service = SimpleNamespace(
        rna_analysis_payload=lambda **kwargs: {
            "sample_id": "sample-oid",
            "sample_name": "RNA_1",
            "expression": {"sample": [{"hgnc_symbol": "CD19", "z": 2.5}]},
            "classification": {"classifier_results": [{"class": "DUX4-high", "score": 0.8}]},
            "quality": {"mapped_pct": 97.4},
        }
    )
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: sample)
    monkeypatch.setattr(rna, "convert_to_serializable", lambda payload: payload)

    payload = rna.read_rna_analysis(
        "RNA_1",
        user=fx.api_user(),
        service=sdk_fixtures.finding_operations(service, "fusion", fx.api_user()),
    )

    assert payload["sample_id"] == "sample-oid"
    assert payload["expression"]["sample"][0]["hgnc_symbol"] == "CD19"
    assert payload["classification"]["classifier_results"][0]["class"] == "DUX4-high"


def test_rna_analysis_service_reads_each_sample_owned_repository(monkeypatch):
    """RNA analysis aggregation uses the canonical repository methods."""
    service = _rna_service()
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(
        store.rna_expression_repository,
        "get_rna_expression",
        lambda sample_id: calls.append(("expression", sample_id)) or {"sample": []},
    )
    monkeypatch.setattr(
        store.rna_classification_repository,
        "get_rna_classification",
        lambda sample_id: calls.append(("classification", sample_id)) or {"classifier_results": []},
    )
    monkeypatch.setattr(
        store.rna_quality_repository,
        "get_rna_qc",
        lambda sample_id: calls.append(("quality", sample_id)) or {"mapped_pct": 98.2},
    )

    payload = service.rna_analysis_payload(sample={"_id": "rna-oid", "name": "RNA_1"})

    assert calls == [
        ("expression", "rna-oid"),
        ("classification", "rna-oid"),
        ("quality", "rna-oid"),
    ]
    assert payload["quality"]["mapped_pct"] == 98.2

    calls.clear()
    rows = service.rna_analysis_payload(
        sample={"_id": "rna-oid", "name": "RNA_1"}, include_quality=False
    )
    assert rows == {**payload, "quality": {}}
    assert calls == [("expression", "rna-oid"), ("classification", "rna-oid")]
