# Contribution and release workflow

`dev-v4` integrates Coyote4 changes. The `dev` branch serves Coyote3. `master` contains approved releases. A release
is identified by an immutable `vMAJOR.MINOR.PATCH` tag on the approved master commit.

## Resolve one issue

1. Create or reuse an issue describing the problem, affected module and acceptance criteria.
2. Branch from `dev-v4` using `feature/`, `bug/` or `task/`, for example `bug/123-report-summary`.
3. Implement the change, update relevant documentation and run the affected tests.
4. Open a PR into `dev-v4`. Link the issue, describe the resulting behavior and record
   validation and any configuration or compatibility impact.
5. Obtain review and merge after the smoke checks pass. Close the linked issue when
   its acceptance criteria are satisfied.

Keep unrelated work in separate issues and PRs. Clinical selection, interpretation,
report wording and access-control changes need review by the appropriate domain owner.

## Choose the version

Use semantic versioning for the application and each independently released component:

| Change | Version increment | Example |
| --- | --- | --- |
| Incompatible public contract or required incompatible configuration/data change | Major | `4.2.3` → `5.0.0` |
| Backward-compatible functionality | Minor | `4.2.3` → `4.3.0` |
| Backward-compatible correction | Patch | `4.2.3` → `4.2.4` |

A clinical correction may require validation and an upgrade notice even when its
version increment is a patch. Never move a published tag to a different commit.

`release.toml` records the application version and its exact component selections.
Each distribution owns its version in `pyproject.toml`. The server combines API and
Mongo source trees; those components share its distribution version. Change only
the affected component versions, update selected dependencies and `uv.lock`, and
keep application, package, HTTP API and configuration revisions distinct.
See [release compatibility](../core/compatibility.md) for their responsibilities.

Core, server, Relay and Demo are maintained in this workspace.
Atlas is maintained independently. Adopt its reviewed full Git commit
through `[tool.uv.sources]`, update `uv.lock`, and select its package version in
`release.toml`. The release artifact set contains five wheels: core,
server, Relay, Atlas and Demo. The normal image installs four; Demo is reserved for
the isolated demo target. The Python client is not an application dependency.

Update the root changelog with application highlights and affected package
changelogs with their changes. Synchronize derived metadata from the repository root:

```bash
npm run sync:version
.venv/bin/python -m scripts.release.check_release
```

Update README version badges to match the selected component versions, preserving
their established Shields.io styles, colors and groups.

CI checks versions and changelogs before installing test dependencies. Each PR
must edit `CHANGELOG.md`; a maintainer may waive that edit with the
`skip-changelog-update` label for changes that need no release note. Version
decreases are rejected. Every selected component needs a matching changelog heading,
and changing its version requires an edit to its changelog. The label does not
waive those version-specific requirements.

Ordinary PRs into `dev-v4` may retain their current versions. A release PR into
`master` must increase the application version and the version of each existing
component whose source or build metadata changed. API and Mongo share the server
version and have separate changelogs. This prevents publishing changed wheels
under an existing version. Run the same comparison locally against an available
target commit:

```bash
.venv/bin/python -m scripts.release.check_release --base-ref master --target-branch master
```

## Prepare the release PR

Open a release PR from `dev-v4` into `master`, titled `Release vX.Y.Z`. Include:

- Version and changelog link, with the included issues or PRs.
- Compatibility, configuration and migration requirements, if any.
- Validation results, known limitations and the approval record.

Run the [full local quality gate](../testing/test-strategy-and-quality-gates.md#unified-quality-gate)
and applicable database, browser, deployment and report acceptance checks on the
release candidate. Build the selected wheels and images using the
[artifact procedure](../deployment/application-upgrades.md). Validate the artifacts
that will be promoted; retain their identifiers and the test results.

Ordinary PRs into `dev-v4` run inexpensive smoke checks. PRs into `master` also run
the `release-candidate` workflow; it can be dispatched manually on a candidate branch.
It tests clinical regressions and installed wheels, exercises transactions and
recovery against disposable MongoDB replicas, and runs browser acceptance against
its own synthetic container stack. Mandatory tests cannot be skipped or marked as
expected failures. Both jobs must succeed for `Release candidate acceptance` to pass.

Retain the candidate artifacts: the tested wheels, their hashes, test reports,
browser image identifiers and `acceptance.json`. Evidence is bound to the exact Git
commit tested (the proposed merge commit for a release PR). Any changed candidate
must be tested again. Download accepted artifacts into release storage before their
30-day CI retention expires; do not substitute rebuilt wheels without revalidation.

These automated checks do not approve clinical use or establish production storage
controls. Record center approval, applicable clinical fixture review, backup/restore
acceptance and the [audit checkpoint acceptance](../operations/audit-and-logging.md#scheduled-checkpoint-exports)
result. A failed required check blocks release; record genuinely optional operational
checks as not applicable with a reason, never as passed.

## Tag and publish

After the release PR is approved and merged, a maintainer verifies the release
commit on `master`, creates the annotated `vX.Y.Z` tag on that commit, pushes the
tag and creates the GitHub release from it. The release notes contain user-facing
changes, upgrade requirements and known limitations; link the reviewed changelog
and approved artifacts. Do not tag the development branch or include internal
review discussions in release notes.

If the merged commit SHA differs from the tested candidate, dispatch
`release-candidate` on `master` and retain that successful evidence before tagging.

Publication is a maintainer action; this repository does not automatically deploy
or publish Python packages when a tag is created. Deploy through the center's
[upgrade procedure](../deployment/application-upgrades.md), with a verified backup,
rollback plan and recorded acceptance. Merge any release-only corrections back
into `dev-v4` so subsequent work starts from the released behavior.

Require `Smoke checks` on `dev-v4` and `master`, and `Release candidate acceptance` on
`master`. Keep `master` up to date with its target before merging so the approved
merge candidate matches the tested tree. Do not require the release-only job on
`dev-v4`. A maintainer must configure these protections in GitHub after the workflow
is published; adding its YAML does not enable branch protection. Remove requirements
for retired job names and retain review requirements for workflow changes.

## Urgent corrections

For an urgent production correction, open an issue and a focused branch from the
released master commit. Use the same review, validation and release requirements;
issue a new patch version and tag. Bring the correction back into `dev-v4`. Never
rewrite the released tag or bypass audit and clinical approval requirements.

## Security evidence for an accepted candidate

The release-candidate backend builds the production server image from the tested wheel directory. It also builds the separate verified demo, frontend, edge proxy, documentation and standalone Relay watcher images. The watcher takes its Core and Relay wheels from the tested artifact directory. The server image must read its own Argon2id verifiers with its password writer set to scrypt. Before changing the writer in a deployment, repeat the [cross-image check](../deployment/application-upgrades.md#4-pause-writes-and-drain-active-work) against the actual retained rollback image. It records each local image ID and generates CycloneDX inventories for the six distributable images, the source-built comparison server, the wheels and the locked frontend packages. The scanner evaluates each image's operating-system and language packages. A high or critical result blocks candidate acceptance. Update the affected base or dependency deliberately, refresh the multi-architecture digest, and rerun the gates on the new commit. Review changes in supported architectures, upstream changelogs and OS package support when refreshing a base.

After merge, run the workflow on the exact `master` commit. The provenance job is restricted to that manual workflow after acceptance. It attests the wheel, release-record.json and inventory digests and the six compressed Docker archives made from the exact image bytes passed to the scanner. It also attests the image-ID files. Verify each downloaded artifact against the expected repository, source commit, ref and workflow before promotion. For example, with `RELEASE_COMMIT` and `ARTIFACT` set to the expected full SHA and downloaded file:

```bash
gh attestation verify "$ARTIFACT" --repo SMD-Bioinformatics-Lund/coyote3 \
  --signer-workflow SMD-Bioinformatics-Lund/coyote3/.github/workflows/release-candidate.yml \
  --source-ref refs/heads/master --source-digest "$RELEASE_COMMIT"
```

Verify the downloaded server, demo, frontend, proxy, documentation and standalone Relay watcher archives individually before using `docker image load --input "$ARTIFACT"`. Check the loaded image ID against its verified ID file. The archives expire from candidate storage after seven days and must be retained for promotion and rollback. Registry manifests have separate digests and require registry-side verification. Sites promoting a registry image must separately bind and verify the promoted manifest digest and restrict push access. Archive evidence before workflow artifacts expire. Restrict changes to release workflows through review and configure required branch checks in GitHub administration. Signing support and organizational acceptance have to be exercised on a published candidate.
