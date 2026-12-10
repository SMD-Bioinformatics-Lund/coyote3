"""Verify paginated variant reads on the runner-owned replica, including racing writes."""

import os
import re
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from types import SimpleNamespace
from uuid import uuid4

import pytest
from bson import ObjectId
from coyote.application.dna.payloads import variant_table_page
from coyote.domain.selection import Operator, RecordField, select
from coyote_mongo.repositories.variants import VariantsRepository
from pymongo import MongoClient, monitoring
from pymongo.read_concern import ReadConcern


@pytest.fixture
def replica_uri():
    """Allow failpoints and fixture deletion only on the runner's named loopback replica."""
    if os.getenv("COYOTE4_RUN_DISPOSABLE_TESTS") != "1":
        pytest.skip("Run with scripts/quality/run_transaction_tests.py")
    uri = os.getenv("MONGO_TOPOLOGY_TEST_URI", "")
    if not re.fullmatch(
        r"mongodb://127\.0\.0\.1:[0-9]+/\?replicaSet=coyote-validation-[0-9a-f]{10}-primary", uri
    ):
        pytest.fail("Expected the loopback primary created by run_transaction_tests.py")
    return uri


def test_unavailable_snapshot_after_election_recovers_with_one_scoped_full_read(replica_uri):
    app_name = f"snapshot-test-{uuid4().hex}"
    with MongoClient(replica_uri, appname=app_name) as client:
        db = client.get_database(
            f"coyote4_page_test_{uuid4().hex}", read_concern=ReadConcern("majority")
        )
        try:
            db.variants.insert_many(
                [
                    {"SAMPLE_ID": "one", "detail": "visible"},
                    {"SAMPLE_ID": "other", "detail": "outside"},
                ]
            )
            repo = VariantsRepository(SimpleNamespace(variants_collection=db.variants))
            client.admin.command(
                {
                    "configureFailPoint": "failCommand",
                    "mode": {"times": 1},
                    "data": {"failCommands": ["find"], "appName": app_name, "errorCode": 246},
                }
            )
            rows, meta = variant_table_page(
                repo,
                select({RecordField.SAMPLE: "one"}),
                search_query="",
                sort_specs=[],
                page=1,
                per_page=50,
            )
            assert [row["detail"] for row in rows] == ["visible"]
            assert meta["total"] == 1
        finally:
            client.admin.command({"configureFailPoint": "failCommand", "mode": "off"})
            client.drop_database(db.name)


def test_small_pages_use_one_read_on_repeat_and_handle_new_and_moved_observations(replica_uri):

    class Reads(monitoring.CommandListener):
        def __init__(self):
            self.finds = []

        def started(self, event):
            if event.command_name == "find":
                self.finds.append(event.command.get("projection"))

        def succeeded(self, event):
            pass

        def failed(self, event):
            pass

    reads = Reads()
    with MongoClient(replica_uri, event_listeners=[reads]) as client:
        db = client.get_database(
            f"coyote4_page_test_{uuid4().hex}", read_concern=ReadConcern("majority")
        )
        try:
            col = db.variants
            col.insert_many([{"_id": i, "SAMPLE_ID": "one", "detail": i} for i in range(10)])
            repo = VariantsRepository(SimpleNamespace(variants_collection=col))
            query = select({RecordField.SAMPLE: "one"})

            def read():
                def rank(rows):
                    ordered = sorted(rows, key=lambda row: row["_id"], reverse=True)
                    return ordered[:2], {"total": len(ordered)}

                reads.finds.clear()
                return repo.case_variant_page(query, select_page=rank, af_only=True)

            rows, meta = read()
            assert meta["total"] == 10 and [row["detail"] for row in rows] == [9, 8]
            col.update_one({"_id": 9}, {"$set": {"SAMPLE_ID": "other"}})
            col.update_one({"_id": 8}, {"$set": {"detail": "current"}})
            rows, meta = read()
            assert meta["total"] == 9 and [row["detail"] for row in rows] == ["current", 7]
            assert reads.finds == [None]

            col.insert_many([{"_id": i, "SAMPLE_ID": "one", "detail": i} for i in range(10, 300)])
            for attempt in range(2):
                rows, meta = read()
                assert meta["total"] == 299 and [row["detail"] for row in rows] == [299, 298]
                assert any(reads.finds)
                assert len(reads.finds) == (3 if attempt == 0 else 2)
        finally:
            client.drop_database(db.name)


def test_interleaved_finding_queries_return_each_requests_own_rows_and_total(replica_uri):
    """Exercise one shared repository as selectors and presentation parameters vary."""
    rows = [
        {
            "_id": f"{sample}-{pos}",
            "SAMPLE_ID": sample,
            "POS": pos,
            "GT": [{"type": "case", "AF": pos / count}],
            "INFO": {"selected_CSQ": {"SYMBOL": "GENE_B" if pos % 2 else "GENE_A"}},
        }
        for sample, count in (("panel", 19), ("large", 230))
        for pos in range(1, count + 1)
    ]
    with MongoClient(replica_uri) as client:
        db = client.get_database(
            f"coyote4_page_test_{uuid4().hex}", read_concern=ReadConcern("majority")
        )
        try:
            db.variants.insert_many(rows)
            repo = VariantsRepository(SimpleNamespace(variants_collection=db.variants))

            def check(sample, min_af, search, direction, page_num, size):
                query = select({RecordField.SAMPLE: sample, "GT.AF": {Operator.AT_LEAST: min_af}})
                page, meta = variant_table_page(
                    repo,
                    query,
                    search_query=search,
                    sort_specs=[("case_vaf", direction)],
                    page=page_num,
                    per_page=size,
                )
                expected = [
                    row
                    for row in rows
                    if row["SAMPLE_ID"] == sample
                    and row["GT"][0]["AF"] >= min_af
                    and (not search or row["INFO"]["selected_CSQ"]["SYMBOL"] == search)
                ]
                # Within each fixture sample, position increases strictly with case AF.
                if direction == "desc":
                    expected.reverse()
                assert meta["total"] == len(expected)
                assert page == expected[(page_num - 1) * size : page_num * size]

            # Warm a single-batch strategy before varying parameters on that same selector.
            check("panel", 0.0, "", "desc", 1, 3)
            requests = product(
                ("panel", "large"),
                (0.0, 0.8),
                ("", "GENE_B", "NO_MATCH"),
                ("asc", "desc"),
                (1, 3),
                (3, 7),
            )
            with ThreadPoolExecutor(max_workers=12) as pool:
                futures = [pool.submit(check, *request) for request in requests]
                for future in futures:
                    future.result()
        finally:
            client.drop_database(db.name)


def test_projected_ranking_and_hydration_observe_one_snapshot(replica_uri):
    with MongoClient(replica_uri) as client:
        db = client.get_database(
            f"coyote4_page_test_{uuid4().hex}", read_concern=ReadConcern("majority")
        )
        collection = db.variants
        oid = ObjectId()
        try:
            for identity, af in [(oid, 0.1), (str(oid), 0.9)]:
                collection.insert_one(
                    {
                        "_id": identity,
                        "SAMPLE_ID": "one",
                        "GT": [{"type": "case", "AF": af}],
                        "detail": str(af),
                    }
                )
            collection.insert_one({"SAMPLE_ID": "other", "GT": [], "detail": "another sample"})
            repo = VariantsRepository(SimpleNamespace(variants_collection=collection))

            def rank(rows):
                candidates = sorted(rows, key=lambda row: row["GT"][0]["AF"], reverse=True)
                assert len(candidates) == 2
                assert all("detail" not in row for row in candidates)
                collection.update_one(
                    {"_id": str(oid)}, {"$set": {"detail": "new detail", "SAMPLE_ID": "other"}}
                )
                collection.delete_one({"_id": oid})
                return candidates, {"total": 2}

            page, meta = repo.case_variant_page(
                select({RecordField.SAMPLE: "one"}), select_page=rank, af_only=True
            )
            assert meta == {"total": 2}
            assert [row["detail"] for row in page] == ["0.9", "0.1"]
            assert all(row["SAMPLE_ID"] == "one" for row in page)
        finally:
            client.drop_database(db.name)


@pytest.mark.parametrize(
    "sort_specs,search",
    [([], ""), ([("gene", "asc")], ""), ([("chrpos", "desc")], "g"), ([("case_vaf", "desc")], "")],
)
def test_projected_and_complete_pages_match_for_clinical_table_order(
    replica_uri, sort_specs, search
):
    from coyote.application.dna.payloads import (
        _search_variants,
        _sort_variants_for_table,
        _variant_case_af_value,
    )
    from coyote.application.reporting.dna.variants import hotspot_variant

    with MongoClient(replica_uri) as client:
        db = client.get_database(
            f"coyote4_page_test_{uuid4().hex}", read_concern=ReadConcern("majority")
        )
        try:
            rows = [
                {
                    "_id": i,
                    "SAMPLE_ID": "one",
                    "CHROM": ["chr10", "2", "chrX"][i % 3],
                    "POS": i % 4,
                    "REF": "C",
                    "ALT": ["G", "A"] if i == 2 else "G",
                    "genome_build": ["GRCh37", "GRCh38"][i % 2],
                    "INFO": {"selected_CSQ": {"SYMBOL": "G" + str(i % 3), "unlisted_extra": i}},
                    "GT": [{"type": "case", "AF": [0, None, "0.5", 0.5][i % 4]}] if i % 8 else [],
                    "hotspots": [{"record": ["COS123"]}],
                    "extra": {"opaque": i},
                }
                for i in range(13)
            ]
            db.variants.insert_many(rows)
            repo = VariantsRepository(SimpleNamespace(variants_collection=db.variants))
            query = select({RecordField.SAMPLE: "one"})
            reference = sorted(
                hotspot_variant(list(repo.get_case_variants(query))),
                key=_variant_case_af_value,
                reverse=True,
            )
            reference = _sort_variants_for_table(
                _search_variants(reference, search), sort_specs=sort_specs
            )
            for page_num in (1, 2, 4, 99):
                page, meta = variant_table_page(
                    repo,
                    query,
                    page=page_num,
                    per_page=4,
                    search_query=search,
                    sort_specs=sort_specs,
                )
                assert hotspot_variant(page) == reference[(page_num - 1) * 4 : page_num * 4]
                assert meta["total"] == len(reference)
        finally:
            client.drop_database(db.name)


def test_scoped_finding_batches_count_one_snapshot_during_concurrent_reclassification(replica_uri):
    from coyote_mongo.assay_access import scoped_finding_rows

    with MongoClient(replica_uri) as client:
        db = client.get_database(
            f"coyote4_page_test_{uuid4().hex}", read_concern=ReadConcern("majority")
        )
        try:
            db.samples.insert_many(
                [{"_id": i, "asp_id": "dna", "environment": "testing"} for i in range(750)]
            )
            db.variants.insert_many([{"SAMPLE_ID": str(i), "fp": False} for i in range(750)])
            adapter = SimpleNamespace(samples_collection=db.samples)
            grants = [{"asp_id": "dna", "environments": ["testing"]}]

            def counts():
                return scoped_finding_rows(
                    adapter, db.variants, grants, [{"$match": {"fp": False}}, {"$count": "total"}]
                )

            rows = counts()
            first = next(rows)["total"]
            assert 0 < first < 750
            db.variants.update_many({}, {"$set": {"fp": True}})
            assert first + sum(row["total"] for row in rows) == 750
            assert list(counts()) == []
        finally:
            client.drop_database(db.name)
