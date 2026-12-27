# Physical data model

The `geo` schema contains **39 relations** and **45 foreign keys** at the parent level. Monthly and default partitions inherit the layout of their parents. The diagrams show declared constraints. Application joins and views do not imply additional keys.

Generated from the [database catalog](catalog.json) by [the schema exporter](../scripts/catalog.py). See the [data dictionary](../DATA_DICTIONARY.md) for data actually shipped, source timing and caveats. The [migration files](migrations) define indexes, defaults and checks.

Solid lines carry the parent key into the child's primary key. Dotted lines mark other references. The circle denotes zero, a bar denotes one and a fork denotes many. A filled dot under **Required** comes from PostgreSQL column metadata. Views often carry no nullability declaration.

- [Geography and calendar](#geography-and-calendar)
- [Trip observations](#trip-observations)
- [Zone time series](#zone-time-series)
- [Trip pairs](#trip-pairs)
- [Compact publication](#compact-publication)
- [Model registry and forecasts](#model-registry-and-forecasts)
- [Other predictions](#other-predictions)
- [Allocation](#allocation)
- [Network and sensors](#network-and-sensors)
- [Places and suitability](#places-and-suitability)
- [Access and ranking](#access-and-ranking)
- [Derived relations](#derived-relations)

## Geography and calendar

```mermaid
erDiagram
  dim_city ||..o{ dim_zone : "city_id"
  dim_city ||--o| city_boundaries : "city_id"
  dim_city |o..o{ census_tracts : "city_id"
  census_tracts ||--o| fact_population : "geoid, vintage"
```

### `dim_city`

**Table** · One supported city and its local clock and metric CRS.

Primary key `city_id`

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `city_id` | `text` | ● |
| `name` | `text` | ● |
| `timezone` | `text` | ● |
| `metric_epsg` | `integer` | ● |

### `dim_date`

**Table** · One civil date. ISO Monday is 1. Holidays are nullable.

Primary key `day`

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `day` | `date` | ● |
| `iso_day` | `smallint` | ● |
| `is_weekend` | `boolean` | ● |
| `holiday` | `text` |  |

### `dim_time`

**Table** · One local quarter-hour label. Reuse is valid across dates.

Primary key `quarter`

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `quarter` | `smallint` | ● |
| `local_time` | `time without time zone` | ● |

### `dim_zone`

**Table** · One polygonal taxi zone with square kilometres and an interior label point.

Primary key `zone_id`

- `city_id` → [`dim_city`](#dim_city) (`city_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `zone_id` | `smallint` | ● |
| `city_id` | `text` | ● |
| `borough` | `text` | ● |
| `name` | `text` | ● |
| `area_km2` | `double precision` | ● |
| `shape` | `geometry(MultiPolygon,4326)` | ● |
| `anchor` | `geometry(Point,4326)` | ● |

### `city_boundaries`

**Table** · One multi-part city footprint.

Primary key `city_id`

- `city_id` → [`dim_city`](#dim_city) (`city_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `city_id` | `text` | ● |
| `shape` | `geometry(MultiPolygon,4326)` | ● |

### `census_tracts`

**Table** · One tract and geography vintage. Preserve leading GEOID zeroes.

Primary key `geoid, vintage`

- `city_id` → [`dim_city`](#dim_city) (`city_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `geoid` | `text` | ● |
| `vintage` | `smallint` | ● |
| `city_id` | `text` |  |
| `shape` | `geometry(MultiPolygon,4326)` | ● |

### `fact_population`

**Table** · Tract estimates by vintage. Median income is in source-year USD.

Primary key `geoid, vintage`

- `geoid, vintage` → [`census_tracts`](#census_tracts) (`geoid, vintage`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `geoid` | `text` | ● |
| `vintage` | `smallint` | ● |
| `population` | `bigint` |  |
| `households` | `bigint` |  |
| `median_income_usd` | `numeric` |  |

### `h3_cells`

**Table** · One H3 index at the stated resolution.

Primary key `cell`

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `cell` | `text` | ● |
| `resolution` | `smallint` | ● |
| `shape` | `geometry(Polygon,4326)` | ● |

### `building_footprints`

**Table** · One source building geometry.

Primary key `building_id`

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `building_id` | `bigint` | ● |
| `source` | `text` | ● |
| `shape` | `geometry(MultiPolygon,4326)` | ● |

### `satellite_imagery_metadata`

**Table** · One scene footprint. Asset resolution is in metres and cloud cover is a percentage.

Primary key `scene_id`

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `scene_id` | `text` | ● |
| `collection` | `text` | ● |
| `acquired_at` | `timestamp with time zone` | ● |
| `asset_uri` | `text` | ● |
| `shape` | `geometry(MultiPolygon,4326)` | ● |
| `epsg` | `integer` | ● |
| `resolution_m` | `real` |  |
| `cloud_pct` | `real` |  |

## Trip observations

```mermaid
erDiagram
  dataset ||--o{ fact_trips : "dataset_id"
  dim_transport_mode ||..o{ fact_trips : "mode_id"
  dim_zone |o..o{ fact_trips : "destination"
  dim_zone ||..o{ fact_trips : "origin"
```

### `dataset`

**Table** · One full warehouse publication. Its manifest identifies the input versions.

Primary key `dataset_id`

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `dataset_id` | `text` | ● |
| `source` | `text` | ● |
| `manifest` | `jsonb` | ● |
| `loaded_at` | `timestamp with time zone` | ● |

### `dim_transport_mode`

**Table** · One service code. 1 is Yellow, 2 is Green and 3 is high-volume FHV.

Primary key `mode_id`

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `mode_id` | `smallint` | ● |
| `label` | `text` | ● |

### `fact_trips`

**Partitioned table** · One accepted source row, partitioned on UTC pickup. Optional bulk load.

Primary key `dataset_id, source_month, row_id, pickup_at`

- `dataset_id` → [`dataset`](#dataset) (`dataset_id`)
- `mode_id` → [`dim_transport_mode`](#dim_transport_mode) (`mode_id`)
- `destination` → [`dim_zone`](#dim_zone) (`zone_id`)
- `origin` → [`dim_zone`](#dim_zone) (`zone_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `dataset_id` | `text` | ● |
| `source_month` | `date` | ● |
| `row_id` | `bigint` | ● |
| `pickup_at` | `timestamp with time zone` | ● |
| `dropoff_at` | `timestamp with time zone` |  |
| `origin` | `smallint` | ● |
| `destination` | `smallint` |  |
| `distance_km` | `real` |  |
| `fare_usd` | `real` |  |
| `mode_id` | `smallint` | ● |

## Zone time series

```mermaid
erDiagram
  dataset ||--o{ fact_zone_demand : "dataset_id"
  dim_date ||..o{ fact_zone_demand : "local_day"
  dim_time ||..o{ fact_zone_demand : "quarter"
  dim_zone ||--o{ fact_zone_demand : "zone_id"
  fact_zone_demand ||--o| fact_zone_arrivals : "dataset_id, zone_id, ts"
```

### `fact_zone_demand`

**Partitioned table** · One dataset, zone and elapsed quarter. Null pickups mean unavailable.

Primary key `dataset_id, zone_id, ts`

- `dataset_id` → [`dataset`](#dataset) (`dataset_id`)
- `local_day` → [`dim_date`](#dim_date) (`day`)
- `quarter` → [`dim_time`](#dim_time) (`quarter`)
- `zone_id` → [`dim_zone`](#dim_zone) (`zone_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `dataset_id` | `text` | ● |
| `zone_id` | `smallint` | ● |
| `ts` | `timestamp with time zone` | ● |
| `local_day` | `date` | ● |
| `quarter` | `smallint` | ● |
| `pickups` | `integer` |  |
| `observed` | `boolean` | ● |

### `fact_zone_arrivals`

**Table** · One matching demand cell with known-zone trip completions.

Primary key `dataset_id, zone_id, ts`

- `dataset_id, zone_id, ts` → [`fact_zone_demand`](#fact_zone_demand) (`dataset_id, zone_id, ts`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `dataset_id` | `text` | ● |
| `zone_id` | `smallint` | ● |
| `ts` | `timestamp with time zone` | ● |
| `arrivals` | `integer` |  |

## Trip pairs

```mermaid
erDiagram
  dataset ||--o{ origin_destination_matrix : "dataset_id"
  dim_zone ||--o{ origin_destination_matrix : "destination"
  dim_zone ||--o{ origin_destination_matrix : "origin"
```

### `origin_destination_matrix`

**Table** · All valid destinations over the profile, with mean kilometres and minutes.

Primary key `dataset_id, origin, destination`

- `dataset_id` → [`dataset`](#dataset) (`dataset_id`)
- `destination` → [`dim_zone`](#dim_zone) (`zone_id`)
- `origin` → [`dim_zone`](#dim_zone) (`zone_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `dataset_id` | `text` | ● |
| `origin` | `smallint` | ● |
| `destination` | `smallint` | ● |
| `trips` | `bigint` | ● |
| `mean_km` | `real` |  |
| `mean_minutes` | `real` |  |

## Compact publication

```mermaid
erDiagram
  dim_date ||--o{ snapshot_days : "local_day"
  dim_zone ||--o{ snapshot_days : "zone_id"
  snapshot ||--o{ snapshot_days : "dataset_id"
```

### `snapshot`

**Table** · One compact release with its manifest SHA-256.

Primary key `dataset_id`

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `dataset_id` | `text` | ● |
| `digest` | `text` | ● |
| `loaded_at` | `timestamp with time zone` | ● |

### `snapshot_days`

**Table** · One local day by dataset and zone. Coverage is in elapsed quarters.

Primary key `dataset_id, zone_id, local_day`

- `local_day` → [`dim_date`](#dim_date) (`day`)
- `zone_id` → [`dim_zone`](#dim_zone) (`zone_id`)
- `dataset_id` → [`snapshot`](#snapshot) (`dataset_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `dataset_id` | `text` | ● |
| `zone_id` | `smallint` | ● |
| `local_day` | `date` | ● |
| `recorded` | `bigint` |  |
| `covered_bins` | `bigint` | ● |
| `expected_bins` | `bigint` | ● |

## Model registry and forecasts

```mermaid
erDiagram
  dataset ||--o{ fact_demand_forecast : "dataset_id"
  dim_model_version ||--o{ fact_demand_forecast : "model_id"
  dim_zone ||--o{ fact_demand_forecast : "zone_id"
```

### `dim_model_version`

**Table** · One versioned model, training cutoff and artifact digest.

Primary key `model_id`

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `model_id` | `text` | ● |
| `algorithm` | `text` | ● |
| `trained_until` | `timestamp with time zone` | ● |
| `feature_version` | `text` | ● |
| `artifact_sha256` | `text` | ● |
| `attributes` | `jsonb` | ● |

### `fact_demand_forecast`

**Table** · Pickup count and interval for one issue, zone, model and horizon in minutes.

Primary key `model_id, dataset_id, zone_id, issue_at, horizon_min`

- `dataset_id` → [`dataset`](#dataset) (`dataset_id`)
- `model_id` → [`dim_model_version`](#dim_model_version) (`model_id`)
- `zone_id` → [`dim_zone`](#dim_zone) (`zone_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `model_id` | `text` | ● |
| `dataset_id` | `text` | ● |
| `zone_id` | `smallint` | ● |
| `issue_at` | `timestamp with time zone` | ● |
| `horizon_min` | `smallint` | ● |
| `point` | `real` | ● |
| `low` | `real` | ● |
| `high` | `real` | ● |

## Other predictions

```mermaid
erDiagram
  dataset ||--o{ fact_model_predictions : "dataset_id"
  dim_model_version ||--o{ fact_model_predictions : "model_id"
```

### `fact_model_predictions`

**Table** · A task-specific prediction with optional later truth.

Primary key `model_id, dataset_id, item_key, predicted_at`

- `dataset_id` → [`dataset`](#dataset) (`dataset_id`)
- `model_id` → [`dim_model_version`](#dim_model_version) (`model_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `model_id` | `text` | ● |
| `dataset_id` | `text` | ● |
| `item_key` | `text` | ● |
| `predicted_at` | `timestamp with time zone` | ● |
| `prediction` | `jsonb` | ● |
| `truth` | `jsonb` |  |

## Allocation

```mermaid
erDiagram
  dataset |o..o{ fact_simulation_results : "dataset_id"
  dim_model_version |o..o{ fact_simulation_results : "model_id"
  dim_zone ||--o{ fact_vehicle_allocation : "destination"
  dim_zone ||--o{ fact_vehicle_allocation : "origin"
  fact_simulation_results ||--o{ fact_vehicle_allocation : "scenario_id"
```

### `fact_simulation_results`

**Table** · One simulated scenario with assumptions and outputs in JSON.

Primary key `scenario_id`

- `dataset_id` → [`dataset`](#dataset) (`dataset_id`)
- `model_id` → [`dim_model_version`](#dim_model_version) (`model_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `scenario_id` | `uuid` | ● |
| `dataset_id` | `text` |  |
| `model_id` | `text` |  |
| `issue_at` | `timestamp with time zone` | ● |
| `assumptions` | `jsonb` | ● |
| `results` | `jsonb` | ● |

### `fact_vehicle_allocation`

**Table** · One non-empty simulated move by strategy and ordered zone pair.

Primary key `scenario_id, strategy, origin, destination`

- `destination` → [`dim_zone`](#dim_zone) (`zone_id`)
- `origin` → [`dim_zone`](#dim_zone) (`zone_id`)
- `scenario_id` → [`fact_simulation_results`](#fact_simulation_results) (`scenario_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `scenario_id` | `uuid` | ● |
| `strategy` | `text` | ● |
| `origin` | `smallint` | ● |
| `destination` | `smallint` | ● |
| `vehicles` | `integer` | ● |
| `km` | `real` | ● |

## Network and sensors

```mermaid
erDiagram
  dim_city ||..o{ road_network : "city_id"
  road_network ||--o{ road_network_nodes : "network_id"
  road_network |o..o{ dim_road_segment : "network_id"
  road_network_nodes |o..o{ dim_road_segment : "network_id, end_node"
  road_network_nodes |o..o{ dim_road_segment : "network_id, start_node"
  dim_road_segment ||--o{ fact_traffic : "segment_id"
  dim_location ||--o{ fact_weather : "location_id"
  dim_weather_condition |o..o{ fact_weather : "condition_code"
```

### `road_network`

**Table** · One network vintage and source.

Primary key `network_id`

- `city_id` → [`dim_city`](#dim_city) (`city_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `network_id` | `text` | ● |
| `city_id` | `text` | ● |
| `source` | `text` | ● |
| `extracted_at` | `timestamp with time zone` | ● |

### `road_network_nodes`

**Table** · An intersection within a particular network.

Primary key `network_id, node_id`

- `network_id` → [`road_network`](#road_network) (`network_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `network_id` | `text` | ● |
| `node_id` | `bigint` | ● |
| `point` | `geometry(Point,4326)` | ● |

### `dim_road_segment`

**Table** · One directed edge. Metres measure the path along the edge.

Primary key `segment_id`

- `network_id` → [`road_network`](#road_network) (`network_id`)
- `network_id, end_node` → [`road_network_nodes`](#road_network_nodes) (`network_id, node_id`)
- `network_id, start_node` → [`road_network_nodes`](#road_network_nodes) (`network_id, node_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `segment_id` | `bigint` | ● |
| `network_id` | `text` |  |
| `start_node` | `bigint` | ● |
| `end_node` | `bigint` | ● |
| `length_m` | `double precision` | ● |
| `shape` | `geometry(LineString,4326)` | ● |

### `fact_traffic`

**Table** · One source record per edge and instant. Speed is km/h and volume is a count.

Primary key `segment_id, ts, source`

- `segment_id` → [`dim_road_segment`](#dim_road_segment) (`segment_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `segment_id` | `bigint` | ● |
| `ts` | `timestamp with time zone` | ● |
| `source` | `text` | ● |
| `speed_kmh` | `real` |  |
| `volume` | `integer` |  |

### `dim_weather_condition`

**Table** · One weather code and readable label.

Primary key `code`

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `code` | `integer` | ● |
| `label` | `text` | ● |

### `fact_weather`

**Table** · A product at a place and valid instant indexed by when it became available. Units are degrees Celsius, mm of rain, percent humidity, cm of snow and km/h of wind.

Primary key `location_id, valid_at, available_at`

- `location_id` → [`dim_location`](#dim_location) (`location_id`)
- `condition_code` → [`dim_weather_condition`](#dim_weather_condition) (`code`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `location_id` | `bigint` | ● |
| `valid_at` | `timestamp with time zone` | ● |
| `available_at` | `timestamp with time zone` | ● |
| `condition_code` | `integer` |  |
| `temp_c` | `real` |  |
| `rain_mm` | `real` |  |
| `humidity_pct` | `real` |  |
| `snow_cm` | `real` |  |
| `wind_kmh` | `real` |  |
| `product` | `text` |  |

## Places and suitability

```mermaid
erDiagram
  dim_city ||..o{ dim_location : "city_id"
  dim_zone |o..o{ dim_location : "zone_id"
  dim_location ||--o{ fact_points_of_interest : "location_id"
  dim_poi_category ||--o{ fact_points_of_interest : "category_id"
```

### `dim_location`

**Table** · An observed point in a city, optionally assigned to a taxi zone.

Primary key `location_id`

- `city_id` → [`dim_city`](#dim_city) (`city_id`)
- `zone_id` → [`dim_zone`](#dim_zone) (`zone_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `location_id` | `bigint` | ● |
| `name` | `text` | ● |
| `city_id` | `text` | ● |
| `zone_id` | `smallint` |  |
| `point` | `geometry(Point,4326)` | ● |

### `dim_poi_category`

**Table** · A distinct category label.

Primary key `category_id`

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `category_id` | `smallint` | ● |
| `label` | `text` | ● |

### `fact_points_of_interest`

**Table** · One dated association of a point and category.

Primary key `location_id, category_id, as_of`

- `location_id` → [`dim_location`](#dim_location) (`location_id`)
- `category_id` → [`dim_poi_category`](#dim_poi_category) (`category_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `location_id` | `bigint` | ● |
| `category_id` | `smallint` | ● |
| `source` | `text` | ● |
| `as_of` | `date` | ● |

## Access and ranking

```mermaid
erDiagram
  dim_location ||--o{ fact_accessibility : "location_id"
  dim_poi_category ||--o{ fact_accessibility : "category_id"
  dim_transport_mode ||--o{ fact_accessibility : "mode_id"
  dim_location ||--o{ fact_location_scores : "location_id"
```

### `fact_accessibility`

**Table** · Travel minutes by point, category, transport mode and vintage.

Primary key `location_id, category_id, mode_id, as_of`

- `location_id` → [`dim_location`](#dim_location) (`location_id`)
- `category_id` → [`dim_poi_category`](#dim_poi_category) (`category_id`)
- `mode_id` → [`dim_transport_mode`](#dim_transport_mode) (`mode_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `location_id` | `bigint` | ● |
| `category_id` | `smallint` | ● |
| `mode_id` | `smallint` | ● |
| `as_of` | `date` | ● |
| `minutes` | `real` |  |

### `fact_location_scores`

**Table** · One scenario score from 0 to 1 and the weights used.

Primary key `location_id, scenario`

- `location_id` → [`dim_location`](#dim_location) (`location_id`)

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `location_id` | `bigint` | ● |
| `scenario` | `text` | ● |
| `score` | `real` |  |
| `weights` | `jsonb` | ● |

## Derived relations

### `daily_zone`

**Materialized view** · Materialized per dataset, zone and local day. A unique index enforces this grain.

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `dataset_id` | `text` |  |
| `zone_id` | `smallint` |  |
| `local_day` | `date` |  |
| `recorded` | `bigint` |  |
| `covered_bins` | `bigint` |  |
| `expected_bins` | `bigint` |  |

### `analytics_days`

**View** · Reader view. Full daily rows take precedence over the same compact dataset ID.

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `dataset_id` | `text` |  |
| `zone_id` | `smallint` |  |
| `local_day` | `date` |  |
| `is_weekend` | `boolean` |  |
| `recorded` | `bigint` |  |
| `covered_bins` | `bigint` |  |
| `expected_bins` | `bigint` |  |

### `analytics_zones`

**View** · Reader view. Location, borough, name, boundary and anchor for NYC zones.

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `zone_id` | `smallint` |  |
| `name` | `text` |  |
| `borough` | `text` |  |
| `anchor` | `geometry(Point,4326)` |  |
| `shape` | `geometry(MultiPolygon,4326)` |  |

### `taxi_zones`

**View** · All NYC columns from the zone dimension.

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `zone_id` | `smallint` |  |
| `city_id` | `text` |  |
| `borough` | `text` |  |
| `name` | `text` |  |
| `area_km2` | `double precision` |  |
| `shape` | `geometry(MultiPolygon,4326)` |  |
| `anchor` | `geometry(Point,4326)` |  |

### `road_network_edges`

**View** · Directed segments exposed as edges.

| Column | PostgreSQL type | Required |
|---|---|:---:|
| `segment_id` | `bigint` |  |
| `network_id` | `text` |  |
| `start_node` | `bigint` |  |
| `end_node` | `bigint` |  |
| `length_m` | `double precision` |  |
| `shape` | `geometry(LineString,4326)` |  |
