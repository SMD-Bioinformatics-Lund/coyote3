# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Sample catalog and sample workflow service."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any

from coyote.application.common.assay_config import (
    get_formatted_assay_config,
    sample_configuration_key,
)
from coyote.application.common.observability import measured_operation
from coyote.application.sample.catalog_filters import SampleCatalogFiltersMixin
from coyote.application.sample.catalog_mutations import SampleCatalogMutationsMixin
from coyote.config.constants import (
    DEFAULT_ENVIRONMENT,
    analysis_type_for_file_key,
    manifest_file_preload_keys,
)
from coyote.contracts.home import SampleListResult, SampleListSection, SamplePageWindow
from coyote.domain.common.biomarkers import BIOMARKER_ANALYSES, project_biomarkers
from coyote.domain.common.errors import api_error
from coyote.domain.exceptions import AppError
from coyote.domain.identity.assay_access import grants_for


def _assay_navigation_key(assay: dict[str, Any]) -> tuple[str, str, str]:
    """Return the shared category, family and group key for assay navigation.

    Args:
        assay: Registered assay metadata, including category, family and biological group.

    Returns:
        Lowercase, trimmed keys with panel-family variants grouped under panel.
    """
    category = str(assay.get("asp_category") or "assay").strip().lower()
    raw_family = str(assay.get("asp_family") or "").strip().lower()
    family = "panel" if raw_family.startswith("panel") else (raw_family or "assay")
    group = str(assay.get("asp_group") or "unassigned").strip().lower()
    return category, family, group


class SampleCatalogService(SampleCatalogMutationsMixin, SampleCatalogFiltersMixin):
    """Own sample-list and sample-context workflows for the API."""

    @classmethod
    def from_store(
        cls,
        store: Any,
        *,
        reports_base_path: str = "",
    ) -> "SampleCatalogService":
        """Build the service from the runtime store."""
        return cls(
            sample_repository=store.sample_repository,
            gene_list_repository=store.gene_list_repository,
            assay_panel_repository=store.assay_panel_repository,
            assay_diagnosis_repository=store.assay_diagnosis_repository,
            assay_configuration_repository=store.assay_configuration_repository,
            variant_repository=store.variant_repository,
            copy_number_variant_repository=store.copy_number_variant_repository,
            fusion_repository=store.fusion_repository,
            translocation_repository=store.translocation_repository,
            biomarker_repository=store.biomarker_repository,
            d4_coverage_blacklist_repository=store.d4_coverage_blacklist_repository,
            sample_comment_repository=store.sample_comment_repository,
            reported_variant_repository=store.reported_variant_repository,
            reports_base_path=reports_base_path,
        )

    def __init__(
        self,
        *,
        sample_repository: Any,
        gene_list_repository: Any,
        assay_panel_repository: Any,
        assay_diagnosis_repository: Any,
        assay_configuration_repository: Any,
        variant_repository: Any,
        copy_number_variant_repository: Any,
        fusion_repository: Any,
        translocation_repository: Any,
        biomarker_repository: Any,
        d4_coverage_blacklist_repository: Any,
        sample_comment_repository: Any | None = None,
        reported_variant_repository: Any | None = None,
        reports_base_path: str = "",
    ) -> None:
        """Create the service with explicit injected repositories."""
        self.sample_repository = sample_repository
        self.gene_list_repository = gene_list_repository
        self.assay_panel_repository = assay_panel_repository
        self.assay_diagnosis_repository = assay_diagnosis_repository
        self.assay_configuration_repository = assay_configuration_repository
        self.variant_repository = variant_repository
        self.copy_number_variant_repository = copy_number_variant_repository
        self.fusion_repository = fusion_repository
        self.translocation_repository = translocation_repository
        self.biomarker_repository = biomarker_repository
        self.d4_coverage_blacklist_repository = d4_coverage_blacklist_repository
        self.sample_comment_repository = sample_comment_repository
        self.reported_variant_repository = reported_variant_repository
        self.reports_base_path = str(reports_base_path or "")

    def _get_formatted_assay_config(
        self, sample: dict, *, use_sample_revision: bool = True, allow_missing_active: bool = False
    ) -> dict:
        """Resolve the sample release through the explicitly injected repositories."""
        if (
            not use_sample_revision
            and not self.assay_configuration_repository.intake_scope_available(
                sample["asp_id"], sample.get("diagnosis_id") or "base"
            )
        ):
            if allow_missing_active:
                return {}
            raise api_error(
                409, "The assay, group or diagnosis is unavailable for a configuration update"
            )
        return get_formatted_assay_config(
            sample,
            assay_panel_repository=self.assay_panel_repository,
            assay_configuration_repository=self.assay_configuration_repository,
            use_sample_revision=use_sample_revision,
            allow_missing_active=allow_missing_active,
        )

    @staticmethod
    def _expected_file_keys_for_sample(sample: dict[str, Any], asp: dict[str, Any]) -> list[str]:
        """Return assay-configured file keys, defaulting to category-appropriate sample keys."""
        from coyote.contracts.schemas.assay import (
            DNA_EXPECTED_FILE_OPTIONS,
            RNA_EXPECTED_FILE_OPTIONS,
        )

        raw = asp.get("expected_files")
        if isinstance(raw, list):
            keys = [str(item or "").strip() for item in raw if str(item or "").strip()]
            return keys
        omics = str(sample.get("asp_category", "")).strip().lower()
        if omics == "rna":
            return list(RNA_EXPECTED_FILE_OPTIONS)
        return list(DNA_EXPECTED_FILE_OPTIONS)

    @staticmethod
    def _required_file_keys_for_sample(asp: dict[str, Any]) -> set[str]:
        """Return the assay-configured required file keys for a sample."""
        raw = asp.get("required_files")
        if not isinstance(raw, list):
            return set()
        return {str(item or "").strip() for item in raw if str(item or "").strip()}

    @classmethod
    def _file_rows_for_sample(
        cls, sample: dict[str, Any], asp: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """Build Files & QC rows from assay-configured expected file keys."""
        data_counts = dict(sample.get("data_counts") or {})
        sample_files = sample.get("files") if isinstance(sample.get("files"), dict) else {}
        asp_category = str(sample.get("asp_category") or "dna").strip().lower()
        preload_keys = manifest_file_preload_keys(asp_category)
        required_keys = cls._required_file_keys_for_sample(asp)
        rows: list[dict[str, Any]] = []
        for key in cls._expected_file_keys_for_sample(sample, asp):
            analysis_type = (
                None if key == "biomarkers" else analysis_type_for_file_key(asp_category, key)
            )
            file_doc = sample_files.get(key)
            file_meta = file_doc if isinstance(file_doc, dict) else {}
            path = file_doc if isinstance(file_doc, str) else file_meta.get("path")
            if not path:
                path = sample.get(key)
            required = key in required_keys
            path_exists = bool(path) and os.path.exists(str(path))
            size_bytes = file_meta.get("size_bytes") if isinstance(file_meta, dict) else None
            if size_bytes is None and path_exists:
                try:
                    size_bytes = os.path.getsize(str(path))
                except OSError:
                    size_bytes = None
            # A shared measurement file has no single analysis or meaningful row count.
            # Measured analysis counts remain independent in sample.data_counts.
            data_count = None if key == "biomarkers" else data_counts.get(preload_keys.get(key, ""))
            if key in (sample.get("missing_expected_files") or []):
                availability = "optional_missing"
            elif path and path_exists:
                availability = "available"
            elif path and not path_exists:
                availability = "unreadable"
            elif required:
                availability = "required_missing"
            else:
                availability = "optional_missing"
            rows.append(
                {
                    "key": key,
                    "analysis_type": analysis_type,
                    "path": path,
                    "present": bool(path),
                    "exists": path_exists,
                    "size_bytes": size_bytes,
                    "checksum": file_meta.get("checksum") if isinstance(file_meta, dict) else None,
                    "registered_on": file_meta.get("registered_on")
                    if isinstance(file_meta, dict)
                    else None,
                    "required": required,
                    "data_count": data_count if isinstance(data_count, int | float) else None,
                    "availability": availability,
                }
            )
        return rows

    @measured_operation("query.samples")
    def samples_payload(
        self,
        *,
        user,
        status: str,
        search_str: str,
        search_mode: str,
        live_sort: str,
        reported_sort: str,
        page: int,
        per_page: int,
        live_page: int,
        per_live_page: int,
        done_page: int,
        per_done_page: int,
        profile_scope: str,
        panel_type: str | None,
        panel_tech: str | None,
        assay_group: str | None,
        section: SampleListSection = "both",
        result: SampleListResult = "full",
        assay: str | None = None,
        added_from: datetime | None = None,
        added_until: datetime | None = None,
    ) -> dict[str, Any]:
        """Return live and reported sample pages within the user's assay and profile scope.

        Args:
            user: Authenticated user requesting the catalog.
            status: Requested sample status filter.
            search_str: Free-text search string.
            search_mode: Search mode selected by the client.
            live_sort: Comma-separated live-sample sort fields and directions.
            reported_sort: Comma-separated reported-sample sort fields and directions.
            page: Current combined page number.
            per_page: Combined page size.
            live_page: Current page for live samples.
            per_live_page: Page size for live samples.
            done_page: Current page for completed samples.
            per_done_page: Page size for completed samples.
            profile_scope: Environment/profile scope to apply.
            panel_type: Optional navigation category.
            panel_tech: Optional navigation family, with panel variants grouped under panel.
            assay_group: Optional biological group from the assay registry.
            section: Select either status independently, or both for a combined response.
            result: Full records, table columns, export columns with measurements, or totals only.
            assay: Exact registered assay identifier within the actor's current grants.
            added_from: Inclusive sample-added time boundary, or None for no lower bound.
            added_until: Exclusive sample-added time boundary, or None for no upper bound.

        Returns:
            Live and reported rows, their totals, pagination and applied filter values.

        Notes:
            Navigation filters resolve registered assays independently of cached
            user navigation maps. Non-superusers remain restricted to assigned assay IDs.
        """
        if panel_type or panel_tech or assay_group:
            selected_group = tuple(
                (value or "").strip().lower() for value in (panel_type, panel_tech, assay_group)
            )
            accessible_assays = []
            for asp in self.assay_panel_repository.navigation_assays() or []:
                asp_id = str(asp.get("asp_id") or "").strip().lower()
                if not asp_id or any(
                    expected and expected != actual
                    for expected, actual in zip(
                        selected_group, _assay_navigation_key(asp), strict=True
                    )
                ):
                    continue
                if user.is_superuser or asp_id in user.asp_ids:
                    accessible_assays.append(asp_id)
        elif user.is_superuser:
            accessible_assays = None
        else:
            accessible_assays = user.asp_ids

        if assay is not None:
            assay_id = assay.strip().lower()
            accessible_assays = (
                [assay_id]
                if (assay_id and (accessible_assays is None or assay_id in accessible_assays))
                else []
            )

        normalized_scope = (profile_scope or "").strip().lower()
        use_all_profiles = normalized_scope == "all"
        query_envs = None if user.is_superuser and use_all_profiles else list(user.envs)
        if not user.is_superuser and not use_all_profiles:
            query_envs = (
                [DEFAULT_ENVIRONMENT] if DEFAULT_ENVIRONMENT in user.envs else list(user.envs)
            )
        elif user.is_superuser and not use_all_profiles:
            query_envs = [DEFAULT_ENVIRONMENT]

        grants = grants_for(user)
        live_offset = max(0, (live_page - 1) * per_live_page)
        done_offset = max(0, (done_page - 1) * per_done_page)

        filters = dict(
            user_assays=accessible_assays,
            user_envs=query_envs,
            assay_access=grants,
            search_str=search_str,
            added_from=added_from,
            added_until=added_until,
        )
        windows = {
            "live": SamplePageWindow(live_sort, live_offset, per_live_page),
            "reported": SamplePageWindow(reported_sort, done_offset, per_done_page),
        }
        if section == "both" and result in {"table", "export"}:
            pages = self.sample_repository.get_worklist_pages(**windows, **filters)
        else:
            pages = {}
            for name, window in windows.items():
                if section == "both" or section == name:
                    pages[name] = self.sample_repository.get_samples_page(
                        **filters,
                        status="done" if name == "reported" else "live",
                        report=name == "reported",
                        sort=window.sort,
                        limit=window.limit,
                        offset=window.offset,
                        result=result,
                    )
        done_page_result = pages.get("reported", {"items": [], "total": 0})
        live_page_result = pages.get("live", {"items": [], "total": 0})
        done_samples, done_total = done_page_result["items"], done_page_result["total"]
        live_samples, live_total = live_page_result["items"], live_page_result["total"]
        has_next_done = result != "count" and done_offset + len(done_samples) < done_total
        has_next_live = result != "count" and live_offset + len(live_samples) < live_total
        if live_samples or done_samples:
            self._attach_biomarker_values([*live_samples, *done_samples], values=result != "table")

        for sample in done_samples:
            sample["last_report_time_created"] = sample.get("latest_report_on") or 0

        return {
            "has_sample_assignments": grants is None or any(row["environments"] for row in grants),
            "live_samples": live_samples,
            "done_samples": done_samples,
            "live_total": live_total,
            "done_total": done_total,
            "status": status,
            "search_mode": search_mode,
            "sample_view": "all" if section == "both" else section,
            "profile_scope": "all" if use_all_profiles else DEFAULT_ENVIRONMENT,
            "page": page,
            "per_page": per_page,
            "live_page": live_page,
            "live_per_page": per_live_page,
            "done_page": done_page,
            "done_per_page": per_done_page,
            "has_next_live": has_next_live,
            "has_next_done": has_next_done,
            "panel_type": panel_type,
            "panel_tech": panel_tech,
            "assay_group": assay_group,
            "added_from": added_from,
            "added_until": added_until,
        }

    @staticmethod
    def _flatten_biomarker_values(value: Any, *, prefix: str = "") -> dict[str, Any]:
        """Flatten nested biomarker values into deterministic export columns."""
        if not isinstance(value, dict):
            return {prefix: value} if prefix else {}
        flattened: dict[str, Any] = {}
        for key in sorted(value):
            if key in {"_id", "SAMPLE_ID", "biomarker_id", "name"}:
                continue
            child_prefix = f"{prefix}.{key}" if prefix else str(key)
            child = value[key]
            if isinstance(child, dict):
                flattened.update(
                    SampleCatalogService._flatten_biomarker_values(child, prefix=child_prefix)
                )
            else:
                flattened[child_prefix] = child
        return flattened

    def _attach_biomarker_values(
        self, samples: list[dict[str, Any]], *, values: bool = True
    ) -> None:
        """Attach flat biomarker values to sample rows through one bulk repository call."""
        bulk_getter = getattr(self.biomarker_repository, "get_samples_biomarkers", None)
        if not callable(bulk_getter):
            return
        enabled_by_context: dict[tuple, set[str]] = {}
        export_rows: list[tuple[str, dict[str, Any], set[str]]] = []
        for sample in samples:
            counts = dict(sample.get("data_counts") or {})
            sample["data_counts"] = counts
            counts.pop("biomarkers", None)
            if not values and not any(
                analysis.lower() in counts for analysis in BIOMARKER_ANALYSES
            ):
                continue
            context_key = sample_configuration_key(sample)
            if context_key not in enabled_by_context:
                try:
                    config = self._get_formatted_assay_config(sample)
                except AppError as exc:
                    if exc.category != "setup":
                        raise
                    config = {}
                enabled_by_context[context_key] = set(BIOMARKER_ANALYSES).intersection(
                    config.get("analysis_types") or []
                )
            enabled = enabled_by_context[context_key]
            for analysis in BIOMARKER_ANALYSES:
                if analysis not in enabled:
                    counts.pop(analysis.lower(), None)
            if values:
                sample["biomarker_values"] = {}
                if enabled and sample.get("_id") is not None:
                    export_rows.append((str(sample["_id"]), sample["biomarker_values"], enabled))

        if export_rows:
            grouped = bulk_getter([sample_id for sample_id, _, _ in export_rows])
            for sample_id, merged, enabled in export_rows:
                for document in project_biomarkers(grouped.get(sample_id, []), enabled):
                    for key, value in self._flatten_biomarker_values(document).items():
                        if key in merged:
                            document_name = str(document.get("name") or "biomarker").strip()
                            key = f"{document_name}.{key}"
                        merged[key] = value

    def navigation_counts_payload(self, *, user, profile_scope: str) -> dict[str, Any]:
        """Return current-user ready sample counts for the assay navigation tree."""
        normalized_scope = (profile_scope or "").strip().lower()
        use_all_profiles = normalized_scope == "all"
        if user.is_superuser:
            accessible_assays = None
        else:
            accessible_assays = list(user.asp_ids)

        if user.is_superuser and use_all_profiles:
            query_envs = None
        elif not user.is_superuser and not use_all_profiles:
            query_envs = (
                [DEFAULT_ENVIRONMENT] if DEFAULT_ENVIRONMENT in user.envs else list(user.envs)
            )
        elif user.is_superuser:
            query_envs = [DEFAULT_ENVIRONMENT]
        else:
            query_envs = list(user.envs)

        if accessible_assays == []:
            return {
                "counts": {},
                "profile_scope": "all" if use_all_profiles else DEFAULT_ENVIRONMENT,
            }

        by_asp = self.sample_repository.count_ready_samples_by_asp(
            user_assays=accessible_assays,
            user_envs=query_envs,
            assay_access=grants_for(user),
        )
        counts: dict[str, int] = {}
        for asp in self.assay_panel_repository.navigation_assays() or []:
            asp_id = str(asp.get("asp_id") or "").strip().lower()
            if not asp_id:
                continue
            if accessible_assays is not None and asp_id not in accessible_assays:
                continue
            key = ":".join(_assay_navigation_key(asp))
            counts[key] = counts.get(key, 0) + by_asp.get(asp_id, 0)

        return {
            "counts": counts,
            "profile_scope": "all" if use_all_profiles else DEFAULT_ENVIRONMENT,
        }
