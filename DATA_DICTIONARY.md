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

## Trip processing

[Source and timing](DATA_SOURCES.md) · [processing code](geomind/lake) · [column and array reference](docs/FILES.md)

One vendor row is one reported transaction. Records can be resubmitted, corrected or have incomplete secondary fields. A pickup is eligible when the local timestamp resolves within the source month and the origin is a mapped taxi zone. Duplicate evidence stays in the audit. The accepted trip table and quarantine stay local.

| Stage and keys | Field | Unit and interpretation |
|---|---|---|
| Raw monthly Yellow, original row | `tpep_pickup_datetime`, `tpep_dropoff_datetime` | Local New York wall times with no elapsed-time arithmetic until resolution |
| Same | `PULocationID`, `DOLocationID` | TLC area identifiers. Codes 264 and 265 lack mapped taxi polygons |
| Same | `trip_distance`, `fare_amount` | Reported miles and meter fare in USD, distinct from the total payment |
| Accepted, source month + `row_id` | `pickup_utc`, `dropoff_utc` | UTC instants. The end must follow the start by at most 24 hours or is null |
| Same | `origin`, `destination` | TLC IDs 1–263. A missing destination does not erase an eligible pickup |
| Same | `distance_km`, `fare_usd` | Finite 0–150 miles multiplied by 1.609344, otherwise null. Finite fares retain negative corrections |
| Quarantine | `reason` | First applicable pickup rejection, with source row and original fields. Rejected rows do not enter the count |
| `panel.parquet` | `ts`, `wall`, `zone_id` | Start of elapsed UTC quarter, local label, TLC ID. Coverage is half-open |
| Same | `observed`, `pickups`, `arrivals` | Coverage flag, accepted starts and usable ends in the respective zone and time bin. A covered zero is meaningful |
| `hourly.parquet` | `hour_utc`, `local_start`, `bins` | Hourly grouping with quarter count and both activity measures |
| `flows.parquet` and `train_flows.parquet` | `origin`, `destination`, `trips`, `mean_km`, `mean_minutes`, `mean_fare_usd` | Ordered pair counts and observed means. Use only the training prefix for historical model inputs |
| `trip_stats.parquet` | `zone_id`, `trips`, `mean_distance_km`, `distance_deciles`, `fare_deciles`, `mean_duration_min` | Descriptive pickup-zone summaries. Missing fields can change a statistic's denominator |

## Offline mobility and forecasts

Paths below are relative to [data/sample](data/sample). The main demo is the full historical New York release. Verify storage types and dimensions in [the generated inventory](docs/FILES.md).

**Time axis.** Read `nyc/snapshot.json`. The release `f9a0cfd4c17ed85c` starts at 2024-01-01 05:00 UTC. Add `i × 15` elapsed minutes before converting to `America/New_York`. Column `j` is `zone_ids[j]`, never the raw TLC ID. [The 17,468 × 263 history](data/sample/nyc/README.md) contains 4,594,084 zone-quarters. Signed `-1` means missing in the compact count format. This study has complete pickup coverage after the filters.

**Issue and target.** For June row `r`, the issue is history index `test_start + r`. The newest completed quarter has an additional one-quarter availability delay. The 60-minute outcome is the sum of pickups starting at that issue through its next three bins. The last three issues have incomplete targets. The dashboard's timeline and API use the absolute index. Use row zero of the forecast matrix for the first test issue, at index 14,588.

| Stored component | Interpretation |
|---|---|
| `nyc/analysis.parquet` | Full repaired WGS84 geometry for spatial predicates. `lon`, `lat` are representative points. Local distance and area calculations use EPSG:32618 |
| `nyc/zones.geojson.gz` | Simplified display boundaries, counts, area in km², density, neighborhood statistics and trip summaries. `gi_z` and `local_i` are local statistics, `gi_q` and `local_q` are adjusted significance values. See [spatial methods](ARCHITECTURE.md#spatial-methods) |
| `nyc/history.npz` | Pickup and arrival matrices in quarter-major order. Do not infer a vehicle inventory by subtracting one from the other |
| `nyc/replay-{15,30,60}.npz` | Predicted pickup totals. `previous` scales the latest available bin, `day` and `week` use the same local time, `average` uses the training clock and zone. `poisson` and `lightgbm` are fitted models. Missing trailing windows use NaN |
| `nyc/replay-xgboost.npz` | Horizon-specific valid rows only. There are 2,880, 2,879 and 2,877 rows for the three horizons |
| `nyc/replay-stgcn.npz` | All three heads use 2,877 common issues. Restrict competitors to these same rows when assessing the graph |
| `nyc/forecast.json`, `xgboost.json` and `challenger.json` | Evaluation, model identity and interval metadata. Uncertainty is calibrated per method. Aggregate point estimates separately and avoid summing marginal interval endpoints |
| `nyc/flows.json` and `train_flows.json` | Up to 16 destinations per origin for visual summaries. These are incomplete matrices |
| `nyc/patterns/counts.npz` | All ordered pairs by pickup month, weekend flag and six-hour local band. `flows` has three trailing destination buckets in order of invalid end time, unmapped and outside study. `distances` has nine bands including zero and unknown. Both reconcile to starts by origin |
| `nyc/services/counts.npz` | Yellow, Green and high-volume FHV by elapsed UTC hour and pickup zone. These publish parallel service counts with their own filters. No rider IDs or vehicle trajectories are inferred |

**Intervals and errors.** [Model definitions](MODEL_CARD.md) specify the calibration period and residual bins. MAE and RMSE use pickups per zone and horizon. WAPE divides total absolute error by total observed demand, so quiet zones carry little weight. Coverage counts outcomes inside the reported interval. A 90% target for the population does not imply 90% in every zone.

## City and geographic layers

| Location | Grain, units and caveats |
|---|---|
| [Civic cube](docs/CIVIC.md) | `nyc/civic/counts.npz` axes are period, group, measure and geography. Period 0 covers the study or dated inventory. Group 0 is all groups. Geography 0 means unplaced. Do not sum an all-category slice with its components |
| Same | Crash fields count reports, reports with injuries, people injured, people killed, injured pedestrians and injured cyclists. Permit measures count distinct IDs and starts by reported borough. A permit starting twice need not be two events. Meter, facility and block-face observations are inventory records |
| [Population](data/sample/census/README.md) | `land.geojson.gz` stores 2018–22 ACS estimates by land tract. `_moe` fields report 90% margins in matching units. Incomes and rents are source dollars, age is years. Employment, commuting and household indicators have different universes |
| Same | `weights.parquet` stores 5,075 nonempty overlaps. `metres2` is projected intersection area. `weight` divides by the larger of tract land area and summed intersections. Weights can sum below one. Medians cannot be aggregated by summing weighted medians |
| [OSM graph](data/sample/osm-nyc/README.md) | `roads.npz` stores node longitude and latitude scaled by 10⁷, outgoing edge offsets and directed links. `distance_cm` is centimetres. `duration_ms` is modeled milliseconds. `forbidden` holds ordered edge pairs, not node pairs. The shape sign controls direction |
| [Mapped places](docs/EXPLORER.md) | Records use element type, OSM ID, category, longitude, latitude and name. Index both type and identifier. A mapped element can duplicate a business. Building summaries count simple ways and approximate footprint m² by H3 cell |
| [Access](docs/SITES.md) | `osm-nyc/sites/access.npz` has 14,493 land integration points. `inbound` and `outbound` have 40 candidate rows, one column per point and travel times in seconds. `valid` fixes common reachable support. `snap_m` and `park_m` use metres. `existing_*` measures nearest eligible service time |
| [Corridors](docs/ROUTING.md) | `corridors.npz` relates selected OSM edge indices to DOT link indices. `maximum_gap` is metres from sampled points to the line and `progress` is a directional length ratio. Extrapolation to other roads is unsupported |
| [Recorded traffic](data/sample/traffic/README.md) | `traffic/replay.npz` has 1,536 June 15–30 quarter-hours × 76 links. Speed is assumed **mph** here, unlike the km/h field in the optional SQL schema. Travel, forecasts and interval radii are seconds. `samples` counts valid reports. NaN denotes unavailable data. Recorder volumes are separate sampled vehicle counts |

The OSM-derived database carries its own [Open Database License and attribution](data/sample/osm-nyc/README.md). The layer comparison controls do not align all observation dates. Check each source vintage before interpreting a difference.

## Imagery, environment and anomaly review

| Location | Grain, units and caveats |
|---|---|
| [Imagery](data/sample/imagery/README.md) | Thirty registered display images. Indexed PNGs quantize source values. WebP colour composites are lossy. Use the analytical rasters and their masks for calculations. NDVI, NDBI, NDWI and EVI are dimensionless. Surface temperature differs from air temperature |
| [Imagery by zone](data/sample/imagery-zones/README.md) | `areas.json` summarizes pixels by their centres. Group 0 accounts for unmatched regional pixels. `common_cells` is the paired support. Reference and model counts derive from different sources |
| [Tracts and parks](docs/ENVIRONMENT.md) | `environment/tracts.npz` stores tract GEOIDs, borough labels, population and projected reference points in km. `terrain.npz` stores metres, percent slope and derived index values. Mapped park fractions use distance in metres. `outside_*` excludes park area from the denominator |
| Same | `heat.npz` indexes means and histograms by tract and year, with quality filters. `residual.npy` holds the September 2023 spatial residual in °C. Missing retrievals do not represent cold surfaces |
| [Air and precipitation](data/sample/environment/README.md) | `daily.npz` is 2023–24 day × station. PM2.5 is µg/m³ and precipitation is mm. `quality.npz` stores supporting hours and precipitation trace flags. `outlook.npz` is a separate four-gauge 2025 study. Probability fields range from 0 to 1 |
| Same | `events.json.gz` groups recorded flood episodes by sensor. Times use GMT. Heights are inches. Check deployment support before interpreting a missing record |
| [Demand anomalies](docs/ANOMALIES.md) | June `ranks.npz` stores upper-tail numerators per quarter and zone. Divide individual scores by 1,537 and the composite by 1,441. `signals.npz` includes seasonal reference statistics, clock keys and neighbor indices. A small tail share measures historical rarity |
| Same | `later/july.npz` uses signed review flags (−1 decline, 0 no flag, 1 increase), empirical tail shares and reference counts. `sensors/` contains separate site-day or link-quarter observations, references, support and quality. An alert does not establish an incident |

## Fleet, replay and generated reports

- [Scenario inputs](geomind/fleet/contracts.py) define fleet and per-zone vehicle counts, maximum empty kilometres, minutes, assumed speed in km/h, cost per km and minute, shortage penalty, budget and closed destinations. A supplied starting inventory must sum to the chosen fleet. Otherwise the historical proxy is an assumption.
- [Dispatch](geomind/fleet/dispatch.py) returns vehicle movements, empty km, modeled relocation cost in USD, zone coverage and estimated shortfall against modeled capacity. Solver milliseconds and the optimization gap describe computation.
- [Simulation](geomind/fleet/simulation.py) holds generated requests fixed across strategies. `served + simulated_shortfall = simulated_requests`. Service rate is null for no requests. Utilization and moving share divide occupied and repositioning minutes respectively by available fleet-minutes. These outcomes describe simulated policies. No realized revenue, profit or unfulfilled historical request is observed.
- [Replay](docs/STREAMING.md) distinguishes source event time, assumed release time and processing time. Offsets support recovery. A socket delivery time is never the source measurement time.
- [Scenario reports](docs/DEMO.md) retain the selected data and forecast versions, input parameters and outputs. Rebuild the HTML using the exported JSON and the same release. For machine clients, use the server's [OpenAPI contract](http://127.0.0.1:8000/openapi.json) while the default local service is running.

## Verify the dictionary

Run the following from an installed checkout. Both checks work without a live source connection.

```sh
python -m scripts.catalog
python -m scripts.dictionary
pytest -q tests/test_dictionary.py
```

Use `python -m scripts.dictionary --write` only when intentionally updating the offline sample. It reconciles aggregate counts, zone order, version IDs and valid forecast windows before generating the [file reference](docs/FILES.md). See [catalog refresh instructions](database/README.md#inspect-the-installed-schema) for a migrated PostGIS instance.
