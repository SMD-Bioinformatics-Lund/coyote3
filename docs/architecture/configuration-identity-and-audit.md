# Configuration Identity And Audit

Coyote4 uses stable clinical identifiers, one active configuration record per
clinical scope, and an operational audit trail. Sample review and report records
retain the configuration identity and filter state used at the time.

This page describes the production architecture. It is intended for clinical
administrators, developers, and operators who maintain ASP, ASPC, and ISGL
configuration.

> **Info**
>
> Application timestamps are stored in UTC. The user interface renders them
> in the deployment's configured local time zone.
>

## Identity Model

Clinical identifiers are machine join keys, not display labels. They are used
by configuration records, samples, filters, static report-rule directories,
and access scopes. The same canonical value must therefore be used wherever a
clinical scope is referenced.

| Identifier | Represents | Primary use |
|---|---|---|
| `asp_id` | Physical assay definition | Connects an assay to its platforms, coverage, and assay family |
| `diagnosis_id` | In-silico diagnosis within an ASP | Selects scoped filters, gene lists, and report rules; `base` means no diagnosis-specific configuration |
| `aspc_id` | Active assay configuration | Identifies the resolved ASP, diagnosis, and environment configuration |
| `isgl_id` | In-silico gene list | Identifies a reusable curated gene scope |
| `sample.name` | Clinical sample identifier | Human-facing sample identity and URL segment |

### Identifier grammar

| Rule | Requirement | Example |
|---|---|---|
| Case | Input is converted to lowercase before storage | `Hem-Snabb` becomes `hem-snabb` |
| Allowed characters | Lowercase letters, digits, underscore, and hyphen | `demo-solid_gmsv3`, `hem-snabb` |
| Separator semantics | Hyphens and underscores are both valid and remain distinct | `hem-snabb` is not the same key as `hem_snabb` |
| Disallowed characters | Whitespace, dots, slashes, and other punctuation are rejected | `Hem Snabb` and `gms.v1` are invalid |
| Display text | Human-readable labels are kept separately from identifiers | `Hem-Snabb` can be displayed while `hem-snabb` is stored |

This policy prevents silent key rewrites. A configuration that is not valid at
creation time cannot later become unreachable because a space, period, or
changed separator was normalized differently by another service.

## Active Clinical Configuration

![Managed configuration update flow](../assets/diagrams/configuration-resource-update.svg)

ASP, ASPC and ISGL each have a stable identifier. Each identifier can have one
active revision and retained historical revisions. Each sample uses its recorded ASPC.

| Resource | Stable key | Revision key | Owns |
|---|---|---|---|
| ASP | `asp_id` | `(asp_id, version)` | Physical assay and platform definition, assay family, coverage, and supported scope |
| ASPC | `aspc_id` | `(aspc_id, version)` | Environment-specific enabled analyses, filter profiles, reporting configuration, and rule resolution scope |
| ISGL | `isgl_id` | `(isgl_id, version)` | Typed curated genes and permitted assay/diagnosis associations |

When intake or a sample update requests a named diagnosis, its shared definition
and assay association must both be active. If its environment has no matching
ASPC, the active `base` configuration can supply the defaults. The sample keeps
the requested diagnosis and the UI identifies the fallback.

### Revision protocol

1. Creating a resource activates version 1. Editing it creates the next active version and records the previous ObjectId in `supersedes_id`.
2. An ASP or shared ISGL edit advances the affected active configurations in the same transaction. Samples keep their previous ASPC until explicitly updated.
3. Version history and the audit trail retain the superseded revisions and the actor responsible.

Active reads remain unambiguous because a partial unique index permits only one
active document per business identifier. Compound unique indexes prevent two
documents from using the same business identifier and version. Activation and
its audit record require a MongoDB replica set.

## Audit Events

Audit events describe significant operational actions. They are separate from
the resource document and do not store a second complete copy of configuration
or secret material.

### Events recorded for managed clinical resources

The ASP, ASPC, and ISGL administration routes record successful create, update,
status, and retirement actions as permanent traceability events. Failed HTTP
requests remain visible as operational request or mutation failures and follow
the operational retention policy. Events contain the following context.

| Field | Meaning |
|---|---|
| Event type | Domain action such as `configuration.created` or `configuration.revision_rotated` |
| Resource type | Component collection or assay identity |
| Resource identifier | Business key and display identity needed to find the affected resource |
| Actor | Authenticated user responsible for the action |
| Timestamp | UTC time at which the request completed |
| Outcome | Success or failure |
| Request context | HTTP method, route, request ID, and permitted operational metadata |
| Error context | Sanitized failure reason when an action cannot complete |
| Revision context | Previous and successor version and document identifiers for a successful rotation |

Audit events are also produced for clinically important actions such as sample
ingest success or failure, sample deletion, report creation, and variant
curation. This provides an operational timeline without making audit records a
replacement for clinical report snapshots.

> [!CAUTION]
>
> Audit metadata must not include passwords, session tokens, API tokens, or
> unrestricted source-file content. Error details are sanitized before they
> are persisted or presented to users.
>

ASP, ASPC, and ISGL mutations are stored as `traceability` audit events. These
events have `immutable: true`, do not receive `expires_at`, and are excluded
from both MongoDB TTL expiry and application retention cleanup. Routine request
and runtime events use the expiring `operational` class. Database access and
backups remain part of the control boundary: a privileged MongoDB operator can
still alter data outside the application.

## Report Reproducibility

Current configuration and report reproducibility serve different purposes.

1. A sample resolves an active ASPC by its canonical assay, diagnosis, and
   environment scope.
2. The reviewer changes filters or selected gene lists as needed during review.
3. Report preparation builds the exact finding and text context from that
   state.
4. Saving the report stores the resolved ASPC identity, applied filter snapshot,
   selected gene-list context, reportable finding snapshots, rendered output,
   and static-rule identity/content hash.

New samples use the active configuration for their scope. An existing sample changes its ASPC
when an authorized user reviews and applies the update with a reason. A saved
report retains the configuration and rule evidence captured when it was created.

## Operational Migration Policy

For a first installation, upload the editable definitions on their individual Admin pages.
Successful imports receive local revision IDs, timestamps and actors. Reporting rules go through
their publication workflow. See [Install assay resources](../administration/install-assay-resources.md).

## Configuration Relationships

![Clinical resources and saved evidence](../assets/diagrams/collection-relationships.svg)

For the complete clinical data path, see
[Clinical Data Preparation And Reporting Flow](clinical-data-and-reporting.md).

### Mutation evidence

Coyote4 classifies writes by the affected resource and operation. The same
clinical write requires the same receipt for an operator, a service account
and a Celery task. The audit class describes the purpose of the evidence.
The retention class controls its lifetime.

| Resource or operation | Audit class | Evidence and retention |
| --- | --- | --- |
| Samples, findings, tiers, interpretations, blacklist decisions and reports | Clinical traceability | A committed domain receipt, revision or policy-projected mutation manifest. Retained. |
| Assays, gene lists, clinical rules, published reference data | Clinical traceability | Versioned configuration, release or immutable revision identity and the owning transaction receipt. Retained. |
| Users, roles, permissions, sessions, tokens and document-editing leases | Security | Access changes and credential lifecycle remain auditable. Credential values and session/token keys are withheld. Transaction receipts are retained. The security event recorder retains its established expiry policy for login and authorization events. |
| Ingest job attempts, claims and completion, notification recipient state, report erasure work, administrative controls and namespace maintenance | Operational | A change of state can affect delivery, access or recovery. Transaction receipts remain retained. Namespace operations have correlated intent and outcome receipts. HTTP diagnostics use their configured expiry. |
| Notification activity checkpoint creation and advancement | Internal telemetry | One environment-owned document stores the six positions. A changed position uses a single atomic majority-acknowledged write. No transactional outbox event. Administrative removal remains auditable through the mutation gateway. |
| Outbox acknowledgements, retry spool, audit chain heads and insert-once delivery | Internal telemetry and integrity state | Dedicated repositories own these writes. Stable event IDs deduplicate delivery. Chain verification, backlog age, worker errors and archival checkpoints expose faults. Generic writes to the audit transport are rejected. |
| Redis cache metadata, local dashboard refresh lock, Celery scheduling and stream heartbeats | Internal telemetry | Outside the MongoDB mutation gateway. Logs and worker status expose failures. The persistent ingest ledger and clinical edit leases have distinct policy above. |

**Checkpoint safety.** The worker drains the transactional outboxes and then scans
clinical audit, operational audit and knowledgebase releases. Each source has a
forward and a cyclic reconciliation cursor for late arrivals. Reaching the end of
a reconciliation lane can move its cursor even when source records stay unchanged.
Earlier workers wrote that change through the generic mutation gateway and generated
a fresh immutable receipt. The next worker forwarded the receipt. Polling and live
readers both exclude database mutation receipts. Deduplication protects delivery of
an existing ID and does not coalesce new writes with distinct IDs. The corrected
checkpoint has an optimistic revision. Concurrent readers acknowledge after delivery,
and a stale acknowledgement leaves the winning positions intact. An unchanged scan
performs no checkpoint write. Errors propagate for retry.

**Earlier evidence.** The generic receipt recorded the operation, actor, time, owning
database, resource, result counts and a bounded list of input fields or IDs. Those
fields could include unchanged values and omit the effect of server-side operators.
Domain receipts already carried some report numbers, sample references, revision
hashes or reasons. Request events supplied authentication and request context.
Neither source consistently recorded the committed field delta or the executing
Celery task. Comparing an old receipt with today's document cannot recover that
missing history.

**Schema 2.** Events add `schema_version`, `audit_class`, `actor.type` and available
execution context under `source`. A transaction receipt reports its owning database,
UTC occurrence and committed transaction outcome. A failed operation may have its
own committed failure receipt. Transaction, request, correlation, parent task and
Celery task references serve different purposes. An absent parent or operator
reason is unknown. A verified domain operation can identify its authorized sample
and reference assembly. A finding can also carry its stored sample reference,
variant hash or transcript, and a report its internal ID, sample reference and number.
Sources supply these facts at write time. Coyote4 does not infer a missing assembly
or resolve a clinical case name from later mutable records.

Change manifests contain a physical collection, mutation ID, part number and a list
of affected documents. Below are excerpts of synthetic receipts. Schema 1 readers
can still use `category`, `event_type`, `outcome` and resource identity.

| Example | Stored evidence |
| --- | --- |
| A maintenance worker changes a finding tier | `audit_class=clinical_traceability`, `actor.type=worker`, and `{"field":"classification.tier","operation":"replace","before":3,"after":2}`. |
| A role is granted to a user | `audit_class=security` and `{"field":"roles","operation":"replace","before":["read"],"after":["read","curate"]}`. Passwords and credential hashes are withheld. |
| A namespace operation fails | `audit_class=operational`, `event_type=maintenance.failed`, `outcome=failure` and the error type. The original intent has the same operation resource ID. |

For a generic write the adapter captures the previous image and reads back the
server-applied result in the owning transaction. A write conflict retries from a
fresh snapshot. Aborts discard both data and receipts. Additions omit `before`,
removals omit `after`, and an explicit BSON null appears as JSON null. Arrays are
compared in order. Reviewed identifier lists retain bounded values, while larger
lists use a summary and individually indexed changes for reviewed elements.
BSON types such as ObjectId, UTC date and Decimal128
use canonical Extended JSON on disclosed fields. Protected values have a redaction
marker, and changes to unreviewed dynamic keys are grouped. An ordinary update
that leaves the document unchanged produces no field-change event. A logical bulk
write that changes a document several times records its net committed state.

**Disclosure and cost.** The adapter permits values by resource and field path.
Known contract fields outside that policy can be named without persisting their
contents. Private comparison fingerprints stay in process memory. Sample and
finding narratives, genotype bodies, raw report content and credential bytes do
not belong in generic field evidence. The sample's internal ID anchors its case
without duplicating a patient-facing case name. Existing report, configuration and
rule workflows also use retained snapshots or content digests. A sample deletion
records its anchor and per-collection counts. Its receipt is not a backup of all
deleted clinical data.

Insert-only writes and insert-once upserts avoid reading previous documents.
Postimages are fetched in groups of up to 100 identifiers. Each receipt carries at
most 100 document entries. Large entries split the group near a 256 KiB target,
splitting an exceptionally large document at field boundaries. Its internal ID
can recur across parts. For homogeneous inserts, `shared_changes` applies to
every document in that fragment. Combine these common fields with the
row-specific changes. Follow the mutation ID, part and fragment number for the
complete manifest. Continuation events reference their primary receipt. Fields
and manifest payloads require no new indexes.
Update/delete memory grows with candidate document count and projected evidence.
Use bounded transactions for ingestion. Large deletes, broad bulk predicates and
protected payload hashing consume database bandwidth, CPU and transaction lifetime.
Measure representative throughput, queue lag, retained bytes and index overhead
before deploying high-volume imports.

In a disposable loopback test, 1,000 synthetic variant inserts with a 2 KiB
protected annotation each used ten transactions of 100. Median elapsed time
over four runs increased from 70 ms to 117 ms. The ten pending outbox documents
grew from 14,350 to 225,690 uncompressed BSON bytes in total. These figures
measure this insert workload. Replication, compression, central audit indexes,
retention duration and concurrent update traffic affect deployment capacity.

**Adding a resource.** Use the owning repository and `write_with_audit` for generic
mutations, or attach projected changes to an existing transactional business receipt.
Preserve domain snapshot evidence when it is authoritative. Record reasons where
the workflow collects them. Keep database and HTTP receipts correlated because the
former proves commit and the latter records request authorization or response.
Review physical resources and operations in `mutation_policy.py`, value disclosure
in `mutation_changes.py`, and test failure, privacy and rollback on a disposable
replica set. Unknown resources default to retained evidence. Any telemetry exception
needs a dedicated internal owner, a narrow operation set and an independently
observable failure path. Never expose a caller-controlled audit switch.

Deploy API and worker packages together. Revisionless checkpoint documents are
upgraded on their next advancement. Old receipts remain readable and verifiable.
New fields cannot reconstruct prior changes. Direct database administration and
external migration programs have their own audit boundaries. Bulk reference
installation preserves the existing publication manifest, release identity and
collection counts. Its ordered data inserts and publication are separate writes.
That workflow does not provide atomic per-record field evidence. The production
installer checks actual database grants. Use the
[operations guide](../operations/audit-and-logging.md#investigating-maintenance-receipts)
for read-only diagnostics and archive controls.

In schema 2, sample-filter receipts retain the operator reason and version pair. Field changes move from the bounded diagnostic `metadata.before` and `metadata.after` maps to the policy-projected `change_set`. Consumers of historical records must handle both formats.
