"""Fake store/handler harness for integration-style API route tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from api_test_support import mock_collections as fx


@dataclass
class FakeHandler:
    """Generic fake handler that can expose arbitrary methods."""

    methods: dict[str, Any] = field(default_factory=dict)

    def __getattr__(self, name: str) -> Any:
        """__getattr__.

        Args:
                name: Name.

        Returns:
                The __getattr__ result.
        """
        if name not in self.methods:
            raise AttributeError(name)
        return self.methods[name]


def build_fake_store() -> SimpleNamespace:
    """Build a fake store namespace with collection-shaped defaults."""

    sample = fx.sample_doc()
    role = fx.role_doc()
    isgl = fx.isgl_doc()
    variant = fx.variant_doc()
    fusion = fx.fusion_doc()

    return SimpleNamespace(
        assay_configuration_repository=FakeHandler(
            {
                "get_aspc_no_meta": lambda *args: fx.assay_config_doc(),
            }
        ),
        sample_repository=FakeHandler(
            {
                "get_sample": lambda sample_id: sample,
                "get_sample_by_id": lambda sample_id: sample,
                "hidden_sample_comments": lambda oid: False,
                "update_sample_filters": lambda sample_id, filters: None,
                "get_samples": lambda **kwargs: [sample],
            }
        ),
        assay_panel_repository=FakeHandler(
            {
                "get_asp": lambda asp_name: {
                    "asp_id": "asp1",
                    "asp_group": "dna",
                    "covered_genes": ["TP53"],
                },
                "get_asp_genes": lambda asp_name: (["TP53", "NPM1"], ["BRCA1"]),
                "get_all_asps": lambda: [{"asp_id": "asp1", "asp_group": "dna"}],
                "navigation_assays": lambda: [{"asp_id": "asp1", "asp_group": "dna"}],
            }
        ),
        gene_list_repository=FakeHandler(
            {
                "get_isgl": lambda _id, **kwargs: isgl,
                "get_isgl_by_ids": lambda ids: {isgl["isgl_id"]: isgl},
                "get_isgl_by_asp": lambda asp_name=None, assay=None, **kwargs: [isgl],
                "get_isgl_for_scope": lambda **kwargs: [isgl],
            }
        ),
        roles_repository=FakeHandler(
            {
                "get_all_roles": lambda: [role],
                "get_role": lambda role_id: role if role_id == role["_id"] else None,
            }
        ),
        permissions_repository=FakeHandler(
            {
                "get_all_permissions": lambda **kwargs: [fx.permission_doc()],
                "get": lambda perm_id: fx.permission_doc(),
            }
        ),
        variant_repository=FakeHandler(
            {
                "get_variant": lambda var_id, **kwargs: variant,
                "get_case_variants": lambda query: [variant],
                "case_variant_page": lambda query, *, select_page, af_only: select_page([variant]),
                "get_variant_stats": lambda sample_id, genes=None: {
                    "variants": 1 if genes is None else 0,
                    "interesting": 1 if genes is None else 0,
                    "irrelevant": 0,
                    "false_positives": 0,
                },
                "hidden_var_comments": lambda var_id: False,
                "get_variant_in_other_samples": lambda var, *, assay_access: [],
            }
        ),
        fusion_repository=FakeHandler(
            {
                "get_fusion": lambda fusion_id: fusion,
                "get_sample_fusions": lambda query: [fusion],
                "sample_gene_fields": lambda sample_id: [fusion],
                "mark_false_positive_fusion": lambda fusion_id: None,
                "unmark_false_positive_fusion": lambda fusion_id: None,
                "pick_fusion": lambda fusion_id, callidx, num_calls: None,
                "hide_fus_comment": lambda fusion_id, comment_id: None,
                "unhide_fus_comment": lambda fusion_id, comment_id: None,
                "mark_false_positive_bulk": lambda ids, apply: None,
                "mark_irrelevant_bulk": lambda ids, apply: None,
            }
        ),
        copy_number_variant_repository=FakeHandler(
            {
                "get_sample_cnvs": lambda query: [fx.cnv_doc()],
                "sample_gene_fields": lambda sample_id: [fx.cnv_doc()],
            }
        ),
        biomarker_repository=FakeHandler(
            {"get_sample_biomarkers": lambda sample_id: [{"_id": "b1", "name": "TMB"}]}
        ),
        translocation_repository=FakeHandler(
            {
                "get_sample_translocations": lambda sample_id: [],
                "sample_gene_fields": lambda sample_id: [],
            }
        ),
        blacklist_repository=FakeHandler(
            {"add_blacklist_data": lambda variants, assay_group, *, asp_id: variants}
        ),
        annotation_repository=FakeHandler(
            {
                "get_global_annotations": lambda variant, assay_group, diagnosis: (
                    [],
                    {"class": 2},
                    [],
                    [],
                ),
                "get_latest_transcript_classifications": lambda *args: {},
                "find_variants_by_search_string": lambda **kwargs: [],
                "get_tier_stats_by_search": lambda **kwargs: {"total": {}, "by_assay": {}},
                "get_dashboard_classification_stats": lambda: {
                    "total": {"tier1": 0, "tier2": 0, "tier3": 0, "tier4": 0},
                    "by_assay": {},
                },
                "get_dashboard_top_tiered_genes": lambda limit=15: [],
                "get_annotation_text_by_oid": lambda oid: {"_id": oid, "text": "note"},
            }
        ),
        reported_variant_repository=FakeHandler(
            {"list_reported_variants": lambda query: [fx.reported_variant_doc()]}
        ),
        hgnc_repository=FakeHandler(
            {
                "get_metadata_by_symbol": lambda symbol: {"symbol": symbol},
                "get_metadata_by_symbol_or_alias": lambda symbol: {"symbol": symbol},
                "get_metadata_by_hgnc_id": lambda hgnc_id: {"hgnc_id": hgnc_id},
                "get_metadata_by_symbols": lambda symbols: [{"symbol": s} for s in symbols],
            }
        ),
        vep_metadata_repository=FakeHandler(
            {
                "get_variant_class_translations": lambda vep: {},
                "get_conseq_translations": lambda vep: {},
                "get_consequence_group_map": lambda vep=None: {},
                "get_consequence_group_options": lambda vep=None: [],
            }
        ),
        bam_record_repository=FakeHandler({"get_bams": lambda sample_ids: []}),
        oncokb_repository=FakeHandler(
            {"get_oncokb_action_gene": lambda symbol: {"Hugo Symbol": symbol}}
        ),
        expression_repository=FakeHandler({"get_expression_data": lambda tx: []}),
        rna_expression_repository=FakeHandler({"get_rna_expression": lambda sid: {}}),
        rna_classification_repository=FakeHandler({"get_rna_classification": lambda sid: {}}),
        rna_quality_repository=FakeHandler({"get_rna_qc": lambda sid: {}}),
    )
