# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""DNA route API contracts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel


class DnaTieredVariantsPayload(RootModel[list[dict[str, Any]]]):
    """All small variants selected by the established scoped tiering and exclusion rules."""


class DnaVariantsListPayload(BaseModel):
    """Represent the dna variants list payload."""

    sample: dict[str, Any]
    meta: dict[str, Any]
    filters: dict[str, Any]
    assay_group: str
    diagnosis: str | None = None
    analysis_sections: list[Any]
    assay_config: dict[str, Any]
    assay_config_schema: dict[str, Any] | None = None
    assay_panel_doc: dict[str, Any] | None = None
    assay_panels: list[dict[str, Any]]
    all_panel_genelist_names: list[Any]
    checked_snvlists: list[Any]
    checked_snvlists_dict: dict[str, Any]
    filter_genes: list[str]
    sample_ids: dict[str, str]
    bam_id: Any
    bai_id: dict[str, str] = Field(default_factory=dict)
    design_bed_paths: list[str] = Field(default_factory=list)
    hidden_comments: bool
    vep_var_class_translations: dict[str, Any]
    vep_conseq_translations: dict[str, Any]
    oncokb_genes: list[str]
    oncokb_gene_map: dict[str, Any] = {}
    oncokb_actionable_genes: list[str] = []
    oncokb_actionable_gene_map: dict[str, Any] = {}
    clinpgx_genes: list[str] = []
    clinpgx_gene_map: dict[str, Any] = {}
    cosmic_cancer_gene_map: dict[str, Any] = {}
    verification_sample_used: str | None = None
    variants: list[dict[str, Any]]
    display_sections_data: dict[str, Any]
    ai_text: str


class DnaPlotContextPayload(BaseModel):
    """Represent the dna plot context payload."""

    sample: dict[str, Any]
    assay_config: dict[str, Any]
    assay_config_schema: dict[str, Any] | None = None
    plots_base_dir: str | None = None


class DnaHrdPayload(BaseModel):
    """Sample-scoped HRD measurements with availability metadata."""

    sample: dict[str, Any]
    meta: dict[str, Any]
    hrd: list[dict[str, Any]]


class BiomarkerAssessmentRequest(BaseModel):
    """Assign a manual assessment using the last observed assessment revision."""

    model_config = ConfigDict(extra="forbid")

    value: Literal["HIGH", "MODERATE", "LOW"] | None
    expected_revision: int = Field(ge=0)


class DnaBiomarkersPayload(BaseModel):
    """Enabled measurements and their saved manual assessments for a DNA sample."""

    biomarkers: list[dict[str, Any]]
    analysis_types: list[str]


class DnaMsiPayload(BaseModel):
    """Sample-scoped MSI measurements with availability metadata."""

    sample: dict[str, Any]
    meta: dict[str, Any]
    msi: list[dict[str, Any]]


class DnaTmbPayload(BaseModel):
    """Sample-scoped TMB measurements with availability metadata."""

    sample: dict[str, Any]
    meta: dict[str, Any]
    tmb: list[dict[str, Any]]


class DnaVariantReviewPayload(BaseModel):
    """Variant review data independent of knowledgebase and cross-sample lookups."""

    sample: dict[str, Any]
    sample_summary: dict[str, Any]
    variant: dict[str, Any]
    transcripts: list[dict[str, Any]]
    annotations: list[dict[str, Any]]
    latest_classification: dict[str, Any] | None = None
    other_classifications: list[dict[str, Any]]
    annotations_interesting: dict[str, Any]
    has_hidden_comments: bool
    hidden_comments: bool
    assay_group: str
    diagnosis: str | None = None
    pon: Any
    sample_ids: dict[str, str]
    bam_id: Any
    bai_id: dict[str, str] = Field(default_factory=dict)
    design_bed_paths: list[str] = Field(default_factory=list)
    vep_var_class_translations: dict[str, Any]
    vep_conseq_translations: dict[str, Any]
    assay_group_mappings: dict[str, Any]


class DnaVariantKnowledgePayload(BaseModel):
    """Installed knowledgebase evidence for this finding."""

    expression: Any
    civic: Any
    civic_gene: Any
    oncokb: Any
    oncokb_action: Any
    oncokb_gene: Any
    clinpgx_gene: Any = None
    brca_exchange: Any
    iarc_tp53: Any
    cosmic: dict[str, Any]


class DnaVariantContextPayload(DnaVariantReviewPayload, DnaVariantKnowledgePayload):
    """Complete small-variant context for clients requesting a single response."""

    in_other_samples: list[dict[str, Any]]
    in_other: list[dict[str, Any]]


class DnaCnvListPayload(BaseModel):
    """Represent the dna cnv list payload."""

    sample: dict[str, Any]
    meta: dict[str, Any]
    filters: dict[str, Any]
    cnvs: list[dict[str, Any]]
    cosmic_cancer_gene_map: dict[str, Any] = Field(default_factory=dict)


class DnaCnvContextPayload(BaseModel):
    """Represent the dna cnv context payload."""

    sample: dict[str, Any]
    sample_summary: dict[str, Any]
    cnv: dict[str, Any]
    latest_classification: dict[str, Any] | None = None
    other_classifications: list[dict[str, Any]] = Field(default_factory=list)
    annotations: list[dict[str, Any]]
    sample_ids: dict[str, str]
    bam_id: Any
    bai_id: dict[str, str] = Field(default_factory=dict)
    design_bed_paths: list[str] = Field(default_factory=list)
    has_hidden_comments: bool
    hidden_comments: bool
    assay_group: str
    cosmic: dict[str, Any]


class DnaTranslocationsPayload(BaseModel):
    """Represent the dna translocations payload."""

    sample: dict[str, Any]
    meta: dict[str, Any]
    filters: dict[str, Any]
    snpeff_conseq_translations: dict[str, Any]
    translocations: list[dict[str, Any]]
    cosmic_cancer_gene_map: dict[str, Any] = Field(default_factory=dict)


class DnaTranslocationContextPayload(BaseModel):
    """Represent the dna translocation context payload."""

    sample: dict[str, Any]
    sample_summary: dict[str, Any]
    translocation: dict[str, Any]
    latest_classification: dict[str, Any] | None = None
    other_classifications: list[dict[str, Any]] = Field(default_factory=list)
    transcript_combinations: list[dict[str, Any]] = Field(default_factory=list)
    annotations: list[dict[str, Any]]
    sample_ids: dict[str, str]
    bam_id: Any
    bai_id: dict[str, str] = Field(default_factory=dict)
    design_bed_paths: list[str] = Field(default_factory=list)
    snpeff_conseq_translations: dict[str, Any]
    has_hidden_comments: bool
    hidden_comments: bool
    assay_group: str
    cosmic: dict[str, Any]


class DnaSnvExportRow(BaseModel):
    """Represent one SNV CSV export row."""

    gene: str = ""
    hgvsp: str = ""
    hgvsc: str = ""
    exon: str = ""
    intron: str = ""
    var_type: str = ""
    indel_size: str = ""
    consequence: str = ""
    pop_freq: str = ""
    tier: str = ""
    chr_pos: str = ""
    flags: str = ""
    case_gt: str = ""
    control_gt: str = ""
    false_positive: str = ""
    irrelevant: str = ""
    interesting: str = ""
    blacklisted: str = ""
    latest_comment: str = ""
    latest_comment_author: str = ""
    latest_comment_time: str = ""


class DnaCnvExportRow(BaseModel):
    """Represent one CNV CSV export row."""

    genes: str = ""
    region: str = ""
    size_bp: str = ""
    callers: str = ""
    copy_number: str = ""
    purity_copy_number: str = ""
    ref_alt_reads: str = ""
    status: str = ""
    artefact: str = ""
    false_positive: str = ""
    irrelevant: str = ""
    interesting: str = ""
    latest_comment: str = ""
    latest_comment_author: str = ""
    latest_comment_time: str = ""


class DnaTranslocExportRow(BaseModel):
    """Represent one translocation CSV export row."""

    gene_1: str = ""
    gene_2: str = ""
    positions: str = ""
    var_type: str = ""
    hgvsp: str = ""
    hgvsc: str = ""
    panel: str = ""
    status: str = ""
    false_positive: str = ""
    interesting: str = ""
    latest_comment: str = ""
    latest_comment_author: str = ""
    latest_comment_time: str = ""


class DnaOncoKbPublicPayload(BaseModel):
    """Represent an on-demand public OncoKB annotation lookup."""

    status: str
    source: str | None = None
    license: str | None = None
    message: str | None = None
    query: dict[str, Any]
    analysis_context: dict[str, Any] | None = None
    query_method: str | None = None
    responses: dict[str, Any] = Field(default_factory=dict)
    failures: dict[str, str] = Field(default_factory=dict)


class DnaClinPgxPublicPayload(BaseModel):
    """Represent an on-demand public ClinPGx gene knowledge lookup."""

    status: str
    source: str | None = None
    license: str | None = None
    message: str | None = None
    query: dict[str, Any]
    local_record: dict[str, Any] | None = None
    response: Any = None


class DnaStructuralTranscriptSelectionRequest(BaseModel):
    """Select one exact embedded SnpEff annotation combination."""

    annotation_key: str = Field(pattern=r"^[a-f0-9]{64}$")


class DnaTranscriptSelectionRequest(BaseModel):
    """Request to change the displayed transcript for a small variant."""

    feature_id: str


class DnaCsvExportContextPayload(BaseModel):
    """Represent CSV download context for web proxy routes."""

    filename: str
    content: str
    row_count: int
