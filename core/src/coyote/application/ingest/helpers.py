# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Sample-name and metadata normalisation helpers for ingest."""

from __future__ import annotations

import gzip
import io
import shlex
from typing import Any, Callable

from coyote.application.common.assay_context import build_assay_context
from coyote.application.common.release_resources import assay_resource
from coyote.config.constants import (
    DEFAULT_ENVIRONMENT,
    DIAGNOSIS_BASE_ID,
    normalize_clinical_identifier,
    normalize_environment,
    primary_analysis_file_key,
)
from coyote.contracts.database_versions import (
    canonical_vcf_header_database_version_key,
    normalize_database_versions,
    vep_genome_build,
)
from coyote.contracts.manifests import normalize_null_placeholders
from coyote.domain.common.sample_filters import normalize_sample_filters

_CASE_CONTROL_KEYS = [
    "case_bam",
    "case_bai",
    "control_bam",
    "control_bai",
    "case_id",
    "control_id",
    "clarity_control_id",
    "clarity_case_id",
    "clarity_case_pool_id",
    "clarity_control_pool_id",
    "case_ffpe",
    "control_ffpe",
    "case_sequencing_run",
    "control_sequencing_run",
    "case_reads",
    "control_reads",
    "case_purity",
    "control_purity",
]


def normalize_sample_version_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    """Merge VEP metadata and reject contradictory recorded human reference builds."""
    normalized = dict(payload)
    header_versions = extract_vcf_database_versions(normalized)
    declared = normalize_database_versions(normalized.get("database_versions"))
    builds = {
        vep_genome_build(value)
        for value in (
            payload.get("genome_build"),
            declared.get("assembly"),
            header_versions.get("assembly"),
        )
    } - {None}
    if len(builds) > 1:
        raise ValueError("Reference assembly conflict between the sample and VEP metadata")
    if header_versions or "database_versions" in normalized:
        normalized["database_versions"] = {**header_versions, **declared}
    return normalized


def extract_vcf_database_versions(payload: dict[str, Any]) -> dict[str, Any]:
    """Extract VEP and annotation database versions from the first VCF header."""
    vcf_path = _sample_path_value(payload, primary_analysis_file_key("dna", "SNV"))
    if not vcf_path:
        return {}
    try:
        with open(vcf_path, "rb") as raw:
            compressed = raw.peek(2)[:2] == b"\x1f\x8b"
            stream = gzip.GzipFile(fileobj=raw) if compressed else raw
            with io.TextIOWrapper(stream, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if not line.startswith("##"):
                        break
                    if line.startswith("##VEP="):
                        return _parse_vep_header_line(line.strip())
    except (OSError, EOFError):
        return {}
    return {}


def _parse_vep_header_line(line: str) -> dict[str, Any]:
    """Parse quoted database-version assignments from a VEP metadata header.

    Args:
        line: Header text beginning with ##; the first two characters are removed.

    Returns:
        Canonical version keys with nonempty values. Leading v/V characters are
        removed only from VEP versions; later assignments overwrite earlier ones.

    Raises:
        ValueError: Shell-style tokenization encounters malformed quoting or escapes.
    """
    raw = line[2:]
    parts = shlex.split(raw)
    versions: dict[str, str] = {}
    for part in parts:
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        clean_key = canonical_vcf_header_database_version_key(key)
        clean_value = value.strip().strip('"')
        if not clean_key or not clean_value:
            continue
        versions[clean_key] = clean_value.lstrip("vV") if clean_key == "vep" else clean_value
    return versions


def _sample_path_value(payload: dict[str, Any], key: str) -> str | None:
    """Resolve an ingest source path using runtime paths before manifest paths.

    Args:
        payload: Sample payload with optional _runtime_files and files mappings.
        key: File-resource key to resolve.

    Returns:
        Truthy runtime path first, then files[key].path or a scalar files[key],
        then a top-level path for absent/falsey scalar entries. A dictionary entry
        without a path yields None rather than falling back to the top level.
    """
    runtime_files = payload.get("_runtime_files")
    if isinstance(runtime_files, dict) and runtime_files.get(key):
        return str(runtime_files[key])

    files = payload.get("files")
    file_value = files.get(key) if isinstance(files, dict) else None
    if isinstance(file_value, dict):
        path = file_value.get("path")
    else:
        path = file_value or payload.get(key)
    if not path:
        return None
    return str(path)


def normalize_case_control(args: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Split a flat arg dict into case and control sub-dicts, normalising null strings.

    Args:
        args: Raw keyword arguments containing case/control keys.

    Returns:
        A tuple of (case_dict, control_dict) with null strings converted to None.
    """
    normalized = normalize_null_placeholders(args)
    for key in _CASE_CONTROL_KEYS:
        if key in normalized and normalized[key] is None:
            normalized[key] = None

    case: dict[str, Any] = dict(args.get("case") or {})
    control: dict[str, Any] = dict(args.get("control") or {})
    for role, details in (("case", case), ("control", control)):
        bam_key = f"{role}_bam"
        if (
            bam_key in normalized
            and (normalized[bam_key] or "") != (details.get("bam") or "")
            and f"{role}_bai" not in normalized
        ):
            details["bai"] = ""
    for key in _CASE_CONTROL_KEYS:
        if key not in normalized:
            continue
        value = normalized.get(key)
        if key in {"case_bam", "case_bai", "control_bam", "control_bai"} and value is None:
            value = ""
        if value is None:
            continue
        if "case" in key:
            case[key.replace("case_", "")] = value
        elif "control" in key:
            control[key.replace("control_", "")] = value
    return case, control


def build_sample_meta_dict(args: dict[str, Any]) -> dict[str, Any]:
    """Build the top-level sample metadata dict from validated payload args.

    Strips internal operation keys (load, increment, etc.) and promotes
    case/control sub-keys into nested dicts.

    Args:
        args: Validated and dumped sample payload.

    Returns:
        A flat dict suitable for persistence as a sample document.
    """
    sample_dict: dict[str, Any] = {}
    case_dict, control_dict = normalize_case_control(args)
    blocked = {
        "load",
        "command_selection",
        "debug_logger",
        "quiet",
        "increment",
        "update",
        "dev",
        "_runtime_files",
    }
    normalized_args = normalize_sample_version_metadata(args)
    for key, value in normalized_args.items():
        if key in blocked:
            continue
        if key in _CASE_CONTROL_KEYS and key not in {"case_id", "control_id"}:
            continue
        sample_dict[key] = value

    sample_dict["case"] = case_dict
    if normalized_args.get("control_id"):
        sample_dict["control"] = control_dict
    return sample_dict


def normalize_uploaded_checksums(payload: Any) -> dict[str, str]:
    """Normalise an uploaded checksums payload to a clean str->str mapping.

    Args:
        payload: Raw checksums value from the ingest request, may be None or non-dict.

    Returns:
        A dict mapping stripped checksum keys to lowercased checksum values.
        Returns an empty dict for any non-dict input.
    """
    if not isinstance(payload, dict):
        return {}
    normalized: dict[str, str] = {}
    for key, value in payload.items():
        checksum_key = str(key or "").strip()
        checksum_val = str(value or "").strip().lower()
        if not checksum_key or not checksum_val:
            continue
        normalized[checksum_key] = checksum_val
    return normalized


def active_aspc(
    read_configuration: Callable[[dict[str, Any]], dict[str, Any] | None],
    sample_doc: dict[str, Any],
) -> dict[str, Any] | None:
    """Find the active diagnosis-specific release, falling back to the assay's Base release."""
    assay_name = normalize_clinical_identifier(sample_doc.get("asp_id"), label="asp_id")
    requested_diagnosis_id = normalize_clinical_identifier(
        sample_doc.get("diagnosis_id") or DIAGNOSIS_BASE_ID,
        label="diagnosis_id",
    )
    profile = normalize_environment(sample_doc.get("environment") or DEFAULT_ENVIRONMENT)
    query_base = {
        "asp_id": assay_name,
        "environment": profile,
        "is_active": True,
    }
    raw_config = read_configuration({**query_base, "diagnosis_id": requested_diagnosis_id})
    if not isinstance(raw_config, dict) and requested_diagnosis_id != DIAGNOSIS_BASE_ID:
        raw_config = read_configuration({**query_base, "diagnosis_id": DIAGNOSIS_BASE_ID})
    return raw_config


def assay_default_filters(
    read_configuration: Callable[[dict[str, Any]], dict[str, Any] | None],
    sample_doc: dict[str, Any],
) -> dict[str, Any] | None:
    """Resolve intake defaults using the assay snapshot captured in the selected release."""
    raw_config = active_aspc(read_configuration, sample_doc)
    if not isinstance(raw_config, dict):
        return None
    requested_diagnosis_id = normalize_clinical_identifier(
        sample_doc.get("diagnosis_id") or DIAGNOSIS_BASE_ID, label="diagnosis_id"
    )
    used_base_configuration = requested_diagnosis_id != (
        raw_config.get("diagnosis_id") or DIAGNOSIS_BASE_ID
    )
    panel = assay_resource(raw_config)
    context = build_assay_context(sample_doc, panel, raw_config)
    omics = panel["asp_category"]
    filters = raw_config.get("filters")
    if not isinstance(filters, dict):
        return None
    profiles = normalize_sample_filters(
        filters,
        asp_category=omics.lower(),
        analysis_intents=raw_config.get("analysis_intents"),
        canonical=True,
    )
    return {
        "asp_category": panel["asp_category"],
        "asp_family": panel["asp_family"],
        "filters": profiles,
        "aspc": {
            "_id": raw_config.get("_id"),
            "aspc_id": raw_config.get("aspc_id"),
            "display_name": raw_config.get("display_name"),
            "version": raw_config.get("version"),
            "diagnosis_id": raw_config.get("diagnosis_id"),
            "analysis_intents": raw_config.get("analysis_intents") or ["somatic"],
        },
        "aspc_resolution": {
            "context": context,
            "requested_diagnosis_id": requested_diagnosis_id,
            "resolved_diagnosis_id": raw_config.get("diagnosis_id") or DIAGNOSIS_BASE_ID,
            "used_base_configuration": used_base_configuration,
            "warning": (
                "No diagnosis-specific ASPC is active; base configuration is in use."
                if used_base_configuration
                else None
            ),
        },
    }
