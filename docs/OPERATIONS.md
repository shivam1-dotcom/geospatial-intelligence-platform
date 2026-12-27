# Model operations

GeoMind serves a historical model locally. The original forecast laboratory is pinned to published experiments. An independent [model release](../models/operations/README.md) exercises training, approval, rollback and read-only serving using the same zone grid. No cloud account is needed.

## Inspect or score offline

Use the base locked environment and the repository root. The CLI reads native weights. It never loads a pickled model. Only use catalogs and model packages from a trusted build. File digests provide integrity checks, not publisher authentication.

```bash
geomind ops predict 14588 --zone 132 --zone 230 --home models/operations
geomind ops batch runs/rehearsal/june.parquet --home models/operations
python -m scripts.check_rollout
```

The last check is specific to the published 120-round rehearsal. All zone keys, issue times, observation cutoffs and target end times must agree. It checks the original [forecast experiment](../reports/forecast-run.json) against all rows in the new Parquet file. The [published results](../reports/rollout-parity.json) came from those commands. The batch command pins the model and generation for the entire file, writes time-aware row groups of at most one day and replaces the requested destination only upon success.

## Rehearse a complete change

Install the additional tracking runtime in the development environment.

```bash
uv sync --locked --extra mlops
geomind ops rehearse --home runs/rehearsal
geomind ops status --home runs/rehearsal
geomind ops export runs/published --home runs/rehearsal
```

The rehearsal command uses its own local SQL database. It logs both training runs, registers each native [LightGBM model in MLflow](https://mlflow.org/docs/latest/api_reference/python_api/mlflow.lightgbm.html), independently checks each download and exercises four transitions. It resumes an interrupted rehearsal from the last committed generation. It refuses to target an external tracking server. Use a fresh home to repeat the fits from scratch. A repeat of an identical manual fit creates another MLflow run that refers back to the previously registered release.

View the local tracking database while in the same checkout with `mlflow ui --backend-store-uri sqlite:///runs/rehearsal/mlflow.sqlite --host 127.0.0.1 --port 5000`. The catalog stores local artifact URIs. Keep the directory in place while using the UI. The portable export omits private storage locations.

## Controlled retraining

For a separate manual deployment, keep one dataset, feature contract and horizon per home. Specify a new precise snapshot and a new home when changing the training dates. The study needs at least three calibration dates. A new issue horizon requires its own namespace. The scripts read one deployment at a time. Use a private deployment volume and an access-controlled CLI account. The actor field is an audit label provided by that operator.

```bash
geomind ops train --home runs/hourly --minutes 60 --rounds 80
geomind ops status --home runs/hourly
# Set FIRST_ID from the 64-character package id printed above.
geomind ops promote "$FIRST_ID" 0 analyst "Approved baseline" --home runs/hourly
geomind ops train --home runs/hourly --minutes 60 --rounds 120
# Set NEXT_ID from the candidate run after inspecting its card and gates.
geomind ops promote "$NEXT_ID" 1 analyst "May review completed" --home runs/hourly
geomind ops rollback "$FIRST_ID" 2 analyst "Recovery exercise" --home runs/hourly
geomind ops reconcile --home runs/hourly
```

Pass the current generation to every activation. Re-read status after a conflict. The manual workflow accepts `GEOMIND_MLFLOW_URI` for an operator-configured tracking and registry server. Keep access tokens outside source control. No remote provider is necessary. [MLflow aliases](https://mlflow.org/docs/latest/ml/model-registry/workflow/) mirror Champion and Challenger. Serving resolves the local journal even during tracker downtime.

1. Training logs the period, seed, code revision, feature contract, parameters, hardware, losses, timings and native artifacts. Recompute the selection and readiness metrics from each proposed release. See the [frozen rules](../benchmarks/lifecycle/PROTOCOL.md).
2. Before each change, retrieve the exact MLflow version, verify the native and package digests and replay validation. Failed gates block both promotion and rollback. A rollback can restore only a previously active model. Normal changes also require non-increasing validation MAE.
3. Append one local transaction if the expected generation still matches. The service pins the resulting generation per request. Alias updates happen after the commit. If that step fails, compare the history with the last alias receipt and run `geomind ops reconcile` on the same home. A retry refreshes aliases without another deployment.
4. Archive the catalog, native packages, tracking database and artifacts together. Quiesce writers before copying SQLite state. Test the restored copy with a fresh read of status, artifact verification and an offline batch. Keep write permissions restricted to trusted operators. This single-host journal assumes local filesystem transaction semantics.

## Monitor delayed outcomes

```bash
geomind ops monitor --home runs/rehearsal
geomind ops export runs/published --home runs/rehearsal
```

This writes raw [Evidently data drift](https://docs.evidentlyai.com/metrics/preset_data_drift) snapshots, links a separate monitoring run to the original training run in MLflow and exports the metrics for the active generation. Changing the deployment makes previous metrics unavailable until monitoring completes again. Do not treat a missing report as a pass. Run the check after outcomes mature. Historical results in this repository cover the complete June test window.

The [published monitor](../models/operations/monitoring.json) reports all complete issue-zone rows for errors, intervals, dates, airport slices and zone maps. It includes a final two-day slice with fewer complete hours. Early May is the predictor reference. Reference coverage using the final interval table is descriptive because the widths were fitted later. Check the separately withheld late-May window for interval readiness. Each weekly comparison uses up to 32,768 uniformly sampled rows on both sides for column drift. The implementation verifies Evidently's normalized Wasserstein distances with SciPy and rejects nonfinite input.

- Review a weekly MAE over 1.20 times the May reference or coverage below 88%. Check individual airports even if both pooled indicators are within limits.
- Review any of the eight dynamic features or predictions at normalized distance 0.10 or higher. These univariate checks can miss joint changes. They exclude fixed geography and deterministic calendar variables.
- Compare mean signed forecast error within predicted-demand bands. Standardize to the May mix on common support. The [protocol](../benchmarks/lifecycle/PROTOCOL.md) specifies minimum support, block resampling and signal thresholds. Conditional error changes are diagnostic proxies for possible concept drift. The evidence cannot distinguish a behavioral change from a measurement defect or an omitted feature.
- Inspect reporting completeness, holiday mix, zone assignment and daily residuals. Hold the release during investigation. To evaluate retraining, freeze a new period with its own validation, readiness and test dates, then repeat the explicit operator workflow. A monitoring alert never authorizes promotion. There is no claim of automatic drift correction.

## Local serving

The API uses `models/operations` by default. Set `GEOMIND_DEPLOYMENT_DIR` to a compatible exported directory or local deployment journal before starting the service. The primary snapshot must match the model's zone order, dataset, feature version and temporal contract. Read-only users can inspect native versions. No HTTP endpoint accepts model files or edits the catalog.

| Request | Result |
|---|---|
| `GET /api/v1/models/registry` | Version cards, MLflow receipts, changes and alias status |
| `GET /api/v1/models/monitoring` | Metrics for the active generation, or 404 pending evaluation |
| `GET /api/v1/forecast/online?index=14588&zone_ids=132` | One historical issue, model identity, point estimates and per-zone bounds |
| `POST /api/v1/forecast/batch` | Send `{"issues":[14588,14589],"zone_ids":[132,138]}` for a bounded series |

Supply a previously activated 64-character `release` in either request to replay a former version. A request accepts distinct issues and zone keys only. The batch endpoint limits calls to 32 issue times. Both routes read observations strictly before the reported exclusive cutoff. The historical feature panel is loaded locally. This is online scoring of a historical state, without any live taxi feed.

## Request telemetry

The server returns an `X-Request-ID` and logs one JSON record per HTTP API request with the route template, method, duration, status and identifiers. The server disables Uvicorn's raw URL access log. Keep HTTP client debug logging off. Rejected requests that never reached a handler share the `unrouted` metric label. Prometheus can scrape `/metrics` with an operator key when access keys are configured. A separate worker can publish its own metrics with `GEOMIND_WORKER_METRICS_PORT` on loopback by default. Restrict that listener to a private network.

With the services extra installed, set `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` to an operator-controlled HTTP/protobuf trace endpoint including `/v1/traces`. The API uses an application-owned [OpenTelemetry tracer](https://opentelemetry.io/docs/languages/python/instrumentation/) and a [batched exporter](https://opentelemetry.io/docs/languages/python/exporters/). Leaving the variable unset disables export. Configure encrypted transport outside the local stack.

Each server span has four explicit attributes. They identify the method, route template, response code and GeoMind request ID. A valid W3C parent can supply the trace ID. A request ID is always new. User-supplied paths, queries, bodies, credentials, exception messages, baggage and vendor trace state are excluded from these spans. Avoid enabling an additional auto-instrumentation agent that captures these fields. Browser replay messages and individual worker computations have their own counters and are outside this HTTP trace scope.

## Hardware study

Open **Models → Hardware** to inspect the [historical device study](screens/hardware.png). In the table each ratio is the first engine's median time divided by the second's. Amber points to a faster first engine, cyan to a faster second one. The center mark means equal time. The bars use logarithmic distance from that mark. Select a size for exact milliseconds, input costs, memory and numerical agreement. The chart loads only in this view. Check **Include first call** to see initialization separately from the warm medians.

Use **CPU vs CPU** for alternative references. Select **Review excluded XGBoost run** for the comparison that failed the agreement rule. Export checks the original file's byte length and SHA-256. The result is an archived [experiment](../BENCHMARKS.md#accelerator-study) on different models from the deployment, with no benchmarking in the browser.
