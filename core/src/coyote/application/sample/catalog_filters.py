# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Gene-list, filter, and analysis-count policy for sample catalog workflows."""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from coyote.application.common.release_resources import select_gene_lists
from coyote.domain.common.assay_filters import get_sample_effective_genes
from coyote.domain.common.biomarkers import biomarker_counts
from coyote.domain.common.errors import api_error
from coyote.domain.common.sample_filters import normalize_sample_filters
from coyote.domain.selection import RecordField, select


class SampleCatalogFiltersMixin:
    """Provide target-aware filter and effective-gene behavior."""

    @staticmethod
    def _normalize_list_target(sample: dict, target: str | None) -> str:
        """Normalize a list/effective-gene target for the sample's omics layer."""
        omics = str(sample.get("asp_category", "")).strip().lower()
        if target is None or not isinstance(target, str):
            normalized = ""
        else:
            normalized = target.strip().lower()
        if omics == "rna":
            return normalized if normalized in {"fusion", "all"} else "fusion"
        return normalized if normalized in {"snv", "cnv", "translocation", "all"} else "snv"

    @classmethod
    def _list_mutation_target(cls, sample: dict, requested: str | None) -> str:
        """A gene selection can change only one analysis supported by the sample."""
        target = cls._normalize_list_target(sample, requested)
        if target == "all" or (
            requested is not None
            and (not isinstance(requested, str) or requested.strip().lower() not in {"", target})
        ):
            raise api_error(400, "Select one supported analysis for the gene list change")
        return target

    @staticmethod
    def _filter_key_for_target(target: str) -> str:
        """Map a target scope to the canonical stored filter-list key."""
        return {
            "snv": "snvlists",
            "cnv": "cnvlists",
            "fusion": "fusionlists",
            "translocation": "fusionlists",
        }.get(target, "snvlists")

    @staticmethod
    def _filter_section_for_target(target: str) -> str:
        """Map target scope to the sample filter section."""
        return target

    @classmethod
    def _sample_filters(cls, sample: dict[str, Any]) -> dict[str, Any]:
        """Return the complete persisted filter profile map."""
        return normalize_sample_filters(
            sample.get("filters"),
            asp_category=str(sample.get("asp_category") or "dna"),
            analysis_intents=sample.get("analysis_intents"),
            canonical=True,
        )

    @staticmethod
    def _target_intent(sample: dict[str, Any], target: str) -> str:
        """Use germline SNV selections when germline is the only sample intent."""
        return (
            "germline"
            if target == "snv" and sample.get("analysis_intents") == ["germline"]
            else "somatic"
        )

    @classmethod
    def _target_filters(cls, sample: dict[str, Any], target: str) -> dict[str, Any]:
        """Return the mutable filter section for a target."""
        filters = cls._sample_filters(sample)
        section = cls._filter_section_for_target(target)
        section_filters = (filters.get(cls._target_intent(sample, target)) or {}).get(section)
        return deepcopy(section_filters) if isinstance(section_filters, dict) else {}

    @classmethod
    def _replace_target_filters(
        cls, sample: dict[str, Any], target: str, target_filters: dict[str, Any]
    ) -> dict[str, Any]:
        """Return full sample filters with one target section replaced."""
        filters = cls._sample_filters(sample)
        intent = cls._target_intent(sample, target)
        if intent not in (sample.get("analysis_intents") or ["somatic"]):
            raise api_error(422, "This analysis is unavailable for the sample's analysis intents")
        filters.setdefault(intent, {})[cls._filter_section_for_target(target)] = deepcopy(
            target_filters
        )
        return filters

    @staticmethod
    def _normalized_gl_list_types(gl: dict[str, Any]) -> set[str]:
        """Return a normalized set of supported list types for an ISGL document."""
        raw = gl.get("list_type") or []
        if isinstance(raw, str):
            values = {raw.strip().lower()}
        else:
            values = {str(value).strip().lower() for value in raw if str(value).strip()}
        normalized: set[str] = set()
        if {"snv", "adhoc_snv"} & values:
            normalized.add("snv")
        if {"cnv", "adhoc_cnv"} & values:
            normalized.add("cnv")
        if {"fusion", "adhoc_fusion"} & values:
            normalized.add("fusion")
        if {"expression", "adhoc_expression"} & values:
            normalized.add("expression")
        if {"pgx", "adhoc_pgx"} & values:
            normalized.add("pgx")
        return normalized

    @classmethod
    def _is_matching_target(cls, gl: dict[str, Any], target: str) -> bool:
        """Check whether a genelist document matches the requested scope."""
        supported_targets = cls._normalized_gl_list_types(gl)
        normalized_target = "fusion" if target == "translocation" else target
        return normalized_target == "all" or normalized_target in supported_targets

    def _validated_genelist_ids(
        self, values: Any, *, target: str, released_lists: dict
    ) -> list[str]:
        """Validate selected ISGL IDs against one analysis-specific list contract."""
        if not isinstance(values, list):
            raise api_error(400, f"{target.upper()} gene-list selection must be a list")
        normalized_ids = list(
            dict.fromkeys(str(value).strip() for value in values if str(value).strip())
        )
        missing_ids = [list_id for list_id in normalized_ids if list_id not in released_lists]
        if missing_ids:
            raise api_error(400, f"Unknown or inactive gene list(s): {', '.join(missing_ids)}")
        incompatible_ids = [
            list_id
            for list_id in normalized_ids
            if not self._is_matching_target(released_lists[list_id], target)
        ]
        if incompatible_ids:
            raise api_error(
                400,
                f"Gene list(s) do not support {target.upper()} analysis: "
                + ", ".join(incompatible_ids),
            )
        return normalized_ids

    def _validate_filter_genelists(
        self, filters: dict[str, Any], *, released_lists: dict
    ) -> dict[str, Any]:
        """Validate every persisted analysis-specific ISGL selection."""
        validated = deepcopy(filters)
        for intent, target, key in (
            ("somatic", "snv", "snvlists"),
            ("germline", "snv", "snvlists"),
            ("somatic", "cnv", "cnvlists"),
            ("somatic", "fusion", "fusionlists"),
            ("somatic", "translocation", "fusionlists"),
        ):
            section = (validated.get(intent) or {}).get(target) or {}
            if key in section:
                section[key] = self._validated_genelist_ids(
                    section[key], target=target, released_lists=released_lists
                )
        return validated

    @staticmethod
    def _isgl_list_type_for_target(target: str) -> str | None:
        """Map UI target names to ISGL list_type values."""
        return {
            "snv": "snv",
            "cnv": "cnv",
            "fusion": "fusion",
            "translocation": "fusion",
        }.get(target)

    @classmethod
    def _genelist_option(cls, gl: dict[str, Any]) -> dict[str, Any]:
        """Return a compact, stable UI option for an ISGL document."""
        isgl_id = str(gl.get("isgl_id") or "")
        label = str(gl.get("name") or gl.get("displayname") or isgl_id)
        raw_list_type = gl.get("list_type") or []
        if isinstance(raw_list_type, str):
            list_type = [raw_list_type]
        else:
            list_type = list(raw_list_type)
        return {
            "id": isgl_id,
            "isgl_id": isgl_id,
            "name": label,
            "display_name": str(gl.get("displayname") or label),
            "version": gl.get("version"),
            "adhoc": gl.get("adhoc", False),
            "gene_count": int(gl.get("gene_count") or len(gl.get("genes") or []) or 0),
            "list_types": sorted(cls._normalized_gl_list_types(gl)),
            "list_type": list_type,
            "asp_ids": list(gl.get("asp_ids") or []),
            "asp_groups": list(gl.get("asp_groups") or []),
            "diagnosis_id": gl.get("diagnosis_id"),
            "diagnosis": gl.get("diagnosis"),
        }

    def _genelist_options_for_target(
        self, *, lists: dict[str, Any], target: str
    ) -> list[dict[str, Any]]:
        """Return eligible ISGL options from the sample's verified release."""
        return [
            self._genelist_option(gl)
            for gl in lists.values()
            if self._is_matching_target(gl, target)
        ]

    def _selected_gene_panel_summary(
        self, *, sample: dict[str, Any], asp: dict[str, Any], released_lists: dict[str, Any]
    ) -> dict[str, Any]:
        """Return selected ISGL/ad-hoc list summaries for the sample header card."""
        omics = str(sample.get("asp_category") or "dna").strip().lower()
        targets = ["fusion"] if omics == "rna" else ["snv", "cnv", "translocation"]
        summary: dict[str, Any] = {}
        for target in targets:
            target_filters = self._target_filters(sample, target)
            selected_ids = list(target_filters.get(self._filter_key_for_target(target), []) or [])
            selected_docs = select_gene_lists(released_lists, selected_ids)
            covered_map, effective_genes = get_sample_effective_genes(
                sample,
                asp,
                selected_docs,
                target=target,
                intent=self._target_intent(sample, target),
            )
            lists: list[dict[str, Any]] = []
            for list_id, raw in covered_map.items():
                genes = list(raw.get("genes") or [])
                covered = list(raw.get("covered") or [])
                uncovered = list(raw.get("uncovered") or [])
                lists.append(
                    {
                        "id": str(list_id),
                        "name": str(raw.get("name") or raw.get("displayname") or list_id),
                        "adhoc": bool(raw.get("adhoc")),
                        "is_active": bool(raw.get("is_active", True)),
                        "gene_count": len(genes),
                        "covered_count": len(covered),
                        "uncovered_count": len(uncovered),
                        "genes": genes,
                        "covered": covered,
                        "uncovered": uncovered,
                    }
                )
            summary[target] = {
                "selected_ids": selected_ids,
                "lists": lists,
                "list_count": len(lists),
                "effective_gene_count": len(effective_genes),
                "effective_genes": effective_genes,
            }
        return summary

    @staticmethod
    def _count_items(rows: Any) -> int:
        """Return a safe count for handler results that may be list-like or cursors."""
        if rows is None:
            return 0
        if isinstance(rows, list):
            return len(rows)
        try:
            return len(list(rows))
        except Exception:
            return 0

    @staticmethod
    def _collect_doc_gene_names(doc: dict[str, Any]) -> set[str]:
        """Collect gene symbols without interpreting structured gene metadata as names.

        Args:
            doc: Finding containing scalar genes, gene-entry lists or annotations.

        Returns:
            Nonblank uppercase gene symbols using the existing string separators.
        """
        genes: set[str] = set()

        def _add(value: Any) -> None:
            """Add nonblank uppercase text to the enclosing gene-name set.

            Args:
                value: Gene-like value to stringify; falsey values contribute nothing.
            """
            text = str(value or "").strip().upper()
            if text:
                genes.add(text)

        for key in ("gene", "gene1", "gene2"):
            _add(doc.get(key))

        gene_blob = doc.get("genes")
        if isinstance(gene_blob, str):
            for piece in re.split(r"[^A-Za-z0-9_]+", gene_blob):
                _add(piece)
        elif isinstance(gene_blob, list):
            for gene_doc in gene_blob:
                if isinstance(gene_doc, dict):
                    _add(gene_doc.get("gene"))
                elif isinstance(gene_doc, str):
                    _add(gene_doc)

        info = doc.get("INFO")
        if isinstance(info, list):
            info_entries = info
        elif isinstance(info, dict):
            info_entries = [info]
        else:
            info_entries = []

        for entry in info_entries:
            if not isinstance(entry, dict):
                continue
            annotations = []
            mane_annotation = entry.get("MANE_ANN")
            if isinstance(mane_annotation, dict):
                annotations.append(mane_annotation)
            annotations.extend(ann for ann in (entry.get("ANN") or []) if isinstance(ann, dict))
            for ann in annotations:
                if not isinstance(ann, dict):
                    continue
                gene_name = ann.get("Gene_Name")
                if isinstance(gene_name, str):
                    for piece in gene_name.split("&"):
                        _add(piece)
        return genes

    @classmethod
    def _count_matching_docs(cls, rows: Any, genes: set[str]) -> int:
        """Count docs whose resolved gene names intersect the provided gene set."""
        genes = {str(gene).strip().upper() for gene in genes if str(gene).strip()}
        if not genes:
            return 0
        total = 0
        for row in rows or []:
            if isinstance(row, dict) and cls._collect_doc_gene_names(row) & genes:
                total += 1
        return total

    def _effective_genes_for_target(
        self, *, sample: dict, asp: dict[str, Any], target: str, released_lists: dict[str, Any]
    ) -> tuple[list[str], list[str], str]:
        """Resolve effective genes for a target scope plus panel metadata."""
        filters = self._sample_filters(sample)
        target_filters = self._target_filters(sample, target)
        assay = sample.get("asp_id")
        if not assay:
            raise api_error(400, "Sample is missing the 'asp_id' field")
        asp_group = str(asp.get("asp_group") or "")
        asp_covered_genes = list(asp.get("covered_genes") or [])
        resolved_asp = {**asp, "covered_genes": asp_covered_genes}
        selected_list_ids = target_filters.get(self._filter_key_for_target(target), [])
        selected_lists = select_gene_lists(released_lists, selected_list_ids)
        _covered_map, effective_genes = get_sample_effective_genes(
            {**sample, "filters": filters},
            resolved_asp,
            selected_lists,
            target=target,
            intent=self._target_intent(sample, target),
        )
        return effective_genes, asp_covered_genes, asp_group

    def _analysis_counts(
        self,
        *,
        sample: dict,
        asp: dict[str, Any],
        released_lists: dict[str, Any],
        variant_stats_raw: dict[str, Any],
    ) -> tuple[dict[str, int], dict[str, int], dict[str, Any]]:
        """Return raw/filtered analysis-type counts plus SNV stats."""
        sample_id = str(sample.get("_id"))
        snv_genes, _asp_covered_genes, _asp_group = self._effective_genes_for_target(
            sample=sample, asp=asp, released_lists=released_lists, target="snv"
        )
        cnv_genes, _cnv_covered_genes, _ = self._effective_genes_for_target(
            sample=sample, asp=asp, released_lists=released_lists, target="cnv"
        )
        fusion_genes, _fusion_covered_genes, _ = self._effective_genes_for_target(
            sample=sample, asp=asp, released_lists=released_lists, target="fusion"
        )
        translocation_genes, _translocation_covered_genes, _ = self._effective_genes_for_target(
            sample=sample, asp=asp, released_lists=released_lists, target="translocation"
        )

        variant_stats_filtered = deepcopy(variant_stats_raw or {})
        if not snv_genes:
            variant_stats_filtered = {**variant_stats_filtered, "variants": 0}
        else:
            variant_stats_filtered = self.variant_repository.get_variant_stats(
                sample_id, genes=snv_genes
            )

        cnv_rows = list(
            self.copy_number_variant_repository.get_sample_cnvs(
                select({RecordField.SAMPLE: sample_id})
            )
            or []
        )
        transloc_rows = list(
            self.translocation_repository.get_sample_translocations(sample_id) or []
        )
        fusion_rows = list(
            self.fusion_repository.get_sample_fusions(select({RecordField.SAMPLE: sample_id})) or []
        )
        if fusion_rows:
            fusion_rows = self.fusion_repository.hydrate_finding_comments_many(fusion_rows)
        biomarker_rows = list(self.biomarker_repository.get_sample_biomarkers(sample_id) or [])

        raw_counts = {
            "snv": int(variant_stats_raw.get("variants") or 0),
            "cnv": self._count_items(cnv_rows),
            "transloc": self._count_items(transloc_rows),
            "fusion": self._count_items(fusion_rows),
            **biomarker_counts(biomarker_rows),
        }
        filtered_counts = {
            "snv": int(variant_stats_filtered.get("variants") or 0),
            "cnv": self._count_matching_docs(cnv_rows, set(cnv_genes)),
            "transloc": self._count_matching_docs(transloc_rows, set(translocation_genes)),
            "fusion": self._count_matching_docs(fusion_rows, set(fusion_genes)),
            **biomarker_counts(biomarker_rows),
        }
        return raw_counts, filtered_counts, variant_stats_filtered
