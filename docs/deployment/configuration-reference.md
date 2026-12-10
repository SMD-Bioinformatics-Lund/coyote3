# Deployment configuration reference

## Environment Files

Coyote4 uses one copied environment file per deployment environment. It contains
database connections, secrets, storage paths, public URLs, and supported runtime
overrides. Compose wiring stays in the deployment files.

Copy the single template for the environment you are deploying:

```bash
cp deploy/env/example.env .coyote4_dev_env
cp deploy/env/example.env .coyote4_stage_env
cp deploy/env/example.env .coyote4_test_env
cp deploy/env/example.env .coyote4_env
```

Then update the copied file. Local `.coyote4_*_env` files are ignored by git and
must not be committed.

Compose's `--env-file` supplies interpolation values; it does not automatically
pass every variable into every container. The Compose files explicitly forward
runtime settings, use deployment settings for ports and mounts, and supply
frontend build arguments. Recreate affected containers after changing runtime
values; rebuild the production frontend after changing its build-time settings
such as `ENV_NAME`, `SCRIPT_NAME`, `GENS_URI`, or `IGV_DATA_ROOT`. Rebuild the API
image when changing its build-time `COYOTE4_UID` or `COYOTE4_GID`.

MongoDB provisioning values (`MONGO_ROOT_*`, `MONGO_APP_*`, replica-set settings,
and MongoDB storage paths) are used only by `docker-compose.mongo.yml` and its
enabled profiles. They can be omitted from an external-MongoDB deployment's
private environment file. MongoDB users and replica configuration are initialized
only for a new deployment; editing these variables does not rotate existing
database passwords or reconfigure an existing replica set. Connection URIs must
contain the actual credentials and reachable member addresses.

### Minimum deployment values

Most environment variables have supported application or Compose defaults.
Every center must review and set only this core deployment contract:

| Variable | Required setting |
| --- | --- |
| `COYOTE4_MONGO_URI` | Selects the reachable MongoDB deployment and application credentials. |
| `COYOTE4_DB` | Selects the primary application database explicitly. |
| `IDENTITY_DB` | Selects the dedicated identity and security database explicitly. |
| `KNOWLEDGEBASE_DB` | Selects the dedicated external knowledgebase database explicitly. |
| `BAM_DB` | Selects the BAM-service database explicitly. |
| `SECRET_KEY` | Signs invitation and password-reset action tokens. |
| `INTERNAL_API_TOKEN` | Authenticates trusted internal service requests. |
| `PASSWORD_TOKEN_SALT` | Separates password-token signing from other signed data. |
| `COYOTE4_DATA_HOST_ROOT` | Provides persistent sample, ingest, and report storage. |
| `COYOTE4_LOGS_HOST_ROOT` | Provides persistent application log storage. |
| `COYOTE4_APP_NETWORK` | Selects the pre-created Docker network. |
| `PUBLIC_BASE_URL` | Required by Compose for generated public links. |
| `CACHE_REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Explicit Redis client URLs, independent of how the server is deployed. |

Set `ENV_NAME` explicitly even though a runtime default exists. Set
`SCRIPT_NAME`, organization/time-zone values, LDAP, SMTP, and integration URLs
according to the deployment. Replace all placeholder secrets; the template is
not a ready-to-run production configuration.

## Center-Owned Configuration Files

Environment variables carry deployment wiring and secrets. Center policy is
kept in reviewed configuration files outside the application checkout so it can be reviewed
as a clinical/configuration change rather than hidden in application code.

| File | Format | Detailed field reference | Purpose |
| --- | --- | --- | --- |
| `center/contact.toml` | TOML | [Contact table](../configuration/contact-file.md) | Center-owned organization, support, service-hour, and repeatable contact-card content. |
| `center/clinical_vocabulary.toml` | TOML | [Vocabulary table](center-configuration.md#clinical_vocabularytoml) | Fusion evidence terms and optional DNA caller metadata. |
| Core `factory_defaults.toml` | TOML, application-owned | [Factory ownership](../configuration/README.md#factory-defaults) | Domain capabilities, base queries, shared filter/report defaults and clinical starter values. |
| API `factory_defaults.toml` | TOML, API-owned | [Factory ownership](../configuration/README.md#factory-defaults) | Deployment fallbacks and profiles. Both catalogs are release assets, not editable center configuration. |
| `clinical_query_seed.toml` | TOML, application-owned | [Query-policy table](../configuration/clinical-query-policy-file.md) | Bundled installation criteria loaded by Python bootstrap tools. Not editable center configuration. |
| `collections.toml` | TOML | [Collection table](../configuration/collection-mapping-file.md) | Application-owned physical collection names. Database names are environment settings. |
| `center/filter_flag_metadata.yaml` | YAML | [Flag table](../configuration/filter-flag-metadata-file.md) | Human-facing variant flag labels, severity, and tooltip descriptions. |

See [Center Configuration Reference](center-configuration.md)
for every file-backed center configuration, its fields, allowed values, owning
workflow, and change protocol. See
[Clinical Vocabulary Configuration](../administration/clinical-vocabulary.md) for
the detailed manifest-key and analysis-binding contract.

Public assay catalog wording and display structure are database-backed center
content. Use the structured **Admin > Public Assay Catalog** builder to edit
it; JSON is available only for portable import and export. It is not a file in
`center/`.

> **Info: Deployment environment selector**
>
>
> `ENV_NAME` selects the application deployment. It accepts `production`/`prod`,
> `development`/`dev`, `staging`/`stage`, or `testing`/`test`, as does the installer's
> `--environment` option. Coyote4 does not use separate `DEVELOPMENT=1` or `TESTING=1`
> flags. Sample profiles are separate: `production`, `development`, `testing` and
> `validation`. A staging deployment does not assign samples to validation.

`COYOTE4_RUNTIME_MODE` can explicitly select `production`, `development`, or
`testing` protections independently of the deployment label in `ENV_NAME`. It
does not change sample profiles or clinical configuration selection. Without
this override, existing `ENV_NAME` behavior is unchanged. Isolated demonstrations
use `ENV_NAME=testing` with `COYOTE4_RUNTIME_MODE=production` so authentication,
CSRF, persistence, and background workers retain their normal protections.
>

## Browser Entry Points

Each environment exposes a single nginx HTTP entrypoint. Web UI, API, public
pages, and the documentation site are routed through that one port.

| Setting | Meaning |
| --- | --- |
| `COYOTE4_PORT` | Host port exposed by nginx for the selected environment. |
| `SCRIPT_NAME` | Browser-facing mount prefix, for example `/coyote4_dev`. Use an empty string only for root deployments. |
| `PUBLIC_BASE_URL` | Public origin without the script prefix, for example `https://localhost` or `https://example.org`. |

For local development with:

```env
COYOTE4_PORT='6801'
SCRIPT_NAME='/coyote4_dev'
PUBLIC_BASE_URL='https://localhost'
```

the mounted browser URLs are:

| URL | Purpose |
| --- | --- |
| `https://localhost/coyote4_dev/` | Authenticated web UI through Apache or another front proxy. |
| `https://localhost/coyote4_dev/public/catalog` | Public catalog UI. |
| `https://localhost/coyote4_dev/api/v1/docs` | Swagger UI. |
| `https://localhost/coyote4_dev/docs-site/` | MkDocs documentation site. |

When a local nginx proxy is accessed directly, the same paths are available on
`http://localhost:${COYOTE4_PORT}`.

> **Note: Internal service URLs**
>
>
> Redis, Celery broker/result URLs, API health paths, and docs upstream URLs
> are internal service wiring. They are fixed in the application or Compose
> files and are not configured in the center environment file.
>

## Data Mounts

The base Compose stack mounts one center-owned host data root into API, worker,
and beat at `/data`. It does not automatically mount the original host path.
Add input directories in a private Compose override when manifests reference
other absolute paths. See `deploy/compose/docker-compose.storage.example.yml`
for read-only, same-path input mounts.

| Setting | Meaning |
| --- | --- |
| `COYOTE4_DATA_HOST_ROOT` | Host directory mounted by Compose at `/data` in each ingest-capable container. |
| `/data/coyote4_<env>/reports` | Saved report artifacts. |
| `/data/coyote4_<env>/ingest_staging` | Durable staged upload jobs. |
| `/data/coyote4_<env>/copied_sample_files/yaml` | Watched ingest manifests. |

```env
COYOTE4_DATA_HOST_ROOT='/data/coyote4'
ENV_NAME='development'
```

The application creates its environment directory and report/ingest working
folders at startup, using the configured application UID/GID. The supplied root
must already exist and be writable by that user. Environment names map as follows:
`dev`/`development` to `coyote4_dev`, `prod`/`production` to `coyote4_prod`,
`test`/`testing` to `coyote4_test`, and `stage`/`staging` to `coyote4_stage`.
Other labels use `coyote4_<label>`; labels must contain only letters, digits,
underscores, or hyphens. Changing ENV_NAME changes the storage location.

For the example above, the host layout is:

The bind mount is `/data/coyote4:/data`. The application's container directory
`/data/coyote4_dev` therefore corresponds to `/data/coyote4/coyote4_dev` on the
host; it does not create `/data/coyote4_dev` on the host.

```text
/data/coyote4/coyote4_dev/
  reports/
  ingest_staging/
  copied_sample_files/yaml/
```

Saved HTML and PDF files belong under reports; MongoDB stores their records and
artifact references. Back up each environment directory alongside its databases.
Logs retain their separately configured log mount. MongoDB storage is unchanged.
Pipeline input directories are separate read-only mounts and need not be beneath
this application storage root. All environments can use the same host root;
these subdirectories organize storage, but are not an access-control boundary.

### Migrating existing application storage

Stop the environment's API, worker, and beat before copying existing reports,
staged jobs, and watched manifests into the corresponding new directories.
Preserve ownership and relative subdirectories. Keep the original files until
verification is complete. Changing the env file does not move existing data.
Container paths also change from `/data/coyote4/...` to the environment directory;
review stored absolute report/job paths and queued tasks before resuming writers.
Update those references through a reviewed migration before deleting old storage.

Pipeline manifests may use paths relative to the manifest or absolute paths
visible inside the ingest containers. A host path is readable only if an
explicit mount exposes it at the declared location. Stored file paths retain
the pipeline's declared references.

> **Info: Container path contract**
>
>
> Report output, upload staging, and watched manifests use `/data/coyote4_<env>/...`
> locations. Separate source mounts may be read-only; staging and output mounts
> must remain writable. Configure the same input mounts on API, worker, and beat.
>

## Environment Variable Reference

### Application and MongoDB server files

`deploy/env/example.env` configures the API, frontend, workers, proxy, and
integrations. Keep MongoDB connection URIs and logical database names there,
whether MongoDB runs locally, in Docker, or on another server.

`deploy/env/example.mongo-server.env` is only for deploying the MongoDB
containers. It contains server accounts, replica initialization, host storage,
keyfiles, listener ports, UID/GID, and resource limits. The database names and
`COYOTE4_APP_NETWORK` appear in both files because initial grants and networking
must agree. Other settings must not be copied between the two files.

Use `.coyote4_dev_env` for the application and `.coyote4_dev_mongo_env` for
MongoDB. A remote deployment can use `.coyote4_dev_remote_env` and
`.coyote4_dev_remote_mongo_env`. Both files are private and must remain untracked.
Application URIs authenticate with the provisioned application user, not the
MongoDB root account. Updating the files does not alter existing MongoDB users,
move data, or restart containers. For externally managed MongoDB, omit the
server file and MongoDB Compose profiles entirely.

The table covers every variable in `deploy/env/example.env` plus optional
overrides supported by runtime or deployment configuration. TOML and YAML keys are **not**
environment variables and are documented in the linked center-configuration
tables above.

Some environment variables select database instances rather than duplicate
collection configuration. `COYOTE4_DB` is bound to `[primary]`, `IDENTITY_DB`
to `[identity]`, `KNOWLEDGEBASE_DB` to `[knowledgebase]`, and `BAM_DB` to `[bam]` in
`collections.toml`. Physical collection names remain TOML values.

> **Warning: HTTPS session cookies**
>
>
> Session cookies are HTTPS-only whenever the request uses HTTPS. Coyote4
> reads `X-Forwarded-Proto` when it is deployed behind a reverse proxy. Plain
> HTTP remains available only as a local-development fallback and emits an
> API runtime warning. There is no environment variable that can weaken this
> policy in a deployed HTTPS environment.
>

Built-in Mongo-backed knowledgebases are always registered. Their collections
may be empty when a center has not loaded reference data, but repository
registration is not configurable through an environment variable.

Defaults below are for the base application Compose file unless the row names
another consumer. A value explicitly copied from an example is not a default.
For file syntax, precedence, empty values and how to apply edits, use the
[environment file reference](../configuration/environment-file.md).
Database/server settings apply only to the separately selected MongoDB Compose file.

| Variable | Required | Accepted value / units | Default when omitted | Purpose |
| --- | --- | --- | --- | --- |
| `ENV_NAME` | Required by Compose | `production`/`prod`, `development`/`dev`, `staging`/`stage`, or `testing`/`test` | None; a nonempty value is required | Selects deployment behavior and labels audit/log context; independent of sample profiles. Set it explicitly in copied env files so operators can identify the target immediately. |
| `COYOTE4_RUNTIME_MODE` | Optional | `production`, `development`, `testing` | Derived from `ENV_NAME` | Explicit process protections; does not change clinical assay environment selection. |
| `COYOTE4_DATA_ROOT` | Optional | Absolute filesystem path | `/data` | Base for environment-specific stored files. Native demo launchers select a private directory. |
| `COYOTE4_RESULT_ROOTS` | Optional | Comma-separated absolute directories visible to the API, such as `/results,/archive/results`. Entries must be below `/` and contain no `..` components. | Empty (only `COYOTE4_DATA_ROOT` is trusted) | Adds trusted directories for registered CNV plot files. Both the stored path and the resolved symlink destination must lie within trusted directories. In Docker, use the paths inside the container. |
| `COYOTE4_DB` | Required by application Compose | MongoDB database name | None; a nonempty value is required | Environment-specific primary database, independent of the URI path and authSource. |
| `IDENTITY_DB` | Required by application Compose | MongoDB database name | None; a nonempty value is required | Users, RBAC, sessions, and audit. Never share this namespace between environments on the same deployment; notifications remain in the primary database. |
| `KNOWLEDGEBASE_DB` | Required by application Compose | MongoDB database name | None; a nonempty value is required | Shared platform datasets on `KNOWLEDGEBASE_MONGO_URI`; no per-environment copy unless explicitly configured. |
| `BAM_DB` | Required by application Compose | MongoDB database name | None; a nonempty value is required | BAM-service database used for sample BAM lookups. |
| `ORGANIZATION_NAME` | No; default `Coyote4` | Center/service display name | `Coyote4` | Used on login, public, contact, and support pages. |
| `LOCAL_TIME_ZONE` | No; default `UTC` | IANA timezone such as `Europe/Stockholm` | `UTC` | Local display timezone for browser-rendered dates and container-local schedules. Database timestamps remain UTC. |
| `SECRET_KEY` | Yes | Random secret; deployment validation requires at least 16 characters | None | Signs invite and password-reset action tokens. Browser sessions are opaque, server-stored tokens and do not use this value. |
| `INTERNAL_API_TOKEN` | Yes | Random token; deployment validation requires at least 16 characters | None | Authenticates trusted service-to-service internal API calls through the internal-token header. |
| `PASSWORD_TOKEN_SALT` | Yes | Random salt; deployment validation requires at least 16 characters | None | Separates invite and password-reset token signing from other application signing operations. |
| `COYOTE4_PORT` | No; selected Compose profile | Host port | `5815` | One exposed nginx entrypoint for UI, API, public pages, and docs. |
| `SCRIPT_NAME` | No; default empty | Empty string or `/prefix` | Empty string | Public URL mount prefix used by browser routing and generated links. |
| `PUBLIC_BASE_URL` | Required by Compose | Public origin without `SCRIPT_NAME` | None; a nonempty value is required | Origin used for links generated outside an active browser request, such as password reset email links. |
| `COYOTE4_CONTAINER_MEM_LIMIT` | No | Compose memory value | `2g` | Shared default for frontend, docs, Redis, and proxy; API, worker, beat, and monitor use their own limits. |
| `COYOTE4_APP_TMP_SIZE` | No | Docker tmpfs size, such as `512m` | `512m` | Per-container ceiling for temporary files in the modern API, workers, beat and monitor. Size it with the container memory limit and concurrent uploads or sorts. |
| `COYOTE4_CONTAINER_CPU_LIMIT` | No | Compose CPU value | `2.0` | Shared default for frontend, docs, Redis, and proxy; not a stack-wide limit. |
| `COYOTE4_API_CPU_LIMIT` | No | CPU cores | `2.0` | API container CPU limit. |
| `COYOTE4_API_MEM_LIMIT` | No | Compose memory value | `2g` | API container memory limit. |
| `COYOTE4_WORKER_CPU_LIMIT` | No | CPU cores | `2.0` | CPU limit per worker container, shared by its child processes. |
| `COYOTE4_WORKER_MEM_LIMIT` | No | Compose memory value | `2g` | Memory limit per worker container. |
| `COYOTE4_MAINTENANCE_CPU_LIMIT` | No | CPU cores | `1.0` | CPU limit for the default-queue maintenance worker. |
| `COYOTE4_MAINTENANCE_MEM_LIMIT` | No | Compose memory value | `1g` | Memory limit for the maintenance worker. |
| `COYOTE4_BEAT_CPU_LIMIT` | No | CPU cores | `0.25` | Beat scheduler CPU limit. |
| `COYOTE4_BEAT_MEM_LIMIT` | No | Compose memory value | `256m` | Beat scheduler memory limit. |
| `COYOTE4_MONITOR_CPU_LIMIT` | No | CPU cores | `0.5` | Log and error-email monitor CPU limit. |
| `COYOTE4_MONITOR_MEM_LIMIT` | No | Compose memory value | `512m` | Monitor memory limit. |
| `COYOTE4_APP_NETWORK` | Yes | Existing Docker network name | None; a nonempty value is required | External network shared by the UI, API, worker, scheduler, Redis, documentation, and reverse proxy. Compose requires this network and never creates it. Use one network per deployment environment. |
| `MONGO_ROOT_USERNAME` | Self-hosted MongoDB | Username | Empty string (separate MongoDB Compose) | MongoDB administrative username used only for database deployment and maintenance. |
| `MONGO_ROOT_PASSWORD` | Self-hosted MongoDB | Secret password | Empty string (separate MongoDB Compose) | MongoDB administrative password. |
| `MONGO_APP_USER` | Self-hosted MongoDB | Username | Empty string (separate MongoDB Compose) | Application MongoDB username created during first database initialization. |
| `MONGO_APP_PASSWORD` | Self-hosted MongoDB | Secret password | Empty string (separate MongoDB Compose) | Application MongoDB password. |
| `COYOTE4_MONGO_URI` | Yes | MongoDB URI | None; a nonempty value is required | API, worker, and beat MongoDB connection string. It must target a replica set or sharded cluster and include `replicaSet=<name>` for a replica set. |
| `IDENTITY_MONGO_URI` | Defaults to app URI | MongoDB URI | Empty in Compose; application uses `COYOTE4_MONGO_URI` | Effective identity endpoint, including when inherited. Production requires authentication and server-enforced append-only access to retained audit events. See [runtime privileges](../operations/audit-and-logging.md#runtime-database-privileges). |
| `KNOWLEDGEBASE_MONGO_URI` | Defaults to app URI | MongoDB URI | Empty in Compose; application uses `COYOTE4_MONGO_URI` | Independent shared knowledgebase endpoint. Prefer a reader account for normal application access. |
| `COYOTE_INSTALL_KB_URI` | Optional in the installer's `--env-file` | Full MongoDB URI | Uses the runtime knowledgebase login when empty | Maintenance login for knowledgebase index writes and fresh reference installation. Use the same hosts and replica set as the runtime connection and protect the file with mode `600`. An explicit `--knowledgebase-maintenance-uri-file` takes precedence. |
| `BAM_MONGO_URI` | Defaults to app URI | MongoDB URI | Empty in Compose; application uses `COYOTE4_MONGO_URI` | Independent BAM-service endpoint. |
| `MONGO_COMMAND_SAMPLE_RATE` | No | Fraction from 0 to 1 | `0` | Fraction of completed data commands logged with command name, duration, outcome and application operation or worker task. Zero disables the listener. Set in the application env. |
| `MONGO_MAX_POOL_SIZE` | No | Positive integer | `100` | Maximum PyMongo connections per application process. Size this with `API_WORKERS` and MongoDB capacity. |
| `MONGO_MIN_POOL_SIZE` | No | Non-negative integer | `0` | Minimum idle PyMongo connections retained per process. |
| `MONGO_CONNECT_TIMEOUT_MS` | No | Milliseconds | `10000` | Maximum time allowed to establish a MongoDB socket. |
| `MONGO_SERVER_SELECTION_TIMEOUT_MS` | No | Milliseconds | `30000` | Maximum time allowed to find a suitable replica-set member. |
| `MONGO_WAIT_QUEUE_TIMEOUT_MS` | No | Milliseconds | `10000` | Maximum wait for a pooled connection before failing the request. |
| `MONGO_READ_CONCERN_LEVEL` | No | MongoDB read-concern level | `majority` | Consistency level used by application database reads. |
| `MONGO_WRITE_CONCERN_W` | No | `majority` or an acknowledgement count | `majority` | Replica acknowledgement required for application writes. |
| `MONGO_WRITE_CONCERN_JOURNAL` | No | `1` or `0` | `1` | Requires acknowledged writes to reach the journal. |
| `COYOTE4_MONGO_DATA_HOST_ROOT` | Self-hosted MongoDB | Absolute host path | `/srv/coyote4/mongo/data` (separate MongoDB Compose) | Persistent host directory bind-mounted at `/data/db`. |
| `COYOTE4_MONGO_BACKUP_HOST_ROOT` | Only with the optional backup overlay | Existing absolute host directory | None; a nonempty value is required (separate MongoDB Compose) | Mounted at `/backup` only when `docker-compose.mongo-backup.yml` is included. Omit the variable and overlay when backups are handled externally. |
| `COYOTE4_MONGO_KEYFILE_HOST_PATH` | Self-hosted MongoDB | Absolute host path | `/srv/coyote4/mongo/keyfile` (separate MongoDB Compose) | Replica-set keyfile used for member authentication. |
| `MONGO_UID`, `MONGO_GID` | Both Mongo Compose profiles | Positive numeric host UID/GID | None; a nonempty value is required (separate MongoDB Compose) | Required database owner IDs; used by MongoDB, health checks, and initializers in modern and legacy Compose. |
| `MONGO_CONTAINER_MEMSWAP_LIMIT` | No | Positive Docker byte size | Same as the physical limit through the installer | Combined RAM and swap for each bundled MongoDB container. For 8 GiB RAM and 2 GiB additional swap, set `10g`. Set in the MongoDB server env. |
| `MONGO_CONTAINER_MEM_LIMIT` | No | Memory limit | `8g` (separate MongoDB Compose) | Per-container memory limit for MongoDB servers and initialization jobs. Set in the server env. |
| `MONGO_CONTAINER_CPU_LIMIT` | No | CPU count | `4.0` (separate MongoDB Compose) | Per-container CPU limit for MongoDB servers and initialization jobs. Set in the server env. |
| `KNOWLEDGEBASE_REPLICA_SET_NAME` | Optional `mongo-kb` profile | Replica-set identifier | `coyote4-kb-rs` (separate MongoDB Compose) | Independent KB replica-set name, default `coyote4-kb-rs`. |
| `KNOWLEDGEBASE_REPLICA_MEMBER_HOST` | Optional `mongo-kb` profile | `host:port` | `mongo-kb:27017` (separate MongoDB Compose) | Advertised KB member address, default `mongo-kb:27017`. |
| `KNOWLEDGEBASE_MONGO_DATA_HOST_ROOT` | Optional `mongo-kb` profile | Absolute host path | `/srv/coyote4/mongo-kb/data` (separate MongoDB Compose) | One persistent dbPath for the KB instance, separate from app MongoDB storage. |
| `KNOWLEDGEBASE_MONGO_KEYFILE_HOST_PATH` | Optional `mongo-kb` profile | Secret file path | `/srv/coyote4/mongo-kb/keyfile` (separate MongoDB Compose) | Member authentication keyfile for the KB replica set. |
| `KNOWLEDGEBASE_MONGO_ROOT_USERNAME`, `KNOWLEDGEBASE_MONGO_ROOT_PASSWORD` | Optional `mongo-kb` profile | Administrative credentials | Empty string (separate MongoDB Compose) | First-time database provisioning only. |
| `KNOWLEDGEBASE_MONGO_APP_USER`, `KNOWLEDGEBASE_MONGO_APP_PASSWORD` | Optional `mongo-kb` profile | Reader credentials | Empty string (separate MongoDB Compose) | Normal KB application user, created in admin on first initialization. |
| `MONGO_REPLICA_SET_NAME` | Self-hosted MongoDB | Replica-set identifier | `coyote4-rs` (separate MongoDB Compose) | Persistent MongoDB replica-set name, normally `coyote4-rs`. |
| `MONGO_REPLICA_MEMBER_HOST` | Self-hosted MongoDB | `host:port` | `mongo-app:27017` (separate MongoDB Compose) | Stable member address stored in replica-set metadata. It must resolve from both MongoDB and application containers. |
| `COYOTE4_MONGO_PORT` | Optional Docker MongoDB | Host port | `27017` (separate MongoDB Compose) | Host port published by the independently deployed MongoDB container. It is not used by the application when `COYOTE4_MONGO_URI` targets another MongoDB service. |
| `COYOTE4_MONGO_BIND_ADDRESS` | Optional Docker MongoDB | Comma-separated host IP addresses | `127.0.0.1` (separate MongoDB Compose) | With `install.sh mongo`, publish the same host port on each listed IPv4 or IPv6 address. Raw Compose accepts one address. Service URIs remain independently configured. |
| `CACHE_REQUIRED` | No | `1` or `0` | `1` | Requires Redis at startup when `1` (default). Set `0` only to allow an intentional degraded no-op cache when Redis is unavailable. |
| `CACHE_REDIS_CONNECT_TIMEOUT` | No | Seconds | `1.0` | Redis connection timeout. |
| `CACHE_REDIS_SOCKET_TIMEOUT` | No | Seconds | `1.0` | Redis socket timeout. |
| `CACHE_REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Application deployment | Explicit `redis://` or verified `rediss://` URLs | None | Cache, task broker and task results; usually database numbers 0, 1 and 2. Use addresses reachable from the selected application runtime. |
| `REDIS_PASSWORD` | Redis server deployment only | At least 16 characters; percent-encode special characters in client URLs | None | Server authentication. Not loaded from the server file into application configuration. |
| `COYOTE4_REDIS_VOLUME` | Docker Redis server | Persistent Docker volume name | None | Retain the existing name when separating an existing bundled Redis deployment. |
| `COYOTE4_REDIS_PORT`, `COYOTE4_REDIS_BIND_ADDRESS` | Docker Redis server | Published port/interface | `6379`, `127.0.0.1` | Allows native clients to use the independent Redis container. |
| `COYOTE4_REDIS_TLS_DIR` | Redis TLS overlays | Absolute certificate directory | None | Client overlay mounts `ca.crt`; server overlay mounts CA, server certificate and key. See [certificate setup](../operations/redis-tls.md). |
| `DASHBOARD_METRIC_CACHE_TTL_SECONDS` | No | Seconds | `300` | Freshness limit for each independently cached dashboard metric. A request for a stale metric queues its refresh for the current access scope. |
| `DASHBOARD_METRIC_CACHE_RETENTION_SECONDS` | No | Seconds | `3600` | Redis retention for unused dashboard metric entries. This must be at least as long as the freshness limit. |
| `API_WORKERS` | No | Positive integer | `1` | Uvicorn process count per API container. The built-in Prometheus counters are process-local, so the supported deployment uses one process per container. Scale with additional API containers only when the external monitoring stack aggregates each instance separately. |
| `COYOTE4_INGRESS_MODE` | Production | `docker-proxy`, `trusted-proxy`, `direct` | Set by Docker | Native proxies require an explicit peer list. For direct TLS, set the list explicitly empty. Production requires an HTTPS public origin. |
| `FORWARDED_ALLOW_IPS` | Review for proxied deployments | Trusted proxy IPs or CIDRs | `127.0.0.1` | Uvicorn's trust list for forwarded headers. Configure the actual ingress proxy or dedicated proxy network; do not use `*`. |
| `COYOTE4_NGINX_PUBLIC_SCHEME` | Review for TLS deployments | `http` or `https` | `http` | Scheme emitted by Nginx in `X-Forwarded-Proto`; `https` also enables HSTS. This does not configure TLS itself. Use `https` only behind a TLS-enforcing entrypoint. |
| `API_SESSION_COOKIE_NAME` | No; default `coyote4_api_session` | Cookie name | `coyote4_api_session` | Browser API session cookie name. Override it when multiple mounted environments share one browser origin. |
| `API_SESSION_ACTIVITY_INTERVAL_SECONDS` | No | Positive seconds | `60` | Minimum interval between session activity writes. Activity displays can lag by this interval. Expiration and current permissions are checked on each lookup. |
| `API_SESSION_TTL_SECONDS` | No | Seconds | `43200` | Browser API session lifetime. |
| `API_SESSION_COOKIE_SAMESITE` | No | `lax`, `strict`, or `none` | `lax` | Browser session cookie SameSite policy. |
| `AUDIT_RETENTION_DAYS` | No | Days | `730` | Audit event retention window. |
| `LOG_FILE_ENABLED` | No | `1` or `0` | `1` | Enables on-disk JSONL logs in addition to stdout. |
| `LOG_RETENTION_DAYS` | No | Days | `30` | Disk log retention window. |
| `LOG_GZIP_AFTER_DAYS` | No | Days | `7` | Age after which nightly maintenance gzips old logs. |
| `LOG_LEVEL` | No | Python logging level | Wrapper: `INFO` in production, `DEBUG` otherwise | Minimum runtime log level. |
| `ERROR_EMAIL_GROUP` | No | Role ID | `monitoring_group` | Recipient role for operational error emails; requires configured mail delivery. |
| `COYOTE4_LOGS_HOST_ROOT` | Yes | Absolute host path | None; a nonempty value is required | Shared host log directory bind-mounted at `/app/logs` in the API, worker, and beat containers. |
| `COYOTE4_UID` | No | Positive integer | `10001` | Numeric UID used by application containers. The data and log host roots must be writable by this UID or its configured group. |
| `COYOTE4_GID` | No | Positive integer | `10001` | Numeric GID used by application containers. Use group ownership when direct UID ownership is unsuitable. |
| `NOTIFICATION_RETENTION_DAYS` | No | Days | `180` | Personal/workflow notification visibility window; records are retained. Broadcast expiry is set by its sender. |
| `COYOTE4_DATA_HOST_ROOT` | Yes | Host path | None; a nonempty value is required | Host data root mounted into containers at `/data`. |
| `COYOTE4_CENTER_CONFIG_HOST_DIR` | Yes for a center deployment | Absolute host directory | `../../api/src/coyote_api/config/examples/center` | Persistent center files mounted read-only into API, worker, beat, and monitor; also supplied to the docs build. Host-run commands use this directory when `COYOTE4_CENTER_CONFIG_DIR` is unset or blank. Bundled examples are the development fallback. |
| `COYOTE4_CENTER_CONFIG_DIR` | Optional process override | Directory path | Host process: `COYOTE4_CENTER_CONFIG_HOST_DIR`, then bundled `api/src/coyote_api/config/examples/center`; Compose: fixed `/app/center-config` | Overrides the center directory for a process. Usually omit it from the environment file: Compose sets its container path automatically, and host-run commands inherit the host directory. It is not a database or secrets directory. |
| `CELERY_LOG_LEVEL` | No | Logging level | Wrapper: selected `LOG_LEVEL` | Celery worker log level. |
| `CELERY_WORKER_CONCURRENCY` | No | Positive integer | `2` | Celery worker process concurrency. |
| `CELERY_MAINTENANCE_CONCURRENCY` | No | Positive integer | `2` | Maintenance worker process concurrency, independent of ingestion. |
| `CELERY_TASK_TIME_LIMIT` | No | Seconds | `7200` | Hard Celery task timeout. |
| `CELERY_TASK_SOFT_TIME_LIMIT` | No | Seconds | `6900` | Soft Celery task timeout. |
| `CELERY_RESULT_EXPIRES` | No | Seconds | `86400` | Celery result expiry. |
| `CELERY_WORKER_PREFETCH_MULTIPLIER` | No | Positive integer | `1` | Celery prefetch control. Use `1` for long ingest tasks. |
| `CELERY_INSPECTION_TIMEOUT_SECONDS` | No | Seconds | `1.5` (runtime-only; not forwarded by base Compose) | Maximum wait for each Celery worker-inspection request shown in application controls. |
| `COYOTE4_MAINTENANCE_HOUR` | No | `0` to `23` | `0` | Local hour for scheduled maintenance. |
| `COYOTE4_INGEST_WATCH_ENABLED` | No | `1` or `0` | `0` | Enables scheduled watch-folder ingest. |
| `INGEST_COLLECTION_UPLOAD_MAX_BYTES` | No | Positive byte count | `67108864` (runtime-only; not forwarded by base Compose) | Maximum collection-upload size, applied to compressed and expanded bytes. Oversized JSON/NDJSON uploads return HTTP 413. |
| `COYOTE4_INGEST_WATCH_FILENAME` | No | File name or glob | `coyote4.yaml` | Manifest name pattern, for example `coyote4.yaml` or `*.yaml`. |
| `COYOTE4_INGEST_DONE_SUFFIX` | No | File suffix | `.done` | Suffix applied after successful watch-folder ingest. |
| `COYOTE4_INGEST_FAILED_SUFFIX` | No | File suffix | `.failed` | Suffix applied after failed watch-folder ingest. |
| `COYOTE4_INGEST_WATCH_INTERVAL_SECONDS` | No | Seconds | `30` | Beat interval for watch-folder scanning. |
| `COYOTE4_INGEST_WATCH_UPDATE_EXISTING` | No | `1` or `0` | `0` | Allows watch ingest to replace an existing sample. |
| `COYOTE4_INGEST_WATCH_INCREMENT` | No | `1` or `0` | `0` | Enables incremental naming behavior where supported. |
| `AUTHENTICATION_PROVIDERS` | No | Comma-separated list of implemented providers: `local`, `ldap`, for example `local` or `local,ldap` | Empty; configured clinical vocabulary providers | Login-provider override; Compose defaults to `local,ldap`. A host-run process without this setting uses the configured TOML list. |
| `LDAP_HOST` | When LDAP is enabled for this deployment | Hostname or URI | Empty string | LDAP server host. A missing value does not block API startup; an LDAP login returns a configuration error until it is supplied. |
| `LDAP_PORT` | No | Empty or port `1`-`65535` | Empty; URI port when present, otherwise `636` with SSL or `389` | Overrides a URI port. When empty, uses the URI port or defaults to 389 for LDAP and 636 for LDAPS. |
| `LDAP_USE_SSL` | No | Boolean | `0` | Implicit TLS from connection establishment. An `ldaps://` host also selects this mode. |
| `LDAP_USE_TLS` | No | Boolean | `1` | StartTLS before search-account and user binds on a non-LDAPS connection. Ignored when implicit TLS is selected. |
| `LDAP_CONNECT_TIMEOUT` | No | Positive seconds | `10` | Bounds connection establishment and socket receive waits. |
| `LDAP_VERIFY_CERT` | No | Boolean | `1` | Set `0` to disable server certificate and hostname verification. TLS encryption remains controlled by `LDAP_USE_TLS` and `LDAP_USE_SSL`. |
| `LDAP_CA_CERTS_FILE` | No | Empty or container-visible PEM CA bundle path | Empty string | Empty uses system CA trust. A center-issued CA bundle must be mounted read-only into the API container. Used when certificate verification is enabled. |
| `LDAP_BASE_DN` | LDAP deployments | Distinguished name | Empty string | Complete LDAP search base, including any intended user subtree. |
| `LDAP_USER_LOGIN_ATTR` | LDAP deployments | Attribute name, usually `mail` | `mail` | LDAP login lookup attribute. |
| `LDAP_BINDDN` | Directory search with a service account | Distinguished name | Empty string | Read-only search-account identity; configure together with `LDAP_SECRET`, or leave both empty for anonymous search if the directory permits it. |
| `LDAP_SECRET` | When `LDAP_BINDDN` is supplied | Secret password | Empty string | Directory search-account password, not the password entered by the person logging in. |
| `GENS_URI` | No | URL | Empty string | Optional Gens integration. |
| `IGV_URI` | No | URL | Empty string | Optional IGV integration. |
| `IGV_DATA_ROOT` | No | Workstation path prefix | Empty string | Root prepended to ASP-resolved relative paths, for example `/R:` or `/mnt/alignments`; independent of API mounts. Assay folders and BED files are configured in ASP `igv`. |
| `ONCOKB_PUBLIC_LOOKUPS_ENABLED` | No | `1` or `0` | `1` | Enables public OncoKB detail lookups and the administrator-triggered HGNC-backed reference refresh. |
| `ONCOKB_REQUEST_TIMEOUT_SECONDS` | No | Seconds | `3.0` | Timeout for all public OncoKB requests, including the reference refresh. |
| `CLINPGX_PUBLIC_LOOKUPS_ENABLED` | No | `1` or `0` | `1` | Enables ClinPGx lookup buttons. |
| `CLINPGX_REQUEST_TIMEOUT_SECONDS` | No | Seconds | `3.0` | ClinPGx request timeout. |
| `SMTP_HOST` | Mail deployments | Hostname | Empty string | SMTP relay host. |
| `SMTP_PORT` | Mail deployments | Port | `587` | SMTP relay port. |
| `SMTP_USERNAME` | Mail deployments | Username or empty | Empty string | SMTP username if required. |
| `SMTP_PASSWORD` | Mail deployments | Secret password or empty | Empty string | SMTP password if required. |
| `SMTP_USE_TLS` | Mail deployments | `1` or `0` | `1` | Enables STARTTLS. |
| `SMTP_USE_SSL` | Mail deployments | `1` or `0` | `0` | Enables implicit SSL. |
| `SMTP_FROM_EMAIL` | Mail deployments | Email address | `no-reply@coyote4.local` | Unmonitored sender for account invitations and general messages. |
| `SMTP_SECURITY_FROM_EMAIL` | Mail deployments | Email address | `security@coyote4.local` | Unmonitored sender for password and account-security messages. |
| `SMTP_INFO_FROM_EMAIL` | Mail deployments | Email address | `info@coyote4.local` | Unmonitored sender for broadcasts. Configure all senders on a relay-authorized center domain in production. |
| `SMTP_FROM_NAME` | Mail deployments | Display name | `Coyote4` | Sender display name. |
| `PASSWORD_TOKEN_TTL_SECONDS` | No | Seconds | `3600` | Invite/reset token lifetime. |
| `COYOTE4_BIND_ADDRESS` | No | Host interface | `127.0.0.1` | Bind the public Nginx listener to the intended interface. |
| `COYOTE4_NGINX_TRUSTED_PROXIES` | No | Comma-separated IPs or CIDRs | Empty | Upstream organizational proxies permitted to supply client addresses. Configure only dedicated proxy addresses. |
| `LEGACY_INGEST_ENVIRONMENTS` | Required for legacy ingest | Comma-separated clinical environments | Unset | A submission must match both an assigned assay and an environment. |
| `LEGACY_INGEST_ASSAYS` | Required for legacy ingest | Comma-separated explicit assay IDs | Unset | Restrict synchronous legacy submission to the listed assays during transition. Managed tokens use their own grants. |
| `LEGACY_INGEST_ENABLED` | No | Boolean | `0` | Enables existing synchronous static and signed ingest credentials. Managed credentials and token-protected metrics are independent. |
| `INGEST_SIGNING_KEY` / `INGEST_SIGNING_KEY_FILE` | No | Private secret | Unset | An explicitly configured ingest signing key must be at least 16 characters and distinct from session, internal, metrics and ingest bearer credentials. Rotating it invalidates previously signed ingest tokens. |
| `SECRET_KEY_FILE` / `INTERNAL_API_TOKEN_FILE` / `PASSWORD_TOKEN_SALT_FILE` | No | Absolute file path | Unset | Alternative to the corresponding inline credential. Mount the file readable only by the service UID, with mode 0400 or 0600. Both sources together reject startup. |
| `API_BODY_LIMIT_BYTES` | No | Positive integer bytes | 16777216 | Maximum ordinary request body at Nginx and the ASGI parser, including streamed requests on native installations. |
| `API_INGEST_BODY_LIMIT_BYTES` | No | Positive integer bytes | 209715200 | Maximum body for registered bundle and collection upload operations. Archive and expanded-content checks also apply. Set explicitly before upgrading a direct client that submits larger payloads. |
| `METRICS_API_TOKEN` / `METRICS_API_TOKEN_FILE` | Optional | Private credential | Unset | Dedicated token for the protected metrics scrape. An unset credential disables scraping. |
| `LEGACY_INGEST_TOKEN` / `LEGACY_INGEST_TOKEN_FILE` | Optional during migration | Private credential | Unset | Only for previously supported synchronous ingestion with the internal header when legacy submission is enabled. Choose a value distinct from the reference, metrics, and signing credentials. |
| `AUTH_KDF_CONCURRENCY` | No | Integer from 1 to 16 | `2` | Maximum simultaneous local password hash computations per process. Budget for the largest supported stored verifier (128 MiB) per slot, plus normal process memory. Saturation returns a temporary availability error. |
| `AUTH_PASSWORD_SCHEME` | No | `argon2id` or `scrypt` | `argon2id` | Selects the writer for local credentials. Use `scrypt` during a rolling upgrade until every API can verify Argon2id and a compatible rollback image is retained. |
| `AUTH_ARGON2_MEMORY_KIB` | No | 32768, 65536 or 131072 KiB | `65536` | New local password hashes use Argon2id with three passes and one lane. Existing supported scrypt and PBKDF2 hashes upgrade on successful local login. |
| `AUTH_FAILURE_FLOOR_MS` | No | 100 to 2000 milliseconds | `250` | Minimum time before returning a credential denial. Includes the elapsed verification time. Successful logins, admission rejections and outages have their usual response times. Tune using local and directory measurements. |
| `AUTH_IP_BURST` | No | Positive integer | `50` | Requests per IP before progressive credential throttling. |
| `AUTH_ACCOUNT_BURST` | No | Positive integer | `8` | Requests per account or recovery-token bucket before throttling. |
| `AUTH_PAIR_BURST` | No | Positive integer | `5` | Requests per IP and account pair before throttling. |
| `AUTH_WINDOW_SECONDS` | No | Integer from 1 to 3600 | `300` | Lifetime in seconds of each credential admission counter. Rejections do not prolong the lifetime. |
| `API_PREAUTH_REQUESTS_PER_WINDOW` | No | Positive integer | `2400` | Per-client-IP budget before session lookup, using the API rate limit window. Size for clients sharing a trusted proxy or NAT. |
| `API_RATE_LIMIT_ENABLED` | No | `1` or `0` | `1` | Enables API rate limiting. |
| `API_RATE_LIMIT_REQUESTS_PER_MINUTE` | No | Positive integer | `600` | Authenticated request bucket capacity. The configured window determines the sustained refill rate. |
| `API_RATE_LIMIT_WINDOW_SECONDS` | No | Seconds | `60` | Time to replenish a fully depleted request bucket. The IP and authenticated budgets refill continuously. |
| `API_CSRF_ENABLED` | No | `1` or `0` | `1` | Enforces a per-session CSRF header for cookie-authenticated mutation requests. Keep enabled outside isolated tests. |

### Internal wiring and build metadata

| Key | Requirement/default | Meaning and edit policy |
| --- | --- | --- |
| `COYOTE4_IMAGE_TAG` | Set by the version-aware wrapper | Application version from `release.toml`, with environment suffix outside production. Not a center setting. |
| `COYOTE4_SDK_ARTIFACT_DIR` | Modern Docker or native production artifact directory; `.release/sdk` when omitted | Stage all five selected wheels and their accepted release record. Compose 1.29 uses the fixed build-context directory `.release/sdk`. Development and staging can build from source. |
| `GIT_COMMIT` | Installer defaults to the current checkout commit | Image source revision. Production requires the full commit to match the clean checkout and the verified release record. |
| `BUILD_TIME` | Optional build value; `unknown` when omitted | Build timestamp embedded in the API image. |
| `CACHE_REDIS_URL` | Compose constructs authenticated Redis database `/0` | Cache connection. Setting this in the private env file alone does not override the Compose value. |
| `CELERY_BROKER_URL` | Compose constructs authenticated Redis database `/1` | Job queue connection; same override restriction. |
| `CELERY_RESULT_BACKEND` | Compose constructs authenticated Redis database `/2` | Task result connection; same override restriction. |
| `LOG_ROOT` | Compose fixes `/app/logs`; host runtime defaults to `logs` | Container log path. Select the host location with `COYOTE4_LOGS_HOST_ROOT`. |
| `LOG_SERVICE_NAME` | Set per service by Compose; runtime default `api` | Service label used for log routing. Not a center override. |
| `KNOWLEDGEBASE_MONGO_BIND_ADDRESS` | Separate MongoDB Compose default `127.0.0.1` | Host IP address or comma-separated addresses for the independent KB server through `install.sh mongo --knowledgebase`. Each uses `KNOWLEDGEBASE_MONGO_PORT`. |
| `KNOWLEDGEBASE_MONGO_PORT` | Separate MongoDB Compose default `27018` | Host port for that optional KB server. Application connections still use their explicit URI. |

API request throttling uses the `API_RATE_LIMIT_*` settings. There is no separate
application limiter for frontend pages or documentation assets; configure that
policy at the ingress proxy. Configure center DNS through Docker or a private
Compose service `dns` override rather than an application environment variable.

The browser UI and API are served from the same origin. The API does not configure
CORS response headers or an environment-controlled cross-origin allowlist.
`PUBLIC_BASE_URL` controls generated links, not browser cross-origin permissions.

### LDAP Authentication

LDAP login requires an existing active Coyote4 account in the configured identity
database. Its `auth_type` must include `ldap`; the login identifier is matched to
the account's email. The directory verifies the password, while Coyote4 owns role,
permission, assay, and environment assignments. LDAP login does not automatically
create an account or copy directory groups into roles.

1. Enable `ldap` in `AUTHENTICATION_PROVIDERS` alongside `local` when local recovery
   accounts are needed.
2. Configure `LDAP_HOST`, the complete `LDAP_BASE_DN`, and `LDAP_USER_LOGIN_ATTR`.
   The default attribute is `mail`; another attribute must contain the same login
   identifier as the Coyote4 account email. To restrict search to a subtree, use
   a full base such as `ou=people,dc=example,dc=org`. A search-account DN is not a
   substitute for the search base.
3. Supply both `LDAP_BINDDN` and `LDAP_SECRET` for service-account lookup, or leave
   both empty only when anonymous searches are supported by the directory.
4. Select a transport and configure CA trust. Recreate the API after changing
   configuration. Setting a CA path does not mount the file into the container.

| Transport | `LDAP_HOST` example | `LDAP_USE_SSL` | `LDAP_USE_TLS` | Default port |
| --- | --- | --- | --- | --- |
| LDAP with StartTLS | `ldap://directory.example.org` | `0` | `1` | 389 |
| LDAPS | `ldaps://directory.example.org` | `1` | `0` | 636 |

Both transport flags accept `1`, `true`, `yes`, or `on` for true, and `0` or
`false` for false. LDAPS takes precedence and never attempts a second StartTLS
upgrade. With a plain LDAP host and both flags disabled, binds are unencrypted;
do not use that configuration for production credentials.

The API searches with an escaped equality filter, requires exactly one matching
entry, and then binds using its DN and the submitted password. Missing or ambiguous
entries, failed binds, timeouts, and LDAP errors deny login. Searches and binds are
read-only; automatic referrals are disabled so credentials are not forwarded to
another directory endpoint. Connections are unbound after use. Directory passwords
are not stored in Coyote4.

By default, TLS verifies the server certificate and hostname using system trust or
`LDAP_CA_CERTS_FILE`. A private directory CA must be trusted by the API container;
a client certificate is not required merely to verify the server. Set
`LDAP_VERIFY_CERT=0` for an explicit deployment exception. This retains configured
TLS encryption but disables certificate-chain, expiry, and hostname checks, so the
directory server's identity is not verified. See the
[ldap3 transport reference](https://ldap3.readthedocs.io/en/latest/ssltls.html)
for the underlying TLS behavior.

Before enabling LDAP for users, verify a valid login, an incorrect password,
an unregistered account, an inactive account, and a certificate-trust failure in
the target deployment. Automated tests use a synthetic in-memory directory and
mocked transport failures; they do not establish center network or CA readiness.

### Fixed application defaults

The following values are application contracts and are intentionally not
included in the center environment file: the API log service label (`api`),
the Celery queues (`default` and `ingest`), and the public API roots for
OncoKB and ClinPGx. They are defined in the application configuration so every
deployment uses the same supported service behavior.

> **Tip: Generating secrets**
>
>
> Generate each secret independently. A practical local command is
> `openssl rand -hex 32`. Use longer token-safe values if your center policy
> requires them. Do not reuse the same value across environments.
>

## Values Not Stored In Env Files

The following values are intentionally derived or internal:

| Value | Source |
| --- | --- |
| Application version | `release.toml`, read by `api/src/coyote_api/version.py`; compose wrappers export this transiently for image names. |
| Git commit and build time | Build metadata injected by CI or compose wrappers, not hand-edited env values. |
| Redis URLs and Celery broker/result URLs | Internal Compose wiring through `redis`: cache uses database 0, broker database 1, and task results database 2. |
| API health path | Fixed endpoint `/api/v1/health`. |
| Documentation/help URL | Derived as `${PUBLIC_BASE_URL}${SCRIPT_NAME}/docs-site/`. |
| Repository and issue links | `api/src/coyote_api/config/application_metadata.py`; these are repository-owned product links. |
| API session and audit collection names | The `api_sessions_collection` and `audit_events_collection` mappings under `[identity]` in `collections.toml`. Both collections are stored in `IDENTITY_DB`. |
| Container data root | Fixed container path `/data`; only the host root is configurable. |
| MANE transcript reference data | The `hgnc_collection` in `KNOWLEDGEBASE_DB`. It supplies MANE and clinical transcript metadata used by transcript selection; the database endpoint is configured with `KNOWLEDGEBASE_MONGO_URI`. |

## Timestamp Display

All persisted timestamps are stored as UTC values in MongoDB and audit records.
The React UI converts those timestamps to the configured `LOCAL_TIME_ZONE`
before showing absolute dates, detailed audit timestamps, comment timestamps,
report dates, and admin table dates. Relative labels such as `7 d ago` are
calculated from the same UTC instant.

> **Info: Timezone value**
>
>
> Use an IANA timezone name, for example `Europe/Stockholm`. Do not store
> local wall-clock timestamps in MongoDB. If an ingest source emits an ISO
> timestamp without a timezone suffix, Coyote4 treats it as UTC and converts it
> for display.
>

## Center Contact Configuration

Each `[[contacts]]` entry is rendered as one responsive support card in the
Contact page. A center may provide any number of entries; no application code
or layout setting needs to change when a contact channel is added or removed.

The external `contact.toml` drives the public Contact page. Edit the
center-owned file in place and deploy it with the application; configuration
paths are intentionally not environment variables.

```toml
[organization]
name = "Coyote4"
department = "Clinical Genomics"

[[contacts]]
label = "Clinical support"
role = "Interpretation and report questions"
phone = "+46 ..."
description = "Questions about interpretation, report content, or clinical review workflow."

[[contacts.people]]
name = "Clinical Support Team"
email = "clinical-support@example.org"

```

> **Info: Organization identity**
>
>
> `ORGANIZATION_NAME` is authoritative for the organization display name.
> The contact TOML stores richer public contact details.
>

> **Tip: Named contacts**
>
>
> Add one `[[contacts.people]]` table for each recipient. The Contact and
> About pages render each person on a separate line as `Name (email)`, with
> the complete line linked using `mailto:`. This avoids ambiguous shared
> mailbox strings and keeps each support route readable.
>

> **Info: Product links**
>
>
> Bug reports, feature requests, and support requests are product/repository
> links, not deployment secrets or center settings. They are defined once in
> `api/src/coyote_api/config/application_metadata.py`; the About page, Contact page, and
> user dropdown receive the same generated links.
>

## Configuration Boundaries

API-owned configuration lives under `core/src/coyote/config/`:

- `runtime_settings.py` selects runtime settings.
- `constants.py` defines product vocabularies.
- `runtime.py` exposes backend helper functions.
- `collections.toml` maps repository collection names.
- `application_metadata.py` stores repository-owned description and codebase links.
- `center/contact.toml` stores center-owned organization, support, hours, and repeatable contact cards.

UI-owned configuration stays under `frontend/`:

- `frontend/vite.config.ts` owns Vite behavior and `SCRIPT_NAME` routing.
- Tailwind and CSS files own presentation tokens.
- `frontend/src/lib/` owns frontend formatting and API helpers.

Clinical rules and collection contracts belong in backend Pydantic contracts and
domain services. The frontend consumes those contracts rather than duplicating
clinical logic.

## Related clinical settings

### Assays and diagnoses

Use the individual **Admin** pages to [install and revise assay resources](../administration/install-assay-resources.md).

### Annotation vocabulary and sample profiles

`bulk_annotation_rules` in the published clinical rule set supplies conditional
Tier I–III annotation templates. Configure them in **Bulk annotation text** and
publish a reviewed version; no restart is required. See
[bulk annotation templates](../reference/clinical-reporting-rules.md#bulk-annotation-templates).

Sample catalog requests default to the deployed environment. The frontend explicitly
sends `profile_scope`; `all` selects all authorized profiles, never bypassing user
scope. The unused `sample_view` query parameter is not part of the request contract.
