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

## Release handoff

All twenty phases have an implementation or an explicit boundary on what was verified. Start with the [sixteen acceptance checks](IMPLEMENTATION_STATUS.md#acceptance-evidence) and [thirty deliverables](IMPLEMENTATION_STATUS.md#deliverable-index). The [two reports](docs/reports/README.md) separate model performance, simulated impact and the decision to authorize a field test. Cloud work ends at validated templates and a locally exercised container.

## Next experiments

| Priority | Work | Decision that would follow |
|---|---|---|
| 1 | Preserve actual arrival timestamps in a shadow deployment. Compare the reference, XGBoost, graph and historical policies on untouched months. | Switch a model only under a new selection rule with a later external check. |
| 2 | Collect measured idle supply, refused dispatches, waits and paid travel. Define zone service floors before a controlled trial. | Decide if forecast-based relocation adds enough service to cover its observed costs. |
| 3 | Assess airport residuals by season and fit new local calibration bands on reserved dates. | Retain or reject each interval product using prospective coverage and width. |
| 4 | Acquire archived weather forecast vintages at several grid cells. Keep receipt time distinct from issue and valid time. | Replace the delayed inputs only after a forward comparison. |
| 5 | Verify facility inventory, accessibility and capacity on the ground. Review image changes against independently dated labels. | Advance promising locations or change clusters to a field survey. |
| 6 | Measure repeated cold starts on dedicated hardware and remote networks. Replay a larger independent question set and review tool errors. | Set operating budgets for dashboard load and analytical abstention. |
| 7 | Review privileges, costs, regional quotas, recovery objectives and data permissions in a chosen target environment. | Decide whether to provision a time-limited shared staging instance. |

These are future studies. None of their outcomes enter the current benchmark tables.
