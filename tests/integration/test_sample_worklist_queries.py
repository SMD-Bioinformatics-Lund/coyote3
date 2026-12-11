"""Exercise the sample worklist and its gene-coverage projections on a disposable replica."""

import logging
from types import SimpleNamespace
from uuid import uuid4

from coyote.contracts.home import SamplePageWindow
from coyote_mongo.repositories.d4_coverage import D4CoverageRepository
from coyote_mongo.repositories.samples import SampleRepository
from pymongo import MongoClient
from pymongo.read_concern import ReadConcern


def test_worklist_totals_and_rows_share_scope_and_survive_status_changes(replica_uri):
    with MongoClient(replica_uri) as client:
        db = client[f"coyote4_worklist_{uuid4().hex}"]
        col = db.samples.with_options(read_concern=ReadConcern("majority"))
        repo = SampleRepository(
            SimpleNamespace(
                samples_collection=col, app=SimpleNamespace(logger=logging.getLogger(__name__))
            )
        )
        base = dict(
            asp_id="alpha",
            environment="production",
            ingest_status="ready",
            time_added=10,
            case={"clarity_id": "specimen[1]", "private": "omit"},
            filters={"example": True},
        )
        col.insert_many(
            [
                {**base, "_id": i, "name": f"syn-{i}", **extra}
                for i, extra in enumerate(
                    [
                        {},
                        {"reported": False},
                        {"reported": True},
                        {"reported": None},
                        {"environment": "testing"},
                        {"asp_id": "beta"},
                        {"asp_id": "beta", "environment": "testing"},
                        {"time_added": 11},
                        {"ingest_status": "pending"},
                        {"case": {"clarity_id": "different"}},
                    ]
                )
            ]
        )
        grants = [
            {"asp_id": "alpha", "environments": ["production"]},
            {"asp_id": "beta", "environments": ["testing"]},
        ]

        def read(result, reported=False, **filters):
            args = dict(
                user_assays=["alpha", "beta"],
                user_envs=["production", "testing"],
                assay_access=grants,
                status="done" if reported else "live",
                report=reported,
                search_str="[1]",
                added_from=10,
                added_until=11,
                sort="added:desc",
                limit=2,
            )
            return repo.get_samples_page(result=result, **(args | filters))

        for result in ("full", "table", "export"):
            page = read(result)
            assert page["total"] == 3
            assert [row["_id"] for row in page["items"]] == [6, 1]
            assert [row["_id"] for row in read(result, offset=2)["items"]] == [0]
            assert (page["items"][0]["case"] == base["case"]) == (result == "full")
            assert ("filters" in page["items"][0]) == (result == "full")
        assert read("count", True) == {"items": [], "total": 1}
        assert read("count", user_assays=["beta"])["total"] == 1
        assert read("count", assay_access=[])["total"] == 0

        def both(access):
            return repo.get_worklist_pages(
                user_assays=["alpha", "beta"],
                user_envs=["production", "testing"],
                assay_access=access,
                search_str="[1]",
                added_from=10,
                added_until=11,
                live=SamplePageWindow("sample:asc", 1, 1),
                reported=SamplePageWindow("sample:desc", 0, 2),
            )

        pages = both(grants)
        assert pages["live"] == read("table", sort="sample:asc", offset=1, limit=1)
        assert pages["reported"] == read("table", True, sort="sample:desc")
        assert both([]) == {s: {"items": [], "total": 0} for s in ("live", "reported")}
        col.update_one({"_id": 0}, {"$set": {"reported": True}})
        assert both(grants)["reported"] == read("table", True, sort="sample:desc")
        assert read("table")["total"] == 2
        assert [row["_id"] for row in read("table", True)["items"]] == [2, 0]


def test_d4_gene_projection_matches_literal_symbols_and_sample(replica_uri):
    with MongoClient(replica_uri) as client:
        col = client[f"coyote4_coverage_{uuid4().hex}"].coverage
        repo = D4CoverageRepository(SimpleNamespace(d4_coverage_collection=col))
        col.insert_many(
            [
                {
                    "SAMPLE_ID": "s1",
                    "genes": {"A": {"cov": 0}, "B.1": {"cov": None}, "B": {"1": 20}},
                },
                {"SAMPLE_ID": "other", "genes": {"A": {"cov": 99}}},
            ]
        )
        assert repo.get_sample_coverage("s1", {"A"}) == {"genes": {"A": {"cov": 0}}}
        assert repo.get_sample_coverage("s1", {"B.1"}) == {"genes": {"B.1": {"cov": None}}}
        assert repo.get_sample_coverage("s1", set()) == {}
