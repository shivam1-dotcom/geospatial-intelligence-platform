# Local application stack

Use a recent Docker Engine with Docker Compose 2.30 or later, BuildKit and Linux containers. The locked PostGIS build targets linux/amd64. On other architectures use emulation or test a compatible PostGIS build first. Run these commands from the repository root.

```sh
cp .env.example .env  # only on first setup, if you have no local configuration
docker compose config --quiet
docker compose up --build
```

On PowerShell the copy command is `Copy-Item .env.example .env`. All port defaults also work without an env file. First build needs Docker Hub, Debian packages, PyPI and npm. Runtime uses the repository's precomputed data and models. No data vendor login, cloud account or payment is required. Go to [GeoMind](http://127.0.0.1:8080), [API documentation](http://127.0.0.1:8080/docs) or [MLflow](http://127.0.0.1:5001). The interactive API explorer serves all its assets locally. The [OpenAPI contract](http://127.0.0.1:8080/openapi.json) works offline.

The first launch runs three short tasks. Expect those containers to exit with code 0. The API and tracking builds check installed file hashes against the wheel records. If verification fails, repeat the affected build with a fresh, isolated BuildKit cache. After a build, repeat `docker compose exec api python /app/audit.py` or `docker compose exec tracking python /app/audit.py` to check for damage.

1. **credentials** creates independent random keys only when absent. Stop if an existing key is damaged. Restore the original volume to regain access.
2. **migrate** upgrades a local PostGIS database, loads the bounded [historical release](../../data/sample/nyc) and verifies row count and pickup total through a read-only role. Only this task and PostgreSQL have the database owner key. The full warehouse remains a separate acquisition path.
3. **check-storage** authenticates to Redis and checks the S3-compatible bucket before the worker and API start.

The API and independent worker use the same image, dataset and model generation. nginx serves the static Next.js export and forwards the API, OpenAPI and replay socket to FastAPI. Redis keeps pending work and job receipts in an append-only log. SeaweedFS stores content-addressed results. See [job submission and retrieval](../../docs/JOBS.md) for limits. The worker writes a heartbeat after polling. Each long-running service has a health check.

```sh
docker compose ps --all
docker compose logs --tail 40 migrate check-storage api worker
docker compose stop
docker compose up -d --wait
```

Use `docker compose up --build` after source or data changes. Stop submissions and drain the queue before switching deployments. Retain all named volumes when stopping. Never discard credential volumes separately from the services that use them. The stack is designed for one trusted local user on one machine. Loopback limits host connections, but any local user and trusted process on this Docker network can access the demonstration. The default API gives local users operator access. Do not publish or port-forward its ports to the internet. MLflow is an independent local lab with no login and no authority over the immutable releases in the API image.

## Testing two API roles

Generate two distinct, long random text keys and store each in its own private file outside the repository. Set `GEOMIND_VIEWER_FILE` and `GEOMIND_OPERATOR_FILE` to their absolute paths. The files must be readable by the API container's UID 10001. Use the overlay for every command in that project.

```sh
docker compose -f compose.yaml -f infra/containers/auth.yaml up --build
```

Sign in using an access key in the dashboard. The browser keeps it in session storage. For HTTP use an Authorization header with the Bearer scheme. For replay supply the token in the opening WebSocket message. Only health and static content remain public. MLflow has its own port and is outside this API policy. In a shared environment use TLS, an identity provider, isolated networks, managed credentials, external backups and separate least-privilege bucket identities.

The default stack intentionally provides a small analytical warehouse and a historical model registry. Detailed raw trips, retraining, and optional research jobs and their separate locks are described in the [project guide](../../README.md).

## Check a deployment

From the project root with the locked Python dependencies installed, run `python -m scripts.check_stack --report runs/compose-check.json`. Override `--url` and `--mlflow` for different ports. The verifier accepts only loopback HTTP origins, uses the operator file if configured, and never forwards that key to tracking. It verifies March pickup totals against the archived bins, reproduces a local XGBoost explanation, revalidates a cached frame, submits a real batch job, checks its digest and compares the predictions with the direct API. It also seeks two frames on a WebSocket and queries the tracking server.

For the single-process demo built with the research extra and no PostGIS connection use `python -m scripts.check_stack --mode local --url http://127.0.0.1:8000`. In both cases the server and checkout must use the same NYC release. Rerunning the check reuses the completed job and verifies persistence.

## Inspect the training evidence

The [tracking start hook](https://docs.docker.com/compose/how-tos/lifecycle/) waits for the local MLflow server and mirrors both historical release packages into **NYC historical releases**. Select the two runs in the experiment view and compare `selection_model_mae`, `readiness_model_coverage` and `fit_seconds`. The time shown in the run list is the import time. Original completion time, run ID, revision and version are tags. The hardware and model parameters refer to the original fit. The importer checks the card, native file, metrics and source identity on every start. Run `docker compose exec tracking python -m infra.containers.import_runs` to repeat the verification.

Setting `GEOMIND_IMPORT_HISTORY=false` disables the import. The importer has no authority to register or promote versions. For real training against this server, point `GEOMIND_MLFLOW_URI` at its loopback URL and use the [model operations workflow](../../docs/OPERATIONS.md) with a fresh journal directory. The UI and artifacts are trusted local services. Never load arbitrary models from an untrusted tracking server.

The tracking service and worker each have a one-minute shutdown window. Allow `docker compose stop` to complete before copying volumes. The MLflow parent may remain active after the HTTP server logs a clean exit. Use `docker compose ps -a` to check the final status.

## Back up and rehearse recovery

For the Compose project, pause warehouse loads and migrations. From the checkout use Python 3.12+ with the Docker CLI on PATH. Select a **new** directory on a protected volume. Examples use an ignored local directory. Use the same Compose project and configuration for each step, including `COMPOSE_FILE` if using an overlay.

```sh
python -m scripts.warehouse_backup backup runs/backups/first
python -m scripts.warehouse_backup verify runs/backups/first
```

The [backup tool](../../scripts/warehouse_backup.py) runs [pg_dump](https://www.postgresql.org/docs/17/app-pgdump.html) inside the warehouse and streams the custom archive to the host. It fingerprints the restricted daily and zone views before and after backup, including ordered geometry bytes. Keep the archive and manifest together. An incomplete directory without a manifest cannot be verified. Store a separate authenticated copy of the manifest. A checksum alone cannot prove who supplied a backup.

**Verify only trusted archives.** Restoring a database executes SQL as the restore role. The verifier checks file format, byte length and SHA-256, creates a new database using template0, and runs [pg_restore](https://www.postgresql.org/docs/17/app-pgrestore.html) in one transaction. It never replaces the live database. It assumes the same PostgreSQL roles and compatible PostGIS extension files. It checks both analytical views again as `geomind_reader`. The restored database remains for inspection. A full cluster recovery also needs a secure backup or reprovisioning of roles and credentials. Validate application tests against the restored instance before redirecting traffic and retain the old deployment for rollback.

Plan recovery according to your own recovery-point and recovery-time objectives. This archive covers PostgreSQL only. To preserve the whole local deployment, drain running work, stop all services, and use the Docker host's volume backup facility for a consistent set of `postgres`, `queue`, `objects` and `tracking` volumes. Escrow the corresponding credential volumes separately and keep the release revision and image digests. Use encrypted storage and limit backup access. Restore to an isolated, compatible project with **matched** state and key volumes before first boot. Verify the reader, a previously completed job's digest and MLflow artifacts before accepting new work. A new database alone cannot recover job payloads or tracking data.

For optional service health dashboards and trace inspection see [Monitoring](../monitoring/README.md).

## Optional pipeline profiles

Run `python -m scripts.check_compose` to audit the resolved service list, loopback bindings, workloads, image references and mounts. This command runs without starting services. It requires the Compose plugin. Monitoring, tracing and their health checks are in the [monitoring guide](../monitoring/README.md).

Start the [Kafka image](https://kafka.apache.org/43/getting-started/docker/) alone for a disposable KRaft replay. Only the external listener is published. It uses plaintext on the local loopback interface. The broker is for historical testing. A single controller, short retention and no durable host mount cannot protect a production stream.

```bash
docker compose --profile kafka up -d --wait kafka
geomind stream publish --transport kafka --start 2024-06-18T00:00:00-04:00 --topic example --steps 4 --speed 360
geomind stream consume --transport kafka --topic example --reader kafka-demo --idle 5
geomind stream inspect --reader kafka-demo --kind weather
docker compose --profile kafka stop kafka
```

Use the [streaming extra and commands](../../docs/STREAMING.md). The client defaults to 127.0.0.1:19092. If that port is busy set `GEOMIND_KAFKA_PORT` for Compose and `GEOMIND_KAFKA_BOOTSTRAP` for the client to match. Use distinct consumer and topic names after a broker reset.

Build and run only the desired batch service on Linux. Each service has a specific completion condition and exits. There is no scheduler or listener in these three profiles. Runtime network access is disabled and the only writable host path is the corresponding results directory. Use your ordinary non-root user and create the output directories before launching. Never mount a directory of secrets as data. First builds use the network and can consume several GB, especially CUDA.

```bash
export GEOMIND_BATCH_UID="$(id -u)" GEOMIND_BATCH_GID="$(id -g)"
mkdir -p runs/verified runs/spark runs/acceleration
docker compose --profile airflow build airflow
docker compose --profile airflow run --rm airflow

python -m pipelines.spark.prepare --spatial-only
export GEOMIND_CPU="$(awk -F ': ' '/^model name/{print $2;exit}' /proc/cpuinfo)"
docker compose --profile spark build spark
docker compose --profile spark run --rm spark
```

- [Airflow](../../pipelines/airflow/README.md) runs a manual five-task audit of the published NYC data and models. It uses a private temporary SQLite metadata store and writes a verified release receipt in `runs/verified`. Only this receipt survives removal.
- [Spark](../../pipelines/spark/README.md) runs two local threads and a hash-checked Sedona extension. Check `runs/spark/reconciliation.json`. For all six months of mobility data first prepare the full study and repeat preparation without `--spatial-only`. The job needs read access to the study files in `data`.
- [GPU worker](../../pipelines/gpu/README.md) requires compatible Linux x86-64 NVIDIA hardware, a driver and [Docker GPU access](https://docs.docker.com/compose/how-tos/gpu-support/). Check the probe before a full run. Work files go to `runs/acceleration`. Use separate directories for partial and publishable evidence.

```bash
docker compose --profile gpu build gpu-worker
docker compose --profile gpu run --rm gpu-worker --probe --device cuda
docker compose --profile gpu run --rm gpu-worker --device cuda --quick \
  --work runs/acceleration/quick --report runs/acceleration/quick/result.json
docker compose --profile gpu run --rm gpu-worker
```

All batch jobs return a process exit code. Check their JSON receipts independently. A successful configuration audit does not establish that an image built, the application ran or a device was used.

### Verify the access overlay

When both secret files are configured and the authenticated stack is running, run these two commands from the checkout. The [external check](../../reports/compose-auth.json) verifies both roles plus anonymous denials for HTTP and WebSocket replay. The second test runs inside the container to verify the internal scrape path. The public nginx address returns 404 for that path. The internal server returns 403 for a viewer and accepts its own collector key. The collector key has no user permissions.

```sh
python -m scripts.check_stack --check-roles --report runs/access-check.json
docker compose -f compose.yaml -f infra/containers/auth.yaml exec -T api python - < infra/containers/check_access.py
```

In PowerShell pipe `Get-Content -Raw infra/containers/check_access.py` into the same `docker compose ... exec -T api python -` invocation. Neither test prints secrets. The full tracking test assumes the default `GEOMIND_IMPORT_HISTORY=true`.
