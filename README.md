# GeoMind AI

[![Verify GeoMind](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/workflows/verify.yml/badge.svg)](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/workflows/verify.yml)

**Where will the next hour’s taxi pickups occur, and would moving idle cars help?**

GeoMind turns public New York City data into a map you can question. Pick a time and place, inspect what a model knew at that moment, then compare five ways of positioning vehicles. The same workbench lets you close a street, test a new facility, inspect satellite imagery and export the evidence behind a recommendation.

[Watch the 68-second demo](docs/demo/GeoMind-Walkthrough.mp4?raw=true) · [Run locally](#run-the-demo) · [Presenter’s guide](docs/DEMO.md) · [Nine decision cases](docs/CASES.md) · [Executive brief](docs/reports/GeoMind-Executive.pdf) · [Technical paper](docs/reports/GeoMind-Technical.pdf) · [Verification](TEST_REPORT.md)

![Interactive pickup map at 18:00 on June 1 with a linked timeline, counts and the busiest taxi zones](docs/screens/overview.png)

**Study boundary.** The packaged mobility experiment contains 20,254,960 recorded Yellow Taxi pickups across 263 zones from January through June 2024. Forecasts replay a historical holdout. Idle supply, trip requests in the simulator and costs are modeled. A playback clock never represents live city conditions.

## Run the demo

Clone once. Both paths use the real derived data, model weights and local map assets included here. The first install or image build requires a network connection. Exploring the bundled study then works without cloud credentials, paid APIs, a tile service or a GPU.

```sh
git clone https://github.com/shivam1-dotcom/geospatial-intelligence-platform.git
cd geospatial-intelligence-platform
```

### Single local process

Use [uv](https://docs.astral.sh/uv/), Python 3.13 and Node.js 24 with npm. Run from the repository root.

```sh
uv sync --locked
uv run --no-sync geomind doctor
uv run --no-sync geomind demo
```

Open the [dashboard](http://127.0.0.1:8000) or [interactive API reference](http://127.0.0.1:8000/docs). The demo installs the locked frontend dependencies and builds the static site on first use. After changing frontend code, add `--rebuild`. Use `--port 8317` if 8000 is taken.

The default installation supports the walkthrough, the bundled challenger predictions and native LightGBM explanations. For a new XGBoost explanation run `uv sync --locked --extra research` and restart the server. [Check the default installation](docs/DELIVERY.md#verify-a-default-installation) or [record the guided tour](docs/DEMO.md#run-the-guided-demonstration).

### Docker Compose

Use Linux containers with BuildKit. The [stack guide](infra/containers/README.md) covers supported architectures, health checks, configuration and optional profiles. Copy `.env.example` to `.env` only if you want to change defaults.

```sh
docker compose config --quiet
docker compose up --build
```

Open the [dashboard](http://127.0.0.1:8080), [API reference](http://127.0.0.1:8080/docs) or [MLflow](http://127.0.0.1:5001). Three one-time setup jobs exit successfully as part of startup. Use `docker compose stop` to preserve local state. Keep loopback bindings for local use.

## Try an hour in Times Square

1. Start on **Overview** at June 1, 18:00 New York time. The next hour has 9,016 recorded pickups citywide. Search for **Times Sq** and select zone 230.
2. Open **Forecast**, choose **60m** and compare LightGBM with the prior week. LightGBM predicts 212.16 pickups with a 140.56 to 283.76 interval. The held-out count is 163.
3. Clear the selection. In **Fleet**, set an available fleet and travel limits. In **Simulator**, compare five policies with the same request stream. Increase travel times or constrain the relocation budget.
4. In **Reports**, save the scenario as JSON and a printable brief. Use its content ID to check a rerun. Try the [full exercise](docs/CASES.md) for the heavy-rain scenario and a road closure.

| Inspect the prediction | Test the plan |
|---|---|
| [![Forecast surface and observed counts for Times Square](docs/screens/forecast.png)](docs/screens/forecast.png) | [![Fleet simulation with a common request stream](docs/screens/simulator.png)](docs/screens/simulator.png) |

### Reproduce the recording

After cloning, open [docs/demo/index.html](docs/demo/index.html) directly in your browser. It plays the video and compares all five policies offline. You can also [build a portable ZIP](docs/DEMO.md#build-the-offline-review) with the reports and original export. The full dashboard runs separately.

During this one-hour simulation, the risk-adjusted policy serves 6,360 trips with 1,500 available vehicles. It serves 5,687 after a 20% fleet reduction. Both scenarios use the same generated requests. Open the downloaded [printable brief](docs/demo/GeoMind-Scenario.html) or rebuild it from the [browser export](docs/demo/GeoMind-Scenario.json) after installing the Python environment.

```sh
uv run --no-sync geomind report --request docs/demo/GeoMind-Scenario.json --output runs/reproduced.html
```

Check for report ID `942e1a01141f78e8`. The [caption transcript](docs/demo/tour.json) documents the recording.

### Work from the terminal

```sh
uv run --no-sync geomind forecast --source release --zone 230 --horizon 60
uv run --no-sync geomind replay --steps 2 --zone 230
uv run --no-sync geomind optimize --vehicles 500
uv run --no-sync geomind simulate --scenario heavy-rain
uv run --no-sync geomind report --zone 230 --simulate --output runs/brief.json
uv run --no-sync geomind report --request runs/brief.json --output runs/brief.html
```

The [CLI guide](docs/CLI.md) distinguishes packaged weights from local training. The [API guide](docs/API.md) covers access, responses, jobs, WebSockets and downloadable results. Open `/openapi.json` on the running server for its exact contract.

## Explore the city

| Question | Open | Evidence |
|---|---|---|
| How does the mix of Yellow, Green and high-volume for-hire pickups vary? | [Mobility](docs/MOBILITY.md) | [Three-service comparison](docs/screens/services.png) |
| Which places, neighbourhoods and time ranges stand out? | [Map explorer](docs/EXPLORER.md) | [Clusters](docs/screens/clusters.png) and [H3 cells](docs/screens/hexagons.png) |
| Which road detour or delivery tour is feasible? | [Routes and traffic](docs/ROUTING.md) | [Route map](docs/screens/routes.png) and [sensor results](models/traffic/README.md) |
| Who gains access if facilities are added? | [Sites and expansion](docs/SITES.md) | [Coverage](docs/screens/facility-results.png) and [preference sensitivity](reports/site-study.json) |
| Which changes warrant closer inspection? | [Satellite](docs/IMAGERY.md) and [environment](docs/ENVIRONMENT.md) | [Paired imagery](docs/screens/satellite.png) and [thermal study](docs/screens/environment.png) |
| What do permits, collisions and parking records actually cover? | [Civic data](docs/CIVIC.md) | [Spatial resolution experiment](models/location-scale/README.md) |
| Which time windows or sensor readings merit review? | [Anomalies](docs/ANOMALIES.md) and [replay](docs/STREAMING.md) | [Queue](docs/screens/anomalies.png) and [event replay](docs/screens/replay.png) |
| Can I retrieve a result in plain English? | [Copilot](docs/COPILOT.md) | [Tool evidence](docs/screens/copilot.png) and [frozen evaluation](BENCHMARKS.md#geomind-copilot) |
| How does a model behave after release? | [Models and monitoring](docs/OPERATIONS.md) | [Weekly calibration](docs/screens/monitoring.png) and [hardware study](docs/screens/hardware.png) |

Try **“Compare pickups in Brooklyn and Queens in February”**, then **“And for March?”** in Copilot. The default planner works offline. The optional local language model chooses among validated tools. Inspect the time range, geography, sources and query bindings before relying on an answer.

## What the experiment found

| Future window | Previous week MAE | LightGBM MAE | LightGBM WAPE | Empirical 90% coverage |
|---:|---:|---:|---:|---:|
| 15 min | 1.561 | 1.184 | 25.43% | 90.06% |
| 30 min | 2.606 | 1.970 | 21.16% | 89.97% |
| 60 min | 4.435 | 3.448 | 18.52% | 89.95% |

MAE counts pickups per zone and issue. Fit on January–April, select and calibrate on separate May periods, then score all eligible June windows. The latest usable bin ends 15 minutes before issue time. **Airport coverage fell to 79.35% at 60 minutes.** See the [model card](MODEL_CARD.md) and [machine-readable evaluation](reports/forecast-run.json).

In [360 paired scenarios](reports/fleet-study.json) with 1,500 synthetic vehicles, the point forecast strategy served 76.4 more simulated requests per hour than keeping the starting stock in place. The average repositioning cost was $453.88 under assumed rates. Its 7.0 service advantage over the historical-average strategy was inconclusive. [Read the assumptions and paired intervals](EXPERIMENTS.md).

In the exploratory matched comparison, 60-minute XGBoost MAE was 3.222 versus 3.315 for the connected STGCN averaged over three fits. These later experiments reuse June. They cannot independently justify switching the reference. [Read the eight experiments](docs/reports/GeoMind-Technical.md) or [review the business decision](docs/reports/GeoMind-Executive.md).

The [STGCN graph model](models/nyc/stgcn/README.md) is selectable on the same map. Its seed-42 run scored 3.356 MAE at 60 minutes and underpredicted pickups by 1.005 on average. The original LightGBM reference remains fixed. The graph model has separate weights, calibration and time support.

**Interpretation matters.** Public TLC files record realized trips and arrive after the fact. The replay emulates timely access. Fleet stock, destinations in the simulator, request times within bins, unmet service and costs are modeled. These experiments cannot establish actual unmet demand, live traffic, operational savings or a causal impact.

## Rebuild the data

The [bundled study](data/sample/nyc/README.md) is a derived, hash-checked snapshot. Raw trips stay local. Choose the January development profile first, or use the six-month study for comparable evidence.

```shell
uv run geomind build-study --profile dev --output data/replay-dev
uv run geomind build-study --profile full --basemap --output data/replay-full
uv run geomind demo --bundle data/replay-full
```

The workflow downloads and validates official files, repairs and joins the zone polygons, audits monthly partitions, builds a complete panel, trains the reference comparison, publishes predictions and verifies the output. The basemap flag downloads Census cartography. Allow several GB of working space. See [sources and provenance](DATA_SOURCES.md), [quality reconciliation](DATA_QUALITY_REPORT.md) and [PostGIS setup](database/README.md).

### Use the components separately

```shell
uv run geomind data download --profile full
uv run geomind data validate --profile full
uv run geomind data process --profile full
uv run geomind db spatial-check --profile full --install
uv run geomind spatial explore --profile full
uv run geomind features generate --profile full --horizon 60
uv run geomind train --profile full
uv run geomind evaluate --profile full
uv run geomind forecast --profile full --index 14660 --horizon 60
```

The local forecast command uses a fitted booster and a matching gold panel. For graph training, tabular challengers, weather ablations, cross-borough transfer and extended forecast horizons, follow the [study protocols](EXPERIMENTS.md). To rebuild both decision reports from the archived numbers, use the [publication guide](docs/reports/README.md).

## How it fits together

```mermaid
flowchart TB
  A[TLC trip records] --> C[Validate and aggregate by zone and time]
  B[Taxi zone polygons] --> C
  C --> D[(DuckDB and GeoParquet)]
  C -.-> E[(Optional PostGIS)]
  D --> F[Train and calibrate forecasts]
  D --> G[Recorded pickups]
  F --> H[Allocate vehicles]
  G --> J[Compare policies in replay]
  H --> J
  G --> K[FastAPI]
  F --> K
  J --> K
  K --> L[Maps and scenario reports]
```

- [Data engineering](geomind/lake) uses DuckDB, PyArrow and GeoParquet. The optional [warehouse](database) includes PostGIS migrations and spatial queries.
- [Forecasting](geomind/forecasting) isolates training statistics and maintains strict chronological boundaries. [Fitted models](models/nyc) and [experiments](EXPERIMENTS.md) support review.
- [Dispatch](geomind/fleet) uses OR-Tools min-cost flow or a budget-constrained mixed-integer program, followed by discrete-event scoring.
- [FastAPI](backend) serves a versioned REST API, metrics and the [Next.js client](frontend). The dashboard renders offline geography using Canvas with optional MapLibre WebGL.
- Read the [architecture](ARCHITECTURE.md), [release roadmap](ROADMAP.md), [progress log](PROGRESS.md) and [known limitations](KNOWN_LIMITATIONS.md).

## Verify the work

```sh
uv run --no-sync python -m scripts.decisions --verify
uv run --no-sync python -m scripts.fleet_economics --verify
uv run --no-sync python -m scripts.check_docs
uv run --no-sync ruff check .
uv run --no-sync mypy geomind backend
uv run --no-sync pytest -q --cov=backend --cov-report=term-missing
```

The base installation skips tests requiring external services, raw inputs or optional libraries. The [verification guide](docs/DELIVERY.md) explains the full Python, browser and infrastructure checks. Use an isolated database and disposable service credentials for integration tests.

| Evidence | Observed result |
|---|---|
| [Hosted workflow](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52446831909) · [test comparison](reports/hosted-verification.json) | 917 Python cases and 62 browser checks passed, zero skips, 95.56% backend line coverage |
| [Five local Python environments](reports/test-matrix.json) | 902 unique cases passed, 95.59% backend line coverage |
| [Chromium](TEST_REPORT.md) | 62 desktop and mobile browser flows |
| [Local load test](reports/locust.json) | 2,600 validated requests at 1, 4 and 8 clients |
| [Initial map timing](BENCHMARKS.md#startup-variation-and-deferred-panels) | 2.00 s p95 over 30 fresh contexts. One of those loads exceeded 3 s. |
| [CPU and CUDA](BENCHMARKS.md#accelerator-study) | 23 of 24 device pairs met output tolerances. One small XGBoost fit is excluded. |

## Engineering and deployment

| Area | Start here |
|---|---|
| System design | [Architecture and data flows](ARCHITECTURE.md) · [ER diagrams](database/SCHEMA.md) · [Database setup](database/README.md) |
| Data contracts | [Dictionary](DATA_DICTIONARY.md) · [Packaged files](docs/FILES.md) · [Quality review](DATA_QUALITY_REPORT.md) |
| Reproducible pipelines | [Spark and Sedona](pipelines/spark/README.md) · [dbt](pipelines/dbt/README.md) · [Airflow](pipelines/airflow/README.md) |
| Serving and monitoring | [Workers and artifacts](docs/JOBS.md) · [Model operations](docs/OPERATIONS.md) · [Local stack](infra/containers/README.md) |
| Deployment options | [Kubernetes](infra/kubernetes/README.md) · [Google Cloud](infra/gcp/README.md) · [Release controls](docs/DELIVERY.md) |
| Review and contribute | [Status](IMPLEMENTATION_STATUS.md) · [Roadmap](ROADMAP.md) · [Progress](PROGRESS.md) · [Contributing](CONTRIBUTING.md) |

The reference deployment is local. Google Cloud templates and the combined image were checked without provisioning a cloud project. Review [access controls](SECURITY.md) and [known limitations](KNOWN_LIMITATIONS.md) before any networked deployment.

## Data credits

Mobility and civic records come from NYC TLC and other NYC agencies. Population and cartography use US Census Bureau products. Road and place data include © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Imagery includes Copernicus Sentinel and USGS Landsat products. See the [source register](DATA_SOURCES.md) and [notices](NOTICE.md) for provider terms, publication dates and redistribution limits. No provider endorsement is implied.
