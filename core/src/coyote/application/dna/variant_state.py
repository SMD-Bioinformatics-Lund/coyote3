# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""State-changing and lookup helpers for DNA variant workflows."""

from __future__ import annotations

from coyote.contracts.operations import OperationResult
from coyote.domain.common.errors import api_error


def require_variant_for_sample(
    service,
    *,
    sample: dict,
    var_id: str,
    include_comments: bool = True,
    transcript: str | None = None,
) -> dict:
    """Load a variant and assert it belongs to the provided sample."""
    variant = (
        service.variant_repository.get_variant(var_id)
        if include_comments
        else service.variant_repository.get_variant(var_id, include_comments=False)
    )
    if not variant or str(variant.get("SAMPLE_ID", "")) != str(sample.get("_id")):
        raise api_error(404, "Variant not found for sample")
    if transcript is not None:
        selected = (variant.get("INFO") or {}).get("selected_CSQ") or {}
        if str(selected.get("Feature") or "") != transcript:
            raise api_error(
                409, "The selected transcript changed. Reload the finding to update its evidence."
            )
    return variant


def set_variant_bulk_flag(
    service, *, sample: dict, resource_ids: list[str], apply: bool, flag: str
) -> OperationResult:
    """Apply a bulk flag with the authorized sample in the database predicate."""
    fields = {"false_positive": "fp", "irrelevant": "irrelevant"}
    if flag not in fields:
        raise ValueError(f"Unsupported flag: {flag}")
    return service.variant_repository.set_sample_finding_flag(
        sample_id=str(sample["_id"]), resource_ids=resource_ids, flag=fields[flag], value=apply
    )


def blacklist_variant(service, *, variant: dict[str, str], assay_group: str) -> None:
    """Create a blacklist entry for a variant in an assay group."""
    return service.blacklist_repository.blacklist_variant(variant, assay_group)


def set_variant_comment_hidden(service, *, var_id: str, comment_id: str, hidden: bool) -> None:
    """Hide or unhide a variant comment."""
    if hidden:
        service.variant_repository.hide_var_comment(var_id, comment_id)
        return
    service.variant_repository.unhide_variant_comment(var_id, comment_id)
