# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Mutable sample catalog workflows and report-context composition."""

from __future__ import annotations

import re
from typing import Any

from coyote.application.common.release_resources import (
    assay_resource,
    gene_list_changes,
    gene_list_resources,
)
from coyote.config.clinical_vocabulary import CLINICAL_VOCABULARY
from coyote.config.loaders.filter_flags import filter_flag_options
from coyote.domain.common.biomarkers import BIOMARKER_ANALYSES, biomarker_counts, project_biomarkers
from coyote.domain.common.errors import api_error
from coyote.domain.common.sample_filters import (
    merge_filter_defaults,
    normalize_sample_filters,
    sample_filters_from_aspc_filters,
    snv_filter_intents,
    snv_filter_mode,
)
from coyote.domain.exceptions import AppError


class SampleCatalogMutationsMixin:
    """Provide sample filter mutations, comments, and report context."""

    @staticmethod
    def _with_filter_defaults(sample: dict, configuration: dict) -> dict:
        """Use the sample's enabled intents and its configuration for missing filter values."""
        intents = (
            sample.get("analysis_intents") or configuration.get("analysis_intents") or ["somatic"]
        )
        return {
            **sample,
            "analysis_intents": intents,
            "filters": merge_filter_defaults(
                sample.get("filters"),
                configuration.get("filters"),
                asp_category=str(sample.get("asp_category") or "dna"),
                analysis_intents=intents,
            ),
        }

    def genelist_items_payload(self, *, sample: dict, target: str | None = None) -> dict[str, Any]:
        """Return selectable genelist items for a sample.

        Args:
            sample: Sample payload used to resolve active genelists.

        Returns:
            dict[str, Any]: Genelist item payload for the UI.
        """
        target = self._normalize_list_target(sample, target)
        lists = gene_list_resources(self._get_formatted_assay_config(sample))
        if target == "all":
            items = []
            for scoped_target in ("snv", "cnv", "translocation", "fusion"):
                items.extend(self._genelist_options_for_target(lists=lists, target=scoped_target))
            items = list({item["id"]: item for item in items}.values())
        else:
            items = self._genelist_options_for_target(lists=lists, target=target)
        return {"items": items}

    def effective_genes_payload(self, *, sample: dict, target: str | None = None) -> dict[str, Any]:
        """Return the effective gene set for a sample.

        Args:
            sample: Sample payload used to resolve active filters.

        Returns:
            dict[str, Any]: Effective genes and panel coverage counts.
        """
        target = self._normalize_list_target(sample, target)
        assay = sample.get("asp_id")
        if not assay:
            raise api_error(400, "Sample is missing the 'asp_id' field")
        configuration = self._get_formatted_assay_config(sample)
        items, asp_covered_genes, _asp_group = self._effective_genes_for_target(
            sample=self._with_filter_defaults(sample, configuration),
            asp=assay_resource(configuration),
            target=target,
            released_lists=gene_list_resources(configuration),
        )
        return {
            "items": items,
            "asp_covered_genes_count": len(asp_covered_genes),
            "target": target,
        }

    def edit_context_payload(self, *, sample: dict, include_counts: bool = True) -> dict[str, Any]:
        """Return the stored overview when configuration-dependent review is unavailable."""
        try:
            context = self._configured_edit_context(sample, include_counts=include_counts)
        except AppError as exc:
            if exc.category != "setup":
                raise
            context = {
                "sample": sample,
                "asp": {},
                "overview_warning": exc.message,
                "sample_expected_files": self._file_rows_for_sample(
                    sample, {"expected_files": list(sample.get("files") or {})}
                ),
            }
        diagnosis_id = sample.get("diagnosis_id")
        context["diagnosis_display_name"] = (
            self.assay_diagnosis_repository.get_display_name(diagnosis_id) if diagnosis_id else None
        )
        return context

    def _configured_edit_context(self, sample: dict, *, include_counts: bool) -> dict[str, Any]:
        assay = sample.get("asp_id")
        if not assay:
            raise api_error(400, "Sample is missing the 'asp_id' field")
        assay_config = self._get_formatted_assay_config(sample)
        asp = assay_resource(assay_config)
        lists = gene_list_resources(assay_config)
        sample = self._with_filter_defaults(sample, assay_config)

        panels = self._selected_gene_panel_summary(sample=sample, asp=asp, released_lists=lists)
        analysis_sections = list(assay_config.get("analysis_types") or [])
        biomarker_rows = (
            list(self.biomarker_repository.get_sample_biomarkers(str(sample.get("_id"))) or [])
            if any(analysis in BIOMARKER_ANALYSES for analysis in analysis_sections)
            else []
        )
        statistics = {}
        if include_counts:
            variant_stats_raw = self.variant_repository.get_variant_stats(str(sample.get("_id")))
            raw, filtered, variant_stats_filtered = self._analysis_counts(
                sample=sample,
                asp=asp,
                variant_stats_raw=variant_stats_raw,
                released_lists=lists,
            )
            marker_counts = {
                k: v
                for k, v in biomarker_counts(biomarker_rows).items()
                if k.upper() in analysis_sections
            }
            statistics = {
                "analysis_counts_raw": {**raw, **marker_counts},
                "analysis_counts_filtered": {**filtered, **marker_counts},
                "variant_stats_raw": variant_stats_raw,
                "variant_stats_filtered": variant_stats_filtered,
            }
        biomarker_rows = project_biomarkers(biomarker_rows, analysis_sections)
        sample_comments = []
        if self.sample_comment_repository is not None:
            sample_comments = list(
                self.sample_comment_repository.list_sample_comments(str(sample.get("_id"))) or []
            )

        latest_assay_config = (
            self._get_formatted_assay_config(
                sample, use_sample_revision=False, allow_missing_active=True
            )
            if sample.get("current_aspc_id") is not None
            else assay_config
        )
        current_revision = str(sample.get("current_aspc_id") or "")
        latest_revision = str(latest_assay_config.get("_id") or "")
        return {
            "sample": sample,
            "comments": sample_comments,
            "asp": asp,
            "sample_expected_files": self._file_rows_for_sample(sample, asp),
            "snv_flag_options": filter_flag_options("snv"),
            "snv_genelist_options": self._genelist_options_for_target(lists=lists, target="snv"),
            "cnvlist_options": self._genelist_options_for_target(lists=lists, target="cnv"),
            "fusionlist_options": self._genelist_options_for_target(lists=lists, target="fusion"),
            "fusion_caller_options": list(CLINICAL_VOCABULARY.fusion_callers),
            "fusion_annotation_metadata": CLINICAL_VOCABULARY.fusion_annotation_metadata(),
            "selected_gene_panels": panels,
            "analysis_sections": analysis_sections,
            "snv_filter_intents": (
                snv_filter_intents(sample, assay_config)
                if sample.get("asp_category") == "dna"
                else []
            ),
            "snv_filter_mode": (
                snv_filter_mode(assay_config) if sample.get("asp_category") == "dna" else None
            ),
            **statistics,
            "biomarkers": biomarker_rows,
            "aspc_update": {
                "available": bool(latest_revision and latest_revision != current_revision),
                "current_aspc_id": assay_config.get("aspc_id") if current_revision else None,
                "current_version": assay_config.get("version") if current_revision else None,
                "latest_aspc_id": latest_assay_config.get("aspc_id"),
                "latest_version": latest_assay_config.get("version"),
            },
        }

    def apply_genelists(
        self, *, sample: dict, payload: dict[str, Any], sample_id: str, target: str | None = None
    ) -> dict[str, Any]:
        """Persist selected genelists for a sample.

        Args:
            sample: Sample payload being updated.
            payload: Request payload containing selected genelist IDs.
            sample_id: Sample identifier reported in the response.

        Returns:
            dict[str, Any]: Mutation response payload.
        """
        requested_target = (
            target if isinstance(target, str) and target.strip() else payload.get("list_type")
        )
        target = self._list_mutation_target(sample, requested_target)
        genelist_ids = payload.get("isgl_ids", [])
        if not isinstance(genelist_ids, list):
            raise api_error(400, "Invalid isgl_ids payload")
        configuration = self._get_formatted_assay_config(sample)
        normalized_ids = self._validated_genelist_ids(
            genelist_ids, target=target, released_lists=gene_list_resources(configuration)
        )
        sample = self._with_filter_defaults(sample, configuration)
        target_filters = self._target_filters(sample, target)
        target_filters[self._filter_key_for_target(target)] = normalized_ids
        filters = self._replace_target_filters(sample, target, target_filters)
        self.sample_repository.update_sample_filters(
            sample.get("_id"), filters, expected_version=sample["version"]
        )
        return {
            "status": "ok",
            "sample_id": sample_id,
            "action": "apply_genelists",
            "genelist_ids": normalized_ids,
            "list_type": target,
        }

    def save_adhoc_genes(
        self, *, sample: dict, payload: dict[str, Any], sample_id: str, target: str | None = None
    ) -> dict[str, Any]:
        """Persist ad hoc genes for a sample.

        Args:
            sample: Sample payload being updated.
            payload: Request payload containing genes and label.
            sample_id: Sample identifier reported in the response.

        Returns:
            dict[str, Any]: Mutation response payload.
        """
        genes_raw = payload.get("genes", "")
        if not isinstance(genes_raw, str):
            raise api_error(422, "Ad hoc genes must be supplied as text")
        genes = sorted({gene for gene in re.split(r"[,\s]+", genes_raw) if gene})
        label = payload.get("label") or "adhoc"
        requested_target = (
            target if isinstance(target, str) and target.strip() else payload.get("list_type")
        )
        target = self._list_mutation_target(sample, requested_target)
        sample = self._with_filter_defaults(sample, self._get_formatted_assay_config(sample))
        target_filters = self._target_filters(sample, target)
        target_filters["adhoc_genes"] = {
            "label": label,
            "genes": genes,
        }
        filters = self._replace_target_filters(sample, target, target_filters)
        self.sample_repository.update_sample_filters(
            sample.get("_id"), filters, expected_version=sample["version"]
        )
        return {
            "status": "ok",
            "sample_id": sample_id,
            "action": "save_adhoc_genes",
            "label": label,
            "gene_count": len(genes),
            "list_type": target,
        }

    def clear_adhoc_genes(
        self, *, sample: dict, sample_id: str, target: str | None = None
    ) -> dict[str, Any]:
        """Remove ad hoc genes from a sample filter set.

        Args:
            sample: Sample payload being updated.
            sample_id: Sample identifier reported in the response.

        Returns:
            dict[str, Any]: Mutation response payload.
        """
        requested_target = target if isinstance(target, str) and target.strip() else None
        target = self._list_mutation_target(sample, requested_target)
        sample = self._with_filter_defaults(sample, self._get_formatted_assay_config(sample))
        target_filters = self._target_filters(sample, target)
        if not target_filters.get("adhoc_genes"):
            return {"status": "ok", "sample_id": sample_id, "action": "clear_adhoc_genes"}
        target_filters["adhoc_genes"] = {}
        filters = self._replace_target_filters(sample, target, target_filters)
        self.sample_repository.update_sample_filters(
            sample.get("_id"), filters, expected_version=sample["version"]
        )
        return {
            "status": "ok",
            "sample_id": sample_id,
            "action": "clear_adhoc_genes",
            "list_type": target,
        }

    def report_context_payload(
        self, *, sample: dict, report_id: str, sample_id: str
    ) -> dict[str, Any]:
        """Return report-download context for a sample report.

        Args:
            sample: Sample payload linked to the report.
            report_id: Report identifier to load.
            sample_id: Sample identifier used for lookup.

        Returns:
            dict[str, Any]: Report metadata and resolved file path.
        """
        report = self.sample_repository.get_report(sample_id, report_id)
        if not report:
            raise api_error(404, "Report not found")
        if any(artifact.get("status") == "pending" for artifact in report.get("artifacts", [])):
            raise api_error(503, "Report is saved; its files are being finalized. Retry shortly.")
        report_name = report.get("report_name")
        filepath = report.get("filepath")
        pdf_report_name = report.get("pdf_report_name")
        pdf_filepath = report.get("pdf_filepath")

        if not filepath and report_name:
            assay_config = self._get_formatted_assay_config(sample)
            report_sub_dir = assay_config.get("reporting", {}).get("report_path", "")
            filepath = f"{self.reports_base_path}/{report_sub_dir}/{report_name}"

        findings: list[dict[str, Any]] = []
        if self.reported_variant_repository is not None:
            findings = self.reported_variant_repository.list_for_report(
                sample_id=str(sample["_id"]), report_id=str(report["_id"])
            )
        analysis_counts: dict[str, int] = {}
        for finding in findings:
            analysis_type = str(finding.get("analysis_type") or "OTHER").upper()
            analysis_counts[analysis_type] = analysis_counts.get(analysis_type, 0) + 1

        return {
            "sample_id": sample_id,
            "report_id": report_id,
            "report_name": report_name,
            "filepath": filepath,
            "pdf_report_name": pdf_report_name,
            "pdf_filepath": pdf_filepath,
            "asp_id": report.get("asp_id"),
            "diagnosis_id": report.get("diagnosis_id"),
            "environment": report.get("environment"),
            "author": report.get("author"),
            "time_created": report.get("time_created"),
            "finding_count": len(findings),
            "analysis_counts": analysis_counts,
            "findings": findings,
        }

    def add_sample_comment(self, *, sample_id: str, doc: dict[str, Any]) -> None:
        """Persist a sample comment."""
        self.sample_repository.add_sample_comment(sample_id, doc)

    def set_sample_comment_hidden(self, *, sample_id: str, comment_id: str, hidden: bool) -> None:
        """Hide or unhide a sample comment."""
        sample = self.sample_repository.get_sample(sample_id)
        sample_oid = str(sample.get("_id") or sample_id)
        if hidden:
            self.sample_repository.hide_sample_comment(sample_oid, comment_id)
            return
        self.sample_repository.unhide_sample_comment(sample_oid, comment_id)

    def replace_sample_filters(self, *, sample: dict, filters: dict[str, Any]) -> None:
        """Replace the stored filters for a sample."""
        assay_config = self._get_formatted_assay_config(sample)
        try:
            normalized = self._with_filter_defaults({**sample, "filters": filters}, assay_config)[
                "filters"
            ]
        except ValueError as exc:
            raise api_error(422, "Invalid sample filters", str(exc), category="validation") from exc
        normalized = self._validate_filter_genelists(
            normalized, released_lists=gene_list_resources(assay_config)
        )
        self.sample_repository.update_sample_filters(
            sample.get("_id"), normalized, expected_version=sample["version"]
        )

    def preview_latest_aspc(self, *, sample: dict, retain_overrides: bool = True) -> dict[str, Any]:
        """Resolve a candidate configuration and its changes without modifying the sample."""
        assay_config = self._get_formatted_assay_config(sample, use_sample_revision=False)
        previous = self._get_formatted_assay_config(sample) if sample.get("current_aspc_id") else {}
        analysis_intents = list(assay_config.get("analysis_intents") or ["somatic"])
        filters = sample_filters_from_aspc_filters(
            assay_config.get("filters"),
            str(sample.get("asp_category") or "dna"),
            analysis_intents=analysis_intents,
        )
        old_defaults = sample_filters_from_aspc_filters(
            previous.get("filters"),
            str(sample.get("asp_category") or "dna"),
            analysis_intents=sample.get("analysis_intents"),
        )
        before = sample.get("filters")
        if before is None and previous:
            before = old_defaults
        unavailable: list[str] = []
        new_lists = gene_list_resources(assay_config)
        if retain_overrides:
            for intent, targets in (sample.get("filters") or {}).items():
                for target, values in (targets or {}).items():
                    overrides = {
                        key: value
                        for key, value in (values or {}).items()
                        if value != ((old_defaults.get(intent) or {}).get(target) or {}).get(key)
                    }
                    for key, value in overrides.items():
                        path = f"{intent}.{target}.{key}"
                        if target not in (filters.get(intent) or {}):
                            unavailable.append(path)
                            continue
                        if key in {"snvlists", "fusionlists", "cnvlists"}:
                            valid = [
                                v
                                for v in value or []
                                if v in new_lists and self._is_matching_target(new_lists[v], target)
                            ]
                            unavailable.extend(
                                f"{path}: {v}" for v in value or [] if v not in valid
                            )
                            if value and not valid:
                                continue
                            value = valid
                        filters[intent][target][key] = value
        filters = normalize_sample_filters(
            filters,
            asp_category=str(sample.get("asp_category") or "dna"),
            analysis_intents=analysis_intents,
            canonical=True,
        )
        filters = self._validate_filter_genelists(filters, released_lists=new_lists)

        def selected_lists(tree: dict) -> set[str]:
            return {
                identifier
                for sections in tree.values()
                for section in (sections or {}).values()
                for field in ("snvlists", "cnvlists", "fusionlists")
                for identifier in (section or {}).get(field) or []
            }

        old_selections = selected_lists(before or {})
        recorded_lists = (
            gene_list_resources(previous)
            if sample.get("current_aspc_id") and previous.get("gene_list_release") is not None
            else {}
        )
        new_selections = selected_lists(filters)
        return {
            "previous_configuration": (
                {"aspc_id": previous["aspc_id"], "version": previous.get("version")}
                if sample.get("current_aspc_id")
                else None
            ),
            "incompatible_overrides": unavailable,
            "gene_list_changes": gene_list_changes(
                recorded_lists,
                new_lists,
                old_selections | new_selections,
            ),
            "expected_version": sample["version"],
            "configuration_id": str(assay_config["_id"]),
            "configuration": assay_config,
            "filters_before": before,
            "filters_after": filters,
            "retain_overrides": retain_overrides,
            "changed_components": [
                name
                for name in (
                    "assay_resource_release",
                    "gene_list_release",
                )
                if previous
                and (previous.get(name) or {}).get("content_hash")
                != (assay_config.get(name) or {}).get("content_hash")
            ],
        }

    def apply_latest_aspc(
        self,
        *,
        sample: dict,
        expected_version: int,
        configuration_id: str,
        reason: str,
        retain_overrides: bool = True,
        accept_incompatible_overrides: bool = False,
    ) -> dict[str, Any]:
        """Apply a reviewed candidate only while the sample and candidate remain unchanged."""
        if sample["version"] != expected_version or not reason.strip():
            raise api_error(409, "Reload the configuration preview and provide a reason")
        preview = self.preview_latest_aspc(sample=sample, retain_overrides=retain_overrides)
        if preview["incompatible_overrides"] and not accept_incompatible_overrides:
            raise api_error(
                422, "Review the incompatible sample overrides before applying the update"
            )
        if str(sample.get("current_aspc_id") or "") == configuration_id:
            raise api_error(409, "This sample already uses the reviewed revision")
        if preview["configuration_id"] != configuration_id:
            raise api_error(409, "The active configuration changed. Review the new preview.")
        assay_config = preview["configuration"]
        analysis_intents = assay_config["analysis_intents"]
        filters = preview["filters_after"]
        self.sample_repository.update_sample_filters(
            sample.get("_id"),
            filters,
            aspc={
                "_id": assay_config.get("_id"),
                "aspc_id": assay_config.get("aspc_id"),
                "display_name": assay_config.get("display_name"),
                "aspc_resolution": assay_config.get("aspc_resolution"),
                "version": assay_config.get("version"),
            },
            analysis_intents=analysis_intents,
            expected_version=sample["version"],
            settings_reason=reason.strip(),
            apply_latest=True,
        )
        return {
            "aspc_id": assay_config.get("aspc_id"),
            "version": assay_config.get("version"),
        }

    def reset_sample_filters(self, *, sample: dict, assay_config: dict) -> None:
        """Reset a sample's filters from assay defaults."""
        default_filters = sample_filters_from_aspc_filters(
            assay_config.get("filters"),
            str(sample.get("asp_category") or "dna"),
            analysis_intents=sample.get("analysis_intents"),
        )
        default_filters = self._validate_filter_genelists(
            default_filters, released_lists=gene_list_resources(assay_config)
        )
        self.sample_repository.reset_sample_settings(
            sample.get("_id"),
            default_filters,
            analysis_intents=list(
                sample.get("analysis_intents")
                or assay_config.get("analysis_intents")
                or ["somatic"]
            ),
            expected_version=sample["version"],
        )

    def add_coverage_blacklist(
        self, *, gene: str, coord: str | None, region: str, smp_grp: str
    ) -> None:
        """Create a coverage blacklist entry."""
        if coord:
            sanitized_coord = str(coord).replace(":", "_").replace("-", "_")
            self.d4_coverage_blacklist_repository.blacklist_coord(
                gene, sanitized_coord, region, smp_grp
            )
            return
        self.d4_coverage_blacklist_repository.blacklist_gene(gene, smp_grp)

    def remove_coverage_blacklist(self, *, obj_id: str) -> None:
        """Delete a coverage blacklist entry."""
        self.d4_coverage_blacklist_repository.remove_blacklist(obj_id)

    def get_coverage_blacklist_entry(self, *, obj_id: str) -> dict | None:
        """Return a coverage blacklist entry."""
        return self.d4_coverage_blacklist_repository.get_blacklist_entry(obj_id)


__all__ = ["SampleCatalogMutationsMixin"]
