# Audit Events And JSON Logging

The administrative audit browser exposes actor, resource, outcome, and request
context without requiring operators to inspect raw database documents.

Coyote4 separates operational diagnostics from durable security and workflow audit events.

Runtime logs are JSON Lines written to stdout and, when enabled, rotating files under `/app/logs`.
Compose bind-mounts that fixed container location from `COYOTE4_LOGS_HOST_ROOT`, so API,
worker, and beat logs survive container replacement and use the center-selected host storage.
Files use `YYYY/MM/DD/<service>_YYYY-MM-DD.log`, for example
`/app/logs/2026/09/09/api_2026-09-09.log`. The date changes at midnight in
`LOCAL_TIME_ZONE` (UTC by default); the next record opens the new day's file.
API, worker, beat, UI, proxy, docs, and monitor have separate files. JSON event
timestamps remain UTC. Retention maintenance compresses old logs and deletes
them according to the configured retention periods. Older flat logs remain eligible
for retention; new logs no longer use the `dev`, `prod`, or `stage` subdirectories.

Compose wraps API, worker, and beat commands to capture startup failures as well
as application output. The development UI wrapper forwards Vite output. Vite and
production UI, proxy, and docs Nginx servers send internal UDP syslog to the monitor; 5xx access
responses also count as errors. Docker stdout remains available. Redis and external
MongoDB retain their own container logging configuration. Application Compose services,
including Redis, use Docker's `json-file` driver with `max-size: 10m` and `max-file: 5`.
Recreate existing containers to apply these limits; they do not limit daily application files.
Every API request binds a request context so log records can include `request_id`, client IP,
method, and path. The API returns the correlation id in the `X-Request-ID` response header.

Retained clinical audit events are append-only MongoDB documents in the configured
`audit_events` collection in `IDENTITY_DB`. New expiring events use the separate
`operational_audit_events` collection. The administrative browser merges both
collections, including pre-upgrade operational events still present in `audit_events`.
Events include:

- `occurred_at`, `retention_class`, and `immutable`
- `expires_at` for expiring operational events only
- `severity`, `category`, `event_type`, and `outcome`
- actor username/fullname/roles/provider
- resource type/id/name
- request source metadata
- bounded, redacted metadata

For sample resources, user-facing audit views use the clinical sample name as
`resource.name`. The MongoDB ObjectId remains available as `resource.id` and as
`metadata.sample_oid` in the expanded details. This keeps logs readable during
operations while preserving the stable database identifier needed for forensic
follow-up.

Metadata keys resembling passwords, secrets, tokens, cookies, authorization headers, sequences,
report bodies, or file contents are redacted before storage.
Credential-bearing URLs, bearer credentials and named secret assignments are also redacted
from diagnostic strings, including formatted exception traces. This is not patient-data
anonymization: avoid logging request bodies, clinical text or unlabelled secrets. Restrict
access to logs, audit records and error-email attachments.

## HTTP errors and support references

Use the HTTP status and request ID to identify a failed API operation. The JSON envelope contains
`status`, `error`, `details`, `category`, `code`, `hint`, and `request_id`. Existing
clients can continue reading `error` and `details`; `code` identifies the status class
in machine-readable form, while `category` retains a more specific application reason.
Validation details contain `field` and `message`, without rejected input values.

```json
{
  "status": 422,
  "error": "Validation failed",
  "details": [{"field": "asp_id", "message": "Field required"}],
  "category": null,
  "code": "validation_failed",
  "hint": "Correct the listed fields or conditions before retrying.",
  "request_id": "example-request-42"
}
```

The response repeats the reference in `X-Request-ID` and sends `Cache-Control: no-store`.
Incoming IDs are accepted only when they contain 1-128 ASCII letters, digits, dots,
hyphens or underscores; other values are replaced. References correlate requests, not
identities, and must not be used for authorization. Support can search the API logs and
audit events for this ID. Unexpected errors retain the authenticated actor where available.

| HTTP status | Meaning and action |
| --- | --- |
| 400 | Malformed request or invalid operation; review the supplied values. |
| 401 | Authentication required or expired; sign in again. |
| 403 | Permission, scope, CSRF or workflow restriction; read the specific explanation. |
| 404 | Resource or route not found; refresh the list or correct the URL. |
| 405 | Unsupported HTTP method; consult the preserved `Allow` header. |
| 406 / 415 | Unsupported response or request format. |
| 408 / 504 | Request or upstream timeout; check whether the operation completed. |
| 409 | Conflict, including stale revisions; reload and review before resubmission. |
| 410 | Resource no longer available. |
| 412 / 428 | Failed or missing precondition, where an endpoint requires one. |
| 413 | Upload too large; reduce its size or review the configured limit. |
| 422 | Field validation or an unsatisfied application condition. |
| 429 | Rate limit reached; respect `Retry-After` when supplied. |
| 500 | Unexpected server failure; contact support with the reference. |
| 502 / 503 | Failed dependency or unavailable service; check status before retrying. |

This table describes the common handler's supported statuses, not a promise that every
endpoint emits every code. Endpoint contracts determine which statuses apply. Authentication
and retry headers are preserved. The UI displays field names, safe details, hints and support
references; it does not display proxy HTML or internal 5xx exception messages. Cancelled
requests do not produce error notifications. Network failures have no HTTP status and tell
the user to check connectivity and operation status. Mutations are not automatically retried.

The envelope remains Coyote4's existing JSON contract, extended with diagnostic fields.
It is not an RFC 9457 `application/problem+json` response. Changing to that format would
require an API contract change, including response fields and content type.

## Transactional audit delivery

The following business writes stage a receipt in `audit_outbox` in the same
MongoDB transaction as their data changes:

- Clinical rule creation, content edits, lifecycle transitions, publication,
  baseline capture and draft deletion.
- Public catalog revisions and publication.
- Individual assay, configuration and gene-list revisions.
- Assay, ASPC and gene-list creation, revision rotation and availability changes.
- Assay-group creation and availability changes; diagnosis definitions and associations.
- Report saves, sample-bundle ingestion, collection-ingest transaction callbacks,
  and sample deletion.
- Account, role, permission, session and service-token changes; recovery requests,
  editing leases, finding reviews/comments, notifications and application settings.
- Reference-cache writes and reference publication, bootstrap and RBAC installation.

Repositories without a business receipt use the `database_mutation` category.
Schema 2 keeps the original database operation and adds a policy-projected change
manifest. Known decisions also carry a `domain_event`. Inspect **View details →
Document changes** in the audit browser. The resource policy, disclosure rules and
historical compatibility are described in [Configuration identity and audit](../architecture/configuration-identity-and-audit.md#mutation-evidence).

Every endpoint that accepts writes, including the identity and knowledgebase
endpoints, must support MongoDB transactions. There is no standalone-server fallback.
Application writes require permission to insert into their database's `audit_outbox`.
Session activity updates are writes too; include their volume when monitoring queue
capacity and delivery lag.

If receipt insertion fails, the transaction aborts. A committed receipt survives a
process crash before the API responds or before the central audit service is reachable.
Clinical-rule lifecycle events are delivered from this queue, not emitted a second
time by the authoring service after commit. HTTP request/mutation events remain
separate operational records and are not duplicate clinical lifecycle events.

Each outbox document has `_id`, `route` and `event` fields. `event` contains the actor,
resource identity, action, timestamp, request reference and bounded metadata. It
does not contain full clinical documents. Rule receipts include the revision hash
that identifies the separately stored immutable snapshot. Outbox collections have
no expiry index; their built-in `_id` index supports ordered batch delivery.

The worker reads the configured app, identity and knowledgebase queues and writes
to the configured identity audit collection. Source and destination may be different
instances or replica sets. It never passes a source session to the destination.
Workers select only receipts for their environment and identity destination namespace.
The routing hash excludes credentials, so credential rotation does not strand receipts;
it includes identity hosts, replica-set name and database. A development worker cannot
drain production receipts from the shared knowledgebase. Before changing identity hosts
or database names, drain pending queues or plan an explicit, reviewed routing migration.
Do not relabel receipts automatically when a deployment destination changes.
Destination writes and source deletions use majority acknowledgement with journaling.
Delivery uses insert-only upserts with the original event ID. If the worker crashes
after delivery but before deleting the pending row, replay does not create a second
event or overwrite the first one. Delivery is at least once with idempotent storage,
not a distributed transaction or an exactly-once execution guarantee.
The central audit browser shows these events after worker delivery, not necessarily
immediately after saving. Their occurrence timestamps remain the original transaction times.

MongoDB namespace operations are a separate boundary. Controlled index and
knowledgebase publication tools journal `maintenance.started` before an operation
and `maintenance.completed` or `maintenance.failed` afterwards, using the same
operation ID. Each receipt is a single atomic outbox insert with journaled majority
acknowledgement. The tool submits the namespace operation only after MongoDB
acknowledges the start receipt. A missing outcome requires operator inspection
because collection renames, index changes and drops cannot roll back with a data
transaction. Use the operation ID and inspect the target before retrying. Knowledgebase
imports commit bounded batches and publication state separately; they are not one
transaction covering the complete reference database. Applied maintenance commands
need the deployment's `IDENTITY_DB`, identity MongoDB endpoint and `ENV_NAME` to
route their receipts; dry-run commands do not write receipts.

MongoDB's automatic TTL deletions, database administration/backup tools and changes
made outside Coyote repositories are not per-document application audit events.
Audit transport acknowledgements and chain-head updates do not recursively create
new audit events. Monitor these infrastructure operations separately; this application
trail does not claim to capture arbitrary database-administrator activity.

`coyote_api.tasks.maintenance.replay_audit_events` runs every 30 seconds. On each
configured database queue it delivers oldest receipts first, up to 500 records or
five seconds of work, then visits the next queue. A delivery already in progress
finishes before yielding. Empty queues require one query each. The worker
then checks the filesystem retry queue. Failed MongoDB deliveries are logged and
retained. Monitor errors and the size/age of `audit_outbox`;
it should drain after dependency recovery. API and worker database accounts need
insert/read/delete access to the owning outbox collections, plus read/write access
to the central audit collection. Read-only knowledgebase deployments do not produce
outbox writes unless a controlled importer is enabled with suitable credentials.

Deploy the API and worker together. No historical document rewrite is required;
queues are created by the first audited transaction. Include `audit_outbox` in
backups of every database that owns one, and restore it with the corresponding
business data. Do not clear a queue to resolve delivery errors. Existing revision
history is unchanged; this does not reconstruct missing historical central events.
Maintenance scripts that use these repositories must load `ENV_NAME`, `IDENTITY_DB`
and `IDENTITY_MONGO_URI` (or the shared `COYOTE4_MONGO_URI`) from the owning deployment's
environment file. Missing audit-routing configuration aborts the transaction rather
than creating an unassigned receipt.

The atomic guarantee applies to the operations listed above. Authentication attempts,
HTTP diagnostics, notification delivery and other events emitted outside these
transactions use the operational recorder described below. New business write paths
must explicitly stage their audit receipt before commit; middleware alone is not
a substitute for transactional auditing.

### Investigating maintenance receipts

Use a read-only account. In `mongosh`, select the configured identity database for
the first queries. Replace the environment and time window. The examples return
counts and timestamps and omit document contents. Clearing the time bounds gives
lifetime totals and can require a collection scan. Run that wider investigation
during a suitable read window.

```javascript
const environment = "development"
const start = ISODate("2026-12-01T00:00:00Z")
const end = ISODate("2026-12-02T00:00:00Z")
const scope = {
  "source.environment": environment,
  occurred_at: { $gte: start, $lt: end },
  category: "database_mutation"
}
const checkpoint = { ...scope, "resource.type": "notification_activity_progress" }
db.audit_events.countDocuments(checkpoint)
db.audit_events.aggregate([
  { $match: { ...scope, "actor.username": "celery-maintenance" } },
  { $group: { _id: "$resource.type", events: { $sum: 1 } } },
  { $sort: { events: -1 } }
])
db.audit_events.aggregate([
  { $match: checkpoint },
  { $group: {
      _id: { hour: { $dateTrunc: { date: "$occurred_at", unit: "hour", timezone: "UTC" } },
             actor: "$actor.username", retention: "$retention_class" },
      events: { $sum: 1 }, first: { $min: "$occurred_at" }, last: { $max: "$occurred_at" }
  } },
  { $sort: { "_id.hour": 1 } }
])
```

Select each configured application, identity and knowledgebase database in turn
for the queue query. Each owning database can reside on a separate server.

```javascript
db.audit_outbox.aggregate([
  { $match: { "event.source.environment": environment } },
  { $group: {
      _id: { destination: "$route", resource: "$event.resource.type",
             category: "$event.category" },
      pending: { $sum: 1 }, oldest: { $min: "$event.occurred_at" }
  } },
  { $sort: { pending: -1 } }
])
```

Compare periods of stable source activity with the checkpoint series. The
scheduled worker polls every 30 seconds. Distinct checkpoint event IDs at that
cadence are consistent with cyclic scanning. Duplicate deliveries of one ID
produce one retained event. A cadence alone cannot establish that an event was
consumed as input. The reader excludes `database_mutation` in both its polling
predicate and its change stream. After upgrading all workers and draining existing
queues, new cursor insertions and advancements should contribute zero receipts.
An older receipt can arrive later. Use its occurrence time for attribution.

Existing immutable records and pending deliveries keep their original contents
and chain positions. Filter historical counts by resource and occurrence time. Changes to retained records require an approved retention or archive procedure, chain verification and an independent checkpoint.

## Operational audit delivery during outages

If an audit insert fails, the API or worker saves the sanitized event under
`LOG_ROOT/audit-spool/<destination-namespace-hash>/`. Files use extended JSON to
preserve MongoDB identities and timestamps, are written atomically with filesystem sync,
and have owner-only permissions. API and worker must share the same persistent logs mount,
database configuration and filesystem UID. Protect and back up this directory as audit data.

An initialized worker attempts up to 100 files per batch, independently of optional maintenance gates.
The original `_id` and insert-only upserts make repeated delivery idempotent, including
recovery after an uncertain database acknowledgement. A file is removed only after an
acknowledged write. Original timestamps and operational expiry remain unchanged.

Malformed or identity-mismatched files are retained with an `.invalid` suffix and
produce a CRITICAL log; they do not block valid events. An operator must inspect and
repair these files rather than discard them. Recovered valid files can be restored
to their original `<event-id>.json` name for replay.

Queued events produce CRITICAL logs. Monitor these alerts and pending-file counts; a
growing queue needs investigation. If Redis, beat, the worker or worker initialization is
unavailable, replay waits until those dependencies recover. Pending files are not included
in ordinary `.log` retention and must not be deleted to free disk space. If both MongoDB
and the retry volume fail, the operation raises an error and emits a CRITICAL diagnostic.

This filesystem queue is an operational fallback, not a replacement for the database
outbox. It cannot make an event atomic with an earlier business commit. An HTTP error
after a business commit does not mean the change was rolled back. Inspect current state
before retrying; transaction-owned receipts remain queued even if later diagnostics fail.

API sessions are opaque random tokens. Only a SHA-256 hash is stored in the
configured `api_sessions` collection in `IDENTITY_DB`, together with `user_id`,
`csrf_token`, `created_at`, `last_seen_at`, and `expires_at`. Disabled or missing
users are rejected during session lookup.

Indexes are created at runtime for session expiry and audit retention/filtering:

- `ttl_api_session_expiry`
- `ttl_audit_expiry`
- audit indexes for time, retention class, severity, category, event type,
  actor, and tags

Relevant settings:

```text
API_SESSION_COOKIE_NAME
API_SESSION_COOKIE_SAMESITE
API_SESSION_TTL_SECONDS
AUDIT_RETENTION_DAYS
LOG_FILE_ENABLED
LOG_GZIP_AFTER_DAYS
LOG_RETENTION_DAYS
LOG_LEVEL
COYOTE4_LOGS_HOST_ROOT
LOG_ROOT
LOCAL_TIME_ZONE
ERROR_EMAIL_GROUP
NOTIFICATION_RETENTION_DAYS
```

## System error emails

The Compose `monitor` service scans daily logs for ERROR and CRITICAL records, plus
WARNING records with event type `ingest.expected_files_missing`. Missing optional
expected files allow ingestion to proceed and generate warning emails. It
runs independently of API initialization, Redis, worker, and beat. Each error batch
includes the error messages, recorded tracebacks, and a plain-text snapshot of the newly
scanned log batch (up to 10,000 complete lines), rather than the entire service log.
The email identifies the byte range included. Unchanged files already scanned to
the end are skipped before opening, avoiding repeated gzip decompression on idle
polls. After restart, persisted offsets are recovered and this cache is rebuilt.
The snapshot is retained under `/app/logs/.error-mail` until SMTP accepts the
message for each current recipient. Failed delivery and database outages are retried.
The scanner can also read logs already compressed by retention.

Log retention is scheduled once daily at midnight in `LOCAL_TIME_ZONE`
(`COYOTE4_MAINTENANCE_HOUR=0`). The default compression age is seven days
(`LOG_GZIP_AFTER_DAYS=7`). Existing saved App Controls retention settings take
precedence: set **Gzip disk logs after days** to **7** there as well if previously
saved as 1. Error scans continue frequently, but do not compress attachments;
previously queued compressed attachments remain deliverable.

Recipients are active users whose `roles` include `monitoring_group`, configurable
with `ERROR_EMAIL_GROUP`. This is a notification membership role with no application
permissions. Install the role through the existing RBAC catalog synchronization
command (`scripts/identity/sync_rbac_catalog.py`) or create it in Admin → Roles, then assign
it to the intended users and check their email addresses. The bootstrap catalog
includes the role for new installations; existing user memberships are not changed.
Configure the existing `SMTP_*` settings, including `SMTP_HOST` and `SMTP_FROM_EMAIL`;
`SMTP_SECURITY_FROM_EMAIL` is used when supplied.

Recreate the Compose API, worker, beat, UI, proxy, docs, and monitor services to apply
the new commands and logging configuration. No database schema migration is needed.
`LOG_ROOT` defaults to `logs` outside Compose and is `/app/logs` inside Compose.

Authenticated browser crashes, unhandled errors, and promise rejections are posted
to `/api/v1/client-errors` with CSRF protection and logged as `ui`. Browser reporting
is capped at ten events per minute per page and cannot deliver while the API is
unreachable. UDP syslog is best effort. Host failures and a stopped monitor
require external infrastructure monitoring. SMTP attachment limits still apply;
rejected messages remain queued rather than being marked delivered. A crash after
SMTP acceptance but before state persistence can result in a duplicate email.

Session cookies are automatically marked `Secure` for HTTPS requests, including
requests received through a reverse proxy that supplies `X-Forwarded-Proto`.
An HTTP request is accepted only as a local-development fallback and emits a
runtime warning; production deployments must terminate TLS before the API.

## Recipient-scoped notifications

Durable notifications are stored in the configured `notifications` collection.
Each document contains an audience (`all` or `users`), optional recipient
usernames, category, severity, title, message, creation metadata, expiry time,
and per-user `read_by` and `dismissed_by` arrays. Expiry hides messages from the
inbox without removing their MongoDB records; the expiry index is not a TTL index.

Visibility is evaluated as:

1. the audience is `all`, or the authenticated username is in `recipients`;
2. the message is neither withdrawn nor expired;
3. for personal messages, the authenticated username is not in `dismissed_by`.

Read/unread state is scoped to one username. The tray's remove and clear actions
persist dismissal for that user in MongoDB, including broadcasts. This state
survives browser sessions and redeployment.
They do not delete database records or withdraw messages. Only a broadcast's sender
can withdraw it for everyone through **Sent broadcasts**. Administrative publication emits `notification.broadcast.created` in
the audit collection. A valid local password-reset request emits a security
notification to active admin/superuser accounts and a corresponding
`authentication.password_reset.requested` audit event.

Read messages remain in the notification center
until recipient dismissal, their visibility deadline, or sender withdrawal.
Closing a toast marks it read without clearing the inbox item. New administrative
broadcasts snapshot the selected active recipients, including the all-users option;
accounts created later do not inherit earlier broadcasts. Optional email delivery
uses recipient-specific leases in the same notification document. See
[email and notifications](email-and-notifications.md) for delivery and test setup.

Browser-generated API success and failure messages remain local workflow
feedback. They and session-hidden IDs are stored in sessionStorage under
`coyote4:notification-tray:<username>` and are not
treated as durable operational broadcasts.

### Shared activity and reported samples

| Event | Notification audience |
| --- | --- |
| Assay, ASPC, assay group, ISGL, diagnosis or association changed through administration | All signed-in active users |
| Knowledgebase release published through the release-registry workflow, or public OncoKB refresh completed | All signed-in active users |
| Sample report saved successfully | Active users assigned to the sample's assay group whose assay and environment scopes also match; wildcard assignments are respected |

Missing samples or missing group assignments never expand a report audience to
everyone. Failed operations, report previews, password events and sample edits do
not become global activity notices. Private security notifications retain their
existing recipient rules. Activity notifications are in-app messages, not automatic emails.

When a browser opens its inbox stream, the API starts shared MongoDB change
streams for notifications, supported audit events, committed report receipts and
knowledgebase releases. Each API process shares its watchers across browser tabs.
The audit replay worker also reconciles missed activity in batches of at most 100.
It reads managed-resource success events, transaction-owned report-save receipts,
and published knowledgebase release metadata from their configured databases.
Bundled reference installation and VEP metadata/diagram maintenance also register
successful publications. Skipping an already installed reference does not create a notice.
Stable event IDs make delivery retry-safe and preserve existing recipient state.
Late audit-outbox arrivals remain eligible within the notification retention window.
Keep the maintenance worker and beat running for recovery after a disconnect.
Direct MongoDB edits without a supported audit event or release-registry entry do
not generate notifications. No database migration is required for this delivery path.

## Application Controls

The **Admin → Ingestion audit** page provides an ingestion-only view for users with
`audit_log:view`. It shows the latest 1,000 matching events, source and outcome filters,
sample links, and correlated attempt history. See the
[ingestion audit reference](../api/sample-ingestion.md#deployment-server-helper)
for recording, retention and recovery behavior. This view does not change ingestion
paths or schedule directory scans.

Use [application control settings](../administration/application-controls.md) for
editable defaults, permissions and module boundaries. Configured switches express
allowed work; observed runtime state reports which workers and queues respond.
Container orchestration owns process count, memory and CPU allocation.

### Application-module boundaries

The [module boundary reference](../administration/application-controls.md#application-module-boundaries)
defines governed clinical capabilities and the core access/recovery surfaces that
remain available. Audit access is governed by RBAC rather than a module switch.

## Retention Maintenance

Audit events use explicit retention classes:

| Retention class | Intended content | Expiry behavior |
| --- | --- | --- |
| `operational` | Routine requests, access observations, runtime diagnostics, and other time-bounded operational records | Receives `expires_at`; eligible for MongoDB TTL expiry and manual/nightly cleanup |
| `traceability` | Clinical-configuration mutations and clinical rule-set lifecycle operations whose history is needed to explain configuration or reporting lineage | Stores `immutable: true`, omits `expires_at`, and is excluded from application cleanup |

Audit retention is enforced in two layers for `operational` events only:

- MongoDB TTL indexes delete documents after their `expires_at` timestamp.
- The nightly `coyote_api.tasks.maintenance.run_retention_maintenance` Celery task
  deletes operational events in `operational_audit_events` older than the current
  admin retention policy. The dedicated audit repository commits the deletion on the
  identity database. The maintenance service records its outcome once, including
  the number removed. Individual expired records do not generate mutation outbox entries.

On versions where this task failed with `Audit stores require their dedicated repository`,
TTL expiry continued independently. After upgrading the workers, the next successful
retention run applies the currently configured cutoff to any remaining eligible records.
Review the configured retention days and any accumulated backlog before the upgrade.

Pre-upgrade operational events remain in their original collection and expire
through their existing `expires_at` TTL index. They are not moved or rewritten.
Updated retention intervals apply to new events and cleanup of the new operational
collection; legacy operational records keep their original expiry timestamps.

Legacy audit documents without a retention class are retained conservatively.
The application does not provide a cleanup path for traceability events. This
protects them from routine retention changes, but it cannot prevent a
privileged database administrator from deleting collection data directly.
Production deployments must therefore restrict database write access and
include `audit_events` in protected backup and restore procedures.

### Runtime database privileges

The bundled MongoDB initializer assigns the `coyote4_runtime_identity` custom role
instead of database-wide identity `readWrite`. The runtime can read and insert
clinical audit events and inspect their indexes. Live notifications also use collection-scoped
`changeStream` on the clinical and operational audit collections. It cannot update/delete those
events, drop the collection, change validators, or create/drop indexes. Mutable
chain heads and expiring operational events have separate collection privileges.
Replay uses insert-and-handle-duplicate semantics, never an update upsert.
Service and personal token records share `service_tokens`. The restricted role
permits `find`, `insert`, `update` and `listIndexes` on that collection, supporting
credential checks, creation, revocation and API startup inspection. Token removal
and index creation/deletion require a separately authorized maintenance identity.

Protected audit indexes are installed with maintenance credentials before granting
the runtime role. Existing indexes can be verified with runtime credentials.
The shared policy is generated from `adapters/mongo/src/coyote_mongo/runtime_roles.py`:

```bash
.venv/bin/python scripts/database/manage_mongo_roles.py --export-policy
.venv/bin/python scripts/database/manage_mongo_roles.py --check-policy
```

Existing MongoDB users are not modified by first-initialization scripts. Before
deploying this release, plan and apply the role upgrade with a separate privileged
maintenance connection to the configured identity deployment. Supply the four
URI/name pairs in the command's environment, then run:

```bash
.venv/bin/python scripts/database/manage_mongo_roles.py \
  --maintenance-uri-file /protected/identity-maintenance-uri \
  --username COYOTE_RUNTIME_USER --authentication-database admin
```

Review the credential-free replacement-role plan, then repeat with `--apply`.
This replaces the selected user's role assignments; it does not change passwords,
delete documents or alter clinical events. It grants other service roles only
when those services share the configured identity deployment. Use a distinct
maintenance principal, never the runtime principal itself. Administrative
credentials are not installed in API or worker environment settings.
For container installations, run this command in a one-off API container with
the maintenance URI file mounted read-only.

The normal one-command installer can perform the upgrade before validation when
the administrator explicitly supplies the maintenance URI file:

```bash
bash install.sh deploy \
  --env-file "$COYOTE_ENV_FILE" --project "$COYOTE_PROJECT" \
  --compose-file deploy/compose/docker-compose.yml \
  --identity-maintenance-uri-file /protected/identity-maintenance-uri
```

It selects the runtime username and authentication database from the configured
identity URI and supplies the maintenance URI only to a one-off container. The URI
is not included in command arguments or persistent service settings. The upgrade
must succeed before normal state validation proceeds. Already-hardened deployments
can continue using the original installer command without the additional option.

Production installation and startup checks require authenticated identity storage with
enforced append-only grants. A successful authorization probe for updating retained
history, an anonymous identity connection, or destructive runtime privileges fail the
production gate. Other profiles warn about anonymous or unenforced storage and reject
destructive authenticated grants. A deployment running without MongoDB authorization
cannot guarantee storage immutability. Combining the restricted role with broad
`readWrite` access retains the broad grant.
An empty `IDENTITY_MONGO_URI` inherits `COYOTE4_MONGO_URI`; an explicitly anonymous
identity URI does not inherit credentials from the shared URI. To enable database-level
protection, configure an authenticated runtime connection and provision MongoDB
authorization and its restricted role. `authSource` selects where an
existing MongoDB user authenticates; it does not create that user or enable server
authorization. The identity maintenance option upgrades existing role assignments;
it does not create runtime credentials or enable MongoDB authentication.
The check also explains an impossible update in query-planner mode and expects
an authorization denial. A successful probe blocks production deployments. Explain does not modify documents; this detects a server
that accepts credentials while authorization enforcement is disabled.
External MongoDB deployments must provision the corresponding role and indexes;
the normal installer cannot grant itself database administration privileges.

### Traceability integrity verification

New traceability events include a SHA-256 chain proof. The event and its head in
`audit_chain_heads` commit in one identity-database transaction. Sequence numbers describe
delivery order; delayed outbox events retain their original event timestamps. The identity database
must therefore support transactions (a replica set or sharded deployment). Delivery
failures remain in the existing durable outbox or spool for retry; they do not fall back
to unchained writes. Operational events remain outside the chain because they expire.
Existing traceability events are retained without rewriting their historical contents.

Run the read-only verifier with the deployment's identity database configuration:

```bash
PYTHONPATH=. .venv/bin/python scripts/database/verify_audit_chain.py > audit-checkpoint.json
PYTHONPATH=. .venv/bin/python scripts/database/verify_audit_chain.py \
  --checkpoint /protected/checkpoints/previous-audit-checkpoint.json
```

Exit status zero means the chained history and supplied checkpoint agree. The output
reports `unchained_legacy_events` separately; it does not certify those older events.
Export successful checkpoints regularly to independently controlled, append-only storage.
Keep the last trusted checkpoint when a verification fails. Back up both `audit_events`
and `audit_chain_heads` together. A chain alone cannot detect a privileged attacker
rewriting all events and heads; an independent checkpoint supplies the trusted anchor.
Checkpoint files contain hashes and positions, not event payloads or credentials.

### Scheduled checkpoint exports

Set `AUDIT_CHECKPOINT_DIRECTORY` to a dedicated archival mount inside the maintenance
worker. The hourly `coyote_api.tasks.maintenance.export_audit_checkpoint` task verifies the
chain and creates a uniquely named, fsynced JSON checkpoint. An unset value disables
export. Verification failures raise an error and do not produce a successful checkpoint.
The destination directory must already exist; the application does not provision it.

Mount the institution's archival destination separately from application data/logs.
For example, add a reviewed Compose overlay that mounts it at `/audit-checkpoints`
in `maintenance-worker`, then set `AUDIT_CHECKPOINT_DIRECTORY=/audit-checkpoints`.
The storage administrator must enforce WORM/retention protection and independent
access controls. Exclusive file creation and read-only file permissions alone do
not prevent a privileged user from deleting or rewriting filesystem contents.

Manual verification/export uses the same implementation:

```bash
PYTHONPATH=. .venv/bin/python scripts/database/verify_audit_chain.py \
  --checkpoint /protected/checkpoints/previous-audit-checkpoint.json \
  --archive-directory /protected/checkpoints
```

Keep independently retained earlier checkpoints for comparison. Hourly exports
verify the current chain; they do not automatically designate a local file as an
independently trusted anchor. Export failures appear as failed Celery tasks.

For deployment acceptance and ongoing monitoring, run this read-only check from a
host that can read the archive and the independently retained anchor:

```bash
PYTHONPATH=. .venv/bin/python scripts/database/verify_audit_chain.py \
  --check-schedule --max-age-seconds 7200 \
  --checkpoint /protected/checkpoints/trusted-audit-checkpoint.json
```

It requires `AUDIT_CHECKPOINT_DIRECTORY`, a successful export within two hours,
and agreement of the database with both the latest export and the trusted anchor.
Disabled exports, missing or stale files, failed verification and database failures
return a nonzero exit status. Alert on that status and on checkpoint task failures;
schedule the check independently of the application scheduler.

Before production approval, retain the check's result and have the storage owner
record the archive's retention policy and confirm that the MongoDB runtime account
cannot overwrite or delete archived checkpoints. Fresh files do not prove independent
storage protection. Local tests cannot establish these deployment-specific controls.

Traceability audit events are event records, not automatic resource snapshots. Clinical
rule-set events contain the rule-set identity, content version, revision, status, actor, and
operation metadata, but not the complete rule document at that revision. Full, hash-chained rule
documents are stored separately in `clinical_rule_revisions` in the same transaction as each
rule mutation. The
[clinical reporting rules reference](../reference/clinical-reporting-rules.md#immutable-revision-history)
defines the responsibilities and backup requirements of both records.

Disk log retention is handled by the same maintenance task when file logging is enabled. The task:

- scans the configured `LOGS` directory
- gzips plain log files older than `gzip_disk_logs_after_days`
- deletes log files older than `disk_log_days`

Container stdout remains the primary operational logging stream. On-disk logs are a local retention
aid and should still be paired with centralized log collection in production.
