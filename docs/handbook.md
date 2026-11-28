# Coyote4 service handbook

Follow a sample from installation through intake, review and a saved report. Each chapter names the component responsible for the next step and shows how to check the result. The chapters also form the print edition.

## Application and Core {#application-and-core}

Coyote Core defines what an assay, sample, finding and report mean. The server supplies storage, identity and permissions. The browser and pipeline clients use the server's HTTP API. Understanding that boundary helps answer a common question during review. A filter can change which rows appear on screen, while saving a classification or report creates a durable clinical record.

- [The application and its packages](core/README.md)
- [Clinical concepts and record identities](reference/clinical-concepts.md)
- [Using Core in a trusted host](../core/docs/usage.md)

## Installation and storage {#installation-and-storage}

Choose Docker or native Linux/WSL for the application. Prepare MongoDB and Redis first, then deploy using the center's environment file. On a fresh installation, request the index build explicitly. On a populated database, the index plan lets the operator schedule a large collection before cutover. Keep the environment, database names and application URL together in the deployment record.

- [First installation with Docker](deployment/first-installation.md)
- [Native installation on Linux or WSL](deployment/installation-operations.md#native-application-on-wsl-or-linux)
- [Plan and build MongoDB indexes](deployment/installation-operations.md#standalone-index-maintenance)
- [MongoDB services and connection settings](architecture/mongodb-topology.md#logical-services)

## Assays and shared configuration {#assays-and-configuration}

A laboratory configures the assay it runs, the diagnosis being investigated and the settings to apply in each environment. Install the shared resources first. A sample records its configuration revision at intake. When the laboratory changes a shared gene list, new samples can use the updated configuration. For an existing sample, a reviewer can inspect the differences and decide whether to apply them.

- [Install an assay and its dependencies](administration/install-assay-resources.md)
- [Change an existing configuration](administration/planning-configuration-changes.md)
- [Check access by assay and environment](administration/permissions-and-access.md#access-by-assay-and-environment)
- [Preview and validate reporting rules](administration/report-rule-authoring.md#preview-and-validate)

## Relay and pipeline submission {#relay}

Relay connects the pipeline's output directory to the ingestion API. Local validation catches manifest and file errors before upload. For background submissions, the job receipt identifies the server's decision if a pipeline host disconnects. Keep the receipt beside the manifest until the job reaches a confirmed outcome. An accepted upload and a sample ready for review are two distinct points in that workflow.

- [Prepare the manifest, submit and confirm intake](api/submit-sample.md)
- [Recover an interrupted submission](operations/ingest-job-recovery.md)

## Clinical review and reports {#review-and-reports}

Start in **Samples** and confirm the sample identity, diagnosis, assay and readiness. Review findings in the selected analysis and check which filters are in effect. Finding comments record observations about individual events. The sample comment supplies the conclusion used in the report. Review the preview, save the report and check the recorded version and artifact status.

- [Review a sample and record the interpretation](user-guide/clinical-review-workflow.md)
- [Understand the sample's gene lists](user-guide/gene-lists-and-assay-context.md)
- [Preview a report and verify the saved result](user-guide/report-preview-and-save.md)

## API and external integrations {#api-and-integrations}

The API explorer and reference describe the contract served by the current installation. Use its configured URL prefix and a credential scoped to the intended operation, assay and environment. For scheduled submissions, retain the job identity and check the outcome before retrying. Coyote pyClient provides a Python interface to the HTTP API. The package guide in the opening chapter includes its documentation.

- [Using the server API](api/README.md)
- [Session and token choices](api/authentication.md#openapi-authorization-options)
- [The server's application interface](../api/docs/usage.md)

## Atlas and reference data {#atlas}

Atlas supplies versioned reference resources. Installing a software release selects the provider available to the application. Installing or publishing a dataset is an explicit data operation. During review, check the source and version of the evidence. An unknown record count and a dataset containing zero records carry different meanings.

- [Check installed reference releases](operations/knowledgebase-updates.md)
- [Sources and evidence in clinical review](reference/knowledgebases/README.md)

## Operations, audit and recovery {#operations-and-audit}

The operator needs three kinds of evidence after a failure. The request or job ID identifies the operation. The database records establish what committed. The state of any file, notification or other delivery shows what remains to finish. Use the owning service's recovery procedure before repeating a write. Keep database backups and the corresponding report files together in the recovery plan.

- [Transactions in the MongoDB adapter](../adapters/mongo/docs/usage.md)
- [Worker ownership and queues](operations/background-delivery.md#worker-ownership)
- [Verify audit integrity](operations/audit-and-logging.md#traceability-integrity-verification)
- [Back up and restore an installation](operations/backup-and-recovery.md)

## Demo and release verification {#demo-and-validation}

Use the isolated Demo installation to rehearse intake, review and reporting with synthetic samples. A release candidate also needs evidence from its installed packages, database transactions and browser workflows. The center then verifies the deployed configuration, permissions and reporting results for its own use.

- [Install and use the isolated demo](deployment/demo-installation.md)
- [Choose the regression to exercise](testing/test-strategy-and-quality-gates.md#choose-a-regression-to-protect)
- [Verify a center deployment](deployment/acceptance-checklist.md)
