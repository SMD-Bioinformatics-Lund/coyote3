#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Benchmark clinical database reads on a newly created synthetic replica."""

import argparse
import json
import logging
import math
import statistics
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import batched
from pathlib import Path
from subprocess import DEVNULL, Popen, TimeoutExpired
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

from bson import BSON
from coyote.application.dna.payloads import (
    _variant_case_af_value,
    _variant_review_order,
    variant_table_page,
)
from coyote.contracts.home import SamplePageWindow
from coyote.domain.selection import RecordField, select
from coyote_mongo.assay_access import finding_scope_queries
from coyote_mongo.index_management import inspect_indexes
from coyote_mongo.repositories.annotations import AnnotationsRepository
from coyote_mongo.repositories.samples import SampleRepository
from coyote_mongo.repositories.variants import VariantsRepository
from pymongo import MongoClient, monitoring
from pymongo.errors import OperationFailure
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern
from run_transaction_tests import start_replica


class CursorTraffic(monitoring.CommandListener):
    """Measure returned BSON document bytes on a separate untimed single-client pass."""

    def __init__(self):
        self.totals = Counter()

    def started(self, event):
        pass

    def failed(self, event):
        pass

    def succeeded(self, event):
        if event.command_name in {"find", "getMore"}:
            cursor = event.reply["cursor"]
            rows = cursor.get("firstBatch", cursor.get("nextBatch", []))
            self.totals[event.command_name] += 1
            self.totals["bson_row_bytes"] += sum(len(BSON.encode(row)) for row in rows)


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def provision_indexes(*repositories):
    """Use the installer's grouped index builds on the owned synthetic collections."""
    catalog = [(repo.get_collection().name, repo) for repo in repositories]
    inspect_indexes(
        SimpleNamespace(iter_repositories=lambda: catalog), include_security=False
    ).create_missing()


def plan_shape(node):
    """Collect plan stages and selected indexes without serializing filter values."""
    stages, indexes = set(), set()
    pending = [node]
    while pending:
        entry = pending.pop()
        if isinstance(entry, dict):
            if "stage" in entry:
                stages.add(entry["stage"])
            if "indexName" in entry:
                indexes.add(entry["indexName"])
            pending.extend(entry.values())
        elif isinstance(entry, list):
            pending.extend(entry)
    return {"stages": sorted(stages), "indexes": sorted(indexes)}


def document(index, samples):
    return {
        "_id": index,
        "SAMPLE_ID": str(index % samples),
        "genome_build": "GRCh38",
        "GT": [{"type": "case", "AF": ((index * 37) % 1009) / 1009}],
        "INFO": {"selected_CSQ": {"SYMBOL": "GENE"}, "synthetic_detail": "A" * 2048},
    }


def page(repository, method, sample="0", number=1):
    """Return the same ranked rows and exact count using either reader."""
    selector = select({RecordField.SAMPLE: sample})
    if method == "full":
        rows = sorted(repository.get_case_variants(selector), key=_variant_review_order)
        return rows[(number - 1) * 50 : number * 50], len(rows)
    rows, meta = variant_table_page(
        repository, selector, page=number, per_page=50, search_query="", sort_specs=[]
    )
    return rows, meta["total"]


def cold_engine_reads(uri, processes):
    """Restart only the replica owned by this invocation before each timed first read."""
    counters = ("pages read into cache", "bytes read into cache")
    results = {}
    expected = None
    for method in ("full", "projected"):
        previous = processes[-1]
        previous.terminate()
        previous.wait(timeout=60)
        processes.append(Popen(previous.args, stdout=DEVNULL, stderr=DEVNULL))
        with MongoClient(
            uri, readConcernLevel="majority", serverSelectionTimeoutMS=45000
        ) as client:
            client.admin.command("ping")
            # A freshly elected primary can accept ping before it has a committed
            # snapshot. Establish a commit point away from the measurement collection.
            client.synthetic_benchmark.readiness.with_options(
                write_concern=WriteConcern("majority", j=True)
            ).insert_one({"phase": method})
            col = client.synthetic_benchmark.variants
            repo = VariantsRepository(SimpleNamespace(variants_collection=col))
            before = client.admin.command("serverStatus")["wiredTiger"]["cache"]
            started = time.perf_counter()
            result = page(repo, method)
            elapsed = time.perf_counter() - started
            after = client.admin.command("serverStatus")["wiredTiger"]["cache"]
            if expected is not None and result != expected:
                raise RuntimeError("Cold readers returned different records or counts")
            expected = result
            results[method] = {
                "elapsed_ms": round(elapsed * 1000, 2),
                **{key: after[key] - before[key] for key in counters},
            }
    return results


def run_findings(uri, args):
    with MongoClient(uri, readConcernLevel="majority") as client:
        collection = client.synthetic_benchmark.variants
        seed_started = time.perf_counter()
        for batch in batched((document(i, args.samples) for i in range(args.observations)), 1000):
            collection.insert_many(batch)
        seeded = time.perf_counter()
        repo = VariantsRepository(SimpleNamespace(variants_collection=collection))
        provision_indexes(repo)
        provisioned = time.perf_counter()
        if page(repo, "full") != page(repo, "projected"):
            raise RuntimeError("The ranked page or exact match count differs between readers")
        explain = collection.database.command(
            "explain",
            {
                "find": "variants",
                "filter": {"SAMPLE_ID": "0"},
                "projection": {"GT.AF": 1, "GT.type": 1},
            },
            verbosity="executionStats",
        )
        stats = explain["executionStats"]
        planner = explain["queryPlanner"]
        sizes = collection.database.command("collStats", collection.name)
        result = {
            "seed_observations_per_second": round(args.observations / (seeded - seed_started), 2),
            "index_provision_seconds": round(provisioned - seeded, 3),
            "storage_bytes": sizes["storageSize"],
            "index_sizes_bytes": sizes["indexSizes"],
            "mongodb": client.server_info()["version"],
            "observations": args.observations,
            "samples": args.samples,
            "page_size": 50,
            "clients": args.clients,
            "repeats_per_method": args.repeats,
            "mixed_samples": args.mixed_samples,
            "plan": {
                **{
                    key: stats[key]
                    for key in (
                        "nReturned",
                        "totalDocsExamined",
                        "totalKeysExamined",
                        "executionTimeMillis",
                    )
                },
                "winning": plan_shape(planner["winningPlan"]),
                "rejected": [plan_shape(plan) for plan in planner.get("rejectedPlans", [])],
            },
        }
        traffic = CursorTraffic()
        with MongoClient(uri, event_listeners=[traffic]) as measured:
            measured.admin.command("ping")
            instrumented = VariantsRepository(
                SimpleNamespace(
                    variants_collection=measured.synthetic_benchmark.get_collection(
                        "variants", read_concern=ReadConcern("majority")
                    )
                )
            )
            for method in ("full", "projected"):
                traffic.totals.clear()
                page(instrumented, method)
                result[method] = dict(traffic.totals)
            traffic.totals.clear()
            page(instrumented, "projected")
            result["projected_repeat"] = dict(traffic.totals)

        def timed(method, gate, selection):
            if gate is not None:
                gate.wait(timeout=60)
            started = time.perf_counter()
            rows, total = page(repo, method, *selection)
            end = time.perf_counter()
            identity = (total, tuple(row["_id"] for row in rows)) if args.mixed_samples else None
            return started, end, identity

        def write_batch(rows, gate):
            gate.wait(timeout=60)
            started = time.perf_counter()
            collection.insert_many(rows)
            return started, time.perf_counter()

        # Alternate equal-sized batches after warming both paths. Instrumented client is closed.
        result["timings"] = {}
        next_id = args.observations
        sample_stride = max(1, args.samples // (max(args.clients) * args.repeats))
        for clients in args.clients:
            result["timings"][str(clients)] = {}
            with ThreadPoolExecutor(max_workers=clients + int(args.concurrent_ingest)) as pool:
                durations = {method: [] for method in ("full", "projected")}
                elapsed = Counter()
                write_ms = {method: [] for method in durations}
                overlapping = Counter()
                for repeat in range(args.repeats):
                    order = ("full", "projected") if repeat % 2 == 0 else ("projected", "full")
                    selections = [
                        (
                            str(((repeat * clients + i) * sample_stride) % args.samples),
                            1 + (repeat + i) % 2,
                        )
                        if args.mixed_samples
                        else ("0", 1)
                        for i in range(clients)
                    ]
                    reference = None
                    for method in order:
                        gate = None
                        writer = None
                        if args.concurrent_ingest:
                            gate = Barrier(clients + 1)
                            batch = [
                                {**document(i, args.samples), "SAMPLE_ID": "background-ingest"}
                                for i in range(next_id, next_id + 1000)
                            ]
                            next_id += len(batch)
                            writer = pool.submit(write_batch, batch, gate)
                        started = time.perf_counter()
                        reads = list(
                            pool.map(timed, [method] * clients, [gate] * clients, selections)
                        )
                        elapsed[method] += time.perf_counter() - started
                        durations[method].extend((end - begin) * 1000 for begin, end, _ in reads)
                        if args.mixed_samples:
                            pages = [identity for _, _, identity in reads]
                            if reference is not None and pages != reference:
                                raise RuntimeError(
                                    "Mixed-sample page identities or exact totals differ"
                                )
                            reference = pages
                        if writer is not None:
                            begin, end = writer.result()
                            write_ms[method].append((end - begin) * 1000)
                            if any(left < end and right > begin for left, right, _ in reads):
                                overlapping[method] += 1
            for method, values in durations.items():
                ordered = sorted(values)
                result["timings"][str(clients)][method] = dict(
                    p50_ms=round(statistics.median(ordered), 2),
                    p95_ms=round(ordered[math.ceil(0.95 * len(ordered)) - 1], 2),
                    p99_ms=round(ordered[math.ceil(0.99 * len(ordered)) - 1], 2),
                    pages_per_second=round(len(ordered) / elapsed[method], 2),
                )
                if args.concurrent_ingest:
                    result["timings"][str(clients)][method]["concurrent_ingest"] = {
                        "inserted": 1000 * len(write_ms[method]),
                        "batches_overlapping_a_page_read": overlapping[method],
                        "p50_batch_ms": round(statistics.median(write_ms[method]), 2),
                    }
        if args.concurrent_ingest and page(repo, "full") != page(repo, "projected"):
            raise RuntimeError("The page or exact match count differs after concurrent writes")
        return result


def run_worklist(uri, args):
    """Compare two full worklist pages with the combined table and tab-specific reads."""
    window = SamplePageWindow(sort="", offset=0, limit=25)
    scope = dict(user_assays=["panel"], user_envs=["production"], assay_access=None, search_str="")
    with MongoClient(uri) as client:
        samples = client.synthetic_benchmark.samples.with_options(
            read_concern=ReadConcern("majority")
        )
        documents = (
            {
                "name": f"synthetic-{i:06}",
                "time_added": i,
                "latest_report_on": i,
                "asp_id": "panel",
                "environment": "production",
                "ingest_status": "ready",
                "reported": i % 4 != 0,
                "data_counts": {"snvs": 4},
                "filters": {"fixture": "x" * 4096},
            }
            for i in range(args.samples)
        )
        for batch in batched(documents, 1000):
            samples.insert_many(batch)
        repo = SampleRepository(
            SimpleNamespace(
                samples_collection=samples, app=SimpleNamespace(logger=logging.getLogger(__name__))
            )
        )
        provision_indexes(repo)

        def single(result, reported):
            return repo.get_samples_page(
                **scope,
                report=reported,
                status="done" if reported else "live",
                result=result,
                sort=window.sort,
                limit=window.limit,
            )

        def combined():
            pages = repo.get_worklist_pages(**scope, live=window, reported=window)
            return [pages["live"], pages["reported"]]

        reads = {
            "full_pages": lambda: [single("full", False), single("full", True)],
            "classic": combined,
            "live_tab": lambda: [single("table", False)],
            "reported_count": lambda: [single("count", True)],
        }
        baseline = reads["full_pages"]()
        durations = {name: [] for name in reads}
        sizes = {}
        for trial in range(2 + args.repeats):
            for name in reads if trial % 2 == 0 else reversed(reads):
                started = time.perf_counter()
                pages = reads[name]()
                elapsed = (time.perf_counter() - started) * 1000
                expected = baseline[1:] if name == "reported_count" else baseline[: len(pages)]
                for page, reference in zip(pages, expected, strict=True):
                    ids = (
                        [row["_id"] for row in reference["items"]]
                        if name != "reported_count"
                        else []
                    )
                    if (
                        page["total"] != reference["total"]
                        or [row["_id"] for row in page["items"]] != ids
                    ):
                        raise ValueError(f"{name} returned different totals or page identities")
                sizes[name] = sum(len(BSON.encode(page)) for page in pages)
                if trial >= 2:
                    durations[name].append(elapsed)
        return {
            "samples": args.samples,
            "rows_per_page": window.limit,
            "warm_trials": args.repeats,
            "repository_result_bson_bytes": sizes,
            "median_ms": {
                name: round(statistics.median(values), 2) for name, values in durations.items()
            },
        }


def run_dashboard(uri, args):
    """Compare authorized sample aggregates and measure the installed classification reader."""
    origin = datetime(2026, 1, 1, tzinfo=UTC)
    grants = [
        {"asp_id": "panel-0", "environments": ["stage"]},
        {"asp_id": "panel-1", "environments": ["development"]},
    ]

    def samples():
        for i in range(args.samples):
            yield {
                "_id": i,
                "name": f"synthetic-{i}",
                "asp_id": f"panel-{i % 4}",
                "environment": "stage" if i // 4 % 2 else "development",
                "reported": bool(i % 3),
                "time_added": origin + timedelta(seconds=i),
            }

    def revisions():
        for i in range(args.revisions):
            row = {
                "_id": i,
                "namespace": "clinical" if i % 17 else "research",
                "variant": f"v{i // 5}",
                "diagnosis_id": f"d{(i // 5) % 7}",
                "time_created": origin + timedelta(days=i % 5),
                "class": i % 4 + 1,
            }
            if i % 12:
                row["asp_group"] = f"group{(i // 5) % 4}"
            yield row

    with MongoClient(uri) as client:
        db = client.synthetic_benchmark
        for collection, source in ((db.samples, samples()), (db.annotation, revisions())):
            for batch in batched(source, 1000):
                collection.insert_many(batch)
        sample_repo = SampleRepository(SimpleNamespace(samples_collection=db.samples))
        clinical = AnnotationsRepository(SimpleNamespace(annotations_collection=db.annotation))
        provision_indexes(sample_repo, clinical)

        def one_rollup():
            return sample_repo.get_dashboard_sample_rollup(assay_access=grants)

        def two_rollups():
            headline = one_rollup()
            scoped = sample_repo.get_dashboard_sample_rollup(
                asp_ids=[row["asp_id"] for row in grants], assay_access=grants
            )
            if headline != scoped:
                raise RuntimeError("The headline and scoped sample aggregates differ")
            return scoped

        methods = {
            "two_sample_aggregates": two_rollups,
            "one_sample_aggregate": one_rollup,
            "classification_history": clinical.get_dashboard_classification_stats,
        }
        expected = {name: method() for name, method in methods.items()}
        elapsed = {name: [] for name in methods}
        for repeat in range(args.repeats):
            for name in reversed(methods) if repeat % 2 else methods:
                started = time.perf_counter()
                result = methods[name]()
                elapsed[name].append((time.perf_counter() - started) * 1000)
                if result != expected[name]:
                    raise RuntimeError(f"Unstable dashboard result for {name}")
        return {
            "mongodb": client.server_info()["version"],
            "samples": args.samples,
            "visible_samples": expected["one_sample_aggregate"]["total_samples"],
            "revisions": args.revisions,
            "repeats_per_method": args.repeats,
            "p50_ms": {
                name: round(statistics.median(values), 2) for name, values in elapsed.items()
            },
        }


def run_scope(uri, args):
    """Check exact counts and command sizes for long, repeated historical sample names."""
    with MongoClient(uri) as client:
        db = client.synthetic_benchmark
        samples, reports = db.samples, db.reported_variants
        grants = [{"asp_id": "panel", "environments": ["testing"]}]
        expected = 0
        for batch in batched(range(args.samples), 1000):
            rows, snapshots = [], []
            for i in batch:
                allowed = i % 23 != 0
                name = f"synthetic-{i:08d}-" + "x" * 180
                rows.append(
                    {
                        "name": name,
                        "asp_id": "panel",
                        "environment": "testing" if allowed else "other",
                    }
                )
                if allowed and i % 100 == 1:
                    rows.append(dict(rows[-1]))
                if i % 7 == 0:
                    snapshots.append({"sample_name": name, "tier": 2})
                    expected += allowed
            samples.insert_many(rows)
            if snapshots:
                reports.insert_many(snapshots)
        reports.create_index("sample_name")
        samples.create_index([("asp_id", 1), ("environment", 1), ("name", 1)])
        old_started = time.perf_counter()
        try:
            names = samples.distinct("name", {"asp_id": "panel", "environment": "testing"})
            old_result = {"count": reports.count_documents({"sample_name": {"$in": names}})}
        except OperationFailure as exc:
            old_result = {"error_code": exc.code}
        old_result["seconds"] = round(time.perf_counter() - old_started, 3)
        started = time.perf_counter()
        count = batches = max_bytes = 0
        for match in finding_scope_queries(
            SimpleNamespace(samples_collection=samples), grants, "sample_name"
        ):
            count += reports.count_documents(match)
            max_bytes = max(max_bytes, len(BSON.encode(match)))
            batches += 1
        if count != expected or old_result.get("count", expected) != expected:
            raise RuntimeError("The authorized snapshot count is incorrect")
        return {
            "requested_samples": args.samples,
            "expected": expected,
            "old": old_result,
            "new": {
                "count": count,
                "batches": batches,
                "largest_filter_bytes": max_bytes,
                "seconds": round(time.perf_counter() - started, 3),
            },
        }


def run_rank_candidate(uri, args):
    """Test a proposed persisted AF index against the existing order on tied legacy observations."""
    with MongoClient(uri) as client:
        col = client.synthetic_benchmark.variants
        for batch in batched(range(args.observations), 1000):
            docs = []
            for i in batch:
                row = document(i, 1)
                row["_id"] = args.observations - i
                row["INFO"]["selected_CSQ"]["SYMBOL"] = f"GENE{i % 3}"
                af = (None, 0, "0.5", 0.75, "unknown")[i % 5]
                row["GT"] = [{"type": "control", "AF": 0.95}, {"type": "case", "AF": af}]
                row["experiment_case_af"] = _variant_case_af_value(row)
                docs.append(row)
            col.insert_many(docs)
        col.create_index("SAMPLE_ID")
        repo = VariantsRepository(SimpleNamespace(variants_collection=col))
        t = time.perf_counter()
        current, total = page(repo, "projected")
        current_seconds = time.perf_counter() - t
        t = time.perf_counter()
        name = col.create_index([("SAMPLE_ID", 1), ("experiment_case_af", -1), ("_id", 1)])
        build = time.perf_counter() - t
        t = time.perf_counter()
        candidate = list(
            col.find({"SAMPLE_ID": "0"})
            .sort([("experiment_case_af", -1), ("_id", 1)])
            .hint(name)
            .limit(50)
        )
        query_seconds = time.perf_counter() - t
        stats = col.database.command(
            "explain",
            {
                "find": col.name,
                "filter": {"SAMPLE_ID": "0"},
                "sort": {"experiment_case_af": -1, "_id": 1},
                "limit": 50,
                "hint": name,
            },
            verbosity="executionStats",
        )["executionStats"]
        return {
            "observations": total,
            "current_page_with_total_ms": round(current_seconds * 1000, 2),
            "candidate_page_without_total_ms": round(query_seconds * 1000, 2),
            "candidate_build_s": round(build, 3),
            "candidate_bytes": col.database.command("collStats", col.name)["indexSizes"][name],
            "candidate_examined": stats["totalDocsExamined"],
            "af_values_equal": [_variant_case_af_value(r) for r in current]
            == [_variant_case_af_value(r) for r in candidate],
            "row_ids_and_order_equal": [r["_id"] for r in current] == [r["_id"] for r in candidate],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="workload", required=True)
    findings = commands.add_parser("findings", help="Compare paginated observation readers")
    findings.add_argument("--observations", type=positive, default=20000)
    findings.add_argument("--samples", type=positive, default=4)
    findings.add_argument("--clients", nargs="+", type=positive, default=[1])
    findings.add_argument("--repeats", type=positive, default=10)
    findings.add_argument(
        "--mixed-samples",
        action="store_true",
        help="Rotate sample keys and page numbers for each client and verify both readers for every selection.",
    )
    findings.add_argument(
        "--concurrent-ingest",
        action="store_true",
        help="Insert 1,000 observations for a separate sample alongside every batch of readers.",
    )
    findings.add_argument(
        "--cold-engine-cache",
        action="store_true",
        help="Measure the first read after restarting the owned replica for each method.",
    )
    worklist = commands.add_parser(
        "worklist", help="Compare sample page reads, exact totals and returned BSON sizes"
    )
    worklist.add_argument("--samples", type=positive, default=12000)
    worklist.add_argument("--repeats", type=positive, default=8)
    dashboard = commands.add_parser(
        "dashboard", help="Measure authorized samples and classification history"
    )
    dashboard.add_argument("--samples", type=positive, default=100000)
    dashboard.add_argument("--revisions", type=positive, default=100000)
    dashboard.add_argument("--repeats", type=positive, default=6)
    scope = commands.add_parser(
        "scope", help="Exercise broad dashboard grants beyond the distinct response limit"
    )
    scope.add_argument("--samples", type=positive, default=100000)
    rank = commands.add_parser(
        "rank-candidate", help="Evaluate a synthetic persisted case-AF sort key"
    )
    rank.add_argument("--observations", type=positive, default=100000)
    args = parser.parse_args()
    if args.workload == "findings" and args.samples > args.observations:
        parser.error("--samples cannot exceed --observations")
    processes = []
    with tempfile.TemporaryDirectory(prefix="coyote-page-benchmark-") as directory:
        try:
            uri = start_replica(Path(directory) / "mongo", "bench-" + uuid4().hex[:8], processes)
            if args.workload == "worklist":
                result = run_worklist(uri, args)
            elif args.workload == "dashboard":
                result = run_dashboard(uri, args)
            elif args.workload == "scope":
                result = run_scope(uri, args)
            elif args.workload == "rank-candidate":
                result = run_rank_candidate(uri, args)
            else:
                result = run_findings(uri, args)
                if args.cold_engine_cache:
                    result["cold_engine"] = cold_engine_reads(uri, processes)
        finally:
            for process in processes:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except TimeoutExpired:
                    process.kill()
                    process.wait()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
