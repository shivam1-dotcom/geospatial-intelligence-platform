# Local application stack

Use a recent Docker Engine with Docker Compose 2.30 or later, BuildKit and Linux containers. The locked PostGIS build targets linux/amd64. On other architectures use emulation or test a compatible PostGIS build first. Run these commands from the repository root.

```sh
cp .env.example .env  # only on first setup, if you have no local configuration
docker compose config --quiet
docker compose up --build
```

On PowerShell the copy command is `Copy-Item .env.example .env`. All port defaults also work without an env file. First build needs Docker Hub, Debian packages, PyPI and npm. Runtime uses the repository's precomputed data and models. No data vendor login, cloud account or payment is required. Go to [GeoMind](http://127.0.0.1:8080), [API documentation](http://127.0.0.1:8080/docs) or [MLflow](http://127.0.0.1:5001). The optional interactive Swagger interface loads its assets from a CDN. The [OpenAPI contract](http://127.0.0.1:8080/openapi.json) works offline.

The first launch runs three short tasks. Expect those containers to exit with code 0.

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
