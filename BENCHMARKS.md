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

## Street search on the bundled New York network

Run `python scripts/street_study.py`. [Raw observations](reports/street-study.json) cover eight ordered point pairs in the five boroughs and two objectives. Load and sparse transition construction took 0.243 s. Each method ran once per case after initialization. All 64 runs returned legal transitions with matching cost at each fixed trip and objective. Machine load varied. Per-method P95 below describes this small trip set only.

| Search | Metres median / P95 ms | Duration median / P95 ms |
|---|---:|---:|
| Dijkstra | 32.574 / 175.110 | 40.499 / 132.712 |
| A* | 3.320 / 29.746 | 18.186 / 78.124 |
| Bidirectional | 28.791 / 154.268 | 27.305 / 205.052 |
| Sparse, complete origin tree | 47.237 / 60.795 | 58.669 / 94.416 |

A trip from the Empire State Building vicinity to Grand Central gave 136.413 s under modeled speeds. The reverse trip took 207.116 s under the same assumptions. Closing OSM way 988956476 increased the first estimate to 231.733 s. A ten-minute search from the same origin reached 5,280 junctions in 409 H3 cells. These scenarios use the historical network. Taxi records play no role in the street-level measurements.

The [example tour](examples/tour.json) has two active vehicles at distinct depots, one disabled vehicle, eight required services and a paired load. Matrix construction took 901.383 ms, end-to-end 1,417.970 ms. The example is a constructed logistics request using actual New York streets.

| Assignment | Distance km | Driving seconds | Duty seconds | Violations | Assignment ms |
|---|---:|---:|---:|---:|---:|
| OR-Tools | 15.729 | 2,167 | 3,007 | 0 | 510.651 |
| Random seed 42 | 31.298 | 3,953 | 5,108 | 5 | 0.228 |
| Nearest | 22.737 | 3,028 | 3,868 | 0 | 0.601 |
| Greedy insertion | 18.458 | 2,459 | 3,398 | 0 | 1.732 |

The randomized route exceeded capacity at four stops and missed one service window. Only feasible proposals were eligible. The search budget and these four proposals do not certify global optimality or predict operational savings.

- The second complete [DOT study](reports/traffic-study.json) took 141.49 seconds on the shared two-thread CPU configuration, including data verification, all fits, test inference and serialization. XGBoost with endpoint neighbours averaged 42.18 s absolute error versus 45.61 s for the previous quarter. Measurements cover 114,387 paired observations across 76 links on 16 dates.

The [regional raster build](reports/satellite-qa.json) took 27.72 s on the study host, excluding the network. This includes source verification, 20 m optical and label processing, thermal reprojection, output encoding and integrity checks. The native windows arrived in a separate 42-asset acquisition.

- [Siamese training](reports/satellite/siamese.json) took 162.48 s on CPU. [Replay plus regional inference](reports/imagery.json) took 59.46 s. [Rendering, hashing and checking the offline bundle](reports/atlas.json) took 21.40 s for 18,836,738 image bytes. Each measurement is one local run.

- [PM2.5 spatial comparison](reports/interpolation.json) · 13 folds, 999 permutations and 4,636 held-out 2024 site-days. Fitted and evaluated all six estimators in 2.27 s excluding Python startup. Selected IDW MAE 1.123 µg/m³ versus 1.200 for a regional average.

- [Station-day experiment](reports/environment-forecast.json) · 1.80 seconds including both panels, fits, calibration, testing and model reload in the measured run. Data acquisition and interpreter startup are separate.

- Archived precipitation · 5.58 seconds in a cached [follow-up run](reports/precip-outlook.json) including source reading, two clock definitions, 1,460 test forecasts per definition and exact replay. Excludes original downloads.

- Historical park study · Four selective PBF passes, six full-city overlays and two residential denominator assumptions in [53.92 seconds](reports/parks.json).

- [Terrain screen](reports/terrain.json) · 10.53 seconds for a 30 m land grid, three boundary variants, tract histograms, 257 point checks and comparison among 78 full-year deployments. Includes local file validation.

## Pickup anomaly benchmark

The [nine-method run](reports/anomaly-fit.json) scored 1,540,128 May–June zone-quarters in 69.50 s after 7.47 s preparation and 22.09 s training and verification on two CPU threads. Whole function 99.56 s, peak process working set 682,971,136 bytes. Excludes interpreter startup and subsequent calibration. The [full comparison](docs/ANOMALIES.md) includes review workload and per-method perturbation outcomes.

- **Anomaly review** · [June](reports/anomaly-evaluation.json) and [July](reports/anomaly-july.json) span 1,540,128 recorded quarters by zone. The original ensemble identified 2,390 June and 1,836 July reviews. Conditional July detection of isolated injected doublings reached 66.7% at 2,422 reviews and 59.8% at a [retrospectively matched](reports/anomaly-workload.json) 1,636 reviews. The independent unit for paired resampling was the date. These checks do not estimate incident precision.

- **Local forecast explanations** · In 26.253 seconds with two threads, the [verification script](scripts/check_explanations.py) loaded the release, rebuilt inputs, checked 6,813,804 native predictions and validated 9,216 explanations. All predictions matched at archive precision. [Full run with software, hardware, errors and per-feature summaries](reports/forecast-explanations.json). This is a batch audit, not service latency.
