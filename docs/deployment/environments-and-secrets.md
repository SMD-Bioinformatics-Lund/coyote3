# Environments And Secrets

## Environment separation

Use isolated stacks and databases for each environment:

- **prod**: `deploy/compose/docker-compose.yml`
- **stage**: `deploy/compose/docker-compose.stage.yml`
- **dev**: `deploy/compose/docker-compose.dev.yml`

## Browser session cookie

Set `API_SESSION_COOKIE_NAME` in each deployment's env file, for example
`coyote4_dev_api_session` for dev and `coyote4_prod_api_session` for production.
Change this value when copying the example env to another environment. The application Compose file passes it to the API. The browser UI and interactive API
docs use the same HttpOnly session cookie; they do not need separate cookie names.
Workers, beat, Redis, MongoDB, and static documentation do not need browser
session cookies. Programmatic clients using cookie authentication must pass the
configured name to the API client helper's `cookie_name` argument.

Use distinct names for deployments on the same hostname, even when their ports
or URL prefixes differ: the session cookie currently uses path `/`. After changing
the name, recreate the API container and log in again. No frontend rebuild is
required for this setting.

## Default port matrix

Each stack exposes one HTTP entrypoint through nginx. Web UI, FastAPI, and docs
are routed behind that proxy; Redis stays internal.

| Selected application files | HTTP proxy fallback |
| --- | --- |
| Base production file | 5815 |
| Base plus stage overlay | 8804 |
| Base plus development overlay | 6801 |
| Base plus test overlay | 6811 |

These defaults are encoded in the compose files. The copied env file uses the
single `COYOTE4_PORT` key to override the active stack port; its example value
`6801` takes precedence over these fallbacks. The separate MongoDB stack defaults
to host ports `27017` for application MongoDB and `27018` for knowledgebase MongoDB,
both bound to loopback. See the [environment-variable reference](configuration-reference.md#environment-variable-reference).

## Host Drive Mounts Per Center

Centers can have different host filesystem layouts. Configure only the host data
root with `COYOTE4_DATA_HOST_ROOT` in the copied `.coyote4_*_env` file. Compose
mounts that directory at the fixed container path `/data`. It does not mirror
the absolute host path inside containers. Manifest input paths must be readable
inside the containers; use a [storage override](../configuration/compose-files.md#private-input-mount-example)
for pipeline directories. The API and Celery containers
use repository-defined locations `/data/coyote4_<env>/reports`,
`/data/coyote4_<env>/ingest_staging`, and `/data/coyote4_<env>/copied_sample_files/yaml` for
application workspaces. Edit Compose only for permanent center infrastructure
mounts that are outside the data root.

Examples:

- Stage: `deploy/compose/docker-compose.stage.yml`
- Prod: `deploy/compose/docker-compose.yml`
- Dev: `deploy/compose/docker-compose.dev.yml`

For each volume mount, define both source path and access mode:

- Read-write (default): `"/center/data:/data"`
- Read-only: `"/center/reference:/reference:ro"`

Recommendation:

- Keep writable paths (`/data`, backups, runtime output) as `rw`.
- Use `:ro` for reference-only inputs that must not be modified by containers.
- Validate after edits with:
  `docker compose --env-file <env-file> -f <compose-file> config -q`

## Redis runtime policy

- All compose stacks pin Redis to `redis:7.4.3`.
- Redis is a shared cache dependency for API/UI and is required by default
  (`CACHE_REQUIRED=1`).
- A center can deliberately choose degraded mode (`CACHE_REQUIRED=0`); cache
  operations then become no-op on Redis outages and functionality continues with
  lower performance.

## Environment naming map

Deployment selection accepts short and full names in both the installer's
`--environment` argument and `ENV_NAME`:

| Accepted deployment names | Normalized deployment label |
| --- | --- |
| `prod`, `production` | `prod` |
| `dev`, `development` | `dev` |
| `stage`, `staging` | `stage` |
| `test`, `testing` | `test` |

The installer uses the short label for Compose selection, default project names
and image tags. An explicit `--environment` must agree with `ENV_NAME` after
normalization; `--environment stage` and `ENV_NAME=staging` select the same deployment.

The sample manifest's `profile`, stored as `environment`, describes its clinical
workflow. Its canonical values are `production`, `development`, `testing` and
`validation`. These values also scope ASPC selection and assay access. Deployment
aliases such as `dev`, `test`, `stage` and `staging` are not clinical profiles.

For example, a deployment with `ENV_NAME=staging` can receive a sample with
`profile: validation` when the matching ASPC and user access are configured.
Deployment selection does not set or rewrite the sample profile. `validation`
is not a deployment selector, and `staging` is not a sample profile.

## Database isolation

Recommended:

- separate Mongo instance per environment
- same DB name (`coyote4`) is acceptable with isolated instances
- app user credentials per environment

## Mongo credential roles

- `MONGO_ROOT_*`: bootstrap/admin operations
- `MONGO_APP_*`: application runtime access (least privilege)
- For the optional supplied Docker MongoDB stack, mongo-init creates
  `MONGO_APP_*` only on first startup of an empty Mongo data directory

For an existing runtime account, use an authenticated administrative shell on the
account's authentication database. The bundled initializer creates its runtime
account in `admin`. Rotate its password using an interactive prompt, which preserves
the existing roles and keeps the password out of command arguments.

```javascript
db.getSiblingDB("admin").changeUserPassword("coyote4_app", passwordPrompt())
```

Substitute the deployed runtime username and authentication database. Update the
private connection secrets for its consumers and recreate their connections.
Provision a missing account using the restricted role and protected indexes in
[MongoDB first setup](mongodb-first-setup.md). For an existing broad identity
grant, follow the [identity role upgrade](../operations/audit-and-logging.md#runtime-database-privileges)
before qualifying the deployment.

The supplied Docker MongoDB deployment is reachable through its dedicated
network and is bound to loopback only for host-side maintenance. In local mode,
the external MongoDB deployment owns its own exposure and maintenance policy.

## Load-test isolation

An `ENV_NAME` label or separate MongoDB database alone does not isolate a load run.
Use explicit application, identity, and BAM URI/name pairs pointing only to
disposable resources, with synthetic accounts and fixtures. Prefer a disposable
knowledgebase; a shared read-only knowledgebase requires its operator's approval
and a test plan accounting for contention with other deployments. Keep Redis,
its `ingest`/`default` queues and result backend, report artifacts, ingest staging,
watch directories, and logs separate from clinical environments. Logical Redis
databases within one shared server still compete for memory and processing.

Set `ONCOKB_PUBLIC_LOOKUPS_ENABLED=0` and `CLINPGX_PUBLIC_LOOKUPS_ENABLED=0` for
load runs. Disable or mock other external fetches and integrations as applicable;
do not direct generated traffic at third parties. Store generator credentials and
configuration JSON in private untracked files mounted read-only. The
[load-testing guide](../testing/load-and-capacity-testing.md) defines the optional runner setup;
application secrets and authenticated Redis connection URLs remain deployment
requirements. `REDIS_PASSWORD` belongs to the independent Redis server file.

## Secrets handling

- Keep real values out of git
- Use `deploy/env/example.env` only as a template
- Rotate secrets on team membership changes
- Validate before deployment with `install.sh check`

## SMTP relay strategy

Configure a center-operated relay using its approved TLS mode and sender addresses.
For a relay offering STARTTLS, use:

```env
SMTP_HOST='smtp.example.org'
SMTP_PORT='587'
SMTP_USE_TLS='1'
SMTP_USE_SSL='0'
SMTP_USERNAME=''
SMTP_PASSWORD=''
SMTP_FROM_EMAIL='CHANGE_ME_FROM_EMAIL'
```

Use implicit TLS instead when the relay requires it; do not enable both modes.
A port-25 relay with both TLS settings off sends messages without transport
encryption. Use that configuration only as an explicitly accepted center transport
exception, rather than as the production default. Keep the unencrypted Mailpit
example confined to local synthetic testing. See
[email channels and controls](../operations/email-and-notifications.md).

Account workflows report mail failures through their operation response; verify the
account or reset action and its delivery result separately. SMTP acceptance is not
proof that the receiving mailbox delivered the message.

## Credential and proxy upgrade

1. Record the current image digests, configuration, ingress addresses and the names of systems that submit Relay jobs or scrape metrics. Preserve a restricted rollback copy. Identify any client currently relying on a shared-token fallback before changing credentials.
2. Select an explicit `FORWARDED_ALLOW_IPS` entry for the immediate proxy seen by the API. Use a single address or a subnet dedicated to trusted proxies. Configure `COYOTE4_NGINX_TRUSTED_PROXIES` only for upstream organizational proxies that sanitize forwarding headers. Keep the listener accessible only through those trusted ingress paths. Direct local deployments can use loopback. Set `COYOTE4_NGINX_PUBLIC_SCHEME=https` only behind an established TLS endpoint.
3. For each of `SECRET_KEY`, `INTERNAL_API_TOKEN`, `PASSWORD_TOKEN_SALT` and any configured `METRICS_API_TOKEN`, `LEGACY_INGEST_TOKEN` and `INGEST_SIGNING_KEY`, choose an inline value or its matching `_FILE`. For file-based configuration, mount the file at the specified absolute path in every service that loads server settings. The service UID must be able to read it. Use private 0400 or 0600 permissions. A Compose bind or secret mount provides delivery; encryption at rest, backup access and rotation belong to the deployment secret manager. Point an initial mount at the **same value** to separate a delivery change from credential rotation.
4. For a legacy installation, configure both `LEGACY_INGEST_ASSAYS` and `LEGACY_INGEST_ENVIRONMENTS` before explicitly setting `LEGACY_INGEST_ENABLED=1` during transition. Provision managed service credentials with the required operations, assays and environment. Verify submission and status polling with the same integration identity. Roll credentials by issuing the replacement, updating the submitting service, verifying delivery and revoking the old credential. Set `LEGACY_INGEST_ENABLED=0` after the final legacy consumer is migrated. Assign a distinct `METRICS_API_TOKEN` to the scraper, a distinct `LEGACY_INGEST_TOKEN` to any remaining static ingest consumer and a distinct `INGEST_SIGNING_KEY` to signed ingest. Update the clients when each value is introduced. Each credential authorizes only its designated operation. Omitting it disables that mechanism. The public monitoring listener blocks internal metrics. Use a protected internal connection for the scraper. Rotating a legacy signing key invalidates outstanding signed tokens. Rotate the internal operations token and its consumers together.
5. Size Redis for transient authentication counters. Budget 64 MiB per concurrent default Argon2id calculation and up to 128 MiB per supported stored verifier. Set `AUTH_KDF_CONCURRENCY` per worker process and benchmark `AUTH_ARGON2_MEMORY_KIB` before deployment. Failed admission can return 429 or 503 with `Retry-After`. For a rolling upgrade, start every new API replica with `AUTH_PASSWORD_SCHEME=scrypt`. Retire old replicas and retain an Argon2id-capable rollback image before switching the writer to `argon2id`. Changing this setting requires process recreation. It never rewrites an existing Argon2id hash to scrypt. A successful local login can replace the existing verifier conditionally and invalidate earlier sessions for that identity. LDAP passwords stay with the directory.
6. Recreate application services from the reviewed release using the existing project and private env file. Run one of the following from the checked-out release after staging the verified artifacts. Replace the three shell variables with the existing environment, project and file.

```bash
./install.sh deploy --mode docker --environment "$COYOTE_ENVIRONMENT" --project "$COYOTE_PROJECT" --env-file "$COYOTE_ENV_FILE"
# Hosts using the standalone Compose 1.29.2 deployment
./install.sh deploy --mode docker --legacy --environment "$COYOTE_ENVIRONMENT" --project "$COYOTE_PROJECT" --env-file "$COYOTE_ENV_FILE"
```

Review `API_BODY_LIMIT_BYTES` (16 MiB) and `API_INGEST_BODY_LIMIT_BYTES` (200 MiB) if an integration sends larger requests. The same byte limits apply to direct native API clients and the packaged reverse proxy. Budget request storage and concurrency before raising either limit. The verified production API image contains the installed application and omits pip. Apply software changes by rebuilding the image.

Check readiness, normal and denied sign-ins, a synthetic Relay submission, metrics access from the monitoring network, protected plots and reports behind the actual ingress. For rollback, select the recorded prior release and image digests, restore the compatible deployment configuration and repeat the existing application redeployment procedure. A release reading inline secrets needs its previous private environment restored. After a local verifier is upgraded, rollback requires a release that verifies Argon2id or a controlled password recovery for each upgraded account. An older scrypt-only image cannot authenticate those accounts. Keep the upgraded hashes, audit history and database volumes.

See the [configuration table](configuration-reference.md) and [existing-installation upgrade procedure](application-upgrades.md).
