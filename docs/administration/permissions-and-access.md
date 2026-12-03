# Permissions and access control

![Role permissions and user clinical scope](../assets/diagrams/user-assay-access-scope.svg)

Roles grant action permissions. User assignments pair each assay with its allowed
environments, with optional biological-group restrictions. The server checks these against the target resource; sharing
an assay group does not by itself grant a user permission to read or change data.

Coyote4 permissions are exact, data-backed authorization identifiers. Core owns the shipped definitions; the server installs them into MongoDB, roles grant permissions, and users receive one or more roles. API requests and supported core operations enforce current grants. The frontend uses the same identifiers to hide unavailable actions.

## Login activity

Superusers can open **Administration → Users** to see signed-in users, valid sessions
and recently active users. Regular administrators cannot view these counts.
The page refreshes every 30 seconds while visible and includes a manual refresh.

Each enabled account with a valid, unexpired session counts once, regardless of
how many sessions it has. Expired sessions, deleted or disabled accounts and sessions
invalidated by credential changes are excluded. Recent activity means an
authenticated request within the last five minutes, including background requests;
it does not prove that a person is at the screen. Closing a browser does not
necessarily end its session.

Counts cover the configured identity store. Deployments sharing that store also
share the counts. No usernames, session identifiers or credentials are returned.

## Access by assay and environment

In user administration, **Assay and environment access** shows one assay per row
and configured environments as columns. For example:

```json
{
  "assay_access": [
    {"asp_id": "assay_a", "environments": ["production", "development", "validation"]},
    {"asp_id": "assay_b", "environments": ["production"]}
  ]
}
```

This permits Assay A in all three environments and Assay B only in production.
Assay B/development is denied even though development is allowed for Assay A.
Each assay appears once. Unknown environments, duplicate assignments and user
wildcard assay IDs are rejected. The existing explicit superuser role remains
unrestricted; administrative role names alone do not bypass clinical scope.

The same paired scope protects sample reads, sample/report lists, searches,
cohort denominators, rule-testing sample selection, notifications and patient
metrics. Database filters apply the allowed pairs before pagination and counts.
Navigation assay/environment lists are derived choices, not authorization rules.
Assay-group membership does not add access to otherwise unassigned assays.

Sessions reload the current identity on subsequent requests. Personal-token
issuance, requests and queued execution must also satisfy the owner's current
pair assignments and action permissions. A rectangular token scope cannot include
an assay/environment combination its owner lacks.

### Existing accounts

Before enabling the new policy, review existing accounts and populate
`assay_access`. Accounts without explicit rows have no clinical access; the old
`asp_ids` and `environments` fields provide no fallback. Existing report files and
clinical records are not changed by this identity update.

Review and assign environments per assay through user administration. Account
updates preserve passwords and use the existing versioned, audited write workflow.

## Account, role and permission fields

These are database-managed resources. Edit them through account/role administration,
not center TOML files. The tables describe stored field defaults; creation, delegation
and password workflows impose additional checks and supply actor/history metadata.

| User field | Required / default | Meaning |
| --- | --- | --- |
| `username`, `email`, `firstname`, `lastname`, `fullname`, `job_title` | Required by the stored contract; forms manage identity validation | Account identity and display metadata. |
| `auth_type` | Default selects LDAP when enabled, otherwise the first enabled provider | Explicit list of implemented authentication providers allowed for the account; not a password. |
| `roles` | `[]` | Role IDs; no role grants are invented when omitted. |
| `assay_access` | `[]` | One row per assay, each containing `asp_id` and `environments`. No rows or no selected environments grants no clinical access. |
| `asp_groups` | `[]` | Additional biological-group restrictions; groups do not add assays to explicit grants. |
| `environments`, `asp_ids` | Each `[]` | Retained compatibility/selector fields. They never authorize access; managed account saves derive them from the paired grants. |
| `is_active` | `true` | Account availability; action permission checks still apply. |
| `must_change_password` | Stored default `false`; account workflows can set it | Password-change requirement, including first-login bootstrap behavior. |
| `password`, password-token and session fields | Service-owned | Password hashes and security state; never supply plaintext in a database document. |
| `ui_settings` | Typed defaults below | Personal presentation settings; no clinical filtering effect. |

| UI preference | Accepted values | Default |
| --- | --- | --- |
| `analysis_layout`, `sample_list_layout` | `classic`, `modern` | `classic` |
| `analysis_modern_view_tried`, `sample_list_modern_view_tried` | Boolean | `false` |
| `table_page_size` | 25, 50, 100, 200 | 50 |

| Resource field | Required / default | Meaning |
| --- | --- | --- |
| Role `role_id`, `name`, `label`, `color`, `level` | Required | Stable identity, presentation and administrative role level. Level alone is not an action permission. |
| Role `permissions` | `[]` | Explicit permission identifiers granted by the role. |
| Permission `permission_id`, `label`, `category` | Required | Enforced identifier and human-readable catalog grouping. |
| Permission `tags` | `[]` | Descriptive tags. |
| Role/permission `description` | Null | Optional explanation. |
| Role/permission `is_active` | `true` | Whether the definition is active, subject to managed-workflow restrictions. |

For all persisted fields and types, see [users](../reference/mongodb-collections.md#users),
[roles](../reference/mongodb-collections.md#roles) and
[permissions](../reference/mongodb-collections.md#permissions). For operation-specific
request requirements, use the [deployed API schema](../api/routes-and-workflows.md#read-an-endpoint-contract).

## Permission identifier format

An identifier uses `resource:action[:scope]`.

| Segment | Meaning | Examples |
| --- | --- | --- |
| `resource` | Resource or workflow being protected. Nested resources use a dot. | `sample`, `variant.comment`, `assay.config` |
| `action` | Operation that may be performed. | `view`, `list`, `create`, `edit`, `delete`, `manage` |
| `scope` | Optional ownership or visibility boundary. | `own`, `global` |

Examples:

| Permission | Meaning |
| --- | --- |
| `sample:view` | Open a sample visible within the user's assigned scope. |
| `sample:delete:global` | Delete a sample and its dependent clinical records. |
| `variant.comment:add:own` | Add a sample-specific variant comment. |
| `variant.comment:add:global` | Add an annotation shared across samples. |
| `assay.config:edit` | Edit an ASPC definition. |

Identifiers are lowercase and matched exactly. There is no wildcard expansion: `sample:*` does not grant `sample:view`. This keeps route behavior and audit records unambiguous.

## Storage and ownership

| Collection | Responsibility |
| --- | --- |
| `permissions` | Defines the available permission identifiers, labels, categories, descriptions, tags, and active state. |
| `roles` | Groups permission identifiers into assignable access profiles. |
| `users` | Assigns roles and assay, assay-group, and environment scope to an account. |

The bootstrap catalog contains every permission required by the shipped API and frontend. It also contains the standard roles used by a new installation. `scripts/bootstrap/bootstrap_database.py` loads these records only when the destination collections are empty. `scripts/identity/sync_rbac_catalog.py` adds newly shipped definitions to an existing installation without replacing center-created roles or removing locally added role grants.

The `system_managed` field records ownership:

| Record | Edit definition | Activate or deactivate | Delete |
| --- | ---: | ---: | ---: |
| System permission | No | No | No |
| System role | No | No | No |
| Center-created permission | Yes | Yes | Yes |
| Center-created role | Yes | Yes | Yes |

Installed identity definitions are read-only through administrative and ingest APIs,
including for superusers. Create center-owned roles to customize permission bundles.
Controlled catalog installation may update installed definitions; it is not an
administrative CRUD operation. User role assignments require `user:role:edit`;
assay and environment scope assignments require `user:group:edit`, in addition
to the account endpoint's permission. Omitting scope fields preserves existing scope.

The complete shipped inventory is listed in the [system permission catalog](permission-catalog.md).

## Grant one additional action

Assign a small center-owned role alongside the account's existing role. Coyote
combines grants from all active assigned roles. There is no per-user grant or
deny list. Removing a role removes an action only if no remaining role grants it.

For example, an external reviewer already reads RNA findings and now needs the
fusion CSV download:

1. In **Administration → Roles**, create a role named `fusion_exporter` and select
   only `fusion:download`. Reuse it for other reviewers with the same duty.
2. In **Administration → Users**, edit the account, keep its existing `external`
   role and add `fusion_exporter`. Creating a role requires `role:create`.
   Changing an existing account's roles requires both `user:edit` and `user:role:edit`.
3. Verify that the reviewer can view and export an RNA sample in an assigned
   assay/environment pair. An unassigned pair must remain inaccessible.
4. To end the assignment, remove `fusion_exporter` from that account. The
   original viewing role continues to apply.

RNA fusion CSV export requires both `sample:view` and `fusion:download`.
Deployments upgrading from the earlier view-only export check should review
accounts that need this action. The existing grant can be assigned through a
role without installing a new permission.

Clinical grants share the account's assay/environment scope. A supplemental role
cannot grant export for just one of several pairs where that user can read
samples. A requirement for different actions per pair needs a change to the
authorization model. To give someone fewer actions than a bundled role provides,
assign a smaller replacement role and remove the broader assignment.

## Administrative responsibilities

The [system role table](system-role-catalog.md) describes the duties and exact
grants of every bundled role. It represents the shipped catalog. Existing
installations may also have center-owned roles or additional stored grants.
Review the active role definitions when investigating an individual account.
Catalog sync adds missing grants to existing roles and preserves their stored
descriptions, so older installations can still display earlier wording.

Most routes enforce action permissions. Deployment-data installation and Atlas
reference installation also restrict the caller to the `admin`, `sys_admin` or
`superuser` role. Installed-record protections still apply after authorization.

The bundled roles separate clinical governance from account and system operations:

| Role | Scope |
| --- | --- |
| `admin`: Clinical administrator | Assays, ASPCs, gene lists, governed catalog and reporting configuration |
| `sys_admin`: System administrator | Accounts, role assignment, operational controls and system health; no clinical mutation grants |
| `superuser`: Emergency superuser | Bootstrap and controlled recovery, not routine clinical work |

Prefer named accounts and permission bundles over shared administrator credentials.
Keep authoring and approval grants separate where a workflow requires an independent
reviewer. A single responsible owner need not mean a single account capable of recovery.
Bootstrap creates `coyote4.sysadmin` and `coyote4.superuser` with generated temporary
passwords and a required first-login password change. The `sys_admin` role does not
include `sample:view`, `gene.annotation:view` or `report:view`; it therefore cannot
read samples, finding cohorts or saved reports. Its navigation omits those workflows
and does not poll sample counts. A sample-count request denied during a session
stops automatic retries, polling and focus/reconnect refreshes; it does not keep
posting the same access error. Reload after restoring access to request counts again.
The superuser bypasses normal permission and scope
checks but remains subject to installed-record protection and password-change rules.
Use a named routine account with the relevant clinical roles and assay/environment
assignments for clinical work; the protected bootstrap accounts cannot be edited
through general user administration.

Additional named administrators can be assigned roles; there is no singleton role
constraint. Assign clinical roles separately when an operator also performs clinical work.

Permission granularity is not uniform: for example, `snv:manage` covers transcript,
flag, blacklist, and bulk-tier operations. Splitting these grants requires updating
routes, UI actions, role seeds, and existing memberships together. Creating a new
permission document alone does not change authorization.

For read-only clinical collaboration, consider `external`. The shipped `viewer`
can add and moderate comments. The `tester` role can edit clinical configuration
and issue reports, so explicitly limit its assigned environments. The `tester`,
`developer` and `manager` roles already include the role- and scope-assignment
grants. Combining any of them with account creation or editing also enables
those assignment operations. Only a superuser may grant the superuser role.

## Enforcement path

| Route or workflow | Access decision |
| --- | --- |
| Samples home, navigation counts and finding views | Require `sample:view` and filter clinical records by the account’s assay/environment pairs and group scope. A permitted request can legitimately return two empty queues. Check assignments and the selected profile before adding permissions. |
| Findings CSV exports | Require the matching `snv:download`, `cnv:download`, `translocation:download` or `fusion:download` grant and sample scope. Fusion export also requires sample viewing. |
| Personal tokens, profiles and notification inboxes | Authenticate the current account and apply token-owner, self-service or recipient checks. |
| Generic resource reads and edit sessions | Authenticate first. The requested resource and operation determine the additional read or edit grants. |
| Ingestion and job status | Use ingestion or job-access authentication with the applicable credential audience, job visibility and scope checks. |
| Public catalog, health and login entry points | Deliberately expose the published read or session operation. Internal reference metadata and monitoring require internal credentials. |

A route with a fixed action permission declares it through `require_access`:

```python
@router.post("/api/v1/coverage/blacklist/entries")
def create_coverage_blacklist_entry(
    user: ApiUser = Depends(
        require_access(permission="coverage.blacklist:manage")
    ),
):
    ...
```

Authorization follows this order:

1. Resolve the authenticated user's active roles.
2. Resolve active permissions granted by those roles.
3. Require an exact match for the route permission.
4. Apply assay, assay-group, and environment scope when the resource supplies that context.
5. Record protected administrative and clinical mutations in the audit log.

The `superuser` role bypasses ordinary permission and resource-scope checks. Authentication, input validation, and audit recording still apply.

Frontend checks improve navigation and prevent unavailable controls from being presented, but they are not a security boundary. A caller cannot gain access by constructing a request manually because the API repeats the authorization check.

### Catalog entries and current controls

| Catalog entry | What the application currently enforces |
| --- | --- |
| `coverage.low:download` | Reading coverage requires `sample:view`. Exporting either the D4 low-region table or legacy intervals rechecks `coverage.low:download`, sample viewing and current assay/environment access on the server before generating a CSV from current stored measurements in the displayed order. |
| `igv:view` | Finding views show IGV links only with this grant. The API withholds resolved alignment tracks from other readers. The sample BAM lookup requires both sample viewing and IGV access. The file service controls direct access to the underlying files. |
| `variant.filter:apply` | Saving sample filters requires `sample:edit:own` and the sample edit lease. Granting filter application alone does not grant saved-filter editing. |
| `snv:download`, `cnv:download`, `translocation:download` | Each findings table shows its export button only with the matching download grant. The server verifies that grant and the sample scope on the export request. |

## UI route audit

`frontend/src/lib/routes/ui-route-registry.ts` describes each React route, its application area, API dependencies, consumed fields, and expected empty and error states. The Administration > UI route audit page displays that registry.

Automated contract tests verify that:

- every route declared in `frontend/src/App.tsx` has a registry entry;
- registry paths are unique and include page-level metadata;
- concrete API dependencies named by the registry resolve to FastAPI routes.

The registry documents and tests the frontend contract. It does not grant access; each route and endpoint still uses its assigned permission.

## Adding a permission

1. Choose a stable identifier that follows `resource:action[:scope]`.
2. Add it to `core/src/coyote/config/catalogs/rbac/permissions.seed.ndjson` with a clear label, category, description, and search tags.
3. Require the exact identifier in the API route or application service that owns the operation.
4. Add the identifier to the relevant system role definitions in `roles.seed.ndjson`.
5. Add or update frontend gating for the corresponding route and controls.
6. Update the UI route registry when a page or API dependency changes.
7. Regenerate the permission reference and run RBAC, route-contract, and frontend tests.

`api/tests/http/test_rbac_complete_route_matrix.py` is the complete shipped RBAC contract. It loads
the permission and role seed catalogs, verifies every role against every active permission, and
executes every registered `require_access` dependency for every bundled role. Adding a protected
endpoint, permission, or bundled role automatically expands that matrix; do not replace it with a
manually curated list of high-risk endpoints. The route-boundary check also reviews
exceptions for public, session-only and internal operations. A matrix that compares
a route with its declared permission cannot detect a route declaring the wrong
valid permission. Test sensitive workflows separately with a user who can read
the resource and lacks the action grant.

A permission inserted only into MongoDB has no effect until application code requires that identifier. Conversely, code must not require an identifier that is absent from the shipped catalog.

Generate the reference after changing the catalog:

```bash
.venv/bin/python scripts/docs/export_permissions_reference.py
```
