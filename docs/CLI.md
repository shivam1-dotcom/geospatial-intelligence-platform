# GeoMind from the terminal

Run commands at the repository root after `uv sync --locked`. Activate the environment with `.venv\Scripts\Activate.ps1` on Windows PowerShell or `source .venv/bin/activate` in Bash. Alternatively use `uv run --no-sync geomind` in place of `geomind` to keep the installed extras intact. Use `geomind --help` or append `--help` to a subcommand for its parameters.

## Five minutes with the release

```sh
geomind doctor
geomind init
geomind forecast --source release --horizon 60 --zone 230 --zone 132
geomind replay --steps 2 --zone 230 --horizon 60
geomind optimize --vehicles 500
geomind simulate --scenario heavy-rain
geomind report --zone 230 --simulate --output runs/brief.json
geomind report --request runs/brief.json --output runs/brief.html
```

The first forecast issue in this example is June 1, 2024 at 18:00 in New York. The latest available bin ended at 17:45. Expected counts and marginal empirical bounds are keyed by TLC ID. Repeat `--zone` to select multiple areas. Without that filter, the full release returns all 263. The fleet scenario in a zone report is still citywide. The heavy rain case is a hypothetical 20% volume increase and 40% travel slowdown. Reproducing a report checks its saved identifier.

**Choose the model source deliberately.** `forecast --source release` loads the published native weights, reconstructs the as-of features and verifies the score against its saved reference before returning it. LightGBM is the default. The published Poisson model also works in the base install. For `--model xgboost` add the `research` extra. The 15-, 30- and 60-minute horizons are forward sums, so the final valid index depends on horizon.

`forecast --source fit` scores a private local LightGBM fit against its matching gold panel. Use `--profile dev` or `--profile full` and optionally `--run-id`. The default `auto` uses a requested local profile or run, then an existing local LightGBM selection when present, otherwise the release. A missing or corrupted requested fit fails. The command never silently replaces it with published weights. Use `geomind ops predict` for the separate [deployment catalog](OPERATIONS.md).

**Replay time.** A single line is one [issue-time frame](STREAMING.md), including the latest available observations and any eligible forecasts. There is no future truth field. `--zone` filters taxi values and reviews. It leaves supplemental road, weather and simulated position data unchanged. All timestamps have explicit offsets. Use elapsed instants for arithmetic.

```sh
geomind replay --speed 60 --steps 4 --zone 132
geomind replay --index 14588 --steps 96 --horizon 15 > runs/june-01.jsonl
```

The first example plays one quarter every 15 seconds at 60× speed, after initial startup. Omit speed to stream immediately. Output ends after the requested number of issues. For durable publication and consumption use [the event log commands](STREAMING.md).

## Build a new study

The packaged files remain separate. `dev` is a January study with 58 zones. `full` covers January–June. Downloads require access to the official sources and enough space for both raw and prepared files. Read [the source notes](../DATA_SOURCES.md) first.

```sh
geomind build-study --profile dev --output data/replay-dev
geomind forecast --profile dev --horizon 60
geomind evaluate --profile dev
geomind dashboard --bundle data/replay-dev
```

For explicit control over stages, run the following with the chosen profile. The final two commands produce a new place to browse. Stop any running server before changing its inputs.

```sh
geomind data download --source nyc-tlc --year 2024 --profile full
geomind data list
geomind data validate --profile full
geomind data process --profile full
geomind spatial explore --profile full
geomind features generate --profile full --horizon 60
geomind train --profile full
geomind evaluate --profile full
geomind forecast --profile full --index 14660 --horizon 60
geomind publish --profile full --output data/replay-full --basemap
geomind export-run --profile full --output data/replay-full
```

Run `geomind demo` to build the dashboard with npm and start the packaged release, or `geomind serve` for the API and any existing static export. The interactive [API reference](API.md) needs no frontend build. Run `geomind test` in a separate terminal for the Python suite. Service and original-data checks depend on the documented environment.

## Other decisions

| Task | Example |
|---|---|
| [Route alternatives](ROUTING.md) | `geomind route directions examples/route.json` |
| [Multi-stop tour](ROUTING.md) | `geomind route tour examples/tour.json` |
| [Location screening](SITES.md) | `geomind sites screen examples/restaurant.json` |
| Facility allocation | `geomind sites allocate examples/hospital.json` |
| Existing and expanded coverage | `geomind sites expand examples/extra-hospitals.json` |
| [Database release checks](../database/README.md) | `geomind db audit --check-reader` |
| [Source integrity](../DATA_SOURCES.md) | `geomind data register --verify-only` on a machine with matching source inputs |
| Local HTTP [benchmark](../BENCHMARKS.md) | `geomind benchmark --samples 20 --output runs/my-http.json` with the default server running |
