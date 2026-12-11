# Database workloads and capacity

Interactive queries, scheduled jobs and ingestion share database capacity. Use application timings to identify a slow operation and MongoDB counters from the same interval to measure its database load. For synthetic measurements, see [load and capacity testing](../testing/load-and-capacity-testing.md#repository-benchmarks).

## Background services and health checks

The standard staging stack runs eight application containers. The proxy, frontend, documentation server and API serve HTTP. The other four run background services. MongoDB and Redis have independent lifecycles.

| Service | Default | Work |
| --- | --- | --- |
| Ingest worker | 2 concurrent tasks, `CELERY_WORKER_CONCURRENCY` | Processes Relay jobs on the `ingest` queue. |
| Maintenance worker | 2 concurrent tasks, `CELERY_MAINTENANCE_CONCURRENCY` | Handles the `default` queue, including report recovery, audit delivery and requested dashboard refreshes. |
| Beat | 1 scheduler | Dispatches due jobs to workers. |
| Monitor | 1 process | Checks the log and error-mail spool every five seconds. It queries recipients when mail is due, including on retry. |

Every 30 seconds Beat schedules report-file finalization, file erasure for committed sample deletions, audit forwarding and reconciliation, notification email delivery, and queued ingest dispatch. The hourly audit checkpoint export requires archival storage. Daily audit and disk-log retention uses `COYOTE4_MAINTENANCE_HOUR` in the scheduler’s time zone. The default is midnight.

Backup and restore run [on demand](backup-and-recovery.md). The optional ingest-directory scan is off by default (`COYOTE4_INGEST_WATCH_ENABLED`). The standalone Relay watcher requires its own Compose overlay.

| Container probe | Default interval | Operation |
| --- | ---: | --- |
| API | 5 s | Local HTTP request to `/api/v1/health`. After startup the response requires no session lookup. |
| Frontend, docs, proxy | 30 s each | Local HTTP request. The proxy probe also checks the route to the frontend. |
| Bundled MongoDB | 10 s | Authenticated `mongosh` ping. |
| Bundled Redis | 5 s | `redis-cli ping`. |

To inspect container health, substitute the deployment’s Compose project name below. To check whether workers are processing queued jobs, use the [queue and delivery metrics](monitoring-and-alerts.md).

```bash
docker ps --filter label=com.docker.compose.project=coyote4_stage \
  --format 'table {{.Names}}\t{{.Status}}'
```

## Workload inventory

| Operation | Database access |
| --- | --- |
| Samples worklist | Filters by current access, profile, date and search. Classic returns two independently sorted pages and exact totals. Modern returns the active page and requests the other tab's count separately. |
| Sample findings | Applies sample access and clinical filters on each request. Search and sort apply before pagination. Small-variant review reads candidate IDs, genotype roles, allele frequencies and gene labels, then loads the selected page. Tier sorting requires classification of the full selection. |
| Recurrence and annotation | Cross-sample recurrence checks the normalized variant identity and hash. Shared VEP lookups use genome build, variant hash and annotation release. Reports retain the evidence used at generation. |
| Dashboard | A sample aggregation supplies totals, charts and recent samples. Finding counts use the current assay/environment grants and batches of up to 500 sample identities or about 512 KiB. Reported tiers use historical sample names. Dashboard metrics refresh on request and use scoped Redis entries. |
| Notifications and audit | The inbox reads recent recipient events and requested history pages. The maintenance worker replays pending outbox entries. Forwarding and reconciliation share reads when their cursors coincide. Idle polls leave an unchanged checkpoint in place. |
| Ingestion and alignments | Small-variant and translocation VCF imports read the HGNC catalog once per bundle. Alignment lookups read IDs and paths in batches of up to 128 distinct IDs. |
| Coverage, RNA and reference evidence | Review pages query by sample or selected finding. COSMIC copy-number overlap queries use chromosome and interval bounds and can also filter by gene. Wide intervals can match many records. |

The [collection inventory](../reference/collection-dependencies/inventory.md) identifies the database, schema and owner for each collection.

### Data model and compatibility

With majority read concern on a snapshot-capable replica set or router, small-variant ranking and page retrieval share one snapshot. If snapshot reads are unavailable, the reader selects the page from one cursor using the configured read concern. A small repeated selection can be read in one batch. The repository retains up to 256 hints about which read strategy to try. It reads the current records on each request. Each subsequent page has its own read time, so a concurrent edit can change a finding’s position.

The API shares change streams across browser tabs. Clinical change signals refresh open sample, finding and report queries under the current user’s permissions. Visible pages also refresh on reconnect and check every five seconds during a live-stream interruption. Use primary reads where a view must reflect the latest committed change. Secondary reads can lag replication.

Application and worker processes use connection pools for their configured URIs. Size connections for the process count and the number of distinct database endpoints. Allow for the API's change streams. Clinical writes and transactional audit receipts require a transaction-capable topology. See [MongoDB topology](../architecture/mongodb-topology.md).

## Index review and upgrades

The installer compares index keys and options against the repository declarations. Use `plan` to see missing or conflicting definitions, `apply` to build missing compatible indexes, and `status` to check the result. Builds use a provisioning account and are grouped by collection.

```bash
./install.sh indexes plan --mode native --env-file "$COYOTE_ENV_FILE" --collection primary.variants
./install.sh indexes apply --mode native --env-file "$COYOTE_ENV_FILE" --collection primary.variants
./install.sh indexes status --mode native --env-file "$COYOTE_ENV_FILE" --collection primary.variants
```

For Docker, use the deployment’s mode, environment, project and env-file arguments. Add `--legacy` for Compose v1. A DBA can also provision the declared indexes. See [index maintenance and rollback](maintenance-and-verification.md#mongodb-index-lifecycle).

- **Small variants.** The `sample_genotype_role_af` index supports sample-scoped genotype role and allele-frequency (AF) ranges. Both conditions match the same genotype through `$elemMatch`. The table ranks all matches by case AF and resolves ties by displayed gene and record ID. The index requires no observation backfill.
- **Inbox.** The `inbox_chronological` index orders equal timestamps by document ID. Index installation retains the older timestamp index. Confirm the new index is present and review usage before retiring the older one.
- **Variant identity.** Partial and full indexes with similar keys can cover different documents. Before retiring an index, compare its membership, winning plans and usage over a representative workload.

## Measuring active and idle work

Set `MONGO_COMMAND_SAMPLE_RATE` to a fraction from 0 to 1 to sample completed commands. Zero disables the listener. The `coyote.mongo.performance` logger records the command, elapsed microseconds, outcome and available operation or task context. It omits record identifiers, credentials, query bodies and replies.

With the target deployment's runtime settings loaded and diagnostic access authorized:

```bash
.venv/bin/python scripts/database/inspect_mongo_capacity.py --collection variants --index-usage
.venv/bin/python scripts/database/inspect_mongo_capacity.py --idle-seconds 900
```

1. Record the UTC interval, active workers and jobs. For an idle baseline, close browsers, drain pending jobs and keep the normal services running. Include hourly or daily jobs in separate windows.
2. Compare command deltas, WiredTiger pages read into cache, CPU, memory, queue depth and available storage counters over the same interval. Record each database node separately. Discard intervals spanning a server change or counter reset.
3. On a disposable dataset, inspect the frequent query shapes. Compare returned rows, examined keys and documents, index names and transferred bytes. Omit clinical values and connection strings from the results.

Server-wide counters include other clients and background activity. WiredTiger bytes read into cache and physical device reads measure different layers. Where server diagnostics require unavailable privileges, use application timings and command sampling.

## Bundled database memory

Each bundled MongoDB container defaults to four CPU equivalents, 8 GiB of RAM and an 8 GiB combined RAM-plus-swap budget. This permits zero additional swap on hosts with swap accounting. To allow 2 GiB additional swap with 8 GiB of RAM, set `MONGO_CONTAINER_MEMSWAP_LIMIT=10g` in the MongoDB server env file. The installer otherwise derives the combined limit from `MONGO_CONTAINER_MEM_LIMIT`. Set both explicitly when invoking legacy Compose directly with a custom RAM limit.

Resource changes take effect when the operator recreates the container. Check peak memory, eviction and OOM events first. Reuse the persistent volumes and retain the prior server env for rollback. These settings apply only to the bundled container. See the [configuration reference](../deployment/configuration-reference.md).
