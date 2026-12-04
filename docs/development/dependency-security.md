# Dependency Advisory Policy

Upgrade vulnerable dependencies when a compatible fixed release exists. Do not use
blanket scanner suppression. Record an advisory-specific exception only with an
applicability assessment, mitigation, regression tests, and a review date.

## Python runtime and tooling

API and worker images use stable Python **3.14.10**, with the default GIL-enabled
interpreter. Runtime CI tests the same patch release. Shared scripts, documentation,
and security tooling also retain Python 3.12 compatibility. No prerelease Python
runtime or Rust toolchain is required by the supplied Dockerfiles.

Starlette, pyasn1, and idna are explicitly pinned to patched releases. pyasn1
0.6.5 addresses decoder CPU-exhaustion advisories affecting 0.6.4. FastAPI
0.141.1 uses nested router contexts; route contract and authorization tests inspect
them with `fastapi.routing.iter_route_contexts`, including schema-hidden routes.

Runtime pins include Brotli 1.2.1, dnspython 2.9.2, filelock 4.2.1, and PyMongo
4.18.3. After updating the package manifests and `uv.lock`, run
`.venv/bin/python scripts/quality/check_dependency_consistency.py --write-runtime`
to regenerate the runtime requirements and validate each pin against the lock. Docker uses `docker/python-constraints.txt` when resolving runtime packages for the API, development images, documentation builders and standalone Relay. The constraint export covers the workspace, all extras and all dependency groups. Each image still installs only its own requested packages. Platform markers select applicable versions. Atlas and the workspace distributions come from their separate artifacts.

Regenerate the constraints after updating `uv.lock` with the workspace’s pinned uv version. CI compares the export byte for byte.

```bash
uv export --frozen --all-packages --all-extras --all-groups --no-emit-workspace \
  --no-emit-package coyote-atlas --no-hashes --no-annotate --no-header > docker/python-constraints.txt
```

This export constrains package versions. The release manifest separately verifies the SHA-256 digests of the Coyote wheels. Index availability, OS repositories and build-time tools still affect rebuilds.

The second review compared Python imports in tracked code with reverse dependencies
in `uv.lock`. Starlette is used by the API, billiard by Relay task handling, and
Werkzeug by the legacy password verifier. FontTools and Pillow also serve tooling or
tests, and the rendering stack requires both. WeasyPrint, Jinja2 and HTML/CSS
processing depend on cffi, MarkupSafe, cssselect2, tinycss2 and webencodings.
Pydantic requires pydantic-core. The HTTP stack uses idna, LDAP uses pyasn1,
PyMongo uses dnspython, and Celery uses click and python-dateutil. The reporting
package selects Brotli. Some direct version constraints deliberately select
security-reviewed versions of transitive packages.

The server no longer installs `colorlog`. The workspace had no importer, logging
configuration reference or other locked consumer. Its removal preserves the
application's own logging handlers. Independently maintained launchers that import
it must declare their dependency.

Audit the declared dependencies and the installed environment:

```bash
.venv/bin/pip-audit -r requirements.txt
.venv/bin/pip-audit -r requirements-dev.txt
.venv/bin/pip-audit
npm audit
npm --prefix frontend audit
```

Existing virtual environments can retain vulnerable transitive dependencies even
when a fresh resolution is clean. Rebuild or update those environments and audit
them again; a clean manifest audit does not validate running container images.
GitHub alerts track the default branch, so fixes on a release branch do not close
those alerts until incorporated into the default branch and rescanned.

The documentation tooling overrides `re2js` to 2.8.7 because markdownlint 0.42.0
selects a vulnerable release. This addresses
[GHSA-gg6h-894w-4m9c](https://github.com/advisories/GHSA-gg6h-894w-4m9c)
without downgrading markdownlint. Reassess the override when markdownlint updates.

## WeasyPrint presentational hints

Reviewed: 2026-09-09. Reassess whenever WeasyPrint changes.

`PYSEC-2026-3412` (`CVE-2026-49452`, `GHSA-jhhc-3hcp-qhm5`) affects CSS construction
when HTML presentational hints are enabled in affected releases. Coyote4 pins
WeasyPrint 70.0; the dependency audit passes without an advisory exception.
Coyote4 explicitly calls `write_pdf(presentational_hints=False)` and uses
a resource fetcher restricted to embedded PNG/JPEG images, validated self-contained
SVG logos, and WOFF2 fonts. SVG scripts, external references and nested images are rejected.
Network URLs, local files and oversized embedded images are rejected.

Regression tests in `core/tests/unit/reporting/test_release_regressions.py` verify the
disabled option and forbidden resource schemes. CI does not suppress this advisory.
Removing or relaxing either protection requires reassessing the renderer before release.

Passing dependency checks is not approval to render arbitrary HTML. PDF layout
must also be reviewed before clinical deployment after renderer upgrades. See the
[upstream advisory](https://github.com/advisories/GHSA-jhhc-3hcp-qhm5).

## Finding disposition

The security workflow scans a clean tracked tree and dependency locks with a digest-pinned Trivy image. The candidate gate separately scans the built server, edge proxy, frontend, documentation and standalone Relay watcher images. Review the scanner version, database date and skipped analyzers with each result. Do not copy secret match contents into issues or CI artifacts.

Triage critical findings before promotion. High and critical findings block the candidate. Validate exposure and patched versions, including distribution backports, with the package owner. Track medium and lower findings in the maintenance backlog with an owner and review date. A proposed exception must identify the exact finding, artifact digest, compensating control, approving owner and expiry; it requires organizational review. The workflows do not automatically accept exceptions.

The frontend lock contains a scoped override for the code-generation tool's transitive cross-spawn dependency. Review the override when upgrading the generator and remove it when its own dependency resolves to a patched version. Include development dependencies in the source scan because these tools run during builds.
