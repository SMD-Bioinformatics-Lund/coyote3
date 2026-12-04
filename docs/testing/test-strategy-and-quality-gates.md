# Test strategy and quality gates

Tests protect clinical behavior, permissions, contracts and recovery. Each component
owns its tests; root tests verify application composition and cross-component behavior.
Use focused checks during development and comprehensive validation for a release.

A test earns its place by detecting a concrete failure. Assert an observable result
against a requirement or independently derived expectation, including relevant
boundaries, invalid inputs, denied access and recovery. Mock external dependencies,
not the behavior being verified. Avoid duplicate cases that exercise the same
failure mode. Test counts and coverage percentages help locate gaps; they do not
establish correctness or clinical readiness.

## Choose a regression to protect

Start with a failure someone could observe. Define the expected result from the public contract, a reviewed clinical fixture or the recovery procedure. Put the check with the component that owns the result.

| Change | Evidence to keep |
| --- | --- |
| Clinical filtering or reporting | A synthetic input and the expected finding, classification or saved report content. Include missing and zero values where they have different meanings. |
| Permissions or scope | An allowed request and a denied request. Verify the denied request produces no clinical change. |
| Database writes or worker recovery | A failure partway through the operation, a retry, and the final records and audit receipts. Use a disposable replica set for transaction guarantees. |
| Browser interaction | What a person can select, read, save or recover after a failure. Exercise keyboard access when it affects the action. |
| Installation or release | An executable command or installed artifact that exposes the failure. Use a synthetic profile for installer decisions and an isolated stack for service integration. |

Keep one case per distinct failure. Check links, shell examples and generated references in the documentation build. Review wording and visual styling directly.

## Test boundaries

![Test layers and quality gates](../assets/diagrams/test-coverage-map.svg)

### Python suite ownership

| Location | Scope |
| --- | --- |
| `core/tests` | Clinical rules, filtering, portable contracts and application workflows |
| `api/tests` | Host configuration, authentication, HTTP contracts and permission scope |
| `adapters/mongo/tests` | Query compilation, repositories and persistence integration |
| `coyote-pyclient` repository tests | HTTP transport, authentication, client resources and failures |
| `services/relay/tests` | Submission tools, manifests and ingestion worker composition |
| External `coyote-atlas` test suite | Reference validation, resources and publication |
| `services/demo/tests` | Synthetic resources and isolated installation safeguards |
| Root `tests/` | Package composition, transactions, architecture and operational tooling |
| `frontend/` | Vitest component/unit tests and Playwright application workflows |

Root `pytest.ini` collects the maintained Python suites. Package-local configuration
allows each component to run independently with its own coverage report. Package
helpers do not import another component's test helpers; root integration fixtures
may compose component behavior. Use explicit test paths to avoid unnecessary collection.

### Routine development checks

From the repository root, run the checks for the layer you changed.

| Change | Command | What it exercises |
| --- | --- | --- |
| Backend workflows or shared contracts | `make test-routine` | Synthetic Core intake, reporting and workflow tests, the API, Mongo adapter, Relay and Demo suites, and selected cross-component HTTP, reporting and repository checks. |
| Frontend | `npm --prefix frontend run test:coverage` | Frontend unit and component behavior with the configured Vitest coverage gates. |

The backend command measures branch and statement coverage across the same five
Python packages as the comprehensive suite and fails below 75%. Run the owning
test module as well when changing a specialized Core rule or deployment tool.
Use the [comprehensive quality gate](#unified-quality-gate) and the release-candidate
checks for a release, including installed wheels, real transactions and browser workflows.

### Fast smoke checks

Run from the repository root after [editable installation](../core/uv-development.md):

```bash
bash scripts/quality/run_package_tests.sh all --smoke
.venv/bin/python -m pytest -q tests/smoke --no-cov
npm --prefix frontend run test:smoke
```

These checks cover basic contracts, configuration, API/core composition, package
resources and shared confirmation behavior. They use synthetic inputs and in-process
transports. They do not start application services or contact a deployment database.
Each smoke test also belongs to its component's full suite.

The GitHub `quality` workflow first checks release metadata, changelog edits and
version progression against the PR base, then runs these commands, Python lint
and the sensitive-file guard. It runs for PRs into `dev-v4` and `master`,
pushes to `master`, and manual dispatch. One job uses cached dependencies and cancels
superseded runs. It has no full coverage, browser, container, load or database jobs.

Release PRs into `master` additionally run `release-candidate`. That workflow uses
the same disposable database and browser runners described below, tests installed
wheels outside the source checkout, and retains evidence for the exact candidate
commit. The final job rejects missing jobs, failed checks and mandatory test skips.
See [release acceptance](../project/releasing.md#prepare-the-release-pr) for artifacts
and branch-protection requirements. It does not run on ordinary PRs into `dev-v4`.

Smoke success is early feedback, not release approval or complete clinical validation.
The [release workflow](../project/releasing.md#choose-the-version) defines the
version and changelog requirements, including the limited changelog-label waiver.

### Independent package coverage

```bash
bash scripts/quality/run_package_tests.sh core
bash scripts/quality/run_package_tests.sh mongo --coverage
bash scripts/quality/run_package_tests.sh all --coverage
```

The runner changes to each component directory and uses its own pytest and coverage
configuration. It accepts `core`, `api`, `mongo`, `relay`, `demo` or `all`.
Source remains editable; no wheel rebuild is needed for a test change.

Atlas and pyClient own their suites in their separate repositories. Follow
[Atlas documentation](../core/README.md#coyote-atlas)
and [pyClient development](../core/README.md#coyote-pyclient)
to validate those packages. The application tests their installed integration
boundaries without collecting their external suites.

Each component's `pyproject.toml` defines its coverage floor and runtime scope.
Coverage includes unexecuted modules and branches; root integration observations
do not contribute to an independent component report. Keep reports local to their
component, and do not lower a threshold to conceal a regression.

## Primary execution commands

Use `.venv/bin/python -m pytest -q PATH` for an affected Python suite. For frontend changes:

```bash
npm --prefix frontend run lint
npm --prefix frontend run test:unit
npm --prefix frontend run build:verified
npm --prefix frontend run test:e2e
```

Vitest covers state, formatting and component behavior. Playwright covers user flows
with controlled API fixtures. Run `bash install.sh test-browser` for real-service
checks; it creates a new isolated container environment with synthetic data. See
[browser and release validation](browser-and-release-validation.md).

## Unified quality gate

Run the comprehensive local gate for a release candidate or a substantial cross-component change:

```bash
PYTHON_BIN=.venv/bin/python bash scripts/quality/run_quality_suite.sh
```

It runs the local backend suites, package and clinical-family coverage, typing and
contract checks, frontend lint/coverage/build/browser tests and documentation checks.
Install the development dependencies and Playwright browser first, as described in
[developer setup](../getting-started/developer-environment.md). The gate does not start
MongoDB or prove a deployed center's acceptance criteria.

Render deployment configuration as part of the gate when Compose files change:

```bash
COMPOSE_FILES="deploy/compose/docker-compose.yml deploy/compose/docker-compose.stage.yml" \
COMPOSE_ENV_FILE=deploy/env/example.env \
PYTHON_BIN=.venv/bin/python bash scripts/quality/run_quality_suite.sh
```

### Database integration

With `mongod` installed, the explicit runner creates disposable loopback-only replicas:

```bash
.venv/bin/python scripts/quality/run_transaction_tests.py -- -q tests/integration
```

The runner enables MongoDB test commands only on the replicas it creates. Ingestion
regressions use those replicas to exercise competing expired claims, stale-worker
fencing, repeated delivery, lost commit confirmation and worker process loss before
and after commit. Fault-injection tests refuse ordinary database targets.

It supplies test settings and terminates its child processes afterwards. These tests
cover transaction and authenticated runtime-permission behavior that an in-memory
store cannot prove. The release-candidate workflow runs the disposable transaction checks. Ordinary PR smoke checks use synthetic in-process tests. Never point these runners at production.
The archive-recovery case also requires a local Unix Docker socket and a cached
`mongo:8.2` tools image. It uses two additional disposable replicas, a private
archive directory and host networking on Linux/WSL; it does not pull images. It
checks restored documents, indexes and audit-chain integrity. Proxy cases use the
cached `coyote4-proxy:tested` image built with `docker build --target coyote4_proxy -f docker/Dockerfile.frontend -t coyote4-proxy:tested .` and loopback ports.
Check skipped tests in release evidence and explain whether their required environment
was available. See [deployment acceptance](browser-and-release-validation.md) for
real service and report checks.

## Coverage verification and quality gates

The repository coverage configuration and component configurations define the
required floors. Clinically important query, application and HTTP boundaries also
have family gates in `scripts/quality/run_family_coverage_gates.sh`:

```bash
PYTHON_BIN=.venv/bin/python bash scripts/quality/run_family_coverage_gates.sh
```

The comprehensive quality runner reuses the backend coverage database with
`--from-existing`; standalone execution collects coverage before evaluating families.
Aggregate coverage cannot replace checks for clinical selection and report behavior.
CI does not upload coverage artifacts. Retain release reports with the candidate's
version and artifact identifiers in the release validation record.

## Documentation checks

```bash
npm run docs:lint
.venv/bin/python scripts/docs/check_markdown_links.py
.venv/bin/python scripts/docs/check_operational_examples.py
.venv/bin/python -m mkdocs build --strict
.venv/bin/python scripts/docs/check_built_site.py
```

Review relevant generated references when contracts change. Read rendered pages for
clarity and inspect changed SVG assets in both themes. Do not maintain separate test
suites for logo generation, documentation phrasing or coding-session scaffolding.
Google-style docstrings should describe actual behavior; code review checks their
accuracy and Ruff checks formatting.

Documentation regression tests verify runnable ingestion examples, published filter
fields/defaults and deployment artifacts. The docs image checks build from the actual
image inputs and validate local links, anchors and assets; the installed-wheel check
renders the API viewers outside the checkout. Interactive API documentation retains
security, keyboard navigation, contrast and resource-selection checks. Do not assert
exact prose, CSS token values, border widths or source-file layouts.

## Release evidence

Record the candidate commit, component versions, commands and results, required
approvals, known limitations and recovery procedure. A skipped or unperformed check
is not a pass. Clinical wording, classification rules, report selection and assay
configuration require the center's validation and approval before use.

See the [release workflow](../project/releasing.md) and
[upgrade procedure](../deployment/application-upgrades.md).
