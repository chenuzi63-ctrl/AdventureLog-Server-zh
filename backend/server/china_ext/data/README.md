# China extension static data

`placeholder.json` reserves the package data layout for M0. Production datasets
must be reviewed before being added here; no real API key, credential, private
endpoint, or personal data may be committed.

## File conventions

- Use UTF-8 JSON or CSV and descriptive lowercase names such as
  `scenic_5a_2026.json`.
- Store coordinates as numeric `lng`/`lat` pairs, in that order.
- Use WGS-84 by default. If a source uses GCJ-02 or BD-09, declare it in the
  metadata and normalize it during import rather than silently mixing CRS.
- Keep source data separate from normalized output and record any transforms.

## Dataset metadata

Every dataset needs a companion `<filename>.meta.json` containing:

| Field | Required | Meaning |
| --- | --- | --- |
| `name` | yes | Stable dataset identifier |
| `version` | yes | Source or release version |
| `source` | yes | Publishing organization or project |
| `source_url` | yes | Public source location, without credentials |
| `license` | yes | Redistribution license or usage terms |
| `updated_at` | yes | Source update date in ISO 8601 `YYYY-MM-DD` form |
| `crs` | yes | `WGS84`, `GCJ02`, `BD09`, or a documented projected CRS |
| `checksum_sha256` | yes | SHA-256 of the dataset file |
| `notes` | no | Coverage, omissions, and normalization details |

The loader should reject missing metadata, unsupported CRS values, malformed
coordinates, and checksum mismatches before importing a future dataset.
