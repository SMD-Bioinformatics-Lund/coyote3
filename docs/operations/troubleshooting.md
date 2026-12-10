# Operational troubleshooting

Use the symptom below to identify the failing component and its recovery procedure.
Keep the deployment's actual environment file and complete Compose overlay list in each command.

## Identify the failed operation

| Where the failure appears | What to check |
| --- | --- |
| API, web form or data installer | Read the operation and validation fields. Follow the recovery hint. Give support the request reference so they can find the matching API log entry. A rate-limited response may include a retry time. |
| Page or evidence panel | Retry the read. An unavailable panel or inbox has not established that its results are empty. A page-rendering error can show a support reference after the API accepts its browser diagnostic. |
| Save, upload or password change | A timeout or interrupted response can occur after the server accepted the change. Check the current record, job or session before submitting again. |
| Background job | Look up the task ID in the worker logs. A pending job can run again. A terminal failure requires inspection of the rejection before submitting corrected input. |
| Relay watcher | For a held manifest, open the named error journal in the private state directory. Keep the receipt. An accepted job can be polled again. A marker failure after confirmation requires acknowledgement of the existing result. |
| Demo installation | Use the same isolated settings and actor to run the plan without `--apply`. Review the installed resources before repeating a write. |
| Identity or knowledgebase database migration | If `--apply` stops, run a dry-run to verify the target. If only saving the report fails, the completed operation's JSON result is available on standard output. |

For an unfamiliar status, read the response excerpt along with the operation and
reference. For example, HTTP 507 with “Archive volume is full” identifies the
storage problem even if the application has no message defined for 507. A lost
connection may have no response text. Use the job or request reference to check
the outcome before repeating a write.

## Service temporarily unavailable

The public Nginx proxy serves a branded fallback page for browser-facing 500, 502,
503 and 504 errors from the application or documentation service. The page and
embedded logo are served locally by the proxy, so they remain available when the
frontend and API cannot be reached. The original HTTP status is retained and the
error page is not cached. API responses, authorization failures and missing pages
keep their existing response bodies.

The fallback applies only to requests handled by this Nginx proxy. Errors generated
by an outer ingress proxy use that proxy's error handling; changing the application
page does not replace those responses.

**Try again** requests the current URL without automatically retrying a failed
write. If the error continues, inspect the proxy and upstream service logs using
the existing error-monitoring workflow. The page does not expose request paths,
upstream addresses or exception details.

The source page is `deploy/compose/nginx/error-pages/unavailable.html`. It embeds
the application's coyote artwork and uses standalone equivalents of its theme
tokens, without external fonts, scripts or stylesheets. Keep these aligned with
the application theme when changing branding. It follows the browser's light/dark
preference and supports keyboard focus and forced colors.

Both modern and legacy Compose proxies mount this directory read-only at
`/etc/nginx/error-pages`, including the legacy development definition.
Recreate the proxy during the normal rollout so the new mount is present; reloading
an existing container alone cannot add the mount. No database or application
migration is needed. The internal error-page URI cannot be opened directly.

Proxy regression checks can run locally with
`PYTHONPATH=. .venv/bin/pytest -q tests/integration/test_nginx_error_pages.py`.
They require a local Unix Docker socket and an existing `coyote4-proxy:tested` image built with the proxy target in `docker/Dockerfile.frontend`;
they skip when those prerequisites are unavailable and never pull an image. Tests
start isolated loopback containers and remove them afterward.

## Compose blocks frontend or proxy because a container is unhealthy

Both services depend on the API's health check. An image building successfully
does not establish that the API starts with the deployment's runtime configuration.
Redis can be healthy while API initialization fails or cannot reach a dependency.

Identify the container reported by Compose and inspect its health-check output:

```bash
COYOTE_UNHEALTHY_CONTAINER="<container-id-from-compose>"
docker inspect --format '{{.Name}} {{json .State.Health}}' "$COYOTE_UNHEALTHY_CONTAINER"
docker logs --tail 100 "$COYOTE_UNHEALTHY_CONTAINER"
```

The API probe requests `http://127.0.0.1:8001/api/v1/health` inside its container.
Use its startup exception and probe output to distinguish a connection failure,
an HTTP error, or a probe timeout. Inspect only the named fields above; the full
container inspection includes environment variables. Redact credentials and clinical
identifiers before sharing logs. Resolve the reported initialization failure before
repeating the deployment's normal start procedure with the same Compose files.

## First-installation failures

Use [first installation](../deployment/first-installation.md) as the ordered
procedure and [installation operations](../deployment/installation-operations.md)
for exact stage and skip-flag behavior. Do not mix a previous checkout's scripts
with new images or rerun bootstrap to repair a UI problem.

| Error or symptom | Check and next step |
| --- | --- |
| API image build fails downloading a Debian package with HTTP 503 or `Backend fetch failed` | The package archive could not serve that download. Builds use `Acquire::Retries=5` for metadata and package downloads. Legacy builds use signed Bullseye repositories at `archive.debian.org`. A `snapshot.debian.org` URL indicates an older Dockerfile or private build override; use the current [legacy build definitions](../deployment/containers-and-reverse-proxy.md#legacy-build-images). For ordinary archive outages, repeat the build after recovery. This failure occurs before application startup. |
| Bookworm image on an old Docker host reports `NO_PUBKEY` and an APT `Post-Invoke` failure | Old Docker/libseccomp versions can block system calls used by newer images. For the Ubuntu 16.04 / Docker 18.09 host, use the isolated Bullseye legacy build definitions. Updating Compose or adding archive keys does not update the container runtime. Keep repository signature checks enabled. |
| `No module named tomllib` in a deployment command | Select Python 3.12+ with `PYTHON_BIN`. The shared selector is used by the installer, Compose wrapper, preflight and center check. Installing a similarly named package does not upgrade Python. |
| Dashboard metrics fail with `No module named 'packaging'` in `kombu.transport.redis`, or Celery workers fail to start | Rebuild the API image with the current API dependency set, which selects `celery[redis]`, then recreate API, worker and beat services through the normal deployment procedure. Redis PING alone does not verify Celery's transport dependencies. The image build and installer Redis gate now check that transport import. Do not install packages manually into running containers. |
| `MongoDB connection is unauthenticated; continuing` | Check which endpoint produced this warning. An unauthenticated identity endpoint blocks the production installation gate. Database-level audit protection needs server authorization and the restricted runtime role; URI changes alone do not enable it. |
| `Partial or unrecognized installation` | Inspect the selected application/identity database pair and the failed stage. A previous bootstrap may have created governance before failing later. Preserve data; existing complete governance uses authenticated module maintenance. Do not drop or initialize databases to retry. |
| `Container UID:GID cannot access ...` | Check the mounted source and paths inside the bind mount. Have a host administrator run the documented directory helper when ownership needs provisioning. Private host parents above the bind source need not be readable by the container UID. |
| `PUBLIC_BASE_URL must be an http(s) origin` | Keep the scheme/host/port in `PUBLIC_BASE_URL`; put the path in `SCRIPT_NAME` only. The prefix must not be added twice. |
| Compose rejects `!reset` | Upgrade to a Compose plugin that supports the selected modern overlays. The first installer requires `docker compose`; older-container definitions are a separate file set. |
| `/docs-site/` is empty in development | Use the current development overlay, which retains the built docs image. Remove a private override mounting an empty host `site/` over it, or deliberately provide a built site. Rebuild/recreate `docs` after documentation changes. |
| The center check succeeds at HTTP level but ingestion fails | Require the terminal `status: ok` acknowledgement. The current helper exits nonzero for `status: failed` even with HTTP 200. Upload a ZIP using `--data-archive`; individual `data_files` fields are not supported. |

Preflight validates local resolved settings and files; it does not prove MongoDB,
Redis or public-ingress connectivity. Installer validation uses temporary API
containers. Acceptance checks additionally need an authorized, explicitly selected
validation target and representative data.

## Authentication Failures During Index Inspection or Maintenance

**Signature:**

- API startup reports an authorization failure while listing index metadata, or
  the maintenance command reports `createIndexes requires authentication`.

**Cause:**

- The API requires read access to inspect index definitions. The explicit
  maintenance command additionally requires index-management privileges.
- A `listIndexes` denial on `service_tokens` can occur with an older restricted
  identity role. Token records require `find`, `insert`, `update` and `listIndexes`
  on that collection. The current bundled role includes those actions without
  token deletion or index-administration privileges.

**Resolution:**

1. Identify the endpoint for the failing database. Identity operations use
   `IDENTITY_MONGO_URI`, falling back to `COYOTE4_MONGO_URI` only when the identity
   URI is unset; `IDENTITY_DB` selects the database. Check the selected runtime
   principal without printing credentials.
2. For an existing restricted identity role, follow the
   [runtime-role upgrade](audit-and-logging.md#runtime-database-privileges) using
   the current release's policy and a distinct maintenance principal. Review the
   plan before applying it: the tool replaces the selected user's role assignments.
   Rebuilding API images or rerunning first-initialization scripts does not update
   an existing MongoDB user's role.
3. Confirm the runtime account can inspect indexes. Plan and apply any missing
   required indexes with separately controlled maintenance credentials, then use
   the deployment's normal service-start procedure. Keep the same modern or legacy
   Compose file selection and private environment file.
4. If connecting to a historical volume bootstrapped before authentication was
   enabled, initialize the required database identities through the documented
   first-deployment procedure. Do not grant the runtime account broad database
   administration solely to make index maintenance convenient.

## Configuration File Absence

**Signature:**

- Compose reports that the selected environment file does not exist.

**Resolution:**

For a new development environment, copy the template; for production use the
installation's private environment path. Retain existing files and secrets:

```bash
test -f .coyote4_dev_env || cp deploy/env/example.env .coyote4_dev_env
```

Review required secrets, database URIs and storage paths, then pass this exact file
with `--env-file` on every command.

## Python interpreter errors

**Signature:**

- Security or gate-checking bash scripts terminate reporting: `No module named pytest`.

**Resolution:**

Explicitly bind the execution command to the activated Python interpreter environment:

```bash
PYTHON_BIN="$(command -v python)" PYTHONPATH=. bash scripts/quality/run_family_coverage_gates.sh
```

## Pre-commit environment errors

**Signature:**

- Automated Git pre-commit hooks fail silently or explicitly broadcast `pytest not found`.

**Resolution:**

Use the tracked hook and the repository environment:

```bash
git config core.hooksPath .githooks
.venv/bin/python -m pre_commit run --all-files
```

See [engineering commands](../development/engineering-commands.md). Do not install a
second generated hook over the tracked one.

## API startup fails while connecting to Redis

`cache_backend_unavailable namespace=api reason=connection_failed` means the API
could not initialize its required Redis cache. The final wrapper error does not
distinguish authentication, DNS, TCP, and timeout failures.

Check the connection from the API container, not only the Redis health check.
Redis's container health check uses a local connection and can pass while traffic
between containers is blocked.

Source edits and repository quality checks do not deploy services or manage Docker
networks. Docker backend services do not automatically reload on source changes;
restart or rebuild them explicitly. The backend watcher is for native local
development. Deployment commands such as `compose up`, `run` and `down` change containers and can cause
Docker to update its own host networking rules, even with an external network.
Keep those operations separate from code verification on a shared host.
See Docker's [packet filtering and firewall documentation](https://docs.docker.com/engine/network/packet-filtering-firewalls/)
for the bridge networking rules managed by the daemon.

The installer requires a pre-provisioned external bridge and never creates or repairs
networks. Its diagnostics do not change host firewall rules, forwarding settings or
Docker daemon configuration. Host networking repairs require a separate administrator
operation after identifying the fault; restarting Docker affects other deployments.

Start Redis independently before deploying the application. The application installer
checks all three configured Redis connections from the application runtime: the native
virtual environment or a temporary API container. It also reads broker `INFO server`
to verify command compatibility. These checks run before database bootstrap and index
operations. Failures stop installation without printing connection credentials.

To repeat the check independently after Redis is running:

```bash
bash install.sh compose \
  --env-file "$COYOTE_ENV_FILE" -p "$COYOTE_PROJECT" \
  -f deploy/compose/docker-compose.yml \
  run --rm --no-deps -T api python3 -m deploy.installer.checks redis
```

| Observation | Next check |
| --- | --- |
| Authentication error | Compare the configured cache credentials with Redis's runtime credentials without printing either value. |
| Redis hostname does not resolve | Check that both services share the intended Compose network and Redis has the service alias. |
| TCP connection is refused | Check Redis's listener and whether it has completed startup. |
| TCP times out between containers, but succeeds from the host | Inspect bridge forwarding and host firewall rules. A healthy local Redis check does not establish container reachability. |
| Broker `INFO server` is denied | Permit the broker account to read `INFO`; a successful `PING` alone does not verify compatibility. |

For a Docker host using iptables, an administrator can inspect the relevant rules
without changing them:

```bash
sudo iptables -S FORWARD
sudo iptables -S DOCKER-USER
sudo iptables -S DOCKER-FORWARD
sudo iptables -S DOCKER
```

Chain names depend on the Docker version and firewall backend; an absent chain
alone does not identify the fault. Inspect the equivalent rules when the host
uses another backend. Restore forwarding only for the intended application
network after identifying the blocking rule. Do not flush the host firewall or
disable the required cache to work around a network failure.

After repairing connectivity, verify an authenticated Redis PING from the API
container, then restart the affected application service and check its health.
This failure does not require a MongoDB migration or data repair.

## Celery inspection fails with a Redis script syntax error

The installed Kombu transport uses `ZADD ... GT` to manage queue bindings. This
command requires Redis **6.2 or newer**. Redis 6.0 can authenticate and answer `PING`
while Celery inspection fails with `@user_script:5: ERR syntax error`.

Check the version of the server selected by `CELERY_BROKER_URL`. The local
`redis-server --version` command identifies the installed executable; it does not
identify a separately hosted or containerized broker. The installer checks the
configured broker directly and rejects unsupported or unverified versions.

Upgrade the broker separately, preserving its authentication and persistence settings,
then redeploy the application and verify that workers respond in **Observed Runtime
State**. The repository's Redis Compose definition selects Redis 7.4. Application
deployment does not upgrade Redis, and rebuilding Python packages alone cannot fix
an unsupported broker. Zero counters during failed inspection do not prove that no
workers or queued tasks exist.

## Both sample tables are empty

The Samples page requires `sample:view`. If it shows **No sample access assigned**,
open **Administration → Users**, edit the account, and check **Assay and environment
access**. Select the permitted environment for each assay. If the account is
restricted to biological groups, verify that the active assay belongs to a
selected group. Accounts carrying only the legacy assay and environment lists
need explicit assignments.

If both tables show **No samples found**, clear search, date and assay filters and
select **All profiles**. The tables list ready samples within the account’s
assigned scope. A sample’s saved environment determines its profile, including
on a staging deployment.

## Dashboard Metrics Do Not Refresh

**Signature:**

- A dashboard section remains marked stale after its source data changes.
- Selecting **Refresh metrics** does not produce a newer metric timestamp.

**Checks:**

1. Confirm Redis and the maintenance worker are healthy. Request a stale metric or select **Refresh metrics**.
2. Check maintenance worker logs for `coyote_api.tasks.maintenance.refresh_dashboard_metrics`.
3. Verify `DASHBOARD_METRIC_CACHE_TTL_SECONDS` and
   `DASHBOARD_METRIC_CACHE_RETENTION_SECONDS` are positive integers, with
   retention greater than or equal to freshness.
4. Request the affected `/api/v1/dashboard/metrics/...` endpoint directly and
   inspect `metric_meta.generated_at` and `metric_meta.stale`.

Dashboard metrics are held in Redis, not in a MongoDB collection. MongoDB index
maintenance therefore does not repair dashboard cache state. Redis restarts can
retain cached values when persistence is enabled. Check expiration and refresh
execution rather than assuming a restart clears the cache.

## Mongo Index Conflicts

**Signature:**

- API startup continues, but logs include `Mongo index conflict for repository=<name> was tolerated at startup`.
- MongoDB reports `IndexOptionsConflict` (`85`) or `IndexKeySpecsConflict` (`86`) during repository index creation.

The runtime panel also reports **missing indexes**. This is distinct from a conflicting
definition: the required index has not been installed. For example,
`versions.publication_notification_cursor` supports knowledgebase publication
notifications and indexes `published_at` followed by `_id`. When the selected
knowledgebase is shared, its administrator should review and apply that index through
the knowledgebase maintenance procedure. A missing index does not require dropping
an existing index.

**Cause:**

- The collection already contains an index with the same name and different options, or the same key pattern under a different name.
- This usually happens after a schema/index contract change against an existing database volume.

Use the same environment file and project as the installation. For example, inspect one native installation’s clinical samples collection with these read-only commands.

```bash
./install.sh indexes status --mode native --env-file "$COYOTE_ENV_FILE" --collection primary.samples
./install.sh indexes plan --mode native --env-file "$COYOTE_ENV_FILE" --collection primary.samples
```

The plan lists missing, building and conflicting definitions. A conflict identifies a key or option mismatch, such as uniqueness, sort order, expiry or a partial filter. If the state is `building`, allow the existing build to finish and inspect again. [All modes and scopes](../deployment/installation-operations.md#standalone-index-maintenance)

**Resolution:**

1. Preserve the `status` output as operational evidence and confirm the
   conflicting index is not required by the deployed release.
2. Schedule a maintenance window when writes to the affected collection are paused.
3. Retire only the exact stale index. Repeating the name is an intentional guard:

   ```bash
   PYTHONPATH=. python3 scripts/database/manage_mongo_indexes.py retire \
     --collection <collection> \
     --index <stale_index_name> \
     --confirm-index-name <stale_index_name>
   ```

4. Set `COLLECTION` to the managed collection from the plan and apply its missing definitions.

   ```bash
   ./install.sh indexes apply --mode native --env-file "$COYOTE_ENV_FILE" --collection "$COLLECTION"
   ```

5. Run `status` again and confirm every required contract is `present`.

> **Warning: Index maintenance safety**
>
>
> Normal API startup never retires indexes. Do not drop all indexes from
> clinical collections. Retire only the exact index identified by `plan`,
> after checking the release contract and current query usage.
