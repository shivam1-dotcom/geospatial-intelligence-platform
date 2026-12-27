# GeoMind API

From an installed checkout, run `geomind serve`. The reference at [localhost/docs](http://127.0.0.1:8000/docs) uses only files shipped with the API. It needs neither Node.js nor an internet connection. The [OpenAPI document](http://127.0.0.1:8000/openapi.json) is the machine-readable contract for the current process. A deployment with jobs disabled has fewer operations. Use the port printed by your server.

![The offline explorer displaying a response from the June forecast archive](screens/api-reference.png)

Use the search box to find a path or topic. Choose a method, edit its parameters and click **Send request**. Parameters with multiple values use commas in the form and repeated query keys on the wire. The response pane shows status, time, byte count and request ID. Large previews are shortened. **Download** saves the original bytes. The command and schemas are expandable. The examples target the packaged full NYC study.

## First request

The following commands assume an unconfigured loopback demo. Run `curl.exe` in Windows PowerShell when `curl` is a shell alias.

```sh
curl -sS http://127.0.0.1:8000/api/v1/health
curl -sS http://127.0.0.1:8000/api/v1/context
curl -sS 'http://127.0.0.1:8000/api/v1/forecast/demand?index=14660&horizon=60'
```

The study starts at `start_utc`. Add `15 × index` elapsed minutes. A response is in the order of `context.zone_ids`. The first held-out index is `test_start`. For a selected area use its position in the zone list. The [dictionary](../DATA_DICTIONARY.md#offline-mobility-and-forecasts) covers exclusions at the end of the month, model-specific windows and interval interpretation.

```python
import httpx

with httpx.Client(base_url="http://127.0.0.1:8000/api/v1/", timeout=60) as client:
    study = client.get("context").raise_for_status().json()
    index = study["default_index"]
    column = study["zone_ids"].index(230)
    request = {"index": index, "horizon": 60, "model": "lightgbm"}
    result = client.get("forecast/demand", params=request).raise_for_status().json()
    print(result["issue"], result["end"])
    for field in ["actual", "forecast", "lower", "upper"]:
        print(field, result[field][column])
    request.update(vehicles=1500, policy="robust", seed=42)
    plan = client.post("simulation/run", json=request).raise_for_status().json()
    for policy in plan["comparison"]["results"]:
        print(policy["policy"], policy["served"], policy["empty_km"])
```

The first read returns realized historical counts and a saved point estimate. The second call simulates vehicle availability. Its shortfall is an output of a model of service, not a measured count of lost passengers.

## Permissions

The API adds `x-minimum-role` to each OpenAPI operation. The explorer uses it to label requests. A local demo with no keys grants operator access. Bind this mode only to loopback. For a shared installation use authenticated TLS at the edge and distinct, securely generated credentials.

| Caller | Scope |
|---|---|
| Public | Health, static assets and the API specification |
| Viewer | Read-only GETs outside jobs, spatial queries, environment studies, batch forecasts, basic reports and authorized Copilot analyses |
| Operator | Viewer operations, scenario reports, planning and job management. The service still validates each operation |
| Metrics credential | Only the configured `/metrics` scrape route, separate from the application API |

Use `Authorization: Bearer <key>` for a protected HTTP call. In the explorer, **Access key** keeps the value in page memory until cleared or reloaded. The URL and command preview exclude the key. The shell example refers to `GEOMIND_KEY`. Never put credentials in query strings. A scenario within `reports/generate` requires operator permission. Copilot enforces action-specific checks. [Local deployment guide](../infra/containers/README.md)

## Related workflows

| Task | Start here |
|---|---|
| Time, places and spatial selection | [Map queries](EXPLORER.md) · [mobility patterns](MOBILITY.md) · [city records](CIVIC.md) |
| Vehicle decisions | [Walkthrough](DEMO.md) · [street and sensor limits](ROUTING.md) |
| Land, access and change | [Sites](SITES.md) · [satellite](IMAGERY.md) · [environment](ENVIRONMENT.md) |
| Evidence and questions | [Copilot](COPILOT.md) · [anomaly review](ANOMALIES.md) · [model releases](OPERATIONS.md) |
| Jobs and progress | [Queue lifecycle](JOBS.md) · [historical HTTP and WebSocket events](STREAMING.md) |

## Failures and retries

Inspect `detail` when present. Keep the response's `X-Request-ID` for correlation. A 401 usually means the key is absent or invalid. A 403 indicates insufficient permission. A 409 can indicate an unfinished job or a state conflict. For a 422, revise the submitted values and check time coverage. A 429 includes a retry delay on rate-limited requests. A 503 can indicate a missing or unverifiable study or a busy tool. Check availability before trying again.

Do not blindly repeat a long request after a timeout. For a queued analysis, look up the job ID first. Only the worker holding the current revision may publish a result. Editing an input or changing the release can generate a separate job.

**Verification.** [HTTP tests](../tests/test_reference.py) execute each example at its documented permission level. Dynamic job paths use a real isolated submission. [Playwright tests](../frontend/e2e/reference.spec.ts) block off-origin browser requests and check form editing, downloads, in-memory access, image previews and mobile navigation.
