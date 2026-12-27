# Local operations dashboard

Run the optional monitoring profile from the repository root with the same Compose project as the [application](../containers/README.md). Use a fresh deployment or stop submissions before replacing a live worker.

```sh
export OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://tracing:4318/v1/traces
docker compose --profile monitoring up --build -d --wait
python -m scripts.check_monitoring --report runs/monitoring.json
```

In PowerShell use `$env:OTEL_EXPORTER_OTLP_TRACES_ENDPOINT="http://tracing:4318/v1/traces"`. Persist that setting only while running the trace service. The API and worker emit aggregate metrics without the trace exporter.

| Profile | Role | Local UI |
|---|---|---|
| prometheus | Scrapes API and worker every 15 seconds and evaluates [four alert rules](alerts.yml) | [Targets](http://127.0.0.1:9090/targets) and [alerts](http://127.0.0.1:9090/alerts) |
| grafana | Includes Prometheus and installs the [service health dashboard](health.json) | [Dashboard](http://127.0.0.1:3001/d/geomind-health) |
| tracing | Jaeger with in-memory span storage | [Find traces for geomind-api](http://127.0.0.1:16686) |
| monitoring | All three services | Use the links above |

Override host ports with `GEOMIND_PROMETHEUS_PORT`, `GEOMIND_GRAFANA_PORT` and `GEOMIND_JAEGER_PORT`. For smaller machines run one profile at a time. The [verification tool](../../scripts/check_monitoring.py) accepts `--services prometheus` or a space-separated list including `grafana` and `jaeger`. It checks successful scrapes, runs the PromQL for each panel, fetches the provisioned dashboard, queries its data source and follows a fresh request ID to Jaeger when those services are selected. Allow two scrapes for a rate to appear and submit a job to generate worker activity. Job records are authoritative if a counter reset or short-lived worker makes a scrape incomplete.

- Prometheus reads a dedicated API metrics token from a named volume. In a deployment with user authentication that token cannot submit requests, open the replay stream or read job output. For a standalone FastAPI process set `GEOMIND_METRICS_KEY` to a distinct secret. The worker endpoint on port 9102 is internal to the Compose network.
- Grafana is a local, anonymous viewer. Prometheus and Jaeger are also unauthenticated. Avoid exposure beyond loopback. Apply network policy and single sign-on before sharing. Prometheus retention is capped at 3 days or 192 MB of stored blocks. Allow extra space for the write-ahead log and active data. Jaeger traces are transient. There is no external alert delivery.
- Use [Prometheus configuration](https://prometheus.io/docs/prometheus/latest/configuration/configuration/), [Grafana provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/) and [Jaeger deployment guidance](https://www.jaegertracing.io/docs/latest/getting-started/) for a managed installation. Record objectives, test restoration and configure incident ownership before relying on these rules.
- HTTP duration captures handler work and excludes browser transfer and rendering. The histogram estimates have bucket error. Use the separate performance benchmark for release targets. The worker gauge measures time since a completed poll or job. A cycle exceeding the configured lease plus ten seconds for 30 seconds triggers an alert even when the metrics endpoint responds.

Run the rule tests with the pinned monitoring image. The series in [checks.yml](checks.yml) are test fixtures.

```sh
docker compose --profile prometheus run --rm --no-deps --entrypoint /bin/promtool prometheus check rules /etc/prometheus/alerts.yml
docker compose --profile prometheus run --rm --no-deps --entrypoint /bin/promtool -v "${PWD}/infra/monitoring/checks.yml:/tmp/checks.yml:ro" prometheus test rules /tmp/checks.yml
```

Stop the optional services with `docker compose --profile monitoring stop prometheus grafana tracing`. Unset the trace endpoint and recreate the API when reverting to the core profile.

## Recorded verification

[Local evidence](../../reports/monitoring-stack.json) includes the number of series with finite values from each expression sent through Grafana's provisioned proxy. The verifier also checks titles, expressions and data source identifiers against the dashboard in this tree. A count of zero means no finite value at that instant. Request and job rates need sufficient activity and scrapes. Only aggregate counts are retained. No raw traces, credentials or user requests appear in this file.
