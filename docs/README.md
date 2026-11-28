![Coyote4](assets/coyote4-logo.svg)

<!-- badges:start -->
![Coyote4: 4.0.0](https://img.shields.io/badge/Coyote4-4.0.0-4F46A5?style=flat) ![License: GPL-3.0-only](https://img.shields.io/badge/License-GPL--3.0--only-2E7D32?style=flat)
<!-- badges:end -->

[Read the service handbook](handbook.md) for the complete workflow from installation to a saved report. For a specific job, go directly to its guide.

## Find a guide {#start-with-a-task}

| I need to | Start here |
| --- | --- |
| Review a sample and issue a report | [Clinical review](user-guide/clinical-review-workflow.md) |
| Install or change assay settings | [Assay installation order](administration/install-assay-resources.md) · [Revisions and existing samples](administration/planning-configuration-changes.md) |
| Run Coyote4 for the first time | [Docker](deployment/first-installation.md) · [Native Linux or WSL](deployment/installation-operations.md#native-application-on-wsl-or-linux) · [Synthetic demo](deployment/demo-installation.md) |
| Maintain a running installation | [Index maintenance](deployment/installation-operations.md#standalone-index-maintenance) · [Upgrades](deployment/application-upgrades.md) · [Restarts](deployment/application-redeployment.md) |
| Submit a pipeline result | [Credentials](api/authentication.md) · [Submit a sample](api/submit-sample.md) |
| Investigate missing data | [Sample readiness](user-guide/sample-readiness-and-missing-results.md) · [Service troubleshooting](operations/troubleshooting.md) |
| Develop a change | [Developer environment](getting-started/developer-environment.md) · [Test strategy](testing/test-strategy-and-quality-gates.md) |

## Technical reference

[Clinical concepts](reference/clinical-concepts.md) defines terms used in the guides.
Use [data references](reference/README.md) for exact fields and input formats,
or [packages and integrations](core/README.md) for component documentation,
Relay and the Python client.
