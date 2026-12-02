"""Configuration previews preserve context and apply only the reviewed sample version."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from coyote.application.common.assay_context import build_assay_context
from coyote.application.common.release_resources import capture_assay_resource, capture_gene_lists
from coyote.application.sample.catalog import SampleCatalogService
from coyote.domain.exceptions import AppError


@pytest.fixture
def flow():
    sample = {
        "_id": "sample-1",
        "asp_id": "demo-solid_gmsv3",
        "diagnosis_id": "breast",
        "environment": "validation",
        "asp_category": "dna",
        "version": 7,
        "analysis_intents": ["somatic"],
        "filters": {"somatic": {"snv": {"min_depth": 100, "snvlists": ["breast"]}}},
    }
    panel = {
        "asp_id": "demo-solid_gmsv3",
        "asp_group": "solid",
        "asp_category": "dna",
        "asp_family": "panel-dna",
        "version": 1,
        "covered_genes": ["TP53"],
    }
    lists = [{"isgl_id": "breast", "version": 1, "list_type": ["snv"], "genes": ["TP53"]}]

    def configuration(version, depth):
        result = {
            "_id": f"configuration-{version}",
            "aspc_id": "solid_breast_validation",
            "version": version,
            "asp_id": "demo-solid_gmsv3",
            "asp_group": "solid",
            "asp_category": "dna",
            "diagnosis_id": "breast",
            "environment": "validation",
            "analysis_types": ["SNV"],
            "analysis_intents": ["somatic"],
            "filters": {"somatic": {"snv": {"min_depth": depth, "snvlists": ["breast"]}}},
            "assay_resource_release": capture_assay_resource(panel),
            "gene_list_release": capture_gene_lists(lists),
        }
        result["aspc_resolution"] = {
            "context": build_assay_context(sample, panel, result),
            "resolved_diagnosis_id": "breast",
            "used_base_configuration": False,
            "warning": None,
        }
        return result

    old, candidate = configuration(1, 30), configuration(2, 50)
    service = object.__new__(SampleCatalogService)
    service.assay_diagnosis_repository = SimpleNamespace(
        get_display_name={"breast": "Breast cancer"}.get
    )
    service._get_formatted_assay_config = lambda sample, use_sample_revision=True: (
        old if use_sample_revision else candidate
    )
    service.sample_repository = SimpleNamespace(update_sample_filters=Mock())
    return service, sample, candidate


@pytest.mark.parametrize("retain,depth", [(False, 50), (True, 100)])
def test_preview_is_read_only_and_explicitly_resets_or_retains_overrides(flow, retain, depth):
    service, sample, _ = flow
    original = deepcopy(sample)
    preview = service.preview_latest_aspc(sample=sample, retain_overrides=retain)
    assert preview["filters_after"]["somatic"]["snv"]["min_depth"] == depth
    assert preview["expected_version"] == 7
    assert preview["configuration_id"] == "configuration-2"
    assert sample == original
    service.sample_repository.update_sample_filters.assert_not_called()


def test_preview_rejects_list_that_loses_snv_support(flow):
    service, sample, candidate = flow
    candidate["gene_list_release"] = capture_gene_lists(
        [{"isgl_id": "breast", "version": 2, "list_type": ["cnv"], "genes": ["TP53"]}]
    )
    with pytest.raises(AppError, match="do not support SNV"):
        service.preview_latest_aspc(sample=sample, retain_overrides=True)
    service.sample_repository.update_sample_filters.assert_not_called()


@pytest.mark.parametrize(
    "version,identifier,reason",
    [
        (6, "configuration-2", "Reviewed"),
        (7, "configuration-1", "Reviewed"),
        (7, "configuration-2", " "),
    ],
)
def test_apply_rejects_stale_sample_release_or_missing_reason(flow, version, identifier, reason):
    service, sample, _ = flow
    with pytest.raises(AppError):
        service.apply_latest_aspc(
            sample=sample, expected_version=version, configuration_id=identifier, reason=reason
        )
    service.sample_repository.update_sample_filters.assert_not_called()


def test_apply_passes_exact_release_and_version_to_atomic_write(flow):
    service, sample, candidate = flow
    service.apply_latest_aspc(
        sample=sample,
        expected_version=7,
        configuration_id="configuration-2",
        reason="Validated thresholds",
        retain_overrides=False,
    )
    args, kwargs = service.sample_repository.update_sample_filters.call_args
    assert args[0] == "sample-1"
    assert args[1]["somatic"]["snv"]["min_depth"] == 50
    assert kwargs["expected_version"] == 7
    assert kwargs["aspc"]["_id"] == "configuration-2"
    assert "aspc_resolution" not in kwargs
    assert kwargs["settings_reason"] == "Validated thresholds"


def test_pinned_list_membership_and_partial_sample_overrides_are_reviewed_before_applying(flow):
    service, sample, candidate = flow
    sample["current_aspc_id"] = "configuration-1"
    sample["filters"]["somatic"]["snv"]["snvlists"] = ["breast", "retired-list"]
    candidate["gene_list_release"] = capture_gene_lists(
        [{"isgl_id": "breast", "version": 2, "list_type": ["snv"], "genes": ["TP53", "BRCA1"]}]
    )
    preview = service.preview_latest_aspc(sample=sample)
    assert preview["previous_configuration"]["version"] == 1
    assert preview["gene_list_changes"] == [
        dict(
            isgl_id="breast", previous_version=1, version=2, added_genes=["BRCA1"], removed_genes=[]
        ),
    ]
    assert preview["incompatible_overrides"] == ["somatic.snv.snvlists: retired-list"]
    args = dict(
        sample=sample,
        expected_version=7,
        configuration_id="configuration-2",
        reason="Review expanded list",
    )
    with pytest.raises(AppError, match="incompatible"):
        service.apply_latest_aspc(**args)
    service.sample_repository.update_sample_filters.assert_not_called()
    service.apply_latest_aspc(**args, accept_incompatible_overrides=True)
    write = service.sample_repository.update_sample_filters.call_args
    assert write.args[1]["somatic"]["snv"]["snvlists"] == ["breast"]
    assert write.args[1]["somatic"]["snv"]["min_depth"] == 100
    assert write.kwargs["aspc"]["_id"] == "configuration-2"


def test_unpinned_sample_does_not_infer_historical_genes_from_active_list(flow):
    service, sample, _ = flow
    preview = service.preview_latest_aspc(sample=sample)
    assert preview["previous_configuration"] is None
    assert preview["gene_list_changes"] == []


def test_first_configuration_for_a_legacy_sample_has_no_invented_prior_defaults(flow):
    service, sample, candidate = flow
    candidate["analysis_intents"].append("germline")
    candidate["filters"]["germline"] = {"snv": {"min_depth": 42}}
    service._get_formatted_assay_config = lambda sample, **kwargs: candidate
    sample["filters"] = None
    preview = service.preview_latest_aspc(sample=sample)
    assert preview["filters_before"] is None
    assert preview["changed_components"] == []
    assert preview["filters_after"]["germline"]["snv"]["min_depth"] == 42
    sample["filters"] = {"somatic": {"snv": {"min_alt_reads": 0, "snvlists": []}}}
    preview = service.preview_latest_aspc(sample=sample)
    assert preview["filters_after"]["somatic"]["snv"]["min_alt_reads"] == 0
    assert preview["filters_after"]["somatic"]["snv"]["snvlists"] == []


def test_reset_filters_does_not_assign_a_configuration_to_an_unpinned_sample(flow):
    service, sample, active = flow
    service.sample_repository.reset_sample_settings = Mock()
    service.reset_sample_filters(sample=sample, assay_config=active)
    write = service.sample_repository.reset_sample_settings.call_args
    assert write.args[1]["somatic"]["snv"]["min_depth"] == 50
    assert write.kwargs.get("aspc") is None
    assert write.kwargs["expected_version"] == sample["version"]


def test_germline_workspace_uses_its_enabled_defaults_and_saves_lists_to_the_same_intent(flow):
    service, sample, release = flow
    release["analysis_intents"] = ["somatic", "germline"]
    release["filters"]["germline"] = {"snv": {"min_alt_reads": 8, "snvlists": ["breast"]}}
    sample.update(analysis_intents=["germline"], filters={"germline": {"snv": {"min_depth": 75}}})
    service._get_formatted_assay_config = lambda sample, **kwargs: release
    service.variant_repository = Mock(get_variant_stats=Mock(return_value={"variants": 0}))
    service.copy_number_variant_repository = Mock(get_sample_cnvs=Mock(return_value=[]))
    service.fusion_repository = Mock(get_sample_fusions=Mock(return_value=[]))
    service.translocation_repository = Mock(get_sample_translocations=Mock(return_value=[]))
    service.biomarker_repository = Mock(get_sample_biomarkers=Mock(return_value=[]))
    service.sample_comment_repository = None
    context = service.edit_context_payload(sample=sample)
    assert context["diagnosis_display_name"] == "Breast cancer"
    filters = context["sample"]["filters"]
    assert set(filters) == {"germline"}
    assert filters["germline"]["snv"]["min_depth"] == 75
    assert filters["germline"]["snv"]["min_alt_reads"] == 8
    assert context["selected_gene_panels"]["snv"]["selected_ids"] == ["breast"]
    assert context["aspc_update"]["current_version"] is None
    service.apply_genelists(
        sample=sample, sample_id="sample-1", target="snv", payload={"isgl_ids": ["breast"]}
    )
    stored = service.sample_repository.update_sample_filters.call_args.args[1]
    assert set(stored) == {"germline"}
    assert stored["germline"]["snv"]["snvlists"] == ["breast"]
    assert stored["germline"]["snv"]["min_alt_reads"] == 8


def test_clearing_an_inherited_adhoc_list_persists_an_explicit_empty_selection(flow):
    service, sample, release = flow
    release["filters"]["somatic"]["snv"]["adhoc_genes"] = {"label": "focus", "genes": ["TP53"]}
    service._get_formatted_assay_config = lambda sample: release
    sample["filters"] = None
    service.clear_adhoc_genes(sample=sample, sample_id="sample-1", target="snv")
    stored = service.sample_repository.update_sample_filters.call_args.args[1]["somatic"]["snv"]
    assert stored["adhoc_genes"] == {}
    assert stored["min_depth"] == release["filters"]["somatic"]["snv"]["min_depth"]


@pytest.mark.parametrize("target", ["fusion", "all", "typo"])
def test_an_invalid_dna_list_target_cannot_change_the_snv_selection(flow, target):
    service, sample, _ = flow
    with pytest.raises(AppError) as exc:
        service.apply_genelists(
            sample=sample, sample_id="sample-1", target=target, payload={"isgl_ids": []}
        )
    assert exc.value.status_code == 400
    service.sample_repository.update_sample_filters.assert_not_called()


def test_new_selection_does_not_report_unchanged_list_membership_as_a_gene_edit(flow):
    service, sample, _ = flow
    sample["current_aspc_id"] = "configuration-1"
    sample["filters"]["somatic"]["snv"]["snvlists"] = []
    preview = service.preview_latest_aspc(sample=sample, retain_overrides=False)
    assert preview["gene_list_changes"] == []
    assert preview["filters_after"]["somatic"]["snv"]["snvlists"] == ["breast"]


def test_list_revision_with_only_a_label_change_has_no_gene_diff(flow):
    service, sample, candidate = flow
    sample["current_aspc_id"] = "configuration-1"
    candidate["gene_list_release"] = capture_gene_lists(
        [
            {
                "isgl_id": "breast",
                "version": 2,
                "displayname": "Breast panel",
                "list_type": ["snv"],
                "genes": ["TP53"],
            }
        ]
    )
    preview = service.preview_latest_aspc(sample=sample)
    assert "gene_list_release" in preview["changed_components"]
    assert preview["gene_list_changes"] == []


@pytest.mark.parametrize("failure", ["missing_configuration", "unavailable_list"])
def test_overview_retains_saved_settings_when_review_cannot_resolve_resources(flow, failure):
    service, sample, release = flow
    if failure == "missing_configuration":
        service._get_formatted_assay_config = Mock(
            side_effect=AppError(422, "No active configuration", category="setup")
        )
    else:
        service._get_formatted_assay_config = Mock(return_value=release)
        sample["filters"]["somatic"]["snv"]["snvlists"] = ["historical"]
        service.variant_repository = Mock()
    before = deepcopy(sample)
    context = service.edit_context_payload(sample=sample)
    assert context["sample"] == before and context["overview_warning"]
    assert context["diagnosis_display_name"] == "Breast cancer"
    assert "analysis_counts_filtered" not in context
    service.sample_repository.update_sample_filters.assert_not_called()


def test_overview_propagates_scope_denials(flow):
    service, sample, _ = flow
    service._get_formatted_assay_config = Mock(
        side_effect=AppError(403, "Denied", category="scope")
    )
    with pytest.raises(AppError, match="Denied"):
        service.edit_context_payload(sample=sample)


def test_missing_configuration_keeps_sample_listed_without_biomarker_projection(flow):
    service, sample, _ = flow
    service._get_formatted_assay_config = Mock(
        side_effect=AppError(422, "Missing", category="setup")
    )
    service.biomarker_repository = Mock(
        get_samples_biomarkers=Mock(return_value={sample["_id"]: [{"HRD": {"sum": 20}}]})
    )
    sample["data_counts"] = {"hrd": 1, "snvs": 5}
    service._attach_biomarker_values([sample])
    assert sample["biomarker_values"] == {}
    assert sample["data_counts"] == {"snvs": 5}
