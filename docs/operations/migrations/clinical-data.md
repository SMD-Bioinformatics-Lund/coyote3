# Migrate clinical data with Coyote HOP

Coyote HOP moves historical samples from Coyote v2 or v3 into an initialized v4 installation. It preserves sample ObjectIds and commits each sample, its linked records and an audit receipt in one MongoDB transaction.

## Select the source version

| Source | Legacy database | Export option | Batch command |
| --- | --- | --- | --- |
| Coyote v2 | `coyote` | `--source-version v2` | `hop2` |
| Coyote v3 | `coyote3` | `--source-version v3` | `hop3` |

Install the legacy reader (`coyote-hop[legacy]`) in a Python 3.10 environment. The v4 writer (`coyote-hop[mongo]`) uses a separate Python 3.12+ environment with [matching Core and server wheels](../../core/compatibility.md#build-wheels-for-hop). Run the commands below from a private migration directory. [HOP installation guide](https://github.com/SMD-Bioinformatics-Lund/coyote-hop/blob/dev/docs/getting-started.md)

## Source inspection and field mappings

Run `coyote-hop list-assays --source-version v3` to see the configured v3 assays. Use `v2` for the v2 list. Review the source collection, assay, diagnosis and blacklist mappings for the selected version. The v2 `tumwgs` and `fusion` assays are blocked until their hematology and solid groups can be distinguished.

Supply known missing file checksums and sizes with `--file-metadata-csv`, or case and control metadata with `--specimen-metadata-csv`. Give the same inputs to the preview and the write.

## Export one assay

In the legacy reader environment, set `COYOTE_HOP_SOURCE_URI` to the read-only source connection. Use a frozen clone or pause source writes for the duration of the export. The flag confirms that the operator has done this. Choose a new directory for the export.

```bash
coyote-hop export --source-version v3 --database coyote3 --assay hema_GMSv1 \
  --source-frozen --output ./v3-hema --logs-dir ./logs
```

HOP writes a manifest and the sample bundles. To migrate shared annotations and variant blacklist records as well, include `--include-shared` during export, preview and apply. Review the [variant blacklist mappings](variant-blacklist.md).

For v3 samples and their groups' D4 coverage exclusions, add `--include-shared coverage-exclusions` to export, preview and apply. Make a fresh export with this version of HOP. It reads `group_coverage` as shared data. The writer selects exclusions by the configured assay's `asp_group` and checks that the group exists in v4. Each accepted `d4_coverage_blacklist` record retains its ObjectId and commits with its own audit receipt. Whole-gene exclusions carry the group, gene and `region: gene`. Narrower exclusions also require a coordinate.

## Preview, apply and resume

Switch to the v4 writer environment. Preview a batch and check its review log before writing. The preview reads the local export.

```bash
hop3 --input ./v3-hema --assay hema_GMSv1 --batch-number 1 --batch-size 100 \
  --logs-dir ./logs
```

For a write, the destination must support MongoDB transactions and contain the mapped [assays](../../administration/install-assay-resources.md). Historical samples can reference a diagnosis before its definition is installed. Shared annotations require a registered diagnosis. Set `COYOTE_HOP_TARGET_URI` and `COYOTE_HOP_IDENTITY_URI` to its primary and identity connections. Supply the database names and deployment environment from that installation. This example targets a test installation.

```bash
hop3 --input ./v3-hema --assay hema_GMSv1 --batch-number 1 --batch-size 100 \
  --logs-dir ./logs --apply --target-database coyote4_migration_test \
  --environment test --identity-database coyote4_identity_test
```

To resume, repeat the command with the same export, batch selection, destination and log directory. HOP skips confirmed sample IDs and checks the destination if a previous commit was unconfirmed. Compare the completed IDs and flagged records with the export before advancing the batch number. Preserve referenced report and sequencing files separately.

With `coyote-hop migrate-batch`, the writer advances through the saved sample roster automatically. A flagged sample stays in its review workspace. An `unknown` write means the writer could not confirm the transaction outcome. HOP retains that sample for reconciliation and processes the remaining samples and batches. The final cohort summary reports exit status 3 if any write remains uncertain. Resume with the same output and log directories so the writer can check the original receipt.

If the command prints `Exit 3. Private diagnostics` for an individual batch and stops before the cohort summary, verify the HOP wheel installed in the **writer** environment. The build with continuation prints `Unconfirmed writes held for reconciliation` for that batch. Local builds can share a package version. Compare the wheel checksum with the tested artifact and reinstall it in both reader and writer environments before resuming.

![A migrated bundle and its audit receipt commit together. Maintenance delivers the receipt to central audit.](../../assets/diagrams/migration-audit-delivery.svg)
