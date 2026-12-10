"""Streaming structural tables retain clinical search, ordering and count semantics."""

from coyote.application.common.table_state import select_table_rows


def test_deep_page_external_merge_preserves_ties_and_value_types(monkeypatch, tmp_path):
    import tempfile
    from datetime import datetime, timezone

    from bson import ObjectId
    from coyote_api.infra import external_sort

    monkeypatch.setattr(external_sort, "SORT_CHUNK_ROWS", 7)
    monkeypatch.setattr(external_sort, "MERGE_FAN_IN", 3)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    rows = [
        {"id": ObjectId(), "time": datetime.now(timezone.utc), "value": i % 13} for i in range(1500)
    ]
    expected = sorted(rows, key=lambda row: row["value"])[1200:1250]
    actual, metadata = select_table_rows(
        iter(rows),
        page_sorter=external_sort.sorted_page,
        search_query="",
        text_builder=str,
        specs=[("value", "asc")],
        value_getter=lambda row, field: row[field],
        page=25,
        per_page=50,
    )
    assert actual == expected
    assert metadata["total"] == 1500
    assert not list(tmp_path.iterdir())


def test_oversized_page_returns_exact_match_count_and_empty_rows():
    import sys

    from coyote_api.infra.external_sort import sorted_page

    rows, meta = select_table_rows(
        [{"value": "match"}, {"value": "match"}, {"value": "other"}],
        page_sorter=sorted_page,
        search_query="match",
        text_builder=str,
        specs=[("value", "asc")],
        value_getter=lambda row, key: row[key],
        page=sys.maxsize + 1,
        per_page=50,
    )
    assert rows == []
    assert meta["total"] == 2
    assert meta["has_next"] is False


def test_small_filtered_result_serves_deep_and_final_pages_without_a_writable_spool(monkeypatch):
    from coyote_api.infra import external_sort

    def unavailable(**_):
        raise OSError("Temporary storage unavailable")

    monkeypatch.setattr(external_sort, "SORT_CHUNK_ROWS", 4)
    monkeypatch.setattr(external_sort, "TemporaryDirectory", unavailable)
    for page, expected in [(2, [{"value": "d"}]), (300, [])]:
        rows, meta = select_table_rows(
            ({"value": value} for value in "cabd"),
            search_query="",
            text_builder=str,
            specs=[("value", "asc")],
            value_getter=lambda row, key: row[key],
            page=page,
            per_page=3,
            page_sorter=external_sort.sorted_page,
        )
        assert rows == expected
        assert meta["total"] == 4 and not meta["has_next"]
