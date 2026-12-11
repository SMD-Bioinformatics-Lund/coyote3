# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Home route API contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from coyote.config.constants import DEFAULT_ENVIRONMENT

SampleListSection = Literal["both", "live", "reported"]
SampleListResult = Literal["full", "table", "count", "export"]


@dataclass(frozen=True)
class SamplePageWindow:
    """Independent sort order, row offset and maximum row count for a worklist section."""

    sort: str
    offset: int
    limit: int


class HomeSamplesPayload(BaseModel):
    """Represent the home samples payload."""

    has_sample_assignments: bool | None = Field(
        default=None,
        description="Whether the actor has any assay/environment access before list filters.",
    )
    live_samples: list[dict[str, Any]]
    done_samples: list[dict[str, Any]]
    live_total: int = Field(default=0, ge=0)
    done_total: int = Field(default=0, ge=0)
    status: str
    search_mode: str
    sample_view: str = "all"
    profile_scope: str = DEFAULT_ENVIRONMENT
    page: int = 1
    per_page: int = 30
    live_page: int = 1
    live_per_page: int = 30
    done_page: int = 1
    done_per_page: int = 30
    has_next_live: bool = False
    has_next_done: bool = False
    panel_type: str | None = None
    panel_tech: str | None = None
    assay_group: str | None = None
    added_from: datetime | None = None
    added_until: datetime | None = None


class HomeItemsPayload(BaseModel):
    """Represent the home items payload."""

    items: list[Any]


class SampleNavigationCountsPayload(BaseModel):
    """Represent visible ready-sample counts grouped for assay navigation."""

    counts: dict[str, int] = Field(default_factory=dict)
    profile_scope: str = DEFAULT_ENVIRONMENT


class HomeEffectiveGenesPayload(HomeItemsPayload):
    """Represent the home effective genes payload."""

    asp_covered_genes_count: int


class HomeEditContextPayload(BaseModel):
    """Represent the home edit context payload."""

    sample: dict[str, Any]
    diagnosis_display_name: str | None = Field(
        default=None,
        description="Current display name of the sample's saved diagnosis, if registered.",
    )
    overview_warning: str | None = None
    comments: list[dict[str, Any]] = Field(default_factory=list)
    asp: dict[str, Any]
    sample_expected_files: list[dict[str, Any]] = Field(default_factory=list)
    snv_genelist_options: list[dict[str, Any]] = Field(default_factory=list)
    snv_flag_options: list[str] = Field(default_factory=list)
    snv_filter_intents: list[str] = Field(default_factory=list)
    snv_filter_mode: Literal["shared", "independent"] | None = None
    cnvlist_options: list[dict[str, Any]] = Field(default_factory=list)
    fusionlist_options: list[dict[str, Any]] = Field(default_factory=list)
    fusion_caller_options: list[str] = Field(default_factory=list)
    fusion_annotation_metadata: dict[str, list[str]] = Field(default_factory=dict)
    selected_gene_panels: dict[str, Any] = Field(default_factory=dict)
    analysis_sections: list[str] = Field(default_factory=list)
    analysis_counts_raw: dict[str, int] = Field(default_factory=dict)
    analysis_counts_filtered: dict[str, int] = Field(default_factory=dict)
    variant_stats_raw: Any = None
    variant_stats_filtered: Any = None
    biomarkers: list[dict[str, Any]] = Field(default_factory=list)
    aspc_update: dict[str, Any] = Field(default_factory=dict)


class HomeChangeStatusPayload(BaseModel):
    """Represent the home change status payload."""

    status: str
    sample_id: str
    action: str
    isgl_ids: list[str] | None = None
    label: str | None = None
    gene_count: int | None = None
    list_type: str | None = None


class HomeReportContextPayload(BaseModel):
    """Represent the home report context payload."""

    sample_id: str
    report_id: str
    report_name: str | None = None
    filepath: str | None = None
    pdf_report_name: str | None = None
    pdf_filepath: str | None = None
    asp_id: str | None = None
    diagnosis_id: str | None = None
    environment: str | None = None
    author: str | None = None
    time_created: datetime | None = None
    finding_count: int = 0
    analysis_counts: dict[str, int] = Field(default_factory=dict)
    findings: list[dict[str, Any]] = Field(default_factory=list)
