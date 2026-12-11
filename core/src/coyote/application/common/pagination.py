# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Shared application-layer pagination helpers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from coyote.config.factory_defaults import factory_value

MAX_PAGE_SIZE: int = factory_value("pagination.max_page_size")
MAX_FINDING_PAGE_SIZE: int = factory_value("pagination.max_finding_page_size")
# Preserve the page boundaries of existing API clients that omit per_page.
DEFAULT_PAGE_SIZE = MAX_PAGE_SIZE


def query_pagination(
    params: Mapping[str, str], *, default: int = DEFAULT_PAGE_SIZE
) -> tuple[int, int]:
    """Read bounded pagination values from explicit application query parameters.

    Args:
        params: Scalar query values with optional page and per_page keys.
        default: Page size used when per_page is absent or invalid.

    Returns:
        Positive page number and page size bounded by the finding-table limit.
    """
    page = _positive_int(params.get("page"), 1)
    per_page = _positive_int(params.get("per_page"), default)
    return page, min(per_page, MAX_FINDING_PAGE_SIZE)


def paginate_items(
    items: Sequence[Any], *, page: int, per_page: int
) -> tuple[list[Any], dict[str, Any]]:
    """Return a page slice and normalized metadata for an in-memory result set."""
    per_page = min(max(1, per_page), MAX_FINDING_PAGE_SIZE)
    total = len(items)
    start = (page - 1) * per_page
    end = start + per_page
    page_items = list(items[start:end])
    return page_items, {
        "total": total,
        "count": total,
        "page_count": len(page_items),
        "page": page,
        "per_page": per_page,
        "has_previous": page > 1,
        "has_next": end < total,
    }


def _positive_int(value: Any, fallback: int) -> int:
    """Coerce a pagination value to an integer greater than zero.

    Args:
        value: Value accepted by int, or an invalid value to replace.
        fallback: Returned unchanged for conversion failure or nonpositive integers.

    Returns:
        Positive parsed integer or the supplied fallback.
    """
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return fallback
    return parsed if parsed > 0 else fallback
