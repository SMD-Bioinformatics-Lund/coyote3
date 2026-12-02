# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Canonical sample database-version metadata.

Sample manifests and stored sample documents use only the keys defined here.
The VCF-header parser may normalise punctuation and case from external headers,
but API/YAML input must use the canonical keys verbatim.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Iterator
from typing import Any, Literal, Mapping

SAMPLE_DATABASE_VERSION_LABELS: dict[str, str] = {
    "assembly": "Assembly",
    "clinvar": "ClinVar",
    "cosmic": "COSMIC",
    "dbsnp": "dbSNP",
    "ensembl": "Ensembl",
    "gencode": "GENCODE",
    "genebuild": "Genebuild",
    "gnomad": "gnomAD",
    "hgmd_public": "HGMD Public",
    "polyphen": "PolyPhen",
    "sift": "SIFT",
    "vep": "VEP",
}

SAMPLE_DATABASE_VERSION_KEYS: tuple[str, ...] = tuple(SAMPLE_DATABASE_VERSION_LABELS)
_NULL_VERSION_VALUES = frozenset({"", "null", "none", "nil", "na", "n/a"})


def vep_metadata_release(value: object) -> str:
    """Normalize equivalent VEP metadata release labels without discarding minor releases.

    Args:
        value: Release label such as 113, 113.0, or v113.0.

    Returns:
        The release with a leading v and trailing zero-only components removed.
        A nonzero minor version such as 113.1 remains distinct.
    """
    version = str(value or "").strip().lstrip("vV")
    if re.fullmatch(r"\d+(?:\.\d+)*", version):
        parts = version.split(".")
        while len(parts) > 1 and int(parts[-1]) == 0:
            parts.pop()
        version = ".".join(parts)
    return version


def normalize_database_versions(value: Any) -> dict[str, str]:
    """Validate the canonical sample database-version mapping."""
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError("database_versions must be an object")

    normalized: dict[str, str] = {}
    for raw_key, raw_value in value.items():
        key = str(raw_key or "").strip()
        if key not in SAMPLE_DATABASE_VERSION_LABELS:
            raise ValueError(
                "database_versions keys must be one of: " + ", ".join(SAMPLE_DATABASE_VERSION_KEYS)
            )
        if raw_value is None:
            continue
        clean_value = str(raw_value).strip()
        if clean_value.lower() in _NULL_VERSION_VALUES:
            continue
        if key == "assembly":
            build = vep_genome_build(clean_value)
            if build is not None:
                clean_value = f"GRCh{build}"
        elif key == "vep":
            clean_value = clean_value.lstrip("vV")
        normalized[key] = clean_value
    return normalized


def canonical_vcf_header_database_version_key(value: object) -> str | None:
    """Map an external VEP-header field spelling to a canonical stored key."""
    normalized = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    return normalized if normalized in SAMPLE_DATABASE_VERSION_LABELS else None


def vep_header_versions(line: str) -> Iterator[tuple[str, str]]:
    """Yield canonical database-version assignments from one VCF VEP header line."""
    for token in shlex.split(line.removeprefix("##")):
        name, sep, value = token.partition("=")
        key = canonical_vcf_header_database_version_key(name)
        if sep and key:
            yield from normalize_database_versions({key: value}).items()


def vep_genome_build(value: object) -> Literal[37, 38] | None:
    """Return the recorded human reference build as a number, or None if unverified."""
    label = str(value).strip().lower()
    if label in {"37", "hg19"} or re.fullmatch(r"grch37(?:\.p[0-9]+)?", label):
        return 37
    if label in {"38", "hg38"} or re.fullmatch(r"grch38(?:\.p[0-9]+)?", label):
        return 38
    return None


def sample_vep_version(sample: Mapping[str, Any]) -> str | None:
    """Return VEP metadata from the single canonical sample location."""
    versions = sample.get("database_versions")
    if not isinstance(versions, Mapping):
        return None
    normalized = str(versions.get("vep") or "").strip().lstrip("vV")
    return normalized or None


def require_sample_vep_version(sample: Mapping[str, Any]) -> str:
    """Return a sample-bound VEP version or fail without selecting a fallback."""
    version = sample_vep_version(sample)
    if not version:
        raise ValueError("sample.database_versions.vep is required for DNA operations")
    return version
