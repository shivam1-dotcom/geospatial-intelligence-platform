# Verification and release

The [verification workflow](../.github/workflows/verify.yml) runs on pull requests, changes to main outside documentation and manual dispatch. Its Ubuntu job has read-only repository permissions and no deployment credentials. It starts from the tracked data and the committed dependency locks. No historical downloads or cloud account are needed.

| Gate | Check | Where to look |
|---|---|---|
| Environment | Python 3.13, uv 0.14.0, Node 24, locked Python and npm packages | Install step and `uv pip check` |
| Code | Ruff formatting and lint, mypy, Prettier, Compose model, GPU receipt arithmetic | Check step. The receipt check requires no GPU and cannot reproduce device timings |
| Unit and packaged data | Python suite excluding the `real` marker, line coverage strictly above 80% for the entire backend package | JUnit XML and JSON coverage artifact |
| Browser | Production export and type check, Playwright Chromium, HTTP, WebSocket, SQL, digest and queued result checks | Browser JUnit, local probe JSON, any failed browser screenshots |
| Separate evidence | Locally acquired source files, GPU training and external-service tests | [Test report](../TEST_REPORT.md), [benchmarks](../BENCHMARKS.md) |

The [GitHub Actions security guide](https://docs.github.com/en/actions/reference/security/secure-use) describes pinning actions by full commit SHA. Before updating a pin, compare the maintained release tag with its commit and review changes to the action, permissions and runtime. Tests run on pull requests without a write token. Checkout credentials are not retained for later shell commands.

## Reproduce the build locally

Run the following in a clean Linux checkout with Docker Compose and the same tool versions. On Windows, activate the virtual environment using `.venv\Scripts\Activate.ps1`. Run from the project root except inside the two indicated subshells.

```sh
uv sync --locked --all-extras
. .venv/bin/activate
uv pip check
ruff format --check .
ruff check .
mypy geomind backend
python -m scripts.check_compose
python -m scripts.check_acceleration
mkdir -p runs/ci
python -m pytest -q --tb=short -m "not real" --cov=backend --cov=geomind \
  --junitxml=runs/ci/python.xml --cov-report=json:runs/ci/coverage.json
coverage report --include="backend/*" --precision=2 --fail-under=80.01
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
```

For a minimal laptop run see [the quick start](../README.md#run-the-demo). The complete verification path installs optional geospatial, deep learning and operations packages. Browser setup follows [Playwright's CI guidance](https://playwright.dev/docs/ci-intro). Browser traces can contain application data. The hosted workflow disables them and only includes failure screenshots from the bundled public studies.

## Separate local integrations

Run each group from the same clean checkout. Keep connection credentials out of command history and results. For each job, write `JOB.xml` with `--junitxml` and `JOB.json` with `--cov=backend --cov=geomind --cov-report=json:...` in the same evidence folder. Configure a different `COVERAGE_FILE` for simultaneous jobs. Use a fresh temporary directory per process.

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
measure_group postgis tests/test_analytics_reader.py tests/test_copilot_queries.py::test_equivalent_postgis_and_offline_execution tests/test_release_mart.py tests/test_warehouse.py
measure_group operations tests/test_import_runs.py tests/test_lifecycle_drift.py tests/test_lifecycle_tracking.py tests/test_telemetry.py
# GEOMIND_TEST_REDIS, GEOMIND_TEST_BUCKET, GEOMIND_TEST_S3 and test credentials
measure_group jobs tests/test_jobs_api.py tests/test_job_queue.py
GEOMIND_TEST_KAFKA=1 measure_group kafka tests/test_stream_sources.py::test_real_broker_recovery

python -m scripts.test_evidence runs/verification \
  --jobs cpu postgis operations jobs kafka --revision "$(git rev-parse HEAD)" \
  --require-all --output runs/verification/summary.json
```

The aggregator matches test class and name, including each parameterization. A failure always wins, an unexecuted test stays visible, and a later successful execution can satisfy a skip. It rejects different statement sets and unions actual executed lines. Keep the same code revision for every job. Matching line numbers alone cannot prove identical content.
