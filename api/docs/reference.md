# API component reference

| Entry point or module | Purpose |
| --- | --- |
| `coyote4-api` | Console launcher with host, port and worker options |
| `coyote_api.app.main:app` | ASGI application |
| `coyote_api.app.main.create_api_app` | Application factory |
| `coyote_api.celery_app` | Task publication, maintenance workers and beat configuration |
| `coyote_api.version` | Server distribution version, bundled application label and selected core version |
| `coyote_api.interfaces.http.v1` | Version-one HTTP routes |
| `coyote_api.security` | Host authentication and authorization adaptation |
| `coyote_api.app.application_factory` | Composition of core operations |
| `coyote_api.bootstrap.paths` | Packaged installation-catalog locations |

The distribution is `coyote-server`; the API's Python namespace is `coyote_api`.
The same distribution also contains `coyote_mongo`.
The executable retains the application name `coyote4-api`.

The running application's OpenAPI document describes its HTTP operations and
schemas. Packaged Python modules support the host; they are not an alternative
public HTTP contract. Existing `/api/v1` paths do not depend on source-directory
names.

[Resource metadata reads](resource-reads.md) documents the authenticated retrieval
endpoint, fields, filters, related records and pagination limits.

`GET /api/v1/users/session-activity` returns aggregate login counts to superusers
only. It reports distinct signed-in users, valid sessions, recently active users,
the activity window in seconds and the observation time in UTC. The response is
not cacheable. Counts cover the configured identity store, including other
deployments that share it; service tokens are not browser login sessions.

## Sample and finding queries

`GET /api/v1/samples` accepts `section=live|reported|both` and
`result=full|table|count|export`. The defaults return both full pages. A single
section populates only its own rows and total. Live includes ready samples whose
`reported` flag is false or absent. Reported includes ready samples explicitly
marked true. A count response returns the exact filtered total with empty row
arrays. Table rows include analysis availability. Export rows also include
enabled biomarker measurements. With `section=both`, table and export reads return both
pages in one MongoDB aggregation. Each status uses the same access and search
filters with its own sort, offset and count. On supported majority-read replica
sets, both pages are read at one snapshot.

Authenticated browsers use `GET /api/v1/notifications/events` for live refresh.
A `clinical` event asks a clinical reader to repeat its active authorized queries.
The event carries no sample identifiers, clinical values or filter parameters.
`clinical-ready` signals that the watcher is available and the browser should
catch up. `clinical-offline` signals a watcher interruption. Session-protected
reads default to `Cache-Control: no-store`.

The exact `assay` identifier and the optional `panel_type`, `panel_tech` and
`assay_group` filters intersect the user's authorized assays and environments.
Search matches literal text in sample, case, control and Clarity identifiers.
`added_from` is inclusive and `added_until` is exclusive. Live uses
`live_page`, `live_per_page` and `live_sort`. Reported uses `done_page`,
`done_per_page` and `reported_sort`. Ties use descending document ID.

Small-variant knowledge and occurrence reads accept an optional `transcript`
containing the selected feature ID. A changed selection returns HTTP 409 so the
client can refresh the review before displaying evidence. RNA analysis reads
include quality records by default. With `include_quality=false`, the response
contains expression and classifier records and an empty `quality` object.

D4 coverage uses the genes in the sample's captured assay revision. A selected
gene list narrows that scope. If the assay has no recorded gene scope, coverage
uses the measured genes. Migrated v2 interval coverage returns the stored
intervals, including zero and unknown depths.
