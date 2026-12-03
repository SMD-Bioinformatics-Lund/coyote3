# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Canonical coverage router module."""

from __future__ import annotations

from coyote.application.operations.coverage import Coverage
from coyote.application.operations.samples import Sample
from coyote.contracts.coverage import (
    CoverageBlacklistedPayload,
    CoverageExportSelection,
    CoverageSamplePayload,
)
from coyote.contracts.dna import DnaCsvExportContextPayload
from fastapi import APIRouter, Depends, Query

from coyote_api.app.deps.application import get_coverage, get_sample
from coyote_api.app.deps.modules import RequireModules
from coyote_api.app.utilities.serialization import convert_to_serializable
from coyote_api.interfaces.http.tags import TAG_COVERAGE
from coyote_api.security.access import ApiUser, require_access

router = APIRouter(tags=[TAG_COVERAGE], dependencies=[Depends(RequireModules("dna_analysis"))])


@router.get("/api/v1/samples/{sample_id}/coverage", response_model=CoverageSamplePayload)
def coverage_sample_read(
    sample_id: str,
    cov_cutoff: int = Query(default=500, ge=1),
    user: ApiUser = Depends(require_access(permission="sample:view")),
    service: Sample = Depends(get_sample),
    gene_list_id: str | None = None,
):
    """Return stored v2 coverage intervals or D4 gene/exon coverage for a sample.

    \u000c

    Args:
        sample_id: Sample identifier to inspect.
        cov_cutoff: Coverage threshold for low-coverage detection.
        user: Authenticated user requesting coverage data.
        service: Coverage workflow service.
        gene_list_id: Optional captured D4 gene list; unavailable for v2 interval data.

    Returns:
        dict: Coverage payload for the requested sample.
    """
    return convert_to_serializable(service.coverage(cutoff=cov_cutoff, gene_list_id=gene_list_id))


@router.post(
    "/api/v1/samples/{sample_id}/coverage/exports/context",
    response_model=DnaCsvExportContextPayload,
)
def export_coverage_context(
    sample_id: str,
    selection: CoverageExportSelection,
    user: ApiUser = Depends(require_access(permission="coverage.low:download")),
    service: Sample = Depends(get_sample),
):
    """Build the selected interval or D4 CSV after checking current sample and export access."""
    return service.export_coverage(selection).model_dump()


@router.get("/api/v1/coverage/blacklisted/{group}", response_model=CoverageBlacklistedPayload)
def coverage_blacklisted_read(
    group: str,
    user: ApiUser = Depends(require_access(permission="sample:view")),
    service: Coverage = Depends(get_coverage),
):
    """Return blacklisted coverage regions for an assay group.

    \u000c

    Args:
        group: Assay group to inspect.
        user: Authenticated user requesting blacklist data.
        service: Coverage workflow service.

    Returns:
        dict: Blacklisted-region payload for the assay group.
    """
    return convert_to_serializable(service.blacklisted(group))
