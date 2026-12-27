# GeoMind AI

**Where will New York’s next taxi pickups occur, and would moving available cars help?**

GeoMind is a reproducible geospatial workbench. Explore six months of Yellow Taxi activity, compare forecasts, plan constrained vehicle movements and replay the same requests under five dispatch strategies. The first study covers **263 taxi zones** and **20,254,960 retained pickups** from January through June 2024.

[Run the demo](#run-the-demo) · [Rebuild the data](#rebuild-the-data) · [Model card](MODEL_CARD.md) · [Experiments](EXPERIMENTS.md) · [Implementation status](IMPLEMENTATION_STATUS.md)

![GeoMind map of observed June taxi pickups with a synchronized timeline and zone ranking](docs/screens/overview.png)

## Run the demo

Use a checkout of this repository, [uv](https://docs.astral.sh/uv/), Python 3.13 and Node.js 22 or 24 with npm. Run commands from the repository root.

```shell
uv sync --locked
uv run geomind doctor
uv run geomind demo
```

Open [the local dashboard](http://127.0.0.1:8000) or [the API explorer](http://127.0.0.1:8000/docs). The first launch installs locked frontend dependencies and builds the static application. Initial dependency installation needs internet access. Subsequent use of the bundled study requires no tile service, account, database or GPU. After a frontend change use `uv run geomind demo --rebuild`.

| Step | Try this | Read the output |
|---|---|---|
| 1 | Search for Times Sq, or draw a rectangle on the map | The chart, count and ranking update to the selected geography. |
| 2 | In **Forecast**, choose 60 minutes and switch from Previous week to LightGBM | Inspect the prediction, recorded pickups and marginal 90% bounds in the June holdout. |
| 3 | In **Fleet**, set available vehicles and travel constraints | The solver conserves every car. Amber arrows connect zone anchors. |
| 4 | Open **Simulator** and reduce the fleet by 20% | Compare the unshocked reference to the scenario, then inspect the five policies under common simulated requests. |
| 5 | In **Reports**, download the brief and JSON | A content ID links the selected data, run, scenario and evidence. The header also exports CSV. |
| 6 | In **Copilot**, ask “Compare pickups in Brooklyn and Queens in February”, then “And for March?” | Check the area, time period and query bindings. Save the matching printable brief and JSON. |
| 7 | In **Models → Registry**, select a previous release, then open **Monitoring** and inspect LaGuardia | Recompute a native forecast. Explore weekly errors and the citywide coverage gap. [Operations guide](docs/OPERATIONS.md) |

[Copilot guide](docs/COPILOT.md) · [First evaluation and error analysis](BENCHMARKS.md#geomind-copilot) · [Phone view](docs/screens/copilot-mobile.png)

[Forecast screenshot](docs/screens/forecast.png) · [Simulator screenshot](docs/screens/simulator.png) · [Step-by-step demonstration](docs/DEMO.md)

## What the experiment found

| Future window | Previous week MAE | LightGBM MAE | LightGBM WAPE | Empirical 90% coverage |
|---:|---:|---:|---:|---:|
| 15 min | 1.561 | 1.184 | 25.43% | 90.06% |
| 30 min | 2.606 | 1.970 | 21.16% | 89.97% |
| 60 min | 4.435 | 3.448 | 18.52% | 89.95% |

MAE counts pickups per zone and issue. Fit on January–April, select and calibrate on separate May periods, then score all eligible June windows. The latest usable bin ends 15 minutes before issue time. **Airport coverage fell to 79.35% at 60 minutes.** See the [model card](MODEL_CARD.md) and [machine-readable evaluation](reports/forecast-run.json).

In [360 paired scenarios](reports/fleet-study.json) with 1,500 synthetic vehicles, the point forecast strategy served 76.4 more simulated requests per hour than keeping the starting stock in place. The average repositioning cost was $453.88 under assumed rates. Its 7.0 service advantage over the historical-average strategy was inconclusive. [Read the assumptions and paired intervals](EXPERIMENTS.md).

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

The online forecast command uses a locally fitted booster and a matching gold panel. Without any training downloads, run the following against the bundled out-of-sample predictions.

```shell
uv run geomind optimize --vehicles 500
uv run geomind simulate --scenario heavy-rain
uv run geomind report --zone 230 --simulate --output runs/brief.json
uv run geomind report --request runs/brief.json --output runs/brief.html
uv run python scripts/fleet_study.py
```

## How it fits together

```mermaid
flowchart LR
  A[Official trips and polygons] --> B[Verified source files]
  B --> C[Audited Parquet and GeoParquet]
  C --> D[Zone and time panel]
  D --> E[Baselines and gradient boosting]
  D --> F[(Optional PostGIS)]
  E --> G[Forecast archive]
  D --> H[Recorded observations]
  G --> I[Constrained allocation]
  H --> J[Paired event replay]
  I --> J
  G --> K[FastAPI]
  H --> K
  J --> K
  K --> L[Map, scenarios and reports]
```

- [Data engineering](geomind/lake) uses DuckDB, PyArrow and GeoParquet. The optional [warehouse](database) includes PostGIS migrations and spatial queries.
- [Forecasting](geomind/forecasting) isolates training statistics and maintains strict chronological boundaries. [Fitted models](models/nyc) and [experiments](EXPERIMENTS.md) support review.
- [Dispatch](geomind/fleet) uses OR-Tools min-cost flow or a budget-constrained mixed-integer program, followed by discrete-event scoring.
- [FastAPI](backend) serves a versioned REST API, metrics and the [Next.js client](frontend). The dashboard renders offline geography using Canvas with optional MapLibre WebGL.
- Read the [architecture](ARCHITECTURE.md), [release roadmap](ROADMAP.md), [progress log](PROGRESS.md) and [known limitations](KNOWN_LIMITATIONS.md).

## Verify the work

```shell
uv run ruff check .
uv run mypy geomind backend
uv run pytest -q --cov=backend --cov-report=term-missing
uv run geomind demo --port 8317
```

While that server runs, open another terminal at the repository root.

```shell
uv run geomind benchmark --url http://127.0.0.1:8317
cd frontend
npx playwright install chromium
npm run typecheck
npm test
node scripts/capture.mjs
```

See [test evidence](TEST_REPORT.md) and [timings, hardware and methods](BENCHMARKS.md). Keep the default loopback binding for the local demo. Configure distinct operator and viewer tokens and place the service behind a trusted TLS proxy before network exposure. Credentials and raw data do not belong in Git.

## Data credits

NYC Taxi and Limousine Commission via NYC Open Data, and US Census Bureau TIGER/Line. Source versions, processing details, attribution and caveats are in the [register](DATA_SOURCES.md). No endorsement by the City of New York is implied.
