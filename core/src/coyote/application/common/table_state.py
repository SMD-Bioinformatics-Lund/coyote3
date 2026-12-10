# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Shared helpers for table search, sorting, and pagination preparation."""

from __future__ import annotations

from functools import cmp_to_key
from heapq import nsmallest
from math import isfinite
from typing import Any, Callable, Iterable, Mapping, Sequence

SortSpec = tuple[str, str]
TablePageSorter = Callable[..., list[dict[str, Any]]]


def in_memory_sorted_page(
    items: Iterable[dict[str, Any]], *, key: Callable[[dict[str, Any]], Any], start: int, end: int
) -> list[dict[str, Any]]:
    """Select a sorted slice from an in-process stream.

    Args:
        items: Rows consumed once, including rows beyond the selected page.
        key: Stable comparison key for the existing table order.
        start: Inclusive zero-based offset.
        end: Exclusive zero-based offset.

    Returns:
        Rows in the requested interval. Runtime composition can inject a disk-backed
        sorter to bound memory for deep pages.
    """
    return nsmallest(end, items, key=key)[start:end]


def numeric_value(value: Any) -> float | None:
    """Convert finite values to sortable numbers, treating nonfinite values as missing.

    Args:
        value: Numeric input or numeric text; booleans retain their 0/1 ordering.

    Returns:
        Finite float, or None for absent, invalid, overflowing or nonfinite input.
    """
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return float(int(value))
    try:
        parsed = float(value)
        return parsed if isfinite(parsed) else None
    except (TypeError, ValueError, OverflowError):
        return None


def sortable_text(value: Any) -> str | None:
    """Normalize strings for stable case-insensitive sorting."""
    if value in (None, ""):
        return None
    return str(value).lower()


def parse_sort_specs(query_params: Mapping[str, Any]) -> list[SortSpec]:
    """Parse multi-column table sorting from query parameters.

    The canonical format is ``sort=field:asc,other:desc``.
    """
    raw_sort = str(query_params.get("sort", "") or "").strip()
    specs: list[SortSpec] = []
    if raw_sort:
        for part in raw_sort.split(","):
            field, _, direction = part.partition(":")
            field = field.strip()
            direction = direction.strip().lower()
            if not field:
                continue
            specs.append((field, "desc" if direction == "desc" else "asc"))
    return specs


def sort_spec_to_query_value(specs: Sequence[SortSpec]) -> str:
    """Serialize parsed sort specs for response metadata."""
    return ",".join(f"{field}:{direction}" for field, direction in specs)


def sort_items(
    items: Sequence[dict[str, Any]],
    *,
    specs: Sequence[SortSpec],
    value_getter: Callable[[dict[str, Any], str], Any],
) -> list[dict[str, Any]]:
    """Sort all filtered table rows with per-column directions."""
    if not specs:
        return list(items)

    return sorted(items, key=table_sort_key(specs=specs, value_getter=value_getter))


def table_sort_key(
    *,
    specs: Sequence[SortSpec],
    value_getter: Callable[[dict[str, Any], str], Any],
) -> Callable[[dict[str, Any]], Any]:
    """Build a comparator key preserving missing-last and mixed-direction ordering."""

    def compare(left: dict[str, Any], right: dict[str, Any]) -> int:
        """Compare rows using the enclosing sort specifications and value getter.

        Args:
            left: First table row.
            right: Second table row.

        Returns:
            Negative, zero, or positive ordering, with None values last in either direction.

        Raises:
            TypeError: Nonmissing values returned by the getter cannot be ordered.
        """
        for field, direction in specs:
            left_value = value_getter(left, field)
            right_value = value_getter(right, field)
            left_missing = left_value is None
            right_missing = right_value is None
            if left_missing and right_missing:
                continue
            if left_missing:
                return 1
            if right_missing:
                return -1
            if left_value == right_value:
                continue
            result = -1 if left_value < right_value else 1
            return -result if direction == "desc" else result
        return 0

    return cmp_to_key(compare)


def select_table_rows(
    items: Iterable[dict[str, Any]],
    *,
    search_query: str,
    text_builder: Callable[[dict[str, Any]], str],
    specs: Sequence[SortSpec],
    value_getter: Callable[[dict[str, Any], str], Any],
    page: int | None,
    per_page: int,
    page_sorter: TablePageSorter = in_memory_sorted_page,
    default_order: Callable[[dict[str, Any]], Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Search streamed rows and select a page with bounded sorting memory.

    Args:
        items: Single-pass, already clinically filtered and enriched finding stream.
        search_query: Whitespace-separated terms, all required case-insensitively.
        text_builder: Existing table-specific searchable text projection.
        specs: Stable multi-column order; no specs preserves source order.
        value_getter: Existing table-specific sort projection, with missing values last.
        page: Positive page number, or None for a complete export.
        per_page: Validated page size from query_pagination.
        page_sorter: Strategy consuming all matches and returning the sorted slice.
        default_order: Primary order without explicit columns, or stable tie order after them.

    Returns:
        Selected rows and unchanged table pagination metadata. Unsorted pages retain
        only their rows; deep sorted pages use a private temporary spool. Full exports
        retain their complete output. Every match is counted.
    """
    terms = search_query.lower().split()
    total = 0

    def matches() -> Iterable[dict[str, Any]]:
        """Count matching rows while yielding them once to the page selector."""
        nonlocal total
        for item in items:
            if terms:
                text = text_builder(item).lower()
                if not all(term in text for term in terms):
                    continue
            total += 1
            yield item

    start = ((page or 1) - 1) * per_page
    end = start + per_page
    key = default_order
    if specs:
        columns = table_sort_key(specs=specs, value_getter=value_getter)
        if default_order is None:
            key = columns
        else:

            def column_then_default(row: dict[str, Any]) -> tuple[Any, Any]:
                return columns(row), default_order(row)

            key = column_then_default

    if page is None:
        selected = sorted(matches(), key=key) if key else list(matches())
    elif key:
        selected = page_sorter(matches(), key=key, start=start, end=end)
    else:
        selected = [row for index, row in enumerate(matches()) if start <= index < end]
    return selected, {
        "total": total,
        "count": total,
        "page_count": len(selected),
        "page": page or 1,
        "per_page": per_page if page is not None else (total or 50),
        "has_previous": page is not None and page > 1,
        "has_next": page is not None and end < total,
    }


def search_items(
    items: Iterable[dict[str, Any]],
    *,
    search_query: str,
    text_builder: Callable[[dict[str, Any]], str],
) -> list[dict[str, Any]]:
    """Filter rows by normalized text from a table-specific builder."""
    terms = [term for term in search_query.lower().split() if term]
    if not terms:
        return list(items)
    return [item for item in items if all(term in text_builder(item).lower() for term in terms)]
