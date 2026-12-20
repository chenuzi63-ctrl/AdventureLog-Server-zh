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

## F3 footprint datasets

- `china_regions.json` contains the 34 province-level records plus a small set of
  city/district seed centres. Coordinates are WGS-84; no GCJ-02 conversion is
  applied during import.
- `china_regions.geojson` contains the 34 province-level WGS-84 polygons. Its
  companion metadata records the DataV.GeoAtlas/AMap source, usage terms, SHA-256
  checksum, and the one-time GCJ-02 to WGS-84 normalization. The checked-in file
  is already normalized; the importer does not transform its coordinates.
- `scenic_spots.json` contains the initial 5A/4A catalogue. Add curated records
  to this file and rerun the importer; `code` is the stable idempotency key.
- `transport_catalog.json` remains the source for rail-line and national-road
  check-in validation and API listings.

Run the idempotent importer from `backend/server`:

```bash
python manage.py import_china_static_data
```

The bundled `china_regions.geojson` enables province-level `ST_Contains` coverage
by default. To import another reviewed WGS-84 `FeatureCollection`, pass an
explicit path:

```bash
python manage.py import_china_static_data --regions-geojson /secure/path/china_regions.geojson
```

Each feature needs `properties.adcode`; `name`, `level`, `parent_adcode`, and
`center`/`centroid` are used when present. Polygon and MultiPolygon geometries
are accepted, and a missing centre falls back to the geometry centroid. The
command updates existing rows by `adcode`, so it can be rerun safely after the
full GeoJSON replaces the seed-only coverage.

Validate catalogue counts, province coverage, coordinate structure, metadata, and
the polygon checksum without requiring Django or a database:

```bash
python3 china_ext/data/validate_static_data.py
```

GEOS topology checks and PostGIS point-in-polygon matching are covered by
`china_ext.tests.test_region_polygons`.

Backfill automatic province/city/district visits from official locations with:

```bash
python manage.py backfill_china_footprints --batch-size 500
```

Use `--username <name>` to restrict a run to one official user account.
