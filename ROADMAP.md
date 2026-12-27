# Release plan

## First usable release

| Phase | Exit evidence |
|---|---|
| 1 · Foundation | Hardware and source review, architecture, typed settings, CLI and repeatable tests |
| 2 · Ingestion | Real Yellow Taxi Parquet, lookup and polygons with verified manifests and rejected rows |
| 3 · Storage | Partitioned silver/gold, spatial query, migration, ER diagram and query examples |
| 4 · Spatial analysis | Measured geometry, neighbourhoods, statistics and uncertainty checks |
| 5 · Exploration | Interactive historical map, actual counts and time control |
| 6 · Baselines | Complete causal panel, seasonal forecasts and split tests |
| 7 · Learning | Trained gradient boosting, comparison and calibrated intervals |
| 8 · Forecasting | Forecast and actual values linked on map with issue, horizon and uncertainty |
| 9 · Dispatch | Configurable fleet, feasible movements and explicit constraints |
| 10 · Replay | Strategy comparison, replay controls, reproducible report, browser and automated tests |

These gates cover the 16 minimum acceptance criteria. A small local demonstration and a separate official-data build must both have documented commands.

## Independent extensions

| Phase | Validation |
|---|---|
| 11 · Graphs | Training-only graph, multi-horizon predictions and ablations |
| 12 · Transport | Road graph routing, travel-time provenance and feasibility |
| 13 · Sites | Transparent ranking, sensitivity and coverage |
| 14 · Imagery | Georeferenced, masked change analysis and held-out metrics where labels exist |
| 15 · Environment | Spatial exposure and anomaly diagnostics with coverage labels |
| 16 · Copilot | Grounded tools, refusal of unsupported questions, read-only enforcement |
| 17 · Streaming | [Two event transports](docs/STREAMING.md), restart, deduplication, lateness and optional local scale-out checks complete. [Release validation](pipelines/airflow/README.md) run on two builds |
| 18 · Operations | [MLflow, validated changes, restoration and drift](docs/OPERATIONS.md) verified on a local historical deployment |
| 19 · Infrastructure | Local containers, optional cloud templates and hardware benchmarks |
| 20 · Release | Clean-run acceptance, technical and executive reports, demonstration, limitations |

Track executed evidence in [PROGRESS.md](PROGRESS.md). A design or template alone does not constitute a verified deployment.
