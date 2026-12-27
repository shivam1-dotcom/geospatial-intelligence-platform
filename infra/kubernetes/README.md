# Private web and worker deployment

This optional [Kustomize](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/kustomization/) base uses the [combined cloud image](../gcp/Dockerfile) in two roles. The web pod serves the dashboard and authenticated API on port 8080. The worker consumes jobs from Redis. Each gets its own credentials. Queue state and verified result objects must survive the loss of either pod. The unconfigured image address is deliberately invalid. This repository does not connect to a cluster or create a namespace, public gateway, credentials, Redis instance or object store.

## Check without cluster access

Use kubectl 1.38.0 with its bundled Kustomize 5.8.3 and uv. Run at the project root. Download the reference schema once. The validator verifies its digest before parsing. No secret data is needed.

```bash
mkdir -p runs/validation
curl -fsSL --retry 3 -o runs/validation/kube.json \
  https://raw.githubusercontent.com/kubernetes/kubernetes/v1.38.0/api/openapi-spec/swagger.json
kubectl kustomize infra/kubernetes
uv run --locked --no-project infra/kubernetes/validate.py runs/validation/kube.json
```

The validator checks all six rendered objects against the Kubernetes OpenAPI v2 definitions, including int-or-string fields, and checks several deployment invariants. The base must report `pinned=false` and reject `--require-digest`. For a real release create a private overlay referring to this base. Use the [Kustomize image transformer](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/kustomization/#images) with `name: registry.invalid/geomind/cloud`, the reviewed Artifact Registry repository path in `newName` and an immutable sha256 value in `digest`. Use the same revision for both roles. Recheck using `--directory <overlay> --require-digest`. Compare the rendered digest to the signed release separately. Local schema checks cannot replace server-side validation against the selected version, admission policy, quotas and actual cluster capabilities.

## Deployment prerequisites

1. Obtain explicit budget and change approval. Use a dedicated environment and namespace, for example the [optional Autopilot cluster](../gcp/cluster.tf) with an existing private network path to the services. Review [Autopilot security](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/autopilot-security) and [restricted workloads](https://kubernetes.io/docs/concepts/security/pod-security-standards/). Enable network policy enforcement and restrict who can create pods and set labels. Neither workload requires Kubernetes API access.
2. Source the two [Secrets](https://kubernetes.io/docs/concepts/configuration/secret/) from a private credential manager in that namespace. Never save populated YAML or literal key values to Git, deployment logs or Terraform. Mounts use explicit per-key references. The API and worker identities need access to the same queue namespace and bucket but can use distinct credentials. Set all referenced values and recheck rotation on both pods. Restart workloads after a secret rotation.
3. The GKE template uses the verified offline DuckDB analytics path. Add a separately reviewed SQL connector and restricted reader DSN if choosing managed PostGIS. The optional Google Cloud Storage model bucket is independent of the background jobs S3 store. Provide a private S3-compatible service tested for path-style SigV4, with access restricted to the job objects. Never mount the demonstration Docker volumes on the cluster.
4. The only application Service is a ClusterIP. A [NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/) restricts web ingress to a same-namespace pod with `app.kubernetes.io/name=geomind-gateway`. The worker accepts no inbound connections. Supply a trusted gateway with authentication, TLS, independent request and WebSocket limits, original host and origin and compatible bearer forwarding. Add environment-specific egress rules for approved endpoints and DNS before deployment. This base does not constrain egress.
5. In a staging environment test the startup, readiness and liveness probes. The web probes check HTTP availability. The heartbeat checks the worker's recent queue progress. Verify dependencies independently with a forecast job, a digest-checked download, a queue interruption and a restart. Web health alone cannot verify storage, promotion state or SQL access.

| Secret | Required key names | Scope |
|---|---|---|
| Both `geomind-web` and `geomind-worker` | `GEOMIND_REDIS_URL`, `GEOMIND_S3_ENDPOINT`, `GEOMIND_S3_BUCKET`, `AWS_DEFAULT_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Use authenticated `rediss://` and trusted HTTPS storage. Restrict Redis access to the release namespace. Web needs read access to job objects and worker needs write access |
| `geomind-web` only | `GEOMIND_VIEWER_KEY`, `GEOMIND_OPERATOR_KEY`, `GEOMIND_METRICS_KEY` | Use independent random credentials. Do not give job execution privileges to monitoring |

## Controlled release

This is a single-replica template with a planned maintenance window. Pause submissions at the gateway and drain work before a change. Retain the prior image and matching configuration and back up the queue and results together. Use an isolated job namespace for an incompatible release. Switch the worker and web pod as a pair. Confirm the app release ID, forecast and result digest before permitting traffic. On failure drain the queue, restore the matching prior manifest and verify any requests affected by the change. Separate Recreate strategies do not guarantee that two Deployments change simultaneously. Do not claim continuous availability from these examples.
