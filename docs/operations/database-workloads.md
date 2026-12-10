# Database workloads and capacity

A slow sample page and sustained reads with no users have different causes. Record who initiated the database work, the time window and the number of operations. Cumulative container I/O, host swap allocation and a snapshot of system-wide disk utilization cannot identify a query or establish that MongoDB saturated a shared host.

## Findings in priority order

| Workload | Evidence | Disposition |
| --- | --- | --- |
| Sustained reads on a shared deployment | In a synchronized 60-second observation, the MongoDB container read 2.015 GB and its host device read 2.015 GB. A local cold-engine test fetched roughly the same bytes into WiredTiger with either findings reader. | MongoDB accounted for almost all reads in that observation. Query attribution and the historical cumulative reads require time-aligned application activity. |
| Findings pages for large individual samples | With 100,000 matches, a 50-row page previously received 221.8 MB of BSON. The projected reader received 5.91 MB and returned the same page. | Page hydration is optimized. Exact ranking still visits every match. A synthetic persisted case-AF index changed which tied rows appeared on the page. The production reader retains the established order. |
| Idle processing | The former Beat schedule enqueued dashboard work every 150 seconds. Five quiet change streams also returned an empty batch about once per second each. | Dashboard refresh is request-driven, stream waits are longer and mandatory reconciliation remains scheduled. The matched short idle windows fell from 435 to 157 selected database commands per minute. |
| Audit forwarding during bulk ingestion | All 176 acknowledged analyst edits had durable receipts, but the original budget of 100 events per source per 30-second tick left 100 unforwarded after the three-minute observation deadline. | Each poll can drain up to 500 records per source and yields after five seconds, finishing any delivery in progress. Source removal still follows durable destination acknowledgement. Empty queues have the same polling cadence. |
| Cold dashboard and broad cohorts | The classification widget examined the same 100,000 revision fixtures twice. The sample widget ran two equivalent cohort rollups. | Both widgets now use one aggregation each. A 100,000-sample scope exceeded MongoDB’s distinct-result limit. Dashboard finding counts now use disjoint bounded predicates. |
| Inbox, navigation and supporting lookups | Sorting by timestamp and document ID required a blocking sort, the closed assay menu polled every 15 seconds, and unaffected ingestion types loaded HGNC. | A declared chronological index, bounded history pages and demand-driven lookups remove this work. Check live query selectivity before retiring an older index. |

Measurements and untested conditions are recorded in the [benchmark results](../testing/load-and-capacity-testing.md#repository-benchmarks).

## Background services and health checks

The standard staging Compose project starts eight application containers with either supported Compose version. Four serve HTTP (`proxy`, `frontend`, `docs`, `api`). The API defaults to one Uvicorn process. MongoDB and Redis have independent lifecycles and are counted separately.

| Background container | Default capacity | Work |
| --- | --- | --- |
| `worker` | 2 concurrent tasks (`CELERY_WORKER_CONCURRENCY`) | Handles Relay work on the `ingest` queue. |
| `maintenance-worker` | 2 concurrent tasks (`CELERY_MAINTENANCE_CONCURRENCY`) | Handles the `default` queue, including report recovery, audit delivery and requested dashboard refreshes. |
| `beat` | 1 scheduler | Enqueues due tasks for workers. |
| `monitor` | 1 log and error-mail service | Receives service logs and checks log files and the delivery spool every five seconds. It looks up recipients only when a delivery is due. |

Beat submits five tasks every 30 seconds. They finalize committed report files, erase files for committed sample deletions, forward outstanding audit events and reconcile activity, deliver pending notification emails, and dispatch queued ingestion jobs. Stopping Beat or either worker can leave committed work pending. Once an hour Beat requests an audit-chain checkpoint export when archival storage is configured; without that storage the task returns `not_configured`. Daily audit and disk-log retention runs at `COYOTE4_MAINTENANCE_HOUR` (default midnight in the scheduler's time zone).

Database backup and restore have **zero** scheduled tasks. Each is a separate [operator command](backup-and-recovery.md). The optional ingest-directory scan is off by default (`COYOTE4_INGEST_WATCH_ENABLED`), and the standalone Relay watcher requires its own Compose overlay. Dashboard metrics refresh on request.

| Docker probe | Default interval | Work per check |
| --- | ---: | --- |
| API | 5 s | A local HTTP request to `/api/v1/health`. After startup the handler returns a fixed response and skips session lookup and rate limiting. |
| Frontend, docs and proxy | 30 s each | Each probes a local web route. The proxy also exercises routing to the frontend. These requests serve static content. |
| Bundled MongoDB | 10 s per server | Starts an authenticated `mongosh` client and issues one `ping`. Client startup and authentication consume resources even on an idle server. |
| Bundled Redis | 5 s | Runs `redis-cli ping`. |

Docker runs each probe inside the existing container. The two workers, Beat and the monitor disable the API image's HTTP check. The installer uses health status during startup. After startup, use queue and delivery metrics to detect stuck workers. A healthy API alone cannot confirm that work is draining. See [monitoring and alerts](monitoring-and-alerts.md).

Check the actual project membership and health on a Docker host, substituting the deployed project name if needed:

```bash
docker ps --filter label=com.docker.compose.project=coyote4_stage \
  --format 'table {{.Names}}\t{{.Status}}'
```

## Workload inventory

The [collection inventory](../reference/collection-dependencies/inventory.md) identifies every configured physical binding, its owner, relationships and schema. The execution paths below explain when to expect reads and writes. Runtime frequencies depend on the enabled services and traffic.

| Origin and source path | Collections and operations | Frequency, volume and scaling considerations |
| --- | --- | --- |
| React finding tabs, `frontend/src/hooks/useFindingResults.ts` | HTTP page query followed by a scoped MongoDB selection on variants, CNVs, fusions or translocations | Each selected page or changed filter. Searches are debounced and queries use cancellation signals. “All” retrieves additional pages on demand. |
| DNA table, `coyote_mongo/repositories/variants.py`, Core DNA payloads | Sample selection, exact filter, search and sorting, then selected observation and annotation reads | Cost of ranking scales with matching observations in the sample. On eligible deployments the common path transfers small candidate records and hydrates only the page. Tier sorting and report/export paths require full enrichment. |
| Recurrence and clinical review, `repositories/variants.py`, `annotations.py`, `finding_comments.py` | Exact variant identity lookup, sample scope checks, interpretation and comment lookups or mutations | On opening or editing a finding. Recurrent variants can span many samples. Keep collision verification, build context and authorization in the query path. |
| Assay menu, `frontend/src/components/layout/Layout.tsx` and Core sample catalog | Ready samples aggregated by assay and current grants, plus a four-field assay registry projection | Initial navigation, window focus/reconnect, stale menu opening, and every 15 seconds while the menu is open. The former closed-menu poll caused up to four recounts per foreground tab per minute. A user with no assigned assays requires no count or registry query. |
| Sample home and dashboard, `repositories/samples.py`, `sample_statistics.py`, `annotation_statistics.py` | Sample lists and counts, sample rollup, finding counts grouped by class, interpretation rollups | User-driven. A cold aggregate can visit the whole authorized cohort. Redis stores independently invalidated metric results. Beat previously scheduled an all-account refresh every 150 seconds at the default TTL. Idle Beat now schedules zero dashboard refreshes. |
| Shell and inbox, `frontend/src/components/notifications/NotificationProvider.tsx`, `repositories/notifications.py` | Chronological recipient query, live sample access checks, optional exact unread aggregation | On sign-in, focus, live change or periodic refresh. The browser requests the newest window and a selected older page. Exact counts for large inboxes may examine many unread rows. Deep offsets and sparse grants can require scanning earlier visible candidates. |
| Knowledgebase and shared VEP, `repositories/anno_vep.py` and Atlas integration | Versioned consequence lookup, genes, external evidence, genomic interval overlap | On relevant detail and ingest workflows. Interval width and cohort frequency determine selectivity. An index can be present without making every interval selective. |
| Reports and ingest, `repositories/reports.py`, `ingest_gateway.py`, Relay | Snapshot reads, audited mutations, bulk writes, reference lookups, report artifacts | Job-driven and bursty. Counts and bytes depend on input. Previously every DNA ingest read the projected HGNC catalog. Only a small-variant or translocation VCF needs it. A coverage-only or biomarker-only ingest now performs zero HGNC reads. A combined VCF bundle loads it once. Measure cross-sample reuse by release before adding a shared cache. |
| Durable delivery, `api/src/coyote_api/celery_app.py`, audit outbox and notification activity repositories | Outbox replay, channel cursors, leased email delivery, report finalization and erasure, ingest dispatch | Five scheduled jobs every 30 seconds; checkpoint export hourly, retention daily, optional ingest watch on its configured interval. Equal activity cursors share a source read. Empty equal-cursor checks read the progress document and three sources, with zero progress writes. Other jobs have independent costs. |
| Identity, API and worker composition, `coyote_mongo/connections.py` | Session, account, permission, audit and data operations through process-owned pools | API and worker processes use configured URIs and pool limits. Identical endpoint URIs within one runtime share a client. Count worker processes and endpoints when estimating aggregate connection capacity. |
| Error-email monitor, `api/src/coyote_api/app/monitor.py` | Reads active members of the notification role from the identity database | The monitor scans its disk queue every five seconds. Previously it queried the role on every pass, up to 12 times a minute. It now resolves recipients once per due batch, including retries, and skips the identity query when the queue is empty or in backoff. |
| RNA, biomarkers, coverage and alignment viewers, `repositories/rna_expression.py`, `biomarkers.py`, `coverage.py`, `bam_records.py` | Sample-keyed RNA and biomarker reads, sorted coverage intervals, BAM records by ID | Opening the associated workflow. Coverage materializes a sample's intervals; BAM lookup previously retrieved the complete document for each sample ID. A case/control request now reads the ID and path in one query. Larger selections use batches of up to 128 distinct IDs. Repeated tracks and missing samples retain their existing behavior. |
| Public assay catalogs and configuration, `repositories/public_assay_catalog_versions.py`, `configuration_profiles.py`, `clinical_rule_sets.py` | Active version and revision lookups, draft transitions, snapshots and promotion writes | Request or administrative action. Preserve revision and publication boundaries when measuring retrieval or proposing a cache. |
| Database administration, demo and migration | Explicit index checks and builds, synthetic data installation, external HOP writer connections | Operator-driven workloads. Assess index builds separately from interactive traffic. HOP is independently distributed. |

### Data model and compatibility

Sample observations own genotypes, depth, caller evidence and sample-specific decisions. Shared VEP consequences have a build, variant identity and release. Clinical interpretations have their own history, and reports retain snapshots. Recurrence queries compare both the variant hash and the normalized identity string. VEP repository lookups and insert-only upserts use the build, hash and VEP release. That lookup has no separate comparison of the identity string. Any change to deduplication needs validation against legacy records and historical releases. Storing only a current annotation pointer in a historical report would lose provenance.

The default findings page projects the identifier and genotype type/AF. Other supported table sorts and searches select additional fields. Ranking and hydration use one snapshot on a snapshot-capable replica set or mongos with majority read concern. Standalones and other read concerns use the single-cursor full-record reader. An unsupported, expired or temporarily unavailable snapshot discards partial results and restarts the full scoped read with the configured read concern. A race test edits and deletes matching documents between the two snapshot reads. The returned rows, exact total and order still describe the original snapshot.

An unsearched AF ranking with 1–100 matches can fit in MongoDB's first batch. On a repeat visit the repository tries one full read for that selection. It checks the current cursor before using the result. If it needs another batch, the repository closes the cursor and resumes projected ranking at the same snapshot. Each repository remembers at most 256 process-local query fingerprints and read strategies. Each request still queries MongoDB using its current selection and permissions.

Each findings API request checks sample access. The SNV reader builds its selection from the sample, applied filters and analysis intent, then uses the requested search, sort, page and page size. Saved clinical filters belong to the sample. Two analysts can independently search or sort its table. Each API page reflects its own database read, so edits between page requests can move rows between pages.

The browser keys findings pages by finding type, sample, intent, search, sort, page and page size. A change to the debounced search switches the active query and cancels the previous request. An identical query can be reused within the two-minute browser freshness window. Saving filters in the workspace invalidates its findings queries, and signing in or out clears the current tab's query cache.

No materialized cohort counts or new clinical caches are introduced. A proposed derived count needs a measured benefit plus defined handling for scope changes, corrections, deletions, concurrent ingestion and recovery. The existing independent metric TTLs and live authorization checks provide a baseline for that decision.

The samples dashboard previously ran two multi-facet aggregates on each cold metric request. Both covered the same paired assay/environment assignments. One aggregate now supplies the headline totals, charts and recent samples. In the previous service call path, one cold samples metric resolved current grants five times and one cold findings metric resolved them seven times. Each metric now resolves them once, using that result for both its cache key and its database operations. Authentication, refresh scheduling and other metrics have their own reads. The next request resolves assignments again, including after a revocation.

Scoped finding counters join on serialized sample IDs. Reported tiers join on historical sample names. The sample collection groups these identities under the current paired grants. Batches of up to 500 identities or roughly 512 KiB keep each finding predicate bounded. Duplicate names count each matching snapshot once. Missing or blank names cannot establish access. Majority-read replicas and routers supporting MongoDB 5+ snapshot reads share one snapshot across a counter's batches. Other read configurations use the deployment's normal cursor consistency. Different dashboard widgets can observe different commits.

The classification dashboard previously matched, sorted and grouped the same history twice. The canonical grouping key already contains the assay group, so summing the tier counts for those disjoint groups gives the same global totals. MongoDB now computes the assay groups once at one point in the query. In a local replica with 100,000 synthetic annotation revisions, both readers returned the same tiers, including reassignment and historical groups. Execution statistics showed 200,000 documents examined across two aggregations before and 100,000 in one after. Median elapsed time over six alternating warm runs per reader fell from 252 to 125 ms.

| Database capability | Application behavior and operator evidence |
| --- | --- |
| Indexed finds, sort and aggregation through the configured URI | The server installation method is independent of the client. The default pool starts at zero connections and grows to its configured limit per server per client. Budget for each API and worker process, separate endpoints and five long-lived notification streams per API process. |
| Snapshot reads at a single cluster time | The projected findings reader requires a qualifying replica or router and majority read concern. An unsupported snapshot operation falls back to the single-cursor reader. A standalone reader fallback does not qualify a standalone server for clinical writes that require transactions. |
| Transactions and durable write concern | Clinical mutations, outbox records and report snapshots retain their existing transaction and durability requirements. Provision a compatible topology before enabling these workflows. |
| Change streams | The API watches inbox, clinical audit, operational audit, report outbox and knowledgebase release sources. Each quiet cursor can wait five seconds before returning an empty batch. A matching commit wakes the reader during the wait. Scheduled reconciliation and browser refresh cover interruptions. |
| Optional diagnostic privileges | Collection index usage and node-wide engine counters require suitable monitoring privileges. The application runtime can operate without them. The idle test uses its own synthetic service account and dedicated node. |

The bundled demo exercised MongoDB 7.0.41. The repository page benchmark used MongoDB 8.0.26. Equivalent behavior on a managed service depends on its supported commands, read concerns and topology.

## Index review and upgrades

The repository declarations are the versioned specifications. The installer checks actual keys and options and reports missing, building and conflicting indexes. It submits the missing definitions together in one build request per collection. Calling repository declaration methods directly against a live collection can instead trigger a separate build for every index. Use the installer or an equivalent DBA-reviewed grouped build. API startup needs ordinary runtime permissions. Use a separate provisioning account when index creation is required.

The new `primary.notifications` index `inbox_chronological` orders by `created_on` and `_id`, both descending. Equal timestamps now have an indexed tie-breaker. On a synthetic 4,000-message collection the earlier timestamp-only index required a blocking sort for the 200-row query. The chronological index eliminated that sort and reduced documents examined. The chronological index does not guarantee efficient filtering for every recipient distribution.

For a native deployment with its application environment selected:

```bash
./install.sh indexes plan --mode native --env-file "$COYOTE_ENV_FILE" --collection primary.notifications
./install.sh indexes apply --mode native --env-file "$COYOTE_ENV_FILE" --collection primary.notifications
./install.sh indexes status --mode native --env-file "$COYOTE_ENV_FILE" --collection primary.notifications
```

For Docker use the deployment's normal `--mode docker`, environment, project and env-file arguments, adding `--legacy` for Compose v1. A DBA can provision the same declared index independently. Confirm it is present before considering retirement of the older `created_on_-1`. Installation never drops it. Keeping both during a rollback window costs index space and write work. If the old index has already been retired, use the prior release's index plan/apply to restore it on rollback. Redeploy the previous application and workers through the normal upgrade procedure. Neither direction rewrites clinical records or audit events. See [index maintenance](maintenance-and-verification.md#mongodb-index-lifecycle).

For large observation collections, partial and non-partial indexes on the same variant identity keys have different membership. `variants` includes both two-field and sample-qualified identity indexes. Review node-local usage, actual winning plans, index bytes and write throughput before approving any retirement. A zero-use counter over a short window cannot justify dropping a clinical, unique, recovery or release-specific index.

| Collection and query | Index or access pattern to inspect | Remaining cost to measure |
| --- | --- | --- |
| Samples by assay, environment and date | Compound assay/environment/time and assay/environment/reported indexes. Ready counts use ingest status, category, assay and environment. | Deep table pages, many permitted assays and broad search can read more candidates. Compare list and count plans independently. |
| Small variants by sample and allele | Sample and sample/consequence indexes for retrieval; hash plus full identity for recurrence. | Exact AF ranking still examines each matching observation. A multikey index on genotype AF alone does not encode which value belongs to the case. |
| Shared VEP consequences | Unique build/hash/release identity and transcript/release lookup. | Transcript arrays make the feature index multikey. Verify vault collision handling and evidence across releases before changing identity storage. |
| CNVs, fusions, coverage and COSMIC intervals | Sample and flag indexes for findings; breakpoint/sample index for fusions; sample interval index for coverage; chromosome interval and gene-qualified interval indexes for COSMIC. | Count both keys and documents examined for narrow and broad intervals. Measure recurrence with common and rare events separately. |
| Clinical annotations and saved reports | Annotation identity, assay namespace and revision lookup; sample/report-number index for snapshots. | Latest-tier dashboards can require cohort-wide history ordering. Keep read scopes and report history independent of mutable reference data. |
| Inbox, checkpoints and outbox | Inbox chronological and audience/recipient indexes, checkpoint document IDs and delivery-state indexes. | The optional hourly archive export reads and hashes every retained event in each chain at a consistent snapshot. Measure its duration and page reads separately as history grows. The daily retention job uses the independent operational store. |

The largest measured remaining read cost is exact case-AF ranking on large samples. A 100,000-match page still examined 100,000 observations. Deep sorted pages can also use the API's private temporary directory to bound memory, generating I/O on the application host. Filtered results that fit within one sort chunk now return the final or an empty out-of-range page without creating any temporary files. A candidate indexed by sample, case AF and document ID examined 50 documents for 50 rows, but selected different IDs at the tied page boundary in a 100,000-observation fixture. Adopting it would change results. Any future candidate must preserve the established tie order, validate historical genotype arrays and measure ingestion overhead. A separately reviewed migration would need a resumable backfill, a consistency check and a rollback path. The current reader works with historical documents as stored.

For broad grants the bounded join still traverses the authorized sample identities for each uncached finding counter. Compare collection plans and median and tail latency under the actual grant distribution before changing join direction or adding an index. See the [100,000-sample scope experiment](../testing/load-and-capacity-testing.md#large-authorization-scopes-and-case-af-index-evaluation).

Audit replay selects by deployment route and source environment, ordered by `_id`. When several deployments share an owning database, a backlog on another route can increase the keys examined to find work. The single-route synthetic capacity runs do not establish the value of an additional compound outbox index. Compare examined keys, pending rows per route and the insert/delete cost on a representative isolated copy before provisioning one.

## Measuring active and idle work

The optional application setting `MONGO_COMMAND_SAMPLE_RATE` ranges from 0 to 1. Zero avoids registration of the monitoring listener. For a short synthetic diagnostic, 1 records every supported completed data command. For a larger workload use a smaller fraction. The `coyote.mongo.performance` logger records the command, elapsed microseconds, outcome, application operation and worker task when available. It excludes query bodies, replies, credentials and resource identifiers. Driver command latency includes network waiting. Sampling estimates aggregate rates and cannot reconstruct every request.

In an isolated deployment with its application runtime settings loaded, run:

```bash
.venv/bin/python scripts/database/inspect_mongo_capacity.py --collection variants --index-usage
.venv/bin/python scripts/database/inspect_mongo_capacity.py --idle-seconds 900
```

For the idle window, keep normal API, Redis, worker, Beat, monitor and relay services running. Close browsers, drain any pre-existing jobs and suspend test submissions. Record enabled tasks, collection sizes and the observation interval. Repeat with the same data and service configuration on the comparison release. The diagnostic takes two server snapshots and reports deltas for data commands and available WiredTiger cache counters. Divide command deltas by elapsed minutes for operations per minute. Include a separate interval for hourly and daily tasks. Monitor CPU, memory, process I/O and queue depth using already authorized metrics over the same timestamps. Cache bytes read differ from physical disk reads.

Optional server metrics can require additional DBA privileges and have node-wide scope. Querying the application database node does not measure another independently hosted knowledgebase. A server change or decreasing counter invalidates the interval. Use ordinary application timing and workload counts when privileged metrics are unavailable. Keep server-level observations from a shared instance separate from attributable application results.

### Attributing a site's disk reads

1. Pick a UTC window and record which application workers, inspections, index builds and ingestion jobs were active. Capture counter differences over that same window on the relevant MongoDB node and, where available to the operator, its host. The age of a container matters when interpreting cumulative terabytes.
2. Compare an idle window with a representative interactive and ingestion window. Group sampled application commands by operation and task. Compute reads per second from the actual interval. A quiet change stream can return an empty batch with zero pages read into the engine.
3. Use a disposable dataset to explain the frequent query shapes. Compare returned rows, examined keys and documents, returned BSON bytes and pages read into cache. Retain the query shape, index name and counters in the report. Keep clinical values and connection strings out of it.
4. Attribute physical reads to a workload only when the time-aligned application activity, database counters and storage telemetry support that conclusion. For a shared database, ask its operator to distinguish other clients, replication and backup work. Unavailable device metrics leave physical attribution open.

A read-only observation of one shared development node on 2026-12-10 from 19:12:47 to 19:13:47 UTC used three consecutive approximately 20-second intervals. The host device read 2,015,436,800 bytes, the MongoDB container read 2,015,330,304 bytes, and the database process read 2,015,023,104 bytes. The container averaged 31.94 MiB/s of reads and 32.0 KiB/s of writes. Device busy time was 56.7% over the interval. These counters establish read attribution during that minute. They cannot identify the query, explain the earlier cumulative terabytes, or establish that a different observation of 99–100% utilization occurred under the same conditions.

## Regression evidence

| Workload | Maintained checks |
| --- | --- |
| SNV table ordering, actual values, concurrent edits/deletions and replica election | `tests/integration/test_variant_table_snapshot.py` compares full and projected reads on the runner-owned replica. `api/tests/unit/test_streamed_table_rows.py` covers page bounds and external sorting. |
| Dashboard scope, cache and history | `core/tests/unit/test_dashboard_service.py` exercises reassignment and revocation. `tests/integration/test_mongo_repository_extended_contracts.py` covers the latest clinical revision and per-assay totals. |
| Inbox access, unread counts, history navigation and prompt delivery | `core/tests/unit/test_notification_service.py`, `frontend/src/components/notifications/NotificationProvider.test.tsx` and `tests/integration/test_notification_email_delivery.py` cover filtering, UI state and delivery on a real replica. |
| Idle and request-driven work | `api/tests/unit/test_notification_activity.py` covers cursors and checkpoints. `frontend/src/components/layout/Layout.test.tsx` covers opening and closing the assay menu. The disposable browser runner measures command rates with services active. |
| Ingest, deployment and diagnostics | `core/tests/unit/test_internal_ingest_service.py` checks HGNC selection, `tests/unit/test_mongo_compose_profiles.py` checks resource settings, and `tests/unit/test_inspect_mongo_capacity.py` covers denied diagnostic privileges and counter resets. |

Use the [repository and idle benchmarks](../testing/load-and-capacity-testing.md#repository-benchmarks) for workload sizes, concurrency and measured results. Full browser workflows also exercise authorization and clinical review on synthetic data.

## Bundled database memory

The installer defaults each bundled MongoDB container to four CPU equivalents, 8 GiB RAM and an 8 GiB combined RAM-plus-swap budget. This allows zero additional swap when the host enforces swap accounting. To allow 2 GiB additional swap with 8 GiB RAM, set `MONGO_CONTAINER_MEMSWAP_LIMIT=10g` in the MongoDB **server** env file. Without an override the installer derives the combined limit from `MONGO_CONTAINER_MEM_LIMIT`. Set both explicitly when invoking legacy Compose directly with a custom RAM limit.

Resource changes take effect on an operator-planned container recreation. Check peak resident memory, evictions, OOM events and recovery headroom beforehand. Reuse the site's persistent volumes and recovery procedure, and retain the prior server env for rollback. There are no disk-device assumptions. Native, remote and independently managed databases require only the configured connection settings and supported capabilities. No host swap or WiredTiger settings are changed by the application.

See the [configuration reference](../deployment/configuration-reference.md), [load benchmarks](../testing/load-and-capacity-testing.md) and [monitoring guide](monitoring-and-alerts.md).
