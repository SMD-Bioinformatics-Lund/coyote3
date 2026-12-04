<p align="center">
  <img src="docs/assets/coyote4-logo.svg" alt="Coyote4" width="320">
</p>

<p align="center"><em>DNA and RNA review, interpretation and reporting for clinical genomics.</em></p>

<!-- badges:start -->

<h3 align="center">Build and validation</h3>
<p align="center">
  <a href="https://github.com/SMD-Bioinformatics-Lund/coyote3/actions/workflows/quality.yml">Quality Checks</a>
  <img alt="Coyote4: 4.0.0" src="https://img.shields.io/badge/Coyote4-4.0.0-4F46A5?style=flat">
  <img alt="License: GPL-3.0-only" src="https://img.shields.io/badge/License-GPL--3.0--only-2E7D32?style=flat">
</p>

<h3 align="center">Core Stack</h3>
<p align="center">
  <img alt="Python: 3.14.10" src="https://img.shields.io/badge/Python-3.14.10-3776AB?style=flat&amp;logo=python&amp;logoColor=white">
  <img alt="API: FastAPI" src="https://img.shields.io/badge/API-FastAPI-009688?style=flat&amp;logo=fastapi&amp;logoColor=white">
  <img alt="Contracts: Pydantic 2" src="https://img.shields.io/badge/Contracts-Pydantic%202-E92063?style=flat&amp;logo=pydantic&amp;logoColor=white">
  <img alt="UI: React 19" src="https://img.shields.io/badge/UI-React%2019-087EA4?style=flat&amp;logo=react&amp;logoColor=white">
  <img alt="Language: TypeScript" src="https://img.shields.io/badge/Language-TypeScript-3178C6?style=flat&amp;logo=typescript&amp;logoColor=white">
  <img alt="Database: MongoDB" src="https://img.shields.io/badge/Database-MongoDB-47A248?style=flat&amp;logo=mongodb&amp;logoColor=white">
  <img alt="Tasks: Celery" src="https://img.shields.io/badge/Tasks-Celery-37814A?style=flat&amp;logo=celery&amp;logoColor=white">
  <img alt="Broker &amp; Cache: Redis" src="https://img.shields.io/badge/Broker%20%26%20Cache-Redis-DC382D?style=flat&amp;logo=redis&amp;logoColor=white">
  <img alt="Deploy: Docker Compose" src="https://img.shields.io/badge/Deploy-Docker%20Compose-2496ED?style=flat&amp;logo=docker&amp;logoColor=white">
  <img alt="Build: Vite" src="https://img.shields.io/badge/Build-Vite-646CFF?style=flat&amp;logo=vite&amp;logoColor=white">
  <img alt="Styles: Tailwind CSS" src="https://img.shields.io/badge/Styles-Tailwind%20CSS-06B6D4?style=flat&amp;logo=tailwindcss&amp;logoColor=white">
  <img alt="Documentation: MkDocs" src="https://img.shields.io/badge/Documentation-MkDocs-624080?style=flat">
  <img alt="Backend tests: pytest" src="https://img.shields.io/badge/Backend%20tests-pytest-0A9EDC?style=flat&amp;logo=pytest&amp;logoColor=white">
  <img alt="Frontend tests: Vitest" src="https://img.shields.io/badge/Frontend%20tests-Vitest-6E9F18?style=flat&amp;logo=vitest&amp;logoColor=white">
  <img alt="Browser tests: Playwright" src="https://img.shields.io/badge/Browser%20tests-Playwright-2EAD33?style=flat">
</p>

<h3 align="center">Domain &amp; Capabilities</h3>
<p align="center">
  <img alt="Domain: Clinical Genomics" src="https://img.shields.io/badge/Domain-Clinical%20Genomics-1F6FEB?style=flat">
  <img alt="DNA: Supported" src="https://img.shields.io/badge/DNA-Supported-1E90FF?style=flat">
  <img alt="RNA: Supported" src="https://img.shields.io/badge/RNA-Supported-20B2AA?style=flat">
  <img alt="Analysis: Somatic &amp; Germline" src="https://img.shields.io/badge/Analysis-Somatic%20%26%20Germline-8B5E3C?style=flat">
  <img alt="Reports: Immutable Snapshots" src="https://img.shields.io/badge/Reports-Immutable%20Snapshots-6B5B95?style=flat">
</p>

<h3 align="center">Security &amp; Governance</h3>
<p align="center">
  <img alt="Security: Casbin RBAC" src="https://img.shields.io/badge/Security-Casbin%20RBAC-2E8B57?style=flat">
  <img alt="Audit: Enabled" src="https://img.shields.io/badge/Audit-Enabled-2E8B57?style=flat">
</p>
<!-- badges:end -->

---

**Documentation:** [Read the guides](docs/README.md)

**Source Code:** [SMD-Bioinformatics-Lund/coyote3](https://github.com/SMD-Bioinformatics-Lund/coyote3)

---

Coyote4 is a clinical genomics application for reviewing DNA and RNA findings,
recording interpretations and preparing reports. Developed at the Section for
Molecular Diagnostics (SMD), Lund, it combines assay-specific analysis, controlled
access and traceable report snapshots.

## Getting started

| Task | Documentation |
| --- | --- |
| Review findings and prepare a report | [Clinical review](docs/user-guide/clinical-review-workflow.md) |
| Try synthetic samples in an isolated environment | [Demo installation](docs/deployment/demo-installation.md) |
| Install at a center | [Installation guide](docs/deployment/first-installation.md) |
| Upgrade an existing installation | [Upgrade procedure](docs/deployment/application-upgrades.md) |
| Configure an assay | [Install assay resources](docs/administration/install-assay-resources.md) |
| Submit samples from a pipeline | [Submission guide](docs/api/submit-sample.md) |
| Develop or troubleshoot | [Developer setup](docs/getting-started/developer-environment.md) · [Troubleshooting](docs/operations/troubleshooting.md) |

Provision transaction-capable MongoDB and Redis before installing the application.
The installer requires host Python 3.12 or later and supports native deployments,
Docker Compose and legacy `docker-compose` 1.29.2. The standard Docker API image
runs Python 3.14.10. Run `bash install.sh --help` to see the available commands.
[Deployment profiles](docs/deployment/installation-operations.md#entry-point-and-profiles)

The [documentation index](docs/README.md) organizes user guides, configuration,
operations and technical references. Each deploying center is responsible for
validating its clinical configuration and approving its use.

## Architecture

The React interface calls the FastAPI server. Clinical workflows and contracts
live in this repository's `coyote-core` package (imported as `coyote`). The
MongoDB adapter implements its persistence interfaces. Celery and Redis handle
background work. Core renders report HTML with `smd-reports` and converts it
to PDF with WeasyPrint. Saved [report snapshots](docs/reference/report-snapshots.md)
retain the reviewed findings, comment and configuration.

| Component | Responsibility |
| --- | --- |
| [Coyote Core](core/README.md) | Domain rules, application workflows and portable contracts |
| [API](api/README.md) and [Mongo](adapters/mongo/README.md) | HTTP host and persistence, distributed together as `coyote-server` |
| [Frontend](frontend/README.md) | Clinical review and administration interface |
| [pyClient](docs/core/README.md#coyote-pyclient) | Independent Python HTTP client |
| [Relay](services/relay/README.md) | Submission tools, a standalone directory watcher, API ingestion routes and workers |
| [Atlas](docs/core/README.md#coyote-atlas) | Reference resources and publication |
| [Demo](services/demo/README.md) | Synthetic data and guarded demonstration installation |
| [HOP](docs/operations/migrations/clinical-data.md) | Migration of historical Coyote v2 and v3 samples into v4 |

Core, server, Relay, Demo and the frontend share this repository and review
workflow. Atlas, pyClient and HOP are maintained in separate repositories.

Each component owns its documentation and tests. Root `tests/` covers composed
behavior; `deploy/`, `docker/` and `scripts/` contain maintained operational tools.
See the [architecture](docs/architecture/application-architecture.md) and
[packaging decision](docs/architecture/decisions/0004-installable-application-packages.md).

For audited clinical writes, MongoDB commits the data change and its audit receipt
in the same transaction. A worker delivers committed receipts to the audit store
and retries interrupted deliveries. [Audit and logging](docs/operations/audit-and-logging.md)

## Configuration

The API loads backend settings. The frontend receives public configuration, and
the [standalone Relay watcher](services/relay/docs/directory-service.md) has its own
connection and credential settings. Start with [deploy/env/example.env](deploy/env/example.env)
for the application. Keep private connections, credentials and storage settings
outside Git. Center contact, vocabulary and presentation settings live in a
separately reviewed configuration directory. Assays, gene lists, users and
published rules are persisted resources.

Production requires a public HTTPS URL and an explicit ingress mode. Behind a
reverse proxy, configure the trusted peers so access logs, rate limits and audit
events use the client address. Use scoped, expiring service tokens for Relay.
Legacy ingestion credentials require explicit enablement and scope.
[Proxy configuration](docs/deployment/containers-and-reverse-proxy.md#trusted-proxy-configuration)
· [Configuration ownership](docs/configuration/README.md)
· [Environment reference](docs/deployment/configuration-reference.md)

## Development and releases

For fast iteration, run the editable uv workspace locally with the backend watcher
and Vite. Source edits need no wheel rebuild. Docker development mounts backend
sources but requires an explicit service restart after Python changes; dependency
and image changes require a rebuild. Follow [editable development](docs/core/uv-development.md)
for commands and [test selection](docs/testing/test-strategy-and-quality-gates.md)
for component checks.

Pull requests into `dev-v4` and `master` run smoke tests,
type and API contract checks, and security scans. Release candidates for `master`
also test the installed distributions, database transactions and browser workflows,
and scan the built images. The release workflow generates software bills of
materials. A successful manual run on the accepted `master` commit also produces
provenance attestations for the release artifacts.

The production installer checks the wheel versions and SHA-256 digests against
the release record and requires a matching clean checkout. Before enabling
Argon2id password writes during an upgrade, verify that the retained rollback
image can authenticate those passwords.
[Release artifacts](docs/core/compatibility.md#build-and-record-an-application-release)
· [Rollback compatibility check](docs/deployment/application-upgrades.md#4-pause-writes-and-drain-active-work)

Contributions follow issue → focused branch → PR into `dev-v4`. Releases use a reviewed
PR from `dev-v4` into `master`, semantic versioning and an immutable version tag.
See [CONTRIBUTING.md](CONTRIBUTING.md) and the [release workflow](docs/project/releasing.md).

## License and attribution

Coyote4 and its Python packages use [GNU GPL version 3 only](LICENSE.txt).
Copyright holder and original developer: **Ram Nanduri**, affiliated with
**Sektion för molekylär diagnostik (SMD), Lund, Region Skåne, Sweden**.
Contributors: **Viktor Henmyr** and **Sailendra Pradhananga**.

See [LICENSING.md](LICENSING.md), [COPYRIGHT.txt](COPYRIGHT.txt) and [NOTICE.txt](NOTICE.txt).
Report vulnerabilities privately through [SECURITY.md](SECURITY.md); use synthetic
examples in the [issue tracker](https://github.com/SMD-Bioinformatics-Lund/coyote3/issues).
