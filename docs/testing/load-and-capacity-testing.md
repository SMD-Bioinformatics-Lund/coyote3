# Load and capacity testing

Locust exercises Coyote4 over HTTP using synthetic users and records. Run it against
an isolated deployment through Nginx, including the application's URL prefix. It
does not connect directly to MongoDB, Redis, or external knowledgebase services.

The generator is optional and separate from the API runtime. Its Python dependency
is pinned in `requirements-load.txt`; its Compose service is enabled only by the
`loadtest` profile in `deploy/compose/docker-compose.loadtest.yml`.

## Prepare the target

> **Warning:** Never point this suite at a production deployment or a database
> containing clinical records. Nonproduction naming alone does not establish isolation.

Start with the [disposable deployment procedure](disposable-stack-validation.md).
Use dedicated application, identity, and BAM databases, Redis queues and cache,
storage, and local test accounts. Disable or mock external knowledgebase requests,
SMTP, and other outbound integrations. A shared knowledgebase may be read-only,
but its capacity must be included in the test plan and approved by its operator.

The generator checks `/api/v1/public/about` before authenticating each virtual user.
The environment, URL prefix, and three mutable database names must match the
configuration exactly. Production and unrecognized environments are rejected.
These checks cannot establish whether the target's storage or database contents
are synthetic; the operator must verify that separately.

Use the same TLS and proxy setup as the intended deployment. Certificate validation
is enabled. For a private CA, supply `ca_bundle` in the configuration; there is no
insecure TLS option. Redirects are rejected instead of forwarding credentials to a
different URL. HTTP is intended only for an isolated local test network.

## Configure the generator

Run from the repository root:

```bash
mkdir -p .coyote4_load load-results
chmod 700 .coyote4_load load-results
cp tests/load/config.example.json .coyote4_load/config.json
cp tests/load/fixtures.example.json .coyote4_load/fixtures.example.json
```

Edit the private configuration and replace example identifiers with records from
the synthetic deployment. Example finding and rule-version identifiers are
placeholders, not bootstrap records guaranteed to exist.

| Configuration | Meaning |
| --- | --- |
| `target_url` | Exact public base URL, including `SCRIPT_NAME`, without `/api/v1`. |
| `environment` | Exact nonproduction environment returned by the target. |
| `databases` | Exact `primary`, `identity`, and `bam_service` database names. |
| `synthetic_data` | Must be `true`: the operator has verified synthetic target data. |
| `external_lookups_disabled` | Must be `true`: outbound integrations are disabled or mocked. |
| `fixtures_file` | Synthetic fixture JSON path, relative to the configuration file. |
| `allow_writes` | Defaults to `false`; required for comments and ingest. |
| `ca_bundle` | Optional trusted PEM CA path, relative to the configuration file. |
| `request_timeout_seconds` | HTTP request timeout; default 10 seconds. |
| `think_time_seconds` | Minimum and maximum delay between workflows; default `[1, 3]`. |
| `poll_interval_seconds` | Ingest status interval; default 1 second. |
| `poll_timeout_seconds` | Overall ingest polling budget; default 60 seconds. |
| `max_poll_attempts` | Maximum status requests per ingest; default 60. |

Create `.coyote4_load/credentials.json` privately with this structure, supplying a
password set only on the synthetic target:

```json
{
  "accounts": [
    {
      "username": "synthetic.reviewer",
      "password": "REPLACE_WITH_TEST_ACCOUNT_PASSWORD",
      "provider": "local",
      "workflows": ["browsing", "findings", "dashboard"]
    }
  ]
}
```

```bash
chmod 600 .coyote4_load/*.json
```

Each virtual user has its own cookie session, logs in once, sends `X-CSRF-Token`
where applicable, and logs out when it stops. Accounts are assigned in rotation.
Provide enough separate accounts to represent concurrent users without accidentally
benchmarking per-account session limits. Use existing roles and permissions; denied
requests count as failures rather than being skipped. LDAP credentials are not supported.

Only explicit fixture identifiers are used for detail requests. List responses do
not become a source of further sample IDs. Use separate personas for ordinary
reviewers and privileged workflows. The fixture manifest is versioned independently
of application records and is validated before requests begin.

### Workflows and fixtures

| Workflow | Requests | Required fixtures |
| --- | --- | --- |
| `browsing` | Search the sample list for a configured synthetic sample. | `samples[].sample_id` |
| `findings` | Read small-variant list and one explicit variant detail. | Sample IDs and nonempty `finding_ids` per sample. |
| `dashboard` | Read the sample dashboard metric. | None. |
| `genes` | Read gene information. | `gene_symbols` |
| `reports` | Read the saved-report list. | None; target contains synthetic reports only. |
| `report_preview` | Render a sample's report preview without saving. | Sample IDs and `report_type` (`dna` or `rna`). |
| `rule_testing` | Evaluate one rule version against its configured sample without saving. | `rule_tests[]` pairs of `sample_id` and `rule_version_id`. |
| `comments` | Add a fixed synthetic sample comment. | Sample IDs; `allow_writes: true`. |
| `ingest` | Submit a unique synthetic sample with biomarker input and await terminal status. | `ingest_sample_template`; `allow_writes: true`; synthetic file mounted on the target. |

The default persona selects `browsing`, `findings`, and `dashboard`. Selection is
weighted: browsing and findings each have weight 5, dashboard and genes each 2,
and the other workflows each 1. Weights apply only within that account's selected
workflows. For distinct workload proportions, use separate accounts with a single
workflow and control their count.

Rule-test pairs must belong to matching assays and diagnoses. Ingest requires a
dedicated synthetic ASP with `expected_files: ["biomarkers"]` and
`required_files: ["biomarkers"]`, and a matching ASPC with
`analysis_types: ["MSI"]`. The bootstrap `assay_1`
requires VCF input and cannot run this biomarker-only workload.
Create the synthetic configuration through the normal admin workflow; the generator
does not create or weaken assay requirements. The sample's environment
is an assay-configuration scope, separate from the server's runtime environment;
its value must match that synthetic ASPC. Ingest generates unique `load_` sample
and case names and never requests replacement of existing data. Comments and
ingested samples remain in the disposable target until operator cleanup.

The example uses `asp_id: load_assay`, sample environment `testing`, and the fixed
input `/load/synthetic/msi.json`. The tiny source file is supplied under
`tests/load/synthetic/`. The suite rejects other ingest file paths, rather than
allowing a fixture to name clinical files. For Docker targets, add this to the
disposable application's private Compose storage override, not the generator's
Compose file:

```yaml
services:
  api:
    volumes:
      - type: bind
        source: ${COYOTE4_LOAD_SYNTHETIC_ROOT:?Set the synthetic fixture directory}
        target: /load/synthetic
        read_only: true
        bind:
          create_host_path: false
  worker:
    volumes:
      - type: bind
        source: ${COYOTE4_LOAD_SYNTHETIC_ROOT:?Set the synthetic fixture directory}
        target: /load/synthetic
        read_only: true
        bind:
          create_host_path: false
```

Run `export COYOTE4_LOAD_SYNTHETIC_ROOT="$PWD/tests/load/synthetic"` before recreating
the disposable API and worker with that override. Both services must be able to
read the file at its container path. This variable is used only by the example
override. The generator sends JSON; it does not upload the file or configure mounts.
For a non-container target, provision the same synthetic file at the fixed path.
Read-only workloads do not need this mount or an ingest assay.

The [concurrent analyst benchmark](#concurrent-analysts-bulk-ingestion-and-cosmic-index-maintenance)
adds CNV, fusion, translocation, coverage, PDF rendering and VCF ingestion to the
HTTP workflows exercised by the Locust generator.

## Run locally

Use a separate virtual environment. Locust's networking runtime must not be added
to the API's interpreter or imported into backend pytest collection.

```bash
.venv/bin/python -m venv .venv-load
.venv-load/bin/python -m pip install -r requirements-load.txt
.venv-load/bin/python tests/load/smoke_test.py
export COYOTE4_LOAD_CONFIG="$PWD/.coyote4_load/config.json"
export COYOTE4_LOAD_CREDENTIALS="$PWD/.coyote4_load/credentials.json"
.venv-load/bin/locust -f tests/load/locustfile.py --web-host 127.0.0.1
```

Open `http://127.0.0.1:8089`. Start with one user and verify every workflow before
increasing concurrency. The web UI's host field must agree with the pinned URL.

For a bounded run, after validating the target and permissions:

```bash
.venv-load/bin/locust -f tests/load/locustfile.py --headless --users 5 --spawn-rate 1 --run-time 2m --stop-timeout 15 --csv load-results/run --csv-full-history --html load-results/report.html
```

This is an initial exercise, not a recommended production capacity or acceptance
threshold. Choose a new output prefix for every run so evidence is not overwritten.

## Run with Docker

The standalone Compose file starts only the generator. It does not start or modify
the target application's databases, workers, or proxy. Set the network to the
existing isolated application's network and make the private `target_url`
resolvable from inside the generator container. Container `localhost` is not the host.

```bash
export COYOTE4_LOAD_NETWORK=coyote4-loadtest-net
export COYOTE4_LOAD_UID="$(id -u)"
export COYOTE4_LOAD_GID="$(id -g)"
docker compose --env-file deploy/env/example.loadtest.env -f deploy/compose/docker-compose.loadtest.yml --profile loadtest config --quiet
docker compose --env-file deploy/env/example.loadtest.env -f deploy/compose/docker-compose.loadtest.yml --profile loadtest up loadtest
```

Replace the example network with the target's actual isolated network before running.
The service publishes its UI only on `127.0.0.1:8089`. It mounts the test code and
private configuration read-only and writes results to `load-results/`. UID/GID must
match the owner of those host directories. Custom CA files must be inside the mounted
private directory when using Compose. No application environment file or database
credentials are passed to Locust.

### Load-generator environment reference

`deploy/env/example.loadtest.env` configures the standalone generator, not the
application. Every setting below is consumed by `docker-compose.loadtest.yml`.

| Variable | Default | Purpose |
| --- | --- | --- |
| `COYOTE4_LOAD_NETWORK` | `coyote4-loadtest-net` | Existing isolated target network to join; Compose does not create it. |
| `COYOTE4_LOAD_PORT` | `8089` | Host web-UI port, bound to loopback only. |
| `COYOTE4_LOAD_UID` | `1000` | Container UID; match the private input and output directory owner. |
| `COYOTE4_LOAD_GID` | `1000` | Container GID for directory access. |
| `COYOTE4_LOAD_PRIVATE_DIR` | `../../.coyote4_load` | Read-only configuration and credential directory. Relative paths resolve from `deploy/compose`. |
| `COYOTE4_LOAD_RESULTS_DIR` | `../../load-results` | Writable results directory; relative paths resolve from `deploy/compose`. |
| `COYOTE4_LOAD_MEM_LIMIT` | `512m` | Container memory limit. |
| `COYOTE4_LOAD_CPU_LIMIT` | `1.0` | Container CPU limit. |

Create both directories before starting the generator. Targets, synthetic-account
credentials, workload choices, and acceptance limits belong in its private JSON
configuration, not these deployment variables.

```bash
docker compose --env-file deploy/env/example.loadtest.env -f deploy/compose/docker-compose.loadtest.yml --profile loadtest down
```

Stopping the generator does not cancel already queued ingest jobs or remove test data.
Wait for workers to finish before tearing down the disposable target.

## Repository benchmarks

This runner starts its own loopback MongoDB replica set, seeds the selected synthetic workload, builds the repository indexes and removes its temporary database when finished. Its CLI accepts synthetic workload options and has no target URI. Use a disposable machine with enough free space and an installed `mongod`.

### Small-variant pages

Run from the repository root:

```bash
mkdir -p .cache/db-performance
TMPDIR="$PWD/.cache/db-performance" .venv/bin/python scripts/quality/benchmark_database_reads.py findings \
  --observations 1000000 --samples 500 --clients 1 5 10 25 50 --repeats 10
```

One local run on MongoDB 8.0.26 and Python 3.14.7 compared the first 50 AF-ranked observations for the same synthetic sample, with 2,000 matching observations and a 2 KiB repeated synthetic detail field per observation. The fixture compresses readily. Its collection and index sizes cannot be extrapolated to a clinical WGS archive. Both paths were warmed and returned the same full records, order and count. Each reader performed ten batches at each concurrency, alternating which reader ran first. Times are milliseconds. Small batches give coarse tail estimates.

| Concurrent readers | Full records p50 / p95 / p99 | Projected ranking p50 / p95 / p99 | Full → projected pages/s |
| ---: | ---: | ---: | ---: |
| 1 | 15.57 / 33.93 / 33.93 | 10.04 / 11.82 / 11.82 | 56.10 → 94.18 |
| 5 | 46.31 / 73.90 / 115.60 | 29.27 / 48.68 / 49.34 | 78.30 → 154.38 |
| 10 | 74.07 / 123.17 / 140.20 | 52.26 / 57.58 / 58.53 | 87.91 → 176.00 |
| 25 | 180.99 / 346.15 / 462.34 | 125.82 / 162.65 / 165.24 | 77.23 → 159.28 |
| 50 | 352.72 / 628.74 / 909.31 | 249.54 / 308.68 / 330.70 | 78.13 → 160.80 |

A separate untimed pass counted BSON row bytes returned by `find` and `getMore`: 4,436,000 before and 226,900 after (94.9% fewer). The projected path issues a second `find` to hydrate the page. Its ranking query still examined 2,000 keys and documents. This measures client-facing data volume before wire compression. It does not measure storage-device reads, end-to-end HTTP latency, full clinical enrichment or cold-cache WGS performance.

The runner includes winning and rejected plan stages and index names without recording predicate values. In a separate 10,000-observation example with 2,000 matches, MongoDB selected `sample_id_1`, fetched the 2,000 documents and applied the projection. It also considered the compound sample/consequence index. The winning plan illustrates why reducing transferred bytes can leave the number of fetched documents unchanged.

The runner provisions missing indexes together per collection using the installer's index planner. It reports seeding throughput before the secondary indexes exist and the subsequent index provisioning time separately. A one-million-observation run seeded 66,597 observations/s, built the declared indexes in 5.62 s and used 142 MB of collection storage plus 60 MB of indexes. The original size comparisons used the same index definitions built individually before timing reads. Bulk-insert throughput on a compressed synthetic fixture is a different measurement from sustained clinical ingestion.

Repeat the same command with `--concurrent-ingest` to overlap each reader group with a single acknowledged bulk insert of 1,000 observations for a different synthetic sample. The output includes completed writes, median batch latency and the number of batches whose execution actually overlapped a page read. The runner compares the final page and exact count after all writes finish. These direct MongoDB inserts measure contention in the same indexed collection. Use the Locust ingest workflow for end-to-end validation, parsing, audit and worker timings.

On two fresh one-million-observation replicas, all 100 write batches overlapped readers. All 100,000 inserts completed and the final pages matched. At 50 concurrent readers, full/projected p95 was 614/334 ms for reads alone and 662/365 ms during inserts. Projected throughput was 150 and 142 pages/s respectively. Both runs shared the host with a separate synthetic dataset being seeded; the figures describe relative reader performance under those conditions.

A second run kept one million observations and used `--samples 10 --clients 1 --repeats 10`, giving the selected case 100,000 matches. Returned BSON row bytes fell from 221,800,000 to 5,910,900. Median page time fell from 803 to 324 ms, and p95 from 961 to 336 ms. The candidate query still examined 100,000 keys and documents. This case illustrates the remaining cost of exact application-side ranking.

Increasing the collection to ten million observations with 100,000 distinct sample keys exposed a small-panel regression. Only 100 observations matched each sample. The original full reader needed one find, and projected ranking and hydration needed two. Returned bytes fell from 221,800 to 116,700, but p95 increased from 1.45 to 1.85 ms at one reader and from 51.46 to 86.31 ms at 50 readers.

The revised reader uses the first AF-ranked request to learn whether the selection is small. A second ten-million-observation run verified two finds and 116,700 bytes on the first visit, then one find and 221,800 bytes on repeated visits. Both readers returned identical rows and counts. In this repeat the full reference and revised reader measured 1.19 and 1.39 ms p95 at one client, and 37.54 and 40.57 ms at 50 clients. Compare timings within each run. A new process or selection incurs the initial two-read cost. An older hint can influence which query runs first, but the result always comes from a fresh database read.

The largest run used `--observations 100000000 --samples 100000 --clients 1 5 10 25 50 --repeats 10` on MongoDB 8.0.26. Each sample key had 1,000 observations. The first 50 rows and exact count matched. The candidate query examined 1,000 keys and documents and returned 1,000 candidates. Per page, the full reader returned 2,218,000 BSON bytes in one find and one getMore. The projected reader returned 168,900 bytes in two finds and one getMore, a 92.4% reduction. MongoDB reported 15.83 GB collection storage and 7.08 GB of indexes including the primary key. These sizes apply to the compressible synthetic fixture.

| Concurrent readers | Full p50 / p95 / p99 (ms) | Projected p50 / p95 / p99 (ms) | Full → projected pages/s |
| ---: | ---: | ---: | ---: |
| 1 | 9.00 / 10.48 / 10.48 | 7.29 / 15.70 / 15.70 | 99.90 → 119.29 |
| 5 | 20.03 / 969.38 / 976.71 | 16.50 / 18.87 / 21.09 | 40.47 → 268.14 |
| 10 | 35.29 / 59.13 / 73.96 | 29.41 / 34.73 / 35.33 | 172.04 → 276.71 |
| 25 | 81.47 / 135.84 / 154.99 | 79.81 / 105.40 / 112.32 | 170.52 → 250.30 |
| 50 | 152.82 / 264.55 / 281.67 | 148.12 / 196.93 / 202.68 | 171.54 → 253.77 |

These are repeated warm reads of **one** sample. Single-reader p95 increased by 5.22 ms. The five-reader full-record run included a large tail spike of unknown cause. The benchmark removed the disposable replica and data after recording the results.

Use `--mixed-samples` to spread concurrent requests across sample keys and alternate between the first and second page. Each request compares the exact total and ordered row IDs from the two readers. On one million observations, 500 sample keys, six repeats and 1/5/10/25/50 clients, all 546 comparisons matched. At 50 clients p95 fell from 869 to 580 ms and throughput grew from 55 to 108 pages/s. At five clients p95 rose from 85 to 98 ms. These timings include contention from independent disposable stacks starting on the same host. Neither dataset density nor working-set locality is interchangeable with the 100-million-observation single-sample experiment.

The same six-repeat mixed workload also ran on 50 million observations across 100,000 sample keys, with 500 matches per sample. All 546 page comparisons matched. The reference page transferred 1,109,000 BSON row bytes before and 139,900 after. At 50 clients, throughput rose from 265.5 to 295.9 pages/s while p95 rose from 171 to 183 ms. At one client p95 rose from 17 to 41 ms and at 25 clients from 93 to 149 ms. The reduced transfer volume does not guarantee a lower tail latency when switching between samples. These measurements do not justify a universal threshold for switching readers on remote deployments.

A separate correctness regression interleaves 96 combinations on one repository with up to 12 concurrent requests: two samples, two AF thresholds, three searches, two sort directions, two page numbers and two page sizes. It compares every returned row and exact count with the synthetic source records. Dashboard tests exercise two reviewers with the same assays and environments paired differently, and frontend tests cover a superseded search returning late. These checks cover isolation and parameter changes. Mixed-user HTTP latency remains a separate load measurement.

Add `--cold-engine-cache` to restart the runner-owned replica before the first full read and again before the first projected read. A journaled majority write in a separate synthetic collection establishes a committed snapshot before timing begins. The JSON includes elapsed milliseconds, pages and bytes read into WiredTiger, collection storage bytes and per-index sizes. The filesystem cache can remain warm across restarts. These node-level counters can include MongoDB background work.

On the one-million-observation, 500-sample dataset, the first full read brought 2,934 pages (247.0 MB) into WiredTiger. The projected reader brought in 2,993 pages (247.9 MB). First-read times were 119 and 113 ms in that order. An earlier pair recorded similar cache reads but substantially more variable startup timings. Projection substantially reduced returned BSON while leaving engine reads essentially unchanged. These measurements establish neither cold-device latency nor a reduction in physical disk reads.

Use `--observations` and `--samples` to vary total observations **and per-sample cardinality**. A million evenly distributed observations exercise a different workload from a single WGS case containing a million observations. Repeat against sparse and highly recurrent identities and with ingestion running. Use an independently provisioned, fresh synthetic instance and document the cache state for cold comparisons. Never clear shared host caches. The [idle comparison procedure](../operations/database-workloads.md#measuring-active-and-idle-work) covers intervals without users.

### Dashboard rollups

```bash
mkdir -p .cache/db-performance
TMPDIR="$PWD/.cache/db-performance" .venv/bin/python scripts/quality/benchmark_database_reads.py dashboard \
  --samples 100000 --revisions 100000 --repeats 6
```

This workload creates sample documents across four assays and two environments. It compares the previous two sample aggregates with one aggregate under the same paired grants. Both include the exact totals, categories and most recent samples. A separate history workload exercises the installed classification reader with five revisions per variant and synthetic assay and diagnosis assignments. The JSON reports matching samples and warm medians. To compare classification implementations, run the same workload with each revision's Mongo adapter installed.

On MongoDB 8.0.26, the grants admitted 25,000 of 100,000 samples. Across six alternating warm runs the two sample aggregates took 130 ms median, and the single aggregate took 65 ms. The classification rollup took 125 ms median. A separate synthetic replica was ingesting data on the same host during this run. These figures measure repository operations and exclude HTTP, authentication and Redis.

### Large authorization scopes and case-AF index evaluation

Run either diagnostic on a newly generated local replica. Both commands create and remove their own data.

```bash
TMPDIR="$PWD/.cache/db-performance" .venv/bin/python scripts/quality/benchmark_database_reads.py scope --samples 100000
TMPDIR="$PWD/.cache/db-performance" .venv/bin/python scripts/quality/benchmark_database_reads.py rank-candidate --observations 100000
```

With 100,000 synthetic long sample names, repeated historical names and two environments, the former distinct query failed with MongoDB code 17217. The bounded reader counted all 13,664 authorized snapshots in 192 predicates. The largest encoded predicate was 104,423 bytes. The local run took 0.51 seconds. A separate replica test changes every finding between two batches and checks the in-flight and subsequent majority-read counts.

A synthetic compound index on sample ID, derived case AF and document ID examined only 50 documents and occupied 1,142,784 bytes on 100,000 observations. The candidate returned the same allele frequencies but different document IDs at tied values. The experiment included control genotypes, nulls, numeric strings and nonnumeric AF. The existing exact reader remains in use. The benchmark reports candidate page lookup separately from the existing lookup with its exact total. Their latency values measure different operations.

## Idle services benchmark

The browser acceptance runner can take an idle measurement after the owned synthetic stack starts and before opening a browser:

```bash
./install.sh test-browser --idle-seconds 180 --output .cache/idle-validation
```

Choose a new output directory. The API, ingest and maintenance workers, Beat, Redis, MongoDB and frontend run during the window. The demo disables the filesystem ingest watch and has no separate operator monitor. `idle.json` contains elapsed seconds and database-wide command and cache-counter deltas. The `resources_before` and `resources_after` snapshots bracket that window. They include Redis command, hit and miss counters, plus each owned container's Docker-reported CPU percentage, memory usage and cumulative block I/O. CPU and memory are point samples. Block I/O values use Docker's rounded display units and depend on host accounting. Redis totals include health checks and the diagnostic commands. Browser acceptance and disposal then run normally. Use a longer interval to include less frequent jobs. Compare windows at identical settings and explain startup backlog or periodic recovery activity before attributing extra reads to a change. For an independently hosted database with an approved diagnostics account, use the [capacity command](../operations/database-workloads.md#measuring-active-and-idle-work).

To include both hourly checkpoint export and the daily retention operation, run:

```bash
./install.sh test-browser --idle-seconds 3700 --schedule-retention --output .cache/idle-scheduled
```

The benchmark schedules retention on the owned Beat service and gives its maintenance worker a temporary checkpoint archive. The runner checks worker outcomes for both an exported checkpoint and a completed retention run. Disabled, failed and unconfigured operations fail this check. The archive is discarded with the test stack.

Three fresh local demo replica sets ran the same seeded bootstrap and service profile. Each observation began after startup and ended before browser traffic. The intermediate run kept the original one-second change-stream wait. The final run used five seconds.

| Database command or counter | Baseline `bc0dfe9e` | On-demand dashboard and shared cursor reads | With five-second stream wait |
| --- | ---: | ---: | ---: |
| Elapsed seconds | 180.54 | 180.51 | 180.45 |
| `find` | 257 | 188 | 188 |
| `aggregate` | 57 | 12 | 12 |
| `distinct` | 5 | 0 | 0 |
| `getMore` | 902 | 903 | 183 |
| `insert` / `update` / `delete` | 31 / 30 / 27 | 31 / 30 / 27 | 31 / 30 / 27 |
| Measured data commands per minute | 435.0 | 395.9 | 156.6 |
| WiredTiger pages read into cache | 0 | 0 | 0 |

Each column is one observation. A repeat with the one-pass classification rollup measured 157.6 commands per minute, including 187 `getMore` commands in 180.87 seconds. The synthetic workload was warm and small. The stream wait reduced empty cursor replies; a separate replica test delivered a committed inbox insert during the wait. The observed writes include scheduled service activity after bootstrap. Hourly and daily jobs, physical device I/O and longer-running backlog recovery require separate measurements.

A separate 600.48-second run recorded 123.3 selected MongoDB commands per minute, including 603 `getMore` commands over the entire interval. WiredTiger reported 12 pages and 4,436 bytes read into cache. Across the bracketing resource snapshots, Redis recorded 4,609 commands, 154 keyspace hits and 118 misses. Docker's cumulative block I/O display for the MongoDB container rose by approximately 20.7 MB read and 48.9 MB written. That container also runs health checks and the diagnostic client. These counters have different scopes. This run establishes a local ten-minute baseline; it cannot identify the cause of reads on a shared database host.

These intervals precede the change to defer the error-email monitor's recipient lookup. Its queue regression verifies zero lookups while empty or waiting for the next retry, and a fresh lookup for due mail. The table does not include that additional saving.

A fresh 180.46-second run with the bounded audit replay budget recorded 156.6 selected commands/minute, including 188 finds, 183 getMores and zero WiredTiger pages read. This matched the earlier five-second-stream run at the precision shown, while the ingestion test exercised the larger backlog budget.

An initial 3,700.67-second idle observation recorded 111.5 selected data commands/minute and 60,995 bytes read into WiredTiger. Both scheduled tasks were dispatched. Checkpoint export returned `not_configured`, and daily retention raised `Audit stores require their dedicated repository`. This was a failed maintenance run. The dedicated retention path and the benchmark's temporary archive address the two conditions independently.

On the fresh verification stack at 21:00 UTC, the scheduled worker verified and exported one synthetic chain in 38 ms. Daily retention completed in 28 ms with zero expired records. A separate authentication-enabled replica test removed an expired operational event and kept the cutoff-boundary record and retained audit chain. The idle stack had a short synthetic history and no deletion backlog. Its job durations cannot predict those of a large production archive.

The verification interval lasted 3,700.40 seconds and recorded 6,870 selected database commands, or 111.4/minute. This included 2,818 finds, 3,698 getMores and 248 aggregates. WiredTiger read 165 pages (60,280 bytes) into cache and wrote 407,959,365 bytes from cache. The Redis server processed 28,211 commands including health checks and diagnostics. These are service-wide counters on the disposable stack. The separate short interval above measures the final backlog replay budget.

## Interpret results

Record the application commit, configuration, synthetic dataset size, index state,
worker concurrency, database topology, hardware, and scenario mix with each run.
Measure cold-cache and warmed-cache runs separately; clear only the disposable
environment's cache when preparing a cold-cache run.

Track p50, p95, p99, throughput, concurrency, error rate, and HTTP 429 responses.
Correlate them with API CPU and memory, MongoDB query latency and connection pools,
Redis latency, worker utilization, and queue depth. A saturated generator is not
evidence that the API has reached capacity.

HTTP 202 records submission acceptance only. The ingest workflow polls a fixed
task-status route with bounded attempts and time, validates the terminal result,
and records `WORKFLOW ingest/terminal` separately. A Celery `SUCCESS` containing
a failed application result is a failure. This small synthetic biomarker ingest
exercises dispatch, parsing, and persistence; it does not measure VCF parsing, archive extraction,
coverage imports, or large-file throughput.

Request names use route templates rather than sample IDs. Reports and logs remain
private operational artifacts and must not be committed. Keep unexpected HTTP
statuses, malformed JSON, authorization failures, and rate limiting visible; do not
raise production limits to hide failures in the test.

Define performance thresholds before the run from expected center workloads.
Locust's error exit status is not a latency service-level objective. A passing
synthetic smoke test proves the generator can run, not that Coyote4 has passed
capacity, recovery, browser, security, or clinical acceptance.

### Concurrent analysts, bulk ingestion and COSMIC index maintenance

The disposable browser runner provisions a new replica, completes browser acceptance and signs in 100 distinct scoped analyst accounts. The default login limiter remains active. All sessions originate at one loopback address, so setup honors `Retry-After`. The timer starts after setup. Run each profile with a **new output directory**.

```bash
./install.sh test-browser --capacity-scenario analysts --output .cache/capacity-analysts
./install.sh test-browser --capacity-scenario ingest --output .cache/capacity-ingest
./install.sh test-browser --capacity-scenario ingest-index --output .cache/capacity-ingest-index
```

Each wave starts 1, 25, 50 or 100 analysts together. Each reads sample metadata and a parameterized SNV page, opens a CNV, coverage, translocation or RNA fusion view, saves a comment and immediately checks the edit through a fresh request. Every 25th analyst also renders a PDF. Each wave is a synchronized burst with one edit per analyst. The API, its authorization checks and Celery operate normally. A checkout lock serializes the measured waves when multiple local stacks prepare fixtures at once.

Each profile starts from the same training fixtures with 500,000 synthetic COSMIC intervals. In the ingestion profiles one Relay upload per wave adds 8,000 unique VCF positions with paired genotypes. The overlap calculation uses the upload-to-task-completion interval. The index profile rebuilds the declared COSMIC gene/interval key on the disposable collection and records the actual server-side build interval. The interval can include VCF parsing and queued time. It does not isolate time inside the MongoDB writer transaction.

`capacity.json` reports per-route latency percentiles, HTTP and validation failures, elapsed time, throughput, selected server command and WiredTiger counter deltas, writer completion and observed overlap. Audit checks correlate each acknowledged edit's request ID with durable outbox or central audit evidence. The central-delivery check waits up to three minutes after the final wave. Its observed time includes the time before polling began. Retain the output with the source revision, image identities and resource cleanup from `run.json`. Set site-specific tail-latency thresholds and run a sustained representative workload before using these measurements for capacity planning.

On 2026-12-10, three fresh local stacks used one API process, one ingest worker and one maintenance worker each. Each profile completed all 25 browser checks before measurement. The measurements below are HTTP **p95 in seconds / requests per second**. Each table entry represents one measured wave on the corrected worker. Other test setup shared the host for portions of the experiment. The six-request single-user wave includes one PDF, which determines its p95.

Earlier attempts stopped before measurement on a browser asset-loading error and a browser workflow timeout. Fresh isolated reruns passed the original assertions. Those failures have no HTTP capacity measurements and their underlying causes remain unconfirmed.

| Concurrent analysts | Analysts | With VCF ingestion | With VCF ingestion and COSMIC index build |
| ---: | ---: | ---: | ---: |
| 1 | 2.25 / 2.37 | 2.51 / 2.09 | 3.53 / 1.50 |
| 25 | 1.17 / 18.78 | 1.57 / 15.61 | 1.53 / 13.07 |
| 50 | 2.59 / 17.84 | 2.90 / 15.76 | 3.25 / 13.99 |
| 100 | 4.94 / 16.56 | 5.67 / 15.33 | 7.42 / 13.05 |

Across the three profiles, all 2,664 analyst requests passed, including 528 saved edits with immediate reads and eventual central audit receipts. All eight VCF uploads became ready with exactly 8,000 observations each. The server-side index build overlapped the analyst and ingestion intervals by 0.75–1.10 seconds per wave. On the 100-analyst combined wave, end-to-end ingestion took 13.0 seconds, HTTP p99 was 7.72 seconds, and the slowest of four PDF renders took 18.90 seconds. These tail latencies matter when setting an interactive service target.

Before the worker's bounded replay change, both ingestion profiles still had 100 of the 176 acknowledged edits waiting for central audit delivery at the three-minute deadline. All 176 already had durable receipts. After the change, every profile forwarded all 176. At 100 analysts the three nodes recorded 13,223, 14,012 and 14,688 `find` commands respectively during the observation windows. These totals include background work. They do not give a per-request query count. The local runs establish successful overlap and recovery for this fixture. They do not size a sustained institutional workload or identify the source of historical disk I/O.

## Maintenance and verification

Pure configuration and workflow tests live in `tests/unit/test_load_testing.py`.
Compose isolation is checked by `tests/unit/test_loadtest_compose.py`. The separate
CI smoke job installs only `requirements-load.txt` and runs the actual Locust process
against a temporary synthetic HTTP server, without application credentials or MongoDB.

Keep request paths and response assertions aligned with API contracts. Add tests
for new workflows, including denied permissions and application failures returned
with HTTP 200. Never add publication, retirement, report finalization, or deletion
to a capacity loop without a separate reviewed test design.

See [testing and quality](test-strategy-and-quality-gates.md),
[observability](../operations/monitoring-and-alerts.md), and
[target-center acceptance](../deployment/acceptance-checklist.md) for related checks.
Locust documents [HTTP workflows](https://docs.locust.io/en/stable/writing-a-locustfile.html),
[command-line options](https://docs.locust.io/en/stable/configuration.html), and
[distributed execution](https://docs.locust.io/en/stable/running-distributed.html).
For multiple generators, provision every worker with the same reviewed target and
fixtures and partition test accounts; the supplied Compose file runs one generator.
