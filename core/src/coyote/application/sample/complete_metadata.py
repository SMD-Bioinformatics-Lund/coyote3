# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Determine the exact changes for a missing sample or specimen value."""

from typing import Any

from coyote.config.sequencing import resolve_read_technology
from coyote.contracts.sample_completion import SampleMetadataCompletion
from coyote.domain.common.errors import api_error


def _missing(value: Any) -> bool:
    """Null and blank strings contain no recorded scalar value."""
    return value is None or (isinstance(value, str) and not value.strip())


def metadata_changes(sample: dict[str, Any], request: SampleMetadataCompletion) -> dict[str, Any]:
    """Validate the stored revision, specimen role, aliases and sequencing compatibility."""
    section, field, value = request.section, request.field, request.value
    if sample.get("version") != request.expected_version:
        raise api_error(409, "Sample changed. Reload the sample before saving.")
    if section == "control" and sample.get("paired") is not True:
        raise api_error(422, "Control metadata requires a paired sample")
    specimen = sample.get(section)
    record = sample if section == "sample" else {} if specimen is None else specimen
    if not isinstance(record, dict):
        raise api_error(409, "The stored specimen requires review")
    recorded = record.get(field)
    if not _missing(recorded) and not (field == "sequencing_run" and recorded == []):
        raise api_error(409, "This field already contains a value")
    if section == "sample":
        updates: dict[str, Any] = {field: value}
        if field in {"platform", "read_mode"}:
            try:
                technology = resolve_read_technology(
                    updates.get("platform", sample.get("platform")),
                    updates.get("read_mode", sample.get("read_mode")),
                    sample.get("read_technology"),
                )
            except ValueError as exc:
                raise api_error(422, str(exc), category="validation") from exc
            if technology and _missing(sample.get("read_technology")):
                updates["read_technology"] = technology
        return updates
    updates = {section: {field: value}} if specimen is None else {f"{section}.{field}": value}
    if field == "id":
        alias = f"{section}_id"
        if not _missing(sample.get(alias)):
            raise api_error(409, "This specimen already has an ID")
        updates[alias] = value
    return updates
