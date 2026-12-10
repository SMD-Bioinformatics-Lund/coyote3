# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Concurrent authenticated HTTP rounds for the installer's owned synthetic stack."""

import fcntl
import json
import math
import os
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import httpx
import yaml
from coyote_demo.deployment import DEMO_DATABASES

from deploy.installer.transport import api_client


@dataclass(frozen=True, slots=True)
class RequestMeasurement:
    route: str
    status: str
    valid: bool
    started: float
    finished: float
    edit_request_id: str | None


def _latencies(events: list[RequestMeasurement]) -> dict:
    """Summarize elapsed request times using nearest-rank percentiles, including errors."""
    timings = sorted((event.finished - event.started) * 1000 for event in events)
    return {
        "requests": len(events),
        "failed": sum(not event.valid for event in events),
        **{
            f"p{p}_ms": round(timings[math.ceil(len(timings) * p / 100) - 1], 1)
            for p in (50, 95, 99)
        },
    }


def _session(stack, base_url, username, password):
    client = stack.enter_context(
        api_client(base_url, timeout=90, transport=httpx.HTTPTransport(trust_env=False))
    )
    # All sessions originate at one loopback address. Honor the real shared IP limit
    # during setup. Timing starts only after all 100 independent sessions exist.
    deadline = time.monotonic() + 900
    while True:
        response = client.post(
            "auth/sessions", json={"username": username, "password": password, "provider": "local"}
        )
        if response.status_code != 429:
            break
        wait = max(1, int(response.headers.get("Retry-After", "1")))
        if time.monotonic() + wait > deadline:
            raise TimeoutError("Benchmark session setup exhausted its rate-limit retry budget")
        print(f"Session setup throttled; honoring Retry-After ({wait}s)", flush=True)
        time.sleep(wait)
    response.raise_for_status()
    body = response.json()
    if response.status_code != 201 or body["user"]["username"] != username:
        raise RuntimeError("Unexpected authenticated benchmark identity")
    client.headers.update({"Origin": base_url.rstrip("/"), "X-CSRF-Token": body["csrf_token"]})
    return client


def _archive(bundles, level, rows):
    """Expand a packaged training VCF into unique positions without carrying clinical input."""
    manifest = yaml.safe_load((bundles / "valid.yaml").read_text())
    manifest["name"] = f"DEMO_CAPACITY_{level}"
    output = BytesIO()
    with (
        zipfile.ZipFile(bundles / "data.zip") as source,
        zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for name in source.namelist():
            data = source.read(name)
            if name == manifest["vcf_files"]:
                header, records = [], []
                for line in data.splitlines(keepends=True):
                    (header if line.startswith(b"#") else records).append(line)
                template = next(row for row in records if b"\tPASS\t" in row).split(b"\t")
                with target.open(name, "w") as stream:
                    for line in header:
                        stream.write(line)
                    for index in range(rows):
                        template[1] = str(1_000_000 + level * rows + index).encode()
                        template[2] = f"fixture_{index}".encode()
                        stream.write(b"\t".join(template))
            else:
                target.writestr(name, data)
    return {
        "yaml_file": ("manifest.yaml", yaml.safe_dump(manifest)),
        "data_archive": ("data.zip", output.getvalue()),
    }


def _round(client, n, level, gate):
    dna = "samples/DEMO_STARTER_DNA"
    wgs = "samples/DEMO_BROWSER_WGS"
    route, sample = (
        ("cnvs", wgs),
        ("coverage", dna),
        ("translocations", wgs),
        ("fusions", "samples/DEMO_STARTER_RNA"),
    )[n % 4]
    rid = str(uuid4())
    actions = [
        ("sample", "GET", dna + "/metadata", {}, 200),
        (
            "snvs",
            "GET",
            dna + "/small-variants",
            {
                "params": {
                    "page": 1 + n % 2,
                    "per_page": 10,
                    "q": ["", "TP53", "CEBPA"][n % 3],
                    "sort": ["case_vaf:desc", "control_vaf:asc"][n % 2],
                }
            },
            200,
        ),
        (route, "GET", sample + "/" + route, {}, 200),
        (
            "comment",
            "POST",
            dna + "/comments",
            {
                "json": {"form_data": {"sample_comment": f"Synthetic load {level} {n}"}},
                "headers": {"X-Request-ID": rid},
            },
            201,
        ),
    ]
    actions.append(("refresh", "GET", dna + "/edit-context", {}, 200))
    if n % 25 == 0:
        actions.append(("pdf", "GET", dna + "/reports/dna/preview/pdf", {}, 200))
    gate.wait(timeout=45)
    events = []
    for operation, method, path, kwargs, expected in actions:
        start = time.perf_counter()
        request_id = None
        try:
            response = client.request(method, path, **kwargs)
            status = str(response.status_code)
            valid = response.status_code == expected
            if valid and operation == "pdf":
                valid = response.content.startswith(b"%PDF-") and response.headers.get(
                    "content-type", ""
                ).startswith("application/pdf")
            elif valid:
                body = response.json()
                valid = isinstance(body, dict) and not body.get("error")
                if operation == "refresh":
                    valid = valid and any(
                        row.get("text") == f"Synthetic load {level} {n}"
                        for row in body.get("comments", [])
                    )
                if operation == "snvs":
                    valid = valid and isinstance(body.get("variants"), list)
            if operation == "comment" and valid:
                request_id = response.headers.get("X-Request-ID")
                valid = bool(request_id)
        except (httpx.HTTPError, ValueError) as error:
            status, valid = type(error).__name__, False
        events.append(
            RequestMeasurement(operation, status, valid, start, time.perf_counter(), request_id)
        )
    return events


def measure(proof, bundles, runner, compose, scenario):
    """Run on a freshly verified demo project created by test-browser, with no external target option."""
    if proof["databases"] != DEMO_DATABASES or proof["project"] not in compose:
        raise ValueError("The workload requires the owned synthetic browser project")
    base_url = proof["baseURL"]
    if httpx.URL(base_url).host != "127.0.0.1":
        raise ValueError("The workload requires the owned loopback publication")

    def mongo(script):
        prefix = """const admin=db.getSiblingDB('admin');
        if(!admin.auth(process.env.MONGO_INITDB_ROOT_USERNAME,process.env.MONGO_INITDB_ROOT_PASSWORD).ok) throw Error('benchmark authentication failed');
        const app=db.getSiblingDB('coyote4_demo'), identity=db.getSiblingDB('coyote4_demo_identity'),
        cosmic=db.getSiblingDB('coyote4_demo_knowledgebase').cosmic_copy_number;"""
        return json.loads(
            runner.run(
                [
                    *compose,
                    "exec",
                    "-T",
                    "demo-mongo",
                    "mongosh",
                    "--quiet",
                    "--eval",
                    prefix + script,
                ],
                label="Measure owned synthetic workload",
                capture=True,
            )
        )

    def counter_snapshot():
        return mongo("""const state=admin.serverStatus(), result={};
            for(const cmd of ['find','getMore','aggregate','distinct','insert','update','delete','commitTransaction'])
                result[cmd]=Number(state.metrics.commands[cmd]?.total || 0);
            for(const key of ['bytes read into cache','pages read into cache','bytes written from cache'])
                result[key]=Number(state.wiredTiger.cache[key]);
            print(JSON.stringify(result));""")

    def build_index(gate):
        gate.wait(timeout=45)
        offset = time.perf_counter() - time.time()
        first, last = mongo(
            """const start=Date.now(); cosmic.createIndex({gene_symbol:1,chromosome:1,genome_start:1,genome_stop:1},
                {name:'gene_genomic_interval'}); print(JSON.stringify([start,Date.now()]));"""
        )
        return first / 1000 + offset, last / 1000 + offset

    def ingest(admin, payload, gate):
        gate.wait(timeout=45)
        start = time.perf_counter()
        accepted = admin.post("internal/ingest/sample-bundle/upload/async", files=payload)
        accepted.raise_for_status()
        task = accepted.json()["task_id"]
        while time.perf_counter() - start < 600:
            response = admin.get(f"internal/tasks/{task}")
            response.raise_for_status()
            body = response.json()
            if body["ready"]:
                return start, time.perf_counter(), bool(body["successful"])
            time.sleep(1)
        raise TimeoutError("Synthetic ingest failed to reach a terminal state")

    # Seed identical reference data in every isolated scenario, outside timed rounds.
    mongo("""if(cosmic.getDB().getCollectionInfos({name:cosmic.getName()}).length &&
            cosmic.getIndexes().some(x=>x.name==='gene_genomic_interval')) cosmic.dropIndex('gene_genomic_interval');
        for(let batch=0;batch<100;batch++){
        let docs=[];for(let i=0;i<5000;i++){let x=batch*5000+i;
        docs.push({gene_symbol:'G'+(x%103),chromosome:String(x%22+1),genome_start:x*10,genome_stop:x*10+250});} cosmic.insertMany(docs);}
        print('true');""")
    evidence = {
        "scenario": scenario,
        "cosmic_rows_seeded": 500000,
        "ingest_rows_per_round": 8000 if scenario != "analysts" else 0,
        "rounds": {},
        "passed": True,
    }
    with ExitStack() as stack:
        admin = _session(stack, base_url, proof["superuser"], proof["reviewPassword"])
        analysts = []
        for n in range(100):
            username = f"load.analyst{n:03d}"
            grants = [
                {"asp_id": assay, "environments": ["testing"]}
                for assay in ("demo-hematology-training", "demo-rna-training", "demo-tumwgs-hema")
            ]
            created = admin.post(
                "users",
                json={
                    "form_data": {
                        "username": username,
                        "email": username + "@example.test",
                        "firstname": "Synthetic",
                        "lastname": "Analyst",
                        "fullname": "Synthetic Analyst",
                        "job_title": "Load fixture",
                        "roles": ["user"],
                        "auth_type": ["local"],
                        "password": proof["reviewPassword"],
                        "must_change_password": False,
                        "is_active": True,
                        "assay_access": grants,
                    }
                },
            )
            created.raise_for_status()
            analysts.append(_session(stack, base_url, username, proof["reviewPassword"]))
        # Multiple fresh stacks may prepare users concurrently. Serialize the measured
        # phases across invocations in this checkout, releasing on process exit.
        directory_fd = os.open(Path(__file__).resolve().parents[2], os.O_RDONLY | os.O_DIRECTORY)
        stack.callback(os.close, directory_fd)
        fcntl.flock(directory_fd, fcntl.LOCK_EX)
        acknowledgements = {}
        for level in (1, 25, 50, 100):
            has_ingest, has_index = scenario != "analysts", scenario == "ingest-index"
            if has_index:
                mongo(
                    """if(cosmic.getIndexes().some(x=>x.name==='gene_genomic_interval')) cosmic.dropIndex('gene_genomic_interval');print('true');"""
                )
            before = counter_snapshot()
            gate = Barrier(level + int(has_ingest) + int(has_index))
            with ThreadPoolExecutor(max_workers=gate.parties) as pool:
                load = (
                    pool.submit(ingest, admin, _archive(bundles, level, 8000), gate)
                    if has_ingest
                    else None
                )
                index = pool.submit(build_index, gate) if has_index else None
                rounds = [
                    pool.submit(_round, client, n, level, gate)
                    for n, client in enumerate(analysts[:level])
                ]
                events = [event for run in rounds for event in run.result()]
                start, end = min(e.started for e in events), max(e.finished for e in events)
                result = {
                    "requests": len(events),
                    "elapsed_seconds": round(end - start, 3),
                    "requests_per_second": round(len(events) / (end - start), 2),
                    "failed_requests": sum(not e.valid for e in events),
                    "statuses": dict(Counter(e.status for e in events)),
                }
                after = counter_snapshot()
                result["database_deltas_during_analyst_wave"] = {
                    key: after[key] - value for key, value in before.items()
                }
                result["routes"] = {
                    name: _latencies([event for event in events if event.route == name])
                    for name in sorted({event.route for event in events})
                }
                result["routes"]["all"] = _latencies(events)
                if load:
                    first, last, ok = load.result()
                    result["ingest"] = {
                        "task_success": ok,
                        "elapsed_s": round(last - first, 2),
                        "overlap_s": round(max(0, min(last, end) - max(start, first)), 3),
                    }
                    actual = mongo(
                        f"const sample=app.samples.findOne({{name:'DEMO_CAPACITY_{level}'}},{{ingest_status:1}});"
                        "print(JSON.stringify({ready:sample?.ingest_status==='ready',observations:sample?app.variants.countDocuments({SAMPLE_ID:String(sample._id)}):0}));"
                    )
                    result["ingest"].update(actual)
                    evidence["passed"] &= (
                        ok
                        and actual["ready"]
                        and actual["observations"] == 8000
                        and result["ingest"]["overlap_s"] > 0
                    )
                if index:
                    first, last = index.result()
                    result["index_elapsed_s"] = round(last - first, 2)
                    result["index_present"] = mongo(
                        """print(JSON.stringify(cosmic.getIndexes().some(x=>x.name==='gene_genomic_interval')));"""
                    )
                    evidence["passed"] &= result["index_present"]
                    result["three_way_overlap_s"] = round(
                        max(
                            0,
                            min(last, end, load.result()[1]) - max(first, start, load.result()[0]),
                        ),
                        3,
                    )
                    evidence["passed"] &= result["three_way_overlap_s"] > 0
                acknowledgements.update(
                    (e.edit_request_id, e.finished) for e in events if e.edit_request_id
                )
                ids = [e.edit_request_id for e in events if e.edit_request_id]
                # Pending intent and forwarded events can coexist briefly. Read pending first.
                receipts = mongo(
                    "const ids="
                    + json.dumps(ids)
                    + """;
                    const match={'source.request_id':{$in:ids},'category':'database_mutation','source.collection':'sample_comments'};
                    const pending=app.audit_outbox.distinct('event.source.request_id',{'event.source.request_id':{$in:ids},'event.source.collection':'sample_comments'});
                    const landed=identity.audit_events.distinct('source.request_id',match);print(JSON.stringify({durable:new Set([...pending,...landed]).size,landed:landed.length,pending:pending.length}));"""
                )
                result["distinct_edit_receipts"] = receipts["durable"]
                result["landed_edit_receipts"] = receipts["landed"]
                result["pending_edit_receipts"] = receipts["pending"]
                evidence["passed"] &= (
                    not result["failed_requests"] and result["distinct_edit_receipts"] == level
                )
                evidence["rounds"][str(level)] = result
                print(
                    f"Capacity {scenario}, {level} analysts: {result['failed_requests']} failed requests, {result['distinct_edit_receipts']} durable edit receipts",
                    flush=True,
                )
        pending = set(acknowledgements)
        latency = []
        deadline = time.monotonic() + 180
        while pending:
            found = mongo(
                "const ids="
                + json.dumps(sorted(pending))
                + """;
                print(JSON.stringify(identity.audit_events.distinct('source.request_id',{
                    'source.request_id':{$in:ids},'category':'database_mutation','source.collection':'sample_comments'})));"""
            )
            observed = time.perf_counter()
            latency.extend(observed - acknowledgements[key] for key in found)
            pending.difference_update(found)
            if not pending or time.monotonic() >= deadline:
                break
            time.sleep(3)
        latency.sort()
        evidence["central_audit"] = {
            "acknowledged": len(acknowledgements),
            "observed": len(latency),
            "still_pending": len(pending),
            "p95_observation_upper_bound_s": round(latency[math.ceil(0.95 * len(latency)) - 1], 2)
            if latency
            else None,
        }
        evidence["passed"] &= not pending
    return evidence
