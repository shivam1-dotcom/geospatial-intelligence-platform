# Verification and release

The [verification workflow](../.github/workflows/verify.yml) runs on pull requests, changes to main outside documentation and manual dispatch. Two Ubuntu jobs run independently with read-only repository permissions and no deployment credentials. A new push to main leaves earlier checks running. Pull request updates can cancel superseded builds. The dashboard job uses the packaged release. The Python job rebuilds the public study and starts isolated services.

| Gate | Check | Where to look |
|---|---|---|
| Environment | Python 3.13, uv 0.14.0, Node 24, locked Python and npm packages | Install step and `uv pip check` |
| Code | Ruff formatting and lint, mypy, Prettier, Compose model, GPU receipt arithmetic | Check step. The receipt check requires no GPU and cannot reproduce device timings |
| Python and integrations | Every collected case, including `real` and `optional`, with backend line coverage strictly above 80% | `geomind-study-<sha>` contains Python JUnit, coverage JSON and the study receipt |
| Study | Restore the [checked inputs](../tests/fixtures/verification/README.md), verify all 15 model artifacts and rebuild the January TLC study | `study.json` records file counts, the archive digest and January reconciliation |
| Portable demonstration | Start without development dependencies, run the recorded sequence, rebuild the browser result and verify the six-file [offline review](DEMO.md#build-the-offline-review) | Base probe JSON and GeoMind-Demo.zip |
| Browser | Production export and type check, Playwright Chromium, HTTP, WebSocket, SQL, digest and queued result checks | `geomind-verification-<sha>` contains the browser JUnit, probe JSON, demo and failure screenshots |
| Separate evidence | Re-hash every original file in the full archive and measure GPU training locally | [Test report](../TEST_REPORT.md), [benchmarks](../BENCHMARKS.md) |

The [GitHub Actions security guide](https://docs.github.com/en/actions/reference/security/secure-use) describes pinning actions by full commit SHA. Before updating a pin, compare the maintained release tag with its commit and review changes to the action, permissions and runtime. Tests run on pull requests without a write token. Checkout credentials are not retained for later shell commands.

### What a green run verifies

The [pytest plugin](../scripts/ci_strict.py) fails the Python job on skipped modules, skipped cases and deselections. Both jobs also [check JUnit](../scripts/ci_report.py) for duplicate, missing, skipped and failed cases. The minimum suite sizes are the previous release's 902 Python cases and 62 browser checks. GitHub retains the reports for five days.

The [service runner](../scripts/ci_services.py) creates a new Compose project with disposable credentials, storage and loopback ports for each run. It seeds the release and the development panel, provisions a restricted reader and verifies Redis and S3 access. The runner tears down its own containers and volumes even if a test fails. Kafka uses one partition for the ordered recovery test.

The hosted register check reconstructs 232 entries from 226 file receipts and six service receipts. It independently re-hashes the 29 public files used by the hosted study. The complete archive is required for `python -m scripts.ci_inputs pack` or `python -m pytest tests/test_catalog.py::test_reproduce_entire_public_register` without `--verification-inputs`. Those paths read all 226 retained files. The satellite check uses the six native bands on the original grid. Running against the complete study also validates the other imagery before computing the same table.

## Reproduce the build locally

### Verify a default installation

Start `uv run --no-sync geomind demo --port 8322` from a base [installation](../README.md#single-local-process). In a second terminal, check the dashboard assets, packaged data, DuckDB query, private cache, native LightGBM explanation, job result and WebSocket playback.

```sh
uv run --no-sync python -m scripts.check_stack --mode base --url http://127.0.0.1:8322 --report runs/base.json
```

The [default environment receipt](../reports/base-smoke.json) comes from a separate Windows installation with the default development group and no extras. The CI workflow uses a second environment without the development group for this check. `--mode local` requires the research extra and scores XGBoost. `--mode compose` adds PostGIS, Redis, S3-compatible storage, the external worker and MLflow. Neither mode silently substitutes LightGBM for XGBoost.

### Full verification

Use a clean Linux checkout with Docker Compose and the pinned tool versions. Leave `.env` and any local studies in their original checkout. The restore step refuses to overwrite an existing data home. It downloads approximately 51 MB of hash-pinned public TLC files. To read them locally, use `python -m scripts.ci_inputs restore --local /path/to/full/data` instead.

```sh
uv sync --locked --all-extras
. .venv/bin/activate
uv pip check
ruff format --check .
ruff check .
mypy geomind backend
python -m scripts.check_compose
python -m scripts.check_docs
uv run --no-project --with-requirements scripts/briefs/requirements.txt python -m scripts.briefs --verify
python -m scripts.check_acceleration
mkdir -p runs/ci
python -m scripts.ci_inputs restore
python -m scripts.ci_services python -m pytest -p scripts.ci_strict \
  --verification-inputs=runs/verification -q --tb=short --durations=20 \
  --junitxml=runs/ci/python.xml --cov=geomind --cov=backend \
  --cov-report=term --cov-report=json:runs/ci/coverage.json
coverage report --include="backend/*" --precision=2 --fail-under=80.01
python -m scripts.ci_report runs/ci/python.xml --minimum 902
(cd frontend && npm ci && npx --no-install prettier --check app components lib e2e \
  && npm run build && npm run typecheck && npx --no-install playwright install --with-deps chromium)
GEOMIND_REQUESTS_MINUTE=2000 python -m geomind.cli serve --port 8317
```

The test server has a higher request limit because the browser contexts share a single loopback address. Ordinary deployments default to 360 requests a minute. Exercise throttling in API tests and the jobs panel regression.

In a second terminal with the same environment active, check the server and run the production browser suite.

```sh
python -m scripts.check_stack --mode local --url http://127.0.0.1:8317 --report runs/ci/local.json
(cd frontend && PLAYWRIGHT_JUNIT_OUTPUT_FILE=../runs/ci/browser.xml \
  npm test -- --reporter=list,junit --trace=off --timeout=120000)
python -m scripts.ci_report runs/ci/browser.xml --minimum 62
```

For a minimal laptop run see [the quick start](../README.md#run-the-demo). The complete verification path installs optional geospatial, deep learning and operations packages. Browser setup follows [Playwright's CI guidance](https://playwright.dev/docs/ci-intro). Browser traces can contain application data. The hosted workflow disables them and only includes failure screenshots from the bundled public studies.

## Separate local integrations

Use a separate checkout containing the full original data for the following matrix. Keep connection credentials out of command history and results. For each job, write `JOB.xml` with `--junitxml` and `JOB.json` with `--cov=backend --cov=geomind --cov-report=json:...` in the same evidence folder. Configure a different `COVERAGE_FILE` for simultaneous jobs. Use a fresh temporary directory per process.

1. The CPU baseline runs all collected tests, including the real-data checks that have locally prepared inputs. Prepare the development graph, satellite inputs and city source receipts before running the full research path.
2. [PostGIS](../database/README.md) needs a disposable database, prepared profiles, migrations and the restricted reader. Include the analytics reader, Copilot SQL parity, release mart and warehouse tests.
3. The operations group needs the `mlops`, `warehouse` and `services` extras. Include MLflow import and tracking, lifecycle drift and telemetry.
4. Start disposable [authenticated job services](OPERATIONS.md) and run the job queue and jobs API tests with the loopback Redis and S3 test settings.
5. Enable [Kafka recovery](STREAMING.md) only against an isolated broker. Run the recovery case in the streaming environment.

```sh
mkdir -p runs/verification
measure_group() {
  name="$1"
  shift
  COVERAGE_FILE="runs/verification/.coverage.$name" python -m pytest -q --tb=short "$@" \
    --cov=backend --cov=geomind --cov-report=json:"runs/verification/$name.json" \
    --junitxml="runs/verification/$name.xml"
}

# Run one line at a time in the corresponding environment.
measure_group cpu
# Disposable GEOMIND_DSN, GEOMIND_ANALYTICS_DSN and GEOMIND_VERIFY_WAREHOUSE=1
measure_group postgis tests/test_analytics_reader.py tests/test_copilot_queries.py::test_equivalent_postgis_and_offline_execution tests/test_release_mart.py tests/test_warehouse.py tests/test_schema_audit.py
measure_group operations tests/test_import_runs.py tests/test_lifecycle_drift.py tests/test_lifecycle_tracking.py tests/test_telemetry.py
# GEOMIND_TEST_REDIS, GEOMIND_TEST_BUCKET, GEOMIND_TEST_S3 and test credentials
measure_group jobs tests/test_jobs_api.py tests/test_job_queue.py
GEOMIND_TEST_KAFKA=1 measure_group kafka tests/test_stream_sources.py::test_real_broker_recovery

python -m scripts.test_evidence runs/verification \
  --jobs cpu postgis operations jobs kafka --revision "$(git rev-parse HEAD)" \
  --require-all --output runs/verification/summary.json
```

The aggregator matches test class and name, including each parameterization. A failure always wins, an unexecuted test stays visible, and a later successful execution can satisfy a skip. It rejects different statement sets and unions actual executed lines. Keep the same code revision for every job. Matching line numbers alone cannot prove identical content.

## Stage a container release

The [release workflow](../.github/workflows/release.yml) is a manual action from `main`. Keep the publish checkbox clear for verification alone. It calls the same verification gate, builds the images, checks the combined dashboard without external networking, then starts the service stack and exercises the gateway. A failed check prevents publication. Neither setting creates Google Cloud infrastructure.

1. In GitHub Actions choose **Stage a release**, select `main` and run the workflow. The staging job needs a Linux Docker host. Repository settings must permit the pinned actions.
2. Inspect the `geomind-staging-<commit>` artifact. The combined probe requires a non-root process, a read-only root filesystem, authentication, a closed queue and an exact source revision. It tests forecast agreement and source reconciliation. The separate training invocation creates a validated candidate and reads back the model, card and execution record in a temporary filesystem.
3. The Compose probe checks the local gateway, restricted database, worker delivery, MLflow imports and replay. Its job can reuse a verified result if the queue contains an identical submission. The staging runner shuts down the stack even when a probe fails.
4. Only a deliberate **Publish** selection pushes the combined image to `ghcr.io/<owner>/<repo>/geomind:<full-commit>`. The job needs package write permission. Retain the resulting registry digest for deployment and rollback. Do not use an unverified floating tag. See [GitHub Container registry authentication and permissions](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry).
5. Use the [GCP deployment guide](../infra/gcp/README.md) for a separate infrastructure review. Publishing alone creates no endpoint. Supply runtime credentials from a secret manager.

### Offline image probe

Build the image from a clean Linux checkout after building `api` and `frontend`. Pulls and package downloads require network access during the build. Neither probe below requires a cloud account.

```sh
rev=$(git rev-parse HEAD)
docker compose build api tracking frontend
docker build --build-arg REVISION="$rev" -t geomind-cloud:local infra/gcp
probe_image() {
  docker run --rm --network=none --read-only --cap-drop=ALL --security-opt no-new-privileges \
    --tmpfs /tmp:rw,nosuid,size=512m,mode=1777 -i geomind-cloud:local python "$@"
}
probe_image - "$rev" < infra/gcp/smoke.py
probe_image -m infra.gcp.candidate --local /tmp/candidate
```

[Local staging](../reports/staging.json) records the API, client and combined image from `bf5af30`. The final authenticated run uses the Compose settings at `7fdbe3b` with the same images. The combined image served predictions and trained a candidate with networking disabled. The Compose run used existing volumes. The [authenticated pass](../reports/compose-auth.json) used a fresh queue namespace, processed an initially queued request in one attempt, then reused the completed result. The [base demo](../reports/base-smoke.json) delivered the same four-frame payload. The workflow remains a local rehearsal. The image was neither published nor deployed to a cloud project.
