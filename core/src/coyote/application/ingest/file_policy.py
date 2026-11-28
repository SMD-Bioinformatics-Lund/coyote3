# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""ASP/ASPC-owned file policy validation for sample ingestion."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from coyote.application.ingest.parsers import infer_asp_category, runtime_file_path
from coyote.config.constants import (
    SAMPLE_FILE_KEYS,
    expected_file_keys,
    normalize_clinical_identifier,
)
from coyote.contracts.manifests import ALL_MANIFEST_FILE_KEYS
from coyote.domain.common.biomarkers import BIOMARKER_ANALYSES

DocumentReader = Callable[[str, dict[str, Any]], dict[str, Any] | None]


def active_assay_panel(collection: DocumentReader, assay_name: str | None) -> dict[str, Any]:
    """Read the current intake panel and require its group to be available."""
    if not assay_name:
        raise ValueError("assay is required for sample ingest")
    asp_id = normalize_clinical_identifier(assay_name, label="asp_id")
    panel = collection("assay_specific_panels", {"asp_id": asp_id, "is_active": True})
    if not isinstance(panel, dict):
        raise ValueError(f"No active ASP is configured for assay '{asp_id}'")
    group = collection(
        "assay_groups",
        {
            "group_id": panel.get("asp_group"),
            "is_active": True,
        },
    )
    if not isinstance(group, dict):
        raise ValueError("Assay group is inactive or unregistered; sample ingest is unavailable")
    return panel


def assay_file_policy(
    collection: DocumentReader,
    *,
    assay_name: str | None,
    asp_category: str | None,
) -> tuple[set[str], set[str]]:
    """Return ASP-controlled expected and required file keys for an assay."""
    panel = active_assay_panel(collection, assay_name)
    normalized_omics = str(asp_category or "").strip().lower()
    default_category = "rna" if normalized_omics == "rna" else "dna"
    asp_category = str(panel.get("asp_category") or default_category).strip().lower()
    allowed = set(SAMPLE_FILE_KEYS.get(asp_category, expected_file_keys(default_category)))
    expected = (
        _configured_keys(panel["expected_files"])
        if "expected_files" in panel
        else set(expected_file_keys(asp_category))
    )
    required = _configured_keys(panel.get("required_files"))
    invalid_required = required - expected
    if invalid_required:
        raise ValueError(
            f"ASP '{assay_name}' has required_files outside expected_files: {sorted(invalid_required)}"
        )
    return expected & allowed, required & allowed


def validate_payload_file_keys(
    collection: DocumentReader, payload: dict[str, Any]
) -> dict[str, Any]:
    """Reject declared file resources outside the active ASP contract."""
    validated = dict(payload)
    asp_category = (
        str(validated.get("asp_category") or infer_asp_category(validated) or "").strip().lower()
    )
    files = validated.get("files") if isinstance(validated.get("files"), dict) else {}
    runtime = (
        validated.get("_runtime_files") if isinstance(validated.get("_runtime_files"), dict) else {}
    )
    retired = sorted(
        analysis.lower()
        for analysis in BIOMARKER_ANALYSES
        if any(analysis.lower() in values for values in (validated, files, runtime))
    )
    if retired:
        raise ValueError(
            "Use one biomarkers JSON input instead of separate file keys: " + ", ".join(retired)
        )
    expected, _required = assay_file_policy(
        collection, assay_name=validated.get("asp_id"), asp_category=asp_category
    )
    declared = {
        key
        for key in ALL_MANIFEST_FILE_KEYS
        if validated.get(key) or files.get(key) or runtime.get(key)
    }
    unexpected = sorted(declared - expected)
    if unexpected:
        raise ValueError(
            f"ASP '{validated.get('asp_id')}' does not accept declared ingest file(s): "
            + ", ".join(unexpected)
        )
    return validated


def validate_declared_file_resources(
    collection: DocumentReader, payload: dict[str, Any]
) -> set[str]:
    """Require readable required files and return the readable expected resources.

    Missing optional expected resources do not block ingestion. The caller retains
    their metadata and reports their absence after committing the sample.
    """
    omics = str(payload.get("asp_category") or infer_asp_category(payload) or "").lower()
    expected, required = assay_file_policy(
        collection, assay_name=payload.get("asp_id"), asp_category=omics
    )
    declared = {key for key in expected if runtime_file_path(payload, key)}
    missing = sorted(required - declared)
    if missing:
        raise ValueError(
            f"Missing required ingest file(s) for assay '{payload.get('asp_id')}': {', '.join(missing)}"
        )
    available = {
        key
        for key in declared
        if os.path.isfile(str(runtime_file_path(payload, key)))
        and os.access(str(runtime_file_path(payload, key)), os.R_OK)
    }
    unreadable = sorted(required - available)
    if unreadable:
        details = ", ".join(f"{key}={runtime_file_path(payload, key)}" for key in unreadable)
        raise FileNotFoundError(f"Declared ingest file(s) are not readable: {details}")
    return available


def readable_file_payload(payload: dict[str, Any], available: set[str]) -> dict[str, Any]:
    """Copy parser input with only readable files, preserving original sample metadata.

    Args:
        payload: Sample metadata and optional runtime upload paths.
        available: File keys that passed required-file and readability validation.

    Returns:
        A copy excluding unavailable paths from every supported file container.
    """
    result = {
        key: value
        for key, value in payload.items()
        if key not in ALL_MANIFEST_FILE_KEYS or key in available
    }
    for container in ("files", "_runtime_files"):
        if isinstance(result.get(container), dict):
            result[container] = {
                key: value for key, value in result[container].items() if key in available
            }
    return result


def _configured_keys(value: Any) -> set[str]:
    """Collect distinct nonblank file-resource keys from list-shaped configuration.

    Args:
        value: Configured key list; other shapes are ignored.

    Returns:
        Stripped string keys excluding falsey entries, or an empty set for non-lists.
    """
    if not isinstance(value, list):
        return set()
    return {str(item or "").strip() for item in value if str(item or "").strip()}
