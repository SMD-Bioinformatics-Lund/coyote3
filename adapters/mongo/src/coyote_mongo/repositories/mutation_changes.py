# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Compare transactional BSON images using an explicit disclosure policy."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Any

from bson import BSON, Decimal128, ObjectId, Timestamp, json_util
from bson.int64 import Int64
from coyote.contracts.schemas.registry import COLLECTION_MODEL_ADAPTERS

from coyote_mongo.repositories.mutation_policy import FINDINGS, SECURITY

# Only these paths can contribute values. Clinical narratives, arbitrary user keys,
# specimen identifiers and credential material have no path to the value renderer.
_COMMON = {"version", "is_active", "status", "state", "time_updated", "time_created"}
_FINDING = {
    "class",
    "namespace",
    "transcript",
    "genomic_hash",
    "vep_version",
    "finding_type",
    "hidden",
    "tier",
    "classification.tier",
    "fp",
    "interesting",
    "irrelevant",
    "override_blacklist",
    "genome_build",
    "selected_csq_feature",
    "var_oid",
    "finding_oid",
    "sample_oid",
    "SAMPLE_ID",
    "simple_id_hash",
    "report_oid",
    "report_num",
}
_SAMPLE = {
    "diagnosis_id",
    "asp_id",
    "reported",
    "paired",
    "sex",
    "genome_build",
    "ingest_status",
    "case.reads",
    "control.reads",
    "case.ffpe",
    "case.purity",
    "control.ffpe",
    "control.purity",
    "current_aspc_id",
    "latest_report_id",
    "latest_report_on",
}
_SECURITY = {
    "environments",
    "asp_groups",
    "asp_ids",
    "assay_access",
    "auth_type",
    "role_id",
    "permission_id",
    "roles",
    "permissions",
    "is_superuser",
    "must_change_password",
    "expires_at",
    "revoked_at",
    "last_used_at",
    "last_login",
}
_REPORT = {
    "hidden",
    "sample_version",
    "report_type",
    "report_num",
    "sample_oid",
    "report_oid",
    "approved",
    "reported",
    "genome_build",
}
_CONTEXT = {
    "finding_type",
    "genomic_hash",
    "transcript",
    "namespace",
    "sample_version",
    "sample_oid",
    "SAMPLE_ID",
    "finding_oid",
    "var_oid",
    "simple_id_hash",
    "genome_build",
    "report_oid",
    "report_num",
    "version",
    "asp_id",
}
# These names may be disclosed, but never their contents. All other unreviewed
# names are grouped to avoid exposing identifiers in dynamic map keys.
_PRIVATE_NAMES = {
    *(
        f"{side}.{field}"
        for side in ("case", "control")
        for field in ("id", "bam", "bai", "clarity_id", "clarity_pool_id", "sequencing_run")
    ),
    "created_by",
    "updated_by",
    "assay_access",
    "filters_snapshot",
    "resolution_snapshot",
    "artifacts",
    "variant",
    "CHROM",
    "REF",
    "ALT",
    "GT",
    "filepath",
    "password",
    "password_recovery",
    "text",
    "comment",
    "comments",
    "report_body",
    "files",
    "name",
    "case_id",
    "control_id",
    "sample_name",
    "INFO",
    "CSQ",
    "GT",
    "source_payload",
    "email_deliveries",
    "filters",
    "csrf_token",
}
_FILTER_FIELDS = {
    "snv": (
        "max_freq",
        "min_freq",
        "max_control_freq",
        "max_popfreq",
        "min_depth",
        "min_alt_reads",
        "vep_consequences",
        "snvlists",
        "exclude_flags",
    ),
    "cnv": (
        "min_cnv_size",
        "max_cnv_size",
        "cnv_loss_cutoff",
        "cnv_gain_cutoff",
        "cnveffects",
        "cnvlists",
    ),
    "coverage": ("warn_cov", "error_cov"),
    "fusion": (
        "fusion_callers",
        "fusion_descriptions",
        "fusion_effects",
        "fusionlists",
        "min_spanning_pairs",
        "min_spanning_reads",
    ),
    "translocation": ("fusionlists",),
}
_SAMPLE |= {
    f"filters.{family}.{section}.{field}"
    for family in ("somatic", "germline")
    for section, fields in _FILTER_FIELDS.items()
    for field in fields
}
_TOKEN = re.compile(r"(?:[A-Za-z0-9*][A-Za-z0-9_.*:+-]{0,95}|Tier [IV]+)\Z")
Document = dict[str, Any]
MANIFEST_DOCUMENT_LIMIT = 100


@lru_cache(maxsize=256)
def _paths(resource: str) -> set[str]:
    if resource in FINDINGS or resource in {
        "annotation",
        "anno_vep",
        "blacklist",
        "finding_comments",
    }:
        return _COMMON | _FINDING
    if resource == "versions":
        return _COMMON | {
            "release",
            "source",
            "published_at",
            "retired_at",
            "failed_at",
            "bundle.sha256",
        }
    if resource == "ingest_jobs":
        return _COMMON | {"attempts", "kind", "created_at", "updated_at", "lease_until"}
    if resource == "samples":
        return _COMMON | _SAMPLE
    if resource in SECURITY:
        return _COMMON | _SECURITY
    if resource in {"reports", "sample_comments", "report_artifact_erasure"}:
        return _COMMON | _REPORT
    return _COMMON


@lru_cache(maxsize=256)
def _protected_paths(resource: str) -> frozenset[str]:
    """Declared contract fields may be named even when their values must be withheld."""
    contract = COLLECTION_MODEL_ADAPTERS.get(resource)
    declared = contract.json_schema().get("properties", {}) if contract else {}
    return frozenset(_PRIVATE_NAMES).union(declared)


@lru_cache(maxsize=256)
def _prefixes(resource: str) -> frozenset[str]:
    parents = set()
    for path in _paths(resource) | _PRIVATE_NAMES:
        while "." in path:
            path = path.rsplit(".", 1)[0]
            parents.add(path)
    return frozenset(parents)


def _digest(value: Any) -> bytes:
    return hashlib.sha256(BSON.encode({"v": value})).digest()


def _display(value: Any) -> Any:
    """Encode approved scalar values and bounded arrays without executable BSON or free text."""
    if type(value) is float and not math.isfinite(value):
        return json.loads(json_util.dumps(value, json_options=json_util.CANONICAL_JSON_OPTIONS))
    if value is None or type(value) in (bool, float, int):
        return value
    if type(value) is str and (_TOKEN.fullmatch(value) or value == ""):
        return value
    if isinstance(value, (ObjectId, datetime, Decimal128, Timestamp)) or isinstance(value, Int64):
        return json.loads(json_util.dumps(value, json_options=json_util.CANONICAL_JSON_OPTIONS))
    if isinstance(value, list):
        if len(value) <= 32:
            return [
                _display(v) if not isinstance(v, (list, dict)) else {"redacted": True}
                for v in value
            ]
        # Count and fingerprint only bounded-vocabulary arrays. Never fingerprint
        # unapproved strings or structures into a durable event.
        summary: dict[str, Any] = {"count": len(value)}
        if all(type(v) is str and _TOKEN.fullmatch(v) for v in value):
            summary["sha256"] = _digest(value).hex()
        return summary
    return {"redacted": True}


@dataclass
class Image:
    fields: dict[str, tuple[bytes, Any]]
    context: dict[str, Any]


def image(resource: str, document: Document) -> Image:
    """Discard raw values after fingerprinting; fingerprints of private fields stay in memory."""
    allowed = _paths(resource)
    prefixes = _prefixes(resource)
    protected = _protected_paths(resource)
    fields = {}
    context = {}

    def array_field(path: str, value: Any) -> Any:
        shown = _display(value)
        fields[path] = (_digest(value), shown)
        if isinstance(value, list) and len(value) > 32:
            # The compact array summary is accompanied by all changed element paths.
            # Long grant and filter lists must remain reconstructable.
            for index, item in enumerate(value):
                fields[f"{path}[{index}]"] = (
                    _digest(item),
                    _display(item) if not isinstance(item, (dict, list)) else {"redacted": True},
                )
        return shown

    def visit(mapping: Mapping[str, Any], prefix: str = "") -> None:
        other = {}
        for key, value in mapping.items():
            path = prefix + key
            if "." in key or key.startswith("$"):
                other[key] = value
                continue
            if path == "_id":
                continue
            if path in allowed:
                if path == "assay_access" and isinstance(value, list):
                    # Grants can contain nested environment lists. Preserve every reviewed
                    # grant component without admitting arbitrary user-supplied keys.
                    shown = {"count": len(value)}
                    fields[path] = (_digest(value), shown)
                    for index, grant in enumerate(value):
                        if isinstance(grant, dict):
                            for key in ("asp_id", "environments"):
                                if key in grant:
                                    array_field(f"{path}[{index}].{key}", grant[key])
                else:
                    shown = array_field(path, value)
                if path in _CONTEXT and value is not None and shown != {"redacted": True}:
                    context[path] = shown
            elif isinstance(value, dict) and path in prefixes:
                if not value:
                    fields[path] = (_digest({}), {})
                visit(value, path + ".")
            elif path in protected or path in prefixes:
                fields[path] = (_digest(value), None if value is None else {"redacted": True})
            else:
                other[key] = value
        if other:
            fields[prefix + "[other fields]"] = (_digest(other), {"redacted": True})

    visit(document)
    return Image(fields, context)


def difference(before: Image | None, after: Image | None) -> Iterator[Document]:
    """Emit real additions, modifications and removals, retaining explicit BSON null."""
    old = before.fields if before else {}
    new = after.fields if after else {}
    for path in sorted(old.keys() | new.keys()):
        left, right = old.get(path), new.get(path)
        if left is not None and right is not None and left[0] == right[0]:
            continue
        change = {
            "field": path,
            "operation": "add" if left is None else "remove" if right is None else "replace",
        }
        if left is not None:
            change["before"] = left[1]
        if right is not None:
            change["after"] = right[1]
        yield change


def document_change(
    resource: str,
    identity: Any,
    before: Image | None,
    after: Image | None,
    *,
    record_id: bool = True,
) -> Document | None:
    """Describe the net committed change to one identified entity."""
    committed = after or before
    if committed is None:
        return None
    changes = list(difference(before, after))
    if before is not None and after is not None and not changes:
        return None
    entry: Document = {
        "operation": "insert" if before is None else "delete" if after is None else "update",
        "changes": changes,
    }
    if record_id:
        # Embedded document keys may themselves be private. Keep an opaque reference.
        entry["id"] = (
            str(identity)
            if isinstance(identity, (ObjectId, int))
            or (type(identity) is str and len(identity) <= 128)
            else _digest(identity).hex()
        )
        entry["id_type"] = type(identity).__name__
        entry["context"] = committed.context.copy()
        if resource in {"samples", "reports"}:
            entry["context"]["sample_oid" if resource == "samples" else "report_oid"] = entry["id"]
    return entry


def domain_change(
    collection: Any, session: Any, identity: Any, *, before: Document | None, deleted: bool = False
) -> Document:
    """Attach the verified document delta to an existing transactional business receipt."""
    after = None if deleted else collection.find_one({"_id": identity}, session=session)
    if not deleted and after is None:
        raise RuntimeError("Cannot verify committed audit image")
    doc = document_change(
        collection.name,
        identity,
        image(collection.name, before) if before is not None else None,
        image(collection.name, after) if after is not None else None,
    )
    return {
        "collection": collection.name,
        "part": 1,
        "mutation_id": str(ObjectId()),
        "documents": [doc] if doc else [],
    }


def manifest_fragments(records: list[Document]) -> Iterator[list[Document]]:
    """Keep manifests below MongoDB's document limit without discarding changes."""
    part: list[Document] = []
    size = 0
    for record in records:
        # Split unusually large changes to a single document at field boundaries.
        header = {k: v for k, v in record.items() if k != "changes"}
        base_size = len(BSON.encode(header)) + 64
        fragment: list[Document] = []
        fragment_size = base_size
        for change in record["changes"]:
            length = len(BSON.encode(change)) + 8
            if fragment and fragment_size + length > 256 * 1024:
                if part:
                    yield part
                    part, size = [], 0
                yield [{**header, "changes": fragment}]
                fragment, fragment_size = [], base_size
            fragment.append(change)
            fragment_size += length
        if part and (len(part) == MANIFEST_DOCUMENT_LIMIT or size + fragment_size > 256 * 1024):
            yield part
            part, size = [], 0
        part.append({**header, "changes": fragment})
        size += fragment_size
    if part or not records:
        yield part


def manifest_payload(records: list[Document]) -> Document:
    """Store identical insert evidence once per fragment while preserving every delta."""
    if len(records) < 8 or any(record["operation"] != "insert" for record in records):
        return {"documents": records}
    # Use BSON equality so null, booleans, numeric types and ordered lists stay distinct.
    common = {field["field"]: BSON.encode(field) for field in records[0]["changes"]}
    for record in records[1:]:
        common = {
            field["field"]: common[field["field"]]
            for field in record["changes"]
            if field["field"] in common and BSON.encode(field) == common[field["field"]]
        }
        if not common:
            return {"documents": records}
    shared = [field for field in records[0]["changes"] if field["field"] in common]
    return {
        "shared_changes": shared,
        "documents": [
            {**r, "changes": [field for field in r["changes"] if field["field"] not in common]}
            for r in records
        ],
    }
