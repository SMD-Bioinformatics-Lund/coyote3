# Upgrade an existing installation

Use this procedure for a later application release or a reviewed change to the
configuration of an existing installation. It preserves installed accounts,
clinical configuration, samples and reference databases. **Do not run database
bootstrap or the legacy v2/v3 migration merely to update the application.**

Complete each numbered step before proceeding. A command failure, incompatible
configuration, incomplete backup or missing migration procedure stops deployment.
There is no universal migration command: releases that change stored contracts
must supply their own reviewed migration and recovery instructions.

Review `CHANGELOG.md` in the target release checkout and follow the
applicable maintenance procedures in step 6. Record acceptance and recovery evidence
using the [deployment acceptance checklist](acceptance-checklist.md).

## Coyote4 application identity

Version four uses the `coyote` core Python package, the independent `coyote-pyclient` HTTP client for external integrations
and `COYOTE4_*` deployment settings. The GitHub repository and checkout directory
remain `coyote3`; this does not change the production Coyote3 branch or deployment.
Both modern and older-server Compose definitions use the Coyote4 settings.

Application-owned database defaults, service/project names, cookies and Docker
networks use `coyote4`. BAM examples use `coyote4_bam_dev`, `coyote4_bam_stage`,
`coyote4_bam_test` or `coyote4_bam_prod`. Existing explicit database settings still
select their exact configured namespaces; renaming a setting does not copy data.

Retained exceptions are the GitHub repository/project name and checkout path,
the external `smd-reports` preset `coyote3`, and historical release/migration source
references. Provisioned replica-set names, database credentials, external mail
addresses, persistent storage paths and producer filenames must continue matching
their external resources until a coordinated transition. Existing shared knowledgebase
and BAM databases retain the names configured by their owning services; application
branding does not rename them. Generic OS unit names
such as `mongod.service` and `redis-server.service` identify their installed software.
New MongoDB provisioning examples use `coyote4-rs`; changing an existing client's
`replicaSet` parameter alone cannot rename its server's replica set.

MongoDB and Redis now have independent lifecycles. Application files require explicit
`CACHE_REDIS_URL`, `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND`; the Redis server file
owns `REDIS_PASSWORD` and the existing `COYOTE4_REDIS_VOLUME` name. Follow the
[infrastructure separation procedure](installation-operations.md#independent-infrastructure-and-application)
before moving a previously bundled Redis service. Application redeployment does not
start, stop, migrate or erase its Redis storage.

Prepare a reviewed private environment file using the current example. Existing
private files are not rewritten by the source rename. Supply the same reviewed
settings to API, workers, beat and maintenance commands. Session-cookie and cache
names now identify Coyote4, so existing browser sessions must sign in again.

Database examples use the `coyote4` prefix for application, identity and
knowledgebase databases. Renaming a setting or changing its value does not move
collections, accounts, reports or files. Use a prepared target database and the
applicable reviewed migration procedure before switching database names; do not
bootstrap an empty replacement as an application upgrade.

Before deploying a production release, stage all five verified wheels and
`release-record.json` in the clean release checkout's `.release/sdk/`. Modern Compose
and native installation also accept an absolute `COYOTE4_SDK_ARTIFACT_DIR`.
Development, staging and integration builds have explicit source targets. Follow the
[artifact verification procedure](../core/compatibility.md#build-and-record-an-application-release)
and the [credential and proxy transition](environments-and-secrets.md#credential-and-proxy-upgrade)
before recreating services.

## 1. Select the installation and maintenance record

Run from the current deployed checkout, in one Bash shell. Select the existing
installation's environment file and Compose project name:

The [environment file](../configuration/environment-file.md) is the private
`NAME=value` configuration selected by `--env-file`. Its
[key reference](configuration-reference.md#environment-variable-reference) lists
required values and exact defaults. `COYOTE_ENV_FILE` and `COYOTE_PROJECT` below
are shell helper variables selecting the file and existing deployment name.

```bash
COYOTE_ENV_FILE="/srv/coyote/config/production.env"
COYOTE_PROJECT="coyote4-prod"
set -a
. "$COYOTE_ENV_FILE"
set +a

COYOTE_COMPOSE_OVERLAYS=()
# Populate this array with the installation's existing ordered overlays.
# For production with Redis TLS, include deploy/compose/docker-compose.redis-tls.yml.
COYOTE_COMPOSE_ARGS=(-f deploy/compose/docker-compose.yml)
for compose_overlay in "${COYOTE_COMPOSE_OVERLAYS[@]}"; do
  COYOTE_COMPOSE_ARGS+=(-f "$compose_overlay")
done

coyote_compose() {
  bash install.sh compose \
    -p "$COYOTE_PROJECT" --env-file "$COYOTE_ENV_FILE" \
    "${COYOTE_COMPOSE_ARGS[@]}" "$@"
}

read -r -p "New private absolute directory for this deployment record: " COYOTE_RELEASE_RECORD
case "$COYOTE_RELEASE_RECORD" in /*) ;; *) echo "Use an absolute path"; return 1 2>/dev/null || exit 1 ;; esac
(umask 077; mkdir "$COYOTE_RELEASE_RECORD")
```

Replace the example environment-file and project assignments with
the installation's existing values. The record directory must be new, outside the checkout,
and on storage with room for configuration, images and backups. Do not continue
if directory creation fails. Keep its contents private; it will contain secrets.

Read the target release notes before changing the checkout. Identify required
configuration keys, schema changes, RBAC/index maintenance, compatibility and
rollback restrictions. Agree on the maintenance window and recovery plan.
For center files that still declare families, manifest keys, analysis bindings or
base query settings, follow the [application-owned definitions upgrade](center-configuration.md#application-owned-definitions)
before validating the new configuration release.
The bundled center defaults now live under `api/src/coyote_api/config/examples/center/`. If an
installation explicitly points `COYOTE4_CENTER_CONFIG_HOST_DIR` at the former
`api/src/coyote_api/config/center/` checkout path, update it before building. Preserve external
center directories and their reviewed content. Rebuild API and worker images
together so they use the installed application library from the same release.
For configuration-only changes, retain the current reviewed commit throughout.

Use the installation's recorded file list, including private storage overrides and
the optional production Redis TLS overlay. An empty array is correct only for a
base-only deployment. Retain that decision through backup, startup and rollback.
Development and staging exclude the production TLS overlay. For certificate
creation, renewal and verification use [Redis TLS](../operations/redis-tls.md).

## 2. Preserve the current release and configuration

Record the current code and running images before any build changes their tags:

```bash
git status --short
git rev-parse HEAD > "$COYOTE_RELEASE_RECORD/previous-commit.txt"
coyote_compose ps --all > "$COYOTE_RELEASE_RECORD/previous-services.txt"
coyote_compose images > "$COYOTE_RELEASE_RECORD/previous-images.txt"
cp -p "$COYOTE_ENV_FILE" "$COYOTE_RELEASE_RECORD/previous.env"
cp -a "$COYOTE4_CENTER_CONFIG_HOST_DIR" "$COYOTE_RELEASE_RECORD/previous-center"
declare -p COYOTE_COMPOSE_OVERLAYS > "$COYOTE_RELEASE_RECORD/previous-overlays.bash"
overlay_index=0
for compose_overlay in "${COYOTE_COMPOSE_OVERLAYS[@]}"; do
  cp -p -- "$compose_overlay" "$COYOTE_RELEASE_RECORD/overlay-${overlay_index}.yml"
  overlay_index=$((overlay_index + 1))
done

docker ps -aq --filter "label=com.docker.compose.project=$COYOTE_PROJECT" \
  > "$COYOTE_RELEASE_RECORD/container-ids.txt"
while read -r container_id; do
  docker inspect --format '{{.Config.Image}} {{.Image}}' "$container_id"
done < "$COYOTE_RELEASE_RECORD/container-ids.txt" \
  | sort -u > "$COYOTE_RELEASE_RECORD/image-map.txt"
mapfile -t COYOTE_IMAGE_IDS < <(awk '{print $2}' "$COYOTE_RELEASE_RECORD/image-map.txt" | sort -u)
```

Confirm the map contains every service image and has no conflicting IDs for the
same image tag. Do not continue with an empty or incomplete map. Save those exact
images, including proxy and Redis, before building replacements:

```bash
docker image save --output "$COYOTE_RELEASE_RECORD/previous-images.tar" "${COYOTE_IMAGE_IDS[@]}"
sha256sum "$COYOTE_RELEASE_RECORD/previous-images.tar" > "$COYOTE_RELEASE_RECORD/previous-images.tar.sha256"
```

Also preserve private Compose overrides, TLS ingress configuration and any other
center deployment assets in the protected record. Resolve uncommitted tracked
changes before switching releases; do not reset, clean or discard local work.
Retain the original database endpoints/names, secrets, network, project name and
persistent roots unless the approved change explicitly replaces them.

## 3. Select, validate and build the target release

For an application update, fetch and select the exact reviewed tag:

```bash
read -r -p "Reviewed target release tag: " COYOTE_TARGET_RELEASE
git fetch --tags
git checkout --detach "$COYOTE_TARGET_RELEASE"
git rev-parse HEAD
```

Confirm the resolved commit matches the approved release. For a configuration-only
change, skip the checkout. Review only the required environment/center changes;
never recopy example files over the center's configuration. Prepare changed center
files as a separate reviewed directory and select it in the private environment.
Keep the previous directory available for rollback.

Changes to database endpoints, data roots, project/network identity or the Redis
password require a separate infrastructure transition plan. This procedure assumes
those persistent resources remain the same; changing them can select empty state
or interrupt existing clients. Do not treat such changes as a routine image update.

Reload the environment after edits and validate/build before interrupting service:

```bash
set -a
. "$COYOTE_ENV_FILE"
set +a
bash install.sh check --env-file "$COYOTE_ENV_FILE"
coyote_compose config --quiet
coyote_compose pull --ignore-buildable
coyote_compose build
```

Validate the mounted center configuration in a one-off container without starting
API or workers or writing to MongoDB:

```bash
coyote_compose run --rm --no-deps -T api python3 -c '
from coyote.config.loaders.filter_flags import load_filter_flag_metadata
from coyote_api.config.contact import load_contact_config
from coyote_api.config.paths import CONTACT_CONFIG_PATH
load_filter_flag_metadata()
load_contact_config(CONTACT_CONFIG_PATH, organization_name="Validation", public_base_url="", script_name="")
print("Center configuration valid")
'
```

Building includes frontend and documentation settings as well as the API. It does
not replace currently running containers. If validation/build fails, the current
application continues to use its existing images. Resolve the error before the
maintenance window; do not proceed with a partly built release.

## 4. Pause writes and drain active work

Before enabling Argon2id writes for the first time, test the candidate against the
exact image retained for rollback. Load both verified images locally, set
`CANDIDATE_IMAGE` and `ROLLBACK_IMAGE` to their references and run:

```bash
bash scripts/quality/check_password_rollback.sh "$CANDIDATE_IMAGE" "$ROLLBACK_IMAGE"
```

The check uses synthetic input and the installed login verifier in each image.
It prints both image IDs on success. Set `AUTH_ARGON2_MEMORY_KIB` to the intended
writer cost if it differs from 65536. Retain the output with the rollback archive.
If the older reader fails, keep `AUTH_PASSWORD_SCHEME=scrypt` on all new replicas
until an Argon2id-capable release is deployed, tested and retained for rollback.

Notify users and pause external pipeline producers and manual submissions.
Stop public application access and scheduled dispatch, then inspect workers:

```bash
coyote_compose stop proxy beat
coyote_compose exec -T worker celery -A coyote_api.celery_app:celery_app inspect active
coyote_compose exec -T worker celery -A coyote_api.celery_app:celery_app inspect reserved
coyote_compose exec -T worker celery -A coyote_api.celery_app:celery_app inspect scheduled
```

Require responses from all workers. Allow active tasks to complete; resolve reserved
or scheduled tasks according to the release's queue compatibility plan. Do not
purge Redis to obtain an empty queue. Check that direct API clients and other
writers have stopped.

When adopting Coyote Relay, drain tasks using the old
`coyote_api.tasks.ingest.*` or `coyote_ingest.tasks.*` names before switching workers. New workers register
`coyote_relay.tasks.*` and do not execute retired task names. Keep durable job
records and staging data intact; resume pending work through the new dispatcher
after checking active leases and the retained completion receipts. Deploy the API,
ingestion worker and beat configuration as the tested release combination.

Then stop the remaining application writers:

```bash
coyote_compose stop -t 300 api worker maintenance-worker monitor
```

Redis and MongoDB remain available. A stop timeout may kill work: investigate any
unfinished job before continuing. Schema migrations must not run concurrently with
old writers. Keep all producers paused until verification is complete.

## 5. Back up the quiesced installation

Create verified backups for **every distinct MongoDB deployment** used by the four
logical database endpoints. One archive covers them only when they share a server
and the backup account can read all required databases. Use a dedicated backup
account and an endpoint reachable from the backup container:

```bash
read -rsp "MongoDB backup URI: " MONGO_BACKUP_URI
printf '\n'
bash scripts/database/mongo_backup_archive.sh \
  --mongo-uri "$MONGO_BACKUP_URI" \
  --out-dir "$COYOTE_RELEASE_RECORD/mongo" \
  --label pre-upgrade --docker-network "$COYOTE4_APP_NETWORK"
unset MONGO_BACKUP_URI
```

Repeat for independent identity, knowledgebase or BAM deployments as needed. The
archive tool verifies gzip integrity and records a checksum and metadata; this
does not replace a MongoDB restore test.
Confirm every invocation succeeded and copy the protected backups off-host.
For stored-data changes, require an isolated restore test and the approved recovery
procedure before applying the change. Preserve the independently managed Redis
volume and its recoverable backup according to the center's backup policy.

With application writers stopped, archive reports and ingest files as well:

```bash
tar -cpf "$COYOTE_RELEASE_RECORD/application-data.tar" -C "$COYOTE4_DATA_HOST_ROOT" .
sha256sum "$COYOTE_RELEASE_RECORD/application-data.tar" > "$COYOTE_RELEASE_RECORD/application-data.tar.sha256"
```

Verify this completed without unreadable-file errors. Retain logs and audit evidence.
A database backup alone does not preserve generated report files or external input
mounts. Back up any additional center-managed assets required for recovery.

## 6. Apply only required release maintenance

Use the exact migration instructions supplied with the reviewed release. Review
its dry-run/plan, scope, counts and recovery requirements before applying changes.
If those instructions are missing for a changed stored contract, keep the old
installation in service or restore it without applying the new release.

Application and identity indexes use the index tool's default `application` scope.
For declared knowledgebase index changes, separately plan and apply
`--scope knowledgebase` with the approved reference-maintenance connection. Keep
runtime reference credentials unchanged.

For changes to MongoDB runtime collection privileges, separately review and apply
the [restricted identity-role upgrade](../operations/audit-and-logging.md#runtime-database-privileges)
with a distinct maintenance principal before starting the API. Existing MongoDB
roles are not updated by rebuilding images or by first-initialization scripts.
The restricted policy includes token lookup, creation, revocation and index
inspection on `service_tokens`; missing `listIndexes` can prevent API startup.
Fresh MongoDB provisioning installs the unique token ID and token hash indexes.
On an existing restricted installation missing those indexes, the same privileged
identity-role upgrade installs them.

When the release adds application permissions or roles, review and apply its bundled
catalog through the identity maintenance tool:

```bash
coyote_compose run --rm --no-deps -T api python3 scripts/identity/sync_rbac_catalog.py --dry-run
coyote_compose run --rm --no-deps -T api python3 scripts/identity/sync_rbac_catalog.py
```

The first command is a plan; run the second only after approving that plan. This
uses the configured identity endpoint and preserves center roles and grants.
Do not execute it solely because an older guide listed it.

For declared index changes, inspect the plan first:

```bash
./install.sh indexes plan --mode docker --env-file "$COYOTE_ENV_FILE" --project "$COYOTE_PROJECT" "${COYOTE_COMPOSE_ARGS[@]}"
```

After review, create compatible missing indexes:

```bash
./install.sh indexes apply --mode docker --env-file "$COYOTE_ENV_FILE" --project "$COYOTE_PROJECT" "${COYOTE_COMPOSE_ARGS[@]}"
```

`apply` does not drop indexes. Conflicts or obsolete indexes require their own
reviewed operation. Retain plans/results and migration evidence in the deployment
record. If maintenance fails, keep writers stopped and follow its recovery plan;
do not start old or new services against a partially migrated database.

### Small-variant allele-frequency index

The `sample_genotype_role_af` index on `variants` covers the sample ID, genotype role and allele frequency. A case AF range can use the index even when the observation also contains a control genotype. Unfiltered review still ranks the sample’s matching observations. Existing records need no backfill.

Use the **new** API image for index maintenance. With the installation’s existing Compose file selection, build that image and verify the collection before starting the upgraded services:

```bash
profile=(--mode docker --project "$COYOTE_PROJECT" --env-file "$COYOTE_ENV_FILE" "${COYOTE_COMPOSE_ARGS[@]}")
./install.sh deploy "${profile[@]}" --steps build &&
  ./install.sh indexes plan "${profile[@]}" --collection primary.variants
```

After reviewing the plan, create the missing index and confirm it is present:

```bash
./install.sh indexes apply "${profile[@]}" --collection primary.variants &&
  ./install.sh indexes status "${profile[@]}" --collection primary.variants
```

Use the configured physical collection name if it differs from `variants`. An application rollback can leave this additive index in place.

### VEP transcript evidence on an existing v4 database

Transcript evidence is now keyed by `(genome_build, simple_id_hash, vep_version)`.
Fresh installations create this index during normal index setup. For an existing
installation, pause writers and take the backup in step 5. In the target release
environment, select the same environment file used for deployment. Native staging
runs index maintenance with its installed server wheel. When upgrading from a
release without guarded index retirement, first install the target release into
that environment. The build step completes without starting the application.

```bash
./install.sh deploy --mode native --environment stage --env-file "$COYOTE_ENV_FILE" --steps build
```

Build and inspect the indexes of the VEP collection:

```bash
./install.sh indexes apply --mode native --environment stage --env-file "$COYOTE_ENV_FILE" --collection primary.anno_vep
./install.sh indexes status --mode native --environment stage --env-file "$COYOTE_ENV_FILE" --collection primary.anno_vep
```

The index stage builds the replacement and reports a conflict while the old
unique index still covers only the allele and VEP version. After verifying that
`genome_build_1_simple_id_hash_1_vep_version_1` is present and unique, retire the
old index using its exact name from the output. For the standard name:

```bash
./install.sh indexes retire --mode native --environment stage --env-file "$COYOTE_ENV_FILE" \
  --collection primary.anno_vep \
  --index simple_id_hash_1_vep_version_1 --confirm-index-name simple_id_hash_1_vep_version_1
./install.sh indexes plan --mode native --environment stage --env-file "$COYOTE_ENV_FILE" --collection primary.anno_vep
```

Retirement checks the replacement's keys, uniqueness and build completion on
the selected collection. It records intent and outcome in the maintenance audit
and preserves the annotation documents. With Docker, supply the deployment's
Docker mode, project and Compose selections instead. When the plan reports
an empty `indexes` list, rerun deployment to verify startup readiness.

In the primary database, `db.anno_vep.countDocuments({genome_build: {$nin: [37, 38]}})`
counts rows requiring provenance review. Old rows lack a sample owner, so coordinates
and VEP release alone cannot establish their build. For affected samples, verify
the original annotated VCF and its assembly. Prepare build-specific vault documents
from that evidence, omit the old MongoDB `_id`, and use the authenticated
[`anno_vep` collection insert](../api/collection-imports.md) to publish only those
documents with an audit record. Preserve unresolved rows for review. The sample's saved selected transcript
and issued reports remain available. Alternate transcripts require matching evidence.
If rolling back the application, restore the matching database backup before resuming writes.

### Database-managed query policies and annotation wording

When upgrading from runtime TOML query policies, install the application seed rules
before starting the new API. The new runtime reads published database rules only. Complete
the protected-field cleanup in the [center configuration guide](center-configuration.md#application-owned-definitions),
RBAC synchronization and index plan above. Assay groups must already be registered.

```bash
coyote_compose run --rm --no-deps -T api python3 scripts/bootstrap/install_query_rules.py --actor ADMIN_USERNAME
coyote_compose run --rm --no-deps -T api python3 scripts/bootstrap/install_query_rules.py --actor ADMIN_USERNAME --apply
```

Review the first command's plan before applying it. Existing scopes, including retired
ones, are preserved. The installer uses application-owned criteria and does not import
old center files. Compare archived center policies with the planned and existing
rules, then recreate any required differences through reviewed publications in the
editor before reopening clinical access. Validate effective policies for representative
sample scopes after startup.

> [!IMPORTANT]
> Current bundled FLT3, CEBPA and solid regulatory exceptions use the aggregated
> `genes` field. Existing published policies are preserved by the installer. If
> they use `INFO.selected_CSQ.SYMBOL`, prepare and test successor versions in the
> query-rule editor before publishing the broader annotated-gene match.
> CNV normal/control exclusion is a factory query rule outside the `wgs` family.
> A group named `tumwgs` alone does not change the factory rule. Published exception
> lists can replace it, including by explicitly supplying an empty list. Review the
> effective CNV rules and normal-call examples for each assay before clinical use.

For automatic annotations, author complete conditional templates under
`bulk_annotation_rules` on reviewed reporting-rule successors. The single
tumor-type descriptor and fixed Tier III sentence generator are retired; there is
no automatic conversion. Do not edit published documents or their hashes directly.
Previously saved annotations are preserved; ordinary classification is unaffected.

## 7. Replace services and verify

Use the built images without rebuilding or fetching another version:

```bash
coyote_compose up -d --no-build --pull never --force-recreate --wait --wait-timeout 180
coyote_compose ps
coyote_compose logs --tail=100 api worker maintenance-worker beat proxy
COYOTE_BROWSER_URL="${PUBLIC_BASE_URL%/}${SCRIPT_NAME%/}"
curl --fail --show-error "$COYOTE_BROWSER_URL/api/v1/health"
curl --fail --show-error --output /dev/null "$COYOTE_BROWSER_URL/"
curl --fail --show-error --output /dev/null "$COYOTE_BROWSER_URL/docs-site/"
```

Keep clinical submissions paused while verifying existing-account login, permissions,
an authorized existing sample and report, worker processing and the release's approved
validation workflow. Check audit events, report generation and export behavior.
Health checks alone do not establish clinical acceptance. Beat/worker startup may
resume pending work; complete queue compatibility checks before this step.

Record target commit, image IDs, center configuration revision, migrations, backup
identifiers, operator, time and acceptance results. Resume users and pipeline
producers only after acceptance. If verification fails, follow step 8.

## 8. Recover a failed deployment

Stop new clinical activity and application writers, preserving failure logs and
audit evidence. First determine whether the previous application is compatible
with the current database, queued work and generated files.

**Application-only rollback is allowed only when that compatibility is established.**
Restore the previous environment file, center configuration and private overrides
from the protected record, then source the restored environment. This includes
restoring the recorded overlay order and Redis certificates/CA when TLS was selected.
The record's `previous-overlays.bash` identifies the prior shell array; restore its
referenced files before defining the Compose helper again. This also includes
removing newly exported shell overrides that are absent from the previous file;
using a fresh Bash shell avoids retaining target-release values.

From the restored shell, set the same `COYOTE_ENV_FILE`, `COYOTE_PROJECT` and
`COYOTE_RELEASE_RECORD` and define `coyote_compose` as in step 1. Then:

```bash
git checkout --detach "$(cat "$COYOTE_RELEASE_RECORD/previous-commit.txt")"
sha256sum --check "$COYOTE_RELEASE_RECORD/previous-images.tar.sha256"
docker image load --input "$COYOTE_RELEASE_RECORD/previous-images.tar"
while read -r image_tag image_id; do
  docker image tag "$image_id" "$image_tag"
done < "$COYOTE_RELEASE_RECORD/image-map.txt"
coyote_compose config --quiet
coyote_compose up -d --no-build --pull never --force-recreate --wait --wait-timeout 180
```

Use the saved exact images; rebuilding an old tag can resolve different dependencies.
Repeat the service, login, worker, existing-report and public-route checks before
reopening access. Record the rollback result.

If stored data changed incompatibly, **do not start the previous application first**.
Keep writers stopped and execute the release-approved reverse migration or coordinated
database/files/queue restoration. Preserve post-backup clinical work and audit
records before any restore; restoring an old archive can discard newer work.
There is no automatic database restore in this procedure. The center's
[backup and recovery runbook](../operations/backup-and-recovery.md) supplies the
restoration commands and required verification.
