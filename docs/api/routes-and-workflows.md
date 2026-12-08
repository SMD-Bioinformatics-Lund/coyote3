# API routes and workflows

## Route Layout

The backend exposes REST JSON endpoints under stable `/api/v1/...` URLs.
Swagger groups those endpoints by clinical or operational responsibility:
clinical samples, DNA findings, RNA findings, coverage, reporting,
knowledgebases, public catalog, admin operations, access control, and internal
ingest/maintenance.

Python router modules are physically grouped under
`api/src/coyote_api/interfaces/http/v1/{clinical,admin,public,operations,knowledgebase}`. The
OpenAPI groups describe the product API and are intentionally kept stable even
if Python module names change. See [API Organization](route-groups.md) for
the full grouping model.

## Documentation views

Open `/api/v1/redoc` for the reference or `/api/v1/docs` for the interactive
explorer, under the installation's URL prefix. Both use the same OpenAPI schema.
Start with the **Integration guide** for the base path and authentication options.
Use the explorer’s filter to find an operation. **Authorize** and browser-session
settings apply to live requests against the selected deployment.

## Read an endpoint contract

Each operation's schema lists its path/query parameters, request body, required
fields, allowed values and responses. Use the schema served by the deployed
release: UI labels and persisted collection fields are not interchangeable API
parameter names. A displayed example illustrates a request; it is not a default.

| Contract item | How to interpret it |
| --- | --- |
| Path parameter | Part of the URL, such as the selected sample ID; required by that route. |
| Query parameter | An option after `?`; consult the operation for default, bounds and pagination behavior. |
| JSON request body | Typed fields sent with `Content-Type: application/json`; omitted and null values can have different meanings. |
| Multipart upload | Named form fields and file parts; use the exact names declared by the upload operation. |
| Required field | Must be supplied, even if an example elsewhere omits unrelated optional fields. |
| Default | Used only where that operation defines omission behavior; never inferred from an example. |
| Response schema | Returned fields; IDs, counts and lifecycle state may be service-generated. |

A routed failure can include `operation`, the registered handler’s public name.
Use `code` and the HTTP status for programmatic decisions. Show the safe `error`,
field-level `details` and `hint` to the caller. Include `request_id` when reporting
a problem. Core owns the public error policy in `coyote/config/error_policy.json`.
The API, Relay, workers and command-line tools use `coyote.application.errors`
to format failures. Domain code supplies the cause and any corrective action.
FastAPI publishes it in OpenAPI as `x-coyote-error-policy`. The UI, standalone
API explorer and URL-based contract generator share the same error presenter.
It can explain a failure even when a proxy answers before the API receives the
request. After changing the policy or presenter,
run `npm --prefix frontend run api:generate` and `npm --prefix frontend run api:check`.

An unrecognized response can show its original plain-text explanation or a
standard JSON diagnostic field. Clients display up to 450 characters from a
body or field of up to 4,096 characters. Credential diagnostics, recognizable
secrets, markup, stack traces and arbitrary data documents are suppressed or
redacted. For an empty or unsuitable body, use the HTTP status and request
reference. An unexpected server exception has its own reference in the API logs.
Keep credentials and clinical records out of upstream diagnostic text. Redaction
can recognize common secret formats but cannot identify every free-text value.

For a field error, compare the named location with the request schema and correct
the input. Do not retry a rejected clinical payload unchanged. For an uncertain
write outcome, inspect the record or job before resubmitting. Authentication,
permissions and module availability remain separate from schema validation.

## Health Endpoint

Use the public origin and mount prefix from the application environment to check that the API responds:

```bash
curl --fail --show-error "${PUBLIC_BASE_URL%/}${SCRIPT_NAME%/}/api/v1/health"
```

## Authentication

Protected API routes accept the Coyote4 API session token through either the
configured HTTP-only session cookie or `Authorization: Bearer <token>`. API-only
clients obtain that token by creating a session with
`POST /api/v1/auth/sessions` and reading the `Set-Cookie` response header.

See [API Authentication](authentication.md) for Swagger usage, cookie-jar
examples, bearer-token examples, and prefix-aware URLs.

## Common Request Patterns

### Knowledgebase read flows

`GET /api/v1/knowledgebases/gene/{gene_id}` returns the HGNC-normalized,
aggregated gene context used by Gene Information and Gene Cohort Explorer.
`GET /api/v1/knowledgebases/variant/evidence` returns matched local evidence for
one small-variant identity. Finding detail endpoints add type-specific COSMIC
evidence for CNVs, fusions, and translocations through their application
services.

`GET /api/v1/knowledgebases/cosmic/cancer-gene-census/summary` returns
non-clinical aggregate counts for the optional Knowledgebase Details Cancer Gene Census
visualization. `available` is false when the census collection is absent or
empty. Hallmark counts are included only when the companion hallmark collection
is populated.

`GET /api/v1/knowledgebases/statistics` returns aggregate, non-clinical source
coverage for the Knowledgebase Details page. Each source reports availability,
its total unit, an optional mutually exclusive distribution, and labelled
feature counts. The endpoint reads knowledgebase collections only and returns
no sample-linked records.

Public catalog context, matrix, assay-gene, and gene-list responses include
bounded `knowledgebase_markers` or `gene_markers` maps for visible genes. These
maps contain source membership and public accessions only.

`GET /api/v1/public/knowledgebases/status` returns non-sensitive active release
metadata for the About page. It exposes product names, release
identifiers, publication state, collection counts, and record totals. It must
not expose importer paths, source manifests, checksums, credentials, sample
identifiers, or patient data.

### Read Flows

A typical read flow looks like this:

1. Resolve the sample through `samples.py`.
2. Query the relevant finding collections such as variants, CNVs, or fusions.
3. Build the response payload from those results and the matching configuration data.

### Write Flows

For write operations:

1. The client submits the action or classification through a typed request
   body.
2. The API authenticates the caller and checks the permission required by the
   endpoint.
3. The application service validates the operation and writes through the
   repository layer.
4. Clinically or operationally significant changes produce an audit event.

## Engineering Standards

When adding or changing routes:

1. Pick a canonical OpenAPI tag from `api/src/coyote_api/interfaces/http/tags.py`.
2. Implement or extend typed request and response schemas in `core/src/coyote/contracts/`.
3. Add the endpoint to the appropriate FastAPI router and apply its explicit
   authentication and permission dependencies.
4. Put use-case coordination in an application service and inject its
   repository dependencies through the runtime container.
5. Add focused unit tests and API contract tests under `tests/`.
6. Run the relevant automated checks before submitting the change.
