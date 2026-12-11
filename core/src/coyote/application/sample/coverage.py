# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Coverage workflow service."""

from __future__ import annotations

import csv
from collections import defaultdict
from copy import deepcopy
from io import StringIO
from typing import Any

from coyote.application.common.access import enforce_assay_group
from coyote.application.common.assay_config import get_formatted_assay_config
from coyote.application.common.release_resources import assay_resource, gene_list_resources
from coyote.application.coverage.processing import CoverageProcessingService
from coyote.contracts.coverage import CoverageExportSelection, CoverageIntervalPayload
from coyote.contracts.schemas.dna import CoverageDoc
from coyote.domain.common.csv_safety import spreadsheet_text
from coyote.domain.common.errors import setup_error, validation_error


class CoverageService:
    """Own coverage read and blacklist-view workflows."""

    @classmethod
    def from_store(cls, store: Any) -> "CoverageService":
        """Build the service from the runtime store."""
        return cls(
            assay_configuration_repository=store.assay_configuration_repository,
            assay_panel_repository=store.assay_panel_repository,
            d4_coverage_repository=store.d4_coverage_repository,
            coverage_repository=store.coverage_repository,
            d4_coverage_blacklist_repository=store.d4_coverage_blacklist_repository,
        )

    def __init__(
        self,
        *,
        assay_configuration_repository: Any,
        assay_panel_repository: Any,
        d4_coverage_repository: Any,
        coverage_repository: Any,
        d4_coverage_blacklist_repository: Any,
    ) -> None:
        """Create the service with explicit injected repositories."""
        self.assay_configuration_repository = assay_configuration_repository
        self.assay_panel_repository = assay_panel_repository
        self.d4_coverage_repository = d4_coverage_repository
        self.coverage_repository = coverage_repository
        self.d4_coverage_blacklist_repository = d4_coverage_blacklist_repository

    def sample_payload(
        self, *, sample: dict, cov_cutoff: int, gene_list_id: str | None = None
    ) -> dict[str, Any]:
        """Read v2 intervals or D4 low coverage within the captured assay scope.

        Args:
            sample: Sample payload to inspect.
            cov_cutoff: Coverage threshold for low-coverage detection.
            gene_list_id: Optional captured gene list narrowing D4 assay scope.
                None uses the complete assay scope; a selected list containing
                no genes matches no measurements.

        Returns:
            Migrated v2 samples return stored intervals without requiring D4
            gene resources or fabricating exon coverage. Other samples return
            coverage charts, summary rows and gene scope. A nonempty assay
            covered_genes list defines scope; otherwise use ingested coverage genes.
            Finding filters do not affect coverage eligibility.

        Raises:
            AppError: The applied configuration or its captured assay is unavailable
                or fails integrity validation, or the selected list is unavailable.
        """
        if sample.get("legacy") is True and sample.get("legacy_source") == "v2":
            if gene_list_id is not None:
                raise validation_error("Gene-list filtering is unavailable for legacy intervals")
            return self._interval_payload(sample=sample, cov_cutoff=cov_cutoff)

        sample_assay = sample.get("asp_id", "unknown")
        assay_config = get_formatted_assay_config(
            sample,
            assay_panel_repository=self.assay_panel_repository,
            assay_configuration_repository=self.assay_configuration_repository,
        )
        if not assay_config:
            raise setup_error(
                f"ASPC not registered for assay '{sample_assay}'",
                (
                    f"Sample '{sample.get('name', sample.get('_id'))}' requires coverage context for "
                    f"assay '{sample_assay}', but no active configuration can be resolved."
                ),
                hint="Create and activate the matching ASPC or its base configuration before opening coverage pages.",
            )

        assay_group = assay_config.get("asp_group", "unknown")
        assay_panel_doc = assay_resource(assay_config)
        assay_genes = assay_panel_doc.get("covered_genes") or []
        captured = {str(gene).strip() for gene in assay_genes if str(gene).strip()}
        lists = gene_list_resources(assay_config)
        if gene_list_id is not None and gene_list_id not in lists:
            raise validation_error("Choose a gene list from the sample's applied configuration")
        selected = set(lists[gene_list_id].get("genes") or []) if gene_list_id is not None else None
        requested = captured if selected is None else captured & selected
        # Older panels may omit their covered genes. Recover their scope from the measured keys.
        projection = requested if assay_genes or selected == set() else None
        cov_dict = (
            self.d4_coverage_repository.get_sample_coverage(str(sample["_id"]), projection) or {}
        )
        if not assay_genes:
            measured = {
                str(gene).strip()
                for gene in CoverageProcessingService._genes_map(cov_dict)
                if str(gene).strip()
            }
            requested = measured if selected is None else measured & selected
        gene_scope = sorted(requested)
        sample_payload = deepcopy(sample)
        sample_payload.pop("_id", None)

        filtered_dict = CoverageProcessingService.find_low_covered_genes(
            cov_dict,
            cov_cutoff,
            assay_group,
            d4_coverage_blacklist_repository=self.d4_coverage_blacklist_repository,
            gene_scope=set(gene_scope),
        )
        cov_table = CoverageProcessingService.coverage_table(filtered_dict, cov_cutoff)
        filtered_dict = CoverageProcessingService.organize_data_for_d3(filtered_dict)

        return {
            "coverage_format": "d4",
            "coverage": filtered_dict,
            "cov_cutoff": cov_cutoff,
            "sample": sample_payload,
            "gene_scope": gene_scope,
            "gene_list_id": gene_list_id,
            "gene_lists": [
                {"id": identity, "label": row.get("displayname") or identity}
                for identity, row in sorted(lists.items())
            ],
            "smp_grp": assay_group,
            "cov_table": cov_table,
        }

    def _interval_payload(self, *, sample: dict, cov_cutoff: int) -> dict[str, Any]:
        """Read every stored v2 interval by sample ID, preserving unknown and zero depth.

        The caller has already enforced sample permission and assay/environment
        scope. This view does not apply D4 blacklists or infer genes from amplicon
        labels. The cutoff highlights rows; it does not discard stored evidence.
        """
        intervals = []
        for row in self.coverage_repository.get_sample_intervals(str(sample["_id"])):
            record = CoverageDoc.model_validate(row)
            intervals.append(
                CoverageIntervalPayload(
                    id=str(record.id_),
                    chr=record.chr,
                    start=record.start,
                    end=record.end,
                    avg_cov=record.avg_cov,
                    amplicon=record.amplicon,
                ).model_dump()
            )
        sample_payload = deepcopy(sample)
        sample_payload.pop("_id", None)
        return {
            "coverage_format": "interval",
            "intervals": intervals,
            "coverage": {},
            "cov_table": {},
            "cov_cutoff": cov_cutoff,
            "sample": sample_payload,
            "gene_scope": [],
            "gene_lists": [],
            "gene_list_id": None,
            "smp_grp": "",
        }

    def export_csv(self, *, sample: dict, selection: CoverageExportSelection) -> str:
        """Export server-owned values for rows still present under the requested coverage scope."""
        payload = self.sample_payload(
            sample=sample, cov_cutoff=selection.cov_cutoff, gene_list_id=selection.gene_list_id
        )
        intervals = payload.get("coverage_format") == "interval"
        if intervals:
            headers = ("Chromosomal region", "Size (bp)", "Average depth (×)", "Amplicon")
            available = {(None, row["id"]): row for row in payload["intervals"]}
        else:
            headers = ("Gene", "Region", "Chrom", "Start", "End", "Coverage", "Exon")
            available = {
                (gene, str(region)): row
                for gene, regions in payload["cov_table"].items()
                for region, row in regions.items()
            }
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(headers)
        for key in selection.rows:
            row = available.pop(key, None)
            if row is None:
                raise validation_error(
                    "Coverage selection has changed or contains duplicate rows. Reload coverage."
                )
            if intervals:
                values = (
                    f"{row['chr']}:{row['start']}-{row['end']}",
                    row["end"] - row["start"] + 1,
                    row["avg_cov"],
                    row["amplicon"],
                )
            else:
                exon = row.get("exon_nr", row.get("exon", row.get("nbr")))
                if isinstance(exon, list):
                    exon = ", ".join(
                        str(item.get("nbr", "") if isinstance(item, dict) else item)
                        for item in exon
                    )
                values = (
                    *key,
                    row.get("chrom") or row.get("chr"),
                    row.get("start"),
                    row.get("end"),
                    row.get("cov"),
                    exon,
                )
            writer.writerow(spreadsheet_text(value) for value in values)
        return output.getvalue()

    def blacklisted_payload(self, *, group: str, user) -> dict[str, Any]:
        """Return blacklisted coverage regions for an assay group.

        Args:
            group: Assay group to inspect.
            user: Authenticated user requesting the data.

        Returns:
            dict[str, Any]: Grouped blacklist payload.
        """
        enforce_assay_group(user, group)

        grouped_by_gene = defaultdict(dict)
        blacklisted = list(self.d4_coverage_blacklist_repository.get_regions_per_group(group) or [])
        for entry in blacklisted:
            if entry["region"] == "gene":
                grouped_by_gene[entry["gene"]]["gene"] = entry["_id"]
            elif entry["region"] == "CDS":
                grouped_by_gene[entry["gene"]]["CDS"] = entry
            elif entry["region"] == "probe":
                grouped_by_gene[entry["gene"]]["probe"] = entry

        return {"blacklisted": grouped_by_gene, "group": group}
