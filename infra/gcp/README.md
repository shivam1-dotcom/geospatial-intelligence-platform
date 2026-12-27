# Optional Google Cloud architecture

All switches start off. No cloud account is needed for the [local setup](../containers/README.md). A real deployment may incur charges for compute, storage, networking, queries, logs, service activation and backups. This configuration has been validated against the provider schema and mock plans only. No project, permissions, budget, capacity or live rollout has been verified.

## Validate offline after installing the provider

Use Terraform 1.12 or newer in the 1.x series. From the project root run these commands. Initialization downloads the signed Google provider pinned in the lock file. Tests use a mock provider and only plan.

```sh
terraform -chdir=infra/gcp init -backend=false -lockfile=readonly
terraform -chdir=infra/gcp fmt -check -recursive
terraform -chdir=infra/gcp validate
terraform -chdir=infra/gcp test
```

## Responsibilities

| Component | Opt-in scope | Boundary |
|---|---|---|
| [Foundation](foundation.tf) | `enabled` | Dedicated project, regional Docker registry, versioned private lake and model buckets, Secret Manager containers and pull subscription. No secret contents or private keys in Terraform |
| [BigQuery GIS](analytics.tf) | Foundation | Daily counts partitioned on local date, shapes clustered by release and zone, a view transforming WGS84 GeoJSON to GEOGRAPHY. No raw trips in this template |
| [Pub/Sub](foundation.tf) | Foundation | One historical topic and ordered pull subscription. No publisher permissions are granted by default. The local event system continues to run on SQLite or Kafka |
| [Cloud SQL](analytics.tf) | `enable_sql` | Zonal PostgreSQL 17 with connector enforcement, no public client allowlist, point-in-time recovery, backup retention and deletion protection |
| [Cloud Run](runtime.tf) | `serve` | Authenticated HTTP endpoint with IAM invoker checks, separate application keys, up to three instances, no background queue, startup and liveness checks. No public IAM grants |
| [Cloud Monitoring](runtime.tf) | Serving | A 5xx alert across revisions. Route it to a tested notification channel before operating the service |
| [GKE](cluster.tf) | `enable_gke` | Regional Autopilot option with private nodes, dedicated node identity and subnet, IAM-authorized DNS control plane and disabled IP access. No public workload ingress or NAT |
| [Vertex AI](outputs.tf) | `training_image` | Renders a one-worker CustomJob specification. No job or endpoint is launched. Training uses a separate service identity and a versioned output bucket |

## Staging a real deployment

1. Have an administrator review regional availability, terms on every data product, quotas and an explicit cost budget. Use a new project with billing controls, isolated state, a least-privilege deployment identity and short-lived credentials. Do not grant access to the project to run the local tests. Review all network ranges. Keep `*.tfvars`, state, saved plans and application secrets off Git.
2. A first reviewed change would set `enabled=true` and a real `project_id`. Request SQL and the optional cluster only when needed. Keep `serve=false`. The configuration references an existing project and enables service APIs. Removing Terraform resources leaves the APIs enabled. The private lake and registry have no public access. Upload only materials you have permission to process and distribute.
3. Build the application at a clean revision. Scan images, check digests and sign release artifacts using your organization's process. Push the selected artifacts to the registry output using unique tags. Grant training jobs only the necessary permissions. Cloud Run and Vertex image pull service agents require access to the images. The node identity has read permission on this repository. Configure the [service identities](https://docs.cloud.google.com/run/docs/configuring/services/service-identity) and any organization policies separately.
4. Add long, distinct viewer and operator key versions using [Secret Manager](https://docs.cloud.google.com/run/docs/configuring/services/secrets). Never enter the values in Terraform. If SQL is enabled, use the [Cloud SQL Auth Proxy or connector](https://docs.cloud.google.com/sql/docs/postgres/connect-run) and a dedicated administrator to enable PostGIS, apply existing migrations, load the verified release and provision the [restricted login](../../database/README.md). Supply its DSN as the reader secret with `host=/cloudsql/PROJECT:REGION:INSTANCE`, `dbname=geomind`, username `geomind_reader` and its password. Recheck role privileges on the managed instance. The API falls back to local DuckDB only when SQL is left disabled.
5. Pin numeric `secret_versions` for each configured key. Set `web_image` to the registry URI ending in its immutable SHA-256 digest. Set `invokers` to named IAM principals and use `serve=true` only after a human reviews the plan. Use [Cloud Run authentication](https://docs.cloud.google.com/run/docs/authenticating/service-to-service) at the edge. Keep `Authorization` available for GeoMind by using a trusted front proxy that terminates user login and injects the platform ID token as `X-Serverless-Authorization`. A plain browser visit cannot authenticate to a private service on its own. Forward the original Host and Origin consistently for replay. Support reconnects after the configured 300 s request timeout. The local API limiter is per process. Use independent ingress protection for a shared deployment.
6. Validate one revision with direct forecasts, solver constraints, query counts and export digests. Pin the previous digest and secret versions for rollback. Retain a secured backup and rehearse recovery before releasing traffic. The managed SQL instance is zonal and GKE needs an explicit network path to any approved external broker and storage. Do not assume high availability, disaster recovery or tenant isolation from a successful Terraform plan.
7. A switch back to `false` after provisioning **can propose deletion**. Inspect the reviewed diff and resolve protected resources individually. Archives and storage retention outlive many compute resources. Monitor project costs until decommissioning is verified.

See [BigQuery geography](https://docs.cloud.google.com/bigquery/docs/geospatial-data), [GKE node identities](https://docs.cloud.google.com/kubernetes-engine/security/configure-node-service-accounts) and [training jobs](https://docs.cloud.google.com/sdk/gcloud/reference/ai/custom-jobs/create).

## Local artifacts for an authorized rollout

Run from a clean checkout. No command in this section submits a job, contacts Google Cloud or publishes an image. The build uses the same two local images as Compose. Resolve base images and dependencies before disconnecting.

```bash
docker compose build api frontend
docker build -f infra/gcp/Dockerfile --build-arg REVISION="$(git rev-parse HEAD)" \
  -t geomind-cloud:local infra/gcp
python -m infra.gcp.candidate --local runs/cloud-candidates
python -m scripts.export_cloud runs/bigquery/release
python -m scripts.export_cloud runs/bigquery/release --verify
```

The [training entry point](candidate.py) fits a 60-minute candidate from the embedded snapshot, validates it against the predeclared May checks and reads back the saved files. Each attempt chooses a fresh directory. Accept only directories with a readable `complete.json` and matching file digests. The [Windows rehearsal](../../reports/candidate-local.json) reproduced the currently registered 120-round model and its card. The training program cannot promote a model. Collect the whole candidate under change control and review performance before a separate registry decision.

For an authorized [Vertex AI CustomJob](https://docs.cloud.google.com/sdk/gcloud/reference/ai/custom-jobs/create), review the rendered `terraform -chdir=infra/gcp output -json custom_job` specification. It supplies a separate service account, one CPU worker, an image digest and a 30-minute timeout. Assign the submitter only the necessary job and service-account permissions. The image expects the [Cloud Storage mount](https://cloud.google.com/vertex-ai/docs/training/cloud-storage-file-system) at `/gcs/<model-bucket>`. It fails if the mount or revision is missing. Verify compatible regional storage access and file creation semantics, then compare the downloaded artifacts with the local rehearsal. An incomplete run may leave objects to review. No deployment grant is given to the job.

The [exporter](../../scripts/export_cloud.py) writes one [newline-delimited JSON](https://docs.cloud.google.com/bigquery/docs/loading-data-cloud-storage-json) file for each table. The [local manifest](../../reports/bigquery-bundle.json) identifies the release, dates, coordinate convention, checksums and totals. Preserve it beside the two files. The destination must be new. A partial export without a valid manifest is unusable.

1. After checking permissions, upload the verified files to a release-specific prefix of the regional lake. Use a separate loader identity. The web and training identities do not need access to taxi imports.
2. Load `zone_days.ndjson` and `zone_shapes.ndjson` into **empty staging tables** with the corresponding [schemas](analytics.tf). Disable schema autodetection, rejected rows and unknown columns. Confirm row counts and uniqueness on `(dataset_id, zone_id, local_day)` and `(dataset_id, zone_id)`. Check expected, observed and recorded sums against the manifest. Use [ST_GEOGFROMGEOJSON](https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/geography_functions#st_geogfromgeojson) and check anchor containment for each shape. Investigate invalid polygons before publication. Spherical areas may differ from projected local areas.
3. In a reviewed GoogleSQL transaction, insert both staged partitions into their release tables only if the release is absent. Keep one loader per release. Never append a second copy. Select the provisioned default dataset and bind the three named parameters in [zone_report.sql](zone_report.sql) from the manifest. `first` is inclusive. `end_exclusive` is the next local date. Use a dry run and cost limit before executing queries. Reconcile all totals before allowing downstream reads. Cloud queries, jobs and managed identity grants require separate live checks.

For the cluster option use the [Kubernetes base and offline validator](../kubernetes/README.md). It separates a private web workload from the queue worker and requires external services for shared job state.
