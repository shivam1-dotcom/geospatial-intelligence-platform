# Contributing to GeoMind AI

A useful change starts with a decision a user can make or a failure someone can reproduce. State the city, date range, input release, expected behaviour and the smallest example that shows the problem. Remove credentials, private locations and raw trip records from examples.

## Set up a local checkout

Use Python 3.13, uv and Node.js 24. Run at the repository root. The core demo does not require the optional service stack.

```sh
uv sync --locked
uv run --no-sync geomind doctor
uv run --no-sync geomind demo --port 8317
```

Use `uv sync --locked --extra research --extra deep` for the graph and tabular studies. If the environment already includes other extras, list them too or use `--inexact`. Run commands with `uv run --no-sync` after syncing. Keep framework-specific environments separate for [Spark](pipelines/spark/README.md), [Airflow](pipelines/airflow/README.md), [dbt](pipelines/dbt/README.md) and [CUDA](pipelines/gpu/README.md).

## Check the change

```sh
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync mypy geomind backend
uv run --no-sync pytest -q -m "not real"
uv run --no-sync python -m scripts.check_docs
```

Stage new Markdown files and their dependencies before checking links. The script uses the Git index for the file inventory. To exercise the browser after a client change, rebuild with `geomind demo --rebuild --port 8317` and run the following in another terminal.

```sh
cd frontend
npm run typecheck
npx --no-install playwright install chromium
npm test -- e2e/mobility.spec.ts
```

See the [release checks](docs/DELIVERY.md) for all optional dependencies, CI commands, local service isolation and coverage reconciliation. Use a scratch database and temporary object storage for destructive recovery tests. Never point fixtures at a shared production service.

## What to include in a pull request

| Change | Evidence to include |
|---|---|
| Data source | Provider and terms, time of access, checksums, schema and CRS, availability lag, exclusions, missingness and a small regression fixture |
| Feature or model | Prediction timestamp, historical availability, training cutoff, a validation-only decision rule, baseline, chronological comparison, uncertainty and a [model card](MODEL_CARD.md) |
| Geographic analysis | Units, CRS, boundary conventions, key alignment, area or distance checks, treatment of uncovered places |
| Dispatch or routing | A feasible case, an infeasible case, conservation and budget checks, network version and replay assumptions |
| API or client | Updated contract, authentication behaviour, keyboard and phone checks, a visible error state and recovery test |
| Benchmark | Revision, hardware, versions, sample sizes, raw measurements, selection rule and failures |

Use small commits whose tests pass together. Regenerate derived catalogs with their checked-in builders. A changed checksum requires a fresh measurement or a clear historical label. Keep test-period findings separate from selection decisions. Link the relevant raw evidence in the [experiment record](EXPERIMENTS.md) and update [limitations](KNOWN_LIMITATIONS.md) if a result changes scope.

Use the [security reporting instructions](SECURITY.md) for sensitive findings. Read the [notices](NOTICE.md) before redistributing artifacts.
