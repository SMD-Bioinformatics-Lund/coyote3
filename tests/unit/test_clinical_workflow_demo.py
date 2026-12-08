"""Exercise portable synthetic evidence against ingest and clinical query contracts."""

import json
from types import SimpleNamespace

import pytest
from coyote.application.query_rules.service import QueryRuleService
from coyote.application.reporting.clinical_rules.resolution import resolve_published_rule_set
from coyote.config.clinical_query_policy import resolved_query_policy
from coyote.contracts.schemas.query_rules import QueryRuleDraft, QueryRuleScope
from coyote.domain.dna.cnvqueries import build_cnv_query
from coyote.domain.dna.structural_annotations import structural_transcript_rows
from coyote.domain.dna.transcript_payloads import build_hgnc_lookup_maps
from coyote.domain.dna.varqueries import build_query
from coyote.domain.rna.fusion_query_builder import build_fusion_query
from coyote_mongo.repositories.query_rules import QueryRuleRepository
from coyote_mongo.selection import compile_selection
from mongo_test_support.writes import repository_writes  # noqa: F401

from tests.fixtures.clinical_workflows.support import FIXTURES, ROOT, replay, review_examples
from tests.fixtures.mongo_settings import audit_context, mongo_runtime

pytestmark = pytest.mark.usefixtures("repository_writes")


@pytest.fixture(scope="module")
def demo_db():
    """Replay raw fixtures through the real ingest service in isolated memory."""
    return replay()


@pytest.mark.parametrize(
    "diagnosis,group", [("mpn", "hematology"), ("cll", "hematology"), ("lung", "solid")]
)
def test_diagnosis_uses_shared_lists_with_distinct_panel_and_wgs_configuration(
    demo_db, diagnosis, group
):
    """Sequencing choice preserves diagnosis/list identity while pinning distinct thresholds."""
    panel = demo_db.samples.find_one({"name": f"DEMO_{diagnosis.upper()}_PANEL"})
    wgs = demo_db.samples.find_one({"name": f"DEMO_{diagnosis.upper()}_WGS"})
    assert panel["diagnosis_id"] == wgs["diagnosis_id"] == diagnosis
    assert panel["asp_family"] == "panel-dna"
    assert wgs["asp_family"] == "wgs"
    assert panel["current_aspc_id"] != wgs["current_aspc_id"]
    for sample, depth in ((panel, 100), (wgs, 30)):
        configuration = demo_db.asp_configs.find_one({"_id": sample["current_aspc_id"]})
        assert configuration["asp_group"] == group
        assert configuration["aspc_id"] == f"{sample['asp_id']}::{diagnosis}::testing"
        assert configuration["filters"]["somatic"]["snv"]["snvlists"] == [f"{diagnosis}-variants"]
        assert configuration["filters"]["somatic"]["snv"]["min_depth"] == depth
        assert not configuration.get("clinical_rule_release")
        rules = resolve_published_rule_set(
            SimpleNamespace(
                list_active_for_assay=lambda asp_id, **kwargs: list(
                    demo_db.clinical_rule_sets.find({"scope.asp_id": asp_id})
                )
            ),
            asp_id=sample["asp_id"],
            diagnosis_id=diagnosis,
            analyte="dna",
            language=configuration["reporting"]["language"],
        )
        assert rules.scope.diagnosis_id == diagnosis
        assert rules.scope.asp_id == sample["asp_id"]


def test_demo_groups_are_biological_and_retain_legacy_destinations(demo_db):
    """Technical strategies and analysis types must not reappear as seeded groups."""
    assert {row["group_id"] for row in demo_db.assay_groups.find()} == {
        "hematology",
        "solid",
        "pgx",
        "myeloid",
        "lymphoid",
    }
    assert {row["asp_group"] for row in demo_db.assay_specific_panels.find()} == {
        "hematology",
        "solid",
    }


def test_demo_structural_events_reach_the_collection_with_embedded_evidence(demo_db):
    """Verify the service persists paired BND evidence and symbolic endpoints."""
    pair = demo_db.translocations.find_one({"ID": "custom-left"})
    assert pair is not None
    assert pair["SAMPLE_ID"]
    assert {row["ID"] for row in pair["source_records"]} == {"custom-left", "custom-right"}
    assert pair["INFO"]["ANN"][0]["Gene_Name"] == "KMT2A&NPM1"
    assert demo_db.translocations.find_one({"ID": "custom-right"}) is None
    assert demo_db.translocations.find_one({"ID": "demo-deletion"})["END"] == 51001
    assert demo_db.translocations.find_one({"ID": "demo-duplication"})["END"] == 61001


def test_demo_transcripts_have_reference_backed_mane_and_alternatives(demo_db):
    """Real ingest selects MANE for both partners and retains alternative combinations."""
    by_id, by_symbol = build_hgnc_lookup_maps(list(demo_db.hgnc_genes.find()))
    for identifier in ("bnd1", "demo-deletion", "demo-duplication"):
        info = demo_db.translocations.find_one({"ID": identifier})["INFO"]
        assert len(info["ANN"]) == 2
        assert info["ANN_selection_source"] == "ncbi_mane_select"
        assert info["MANE_ANN"] == info["ANN"][0]
        rows = structural_transcript_rows(info["ANN"], by_id, by_symbol)
        assert all("ncbi_mane_select" in p["mane_flags"] for p in rows[0]["partners"])
        assert all("ensembl_mane_select" in p["mane_flags"] for p in rows[1]["partners"])
    fusion = demo_db.translocations.find_one({"ID": "bnd1"})
    assert fusion["INFO"]["MANE_ANN"]["Feature_ID"] == "NM_004327.4&NM_005157.6"


@pytest.mark.parametrize(
    "name,assay,collection",
    [
        ("DEMO_GROUP_DNA", "demo-tumwgs-solid", "variants"),
        ("DEMO_GROUP_RNA", "demo-wts-solid", "fusions"),
    ],
)
def test_demo_group_has_complete_sample_and_reporting_configuration(
    demo_db, name, assay, collection
):
    """Solid DNA and RNA samples resolve their biological group and technical family."""
    sample = demo_db.samples.find_one({"name": name})
    assert sample["asp_id"] == assay
    asp = demo_db.assay_specific_panels.find_one({"asp_id": assay})
    assert asp["asp_group"] == "solid"
    aspc = demo_db.asp_configs.find_one({"_id": sample["current_aspc_id"]})
    assert aspc["asp_group"] == "solid"
    assert aspc["environment"] == "testing"
    assert demo_db[collection].count_documents({"SAMPLE_ID": str(sample["_id"])}) > 0
    rule = demo_db.clinical_rule_sets.find_one({"scope.asp_id": assay})
    assert rule["status"] == "published"
    assert rule["active"] is True


def selected_labels(db, name, **overrides):
    """Resolve installed policies and return scenario labels for selected raw SNVs."""
    sample = db.samples.find_one({"name": name})
    asp = db.assay_specific_panels.find_one({"asp_id": sample["asp_id"]})
    service = QueryRuleService(
        QueryRuleRepository(
            SimpleNamespace(
                app=mongo_runtime(),
                query_rule_sets_collection=db.query_rule_sets,
                query_rule_revisions_collection=db.query_rule_revisions,
            )
        )
    )
    resolved = service.resolve(
        QueryRuleScope(
            assay_group=asp["asp_group"],
            asp_id=sample["asp_id"],
            diagnosis_id=sample["diagnosis_id"],
            analysis="snv",
        )
    )
    settings = dict(
        sample["filters"]["somatic"]["snv"],
        id=str(sample["_id"]),
        asp_id=sample["asp_id"],
        diagnosis_id=sample["diagnosis_id"],
        filter_conseq=["missense_variant"],
    )
    settings.update(overrides)
    query = compile_selection(
        build_query(
            asp["asp_group"],
            settings,
            policy=resolved_query_policy("snv", resolved.evidence_mode, resolved.exceptions),
        )
    )
    labels = {
        r["simple_id"]: r["id"]
        for r in json.loads((FIXTURES / "scenarios/variants.json").read_text())
    }
    return {labels[row["simple_id"]] for row in db.variants.find(query)}


@pytest.mark.parametrize("group", ["HEMATOLOGY", "MYELOID", "TUMWGS", "SOLID", "LYMPHOID"])
def test_raw_variants_cover_installed_rules(demo_db, group):
    """Positive and negative raw evidence distinguishes each installed group policy."""
    selected = selected_labels(demo_db, "DEMO_" + group)
    expected = {
        "baseline_pass",
        "tier2_candidate",
        "tier3_candidate",
        "tier4_candidate",
        "depth_boundary",
        "alt_reads_boundary",
    }
    if group in {"HEMATOLOGY", "MYELOID", "TUMWGS", "LYMPHOID"}:
        expected |= {
            "flt3_svtype",
            "flt3_long_alt",
        }
    if group == "SOLID":
        expected |= {"tert_regulatory", "nfkbie_binding"}
    assert selected == expected
    # These fixtures fail the ordinary filters and must not bypass them via origin flags.
    assert selected.isdisjoint(
        {
            "marker_admitted",
            "cebpa_germline",
            "interval_first",
            "interval_last",
            "non_cebpa_germline",
        }
    )


def test_unpaired_and_gene_restrictions(demo_db):
    """Unpaired evidence and sample gene restrictions retain their independent effects."""
    paired = selected_labels(demo_db, "DEMO_MYELOID")
    assert selected_labels(demo_db, "DEMO_MYELOID_FOCUS") == paired
    assert selected_labels(demo_db, "DEMO_MYELOID_UNPAIRED") == paired | {
        "control_high",
        "control_boundary",
    }
    assert selected_labels(demo_db, "DEMO_MYELOID", filter_genes=["FLT3"]) == {
        "tier2_candidate",
        "flt3_svtype",
        "flt3_long_alt",
    }
    assert (
        selected_labels(demo_db, "DEMO_MYELOID", restrict_to_genes=True, filter_genes=[]) == set()
    )


def test_other_analysis_and_missing_measurement_fixtures(demo_db):
    """Verify counts, optional missing analyses and threshold-selectable CNV/RNA evidence."""
    dna = demo_db.samples.find_one({"name": "DEMO_MYELOID"})
    assert (
        demo_db.cnvs.count_documents(
            compile_selection(build_cnv_query(str(dna["_id"]), dna["filters"]["somatic"]["cnv"]))
        )
        == 2
    )
    missing = demo_db.samples.find_one({"name": "DEMO_MYELOID_MISSING"})
    assert missing["ingest_status"] == "ready"
    assert set(missing["missing_expected_files"]) == {"biomarkers"}
    assert not demo_db.biomarkers.count_documents({"SAMPLE_ID": str(missing["_id"])})
    for name in ("DEMO_FUSION", "DEMO_WTS"):
        rna = demo_db.samples.find_one({"name": name})
        settings = dict(rna["filters"]["somatic"]["fusion"], id=str(rna["_id"]))
        assert (
            demo_db.fusions.count_documents(
                compile_selection(build_fusion_query("fusion", settings))
            )
            == 2
        )
        settings.update(min_spanning_reads=10, min_spanning_pairs=5)
        assert (
            demo_db.fusions.count_documents(
                compile_selection(build_fusion_query("fusion", settings))
            )
            == 1
        )
        assert not demo_db.variants.count_documents({"SAMPLE_ID": str(rna["_id"])})


def test_review_examples_preserve_tier_and_measurement_rendering():
    """Tier IV has no tier I–III narrative; absent measurements produce no text."""
    db = replay()
    previews = review_examples(db)
    assert previews == json.loads((FIXTURES / "expected/report_previews.json").read_text())
    sections = previews["DEMO_MYELOID"]["sections"]
    assert len(sections["Reportable SNVs and small INDELs"]) == 3
    assert not any("NFKBIE" in text for lines in sections.values() for text in lines)
    missing = previews["DEMO_MYELOID_MISSING"]["sections"]
    assert not {"Synthetic HRD", "Synthetic MSI", "Synthetic TMB"} & set(missing)
    assert {row["class"] for row in db.annotation.find()} == {1, 2, 3, 4}
    assert db.finding_comments.count_documents({}) == 12
    assert db.sample_comments.count_documents({"hidden": True}) == 6


def test_query_draft_examples_use_current_contract():
    """The inheritance and nested-condition recipes remain valid editor requests."""
    for row in json.loads((FIXTURES / "scenarios/query_drafts.json").read_text()):
        QueryRuleDraft.model_validate(row["request"])


def test_report_drafts_have_passing_embedded_cases():
    """The supplied drafts satisfy submission-time validation, including embedded cases."""
    from coyote.application.reporting.clinical_rules.validation import validate_rule_set
    from coyote.contracts.schemas.clinical_rules import ClinicalRuleSetDoc

    for row in json.loads((ROOT / "setup/clinical_rule_sets.json").read_text()):
        result = validate_rule_set(ClinicalRuleSetDoc.model_validate(row), require_tests=True)
        assert result.valid, result.errors


@pytest.mark.parametrize(
    "filename,error,reason",
    [
        (
            "missing_required_file.yaml",
            FileNotFoundError,
            r"not readable: vcf_files\b",
        ),
        ("missing_aspc.yaml", ValueError, "No active ASPC.*environment='validation'"),
        ("rna_with_snv.yaml", ValueError, "does not accept declared ingest file.*vcf_files"),
    ],
)
def test_negative_manifests_reject_before_writes(filename, error, reason):
    """Each fixture fails for its intended reason without inserting dependent data."""
    from coyote.application.ingest.service import InternalIngestService
    from coyote.config.constants import ALL_SAMPLE_FILE_KEYS

    from tests.fixtures.clinical_workflows.support import MemoryGateway, MemoryVault

    db = replay()
    names = set(db.list_collection_names()) | {"hgnc_genes"}
    service = InternalIngestService(
        collection_gateway=MemoryGateway(
            context=audit_context(), collections={name: db[name] for name in names}
        ),
        anno_vep_repository=MemoryVault(db.anno_vep),
        invalidate_dashboard_metrics=lambda: None,
    )
    path = FIXTURES / "negative" / filename
    payload = service.parse_yaml_payload(path.read_text())
    for key in ALL_SAMPLE_FILE_KEYS:
        if payload.get(key):
            resource = (path.parent / payload[key]).resolve()
            if filename == "missing_required_file.yaml" and key == "vcf_files":
                assert not resource.exists()
            else:
                assert resource.is_file(), f"Unintentionally missing fixture: {resource}"
            payload[key] = str(resource)
    counts = {name: db[name].count_documents({}) for name in names}
    with pytest.raises(error, match=reason) as failure:
        service.ingest_sample_bundle(payload, ingested_by="demo.ingester", ingest_source="api")
    if filename == "missing_required_file.yaml":
        assert payload["vcf_files"] not in str(failure.value)
    assert counts == {name: db[name].count_documents({}) for name in names}
