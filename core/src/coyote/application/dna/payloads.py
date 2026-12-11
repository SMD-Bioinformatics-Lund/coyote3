# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""DNA route payload builders used by ``DnaService``."""

from __future__ import annotations

from copy import deepcopy
from math import isfinite
from typing import Any

from coyote.application.common.alignment_files import alignment_files_payload
from coyote.application.common.analysis_query import AnalysisQuery
from coyote.application.common.assay_config import sample_configuration_key
from coyote.application.common.pagination import paginate_items, query_pagination
from coyote.application.common.release_resources import assay_resource, gene_list_resources
from coyote.application.common.table_state import (
    TablePageSorter,
    in_memory_sorted_page,
    parse_sort_specs,
    select_table_rows,
    sort_items,
    sort_spec_to_query_value,
)
from coyote.application.dna.export import consequence_terms
from coyote.application.knowledgebase.gene_markers import cosmic_cancer_gene_map
from coyote.application.query_rules.service import effective_policy
from coyote.application.reporting.clinical_rules.preparation import (
    prepare_report_context,
    prepare_snv_profile_context,
)
from coyote.application.reporting.clinical_rules.service import rendered_summary
from coyote.application.reporting.dna.selection import load_report_snv_findings
from coyote.application.reporting.dna.variants import hydrate_variant_hotspots
from coyote.contracts.authoring.forms import build_form_spec
from coyote.contracts.authoring.resources import aspc_spec_for_category
from coyote.contracts.database_versions import require_sample_vep_version, vep_genome_build
from coyote.domain.common.assay_capabilities import normalize_analysis_sections
from coyote.domain.common.assay_filters import (
    get_case_and_control_sample_ids,
    get_sample_effective_genes,
)
from coyote.domain.common.biomarkers import BIOMARKER_ANALYSES, project_biomarkers
from coyote.domain.common.errors import api_error, setup_error
from coyote.domain.common.sample_filters import (
    merge_filter_defaults,
    merged_dna_cnv_filters,
    merged_dna_translocation_filters,
    merged_dna_variant_filters,
    snv_filter_intents,
)
from coyote.domain.dna.cnv_selection import CnvGeneScope
from coyote.domain.dna.dna_variants import format_pon
from coyote.domain.dna.notation import one_letter_p
from coyote.domain.dna.transcript_payloads import (
    annotate_transcript_provenance,
    build_hgnc_lookup_maps,
    feature_without_version,
)
from coyote.domain.dna.translocqueries import (
    build_transloc_query,
    filter_translocations_by_genes,
)


def _variant_case_af_value(variant: dict[str, Any]) -> float:
    """Extract the case allele frequency used for table ordering."""
    for genotype in variant.get("GT", []) or []:
        if genotype.get("type") != "case":
            continue
        try:
            return float(genotype.get("AF", 0) or 0)
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def _numeric_value(value: Any) -> float | None:
    """Convert table values to sortable numbers when possible."""
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return float(int(value))
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _selected_csq(variant: dict[str, Any]) -> dict[str, Any]:
    """Return the selected consequence annotation for a small variant."""
    csq = (variant.get("INFO") or {}).get("selected_CSQ")
    return csq if isinstance(csq, dict) else {}


def _sortable_text(value: Any) -> str | None:
    """Normalize strings for stable case-insensitive table sorting."""
    if value in (None, ""):
        return None
    return str(value).lower()


def _sortable_fraction(value: Any) -> tuple[int, int, int | str] | None:
    """Sort exon/intron fractions by their first numeric component when present."""
    if value in (None, "", "-"):
        return None
    text = str(value)
    try:
        first, _, second = text.partition("/")
        return (0, int(first), int(second) if second else 0)
    except ValueError:
        return (1, 0, text.lower())


def _variant_gt_af_value(variant: dict[str, Any], gt_type: str) -> float | None:
    """Extract allele frequency for a named genotype type."""
    for genotype in variant.get("GT", []) or []:
        if genotype.get("type") != gt_type:
            continue
        af = _numeric_value(genotype.get("AF"))
        return af if af is not None and isfinite(af) else None
    return None


def _variant_gene(variant: dict[str, Any]) -> str | None:
    """Return the case-insensitive gene label displayed for the selected transcript."""
    csq = _selected_csq(variant)
    return _sortable_text(csq.get("display_symbol") or csq.get("SYMBOL"))


def _variant_review_order(variant: dict[str, Any]) -> tuple[bool, float, bool, str, str, int | str]:
    """Rank by measured case AF descending, then displayed gene and stable record identity."""
    af = _variant_gt_af_value(variant, "case")
    gene = _variant_gene(variant)
    identity = variant.get("_id")
    # A legacy text ID can spell exactly the same value as an adapter's RecordIdentity.
    return (
        af is None,
        -(af or 0),
        gene is None,
        gene or "",
        type(identity).__name__,
        identity if isinstance(identity, (int, str)) else str(identity),
    )


def _chromosome_sort_value(chromosome: Any) -> tuple[int, int | str] | None:
    """Sort common human chromosomes in biological order."""
    if chromosome in (None, ""):
        return None
    text = str(chromosome).removeprefix("chr").upper()
    if text.isdigit():
        return (0, int(text))
    special = {"X": 23, "Y": 24, "M": 25, "MT": 25}
    if text in special:
        return (0, special[text])
    return (1, text)


def _chrpos_sort_value(variant: dict[str, Any]) -> tuple[Any, float] | None:
    """Sort genomic coordinates by chromosome then position."""
    chromosome = _chromosome_sort_value(variant.get("CHROM"))
    position = _numeric_value(variant.get("POS"))
    if chromosome is None and position is None:
        return None
    return (chromosome if chromosome is not None else (2, ""), position or 0)


def _variant_tier_sort_value(variant: dict[str, Any]) -> float | None:
    """Extract the active tier/classification value for table sorting."""
    for key in ("classification", "class", "tier"):
        value = variant.get(key)
        if isinstance(value, dict):
            value = value.get("class") or value.get("tier") or value.get("value")
        numeric = _numeric_value(value)
        if numeric is not None:
            return numeric
    return None


def _variant_hotspot_sort_value(variant: dict[str, Any]) -> int:
    """Return whether a variant carries hotspot metadata shown in the table."""
    for hotspot_group in variant.get("hotspots", []) or []:
        if isinstance(hotspot_group, dict) and any(
            str(source or "").strip() for source in hotspot_group
        ):
            return 1

    hydrated_hotspots = (variant.get("INFO") or {}).get("HOTSPOT")
    if isinstance(hydrated_hotspots, (list, tuple, set)):
        return int(any(str(source or "").strip() for source in hydrated_hotspots))
    return int(bool(str(hydrated_hotspots or "").strip()))


def _variant_sort_value(variant: dict[str, Any], sort_by: str) -> Any:
    """Return the backend sort key for supported small-variant table columns."""
    if sort_by == "case_vaf":
        return _variant_gt_af_value(variant, "case")
    if sort_by == "control_vaf":
        return _variant_gt_af_value(variant, "control")
    selected_csq = _selected_csq(variant)
    consequences = selected_csq.get("Consequence")
    if isinstance(consequences, list):
        consequence_text = ", ".join(str(value) for value in consequences)
    else:
        consequence_text = str(consequences or "").replace("&", ", ")
    filters = variant.get("FILTER", [])
    filters_text = (
        ", ".join(str(value) for value in filters)
        if isinstance(filters, list)
        else str(filters or "")
    )
    sort_map = {
        "gene": lambda: _variant_gene(variant),
        "hgvs": lambda: _sortable_text(
            f"{selected_csq.get('HGVSc', '')} {selected_csq.get('HGVSp', '')}".strip()
        ),
        "exon": lambda: _sortable_fraction(selected_csq.get("EXON")),
        "intron": lambda: _sortable_fraction(selected_csq.get("INTRON")),
        "type": lambda: _sortable_text(variant.get("variant_class")),
        "indel_size": lambda: _numeric_value(variant.get("INFO", {}).get("SVLEN")),
        "consequence": lambda: _sortable_text(consequence_text),
        "popfreq": lambda: _numeric_value(variant.get("gnomad_frequency")),
        "hotspot": lambda: _variant_hotspot_sort_value(variant),
        "tier": lambda: _variant_tier_sort_value(variant),
        "chrpos": lambda: _chrpos_sort_value(variant),
        "flags": lambda: _sortable_text(filters_text),
    }
    builder = sort_map.get(sort_by)
    return builder() if builder else None


def _sort_variants_for_table(
    variants: list[dict[str, Any]],
    *,
    sort_specs: list[tuple[str, str]],
) -> list[dict[str, Any]]:
    """Sort all filtered variants before pagination."""
    return sort_items(variants, specs=sort_specs, value_getter=_variant_sort_value)


def _variant_search_text(variant: dict[str, Any]) -> str:
    """Build the searchable text for one small-variant table row."""
    selected_csq = variant.get("INFO", {}).get("selected_CSQ", {}) or {}
    consequences = selected_csq.get("Consequence", "")
    if isinstance(consequences, list):
        consequences_text = " ".join(str(value) for value in consequences)
    else:
        consequences_text = str(consequences).replace("&", " ")
    filters = variant.get("FILTER", [])
    if isinstance(filters, list):
        filters_text = " ".join(str(value) for value in filters)
    else:
        filters_text = str(filters)
    genotype_text = " ".join(
        " ".join(str(genotype.get(key, "")) for key in ("sample", "type", "AF", "VD", "DP"))
        for genotype in variant.get("GT", []) or []
        if isinstance(genotype, dict)
    )
    chrom, pos = variant.get("CHROM"), variant.get("POS")
    values = [
        variant.get("_id"),
        variant.get("simple_id"),
        chrom,
        pos,
        f"{chrom}:{pos}" if chrom and pos is not None else None,
        variant.get("REF"),
        variant.get("ALT"),
        variant.get("variant_class"),
        selected_csq.get("SYMBOL"),
        selected_csq.get("display_symbol"),
        selected_csq.get("HGNC_ID"),
        selected_csq.get("Gene"),
        selected_csq.get("Feature"),
        selected_csq.get("HGVSc"),
        selected_csq.get("HGVSp"),
        selected_csq.get("EXON"),
        selected_csq.get("INTRON"),
        consequences_text,
        filters_text,
        genotype_text,
    ]
    return " ".join(str(value) for value in values if value not in (None, ""))


def _search_variants(variants: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    """Search already filtered variants before pagination."""
    terms = [term.lower() for term in str(query or "").split() if term.strip()]
    if not terms:
        return variants
    matches = []
    for variant in variants:
        text = _variant_search_text(variant).lower()
        if all(term in text for term in terms):
            matches.append(variant)
    return matches


def _collect_oncokb_gene_map(service, genes: list[str]) -> dict[str, dict]:
    """Return OncoKB gene records keyed by gene symbol when locally available."""
    if not genes:
        return {}
    public_cache = getattr(service, "oncokb_public_cache_repository", None)
    public_getter = getattr(public_cache, "get_gene_records", None)
    if callable(public_getter):
        public_records = public_getter(genes)
    else:
        public_records = {}
    return dict(public_records)


def _collect_oncokb_actionable_gene_map(service, genes: list[str]) -> dict[str, dict]:
    """Return historical local OncoKB actionable gene records keyed by gene symbol."""
    if not genes:
        return {}
    getter = getattr(service.oncokb_repository, "get_oncokb_action_gene_records", None)
    if callable(getter):
        return dict(getter(genes))
    return {}


def _collect_clinpgx_gene_map(service, genes: list[str]) -> dict[str, dict]:
    """Return ClinPGx public gene records keyed by variant gene symbol."""
    if not genes:
        return {}
    repository = getattr(service, "clinpgx_public_repository", None)
    getter = getattr(repository, "get_gene_records", None)
    if callable(getter):
        return dict(getter(genes))
    return {}


def _build_display_and_summary_sections(
    service,
    *,
    variants: list[dict],
    tiered_variants: list[dict],
    analysis_sections: list[str],
    sample: dict,
    sample_filters: dict,
    cnv_filters: dict,
    filter_genes: list[str],
    cnv_filter_genes: list[str],
    translocation_filter_genes: list[str],
    translocation_restricted: bool,
    assay_group: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build display and summary section dictionaries for report payloads."""
    display_sections_data: dict[str, Any] = {"snvs": deepcopy(variants)}
    summary_sections_data: dict[str, Any] = {"snvs": tiered_variants}

    if "CNV" in analysis_sections:
        cnvs = service.load_cnvs_for_sample(
            sample=sample,
            sample_filters=cnv_filters,
            filter_genes=cnv_filter_genes,
            assay_group=assay_group,
        )
        display_sections_data["cnvs"] = deepcopy(cnvs)
        summary_sections_data["cnvs"] = [cnv for cnv in cnvs if cnv.get("interesting")]

    if set(analysis_sections) & set(BIOMARKER_ANALYSES):
        biomarkers = list(
            service.biomarker_repository.get_sample_biomarkers(sample_id=str(sample["_id"]))
        )
        biomarkers = project_biomarkers(biomarkers, analysis_sections)
        display_sections_data["biomarkers"] = biomarkers
        summary_sections_data["biomarkers"] = biomarkers

    if "TRANSLOCATION" in analysis_sections:
        policy_settings = {
            "filter_genes": translocation_filter_genes,
            "assay_group": assay_group,
            "asp_id": sample.get("asp_id"),
            "diagnosis_id": sample.get("diagnosis_id"),
            "intent": "somatic",
        }
        translocation_policy = effective_policy(
            service.query_rule_service, "translocation", sample, assay_group=assay_group
        )
        transloc_query = build_transloc_query(
            str(sample["_id"]),
            policy_settings,
            policy=translocation_policy,
        )
        translocs = list(service.translocation_repository.get_sample_translocations(transloc_query))
        display_sections_data["translocs"] = filter_translocations_by_genes(
            translocs,
            filter_genes=translocation_filter_genes,
            restricted=translocation_restricted,
            settings=policy_settings,
            policy=translocation_policy,
        )

        summary_sections_data["translocs"] = [
            transloc
            for transloc in display_sections_data.get("translocs", [])
            if transloc.get("interesting")
        ]

    return display_sections_data, summary_sections_data


def variant_table_page(
    repository,
    selection,
    *,
    search_query: str,
    sort_specs: list[tuple[str, str]],
    page: int,
    per_page: int,
    page_sorter: TablePageSorter = in_memory_sorted_page,
):
    """Order matching SNVs before slicing the requested review page."""

    def select_page(candidates):
        return select_table_rows(
            candidates,
            search_query=search_query,
            text_builder=_variant_search_text,
            specs=sort_specs,
            default_order=_variant_review_order,
            value_getter=_variant_sort_value,
            page=page,
            per_page=per_page,
            page_sorter=page_sorter,
        )

    return repository.case_variant_page(
        selection,
        select_page=select_page,
        af_only=not search_query
        and all(field in {"case_vaf", "control_vaf", "gene"} for field, _ in sort_specs),
    )


def list_variants_payload(
    *,
    service,
    query: AnalysisQuery,
    sample: dict,
    add_global_annotations_fn,
    build_query_fn,
    get_filter_conseq_terms_fn,
    assay_config_getter,
    paginate: bool = True,
    include_alignments: bool = True,
    include_report_context: bool | None = None,
    page_sorter: TablePageSorter = in_memory_sorted_page,
) -> dict[str, Any]:
    """Build a paginated DNA table payload or complete report-context payload."""
    if include_report_context is None:
        include_report_context = not paginate
    assay_config = assay_config_getter(sample)
    if not assay_config:
        raise setup_error(
            "ASPC could not be resolved for the sample",
            (
                f"Sample '{sample.get('name', sample.get('_id'))}' could not resolve an assay "
                "configuration during DNA findings loading."
            ),
        )

    query_params = query.parameters
    intent = str(query_params.get("intent") or "somatic").strip().lower()
    analysis_intents = [
        str(value).lower()
        for value in sample.get("analysis_intents")
        or assay_config.get("analysis_intents")
        or ["somatic"]
    ]
    active_snv_intents = snv_filter_intents(sample, assay_config)
    if intent not in active_snv_intents:
        raise setup_error(
            "Small-variant analysis intent is unavailable for this sample",
            (
                f"Sample '{sample.get('name', sample.get('_id'))}' does not enable the "
                f"'{intent}' small-variant profile in the applied SNV filter flow."
            ),
        )

    sample_filters = merge_filter_defaults(
        sample.get("filters"),
        assay_config.get("filters"),
        asp_category=str(sample.get("asp_category") or "dna"),
        analysis_intents=analysis_intents,
    )
    sample = {**sample, "analysis_intents": analysis_intents, "filters": sample_filters}
    snv_filters = merged_dna_variant_filters(
        sample_filters,
        intent=intent,
        analysis_intents=analysis_intents,
    )
    assay_group = assay_config.get("asp_group", "unknown")
    diagnosis = sample.get("diagnosis_id")
    analysis_sections = normalize_analysis_sections(assay_config.get("analysis_types", []))

    assay_panel_doc = assay_resource(assay_config)
    checked_snvlists = snv_filters.get("snvlists", [])
    checked_snvlists_genes_dict = gene_list_resources(assay_config, checked_snvlists)
    genes_covered_in_panel, filter_genes = get_sample_effective_genes(
        sample,
        assay_panel_doc,
        checked_snvlists_genes_dict,
        target="snv",
        intent=intent,
    )
    filter_conseq = get_filter_conseq_terms_fn(snv_filters.get("vep_consequences", []))

    disp_pos = []
    verification_sample_used = None
    if assay_config.get("verification_samples"):
        for veri_key, verification_pos in assay_config.get("verification_samples", {}).items():
            if veri_key in sample.get("name", ""):
                disp_pos = verification_pos
                verification_sample_used = veri_key
                break

    finding_query = build_query_fn(
        assay_group,
        {
            "id": str(sample["_id"]),
            "max_freq": snv_filters["max_freq"],
            "min_freq": snv_filters["min_freq"],
            "max_control_freq": snv_filters.get("max_control_freq", 1.0),
            "min_depth": snv_filters["min_depth"],
            "min_alt_reads": snv_filters["min_alt_reads"],
            "max_popfreq": snv_filters["max_popfreq"],
            "exclude_flags": snv_filters.get("exclude_flags", []),
            "filter_conseq": filter_conseq,
            "filter_genes": filter_genes,
            "restrict_to_genes": True,
            "disp_pos": disp_pos,
            "asp_id": sample.get("asp_id"),
            "diagnosis_id": sample.get("diagnosis_id") or assay_config.get("diagnosis_id"),
        },
        intent=intent,
        policy=effective_policy(
            service.query_rule_service, "snv", sample, assay_group=assay_group, intent=intent
        ),
    )

    search_query = str(query_params.get("q", "")).strip()
    sort_specs = parse_sort_specs(query_params)
    requires_full_annotation = include_report_context or any(
        field == "tier" for field, _ in sort_specs
    )
    if paginate and not requires_full_annotation:
        page, per_page = query_pagination(query.parameters)

        page_rows, pagination_meta = variant_table_page(
            service.variant_repository,
            finding_query,
            search_query=search_query,
            sort_specs=sort_specs,
            page=page,
            per_page=per_page,
            page_sorter=page_sorter,
        )
        variants = [hydrate_variant_hotspots(row) for row in page_rows]
    else:
        source = service.variant_repository.get_case_variants(finding_query)
        hydrated = (hydrate_variant_hotspots(row) for row in source)
        if include_report_context:
            variants = sorted(hydrated, key=_variant_case_af_value, reverse=True)
        else:
            variants = sorted(hydrated, key=_variant_review_order)
        if search_query:
            variants = _search_variants(variants, search_query)
    if include_report_context:
        variants = service.variant_repository.hydrate_finding_comments_many(variants)
    if requires_full_annotation:
        variants = service.blacklist_repository.add_blacklist_data(
            variants, assay_group, asp_id=sample["asp_id"]
        )
        _annotated, tiered_variants = add_global_annotations_fn(
            variants,
            assay_group,
            diagnosis,
            sample_context=assay_config["aspc_resolution"]["context"],
        )
    else:
        tiered_variants = []
    if not paginate or requires_full_annotation:
        variants = _sort_variants_for_table(variants, sort_specs=sort_specs)

    sample_ids = get_case_and_control_sample_ids(sample)
    alignment_files = alignment_files_payload(
        sample,
        sample_ids,
        service.bam_record_repository.get_bams,
        asp=assay_panel_doc,
        include_alignments=include_alignments,
    )
    vep_version = require_sample_vep_version(sample)
    vep_variant_class_meta = service.vep_metadata_repository.get_variant_class_translations(
        vep_version
    )
    vep_conseq_meta = service.vep_metadata_repository.get_conseq_translations(vep_version)
    has_hidden_comments = service.sample_repository.hidden_sample_comments(sample.get("_id"))
    insilico_panel_genelists = gene_list_resources(assay_config)
    all_panel_genelist_names = list(insilico_panel_genelists)
    assay_config_schema = build_form_spec(aspc_spec_for_category("DNA"))

    variants_page = variants
    if not paginate:
        pagination_meta = {
            "total": len(variants),
            "count": len(variants),
            "page_count": len(variants),
            "page": 1,
            "per_page": len(variants) or 50,
            "has_previous": False,
            "has_next": False,
        }
    elif requires_full_annotation:
        page, per_page = query_pagination(query.parameters)
        variants_page, pagination_meta = paginate_items(variants, page=page, per_page=per_page)

    # Annotation lookup is the costly part of the normal findings-table path:
    # a 50-row page must not perform a classification lookup for every one of
    # several thousand filtered findings. Report and export requests, and a
    # tier sort, retain the full context required to remain correct.
    if not include_report_context:
        variants_page = service.variant_repository.hydrate_finding_comments_many(variants_page)
    if not requires_full_annotation:
        variants_page = service.blacklist_repository.add_blacklist_data(
            variants_page, assay_group, asp_id=sample["asp_id"]
        )
        _annotated, tiered_variants = add_global_annotations_fn(
            variants_page,
            assay_group,
            diagnosis,
            sample_context=assay_config["aspc_resolution"]["context"],
        )

    context_variants = variants if include_report_context else variants_page
    variant_genes = [
        symbol
        for variant in context_variants
        if (symbol := variant.get("INFO", {}).get("selected_CSQ", {}).get("SYMBOL"))
    ]
    variant_genes = list(dict.fromkeys(variant_genes))
    oncokb_gene_map = _collect_oncokb_gene_map(service, variant_genes)
    oncokb_actionable_gene_map = _collect_oncokb_actionable_gene_map(
        service,
        variant_genes,
    )
    clinpgx_gene_map = _collect_clinpgx_gene_map(service, variant_genes)
    cosmic_cancer_gene_map_by_symbol = cosmic_cancer_gene_map(
        getattr(service, "cosmic_repository", None), variant_genes
    )
    if include_report_context:
        cnv_filters = merged_dna_cnv_filters(sample_filters)
        checked_cnvlists = cnv_filters.get("cnvlists", [])
        checked_cnvlists_genes_dict = gene_list_resources(assay_config, checked_cnvlists)
        cnv_scope = CnvGeneScope.resolve(sample, assay_panel_doc, checked_cnvlists_genes_dict)
        cnv_filter_genes = list(cnv_scope.genes)
        cnv_filters["restrict_to_genes"] = cnv_scope.restricted
        translocation_filters = merged_dna_translocation_filters(sample_filters)
        checked_translocation_lists = translocation_filters.get("fusionlists", [])
        checked_translocation_docs = gene_list_resources(assay_config, checked_translocation_lists)
        _translocation_covered, translocation_filter_genes = get_sample_effective_genes(
            sample,
            assay_panel_doc,
            checked_translocation_docs,
            target="translocation",
        )
        display_sections_data, summary_sections_data = _build_display_and_summary_sections(
            service,
            variants=variants,
            tiered_variants=tiered_variants,
            analysis_sections=analysis_sections,
            sample=sample,
            sample_filters=sample_filters,
            cnv_filters=cnv_filters,
            filter_genes=filter_genes,
            cnv_filter_genes=cnv_filter_genes,
            translocation_filter_genes=translocation_filter_genes,
            translocation_restricted=True,
            assay_group=assay_group,
        )
        selected_list_ids = list(
            dict.fromkeys(
                [
                    *checked_snvlists,
                    *cnv_filters.get("cnvlists", []),
                    *translocation_filters.get("fusionlists", []),
                ]
            )
        )
        selected_list_docs = gene_list_resources(assay_config, selected_list_ids)
        applied_gene_lists = [
            {
                **document,
                "isgl_id": isgl_id,
                "selected_for": [
                    domain
                    for domain, selected_ids in (
                        ("snv", checked_snvlists),
                        ("cnv", cnv_filters.get("cnvlists", [])),
                        ("translocation", translocation_filters.get("fusionlists", [])),
                    )
                    if isgl_id in selected_ids
                ],
            }
            for isgl_id, document in selected_list_docs.items()
        ]
        context = prepare_report_context(
            sample=sample,
            asp=assay_panel_doc or {},
            aspc=assay_config,
            analyte="dna",
            applied_gene_lists=applied_gene_lists,
            report_sections_data=summary_sections_data,
            intent=intent,
        )
        if intent == "germline":
            context = prepare_snv_profile_context(
                sample=sample,
                asp=assay_panel_doc or {},
                aspc=assay_config,
                sample_filters=sample_filters,
                findings=summary_sections_data["snvs"],
                intent="germline",
            )
        evaluation_options = {}
        if (
            intent == "somatic"
            and "germline" in active_snv_intents
            and "SNV" in analysis_sections
            and service.clinical_rule_service is not None
        ):
            germline_findings = load_report_snv_findings(
                sample=sample,
                assay_config=assay_config,
                sample_filters=sample_filters,
                intent="germline",
                disp_pos=disp_pos,
                consequence_terms=get_filter_conseq_terms_fn,
                variant_repository=service.variant_repository,
                blacklist_repository=service.blacklist_repository,
                annotation_repository=service.annotation_repository,
                query_rule_service=service.query_rule_service,
            )
            evaluation_options["intent_contexts"] = {
                "germline": prepare_snv_profile_context(
                    sample=sample,
                    asp=assay_panel_doc or {},
                    aspc=assay_config,
                    sample_filters=sample_filters,
                    findings=_search_variants(germline_findings, search_query),
                    intent="germline",
                )
            }
        ai_text = rendered_summary(
            service.clinical_rule_service.evaluate(
                aspc=assay_config, context=context, **evaluation_options
            )
            if service.clinical_rule_service is not None
            else None
        )
    else:
        display_sections_data = {"snvs": variants_page}
        # Biomarkers remain part of the table response when enabled, but do
        # not require report-wide construction or enrichment of every SNV.
        if set(analysis_sections) & set(BIOMARKER_ANALYSES):
            display_sections_data["biomarkers"] = project_biomarkers(
                service.biomarker_repository.get_sample_biomarkers(sample_id=str(sample["_id"])),
                analysis_sections,
            )
        ai_text = ""

    return {
        "sample": sample,
        "meta": {
            "request_path": query.source_path,
            **pagination_meta,
            "tiered": tiered_variants if include_report_context else [],
            "tiered_count": len(tiered_variants) if requires_full_annotation else None,
            "search": search_query,
            "sort": sort_spec_to_query_value(sort_specs),
            "intent": intent,
        },
        "filters": sample_filters,
        "assay_group": assay_group,
        "diagnosis": diagnosis,
        "analysis_sections": analysis_sections,
        "assay_config": assay_config,
        "assay_config_schema": assay_config_schema,
        "assay_panel_doc": assay_panel_doc,
        "assay_panels": list(insilico_panel_genelists.values()),
        "all_panel_genelist_names": all_panel_genelist_names,
        "checked_snvlists": checked_snvlists,
        "checked_snvlists_dict": genes_covered_in_panel,
        "filter_genes": filter_genes,
        "sample_ids": sample_ids,
        **alignment_files,
        "hidden_comments": has_hidden_comments,
        "vep_var_class_translations": vep_variant_class_meta,
        "vep_conseq_translations": vep_conseq_meta,
        "oncokb_genes": list(oncokb_gene_map),
        "oncokb_gene_map": oncokb_gene_map,
        "oncokb_actionable_genes": list(oncokb_actionable_gene_map),
        "oncokb_actionable_gene_map": oncokb_actionable_gene_map,
        "clinpgx_genes": list(clinpgx_gene_map),
        "clinpgx_gene_map": clinpgx_gene_map,
        "cosmic_cancer_gene_map": cosmic_cancer_gene_map_by_symbol,
        "verification_sample_used": verification_sample_used,
        "variants": variants_page,
        "display_sections_data": display_sections_data,
        "ai_text": ai_text,
    }


def plot_context_payload(*, service, sample: dict, assay_config_getter) -> dict[str, Any]:
    """Build plot context payload for DNA routes."""
    assay_config = assay_config_getter(sample)
    if not assay_config:
        raise setup_error(
            "ASPC could not be resolved for the sample",
            (
                f"Sample '{sample.get('name', sample.get('_id'))}' could not resolve an assay "
                "configuration while loading DNA plot context."
            ),
        )
    assay_config_schema = build_form_spec(aspc_spec_for_category("DNA"))
    return {
        "sample": sample,
        "assay_config": assay_config,
        "assay_config_schema": assay_config_schema,
        "plots_base_dir": assay_config.get("reporting", {}).get("plots_path", None),
    }


def biomarkers_payload(*, service, sample: dict, assay_config_getter) -> dict[str, Any]:
    """Select measurements enabled in the sample's resolved ASPC.

    Args:
        service: DNA service providing the measurement repository.
        sample: Authorized sample document.
        assay_config_getter: Resolver honoring the sample's stored configuration revision.

    Returns:
        Selected measurements and sample metadata.
    """
    config = assay_config_getter(sample)
    biomarkers = project_biomarkers(
        service.biomarker_repository.get_sample_biomarkers(sample_id=str(sample["_id"])),
        config.get("analysis_types") or [],
    )
    return {"sample": sample, "meta": {"count": len(biomarkers)}, "biomarkers": biomarkers}


def classification_tier(classification: dict[str, Any] | None) -> int | None:
    """Extract a displayable tier from a scoped classification.

    Args:
        classification: Classification with a class value, or None.

    Returns:
        Integer tier from one through four, or None for missing, invalid,
        or out-of-range values.
    """
    try:
        tier = int((classification or {}).get("class"))
    except (TypeError, ValueError):
        return None
    return tier if tier in {1, 2, 3, 4} else None


def variant_occurrences(
    *, service, variant: dict, assay_access, context: dict, assay_config_getter
) -> list[dict]:
    """Resolve the latest accessible occurrences and their sample-specific classifications."""
    tier_by_scope: dict[tuple[str, ...], int | None] = {}
    in_other = service.variant_repository.get_variant_in_other_samples(
        variant, assay_access=assay_access
    )
    resolved_contexts: dict[tuple, dict] = {}
    for match in in_other:
        matched_sample = match.pop("configuration_sample", None)
        match["tier"] = None
        if not matched_sample:
            continue
        key = sample_configuration_key(matched_sample)
        if key not in resolved_contexts:
            resolved_contexts[key] = assay_config_getter(matched_sample)["aspc_resolution"][
                "context"
            ]
        matched_context = resolved_contexts[key]
        if matched_context.get("environment") != context.get("environment"):
            continue
        matched_group = matched_context.get("group_id")
        matched_diagnosis = match.get("diagnosis")
        match["assay_group"] = matched_group
        if not matched_group:
            continue
        scope = (
            matched_group,
            matched_diagnosis,
            matched_context.get("assay_id"),
            matched_context.get("environment"),
            str(matched_sample["_id"]),
        )
        if scope not in tier_by_scope:
            _, matched_classification, _, _ = service.annotation_repository.get_global_annotations(
                {**variant, "SAMPLE_ID": str(matched_sample["_id"])},
                matched_group,
                matched_diagnosis,
                sample_context=matched_context,
            )
            tier_by_scope[scope] = classification_tier(matched_classification)
        match["tier"] = tier_by_scope[scope]

    return in_other


def variant_knowledge(*, service, variant: dict, sample: dict) -> dict[str, Any]:
    """Read installed knowledgebase evidence for the selected allele, transcript and assembly."""
    selected_csq = _selected_csq(variant)
    expression = service.expression_repository.get_expression_data(
        list(dict.fromkeys(feature_without_version(t) for t in variant.get("transcripts", [])))
    )
    csq_terms = consequence_terms(selected_csq.get("Consequence"))
    variant_desc = "NOTHING_IN_HERE"
    if (
        selected_csq.get("SYMBOL") == "CALR"
        and selected_csq.get("EXON") == "9/9"
        and "frameshift_variant" in csq_terms
    ):
        variant_desc = "EXON 9 FRAMESHIFT"
    if (
        selected_csq.get("SYMBOL") == "FLT3"
        and "SVLEN" in variant.get("INFO", {})
        and variant.get("INFO", {}).get("SVLEN", 0) > 10
    ):
        variant_desc = "ITD"

    civic = service.civic_repository.get_civic_data(variant, variant_desc)
    civic_gene = service.civic_repository.get_civic_gene_info(selected_csq.get("SYMBOL"))

    oncokb_hgvsp = []
    if selected_csq.get("HGVSp"):
        hgvsp = one_letter_p(selected_csq.get("HGVSp")).replace("p.", "")
        oncokb_hgvsp.append(hgvsp)
    if csq_terms.intersection(
        {
            "frameshift_variant",
            "stop_gained",
            "frameshift_deletion",
            "frameshift_insertion",
        }
    ):
        oncokb_hgvsp.append("Truncating Mutations")

    oncokb = service.oncokb_repository.get_oncokb_anno(variant, oncokb_hgvsp)
    oncokb_action = service.oncokb_repository.get_oncokb_action(variant, oncokb_hgvsp)
    public_cache = getattr(service, "oncokb_public_cache_repository", None)
    public_gene_getter = getattr(public_cache, "get_gene_record", None)
    oncokb_gene = (
        public_gene_getter(selected_csq.get("SYMBOL")) if callable(public_gene_getter) else None
    ) or service.oncokb_repository.get_oncokb_gene(selected_csq.get("SYMBOL"))
    clinpgx_gene_getter = getattr(
        getattr(service, "clinpgx_public_repository", None),
        "get_gene_record",
        None,
    )
    clinpgx_gene = (
        clinpgx_gene_getter(selected_csq.get("SYMBOL")) if callable(clinpgx_gene_getter) else None
    )
    brca_exchange = service.brca_repository.get_brca_data(variant, sample.get("genome_build"))
    iarc_tp53 = service.iarc_tp53_repository.find_iarc_tp53(variant)
    cosmic = service.cosmic_repository.get_variant_evidence(
        variant, genome_build=sample.get("genome_build")
    )

    return {
        "expression": expression,
        "civic": civic,
        "civic_gene": civic_gene,
        "oncokb": oncokb,
        "oncokb_action": oncokb_action,
        "oncokb_gene": oncokb_gene,
        "clinpgx_gene": clinpgx_gene,
        "brca_exchange": brca_exchange,
        "iarc_tp53": iarc_tp53,
        "cosmic": cosmic,
    }


def variant_context_payload(
    *,
    service,
    sample: dict,
    var_id: str,
    assay_access: list[dict] | None = None,
    include_evidence: bool = True,
    include_alignments: bool = True,
    add_alt_class_fn,
    assay_config_getter,
) -> dict[str, Any]:
    """Build single-variant context payload for DNA routes."""
    variant = service.variant_repository.get_variant(var_id)
    if not variant:
        raise api_error(404, "Variant not found")
    if str(variant.get("SAMPLE_ID", "")) != str(sample.get("_id")):
        raise api_error(404, "Variant not found for sample")

    assay_config = assay_config_getter(sample)
    if not assay_config:
        raise setup_error(
            "ASPC could not be resolved for the sample",
            (
                f"Sample '{sample.get('name', sample.get('_id'))}' could not resolve an assay "
                "configuration during DNA variant loading."
            ),
        )
    assay_group = assay_config.get("asp_group", "unknown")
    diagnosis = sample.get("diagnosis_id")

    variant = service.blacklist_repository.add_blacklist_data(
        [variant], assay_group, asp_id=sample["asp_id"]
    )[0]
    annotations, latest_classification, other_classifications, annotations_interesting = (
        service.annotation_repository.get_global_annotations(
            variant,
            assay_group,
            diagnosis,
            sample_context=assay_config["aspc_resolution"]["context"],
            include_history=True,
        )
    )
    assay_group_mappings = service.assay_panel_repository.get_asp_group_mappings()
    has_hidden_comments = service.variant_repository.hidden_var_comments(var_id)
    if not latest_classification or latest_classification.get("class") == 999:
        variant = add_alt_class_fn(
            variant,
            assay_group,
            diagnosis,
            sample_context=assay_config["aspc_resolution"]["context"],
        )
    else:
        variant["additional_classifications"] = None

    vep_version = require_sample_vep_version(sample)
    genome_build = vep_genome_build(sample.get("genome_build"))
    transcript_vault = (
        service.anno_vep_repository.get_for_variant(
            genome_build=genome_build,
            simple_id_hash=variant.get("simple_id_hash"),
            vep_version=vep_version,
        )
        if genome_build is not None
        else None
    )
    raw_transcripts = [
        dict(csq) for csq in (transcript_vault or {}).get("CSQ") or [] if isinstance(csq, dict)
    ]
    selected_csq = variant.get("INFO", {}).get("selected_CSQ") or {}
    if selected_csq:
        feature = selected_csq.get("Feature")
        selected_row = next(
            (row for row in raw_transcripts if feature and row.get("Feature") == feature), {}
        )
        # Include the stored selection even when the versioned vault has no matching row.
        raw_transcripts = [
            {**selected_row, **selected_csq},
            *(row for row in raw_transcripts if not feature or row.get("Feature") != feature),
        ]
    hgnc_repository = getattr(service, "hgnc_repository", None)
    get_hgnc_records = getattr(hgnc_repository, "get_metadata_by_ids_and_symbols", None)
    if callable(get_hgnc_records):
        hgnc_records = get_hgnc_records(
            [str(csq.get("HGNC_ID") or "") for csq in raw_transcripts],
            [str(csq.get("SYMBOL") or "") for csq in raw_transcripts],
        )
        hgnc_by_id, hgnc_by_symbol = build_hgnc_lookup_maps(hgnc_records)
        transcripts = annotate_transcript_provenance(
            raw_transcripts,
            hgnc_by_id=hgnc_by_id,
            hgnc_by_symbol=hgnc_by_symbol,
        )
    else:
        transcripts = annotate_transcript_provenance(raw_transcripts)
    transcript_classifications = (
        service.annotation_repository.get_latest_transcript_classifications(
            variant,
            transcripts,
            assay_group,
            diagnosis,
            sample_context=assay_config["aspc_resolution"]["context"],
        )
    )
    for transcript in transcripts:
        classification = transcript_classifications.get(str(transcript.get("Feature") or ""))
        tier = classification_tier(classification)
        if tier is not None:
            transcript["tier"] = tier
    sample_ids = get_case_and_control_sample_ids(sample)
    review = {
        "sample": sample,
        "sample_summary": {
            "id": str(sample.get("_id")),
            "name": sample.get("name"),
            "assay": sample.get("asp_id"),
            "assay_group": assay_group,
            "diagnosis": diagnosis,
        },
        "variant": variant,
        "transcripts": transcripts,
        "annotations": annotations,
        "latest_classification": latest_classification,
        "other_classifications": other_classifications,
        "annotations_interesting": annotations_interesting,
        "has_hidden_comments": has_hidden_comments,
        "hidden_comments": has_hidden_comments,
        "assay_group": assay_group,
        "diagnosis": diagnosis,
        "pon": format_pon(variant),
        "sample_ids": sample_ids,
        **alignment_files_payload(
            sample,
            sample_ids,
            service.bam_record_repository.get_bams,
            asp=assay_resource(assay_config),
            include_alignments=include_alignments,
        ),
        "vep_var_class_translations": service.vep_metadata_repository.get_variant_class_translations(
            vep_version
        ),
        "vep_conseq_translations": service.vep_metadata_repository.get_conseq_translations(
            vep_version
        ),
        "assay_group_mappings": assay_group_mappings,
    }
    if include_evidence:
        occurrences = variant_occurrences(
            service=service,
            variant=variant,
            assay_access=assay_access,
            context=assay_config["aspc_resolution"]["context"],
            assay_config_getter=assay_config_getter,
        )
        review.update(in_other_samples=occurrences, in_other=occurrences)
        review.update(variant_knowledge(service=service, variant=variant, sample=sample))
    return review
