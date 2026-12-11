# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""RNA route workflow service."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from itertools import batched
from typing import Any

from coyote.application.common.analysis_query import AnalysisQuery
from coyote.application.common.assay_config import get_formatted_assay_config
from coyote.application.common.pagination import query_pagination
from coyote.application.common.release_resources import assay_resource, gene_list_resources
from coyote.application.common.table_state import (
    in_memory_sorted_page,
    numeric_value,
    parse_sort_specs,
    select_table_rows,
    sort_spec_to_query_value,
    sortable_text,
)
from coyote.application.dna.export import export_rows_to_csv, join_tokens, safe_text, yes_no
from coyote.application.interpretation.annotation_enrichment import add_global_annotations
from coyote.application.knowledgebase.gene_markers import cosmic_cancer_gene_map
from coyote.application.query_rules.service import QueryRuleService
from coyote.application.reporting.clinical_rules.preparation import prepare_report_context
from coyote.application.reporting.clinical_rules.service import (
    ClinicalRuleService,
    rendered_summary,
)
from coyote.application.reporting.rna_workflow import RNAWorkflowService
from coyote.config.clinical_vocabulary import CLINICAL_VOCABULARY
from coyote.contracts.authoring.forms import build_form_spec
from coyote.contracts.authoring.resources import aspc_spec_for_category
from coyote.contracts.operations import OperationResult
from coyote.contracts.rna import RnaFusionExportRow
from coyote.domain.common.assay_filters import get_case_and_control_sample_ids
from coyote.domain.common.errors import api_error, setup_error
from coyote.domain.rna.helpers import get_selected_fusioncall

logger = logging.getLogger(__name__)


def _fusion_calls(fusion: dict[str, Any]) -> list[dict[str, Any]]:
    """Read list-shaped fusion call data without filtering its elements.

    Args:
        fusion: Display row storing calls under fusion.

    Returns:
        Stored list unchanged, or an empty list for an absent or non-list field.
    """
    calls = fusion.get("fusion")
    return calls if isinstance(calls, list) else []


def _selected_fusion_call(fusion: dict[str, Any]) -> dict[str, Any]:
    """Use the first stored fusion call for table display and sorting.

    Args:
        fusion: Display row whose fusion list is already ordered by the caller.

    Returns:
        First list entry, or an empty dictionary without calls; no selected flag is checked.
    """
    calls = _fusion_calls(fusion)
    return calls[0] if calls else {}


def _fusion_genes(fusion: dict[str, Any]) -> list[str]:
    """Collect gene labels from the first fusion call and top-level row.

    Args:
        fusion: Display row with optional gene1/gene2 on the first call and row.

    Returns:
        Nonempty labels as strings in call-first order, retaining duplicates.
    """
    call = _selected_fusion_call(fusion)
    values = [
        call.get("gene1"),
        call.get("gene2"),
        fusion.get("gene1"),
        fusion.get("gene2"),
    ]
    return [str(value) for value in values if value]


def _fusion_callers(fusion: dict[str, Any]) -> str:
    """Format caller names as comma-separated text.

    Args:
        fusion: Display row whose callers may be a list or scalar.

    Returns:
        Joined list values, stringified scalar, or empty text for a falsey scalar.
    """
    callers = fusion.get("callers")
    if isinstance(callers, list):
        return ", ".join(str(caller) for caller in callers)
    return str(callers or "")


def _fusion_tier_value(fusion: dict[str, Any]) -> float | None:
    """Find the first numerically convertible classification, class, or tier value.

    Args:
        fusion: Display row; dictionary values select class, tier, then value by truthiness.

    Returns:
        Numeric value without tier-range validation, or None if none can be converted.
    """
    for key in ("classification", "class", "tier"):
        value = fusion.get(key)
        if isinstance(value, dict):
            value = value.get("class") or value.get("tier") or value.get("value")
        numeric = numeric_value(value)
        if numeric is not None:
            return numeric
    return None


def _fusion_supporting_reads(fusion: dict[str, Any]) -> dict[str, Any]:
    """Read dictionary-shaped fallback supporting-read counts.

    Args:
        fusion: Display row with optional supporting_reads.

    Returns:
        Stored mapping unchanged, or an empty mapping for absent or non-dictionary data.
    """
    reads = fusion.get("supporting_reads")
    return reads if isinstance(reads, dict) else {}


def _fusion_sort_value(fusion: dict[str, Any], sort_by: str) -> Any:
    """Build the requested fusion table sort key from call and row fields.

    Args:
        fusion: Display row whose first call supplies preferred values.
        sort_by: badges, gene1, gene2, effect, spanpairs, unique_spanpairs,
            fusion_points, tier, description, or callers.

    Returns:
        Lowercase text or a numeric value; None for unsupported or unavailable values.
        Missing call counts fall back to supporting_reads span/split counts;
        measured zero counts retain their sort position.
    """
    call = _selected_fusion_call(fusion)
    genes = _fusion_genes(fusion)
    supporting_reads = _fusion_supporting_reads(fusion)
    sort_map = {
        "badges": lambda: sortable_text(
            " ".join(
                str(value)
                for value in (
                    fusion.get("fp"),
                    fusion.get("irrelevant"),
                    fusion.get("blacklisted"),
                )
            )
        ),
        "gene1": lambda: sortable_text(genes[0] if len(genes) > 0 else None),
        "gene2": lambda: sortable_text(genes[1] if len(genes) > 1 else None),
        "effect": lambda: sortable_text(call.get("effect") or fusion.get("frame")),
        "spanpairs": lambda: numeric_value(
            call["spanpairs"] if call.get("spanpairs") is not None else supporting_reads.get("span")
        ),
        "unique_spanpairs": lambda: numeric_value(
            call["spanreads"]
            if call.get("spanreads") is not None
            else supporting_reads.get("split")
        ),
        "fusion_points": lambda: sortable_text(
            " ".join(
                str(value)
                for value in (
                    call.get("breakpoint1"),
                    call.get("breakpoint2"),
                    fusion.get("breakpoints"),
                )
                if value
            )
        ),
        "tier": lambda: _fusion_tier_value(fusion),
        "description": lambda: sortable_text(call.get("desc") or fusion.get("desc")),
        "callers": lambda: sortable_text(_fusion_callers(fusion)),
    }
    builder = sort_map.get(sort_by)
    return builder() if builder else None


def _fusion_search_text(fusion: dict[str, Any]) -> str:
    """Join fusion identity, genes, callers, effects, descriptions, and breakpoints.

    Args:
        fusion: Display row whose first call and top-level fields supply search text.

    Returns:
        Space-separated text with None and empty strings omitted; case is preserved.
    """
    call = get_selected_fusioncall(fusion) or _selected_fusion_call(fusion)
    values = [
        fusion.get("_id"),
        " ".join(_fusion_genes(fusion)),
        f"{fusion['gene1']}::{fusion['gene2']}"
        if fusion.get("gene1") and fusion.get("gene2")
        else None,
        _fusion_callers(fusion),
        call.get("effect"),
        call.get("desc"),
        call.get("breakpoint1"),
        call.get("breakpoint2"),
        fusion.get("frame"),
        fusion.get("desc"),
        fusion.get("breakpoints"),
    ]
    return " ".join(str(value) for value in values if value not in (None, ""))


class RnaService:
    """Own common RNA and fusion support workflows."""

    @classmethod
    def from_store(cls, store: Any, *, page_sorter=in_memory_sorted_page) -> "RnaService":
        """Build the service from the runtime store."""
        return cls(
            page_sorter=page_sorter,
            assay_panel_repository=store.assay_panel_repository,
            assay_configuration_repository=store.assay_configuration_repository,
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
            cosmic_repository=store.cosmic_repository,
            clinical_rule_service=ClinicalRuleService.from_store(store),
            query_rule_service=QueryRuleService.from_store(store),
        )

    def __init__(
        self,
        *,
        page_sorter=in_memory_sorted_page,
        assay_panel_repository: Any,
        assay_configuration_repository: Any | None = None,
        gene_list_repository: Any,
        diagnosis_repository: Any,
        sample_repository: Any,
        fusion_repository: Any,
        rna_expression_repository: Any,
        rna_classification_repository: Any,
        rna_quality_repository: Any,
        annotation_repository: Any,
        reported_variant_repository: Any,
        report_repository: Any,
        cosmic_repository: Any,
        clinical_rule_service: ClinicalRuleService | None = None,
        query_rule_service: QueryRuleService | None = None,
    ) -> None:
        """Bind RNA listing and detail workflows to the same clinical dependencies as reports.

        Args:
            page_sorter: Sort and paginate materialized rows; defaults to in-memory sorting.
            assay_panel_repository: Registered assay definitions and capabilities.
            assay_configuration_repository: Pinned configuration lookup, or None for callers
                that supply configurations directly.
            gene_list_repository: Curated gene-list scope lookup.
            diagnosis_repository: Registered diagnosis definitions and assay associations.
            sample_repository: Sample identity and pinned interpretation settings.
            fusion_repository: Sample-owned fusion evidence.
            rna_expression_repository: Sample-owned expression evidence.
            rna_classification_repository: Sample-owned classification evidence.
            rna_quality_repository: Sample-owned RNA quality metrics.
            annotation_repository: Reviewed finding annotations.
            reported_variant_repository: Findings retained by saved reports.
            report_repository: Saved RNA reports and report numbering.
            cosmic_repository: Shared fusion knowledgebase evidence.
            clinical_rule_service: Published report-rule resolution, or None when not used.
            query_rule_service: Governed finding selection, or None for software defaults.
        """
        self.page_sorter = page_sorter
        self.assay_panel_repository = assay_panel_repository
        self.assay_configuration_repository = assay_configuration_repository
        self.gene_list_repository = gene_list_repository
        self.sample_repository = sample_repository
        self.fusion_repository = fusion_repository
        self.rna_expression_repository = rna_expression_repository
        self.rna_classification_repository = rna_classification_repository
        self.rna_quality_repository = rna_quality_repository
        self.annotation_repository = annotation_repository
        self.cosmic_repository = cosmic_repository
        self.clinical_rule_service = clinical_rule_service
        self.workflow = RNAWorkflowService(
            sample_repository=sample_repository,
            diagnosis_repository=diagnosis_repository,
            gene_list_repository=gene_list_repository,
            rna_expression_repository=rna_expression_repository,
            rna_classification_repository=rna_classification_repository,
            rna_quality_repository=rna_quality_repository,
            fusion_repository=fusion_repository,
            annotation_repository=annotation_repository,
            assay_panel_repository=assay_panel_repository,
            reported_variant_repository=reported_variant_repository,
            report_repository=report_repository,
            clinical_rule_service=clinical_rule_service,
            query_rule_service=query_rule_service,
        )

    def _get_formatted_assay_config(self, sample: dict) -> dict:
        """Resolve configuration through the injected resource repositories."""
        return get_formatted_assay_config(
            sample,
            assay_panel_repository=self.assay_panel_repository,
            assay_configuration_repository=self.assay_configuration_repository,
        )

    def list_fusions_payload(
        self,
        *,
        query: AnalysisQuery,
        sample: dict,
        paginate: bool = True,
        include_report_context: bool = False,
    ) -> dict[str, Any]:
        """Return the fusion-list payload for a sample.

        Args:
            query: Active query used for metadata.
            sample: Sample payload to inspect.
            paginate: Limit findings to the requested page when true.
            include_report_context: Evaluate clinical report rules for a comment
                suggestion. False keeps finding retrieval independent of reporting setup.

        Returns:
            dict[str, Any]: Fusion list payload with filters and summary data.
        """
        if str(sample.get("asp_category") or "").lower() != "rna":
            raise setup_error(
                "RNA fusion analysis is unavailable for this sample",
                (
                    f"Sample '{sample.get('name') or sample.get('_id')}' has omics layer "
                    f"'{sample.get('asp_category') or 'unknown'}'. RNA fusion analysis requires an RNA sample."
                ),
            )

        assay_config = self._get_formatted_assay_config(sample)
        if not assay_config:
            raise setup_error(
                "ASPC could not be resolved for the sample",
                (
                    f"Sample '{sample.get('name', sample.get('_id'))}' could not resolve an assay "
                    "configuration during RNA fusion loading."
                ),
            )

        sample, sample_filters = self.workflow.merge_and_normalize_sample_filters(
            sample, assay_config, str(sample.get("_id")), logger
        )
        assay_group = assay_config.get("asp_group", "unknown")
        diagnosis = sample.get("diagnosis_id")
        assay_config_schema = build_form_spec(aspc_spec_for_category("RNA"))
        assay_panel_doc = assay_resource(assay_config)
        fusionlist_options = [
            value
            for value in gene_list_resources(assay_config).values()
            if "fusion" in value.get("list_type", [])
        ]
        sample_ids = get_case_and_control_sample_ids(sample)
        has_hidden_comments = self.sample_repository.hidden_sample_comments(sample.get("_id"))
        filter_context = self.workflow.compute_filter_context(
            sample=sample,
            sample_filters=sample_filters,
            assay_panel_doc=assay_panel_doc,
            selected_list_docs=gene_list_resources(
                assay_config, sample_filters.get("fusionlists", [])
            ),
        )
        finding_query = self.workflow.build_fusion_list_query(
            query_rule_service=self.workflow.query_rule_service,
            assay_group=assay_group,
            sample_id=str(sample["_id"]),
            sample_filters=sample_filters,
            filter_context=filter_context,
            sample=sample,
        )
        tiered_fusions: list[dict[str, Any]] = []

        def fusion_rows() -> Iterable[dict[str, Any]]:
            """Enrich cursor batches while retaining the existing full tiered context."""
            for batch in batched(self.fusion_repository.get_sample_fusions(finding_query), 100):
                hydrated = self.fusion_repository.hydrate_finding_comments_many(list(batch))
                enriched, tiered = add_global_annotations(
                    hydrated,
                    assay_group,
                    diagnosis,
                    annotation_repository=self.annotation_repository,
                    sample_context=assay_config["aspc_resolution"]["context"],
                )
                tiered_fusions.extend(tiered)
                yield from enriched

        query_params = query.parameters
        search_query = str(query_params.get("q", "")).strip()
        sort_specs = parse_sort_specs(query_params)
        page, per_page = query_pagination(query.parameters)
        page_fusions, pagination_meta = select_table_rows(
            fusion_rows(),
            page_sorter=self.page_sorter,
            search_query=search_query,
            text_builder=_fusion_search_text,
            specs=sort_specs,
            value_getter=_fusion_sort_value,
            page=page if paginate else None,
            per_page=per_page,
        )
        page_genes = [gene for fusion in page_fusions for gene in _fusion_genes(fusion)]
        sample = self.workflow.attach_rna_analysis_sections(sample)
        ai_text = ""
        if include_report_context:
            selected_list_ids = list(filter_context.get("checked_fusionlists") or [])
            selected_list_docs = gene_list_resources(assay_config, selected_list_ids)
            applied_gene_lists = [
                {**document, "isgl_id": isgl_id, "selected_for": ["fusion"]}
                for isgl_id, document in selected_list_docs.items()
            ]
            context = prepare_report_context(
                sample=sample,
                asp=assay_panel_doc or {},
                aspc=assay_config,
                analyte="rna",
                applied_gene_lists=applied_gene_lists,
                report_sections_data={"fusions": tiered_fusions},
            )
            ai_text = rendered_summary(
                self.clinical_rule_service.evaluate(aspc=assay_config, context=context)
                if self.clinical_rule_service is not None
                else None
            )
        return {
            "sample": sample,
            "meta": {
                "request_path": query.source_path,
                **pagination_meta,
                "tiered": tiered_fusions,
                "search": search_query,
                "sort": sort_spec_to_query_value(sort_specs),
            },
            "assay_group": assay_group,
            "diagnosis": diagnosis,
            "analysis_sections": assay_config.get("analysis_types", []),
            "assay_config": assay_config,
            "assay_config_schema": assay_config_schema,
            "assay_panel_doc": assay_panel_doc,
            "sample_ids": sample_ids,
            "hidden_comments": has_hidden_comments,
            "fusionlist_options": fusionlist_options,
            "checked_fusionlists": filter_context.get("checked_fusionlists", []),
            "checked_fusionlists_dict": filter_context.get("genes_covered_in_panel", {}),
            "filters": sample_filters,
            "filter_context": filter_context,
            "fusions": page_fusions,
            "ai_text": ai_text,
            "fusion_caller_options": list(CLINICAL_VOCABULARY.fusion_callers),
            "fusion_annotation_metadata": CLINICAL_VOCABULARY.fusion_annotation_metadata(),
            "cosmic_cancer_gene_map": cosmic_cancer_gene_map(self.cosmic_repository, page_genes),
        }

    def show_fusion_payload(self, *, sample: dict, fusion_id: str) -> dict[str, Any]:
        """Return the detail payload for a single fusion.

        Args:
            sample: Sample payload owning the fusion.
            fusion_id: Fusion identifier to load.

        Returns:
            dict[str, Any]: Fusion detail payload for the UI.
        """
        fusion = self.fusion_repository.get_fusion(fusion_id)
        if not fusion:
            raise api_error(404, "Fusion not found")
        if str(fusion.get("SAMPLE_ID", "")) != str(sample.get("_id")):
            raise api_error(404, "Fusion not found for sample")

        assay_config = self._get_formatted_assay_config(sample)
        if not assay_config:
            raise setup_error(
                "ASPC could not be resolved for the sample",
                (
                    f"Sample '{sample.get('name', sample.get('_id'))}' could not resolve an assay "
                    "configuration during RNA fusion detail loading."
                ),
            )
        assay_group = assay_config.get("asp_group", "unknown")
        diagnosis = sample.get("diagnosis_id")
        show_context = self.workflow.build_show_fusion_context(
            fusion,
            assay_group,
            diagnosis,
            sample_context=assay_config["aspc_resolution"]["context"],
        )
        cosmic = self.cosmic_repository.get_fusion_evidence(show_context["fusion"])
        return {
            "sample": sample,
            "sample_summary": {
                "id": str(sample.get("_id")),
                "name": sample.get("name"),
                "assay": sample.get("asp_id"),
                "assay_group": assay_group,
                "diagnosis": diagnosis,
            },
            "fusion": show_context["fusion"],
            "in_other": show_context["in_other"],
            "annotations": show_context["annotations"],
            "latest_classification": show_context["latest_classification"],
            "annotations_interesting": show_context["annotations_interesting"],
            "other_classifications": show_context["other_classifications"],
            "has_hidden_comments": show_context["hidden_comments"],
            "hidden_comments": show_context["hidden_comments"],
            "assay_group": assay_group,
            "diagnosis": diagnosis,
            "assay_group_mappings": show_context["assay_group_mappings"],
            "fusion_caller_options": list(CLINICAL_VOCABULARY.fusion_callers),
            "fusion_annotation_metadata": CLINICAL_VOCABULARY.fusion_annotation_metadata(),
            "cosmic": cosmic,
        }

    def build_fusion_export_rows(self, fusions: list[dict[str, Any]]) -> list[RnaFusionExportRow]:
        """Build typed fusion export rows from filtered fusion documents."""
        rows: list[RnaFusionExportRow] = []
        for fusion in fusions:
            calls = fusion.get("calls") if isinstance(fusion.get("calls"), list) else []
            selected_call = next(
                (
                    call
                    for call in calls
                    if call.get("selected") == 1 or call.get("selected") is True
                ),
                calls[0] if calls else {},
            )
            genes = self._fusion_genes(fusion)
            comments = fusion.get("comments") or []
            latest_comment = comments[-1] if comments else {}
            classification = fusion.get("classification") or {}
            tier = classification.get("class")
            breakpoints = fusion.get("breakpoints")
            if not isinstance(breakpoints, list):
                breakpoints = []
            status = []
            if fusion.get("interesting"):
                status.append("interesting")
            if fusion.get("fp"):
                status.append("false positive")
            if fusion.get("irrelevant"):
                status.append("irrelevant")
            if fusion.get("blacklisted"):
                status.append("blacklisted")

            rows.append(
                RnaFusionExportRow(
                    gene_1=safe_text(genes[0] if len(genes) > 0 else ""),
                    gene_2=safe_text(genes[1] if len(genes) > 1 else ""),
                    effect=safe_text(selected_call.get("effect") or fusion.get("frame")),
                    spanning_pairs=safe_text(
                        selected_call["spanpairs"]
                        if selected_call.get("spanpairs") is not None
                        else _fusion_supporting_reads(fusion).get("span")
                    ),
                    unique_spanning_reads=safe_text(
                        selected_call["spanreads"]
                        if selected_call.get("spanreads") is not None
                        else _fusion_supporting_reads(fusion).get("split")
                    ),
                    breakpoint_1=safe_text(
                        selected_call.get("breakpoint1")
                        or (breakpoints[0] if len(breakpoints) > 0 else "")
                    ),
                    breakpoint_2=safe_text(
                        selected_call.get("breakpoint2")
                        or (breakpoints[1] if len(breakpoints) > 1 else "")
                    ),
                    tier=safe_text(tier if tier not in {None, 999} else ""),
                    callers=join_tokens(
                        [call.get("caller") for call in calls if call.get("caller")]
                        or fusion.get("callers")
                        or selected_call.get("caller")
                    ),
                    description=safe_text(selected_call.get("desc") or fusion.get("desc")),
                    status=join_tokens(status),
                    false_positive=yes_no(fusion.get("fp")),
                    irrelevant=yes_no(fusion.get("irrelevant")),
                    blacklisted=yes_no(fusion.get("blacklisted")),
                    interesting=yes_no(fusion.get("interesting")),
                    latest_comment=safe_text(latest_comment.get("text")),
                    latest_comment_author=safe_text(latest_comment.get("author")),
                    latest_comment_time=safe_text(latest_comment.get("time_created")),
                )
            )
        return rows

    @staticmethod
    def export_rows_to_csv(rows: list[RnaFusionExportRow]) -> str:
        """Serialize fusion export rows as CSV text."""
        return export_rows_to_csv(rows)

    @staticmethod
    def _fusion_genes(fusion: dict[str, Any]) -> list[str]:
        """Return a stable two-gene fusion label from known payload shapes."""
        if fusion.get("gene1") or fusion.get("gene2"):
            return [safe_text(fusion.get("gene1")), safe_text(fusion.get("gene2"))]
        genes = fusion.get("genes")
        if isinstance(genes, str):
            separator = "^" if "^" in genes else "--" if "--" in genes else "-"
            return [part.strip() for part in genes.split(separator) if part.strip()]
        if isinstance(genes, list):
            return [safe_text(gene) for gene in genes if safe_text(gene)]
        fusion_name = fusion.get("fusion_name")
        if isinstance(fusion_name, str):
            return [part.strip() for part in fusion_name.split("--") if part.strip()]
        return []

    def require_resource_for_sample(self, *, sample: dict, resource: str, resource_id: str) -> dict:
        """Require the fusion to belong to the authorized sample before mutation."""
        from coyote.application.common.finding_access import require_sample_finding

        if resource != "fusion":
            raise ValueError("Unsupported RNA resource")
        return require_sample_finding(sample, resource_id, self.fusion_repository.get_fusion)

    def set_fusion_flag(
        self, *, sample: dict, fusion_id: str, apply: bool, flag: str
    ) -> OperationResult:
        """Set an allowed flag using the authorized sample in the write predicate."""
        fields = {
            "interesting": "interesting",
            "false_positive": "fp",
            "irrelevant": "irrelevant",
            "blacklisted": "blacklisted",
        }
        if flag not in fields:
            raise ValueError(f"Unsupported flag: {flag}")
        return self.fusion_repository.set_sample_finding_flag(
            sample_id=str(sample["_id"]), resource_ids=[fusion_id], flag=fields[flag], value=apply
        )

    def select_fusion_call(
        self, *, sample: dict, fusion_id: str, callidx: str, num_calls: str
    ) -> None:
        """Persist the selected call index for a fusion."""
        self.fusion_repository.pick_fusion(
            fusion_id, callidx, num_calls, sample_id=str(sample["_id"])
        )

    def set_fusion_comment_hidden(self, *, fusion_id: str, comment_id: str, hidden: bool) -> None:
        """Hide or unhide a fusion comment."""
        if hidden:
            self.fusion_repository.hide_fus_comment(fusion_id, comment_id)
            return
        self.fusion_repository.unhide_fus_comment(fusion_id, comment_id)

    def set_fusion_bulk_flag(
        self, *, sample: dict, fusion_ids: list[str], apply: bool, flag: str
    ) -> OperationResult:
        """Validate ownership of every fusion before applying any bulk flag change."""
        for fusion_id in fusion_ids:
            self.require_resource_for_sample(
                sample=sample, resource="fusion", resource_id=fusion_id
            )
        fields = {"false_positive": "fp", "irrelevant": "irrelevant", "blacklisted": "blacklisted"}
        if flag not in fields:
            raise ValueError(f"Unsupported flag: {flag}")
        return self.fusion_repository.set_sample_finding_flag(
            sample_id=str(sample["_id"]), resource_ids=fusion_ids, flag=fields[flag], value=apply
        )

    def rna_analysis_payload(
        self, *, sample: dict[str, Any], include_quality: bool = True
    ) -> dict[str, Any]:
        """Return independently stored RNA analysis records for one sample."""
        sample_id = str(sample.get("_id") or "")
        return {
            "sample_id": sample_id,
            "sample_name": str(sample.get("name") or sample_id),
            "expression": self.rna_expression_repository.get_rna_expression(sample_id),
            "classification": self.rna_classification_repository.get_rna_classification(sample_id),
            "quality": self.rna_quality_repository.get_rna_qc(sample_id) if include_quality else {},
        }
