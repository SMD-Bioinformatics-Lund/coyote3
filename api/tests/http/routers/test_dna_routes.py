"""Behavior tests for DNA API route helpers and endpoints."""

from __future__ import annotations

from functools import partial
from types import SimpleNamespace

import pytest
from api_test_support import application_sdk as sdk_fixtures
from api_test_support import mock_collections as fx
from coyote.application.biomarker.biomarker_lookup import BiomarkerService
from coyote.application.classification.tiering import ResourceClassificationService
from coyote.application.common.assay_config import get_formatted_assay_config
from coyote.application.common.change_payload import change_payload
from coyote.application.dna import variant_analysis as dna_service_module
from coyote.application.dna.variant_analysis import DnaService
from coyote.application.interpretation import report_summary
from coyote.domain.dna import dna_variants
from coyote.domain.exceptions import AppError
from coyote_api.app.container import store
from coyote_api.app.main import app as api_app
from coyote_api.interfaces.http.v1.clinical.dna import biomarkers as biomarker_router
from coyote_api.interfaces.http.v1.clinical.dna import classifications as classification_router
from coyote_api.interfaces.http.v1.clinical.dna import small_variants as dna
from coyote_api.interfaces.http.v1.clinical.dna import translocations as translocation_router
from coyote_api.security import access
from coyote_api.security.access import ApiUser
from fastapi.routing import iter_route_contexts
from starlette.requests import Request


def _dna_service() -> DnaService:
    """Build a DNA service for route tests."""
    return DnaService(
        configuration_resolver=partial(
            get_formatted_assay_config,
            assay_panel_repository=store.assay_panel_repository,
            assay_configuration_repository=store.assay_configuration_repository,
        ),
        assay_panel_repository=store.assay_panel_repository,
        gene_list_repository=store.gene_list_repository,
        variant_repository=store.variant_repository,
        anno_vep_repository=getattr(
            store,
            "anno_vep_repository",
            SimpleNamespace(get_for_variant=lambda **_: None),
        ),
        blacklist_repository=store.blacklist_repository,
        copy_number_variant_repository=store.copy_number_variant_repository,
        oncokb_repository=store.oncokb_repository,
        annotation_repository=store.annotation_repository,
        fusion_repository=store.fusion_repository,
        translocation_repository=store.translocation_repository,
        biomarker_repository=store.biomarker_repository,
        bam_record_repository=store.bam_record_repository,
        vep_metadata_repository=store.vep_metadata_repository,
        sample_repository=store.sample_repository,
        expression_repository=store.expression_repository,
        civic_repository=store.civic_repository,
        brca_repository=store.brca_repository,
        iarc_tp53_repository=store.iarc_tp53_repository,
        cosmic_repository=SimpleNamespace(
            get_variant_evidence=lambda _variant, **_kwargs: {
                "kind": "small_variant",
                "match_count": 0,
                "records": [],
                "hallmarks": [],
                "actionability": [],
            }
        ),
    )


def _biomarker_service() -> BiomarkerService:
    """Build a biomarker service for route tests."""
    return BiomarkerService(
        biomarker_repository=store.biomarker_repository,
        assay_panel_repository=store.assay_panel_repository,
        assay_configuration_repository=store.assay_configuration_repository,
    )


def _classification_service() -> ResourceClassificationService:
    """Build a classification service for route tests."""
    assay_configuration_repository = SimpleNamespace(
        get_aspc_no_meta=lambda assay, profile, diagnosis: {
            **fx.assay_config_doc(),
            "_id": "aspc-1",
            "aspc_id": f"{assay}:{profile}:{diagnosis}",
            "asp_id": assay,
            "asp_group": "dna",
            "diagnosis_id": diagnosis,
            "environment": profile,
            "version": 1,
        }
    )
    assay_panel_repository = SimpleNamespace(
        get_asp=lambda asp_id: {
            "asp_id": asp_id,
            "asp_group": "dna",
            "asp_category": "dna",
            "asp_family": "panel-dna",
            "version": 1,
        }
    )
    return ResourceClassificationService(
        annotation_repository=store.annotation_repository,
        variant_repository=store.variant_repository,
        fusion_repository=store.fusion_repository,
        copy_number_variant_repository=store.copy_number_variant_repository,
        translocation_repository=store.translocation_repository,
        assay_panel_repository=assay_panel_repository,
        assay_configuration_repository=assay_configuration_repository,
        assay_group_repository=store.assay_group_repository,
        oncokb_repository=store.oncokb_repository,
    )


def test_change_payload_shape():
    payload = change_payload(sample_id="S1", resource="variant", resource_id="V1", action="flag")
    assert payload["status"] == "ok"
    assert payload["sample_id"] == "S1"
    assert payload["resource"] == "variant"
    assert payload["resource_id"] == "V1"
    assert payload["action"] == "flag"


def test_select_variant_transcript_uses_sample_vep_vault():
    """Manual transcript switching reads the sample-versioned VEP vault."""

    class _VariantRepo:
        def __init__(self):
            self.updated = None

        def get_variant(self, var_id):
            assert var_id == "V1"
            return {
                "_id": "V1",
                "SAMPLE_ID": "S1",
                "simple_id_hash": "hash-1",
                "INFO": {"selected_CSQ": {"Feature": "ENST1"}},
            }

        def update_selected_transcript(self, **kwargs):
            self.updated = kwargs
            return SimpleNamespace(matched_count=1, modified_count=1)

    class _AnnoVepRepo:
        def get_for_variant(self, *, genome_build, simple_id_hash, vep_version):
            assert genome_build == 37
            assert simple_id_hash == "hash-1"
            assert vep_version == "103"
            return {
                "CSQ": [
                    {"Feature": "ENST1", "SIFT": "tolerated"},
                    {"Feature": "ENST2", "SIFT": "deleterious", "PolyPhen": "probably_damaging"},
                ]
            }

    variant_repo = _VariantRepo()
    service = DnaService(
        configuration_resolver=partial(
            get_formatted_assay_config,
            assay_panel_repository=store.assay_panel_repository,
            assay_configuration_repository=store.assay_configuration_repository,
        ),
        assay_panel_repository=None,
        gene_list_repository=None,
        variant_repository=variant_repo,
        anno_vep_repository=_AnnoVepRepo(),
        blacklist_repository=None,
        copy_number_variant_repository=None,
        oncokb_repository=None,
        annotation_repository=None,
        fusion_repository=None,
        translocation_repository=None,
        biomarker_repository=None,
        bam_record_repository=None,
        vep_metadata_repository=None,
        sample_repository=None,
        expression_repository=None,
        civic_repository=None,
        brca_repository=None,
        iarc_tp53_repository=None,
        cosmic_repository=None,
    )

    sample = {"_id": "S1", "database_versions": {"vep": "103"}}
    missing_build = service.select_variant_transcript(
        sample=sample, var_id="V1", feature_id="ENST2"
    )
    assert not missing_build.ok and "genome build" in missing_build.error
    assert variant_repo.updated is None
    operation = service.select_variant_transcript(
        sample={**sample, "genome_build": 37},
        var_id="V1",
        feature_id="ENST2",
    )

    assert operation.matched_count == 1
    assert variant_repo.updated["selected_csq"]["Feature"] == "ENST2"
    assert variant_repo.updated["selected_csq"]["SIFT"] == "deleterious"
    assert "alternate_csq" not in variant_repo.updated
    assert variant_repo.updated["criteria"] == "manual_override"


def test_load_cnvs_for_sample_uses_collection_shaped_docs(monkeypatch):
    sample = fx.sample_doc()
    sample_filters = sample["filters"]
    cnv_rows = [fx.cnv_doc()]
    service = _dna_service()

    monkeypatch.setattr(
        store.copy_number_variant_repository, "get_sample_cnvs", lambda query: cnv_rows
    )
    monkeypatch.setattr(
        dna_service_module,
        "build_cnv_query",
        lambda sample_id, filters, policy=None: {
            "sample_id": sample_id,
            "policy": policy,
            **filters,
        },
    )
    monkeypatch.setattr(dna_service_module, "create_cnveffectlist", lambda cnv_effects: [])
    monkeypatch.setattr(dna_service_module, "cnv_organizegenes", lambda cnvs: cnvs)

    rows = service.load_cnvs_for_sample(
        sample=sample, sample_filters=sample_filters, filter_genes=["ERBB2"]
    )
    assert rows == cnv_rows


@pytest.mark.parametrize("analysis", ["HRD", "MSI", "TMB"])
def test_individual_measurement_route_success(monkeypatch, analysis):
    """Each endpoint exposes only its configured measurement fields."""
    sample = fx.sample_doc()
    biomarkers = [
        {
            "name": "source",
            "HRD": {"sum": 42},
            "MSIS": {"per": 0},
            "TMB": {"value": 12.4, "unit": "mut/Mb"},
        }
    ]
    service = _biomarker_service()
    monkeypatch.setattr(
        "coyote.application.biomarker.biomarker_lookup.get_formatted_assay_config",
        lambda *args, **kwargs: {"analysis_types": [analysis]},
    )

    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: sample)
    monkeypatch.setattr(
        store.biomarker_repository,
        "get_sample_biomarkers",
        lambda sample_id: biomarkers,
    )
    monkeypatch.setattr(biomarker_router, "convert_to_serializable", lambda payload: payload)

    handler = getattr(biomarker_router, f"list_dna_{analysis.lower()}")
    payload = handler(
        "S1", user=fx.api_user(), service=sdk_fixtures.sample_operations(service, fx.api_user())
    )
    assert payload["meta"]["count"] == 1
    field = "MSIS" if analysis == "MSI" else analysis
    assert set(payload[analysis.lower()][0]) == {"name", field}


def test_measurement_and_review_routes_are_module_gated():
    """Individual measurements and the assessment workspace share the DNA module gate."""
    from coyote_api.app.deps.modules import RequireModules

    paths = {route.path for route in biomarker_router.router.routes}
    assert paths == {
        f"/api/v1/samples/{{sample_id}}/{key}"
        for key in (
            "hrd",
            "msi",
            "tmb",
            "biomarkers",
            "biomarkers/{record_id}/assessments/{method}",
        )
    }
    assert all(
        any(
            isinstance(dependency.call, RequireModules)
            and "dna_analysis" in dependency.call.module_keys
            for dependency in route.dependant.dependencies
        )
        for route in biomarker_router.router.routes
    )


def test_show_dna_variant_not_found_raises_404(monkeypatch):
    service = _dna_service()
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: fx.sample_doc())
    monkeypatch.setattr(store.variant_repository, "get_variant", lambda var_id: None)

    with pytest.raises(AppError) as exc:
        dna.show_dna_variant(
            "S1",
            "V404",
            user=fx.api_user(),
            service=sdk_fixtures.finding_operations(service, "small_variant", fx.api_user()),
        )

    assert exc.value.status_code == 404
    assert exc.value.detail["error"] == "Variant not found"


def test_list_dna_variants_missing_asp_raises_specific_422(monkeypatch):
    """An unknown assay cannot resolve an operational release."""
    sample = fx.sample_doc()
    sample["name"] = "S1"
    sample["asp_id"] = "unknown_assay"
    service = _dna_service()
    request = SimpleNamespace(
        url=SimpleNamespace(path="/api/v1/samples/S1/small-variants"),
        query_params={},
    )

    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: sample)
    monkeypatch.setattr(store.assay_panel_repository, "get_asp", lambda assay_name: None)
    monkeypatch.setattr(
        store.assay_configuration_repository, "get_aspc_no_meta", lambda *args: None
    )

    with pytest.raises(AppError) as exc:
        dna.list_dna_variants(
            request=request,
            sample_id="S1",
            user=fx.api_user(),
            service=sdk_fixtures.finding_operations(service, "small_variant", fx.api_user()),
        )

    assert exc.value.status_code == 422
    assert "ASPC not registered for assay 'unknown_assay'" in exc.value.detail["error"]


def test_dna_sample_comment_suggestion_uses_filtered_summary(monkeypatch):
    """The sample-comment suggestion exposes the existing filtered DNA summary."""
    sample = {**fx.sample_doc(), "_id": "sample-1", "name": "S1"}
    captured = {}
    service = SimpleNamespace(
        list_variants_payload=lambda **kwargs: (
            captured.update(kwargs) or {"sample": sample, "ai_text": "Filtered clinical summary"}
        )
    )
    request = SimpleNamespace(
        url=SimpleNamespace(path="/api/v1/samples/S1/small-variants/comment-suggestion"),
        query_params={},
    )
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: sample)
    monkeypatch.setattr(dna, "convert_to_serializable", lambda payload: payload)

    payload = dna.dna_sample_comment_suggestion(
        request=request,
        sample_id="S1",
        user=fx.api_user(),
        service=sdk_fixtures.finding_operations(service, "small_variant", fx.api_user()),
    )

    assert captured["paginate"] is False
    assert payload == {
        "sample_id": "sample-1",
        "sample_name": "S1",
        "analysis": "dna",
        "suggested_text": "Filtered clinical summary",
    }


def test_list_dna_variants_missing_aspc_raises_specific_422(monkeypatch):
    """Missing ASPC should include the assay and environment in the error."""
    sample = fx.sample_doc()
    sample["name"] = "S1"
    sample["asp_id"] = "hema_gmsv1"
    sample["environment"] = "production"
    service = _dna_service()
    request = SimpleNamespace(
        url=SimpleNamespace(path="/api/v1/samples/S1/small-variants"),
        query_params={},
    )

    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: sample)
    monkeypatch.setattr(
        store.assay_panel_repository,
        "get_asp",
        lambda assay_name: {"assay_name": assay_name, "asp_group": "dna"},
    )
    monkeypatch.setattr(
        store.assay_configuration_repository,
        "get_aspc_no_meta",
        lambda assay_name, profile, diagnosis_id=None: None,
    )

    with pytest.raises(AppError) as exc:
        dna.list_dna_variants(
            request=request,
            sample_id="S1",
            user=fx.api_user(),
            service=sdk_fixtures.finding_operations(service, "small_variant", fx.api_user()),
        )

    assert exc.value.status_code == 422
    assert (
        exc.value.detail["error"]
        == "ASPC not registered for assay 'hema_gmsv1', diagnosis 'myeloid', environment 'production'"
    )


def test_show_dna_variant_handles_list_consequence_for_oncokb(monkeypatch):
    """Test show dna variant handles list consequence for oncokb."""
    sample = fx.sample_doc()
    sample["_id"] = "sample-1"
    variant = {
        "_id": "v1",
        "SAMPLE_ID": "sample-1",
        "CHROM": "7",
        "POS": 140453136,
        "REF": "A",
        "ALT": "T",
        "INFO": {
            "selected_CSQ": {
                "SYMBOL": "TP53",
                "Consequence": ["frameshift_variant", "splice_region_variant"],
                "HGVSp": "",
            }
        },
        "transcripts": [],
    }
    captured: dict = {"hgvsp": None}
    service = _dna_service()

    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: sample)
    monkeypatch.setattr(service, "configuration_resolver", lambda _sample: fx.assay_config_doc())
    monkeypatch.setattr(store.variant_repository, "get_variant", lambda var_id, **kwargs: variant)
    monkeypatch.setattr(
        store.blacklist_repository,
        "add_blacklist_data",
        lambda variants, assay_group, *, asp_id: variants,
    )
    monkeypatch.setattr(
        store.variant_repository, "get_variant_in_other_samples", lambda var, *, assay_access: []
    )
    monkeypatch.setattr(store.variant_repository, "hidden_var_comments", lambda var_id: False)
    monkeypatch.setattr(
        store.annotation_repository,
        "get_global_annotations",
        lambda variant, assay_group, diagnosis, **kwargs: ({}, None, [], []),
    )
    monkeypatch.setattr(
        store.annotation_repository,
        "get_latest_transcript_classifications",
        lambda *args, **kwargs: {},
    )
    monkeypatch.setattr(
        dna_service_module, "add_alt_class", lambda var, assay_group, diagnosis, **kwargs: var
    )
    monkeypatch.setattr(store.expression_repository, "get_expression_data", lambda transcripts: {})
    monkeypatch.setattr(store.civic_repository, "get_civic_data", lambda variant, desc: {})
    monkeypatch.setattr(store.civic_repository, "get_civic_gene_info", lambda symbol: {})
    monkeypatch.setattr(
        store.oncokb_repository,
        "get_oncokb_anno",
        lambda variant, oncokb_hgvsp: captured.__setitem__("hgvsp", oncokb_hgvsp) or {},
    )
    monkeypatch.setattr(store.oncokb_repository, "get_oncokb_action", lambda variant, hgvsp: {})
    monkeypatch.setattr(store.oncokb_repository, "get_oncokb_gene", lambda symbol: {})
    monkeypatch.setattr(store.brca_repository, "get_brca_data", lambda variant, assay_group: {})
    monkeypatch.setattr(store.iarc_tp53_repository, "find_iarc_tp53", lambda variant: {})
    monkeypatch.setattr(store.bam_record_repository, "get_bams", lambda sample_ids: {})
    monkeypatch.setattr(
        store.vep_metadata_repository, "get_variant_class_translations", lambda vep: {}
    )
    monkeypatch.setattr(store.vep_metadata_repository, "get_conseq_translations", lambda vep: {})
    monkeypatch.setattr(store.assay_panel_repository, "get_asp_group_mappings", lambda: {})
    monkeypatch.setattr(store.assay_panel_repository, "get_asp", lambda **kwargs: {})
    monkeypatch.setattr(dna, "convert_to_serializable", lambda payload: payload)

    payload = dna.show_dna_variant(
        "S1",
        "v1",
        user=fx.api_user(),
        service=sdk_fixtures.finding_operations(service, "small_variant", fx.api_user()),
    )

    assert payload["variant"]["_id"] == "v1"
    assert captured["hgvsp"] == ["Truncating Mutations"]

    ops = sdk_fixtures.finding_operations(service, "small_variant", fx.api_user())
    captured["hgvsp"] = None
    review = ops.review("v1")
    assert captured["hgvsp"] is None
    evidence = ops.knowledge("v1")
    occurrences = ops.occurrences("v1")
    for read in (ops.knowledge, ops.occurrences):
        with pytest.raises(AppError) as changed:
            read("v1", transcript="DIFFERENT")
        assert changed.value.status_code == 409
    assert payload == {
        **review,
        **evidence,
        "in_other_samples": occurrences,
        "in_other": occurrences,
    }
    monkeypatch.setattr(
        store.variant_repository,
        "get_variant",
        lambda *args, **kwargs: {**variant, "SAMPLE_ID": "other"},
    )
    for read in (ops.review, ops.knowledge, ops.occurrences):
        with pytest.raises(AppError) as exc:
            read("v1")
        assert exc.value.status_code == 404


def test_list_dna_variants_does_not_require_report_path(monkeypatch):
    sample = fx.sample_doc()
    snv_filters = sample.setdefault("filters", {}).setdefault("somatic", {}).setdefault("snv", {})
    snv_filters.update(
        {
            "max_freq": 1.0,
            "min_freq": 0.0,
            "max_control_freq": 0.5,
            "min_depth": 0,
            "min_alt_reads": 0,
            "max_popfreq": 0.5,
            "vep_consequences": [],
            "snvlists": [],
        }
    )

    assay_config = {
        **fx.assay_config_doc(asp_group="tumwgs"),
        "asp_group": "tumwgs",
        "analysis_types": [],
        "reporting": {},  # intentionally missing report_path
    }

    service = _dna_service()
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: sample)
    monkeypatch.setattr(service, "configuration_resolver", lambda _sample: assay_config)
    monkeypatch.setattr(
        store.assay_panel_repository, "get_asp", lambda asp_name: {"asp_name": asp_name}
    )
    monkeypatch.setattr(store.gene_list_repository, "get_isgl_by_ids", lambda ids: {})
    monkeypatch.setattr(dna_service_module, "get_filter_conseq_terms", lambda *args: [])
    monkeypatch.setattr(
        store.vep_metadata_repository, "get_consequence_group_map", lambda _version: {}
    )
    monkeypatch.setattr(
        dna_service_module,
        "build_query",
        lambda assay_group, params, **kwargs: {"assay_group": assay_group, **params, **kwargs},
    )
    monkeypatch.setattr(
        store.variant_repository,
        "case_variant_page",
        lambda query, *, select_page, af_only: select_page([]),
    )
    monkeypatch.setattr(
        store.variant_repository,
        "hydrate_finding_comments_many",
        lambda variants: variants,
    )
    monkeypatch.setattr(
        store.blacklist_repository,
        "add_blacklist_data",
        lambda variants, assay_group, *, asp_id: variants,
    )
    monkeypatch.setattr(
        dna_service_module,
        "add_global_annotations",
        lambda variants, assay_group, diagnosis, annotation_repository=None, **kwargs: (
            variants,
            [],
        ),
    )
    monkeypatch.setattr(store.bam_record_repository, "get_bams", lambda sample_ids: {})
    monkeypatch.setattr(
        store.vep_metadata_repository, "get_variant_class_translations", lambda vep: {}
    )
    monkeypatch.setattr(store.vep_metadata_repository, "get_conseq_translations", lambda vep: {})
    monkeypatch.setattr(store.sample_repository, "hidden_sample_comments", lambda sample_oid: False)
    monkeypatch.setattr(
        store.gene_list_repository, "get_isgl_by_asp", lambda assay, is_active=True: []
    )
    monkeypatch.setattr(dna, "convert_to_serializable", lambda payload: payload)

    req = SimpleNamespace(
        url=SimpleNamespace(path="/api/v1/samples/S1/small-variants"),
        query_params={},
    )
    payload = dna.list_dna_variants(
        req,
        "S1",
        user=fx.api_user(),
        service=sdk_fixtures.finding_operations(service, "small_variant", fx.api_user()),
    )

    assert payload["sample"]["name"] == sample["name"]
    assert payload["meta"]["count"] == 0


def test_classify_variant_mutation_calls_insert(monkeypatch):
    captured: dict = {}

    monkeypatch.setattr(
        store.variant_repository,
        "get_variant",
        lambda identity: {"_id": identity, "SAMPLE_ID": str(fx.sample_doc()["_id"])},
    )

    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: fx.sample_doc())
    monkeypatch.setattr(report_summary, "get_tier_classification", lambda form_data: 3)
    monkeypatch.setattr(
        dna_variants, "get_variant_nomenclature", lambda form_data: ("p", "TP53 p.R175H")
    )
    monkeypatch.setattr(
        store.annotation_repository,
        "insert_classified_variant",
        lambda variant, nomenclature, class_num, form_data, **kwargs: captured.update(
            {
                "variant": variant,
                "nomenclature": nomenclature,
                "class_num": class_num,
                "author": kwargs.get("author"),
            }
        ),
    )
    monkeypatch.setattr(classification_router, "convert_to_serializable", lambda payload: payload)

    payload = classification_router.classify_resource_change(
        "S1",
        payload={"id": "V1", "form_data": {"tier3": "on"}},
        user=fx.api_user(),
        service=sdk_fixtures.sample_operations(_classification_service(), fx.api_user()),
    )

    assert payload["status"] == "ok"
    assert captured["variant"] == "TP53 p.R175H"
    assert captured["class_num"] == 3


def test_set_variant_false_positive_bulk_prefers_json_payload(monkeypatch):
    calls: dict = {"mark": None, "unmark": None}
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: fx.sample_doc())
    monkeypatch.setattr(
        store.variant_repository,
        "get_variant",
        lambda var_id: {"_id": var_id, "SAMPLE_ID": str(fx.sample_doc()["_id"])},
    )
    monkeypatch.setattr(
        store.variant_repository,
        "set_sample_finding_flag",
        lambda **kwargs: calls.update(kwargs),
    )
    monkeypatch.setattr(dna, "convert_to_serializable", lambda payload: payload)

    payload = dna.set_variant_false_positive_bulk(
        "S1",
        apply=False,
        resource_ids=["ignored-query-id"],
        payload={"apply": True, "resource_ids": ["V1", "V2"]},
        user=fx.api_user(),
        service=sdk_fixtures.finding_operations(_dna_service(), "small_variant", fx.api_user()),
    )

    assert payload["status"] == "ok"
    assert calls["resource_ids"] == ["V1", "V2"]
    assert calls["sample_id"] == str(fx.sample_doc()["_id"])
    assert calls["flag"] == "fp"
    assert calls["value"] is True
    assert calls["unmark"] is None


def test_set_variant_irrelevant_bulk_remove_uses_json_payload(monkeypatch):
    calls: dict = {"mark": None, "unmark": None}
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: fx.sample_doc())
    monkeypatch.setattr(
        store.variant_repository,
        "get_variant",
        lambda var_id: {"_id": var_id, "SAMPLE_ID": str(fx.sample_doc()["_id"])},
    )
    monkeypatch.setattr(
        store.variant_repository,
        "set_sample_finding_flag",
        lambda **kwargs: calls.update(kwargs),
    )
    monkeypatch.setattr(dna, "convert_to_serializable", lambda payload: payload)

    payload = dna.set_variant_irrelevant_bulk(
        "S1",
        apply=True,
        resource_ids=["ignored-query-id"],
        payload={"apply": False, "resource_ids": ["V9"]},
        user=fx.api_user(),
        service=sdk_fixtures.finding_operations(_dna_service(), "small_variant", fx.api_user()),
    )

    assert payload["status"] == "ok"
    assert calls["mark"] is None
    assert calls["resource_ids"] == ["V9"]
    assert calls["sample_id"] == str(fx.sample_doc()["_id"])
    assert calls["flag"] == "irrelevant"
    assert calls["value"] is False


def test_set_variant_tier_bulk_apply_defaults_to_classification_only(monkeypatch):
    sample = fx.sample_doc()
    sample["_id"] = "sample-1"
    captured: dict = {"docs": None}
    variant = {
        "_id": "v1",
        "SAMPLE_ID": "sample-1",
        "CHROM": "7",
        "POS": 140453136,
        "REF": "A",
        "ALT": "T",
        "INFO": {
            "selected_CSQ": {
                "Feature": "NM_0000.1",
                "SYMBOL": "BRAF",
                "HGVSp": "p.V600E",
                "Consequence": [],
            }
        },
    }

    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: sample)
    monkeypatch.setattr(store.variant_repository, "get_variant", lambda variant_id: variant)
    monkeypatch.setattr(
        report_summary,
        "create_classified_variant_doc",
        lambda variant, nomenclature, class_num, variant_data, **kwargs: (
            pytest.fail("Classification annotations must not store a source field")
            if "source" in kwargs
            else {
                "variant": variant,
                "nomenclature": nomenclature,
                "class": class_num if "text" not in kwargs else None,
                "text": kwargs.get("text"),
                "variant_data": variant_data,
            }
        ),
    )
    monkeypatch.setattr(
        store.annotation_repository,
        "insert_annotation_bulk",
        lambda docs: captured.__setitem__("docs", docs),
    )
    monkeypatch.setattr(classification_router, "convert_to_serializable", lambda payload: payload)

    payload = classification_router.set_resource_tier_bulk(
        "S1",
        payload={
            "apply": True,
            "resource_ids": ["v1"],
            "resource_type": "small_variant",
            "assay_group": "solid",
            "diagnosis": "A",
            "tier": 3,
        },
        user=fx.api_user(),
        service=sdk_fixtures.sample_operations(_classification_service(), fx.api_user()),
    )

    assert payload["status"] == "ok"
    assert captured["docs"] is not None
    assert len(captured["docs"]) == 1
    assert any(doc.get("class") == 3 for doc in captured["docs"])
    assert set(captured["docs"][0]["variant_data"]) == {
        "asp_group",
        "namespace",
        "diagnosis_id",
        "gene",
        "transcript",
        "hgvsp",
        "hgvsc",
        "genomic",
        "genomic_hash",
    }
    assert captured["docs"][0]["variant_data"]["hgvsp"] == "p.V600E"
    assert captured["docs"][0]["variant_data"]["hgvsc"] is None


def test_set_variant_tier_bulk_remove_rejects_immutable_annotation(monkeypatch):
    sample = fx.sample_doc()
    sample["_id"] = "sample-1"
    captured: list[dict] = []
    variant = {
        "_id": "v1",
        "SAMPLE_ID": "sample-1",
        "CHROM": "7",
        "POS": 140453136,
        "REF": "A",
        "ALT": "T",
        "INFO": {
            "selected_CSQ": {
                "Feature": "NM_0000.1",
                "SYMBOL": "BRAF",
                "HGVSp": "p.V600E",
                "Consequence": [],
            }
        },
    }

    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: sample)
    monkeypatch.setattr(store.variant_repository, "get_variant", lambda variant_id: variant)
    monkeypatch.setattr(
        store.annotation_repository,
        "insert_annotation_bulk",
        lambda docs: pytest.fail("insert_annotation_bulk must not be called on tier remove"),
    )
    monkeypatch.setattr(classification_router, "convert_to_serializable", lambda payload: payload)

    with pytest.raises(AppError, match="immutable") as error:
        classification_router.set_resource_tier_bulk(
            "S1",
            payload={
                "apply": False,
                "resource_ids": ["v1"],
                "resource_type": "small_variant",
                "assay_group": "solid",
                "diagnosis": "A",
                "tier": 3,
            },
            user=fx.api_user(),
            service=sdk_fixtures.sample_operations(_classification_service(), fx.api_user()),
        )
    assert error.value.status_code == 409
    assert captured == []


def test_bulk_flag_routes_use_non_colliding_paths():
    paths = {route.path for route in iter_route_contexts(api_app.routes)}
    assert "/api/v1/samples/{sample_id}/small-variants/flags/false-positive" in paths
    assert "/api/v1/samples/{sample_id}/small-variants/flags/irrelevant" in paths
    assert "/api/v1/samples/{sample_id}/classifications/tier" in paths
    assert "/api/v1/samples/{sample_id}/classifications" in paths
    assert "/api/v1/samples/{sample_id}/annotations" in paths
    assert "/api/v1/samples/{sample_id}/small-variants/{var_id}/flags/false-positive" in paths
    assert "/api/v1/samples/{sample_id}/small-variants/comment-suggestion" in paths
    assert "/api/v1/samples/{sample_id}/small-variants/exports/snvs/context" in paths
    assert "/api/v1/samples/{sample_id}/cnvs/exports/context" in paths
    assert "/api/v1/samples/{sample_id}/translocations/exports/context" in paths
    assert "/api/v1/samples/{sample_id}/small-variants/exports/cnvs/context" not in paths
    assert "/api/v1/samples/{sample_id}/small-variants/exports/translocs/context" not in paths


def _route_test_user() -> ApiUser:
    """Route test user."""
    return ApiUser(
        id="u1",
        email="tester@example.com",
        fullname="Test User",
        username="tester",
        role="user",
        roles=["user"],
        access_level=9,
        permissions=["snv:manage"],
        asp_ids=["wgs"],
        asp_groups=["dna"],
        envs=["production"],
        asp_map={},
        auth_type=["local"],
    )


def test_bulk_fp_endpoint_dispatches_in_real_http_route(monkeypatch):
    monkeypatch.setattr(
        store.variant_repository,
        "get_variant",
        lambda identity: {
            **fx.variant_doc(),
            "_id": identity,
            "SAMPLE_ID": str(fx.sample_doc()["_id"]),
        },
    )
    captured: dict = {}
    service = _dna_service()
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: fx.sample_doc())
    monkeypatch.setattr(
        service,
        "set_variant_bulk_flag",
        lambda *, sample, resource_ids, apply, flag: captured.update(
            {"resource_ids": resource_ids, "apply": apply, "flag": flag}
        ),
    )
    monkeypatch.setattr(dna, "convert_to_serializable", lambda payload: payload)

    payload = dna.set_variant_false_positive_bulk(
        "S1",
        payload={"apply": True, "resource_ids": ["V1", "V2"], "resource_type": "small_variant"},
        user=_route_test_user(),
        service=sdk_fixtures.finding_operations(service, "small_variant", _route_test_user()),
    )

    assert payload["status"] == "ok"
    assert captured == {"resource_ids": ["V1", "V2"], "apply": True, "flag": "false_positive"}


def test_bulk_irrelevant_endpoint_dispatches_in_real_http_route(monkeypatch):
    monkeypatch.setattr(
        store.variant_repository,
        "get_variant",
        lambda identity: {
            **fx.variant_doc(),
            "_id": identity,
            "SAMPLE_ID": str(fx.sample_doc()["_id"]),
        },
    )
    captured: dict = {}
    service = _dna_service()
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: fx.sample_doc())
    monkeypatch.setattr(
        service,
        "set_variant_bulk_flag",
        lambda *, sample, resource_ids, apply, flag: captured.update(
            {"resource_ids": resource_ids, "apply": apply, "flag": flag}
        ),
    )
    monkeypatch.setattr(dna, "convert_to_serializable", lambda payload: payload)

    payload = dna.set_variant_irrelevant_bulk(
        "S1",
        payload={"apply": True, "resource_ids": ["V5"], "resource_type": "small_variant"},
        user=_route_test_user(),
        service=sdk_fixtures.finding_operations(service, "small_variant", _route_test_user()),
    )

    assert payload["status"] == "ok"
    assert captured == {"resource_ids": ["V5"], "apply": True, "flag": "irrelevant"}


def _download_test_user() -> ApiUser:
    """Build a user with download permissions for export endpoints."""
    return ApiUser(
        id="u1",
        email="tester@example.com",
        fullname="Test User",
        username="tester",
        role="user",
        roles=["user"],
        access_level=9,
        permissions=["snv:download", "cnv:download", "translocation:download"],
        asp_ids=["wgs"],
        asp_groups=["dna"],
        envs=["production"],
        asp_map={},
        auth_type=["local"],
    )


def test_snv_export_context_route_returns_typed_csv_payload(monkeypatch):
    """SNV export context endpoint returns generated CSV content and filename."""
    monkeypatch.setattr(access, "_decode_session_user", lambda _request: _download_test_user())
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: fx.sample_doc())
    monkeypatch.setattr(
        DnaService,
        "list_variants_payload",
        lambda self, **kwargs: {
            "display_sections_data": {
                "snvs": [
                    {
                        "CHROM": "chr7",
                        "POS": 140453136,
                        "REF": "A",
                        "ALT": "T",
                        "INFO": {
                            "selected_CSQ": {
                                "SYMBOL": "BRAF",
                                "HGVSp": "p.Val600Glu",
                                "HGVSc": "c.1799T>A",
                                "Consequence": ["missense_variant"],
                                "EXON": "15/18",
                                "INTRON": "",
                            }
                        },
                        "GT": [],
                        "FILTER": ["PASS"],
                        "classification": {"class": 3, "transcript": ""},
                    }
                ]
            }
        },
    )
    monkeypatch.setattr(dna, "convert_to_serializable", lambda payload: payload)

    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/samples/S1/small-variants/exports/snvs/context",
            "headers": [],
            "query_string": b"",
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
            "scheme": "http",
        }
    )
    body = dna.export_snv_csv_context(
        request=request,
        sample_id="S1",
        user=_download_test_user(),
        service=sdk_fixtures.finding_operations(
            _dna_service(), "small_variant", _download_test_user()
        ),
    )
    assert body["filename"].endswith(".filtered.snvs.csv")
    assert "hgvsp" in body["content"]
    assert "BRAF" in body["content"]


def test_transloc_export_context_route_returns_typed_csv_payload(monkeypatch):
    """Translocation export context endpoint returns generated CSV content and filename."""
    monkeypatch.setattr(access, "_decode_session_user", lambda _request: _download_test_user())
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: fx.sample_doc())
    monkeypatch.setattr(
        DnaService,
        "list_variants_payload",
        lambda self, **kwargs: {
            "display_sections_data": {
                "translocs": [
                    {
                        "CHROM": "chr9",
                        "POS": 133729451,
                        "ALT": "chr22:23632628",
                        "INFO": {
                            "PANEL": "DNA",
                            "MANE_ANN": {
                                "Gene_Name": "ABL1&BCR",
                                "Annotation": ["gene_fusion"],
                                "HGVSp": "p.X",
                                "HGVSc": "c.X",
                            },
                        },
                        "interesting": True,
                    }
                ]
            }
        },
    )
    monkeypatch.setattr(translocation_router, "convert_to_serializable", lambda payload: payload)

    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/samples/S1/translocations/exports/context",
            "headers": [],
            "query_string": b"",
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
            "scheme": "http",
        }
    )
    body = translocation_router.export_transloc_csv_context(
        request=request,
        sample_id="S1",
        user=_download_test_user(),
        service=sdk_fixtures.finding_operations(
            _dna_service(), "translocation", _download_test_user()
        ),
    )
    assert body["filename"].endswith(".filtered.translocs.csv")
    assert "gene_1" in body["content"]
    assert "ABL1" in body["content"]


def test_override_variant_blacklist_updates_variant(monkeypatch):
    """Override blacklist should update the per-sample variant flag."""
    monkeypatch.setattr(
        store.variant_repository,
        "get_variant",
        lambda identity: {
            **fx.variant_doc(),
            "_id": identity,
            "SAMPLE_ID": str(fx.sample_doc()["_id"]),
        },
    )
    calls: dict[str, object] = {}
    service = _dna_service()

    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: fx.sample_doc())
    monkeypatch.setattr(
        service,
        "set_variant_override_blacklist",
        lambda *, sample, var_id, override: calls.update({"var_id": var_id, "override": override}),
    )
    monkeypatch.setattr(dna, "convert_to_serializable", lambda payload: payload)

    payload = dna.override_variant_blacklist(
        "S1",
        "v1",
        user=fx.api_user(),
        service=sdk_fixtures.finding_operations(service, "small_variant", fx.api_user()),
    )

    assert calls == {"var_id": "v1", "override": True}
    assert payload["action"] == "override_blacklist"


def test_clear_variant_blacklist_override_updates_variant(monkeypatch):
    """Removing a blacklist override should restore the default blacklist behavior."""
    monkeypatch.setattr(
        store.variant_repository,
        "get_variant",
        lambda identity: {
            **fx.variant_doc(),
            "_id": identity,
            "SAMPLE_ID": str(fx.sample_doc()["_id"]),
        },
    )
    calls: dict[str, object] = {}
    service = _dna_service()

    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: fx.sample_doc())
    monkeypatch.setattr(
        service,
        "set_variant_override_blacklist",
        lambda *, sample, var_id, override: calls.update({"var_id": var_id, "override": override}),
    )
    monkeypatch.setattr(dna, "convert_to_serializable", lambda payload: payload)

    payload = dna.clear_variant_blacklist_override(
        "S1",
        "v1",
        user=fx.api_user(),
        service=sdk_fixtures.finding_operations(service, "small_variant", fx.api_user()),
    )

    assert calls == {"var_id": "v1", "override": False}
    assert payload["action"] == "clear_override_blacklist"


def test_remove_assay_blacklist_resolves_assay_from_owned_sample(monkeypatch):
    sample = fx.sample_doc()
    variant = {**fx.variant_doc(), "SAMPLE_ID": str(sample["_id"])}
    monkeypatch.setattr(store.variant_repository, "get_variant", lambda identity: variant)
    monkeypatch.setattr(sdk_fixtures, "load_sample", lambda sample_id, user: sample)
    service = _dna_service()
    calls = []
    monkeypatch.setattr(
        service, "remove_variant_from_assay_blacklist", lambda **kwargs: calls.append(kwargs)
    )
    payload = dna.remove_variant_from_assay_blacklist(
        "S1",
        "v1",
        user=fx.api_user(),
        service=sdk_fixtures.finding_operations(service, "small_variant", fx.api_user()),
    )
    assert calls == [{"variant": variant, "asp_id": sample["asp_id"]}]
    assert payload["action"] == "remove_assay_blacklist"


def test_remove_assay_blacklist_rejects_variant_from_another_sample(monkeypatch):
    monkeypatch.setattr(
        store.variant_repository, "get_variant", lambda identity: {"SAMPLE_ID": "other"}
    )
    service = _dna_service()
    with pytest.raises(AppError) as error:
        dna.remove_variant_from_assay_blacklist(
            "S1",
            "v1",
            user=fx.api_user(),
            service=sdk_fixtures.finding_operations(service, "small_variant", fx.api_user()),
        )
    assert error.value.status_code == 404
