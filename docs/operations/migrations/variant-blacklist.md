# Variant blacklist records

The `blacklist` collection stores one record per allele. A direct match to the sample's assay ID in `in_normal_perc` marks the variant as blacklisted, including when the recorded percentage is zero. A match only to `asp_groups` gives the reviewer a yellow group indication and leaves the finding editable.

```json
{
  "simple_id": "7_100_A_T",
  "simple_id_hash": "666b4e86991008843943a5e5b5118ae0",
  "chrom": "7",
  "pos": 100,
  "ref": "A",
  "alt": "T",
  "asp_groups": ["hematology", "solid"],
  "in_normal_perc": {
    "hema_gmsv1": 0.2,
    "solid_gmsv3": 0.05
  }
}
```

## Migrate legacy records

Review `BLACKLIST_MAPS` in HOP's `config.py` for each source version. The legacy assay label supplies the group. Configure the destination assay IDs that should inherit each measurement and confirm its unit. HOP keeps percentages as supplied and multiplies a confirmed fraction by 100. It flags an unresolved measurement or an allele whose encoded identity disagrees with its coordinates.

HOP splits the legacy allele string into chromosome, one-based position, reference and alternate alleles and derives the same canonical ID and hash used for variants. The destination must have each mapped assay installed in a matching group.

Include `--include-shared` at export, preview and apply. Shared records are processed independently of sample ownership and can be committed before a historical report that references them. See the [HOP migration commands](clinical-data.md).
