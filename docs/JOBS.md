# Background jobs

The local demo uses a SQLite queue and starts a worker thread on demand. It resumes outstanding work when the API restarts. Files stay under `runs/jobs`. With keys configured, only operators can submit, list, control or download jobs. Operators share a queue and see each other's results. Use a separate deployment and storage boundary per trust group.

Open the [local API documentation](http://127.0.0.1:8000/docs) and send an example body to `POST /api/v1/jobs`. Read `test_start` from `/api/v1/context` to choose the first issue of your snapshot. An example for the full NYC release follows.

```json
{"kind":"forecast","issues":[14588,14589,14590,14591],"zone_ids":[132,138]}
```

| Task | Body fields in addition to kind | Output |
|---|---|---|
| forecast | `issues` and optional `zone_ids` | Up to 96 distinct held-out issues at the version pinned when submitted, with each zone's bounds |
| report | `analysis` as for `POST /reports/generate` | Hashed analysis and optional policy comparison |
| simulation | `scenario` as for `POST /simulation/run` | One allocation and five matched dispatch policies, including measured solver timings |

The 202 response includes the job ID and status URL in `Location`. Poll the URL, or list recent work with `GET /api/v1/jobs?offset=0&limit=10`. Append `/result` to the status URL to download completed analyses. The quoted ETag is the SHA-256 of the JSON bytes. Add a Bearer header if keys are configured. `GET /api/v1/pipelines` lists the current bundle, job types and storage modes.

- POST to the status URL plus `/cancel` to stop publication while queued or running. A worker may finish the current computation. Publication requires its original revision and an unexpired lease.
- POST to the status URL plus `/retry` after cancellation or failure. Identical submissions reuse the same record. Changing the data bundle, parameters or pinned forecast release produces a new ID.
- Transient errors back off for 2 and 4 seconds. A worker can take over after a lease expires. After three attempts the task fails. Set `GEOMIND_LEASE_SECONDS` above the longest job, including upload time. The default is 180 seconds. Synchronize clocks across machines.
- A missing or corrupt result produces 503. Restore by digest from backup. Retain queue metadata and referenced objects together. Stale workers can leave unreferenced objects. Schedule retention only after reconciling keys with active jobs and backups.

## Independent workers

Install the `services` extra in both environments. Set `GEOMIND_JOB_MODE=external` on the API, use identical code, snapshots and [release catalogs](OPERATIONS.md), then run `python -m backend.worker` in the worker process. `--once` attempts one claim. `--check` verifies a recent poll using a per-worker heartbeat file.

For multiple hosts supply an authenticated `GEOMIND_REDIS_URL` and matching `GEOMIND_JOB_NAMESPACE`. Use a new namespace and drain pending jobs for incompatible code changes. Configure persistence and no eviction. The queue uses optimistic updates with one atomic Lua script per transition.

Set `GEOMIND_S3_BUCKET` and optionally `GEOMIND_S3_ENDPOINT` for an existing private S3-compatible bucket. Provide credentials through the standard AWS provider chain. Limit access to the `jobs/` prefix. Workers need write permission and the API needs read permission. Use transport encryption outside the isolated local network. JSON results are capped at 16 MiB. Without a bucket the processes must share a local artifact directory. A SQLite queue also requires a local, transaction-safe filesystem.

## From the dashboard

Select **Reports → Background jobs**. A report includes the current selection and matching applied fleet plan. For batch forecasts, select how many quarter-hour issues to evaluate starting at the current timeline position. The API pins the active model when the job is submitted. Its horizon can differ from the timeline setting. For a simulation, first apply the parameters on Fleet or Simulator. The policy comparison covers the whole city.

[Job history](screens/jobs.png) polls active rows while the panel is open. You can navigate away and return later. Use refresh for work submitted by other operators. The date in each row is the job creation time in your browser's time zone. The forecast period above is in New York time. The download button shows the file size and exposes the full digest in its tooltip.

The dashboard verifies the decoded byte count and SHA-256 over the entire body against the job receipt before saving a result. This needs a secure browser context such as localhost or HTTPS. nginx can compress JSON during transfer, adding a weak `W/` prefix to its validator. For a strong file ETag request `Accept-Encoding: identity`. The receipt digest always covers the decoded JSON bytes.

## Stateless instances

Set `GEOMIND_JOB_MODE=disabled` when serving from ephemeral containers without durable shared infrastructure. Queue routes are absent from OpenAPI, the service creates no local database or background thread, and `/api/v1/pipelines` reports no queue. Direct forecasts, simulations, reports and exports remain available subject to the caller's role. To enable deferred execution with replicas, use an external worker and shared Redis and object storage.
