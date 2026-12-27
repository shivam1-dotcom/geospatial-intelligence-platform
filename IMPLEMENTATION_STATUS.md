# Delivery status

Use [release gates](ROADMAP.md) for scope, [progress](PROGRESS.md) for the implementation trail and [test evidence](TEST_REPORT.md) for executed checks.

| Area | State |
|---|---|
| Architecture, acceptance and preflight | Reviewed |
| Real trip acquisition, zone repair, audit and 15-minute aggregation | Executed on January–June 2024. [Reconciliation](DATA_QUALITY_REPORT.md) |
| Spatial warehouse and queryability | DuckDB Spatial and PostgreSQL 17.12 / PostGIS 3.7 checked on real data. [Warehouse](database/README.md) |
| Map, playback, selection and data export | Chrome desktop and phone viewport. [Screens](docs/screens) |
| Baselines, gradient boosting and intervals | Fitted, selected, calibrated and scored on chronological periods. [Card](MODEL_CARD.md) |
| Fleet planning and comparison | Solvers tested. 360 paired scenarios across 30 dates. [Evidence](reports/fleet-study.json) |
| Reproducible report and tests | JSON to HTML verification, API and CLI checks, five browser tests. [Verification](TEST_REPORT.md) |
| Graph prediction | Published the 263-node graph fit and [model card](models/nyc/stgcn/README.md). [14 citywide fits](reports/neural-full.json) and [12 development fits](reports/neural-dev.json) compared on aligned timestamps |
| Controlled tabular and seasonal studies | [25 full fits](reports/tabular-full.json), spatial transfer, calibration, quantiles and [extended horizons](EXPERIMENTS.md) |
| Street routing and dispatch | Offline directed network, facility search, driving catchments and tours. [Guide](docs/ROUTING.md) and [measurements](reports/street-study.json) |
| Traffic intelligence | Historical speed archive, June test, shock analysis and [sparse road matching](docs/ROUTING.md) |
| Location and infrastructure | ACS land overlay, public PLUTO screening, eight adjustable profiles, exact one-to-three facility optimization and [sensitivity study](reports/site-study.json) |
| Regional imagery | [Optical and thermal workflows](docs/IMAGERY.md), five model fits, four change methods, paired inspection and 30 image layers |
| Urban environment | [Air and precipitation experiments](models/environment/README.md), terrain screen, green-space buffers, thermal contrasts and [spatial regression](docs/ENVIRONMENT.md). Five [interactive studies](docs/screens/environment.png) verified on desktop and mobile |
| Anomaly review | [Nine detectors, four July rules and three sensor archives](docs/ANOMALIES.md) with delayed overview, [map](docs/screens/anomalies.png), queue and evidence export |
| Conversational analytics | [Copilot](docs/COPILOT.md) over 16 typed actions, bounded read-only SQL, optional PostGIS and Qdrant, local Qwen trial, interactive evidence, [frozen and development scores](BENCHMARKS.md#geomind-copilot) |
| Event processing | [Replay](docs/STREAMING.md) over HTTP and WebSockets, SQLite and Kafka recovery, two full-day reconciliations, desktop and phone checks |
| Independent data pipelines | [Spark and Sedona](pipelines/spark/README.md), [incremental dbt](pipelines/dbt/README.md) and [Airflow release audit](pipelines/airflow/README.md) executed locally |
| Model operations | [MLflow rehearsal](models/operations/README.md) and [serving checks](reports/rollout-parity.json) complete. [Zone-level monitoring](docs/screens/monitoring.png) and [native replay](docs/screens/registry.png) tested on the local service |
| Hardware | [Six workloads](BENCHMARKS.md#accelerator-study) measured on CPU and CUDA. One of 24 device comparisons disqualified for prediction divergence |
| Deployment | [Local services](infra/containers/README.md) tested in stages. [Cloud infrastructure](infra/gcp/README.md) validated offline. No paid resources provisioned |

The mobility demo is local and historical. Fleet outcomes are simulations. No live or cloud deployment is implied by these checks.

The independent [traffic experiment](models/traffic/README.md) and [historical archive](data/sample/traffic) are available at `/api/v1/traffic` with context, snapshot, shock and recorder endpoints.
