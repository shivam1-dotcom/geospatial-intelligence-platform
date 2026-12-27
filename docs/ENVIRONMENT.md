# Urban environment

Use the [source notes](../DATA_SOURCES.md#regional-environmental-observations), [receipts](../reports/environment-sources.json), [measurement audit](../reports/environment-qa.json) and [evaluation protocol](../EXPERIMENTS.md#environment-protocol) with this study. Its purpose is historical screening and method comparison. For current conditions and warnings use the appropriate local agencies.

## Reproduce the measurement archive

```sh
uv sync --locked --extra raster
geomind environment download
geomind environment prepare
```

With an activated environment, these commands acquire all 16 files and build four compressed Parquet tables plus a manifest in `data/silver/environment`. Optionally pass `--mirror DIRECTORY` to download to reuse original federal files by their exact published name. Only use a trusted, unmodified copy. The command fetches any missing files. Use `--refresh` to request new source versions while preserving the old content-addressed objects.

| Table | Grain and column definitions |
|---|---|
| pm25 | One site and local date. Station combines state, county and site codes with leading zeros. PM2.5 is the arithmetic mean of hourly samples in µg/m³. Preserve hours, percent, method, monitor occurrence code, event inclusion and original datum. |
| precipitation | One gauge and source day. `precip_mm` is daily precipitation in mm. `trace` indicates precipitation below the reporting threshold. M, Q and S flags and raw observing time preserve the reporting context. |
| deployments | One FloodNet sensor ID. Contains name, point, borough, installation and removal dates, tidal influence, local low-point offset in inches and a full-2024 deployment flag. |
| events | One episode per sensor and GMT start. End time, maximum depth in inches, duration and minutes above four inches. The ingestion verifies elapsed time to three seconds. |

All published point coordinates use longitude, latitude. NAD83 monitor coordinates are transformed to WGS84. Air quality uses a regional rectangle between 74.50° and 73.48° W and 40.28° and 41.18° N. The final series include sites in New York and New Jersey. A site can switch methods. The pipeline rejects unreviewed simultaneous qualifying monitors at the same site. A gap can reflect installation dates, reporting or the completeness screen. Missing days remain missing.

The study retains one slightly negative daily mean as published. It indicates measurement noise near zero. Displayed estimates and counts use explicit units. No individual health outcome or parcel-level flood diagnosis can be inferred from these data.
