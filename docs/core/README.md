# Packages and integrations

<!-- badges:start -->
![Coyote4: 4.0.0](https://img.shields.io/badge/Coyote4-4.0.0-4F46A5?style=flat) ![License: GPL-3.0-only](https://img.shields.io/badge/License-GPL--3.0--only-2E7D32?style=flat)
<!-- badges:end -->

Pipeline hosts submit sample bundles with Relay. Other integrations can call the HTTP API directly or use pyClient. Application hosts use Core to run the same clinical workflows with their own authenticated context. Atlas supplies reference datasets. [Full installation](../deployment/README.md)

## Application packages

| Package | Responsibility | Documentation |
| --- | --- | --- |
| Coyote Core | Shared models, validation, analysis and reporting workflows | [Coyote Core guide](../../core/docs/README.md) |
| Server | FastAPI host and MongoDB adapter, distributed together | [API guide](../../api/docs/README.md), [MongoDB guide](../../adapters/mongo/docs/README.md) |
| Relay | Pipeline submission commands, ingestion routes and workers | [Relay guide](../../services/relay/docs/README.md) |
| Demo | Synthetic data and installation in isolated targets | [Demo guide](../../services/demo/docs/README.md) |
| Frontend | React review and administration interface | [Frontend guide](../../frontend/docs/README.md) |

## Coyote Atlas

Atlas maintains checked HGNC/VEP reference bundles, provenance and publication.
The application installs a reviewed Git commit. Package updates do not overwrite
installed references; operators select and install data explicitly.

[Atlas documentation](https://github.com/SMD-Bioinformatics-Lund/coyote-atlas/blob/dev/docs/README.md)

## Coyote pyClient

pyClient provides synchronous and asynchronous Python access to a running Coyote
API for external scripts, notebooks and applications. It is maintained separately
and is not installed by the Coyote application.

[pyClient documentation](https://github.com/SMD-Bioinformatics-Lund/coyote-pyclient/blob/dev/docs/README.md)

## Develop across packages

- [Editable development with uv](uv-development.md): prepare the workspace and run local services.
- [Application operations](application-core.md): supply trusted host capabilities to core.
- [Package boundaries](package-boundaries.md): understand ownership and dependencies.
- [Version compatibility](compatibility.md): select and build compatible releases.
