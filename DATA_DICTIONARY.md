# GeoMind data dictionary

Start with the [source register](data/sample/nyc/register.json) for provenance, [source notes](DATA_SOURCES.md) for access and terms, and [quality ledger](DATA_QUALITY_REPORT.md) for exclusions. See the [physical data model](database/SCHEMA.md) for PostgreSQL types, column nullability, primary keys and all 45 foreign keys. Data in the interactive demo reside in [versioned files](data/sample). The web process works without a warehouse login.

## What the database contains

| Operation | Populated relations | Verification |
|---|---|---|
| `geomind db migrate` | `dim_city`, `dim_time`, `dim_transport_mode` and the migration ledger in `public` | SQL checksums are immutable once applied |
| `geomind db seed` | `dim_zone`, `dim_date`, `snapshot`, `snapshot_days` | Daily rows are compared in both directions. No individual trip rows are required |
| `geomind db load --profile full` | Geography, dates, `dataset`, `fact_zone_demand`, `fact_zone_arrivals`, `origin_destination_matrix` and a refresh of `daily_zone` | Per-version row and pickup reconciliation |
| `--include-trips` with the full loader | `fact_trips` | Optional row transfer from validated local Parquet. Requires extra disk and WAL |
| `geomind db create-reader` | No new facts. A dedicated login has access to `analytics_days` and `analytics_zones` | Test grants on an isolated deployment. See [warehouse operations](database/README.md) |

Other model, weather, location, street, image and simulation relations define extension points. Their presence alone does not imply they contain observations. The relevant tools read their own archives. Keep versions and geography vintages together. The current taxi identifiers are unique within this NYC study. Introducing another city or a new set of taxi boundaries requires a separate schema or versioned keys.

## Safe joins

- Use `dataset_id` plus `zone_id` and the UTC instant `ts` for the quarter-hour panel. Join arrivals on all three fields. An origin and destination are separate roles of the zone dimension.
- For daily comparisons, use `dataset_id`, `local_day` and `zone_id`. Count coverage before summing. Local dates have 92, 96 or 100 elapsed quarters depending on daylight saving. The spring transition is the only short day in this release.
- Keep a tract `geoid` as text, including leading zeroes. Pair it with its vintage. A spatial overlap with several zones creates several rows, so distribute additive totals with the provided weights before grouping.
- To replay a forecast, retain the issue instant, horizon in minutes, model version and data ID. Use only values available at the issue. A later observation attached for scoring is never an input to that forecast.
