# Operational Maintenance and Quality Verification

This document lists the routine checks for code quality, seed integrity, and environment validation.

## Pre-Release Quality Check

Run the contract and logic checks before pushing changes.

```bash
# Run project-wide integrity verification
PYTHON_BIN="$(command -v python)" bash scripts/quality/check_contract_integrity.sh
```

For the complete cross-layer source/build gate, use:

```bash
PYTHON_BIN=.venv/bin/python bash scripts/quality/run_quality_suite.sh
```

Without test MongoDB URIs, the full gate skips database integration tests. When
configured, those tests create, mutate, and remove isolated fixture databases;
point them only at a disposable test replica set, never an application database.
Run the
[Browser And Release Validation](../testing/browser-and-release-validation.md)
procedure separately with controlled fixtures before promoting a release.

Checks covered:

- import integrity
- removal of stray `print()` calls in runtime code
- logging and error-message checks
- seed and contract consistency
- documentation build checks

## Seed Consistency

Validate seed data and cross-collection assay relationships before using them.

```bash
# Validate core seed structures and assay relations
.venv/bin/python scripts/bootstrap/validate_assay_consistency.py \
  --seed-file services/demo/src/coyote_demo/data/demo_center \
  --reference-seed-data core/src/coyote/config/catalogs/rbac \
  --reference-seed-data api/src/coyote_api/bootstrap/catalogs/reference \
  --reference-seed-data "$(python -c 'from coyote_atlas.bundle import ReferenceBundle; print(ReferenceBundle.packaged().directory)')" \
  --validate-all-contracts
```

This validates packaged synthetic examples without installing them. Demonstration
installation requires the [isolated demo workflow](../deployment/demo-installation.md).

## Database Bootstrap Command

Normal bootstrap installs selected application and reference catalogs; it does
not install demonstrations. Example staging command:

```bash
.venv/bin/python scripts/bootstrap/bootstrap_database.py \
  --mongo-uri "$COYOTE4_MONGO_URI" \
  --identity-mongo-uri "$IDENTITY_MONGO_URI" \
  --db "$COYOTE4_DB" \
  --identity-db "$IDENTITY_DB" \
  --system-admin-email "operator@example.org" \
  --superuser-email "admin@coyote4.local"
```

## Audit and Logging

### Logging Integrity

Use structured logging:

- add operation-specific metadata
- keep exception traces with `exc_info=True`
- do not use stdout `print()` for runtime telemetry

### Audit Metadata Persistence

Documents created through administrative or clinical actions must keep an audit trail:

- `created_by` / `updated_by`: Explicit identity of the originating user.
- `created_on` / `updated_on`: Standardized UTC (ISO-8601) timestamps.

### Runtime and Retention Verification

Application Controls exposes both configured controls and observed Celery state.
For a maintenance validation run:

1. Record the pre-run audit-event and log-file state.
2. Queue maintenance from **Admin > Application Controls**.
3. Keep the returned task id and correlate it with worker logs and the
   maintenance audit events. The internal task-status endpoint is for durable
   ingest jobs; it does not expose arbitrary maintenance task results.
4. Confirm the task outcome in worker logs and inspect configured retention
   effects in the test environment.
5. Preserve the corresponding audit-event identifiers in release evidence.

Do not test destructive retention cleanup against production evidence stores.

### Public OncoKB reference refresh

**Admin > Application Controls > Refresh public OncoKB** queues a separate
maintenance task. It reads all local `hgnc_genes` records, uses approved, previous, and alias
symbols to resolve public records, fetches the public cancer-gene and
curated-gene catalogues once each, and reconciles
`oncokb_cancer_genes_public` and `oncokb_genes_public`.

The maintenance task is subject to the current operational controls. An empty
HGNC catalogue or an upstream OncoKB failure marks the task failed and emits an
audit event; existing cache data is not cleared.

## MongoDB Index Lifecycle

The MongoDB adapter declares the required repository and security indexes.
Deployment checks the definitions. Explicit index installation builds only missing indexes. The API
reads index metadata at initialization and reports outstanding issues in logs
and observed runtime state. Each actual build run records maintenance intent
and outcome. An interrupted run can resume by inspecting what MongoDB completed.

Build new indexes on large finding or annotation collections during a low-traffic
window. Monitor disk, CPU, memory and replication lag during the build.

| Command | Database effect | Intended use |
| --- | --- | --- |
| `status` | Read only | Show every required contract, current state, and known obsolete indexes. |
| `plan` | Read only | List missing, building and conflicting indexes. |
| `apply` | Creates missing compatible indexes | Provision a reviewed release contract; never drops indexes. |
| `manage_mongo_indexes.py retire` | Drops one exact confirmed index | Use the release-specific retirement procedure during a maintenance window. |

All commands default to `--scope application`, covering application, identity and
BAM indexes. Knowledgebase maintenance requires `--scope knowledgebase` or
`--scope all`. The center installer skips knowledgebase index operations unless
`--with-knowledgebase-indexes` is selected. See the
[installation operations reference](../deployment/installation-operations.md).

```bash
./install.sh indexes status --mode native --env-file "$COYOTE_ENV_FILE"
./install.sh indexes plan --mode native --env-file "$COYOTE_ENV_FILE"
./install.sh indexes apply --mode native --env-file "$COYOTE_ENV_FILE"
```

The retirement command requires the collection name, index name, and a second
exact confirmation of the index name. This makes retirement a deliberate
operation rather than an API-startup side effect. Preserve before-and-after
command output with the release or maintenance evidence.

## MongoDB client sizing and durability

Each API and Celery process owns a PyMongo connection pool. The upper-bound
connection estimate is therefore the configured maximum pool size multiplied
by the number of API workers and Celery processes; it is not one shared pool
for the deployment. Start with the documented defaults, compare that estimate
with the replica set's connection capacity, and tune only from measured queue
waits and database utilization.

Production defaults use `majority` read concern, `majority` write concern, and
journal acknowledgement. These settings favor acknowledged clinical writes
over the lower latency of primary-only acknowledgement. Changing them requires
a documented database-operator review and recovery test.

### Capacity Baseline

Capture a read-only capacity snapshot before a release, a large ingest change,
or a planned index build. The command reads collection counts, storage/index
sizes, and index names. It never reads clinical documents, changes indexes, or
writes to MongoDB.

```bash
# Record all configured primary-database collections.
PYTHONPATH=. python3 scripts/database/inspect_mongo_capacity.py \
  --output maintenance/mongo_capacity_$(date +%F).json

# Investigate only high-volume collections.
PYTHONPATH=. python3 scripts/database/inspect_mongo_capacity.py \
  --collection variants \
  --collection anno_vep \
  --collection annotations
```

Use the resulting JSON as maintenance evidence and compare it with the prior
snapshot. It is a capacity inventory, not a synthetic benchmark: latency
changes still need to be assessed against an approved non-production workload.

For operation frequency, optional index usage, and an isolated idle measurement, see [Database workloads](database-workloads.md).

## Integrated Operational Assets

Use these related documents for detailed procedures:

- [Deployment Acceptance Checklist](../deployment/acceptance-checklist.md)
- [Center Deployment Guide](../deployment/bootstrap-data-flow.md)
- [Quality Engineering and Validation Standards](../testing/test-strategy-and-quality-gates.md)
- [Browser And Release Validation](../testing/browser-and-release-validation.md)
- [Collection Contract Reference](../reference/mongodb-collections.md)
