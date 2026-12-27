# Benchmark protocol

Measure warm API p95, selection latency, cold dashboard load, pipeline wall time and memory on documented hardware. Targets are 300 ms, 1 s and 3 s respectively for the first three. No performance claims before measurement.

### Dispatch

On the 30-day [paired study](reports/fleet-study.json), mean solver time per point policy allocation was 10.02 ms over 120 unique windows. This excludes event generation, input preparation and HTTP. Allocation is reused across three seeds. The optional budget solver takes a different path and is not timed here.

### Local application

Windows, i5-12450H, 12 logical processors, 7.68 GiB system memory. Full study f9a0cfd4c17ed85c. One client at a time. Local results do not predict wide-area response times.

| Measured operation | P95 | Engineering goal |
|---|---:|---:|
| Warm 263-zone HTTP summary | 11.941 ms | <300 ms |
| Manhattan intersection over HTTP | 9.328 ms | <1,000 ms |
| Dashboard to populated canvas | 2,258 ms | <3,000 ms |
| Times Square selection to idle data | 199 ms | <1,000 ms |

The [HTTP samples](reports/http.json) use 50 repeated, body-checked requests per operation after three warmups. The [browser samples](reports/browser.json) use 10 fresh contexts in one Chrome 159 process, 1440 × 930, production build, 2D canvas. The median navigation was 1,146.5 ms. Selection took 166 ms at the median. P95 uses nearest rank, so the browser P95 is the maximum of this small sample. Selection starts after search results appear. Browser timing ends after the selected data settles, before the camera animation necessarily completes.

To repeat, start `uv run geomind demo --port 8317`. In a second shell run `uv run geomind benchmark --url http://127.0.0.1:8317` then `node frontend/scripts/capture.mjs`. Install Playwright Chromium first, or set GEOMIND_BROWSER to chrome to use an installed browser. Run against a test instance. The capture command updates screenshots and timings. The service rate limiter applies.
