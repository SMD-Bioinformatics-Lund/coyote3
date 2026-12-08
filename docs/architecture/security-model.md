# Security Model

![Sample-scoped finding mutation gates](../assets/diagrams/finding-authorization-flow.svg)

## Security Flow Diagram

![Identity, access, and traceability](../assets/diagrams/identity-access-relationships.svg)

Users reference roles; roles contain permission identifiers. Assay, group, and
environment scope comes from the user account. The API evaluates permission and
scope together. Sessions and audit events belong to the identity database;
notifications belong to the primary database.

![Login provider resolution](../assets/diagrams/login-provider-resolution.svg)

![Coyote4 request lifecycle](../assets/diagrams/request-lifecycle.svg)

## Layers

1. Authenticate with a session or the credential accepted by the route.
2. Check the required permission and the caller’s assay and environment scope.
3. Enforce CSRF protection for cookie-authenticated changes.

For pipeline credentials and internal service secrets, see [API authentication](../api/authentication.md#internal-service-token).

Cookie-authenticated mutation requests also require the per-session CSRF token
returned by the login response. The React API client keeps this token in
memory for the current page lifecycle and sends it as `X-CSRF-Token` for
`POST`, `PUT`, `PATCH`, and `DELETE`. Reloading the application obtains the
token again from the authenticated session endpoint; it is not persisted in
browser storage. Bearer clients are exempt because bearer credentials are not
attached automatically by a browser. A missing or mismatched token is rejected
before the route handler runs.

Session resolution is cached on the FastAPI request state. Authentication,
CSRF validation, and route dependencies therefore share one session lookup for
the request instead of independently reading and updating the session record.

The API applies the client-IP quota before resolving a session and the authenticated
quota after identifying the user. Workers share Redis quotas. Both general budgets allow a bounded initial burst and refill continuously at the configured capacity per window. An admitted request takes one atomic Redis round trip for each applicable budget. Login and
password recovery also reserve separate IP, identity and IP/identity budgets
before credential verification. A throttled client receives HTTP 429 and a
`Retry-After` delay. If Redis cannot enforce a required quota, the API returns
HTTP 503. Configure trusted proxies so the client IP used for these decisions
matches the address recorded in the security audit.

Browser responses include CSP, frame, MIME-sniffing, referrer, permissions, and
HTTPS transport headers. The public reverse proxy applies the policy to the
React application, documentation, and API responses. The API also applies its
own policy when reached directly in an internal deployment. The CSP permits the
integrity-checked assets used by the interactive FastAPI documentation and binds
its bootstrap scripts to a per-response nonce. The production React application
and static documentation serve their scripts locally.

Roles, permissions, environments, assay groups, assays, and `superuser`
visibility are resolved in the API security layer before request handlers run.

## Report content and artifact access

Report descriptions and Markdown comments are sanitized during HTML rendering.
Basic text formatting, lists, tables and HTTP, HTTPS or mailto links are allowed;
scripts, event handlers, embedded images and arbitrary styles are removed.
Biological values, including protein changes, are escaped as plain text.
Public assay details and catalog rich text are also sanitized in the browser
before insertion, including content read from older database records.
Report previews use a sandboxed iframe without script permission. Saved HTML
responses also carry a sandbox content-security policy, including for reports
generated before these rendering restrictions. Downloaded HTML opened outside
Coyote4 is outside that response policy; do not treat old exported files as trusted.

Plot downloads require access to the sample and an exact match to its registered
CNV profile filename. They do not search a shared assay directory. Unregistered
or missing files return `404`; registered files outside the supported PNG, JPEG,
GIF, WebP and TIFF formats return `415`. Report generation reads the registered
sample path directly. Report and plot responses use `Cache-Control: no-store`.

Assay, assay configuration and gene-list creation assigns `created_by` and
`created_on` on the server. Submitted provenance cannot replace the authenticated
actor or server timestamp. New versions record the creator of that version.
Diagnostic logs take the client address from the ASGI request, not directly from
`X-Forwarded-For`. Configure trusted proxy addresses narrowly so only the intended
ingress can influence the resolved client address.

## Package boundaries

Coyote4 keeps security code in two deliberately separate packages:

- `api/src/coyote_api/security` contains policy and application security behavior. It resolves
  users from sessions or tokens, evaluates route permissions through
  `require_access`, constructs the Casbin-backed RBAC/ABAC policy, issues and
  verifies password-action tokens, and emits security/audit events.
- `api/src/coyote_api/infra/security` contains storage and runtime infrastructure for security
  concerns. It owns Mongo-backed API session persistence and security index
  creation. It must not contain route permissions, role semantics, or clinical
  authorization decisions.

Route modules use `require_access` and `require_authenticated` directly from
`coyote_api.security.access`. They should not query role or
permission collections directly and should not implement local minimum-role
checks. Trusted application operations enforce authorization for both API and
local Coyote Core callers. UI visibility reflects the session payload; it does not grant access.

![RBAC and scoped access decision](../assets/diagrams/rbac-access-decision.svg)

> **Info**
>
> Keep policy decisions close to `api/src/coyote_api/security` and persistence details close
> to `api/src/coyote_api/infra/security`. This makes authorization auditable and keeps
> storage changes from silently changing access behavior.
>

> [!WARNING]
>
> Do not add user-level allow/deny overrides or ad-hoc role gates in route
> handlers. A route should declare the required permission id and let the
> Casbin-backed policy decide whether the current user satisfies it.
>

## Role permissions

Permission checks use the `resource:action[:scope]` naming convention (see
`docs/administration/permissions-and-access.md` for the full inventory and naming rules).
User documents do not carry allow/deny permission overrides. Effective
permissions are derived from the assigned roles only.

Role and permission policy edits update the existing document in place. Each
edit increments `version`, updates mutation metadata, and emits an audit event
through the normal mutation/audit path. The role and permission documents do
not contain embedded deltas or version-history arrays. Runtime
authorization resolves the single current role or permission document by
`role_id` or `permission_id`. MongoDB enforces one document per `role_id` and
one document per `permission_id`.

Role documents may carry a `color` value for UI display. This color is not part
of authorization. It is rendered as a visual accent only; readable foreground
text is controlled by the UI theme so role badges stay accessible in both light
and dark mode.

Clinical configuration uses revision rotation: ASP, ASPC and ISGL revisions retain
their stable business identifier and incrementing version, with a single active
revision selected according to the resource contract. Mutation events are captured
in the audit stream. Reports retain resolved configuration references and filter
snapshots. See [configuration identity and audit](configuration-identity-and-audit.md).

### Canonical role levels

Default role hierarchy used across API access checks:

- `external` -> `0`
- `viewer` -> `1`
- `intern` -> `5`
- `user` -> `9`
- `manager` -> `99`
- `developer` -> `9999`
- `admin` -> `99999`

Role levels order roles for display and compatibility metadata. They do not
grant an API capability. A manager can access an administrative function only
when one of the manager's assigned roles contains that function's permission.
The same rule applies to `admin`: only `superuser` has an unconditional bypass.

### Administrative capability matrix

Administrative permission policies are normal documents in the MongoDB
`permissions` collection. Role documents in `roles` reference their stable
`permission_id` values. Permission definitions are not maintained in Python.
Each protected route names the single `permission_id` required to call it, and
the authorization layer resolves that identifier against active MongoDB
permission and role documents.

The core library ships the canonical policy and built-in role catalogs in
`core/src/coyote/config/catalogs/rbac`. They are installed explicitly during first
deployment into an empty `IDENTITY_DB`. After initialization, MongoDB is
the runtime source of truth. Normal startup never replaces center role grants or
permission documents. When a deployed application version contains a new
policy, use the explicit `scripts/identity/sync_rbac_catalog.py` maintenance command.

The synchronization operation is a union. It inserts missing bundled
permissions and roles, protects matching bundled definitions as system-managed, and
adds missing bundled grants to matching roles. It does not delete center-created
permissions or roles, remove extra grants, or replace role metadata. This makes
the command suitable when a deployed application version introduces new
authorization capabilities.

Bundled permission documents carry `system_managed: true`. They form the stable
authorization vocabulary required by application routes and therefore cannot
be edited, deactivated, or deleted through the API or administration UI. They
remain assignable through built-in roles or editable center-owned roles.
Installed built-in roles are also protected against editing, deactivation and deletion.
A center-created permission is stored with `system_managed: false`
and remains editable through normal permission-policy workflows.

This separation gives each layer one responsibility:

| Layer | Responsibility |
| --- | --- |
| `core/src/coyote/config/catalogs/rbac/permissions.seed.ndjson` | Canonical labels, categories, descriptions, tags, and identifiers shipped by the application. |
| MongoDB `permissions` | Deployed permission catalog used at runtime. |
| MongoDB `roles` | Permission assignments for each role. |
| MongoDB `users` | Role assignments and user scope. |
| Route declaration | Identifier of the permission required for that operation; it does not define or grant the permission. |
| Casbin policy builder | Resolves active database documents and evaluates the request. |

Administrative resources use independent list, view, create, edit, and delete
permissions. A role may therefore be read-only for one resource, an editor for
another, and have no access to the remaining administration pages.

| Administrative resource | List | View | Create | Edit | Delete |
| --- | --- | --- | --- | --- | --- |
| Users | `user:list` | `user:view` | `user:create` | `user:edit` | `user:delete` |
| Roles | `role:list` | `role:view` | `role:create` | `role:edit` | `role:delete` |
| Permission policies | `permission.policy:list` | `permission.policy:view` | `permission.policy:create` | `permission.policy:edit` | `permission.policy:delete` |
| Assay panels (ASP) | `assay.panel:list` | `assay.panel:view` | `assay.panel:create` | `assay.panel:edit` | `assay.panel:delete` |
| Assay configurations (ASPC) | `assay.config:list` | `assay.config:view` | `assay.config:create` | `assay.config:edit` | `assay.config:delete` |
| In-silico gene lists (ISGL) | `gene_list.insilico:list` | `gene_list.insilico:view` | `gene_list.insilico:create` | `gene_list.insilico:edit` | `gene_list.insilico:delete` |

Global sample administration and operational tools use these capabilities:

| Capability | Permission |
| --- | --- |
| List samples in Admin Samples | `sample:list:global` |
| Inspect one sample in Admin Samples | `sample:view:global` |
| Edit any sample through Admin Samples | `sample:edit:global` |
| Delete a sample and dependent records | `sample:delete:global` |
| View application controls and runtime state | `app.controls:view` |
| Change application controls | `app.controls:edit` |
| Run maintenance immediately | `app.maintenance:run` |
| Review audit events | `audit_log:view` |
| Review schema contracts | `schema:list` |
| View administrative dashboard insights | `dashboard.admin:view` |
| Manage ingest workflows | `internal.ingest:manage` |
| Inspect task state | `internal.task:view` |
| Review the UI route audit | `ui.route_audit:view` |
| Broadcast notifications to active users | `notification.broadcast:create` |

The seed catalog is validated against route declarations by the API security
test suite. A route cannot introduce an undeployable permission identifier
without causing that validation to fail.

> [!WARNING]
>
> `role:edit` and `permission.policy:edit` can change authorization policy.
> Assign them only to trusted security administrators. A manager who only
> maintains users normally needs selected `user:*` permissions and should not
> receive role or permission-policy editing rights.
>

### Notification authorization

Authenticated notification list, read, and dismissal routes always use the
username from the verified session. A caller cannot supply another username to
inspect or modify another account's inbox. Broadcast recipient discovery and
publication require `notification.broadcast:create`; assigning an Admin page
link without this permission does not grant API access.

The **Admin > Broadcast Notifications** page is available to roles granted
`notification.broadcast:create`. A broadcaster can address:

- every active user;
- active users assigned any selected role; or
- explicitly selected active users.

Role-targeted broadcasts resolve the matching active usernames when the message
is created. The stored audience therefore remains stable if role assignments
change later. The inbox, read state, and dismissal state remain private to each
recipient.

The public password-reset request remains neutral to prevent account
enumeration. When the identifier resolves to an active local account, the API
creates a security notification addressed to active users assigned the `admin`
or `superuser` role. Requests for missing, inactive, or externally managed
accounts do not disclose account state and do not generate an administrative
notification.

### User account editing boundaries

User administration deliberately uses a small permission model. The
`user:edit` permission allows editing a user account's profile, role assignments,
authentication providers, active state, and assay/environment scope. It does
not allow changing a password. Password creation and replacement use dedicated
invite, reset, and authenticated password-change flows so credentials never
travel through the generic user form.

The `superuser` role is a protected boundary. Only an authenticated superuser
may assign or remove that role, disable a superuser account, or delete a
superuser account. Other account fields remain governed by the normal
`user:edit` and `user:delete` permissions.

Every authenticated user may edit only these fields on their own profile:

| Field | Purpose |
| --- | --- |
| `firstname` | Given name displayed in the application |
| `lastname` | Family name displayed in the application |
| `fullname` | Preferred complete display name |
| `job_title` | Position or clinical function |

Self-service profile editing cannot change username, email, authentication
provider, password, roles, account status, environments, assay groups, or assay
scope.

Account edits write only the fields owned by the operation and check the observed
document version atomically. A concurrent edit or deletion returns `409`; reload
the account before retrying. Profile and preference saves do not replace passwords,
reset-token state, provider settings, role assignments, or login timestamps.
Administrative form saves preserve password-change requirements and UI preferences.

Authenticated password changes match the exact stored credential that was verified,
and require the account to remain active with local authentication enabled. If a
reset or another password change wins first, the stale request is rejected rather
than overwriting that credential. Password writes do not add authentication providers.

The catalog also retains `user:manage`, `user:role:edit`, and
`user:group:edit` because deployed centers already use those identifiers in
role assignments. New route authorization should use the independent
`user:list`, `user:view`, `user:create`, `user:edit`, and `user:delete`
permissions shown in the capability matrix. The retained identifiers remain
system-managed compatibility policies and may continue to be assigned where a
center's role model requires them.

### Policy Enforcement

Authorization uses `require_access` with Casbin-backed RBAC and ABAC checks.
Routes declare permission ids, not minimum role or level gates. The assigned
roles decide which permissions a user receives, and optional resource context
applies assay, environment/profile, and assay-group scope. Superusers bypass all
checks via an early return.

```python
@router.patch("/.../flags/false-positive")
def mark_false_variant(
    user: ApiUser = Depends(require_access(permission="snv:manage")),
):
    # Authorized if an assigned active role grants "snv:manage"
```

- `superuser` is the only unrestricted runtime role and bypasses permission and assay-scope checks.
- `admin` is not unrestricted; it remains subject to assigned permissions and normal scope handling.
- Denied access checks are written to durable audit events. Successful access
  checks are not persisted as audit rows; they remain observable through request
  logs and metrics.

## Durable audit scope

The `audit_events` collection is for significant security, clinical, and
administrative events in `IDENTITY_DB`. It stores authentication outcomes, authorization
denials, sample ingest outcomes, mutating API actions, report creation, variant
curation/classification changes, admin resource changes, application-control
changes, maintenance outcomes, and unexpected API failures.

Routine successful read-only requests are not inserted into `audit_events`.
This keeps the audit log reviewable and prevents normal browsing from drowning
out actions that matter for clinical reconstruction or operations.

## Bootstrap superuser rule

- First-time deployment installs the canonical permission and role catalogs and
  creates one local bootstrap account assigned `superuser`.
- The command runs only when `users`, `roles`, and `permissions` are all empty.
- A fully initialized deployment is left unchanged. A partially initialized
  deployment without a superuser is rejected for manual review instead of being
  overwritten.
- Additional superusers must be created by an authenticated existing superuser
  through normal user management.

The built-in role catalog includes general clinical roles and focused delegated
administration roles:

| Role | Intended responsibility |
| --- | --- |
| `superuser` | Unrestricted bootstrap and security recovery authority |
| `admin` | Permission-bound full administration |
| `asp_manager` | ASP definition management |
| `aspc_manager` | ASPC configuration and filter management |
| `isgl_manager` | In-silico gene-list management |
| `operations_viewer` | Read-only runtime, audit, and diagnostics access |
| `app_control_operator` | Runtime controls and approved maintenance |
| `user_account_manager` | User lifecycle management without password access |

The catalog also includes `developer`, `tester`, `manager`, `user`, `intern`,
`viewer`, and `external`. Centers may assign these protected roles or create
center-owned roles with a different combination of grants after initialization.

## Authentication providers

- User documents carry `auth_type` as a provider list, for example `["ldap"]` or `["local", "ldap"]`.
- Login requires the client to select an enabled provider explicitly. The local provider accepts a username and LDAP accepts the configured directory email identity.
- Human center users default to `["ldap"]`. A user may be explicitly configured as `["local", "ldap"]` when the center wants both LDAP login by email and local password login by username.
- Coyote service accounts (`coyote4.admin` and `coyote4.*`) default to `["local"]` and are kept separate from LDAP-only center users.
- Local users (`local`) can use Coyote4-managed password flows:
  - authenticated password change
  - reset/set-password one-time token flows
  - admin invite flow for new local users
  - authorized administrators can obtain invitation links for manual delivery when SMTP is unavailable
  - public reset requests return a neutral acknowledgement, never a reset URL
- LDAP users authenticate against LDAP and should normally change passwords in the identity provider.

A successful local login upgrades supported PBKDF2 and scrypt hashes to Argon2id after verifying the password. During a rolling upgrade, `AUTH_PASSWORD_SCHEME=scrypt` preserves compatibility with older replicas.
The conditional write preserves a concurrent password reset. Older sessions for
that account can require sign-in again. LDAP credentials stay in the directory.

### Auth and password lifecycle flow

![Local account invitation and password recovery](../assets/diagrams/local-password-lifecycle.svg)

## Managed service tokens

Managed service tokens are a separate ingestion-only credential family. The
`service_tokens` operational collection in `IDENTITY_DB` stores unique SHA-256
digests, explicit operations/assays/clinical environments, deployment audience,
accountable owner, expiry and revocation metadata. It retains expired/revoked
records rather than relying on TTL deletion. Only selected sample-ingestion and
token-owned job-status adapters accept these credentials; they cannot become interactive sessions.
The application reloads credential state and owner activation before each ingestion
operation. See [managed service credentials](../api/sample-ingestion.md#managed-service-credentials).

The same collection stores personal credentials with a distinct `kind`. Their
owner is assigned from the current session, and current account role/scope checks
further restrict every selected operation. Personal tokens do not carry superuser
status. Queued jobs store public credential references and scopes, never raw
secrets; workers revalidate them before execution. Completed job status remains
restricted by token ownership and the user's current scope after payload cleanup.

Deploy the API and ingestion workers from the same revision when enabling managed
background jobs. Older workers do not revalidate managed credential references.
Before rolling workers back, finish or reconcile queued managed-token jobs; retain
their credential and job records for traceability. The identity collection's unique
token-ID and digest indexes belong to the existing security index setup.

## API session transport

The login endpoint `POST /api/v1/auth/sessions` creates an opaque API session
token and stores it in the configured `api_sessions` collection in `IDENTITY_DB`. The response
sets that token as an HTTP-only cookie named by `API_SESSION_COOKIE_NAME`.
The request authentication layer accepts the same token through either:

- the configured API session cookie (`ApiSessionCookie` in OpenAPI), or
- `Authorization: Bearer <token>` (`BearerAuth` in OpenAPI).

This keeps browser sessions and API-only clients on the same audited session
model. See [API Authentication](../api/authentication.md) for command examples
and Swagger behavior.

### Access semantics diagram

![Who can access a sample: permissions and clinical scope](../assets/diagrams/user-assay-access-scope.svg)

### External identity and email boundaries

LDAP passwords are managed by the center's identity provider, not by Coyote4's
local-account password workflow. Direct users to the center's password service.

Email delivery requires a configured, reachable SMTP relay. Operators must verify
relay acceptance and monitor delivery failures; an in-app notification does not
prove that its email was delivered. See [email and notifications](../operations/email-and-notifications.md).

## Internal routes

Versioned routes require a session by default. The API registers public and
machine-accessible exceptions by HTTP method and complete route pattern.
An internal URL alone grants no access.

- Sample submission and job-status routes accept the credential types documented
  for that operation. Managed tokens enforce operation, assay and environment
  scopes. Job polling also checks ownership.
- Two reference lookups accept the internal operations token. The metrics route
  accepts the configured scraper credential through a protected internal path.
  The external Nginx listener blocks that route.
- Existing synchronous ingestion clients can use legacy credentials during
  migration. The example environment disables this compatibility mode. Inventory
  existing clients, verify their replacements and then disable legacy ingestion.

See the [credential and proxy upgrade procedure](../deployment/environments-and-secrets.md#credential-and-proxy-upgrade).

## Secrets and credentials

Production services use a private application signing secret and separate
credentials for their enabled integrations. The API connects using its configured
runtime MongoDB URIs. The MongoDB administrator credential belongs to database
provisioning. Use the supported file-mounted application secrets and rotation
procedure in [Environments and secrets](../deployment/environments-and-secrets.md#credential-and-proxy-upgrade).

## Mongo security

- Grant the application the restricted `coyote4_runtime_identity` role on the identity database. A database-wide identity `readWrite` grant would permit changes to historical clinical audit events. [Runtime database privileges](../operations/audit-and-logging.md#runtime-database-privileges)
- Use separate Mongo instances per environment for strict isolation
- Never rely on unauthenticated DB in multi-user or non-local environments

See also:

- [System Relationships](resource-relationships.md)
