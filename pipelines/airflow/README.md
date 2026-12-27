# Orchestrating a forecast release

This on-demand [Airflow TaskFlow](https://airflow.apache.org/docs/apache-airflow/stable/tutorial/taskflow.html) DAG inspects one immutable historical bundle. It defaults to the published New York study. It does not depend on a running API, a GPU or a database of trips. No schedule or external messages are enabled.

```mermaid
flowchart LR
  stage["Select bundle or rebuild in staging"] --> fingerprint["Check files and digests"]
  fingerprint --> calendar["Reconstruct local calendar and count totals"]
  fingerprint --> scores["Replay all forecast errors and intervals"]
  calendar --> receipt["Recheck digests and publish receipt"]
  scores --> receipt
```

## Local execution

Use Linux or WSL from the repository root. Use an isolated Python 3.12 environment. The hashed Linux lock was compiled against [Airflow 3.4.1 constraints](https://raw.githubusercontent.com/apache/airflow/constraints-3.4.1/constraints-3.12.txt). Keep metadata, logs and any local keys outside the checkout or under the ignored runs directory.

```bash
export GEOMIND_ROOT="$PWD"
export AIRFLOW_HOME="$PWD/runs/airflow"
export AIRFLOW__CORE__DAGS_FOLDER="$PWD/pipelines/airflow/dags"
export PYTHONPATH="$AIRFLOW__CORE__DAGS_FOLDER"
export AIRFLOW__CORE__LOAD_EXAMPLES=False AIRFLOW__CORE__PARALLELISM=1
export AIRFLOW__CORE__DAGBAG_IMPORT_TIMEOUT=240
export AIRFLOW__DAG_PROCESSOR__DAG_FILE_PROCESSOR_TIMEOUT=300
export AIRFLOW__USAGE_DATA_COLLECTION__ENABLED=False DO_NOT_TRACK=1
uv venv --python 3.12 "$AIRFLOW_HOME/venv"
source "$AIRFLOW_HOME/venv/bin/activate"
uv pip install --require-hashes -r pipelines/airflow/requirements.txt
airflow db migrate
python pipelines/airflow/dags/nyc.py
```

This runs the real tasks via [DAG.test](https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/debug.html). SQLite is sufficient for this serialized test. A managed installation should use a separate metadata database, private secrets, a shared path visible to the workers and an Airflow service account with tightly scoped writes. Set the environment on workers too. Each task permits two retries with backoff. The replay grid stays on disk and only compact summaries pass through XCom.

To examine a different completed study, set `GEOMIND_RELEASE_DIR` to its directory relative to the checkout. To request a fresh acquisition, preparation and training run, first install GeoMind in its own environment. The following example uses a new path for each build.

```bash
GEOMIND_EXECUTABLE="$PWD/.venv/bin/geomind" GEOMIND_REBUILD=dev \
  GEOMIND_RELEASE_DIR="runs/builds/dev-$(date -u +%Y%m%dT%H%M%SZ)" \
  python pipelines/airflow/dags/nyc.py
```

Rebuilds accept only `dev` or `full`, invoke the CLI without a shell and require a staging path under `runs/builds`. Allow network access and storage for raw files. Preserve staging and logs after a failure. Fix the source or upstream step before retrying. A successful verification atomically records `runs/verified/<release>.json`. This is a consistency check against the input manifest. Authenticate the upstream release separately and require model validation before serving a new package.

## Evidence

The [recorded runs](../../reports/airflow-results.json) checked the six-month bundle and a separate 58-zone January build. All five tasks succeeded in each run. The [full receipt](../../reports/release-audit.json) identifies the validator and file-set digest and gives recomputed MAE and interval coverage for each model and horizon. Counts incorporate the daylight-saving transition. An incomplete final forecast window must be missing and each scored cell must be finite. The January build has only the six core models. The six-month release adds XGBoost and the graph challenger, each on its own valid support.

These measurements cover manual verification on an existing bundle. They do not establish scheduler uptime, a distributed executor benchmark or elapsed time for a retraining run.
