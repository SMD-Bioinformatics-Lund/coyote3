# Minimum Production Baseline

Use these checks before a first installation or production cutover. Record the results in the [deployment acceptance checklist](acceptance-checklist.md).

## Network and access

- Publish the UI and API through an HTTPS ingress. Configure both proxy trust boundaries using the [production proxy settings](containers-and-reverse-proxy.md).
- Restrict internal routes (`/api/v1/internal/*`) by network policy
- Restrict Mongo and Redis to private network only

## Secrets

- No `CHANGE_ME_*` values in runtime env files
- Supply secrets using protected files readable by the service account. If an existing installation uses environment variables, set each secret in only one place. See [environment and secret configuration](environments-and-secrets.md).
- Rotate `SECRET_KEY`, `INTERNAL_API_TOKEN`, DB credentials on schedule

## Database

- Production MongoDB deployment with replica-set or sharded-cluster transaction support
- Use a separate identity database with MongoDB authorization enabled and the restricted
  runtime role. The production installer rejects anonymous identity connections, runtime
  grants that can alter retained history, and servers that allow a protected update probe.
- Verify the application index plan for the release. Schedule builds on large collections before cutover. [Index maintenance](installation-operations.md#standalone-index-maintenance)
- Daily backup and restore rehearsal
- Redis capacity and eviction policy sized for Celery queues, task results, rate limits, and caches
- API sessions persisted in the identity MongoDB database; Redis is not the session store

## Observability

- Centralized logs for web/api containers
- Health check and alerting for API endpoint and container restarts
- Track ingestion failures and auth/permission errors
- Dashboard coverage for `auth_metric` and `mail_metric` signals
- SLO alerting for login success and mail delivery health

## Release safety

- Run preflight and compose render before deploy
- Run quick checks after deploy
- Keep rollback path to previous image/version
- Keep standalone docs endpoint available for troubleshooting during app outages

## Data governance

- No patient identifiers in public fixtures/repos
- Access controls reviewed periodically
- Retention and backup policy defined with clinical stakeholders
