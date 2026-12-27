# Offline file reference

These **100 files** are the analytical contents of [data/sample](../data/sample). See the [data dictionary](../DATA_DICTIONARY.md) for units, missing values, time axes, spatial support and join rules. The [model cards](../MODEL_CARD.md) document fitting and evaluation.

Generated with [scripts/dictionary.py](../scripts/dictionary.py). Array shapes follow storage order. Each array group has a common type and shape. Field lists are alphabetical except for Parquet, which uses physical order. JSON objects show top-level keys, record lists show the union of field names, and GeoJSON shows feature properties. Pixel sizes are width by height.

## `anomalies/demand`

| File | Size or type | Fields or contents |
|---|---|---|
| [`manifest.json`](../data/sample/anomalies/demand/manifest.json) | 20 fields | `alpha`, `by_day`, `denominators`, `end_exclusive`, `episodes`, `families`, `files`, `first`, `id`, `id_fit`, `implementation`, `methods`, `n`, `notice`, `reviews`, `schema`, `source`, `start`, `stop`, `study` |
| [`ranks.npz`](../data/sample/anomalies/demand/ranks.npz) | `uint16` · 2880 × 263 | `cusum`, `dense`, `ensemble`, `isolation`, `lof`, `lstm`, `mad`, `spatial`, `svm`, `z` |
| [`signals.npz`](../data/sample/anomalies/demand/signals.npz) | `float32` · 2880 × 263 | `cusum` |
| ↳ | `float32` · 672 × 263 | `mad`, `mean`, `median`, `sd` |
| ↳ | `int16` · 263 × 5 | `neighbor_index` |
| ↳ | `int16` · 2880 | `key` |
| ↳ | `int64` · 672 | `support` |
| ↳ | `int8` · 2880 × 263 | `direction` |

## `anomalies/later`

| File | Size or type | Fields or contents |
|---|---|---|
| [`july.npz`](../data/sample/anomalies/later/july.npz) | `float32` · 2976 × 263 | `conditional`, `rolling`, `tail_conditional`, `tail_ensemble`, `tail_rolling`, `tail_spatial`, `winter` |
| ↳ | `int16` · 2976 × 263 | `observed` |
| ↳ | `int8` · 2976 × 263 | `flag_conditional`, `flag_ensemble`, `flag_rolling`, `flag_spatial` |
| [`manifest.json`](../data/sample/anomalies/later/manifest.json) | 15 fields | `calibration`, `cutoffs`, `dataset`, `files`, `first`, `id`, `implementation`, `july`, `model`, `notice`, `previous`, `schema`, `steps`, `workload`, `zone_ids` |

## `anomalies/sensors`

| File | Size or type | Fields or contents |
|---|---|---|
| [`manifest.json`](../data/sample/anomalies/sensors/manifest.json) | 7 fields | `alpha`, `files`, `id`, `labels`, `layers`, `minimum`, `schema` |
| [`pm25.npz`](../data/sample/anomalies/sensors/pm25.npz) | `float32` · 184 × 13 | `hours` |
| ↳ | `float64` · 184 × 13 | `forecast`, `lower`, `observed`, `reference`, `tail`, `upper` |
| ↳ | `int64` · 13 | `support` |
| ↳ | `int8` · 184 × 13 | `direction`, `quality` |
| [`precip_mm.npz`](../data/sample/anomalies/sensors/precip_mm.npz) | `float32` · 184 × 5 | `trace` |
| ↳ | `float64` · 184 × 5 | `forecast`, `lower`, `observed`, `reference`, `tail`, `upper` |
| ↳ | `int64` · 5 | `support` |
| ↳ | `int8` · 184 × 5 | `direction`, `quality` |
| [`travel.npz`](../data/sample/anomalies/sensors/travel.npz) | `float32` · 1536 × 76 | `forecast`, `observed`, `reference`, `speed`, `z` |
| ↳ | `float64` · 1536 × 76 | `tail` |
| ↳ | `int64` · 76 | `support` |
| ↳ | `int8` · 1536 × 76 | `direction`, `quality` |
| ↳ | `uint16` · 1536 × 76 | `samples` |

## `census`

| File | Size or type | Fields or contents |
|---|---|---|
| [`land.geojson.gz`](../data/sample/census/land.geojson.gz) | 2,324 features | `ALAND`, `age_16_plus`, `age_16_plus_moe`, `borough`, `civilian_labor_force`, `civilian_labor_force_moe`, `density_km2`, `employed`, `employed_moe`, `family_households`, `family_households_moe`, `geoid`, `households`, `households_moe`, `median_age`, `median_age_moe`, `median_gross_rent`, `median_gross_rent_moe`, `median_income`, `median_income_moe`, `population`, `population_moe`, `transit_commuters`, `transit_commuters_moe`, `unemployed`, `unemployed_moe`, `work_at_home`, `work_at_home_moe`, `workers`, `workers_moe` |
| [`manifest.json`](../data/sample/census/manifest.json) | 14 fields | `attribution`, `borough_population`, `detail`, `files`, `id`, `mapped_tracts`, `rights`, `source_id`, `study`, `totals`, `unavailable_estimates`, `url`, `water_only`, `zones` |
| [`weights.parquet`](../data/sample/census/weights.parquet) | 5,075 rows | `geoid` (string), `zone_id` (int32), `metres2` (double), `weight` (double) |
| [`zones.json`](../data/sample/census/zones.json) | 263 entries | `age_16_plus`, `age_16_plus_moe`, `civilian_labor_force`, `civilian_labor_force_moe`, `density_km2`, `employed`, `employed_moe`, `family_households`, `family_households_moe`, `households`, `households_moe`, `land_km2`, `population`, `population_moe`, `transit_commuters`, `transit_commuters_moe`, `unemployed`, `unemployed_moe`, `work_at_home`, `work_at_home_moe`, `workers`, `workers_moe`, `zone_id` |

## `environment`

| File | Size or type | Fields or contents |
|---|---|---|
| [`daily.npz`](../data/sample/environment/daily.npz) | `float64` · 731 × 13 | `pm25_forecast`, `pm25_lower`, `pm25_observed`, `pm25_upper` |
| ↳ | `float64` · 731 × 5 | `precip_mm_forecast`, `precip_mm_lower`, `precip_mm_observed`, `precip_mm_probability`, `precip_mm_upper` |
| [`events.json.gz`](../data/sample/environment/events.json.gz) | 257 site keys | Flood observation histories |
| [`heat.npz`](../data/sample/environment/heat.npz) | `U11` · 2324 | `geoid` |
| ↳ | `float32` · 2324 | `built_2018`, `built_2023`, `ndbi_2018`, `ndbi_2023`, `ndvi_2018`, `ndvi_2023`, `thermal_2018_3`, `thermal_2018_4`, `thermal_2018_5`, `thermal_2023_3`, `thermal_2023_4`, `thermal_2023_5`, `thermal_2024_3`, `thermal_2024_4`, `thermal_2024_5`, `vegetation_2018`, `vegetation_2023` |
| ↳ | `float64` · 81 | `temperature_cutoffs` |
| ↳ | `int32` · 2324 | `optical_2018`, `optical_2023` |
| ↳ | `int32` · 2324 × 82 | `hist_2018_3`, `hist_2018_4`, `hist_2018_5`, `hist_2023_3`, `hist_2023_4`, `hist_2023_5`, `hist_2024_3`, `hist_2024_4`, `hist_2024_5` |
| ↳ | `int64` · 2324 | `land_20`, `land_30` |
| [`manifest.json`](../data/sample/environment/manifest.json) | 15 fields | `census`, `credits`, `daily`, `files`, `first`, `heat`, `id`, `last`, `outlook`, `parks`, `regression`, `schema`, `spatial`, `terrain`, `tracts` |
| [`outlook.npz`](../data/sample/environment/outlook.npz) | `float64` · 365 × 4 | `estimate`, `gfs`, `ifs`, `lower`, `mean`, `observed`, `probability`, `upper` |
| [`quality.npz`](../data/sample/environment/quality.npz) | `float32` · 731 × 13 | `hours` |
| ↳ | `float32` · 731 × 5 | `trace` |
| [`residual.npy`](../data/sample/environment/residual.npy) | `float32` · 2324 | `residual` |
| [`sensors.json`](../data/sample/environment/sensors.json) | 257 entries | `borough`, `count`, `elevation`, `full`, `id`, `installed`, `lowest_gap_inches`, `name`, `offset`, `peak`, `point`, `removed`, `score`, `tidal` |
| [`terrain.npz`](../data/sample/environment/terrain.npz) | `U11` · 2324 | `geoid` |
| ↳ | `float32` · 2324 | `elevation_m`, `local_depression_m`, `seam_change`, `slope_percent`, `terrain_index` |
| ↳ | `int32` · 2324 × 22 | `hist` |
| ↳ | `int64` · 21 | `cuts` |
| ↳ | `int64` · 2324 | `total` |
| [`tracts.npz`](../data/sample/environment/tracts.npz) | `U11` · 2324 | `geoid` |
| ↳ | `U18` · 2324 | `borough` |
| ↳ | `float64` · 2324 | `population` |
| ↳ | `float64` · 2324 × 2 | `km` |

## `imagery`

| File | Size or type | Fields or contents |
|---|---|---|
| [`change.png`](../data/sample/imagery/change.png) | 1536 × 1536 pixels | P |
| [`classification-2018.png`](../data/sample/imagery/classification-2018.png) | 1536 × 1536 pixels | P |
| [`classification-2023.png`](../data/sample/imagery/classification-2023.png) | 1536 × 1536 pixels | P |
| [`delta.png`](../data/sample/imagery/delta.png) | 1536 × 1536 pixels | P |
| [`evi-2018.png`](../data/sample/imagery/evi-2018.png) | 1536 × 1536 pixels | P |
| [`evi-2023.png`](../data/sample/imagery/evi-2023.png) | 1536 × 1536 pixels | P |
| [`infrared-2018.webp`](../data/sample/imagery/infrared-2018.webp) | 1536 × 1536 pixels | RGBA |
| [`infrared-2023.webp`](../data/sample/imagery/infrared-2023.webp) | 1536 × 1536 pixels | RGBA |
| [`manifest.json`](../data/sample/imagery/manifest.json) | 20 fields | `analysis_crs`, `attribution`, `bounds`, `center`, `disclaimer`, `files`, `fits`, `footprint`, `holdout`, `id`, `images`, `optical`, `projected_bounds`, `projection`, `region`, `selected`, `side`, `study`, `thermal`, `validation` |
| [`natural-2018.webp`](../data/sample/imagery/natural-2018.webp) | 1536 × 1536 pixels | RGBA |
| [`natural-2023.webp`](../data/sample/imagery/natural-2023.webp) | 1536 × 1536 pixels | RGBA |
| [`ndbi-2018.png`](../data/sample/imagery/ndbi-2018.png) | 1536 × 1536 pixels | P |
| [`ndbi-2023.png`](../data/sample/imagery/ndbi-2023.png) | 1536 × 1536 pixels | P |
| [`ndvi-2018.png`](../data/sample/imagery/ndvi-2018.png) | 1536 × 1536 pixels | P |
| [`ndvi-2023.png`](../data/sample/imagery/ndvi-2023.png) | 1536 × 1536 pixels | P |
| [`ndwi-2018.png`](../data/sample/imagery/ndwi-2018.png) | 1536 × 1536 pixels | P |
| [`ndwi-2023.png`](../data/sample/imagery/ndwi-2023.png) | 1536 × 1536 pixels | P |
| [`reference-2018.png`](../data/sample/imagery/reference-2018.png) | 1536 × 1536 pixels | P |
| [`reference-2023.png`](../data/sample/imagery/reference-2023.png) | 1536 × 1536 pixels | P |
| [`review.png`](../data/sample/imagery/review.png) | 1536 × 1536 pixels | P |
| [`source-2018.png`](../data/sample/imagery/source-2018.png) | 1536 × 1536 pixels | P |
| [`source-2023.png`](../data/sample/imagery/source-2023.png) | 1536 × 1536 pixels | P |
| [`split.png`](../data/sample/imagery/split.png) | 1536 × 1536 pixels | P |
| [`strength-2018.png`](../data/sample/imagery/strength-2018.png) | 1536 × 1536 pixels | P |
| [`strength-2023.png`](../data/sample/imagery/strength-2023.png) | 1536 × 1536 pixels | P |
| [`surface-2018.png`](../data/sample/imagery/surface-2018.png) | 1536 × 1536 pixels | P |
| [`surface-2023.png`](../data/sample/imagery/surface-2023.png) | 1536 × 1536 pixels | P |
| [`surface-2024.png`](../data/sample/imagery/surface-2024.png) | 1536 × 1536 pixels | P |
| [`uncertainty-2018.png`](../data/sample/imagery/uncertainty-2018.png) | 1536 × 1536 pixels | P |
| [`uncertainty-2023.png`](../data/sample/imagery/uncertainty-2023.png) | 1536 × 1536 pixels | P |
| [`uncertainty-2024.png`](../data/sample/imagery/uncertainty-2024.png) | 1536 × 1536 pixels | P |

## `imagery-zones`

| File | Size or type | Fields or contents |
|---|---|---|
| [`areas.json`](../data/sample/imagery-zones/areas.json) | 264 entries | `area_km2`, `common_cells`, `grid_cells`, `model`, `ndvi`, `ndvi_cells`, `reference`, `zone_id` |
| [`manifest.json`](../data/sample/imagery-zones/manifest.json) | 14 fields | `atlas`, `attribution`, `cell_area_km2`, `cells`, `classes`, `dataset`, `epsg`, `files`, `geometry`, `id`, `ndvi_cells`, `rule`, `study`, `zone_count` |

## `nyc`

| File | Size or type | Fields or contents |
|---|---|---|
| [`analysis.parquet`](../data/sample/nyc/analysis.parquet) | 263 rows | `zone_id` (int32), `lon` (double), `lat` (double), `geometry` (binary) |
| [`base.geojson.gz`](../data/sample/nyc/base.geojson.gz) | 39 features | `kind` |
| [`cartography.json`](../data/sample/nyc/cartography.json) | 23 entries | `acquired_at`, `attribution`, `bytes`, `license`, `name`, `period`, `provider`, `quality`, `refresh`, `schema`, `schema_version`, `seconds`, `sha256`, `spatial_resolution`, `temporal_resolution`, `url` |
| [`challenger.json`](../data/sample/nyc/challenger.json) | 15 fields | `dataset`, `duration_s`, `file`, `graph`, `horizons`, `id`, `learning`, `mix`, `name`, `options`, `parameters`, `revision`, `sha256`, `start`, `stop` |
| [`flows.json`](../data/sample/nyc/flows.json) | 4,042 entries | `destination`, `mean_fare_usd`, `mean_km`, `mean_minutes`, `origin`, `trips` |
| [`forecast.json`](../data/sample/nyc/forecast.json) | 9 fields | `available_after_bins`, `created`, `dataset`, `duration_s`, `edges`, `files`, `horizons`, `id`, `revision` |
| [`history.npz`](../data/sample/nyc/history.npz) | `int16` · 17468 × 263 | `arrivals`, `pickups` |
| [`register.json`](../data/sample/nyc/register.json) | 4 fields | `assets`, `dataset`, `id`, `version` |
| [`replay-15.npz`](../data/sample/nyc/replay-15.npz) | `float32` · 2880 × 263 | `average`, `day`, `lightgbm`, `poisson`, `previous`, `week` |
| [`replay-30.npz`](../data/sample/nyc/replay-30.npz) | `float32` · 2880 × 263 | `average`, `day`, `lightgbm`, `poisson`, `previous`, `week` |
| [`replay-60.npz`](../data/sample/nyc/replay-60.npz) | `float32` · 2880 × 263 | `average`, `day`, `lightgbm`, `poisson`, `previous`, `week` |
| [`replay-stgcn.npz`](../data/sample/nyc/replay-stgcn.npz) | `float32` · 2877 × 263 | `15`, `30`, `60` |
| [`replay-xgboost.npz`](../data/sample/nyc/replay-xgboost.npz) | `float32` · 2877 × 263 | `60` |
| ↳ | `float32` · 2879 × 263 | `30` |
| ↳ | `float32` · 2880 × 263 | `15` |
| [`snapshot.json`](../data/sample/nyc/snapshot.json) | 22 fields | `bins`, `city`, `created`, `dataset`, `default_index`, `files`, `kind`, `minutes`, `missing_cells`, `period`, `profile`, `profiles`, `source`, `source_url`, `sources`, `spatial`, `start_utc`, `test_start`, `timezone`, `total`, `version`, `zone_ids` |
| [`train_flows.json`](../data/sample/nyc/train_flows.json) | 3,988 entries | `destination`, `mean_fare_usd`, `mean_km`, `mean_minutes`, `origin`, `trips` |
| [`xgboost.json`](../data/sample/nyc/xgboost.json) | 14 fields | `comparisons`, `contributions`, `dataset`, `duration_s`, `file`, `horizons`, `id`, `members`, `name`, `revision`, `revisions`, `sha256`, `start`, `stop` |
| [`zones.geojson.gz`](../data/sample/nyc/zones.geojson.gz) | 263 features | `airport`, `area_km2`, `arrivals`, `borough`, `distance_deciles`, `fare_deciles`, `gi_q`, `gi_z`, `key`, `lat`, `local_i`, `local_q`, `lon`, `mean_duration_min`, `name`, `net_inflow`, `pickups`, `pickups_per_km2`, `quadrant`, `service_zone`, `zone_id` |

## `nyc/civic`

| File | Size or type | Fields or contents |
|---|---|---|
| [`counts.npz`](../data/sample/nyc/civic/counts.npz) | `int32` · 1 × 26 × 1 × 264 | `facilities` |
| ↳ | `int32` · 1 × 4 × 1 × 264 | `meters` |
| ↳ | `int32` · 1 × 5 × 1 × 6 | `blockfaces` |
| ↳ | `int32` · 7 × 1 × 6 × 264 | `crashes` |
| ↳ | `int32` · 7 × 28 × 2 × 6 | `permits` |
| [`manifest.json`](../data/sample/nyc/civic/manifest.json) | 11 fields | `boroughs`, `dataset`, `files`, `geometry`, `id`, `layers`, `months`, `release`, `source_receipt`, `sources`, `version` |

## `nyc/patterns`

| File | Size or type | Fields or contents |
|---|---|---|
| [`counts.npz`](../data/sample/nyc/patterns/counts.npz) | `int32` · 48 × 263 × 266 | `flows` |
| ↳ | `int32` · 48 × 263 × 9 | `distances` |
| [`manifest.json`](../data/sample/nyc/patterns/manifest.json) | 17 fields | `blocks`, `dataset`, `distance_bands`, `files`, `gold_matrix`, `history`, `id`, `months`, `paired`, `periods`, `pickups`, `positive_pairs`, `same_zone`, `sources`, `unresolved`, `version`, `zone_ids` |

## `nyc/services`

| File | Size or type | Fields or contents |
|---|---|---|
| [`counts.npz`](../data/sample/nyc/services/counts.npz) | `int32` · 3 × 4367 × 263 | `pickups` |
| [`manifest.json`](../data/sample/nyc/services/manifest.json) | 14 fields | `count_sha256`, `dataset`, `files`, `history`, `hours`, `id`, `months`, `partitions`, `release`, `services`, `sources`, `totals`, `version`, `zone_ids` |

## `osm-nyc`

| File | Size or type | Fields or contents |
|---|---|---|
| [`buildings.json`](../data/sample/osm-nyc/buildings.json) | 8,304 H3 keys | Building counts and approximate footprint areas |
| [`corridors.json`](../data/sample/osm-nyc/corridors.json) | 18 fields | `ambiguous_arcs`, `arcs`, `attribution`, `audit`, `credit`, `factor_cap`, `id`, `license`, `max_gap_m`, `metres`, `min_orientation`, `min_progress`, `network`, `notice`, `projected_epsg`, `sha256`, `status`, `traffic` |
| [`corridors.npz`](../data/sample/osm-nyc/corridors.npz) | `float32` · 408 | `maximum_gap`, `progress` |
| ↳ | `int32` · 408 | `edges`, `source` |
| [`labels.json`](../data/sample/osm-nyc/labels.json) | 2 fields | `classes`, `names` |
| [`network.json`](../data/sample/osm-nyc/network.json) | 16 fields | `as_of`, `attribution`, `blocked_nodes_in_extract`, `bounds`, `directed_edges`, `extract_files`, `files`, `forbidden_pairs`, `id`, `license`, `nodes`, `physical_segments`, `source`, `street_names`, `turn_rules`, `version` |
| [`observations.json`](../data/sample/osm-nyc/observations.json) | 8 fields | `as_of`, `attribution`, `bounds`, `building_ways`, `files`, `license`, `places`, `source` |
| [`places.jsonl.gz`](../data/sample/osm-nyc/places.jsonl.gz) | 69,665 elements | [OSM record order](../data/sample/osm-nyc/README.md) |
| [`roads.npz`](../data/sample/osm-nyc/roads.npz) | `int32` · 104035 | `x`, `y` |
| ↳ | `int32` · 104036 | `ptr` |
| ↳ | `int32` · 148438 | `offsets` |
| ↳ | `int32` · 235164 | `distance_cm`, `duration_ms`, `shape`, `street`, `u`, `v` |
| ↳ | `int32` · 4216 × 2 | `forbidden` |
| ↳ | `int32` · 585815 × 2 | `vertices` |
| ↳ | `int64` · 104035 | `osm_id` |
| ↳ | `int64` · 235164 | `way` |
| ↳ | `uint8` · 235164 | `category` |
| [`specialties.json`](../data/sample/osm-nyc/specialties.json) | 8 fields | `as_of`, `attribution`, `counts`, `id`, `license`, `original`, `sha256`, `source` |
| [`specialties.jsonl.gz`](../data/sample/osm-nyc/specialties.jsonl.gz) | 12,646 elements | [OSM record order](../data/sample/osm-nyc/README.md) |

## `osm-nyc/parks`

| File | Size or type | Fields or contents |
|---|---|---|
| [`manifest.json`](../data/sample/osm-nyc/parks/manifest.json) | 14 fields | `as_of`, `attribution`, `bands`, `census`, `files`, `id`, `license`, `notice`, `people`, `results`, `sites`, `source`, `support`, `tracts` |
| [`parks.geojson.gz`](../data/sample/osm-nyc/parks/parks.geojson.gz) | 2,054 features | `id`, `name`, `source` |
| [`proximity.npz`](../data/sample/osm-nyc/parks/proximity.npz) | `U11` · 2324 | `geoid` |
| ↳ | `float32` · 2324 | `outside_1000`, `outside_1500`, `outside_300`, `outside_500`, `outside_800`, `within_0`, `within_1000`, `within_1500`, `within_300`, `within_500`, `within_800` |

## `osm-nyc/sites`

| File | Size or type | Fields or contents |
|---|---|---|
| [`access.npz`](../data/sample/osm-nyc/sites/access.npz) | `bool` · 14493 | `near_road`, `valid` |
| ↳ | `float32` · 14493 | `existing_cafe`, `existing_charging`, `existing_hospital`, `existing_hub`, `existing_pharmacy`, `existing_restaurant`, `existing_retail`, `existing_warehouse`, `park_m`, `snap_m` |
| ↳ | `float32` · 40 × 14493 | `inbound`, `outbound` |
| ↳ | `float64` · 14493 | `area_km2`, `population`, `share`, `x`, `y` |
| ↳ | `int32` · 14493 | `tract` |
| [`candidates.json`](../data/sample/osm-nyc/sites/candidates.json) | 40 entries | `area`, `centre_distance_m`, `commerce`, `housing`, `id`, `land_use`, `local_land_km2`, `local_population`, `name`, `node`, `pickups`, `point`, `residents`, `roads`, `tags`, `tract`, `transit`, `zone`, `zone_name` |
| [`manifest.json`](../data/sample/osm-nyc/sites/manifest.json) | 20 fields | `acs`, `as_of`, `attribution`, `candidates`, `census`, `files`, `id`, `license`, `max_centre_offset_m`, `mobility`, `named_intersections`, `network`, `notice`, `peer_counts`, `per_borough`, `pickups`, `pluto`, `poi`, `radius_m`, `support` |
| [`nearby.json.gz`](../data/sample/osm-nyc/sites/nearby.json.gz) | 40 entries | Ordered array |

## `traffic`

| File | Size or type | Fields or contents |
|---|---|---|
| [`links.json`](../data/sample/traffic/links.json) | 76 entries | `borough`, `geometry`, `id`, `metres`, `name` |
| [`manifest.json`](../data/sample/traffic/manifest.json) | 21 fields | `calibration`, `credit`, `experiment`, `features`, `files`, `frequency_minutes`, `id`, `issued`, `links`, `models`, `notice`, `observed`, `period`, `primary`, `recorder_sites`, `recorders`, `scored`, `source`, `start`, `steps`, `training` |
| [`recorders.json`](../data/sample/traffic/recorders.json) | 103 entries | `borough`, `days`, `direction`, `first`, `from`, `hourly`, `last`, `median`, `n`, `p90`, `point`, `request`, `segment`, `street`, `support`, `to` |
| [`replay.npz`](../data/sample/traffic/replay.npz) | `float32` · 1536 × 76 | `pred_clock`, `pred_forest`, `pred_gcn_lstm`, `pred_linear`, `pred_lstm`, `pred_persistence`, `pred_xgb_neighbors`, `pred_xgb_self`, `seconds`, `speed`, `z` |
| ↳ | `float32` · 192 × 76 | `expected_seconds` |
| ↳ | `float32` · 76 | `radius_clock`, `radius_forest`, `radius_gcn_lstm`, `radius_linear`, `radius_lstm`, `radius_persistence`, `radius_xgb_neighbors`, `radius_xgb_self` |
| ↳ | `float32` · 76 × 76 | `matrix` |
| ↳ | `uint16` · 1536 × 76 | `samples` |
