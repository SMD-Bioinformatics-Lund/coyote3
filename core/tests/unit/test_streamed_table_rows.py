"""Streaming structural tables retain clinical search, ordering and count semantics."""

import random

import pytest
from coyote.application.common.pagination import paginate_items, query_pagination
from coyote.application.common.table_state import search_items, select_table_rows, sort_items
from coyote.application.dna.payloads import _variant_search_text
from coyote.application.dna.structural_variants import _cnv_search_text, _translocation_search_text
from coyote.application.rna.expression_analysis import _fusion_search_text


@pytest.mark.parametrize(
    ("text_builder", "finding", "query"),
    [
        (_variant_search_text, {"simple_id": "17_123_C_T"}, "17_123_c_t"),
        (_variant_search_text, {"CHROM": "17", "POS": 123}, "17:123"),
        (_cnv_search_text, {"chr": "3", "start": 110, "end": 210}, "3:110-210"),
        (_fusion_search_text, {"gene1": "BCR", "gene2": "ABL1"}, "bcr::abl1"),
        (_fusion_search_text, {"calls": [{"selected": 1, "breakpoint1": "22:123"}]}, "22:123"),
        (_translocation_search_text, {"HGVS": "t(9;22)"}, "t(9;22)"),
        (_translocation_search_text, {"INFO": {"MANE_ANN": {"HGVSc": "c.123+1G>T"}}}, "c.123+1g>t"),
    ],
)
def test_finding_search_reaches_matches_beyond_first_batch(text_builder, finding, query):
    rows = [{"_id": str(i)} for i in range(250)] + [{"_id": "last", **finding}]
    page, size = query_pagination({"per_page": "999"})
    first, meta = paginate_items(rows, page=page, per_page=size)
    assert len(first) == 250 and meta["count"] == 251 and meta["has_next"]
    matches, meta = select_table_rows(
        rows,
        search_query=query,
        text_builder=text_builder,
        specs=[],
        value_getter=dict.get,
        page=page,
        per_page=size,
    )
    assert matches == [rows[-1]]
    assert meta["count"] == 1 and not meta["has_next"]


@pytest.mark.parametrize(
    ("page", "query", "specs"),
    [
        pytest.param(None, "", [], id="unpaged-input-order"),
        pytest.param(None, "tp53 loss", [("score", "asc")], id="unpaged-filter-and-sort"),
        pytest.param(1, "absent", [], id="empty-result"),
        pytest.param(2, "tp53", [], id="unsorted-filtered-page"),
        pytest.param(1, "", [("score", "asc")], id="sorted-first-page-with-missing-scores"),
        pytest.param(8, "", [("score", "desc"), ("text", "asc")], id="multikey-deep-page"),
        pytest.param(6, "tp53 loss", [("score", "desc")], id="partial-filtered-page"),
        pytest.param(100, "", [("score", "asc")], id="past-last-page"),
    ],
)
def test_streamed_pages_match_established_table_behavior(page, query, specs):
    """Mixed missing values, ties and out-of-range pages preserve exact results."""
    rng = random.Random(7)
    rows = [
        {
            "id": index,
            "score": rng.choice([None, 0, 1, 2]),
            "text": rng.choice(["TP53 loss", "BCR fusion", "TP53 gain"]),
        }
        for index in range(350)
    ]

    def getter(row, field):
        """Read the selected sort value without coercing missing values."""
        return row[field]

    def text(row):
        """Use the same searchable text for both implementations."""
        return row["text"]

    expected = sort_items(
        search_items(rows, search_query=query, text_builder=text), specs=specs, value_getter=getter
    )
    selected, metadata = select_table_rows(
        iter(rows),
        search_query=query,
        text_builder=text,
        specs=specs,
        value_getter=getter,
        page=page,
        per_page=25,
    )
    if page is None:
        assert selected == expected
        assert metadata["total"] == len(expected)
        assert not metadata["has_next"]
    else:
        expected_rows, expected_metadata = paginate_items(expected, page=page, per_page=25)
        assert selected == expected_rows
        assert metadata == expected_metadata
