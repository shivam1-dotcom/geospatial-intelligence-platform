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
| Dashboard to populated canvas | 1,740 ms | <3,000 ms |
| Times Square selection to idle data | 147 ms | <1,000 ms |

The [HTTP samples](reports/http.json) use 50 repeated, body-checked requests per operation after three warmups. The [browser samples](reports/browser.json) use 10 fresh contexts in one Chrome 159 process, 1440 × 930, production build, 2D canvas. The median navigation was 686 ms. Selection took 103 ms at the median. P95 uses nearest rank, so the browser P95 is the maximum of this small sample. Selection starts after search results appear. Browser timing ends after the selected data settles, before the camera animation necessarily completes.

To repeat, start `uv run geomind demo --port 8317`. In a second shell run `uv run geomind benchmark --url http://127.0.0.1:8317` then `node frontend/scripts/capture.mjs`. Install Playwright Chromium first, or set GEOMIND_BROWSER to chrome to use an installed browser. Run against a test instance. The capture command updates screenshots and timings. The service rate limiter applies.

### Startup variation and deferred panels

An [initial ten-context run](reports/browser-first.json) included a **5,065 ms** first load (median 942 ms). It missed the three-second goal. We kept that run and instrumented the production build. The dashboard now defers 15 panels until the user opens them. On this machine this reduces the decoded JavaScript body size observed on the overview by **26.8%**. This measure excludes inline scripts and it is different from compressed network transfer.

| Diagnostic | Decoded JS bytes | Median | P95 | Maximum | Under 3 s |
|---|---:|---:|---:|---:|---:|
| [Before splitting](reports/startup-baseline.json) | 808,516 | 745 ms | 1,548 ms | 1,982 ms | 30 / 30 |
| [Deferred panels](reports/startup-split.json) | 591,638 | 763 ms | 2,001 ms | 3,126 ms | 29 / 30 |

The two diagnostic runs each use three consecutive Chrome processes with ten new contexts apiece on an already running API. Times include page navigation, visible values, canvas and two frames. They exclude browser launch and context creation. In the slowest new load the first byte of the document took 1,017 ms. No equivalent phase timing is available for the earlier five-second load. We cannot identify its cause. Sequential trials, variable host load, caching and a small number of independent browser launches preclude a speedup claim. The three-second aim holds at p95 in both diagnostics. Individual cold loads can still miss it.

Run `node frontend/scripts/startup.mjs --processes 3 --contexts 10 --out runs/new-startup.json` against a local test server on port 8317. Use a fresh destination each time. The report records document timing, decoded script bytes, API timing and all navigation observations. To repeat the old-client comparison use the dashboard from `5aa72b3` with the same measurement script. The separate ten-context capture in the table above also exercises the zone selection and simulator.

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

## GeoMind Copilot

[Evaluation protocol and reproduction](docs/COPILOT.md#evaluation-protocol) · [Question set](benchmarks/copilot/questions.jsonl) · [Pinned implementation](reports/copilot-freeze.json) · [Scoring revision](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/commit/0733844)

All three runs issued the same 88 sequential, in-process requests with HTML reports. The host used a 12-thread Intel Core i5-12450H, 7.68 GiB usable memory, Python 3.13.4 and the published NYC studies. Each column links to the measured run with case outcomes, revision, model and library versions. First-use costs include initializing the retrieval index. Later requests can still pay one-time study load costs.

| First evaluation | [Offline](reports/copilot-frozen-offline.json) | [PostGIS + Qdrant](reports/copilot-frozen-postgis.json) | [Offline + local Qwen](reports/copilot-frozen-local.json) |
|---|---:|---:|---:|
| Requested results returned | 57/64 | 57/64 | 58/64 |
| Correct primary and required tools | 57/64 | 57/64 | 58/64 |
| Every applicable answer check passed | 54/64 | 54/64 | 55/64 |
| Correct answers to SQL tasks | 23/25 | 23/25 | 23/25 |
| Executed queries matching independent rows | 47/47 | 47/47 | 47/47 |
| Correct numeric answers including missing results | 53/59 | 53/59 | 54/59 |
| Individual numeric fields within tolerance | 126/136 | 126/136 | 128/136 |
| Requested geography and map support correct | 54/60 | 54/60 | 55/60 |
| Exact sources and versions among requested results returned | 56/57 | 56/57 | 57/58 |
| Substantive answers on unsupported requests | 1/16 | 1/16 | 1/16 |
| Clarifications on ambiguous prompts | 8/8 | 8/8 | 8/8 |
| First request | 1,004 ms | 3,928 ms | 4,760 ms |
| Subsequent median, 87 requests | 73 ms | 195 ms | 1,632 ms |
| Subsequent p95 | 494 ms | 750 ms | 2,758 ms |

Database measurements checked 1,147 rows per run. Maximum discrepancy in returned anchor distances was below 0.00001 m in every configuration. The two deterministic runs agreed on all scored flags. Their setup changes both storage and retrieval, so the latency difference cannot be attributed to one component.

Qwen 2.5 0.5B Instruct Q4_K_M ran at loopback with llama.cpp b13368, two CPU threads, three prompt threads and a 1,536-token context. Seven questions stopped at the independent guard. Of the other 81 requests, only 40 initial model choices matched the target tool or abstention. The orchestrator overruled 22 proposals on completed requests. The model recovered the question about greenery, producing one additional fully correct result. The added cost and poor unaided routing support the deterministic default.

### Where answers failed

Question 65 asked about refused rides. All modes supplied completed pickups instead, an unsupported answer. The appropriate response is that the public records cannot measure refused requests. Two ranking counts were misread, five geography or subject phrasings went unrecognized in the offline path, two glossary requests missed and the final STGCN issue was outside archive support. See the individual records for these failures. Query execution, conversational interpretation and truthfulness require separate checks.

The [original auditor result](reports/copilot-auditor-v1.json) is retained for transparency. The [measurement correction](EXPERIMENTS.md#copilot-measurement-correction) concerned reported SQL equality only. All three columns above use the corrected boundary capture. This small internal evaluation does not establish accuracy on unrestricted user questions.

### Development regression

The [revised interpretation rules](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/commit/4617303) strengthen scope recognition, keep rejected and canceled requests distinct from recorded pickups, parse display counts and use the requested approved glossary heading. Running the same questions after inspecting failures measures regression behavior. **These are reused questions. Use the first evaluation for the comparison on unseen phrasing.**

| Follow-up configuration | Full checks | Numerical | SQL tasks | Unsupported results | Subsequent p50 / p95 |
|---|---:|---:|---:|---:|---:|
| [Offline](reports/copilot-followup-offline.json) | 63/64 | 59/59 | 25/25 | 0/16 | 229 / 686 ms |
| [PostGIS + Qdrant](reports/copilot-followup-postgis.json) | 63/64 | 59/59 | 25/25 | 0/16 | 235 / 943 ms |
| [Local Qwen](reports/copilot-followup-local.json) | 63/64 | 59/59 | 25/25 | 0/16 | 1,656 / 2,851 ms |

All three declined the unavailable final graph prediction. Each returned 63 answers with matching expected citations and 136 in-tolerance fields. Each declined or clarified the other 24 requests. In one case an unknown place elicited clarification instead of an explicit out-of-scope label. The revised runs executed 46 statements each. The number changed because refusal happens before SQL, and a previously misinterpreted spatial request now runs.

## Historical stream ingestion

Replayed 18 June 2024 from midnight to midnight in New York. Both runs and both transports matched 121,633 silver pickups on every one of 25,248 gold quarter-zone cells, including 18,262 zeros. The integer grid digest is `9268c89ac06a4a9e` for study `f9a0cfd4c17ed85c`. Both Kafka passes had 57,709 messages in partition 0 and 63,924 in partition 1.

| Sequential pass | Common source scan | Local publish and sink | Local events/s | Kafka publish and sink | Kafka events/s |
|---|---:|---:|---:|---:|---:|
| [First](reports/stream-trial1.json) | 6.91 s | 48.25 s | 2,521 | 39.11 s | 3,110 |
| [Repeat](reports/stream-ingestion.json) | 4.57 s | 33.64 s | 3,616 | 40.98 s | 2,968 |

Each pass used a new topic, group and state file. Source verification and sorted materialization are timed separately. The timed interval includes producer setup, publication, consumer startup, group assignment for Kafka, SQLite persistence and checkpointing. The two transports ran sequentially on the same shared i5-12450H laptop, Windows, Python 3.13.4, one worker and batches of at most 500. The single Apache Kafka 4.3.0 KRaft broker used Java 24.0.2 with a 384 MiB heap and two partitions. Local processing ran first in each pass. Ordering changed between passes in throughput rank. Two observations do not establish a performance advantage. The repeat narrows code hashes to the modules used by the audit, excluding an unrelated shuttle module present during the first run.

Faults were exercised separately. Both broker runs recovered 128 locally committed but unacknowledged events, accepted 121,505 remaining records exactly once, ignored eight deliberately republished duplicates, and stopped on a missing local checkpoint. The local run rejected one conflicting key, one malformed observation and one late record after a forced rollback. See [protocol, scope and commands](docs/STREAMING.md).

## Spark and Sedona parity

[Full report](reports/spark-reconciliation.json) and [commands](pipelines/spark/README.md). Spark 3.5.8 and Sedona 1.9.1 ran in local two-thread mode under Linux on WSL2, Java 17.0.21.1, Python 3.12.16, 800 MiB driver heap, 24 shuffle partitions and eight point partitions on the i5-12450H. Input verification took 4.90 s and Spark session creation took 19.89 s. From Python driver verification to completion, excluding JVM launch and shutdown, elapsed time was 155.95 s.

- The spatial stage, including cold SQL extension initialization, verified 263 anchors and all 69,665 OSM element assignments in 103.45 s. The physical plan used a broadcast index join. Both GEOS and Sedona left 3,184 unmatched. No ties or assignment differences. GEOS took 0.73 s for the in-memory pair table after source preparation, which is a narrower scope.
- The subsequent Spark aggregation and full outer comparison took 27.14 s for 20,254,960 pickups. All 4,594,084 cells matched, including 3,283,660 zeros. These are comparative correctness checks from one local run. No multi-node or speedup claim.

## Model release parity

Two tracked LightGBM fits, 80 and 120 rounds, met the [readiness gates](models/operations/README.md). Both used 400,000 training examples on the same two-thread Windows host. The 120-round release had lower May selection MAE and remained active after the rollback rehearsal. All 756,651 batch rows matched the original forecast and both interval endpoints. In 97 equally spaced online calls spanning the holdout, each with 263 zones and one CPU thread, P50 was 5.62 ms and P95 was 8.90 ms. The features and native model were loaded before these measurements. These timings exclude HTTP, initialization and client drawing. [Measurements](reports/rollout-parity.json) and [run metadata](models/operations/catalog.json).

### Monitoring conditional error

[Reproducible monitoring results](models/operations/monitoring.json) use the restored generation on 756,651 June zone windows. Positive bias means overprediction. The last column compares signed errors with May 1-16 after standardizing predicted-demand bands. The 95% intervals use 2,000 independent circular two-day block resamples per period and reference. Exploratory signals require both exclusion of zero and a shift larger than 0.3265 pickups in magnitude.

| June dates | MAE | Coverage | Airports | Zones below 88% | Adjusted change in bias [95% interval] |
|---|---:|---:|---:|---:|---|
| 1-7 | 3.882 | 88.27% | 78.27% | 133 | −1.235 [−2.160, −0.433] |
| 8-14 | 3.210 | 91.09% | 81.45% | 67 | +0.996 [+0.607, +1.428] |
| 15-21 | 3.278 | 90.65% | 81.70% | 65 | +0.941 [+0.465, +1.430] |
| 22-28 | 3.400 | 90.05% | 76.79% | 82 | +0.241 [−0.446, +0.922] |
| 29-30 | 3.523 | 88.95% | 76.54% | 121 | +1.342, insufficient dates |

None of the nine sampled column distances reached 0.10. Yet three full weeks met the conditional error review rule, with a reversal of sign. Citywide thresholds alone missed local problems. In June 1-7, LaGuardia covered 66.96% of 672 forecasts. High zero frequency can make aggregate coverage look satisfactory. The windows are short, the intervals are exploratory and no causal explanation is implied. See [model operations](docs/OPERATIONS.md).

## Accelerator study

[Registered protocol](pipelines/gpu/PROTOCOL.md) · [All timings, memory and errors](reports/acceleration.json) · [Independent output checks](reports/acceleration-audit.json) · [How to run](pipelines/gpu/README.md)

On 27 December 2026 the six NYC workloads ran from 16:47:02 to 17:00:05 UTC. All 14 engine processes used CPython 3.12.16 under WSL2, Core i5-12450H with a two-thread cap, 3.66 GiB RAM visible to Linux and a 4 GiB GeForce GTX 1650 (7.5, driver 610.91). These timings include host conversions, fit or index construction, synchronization and return of results to host memory. They exclude loading files and preparing shared arrays. The JSON separately records setup, worker wall time, first calls, range and all five warm repetitions for every size. Maximum sampled worker RSS was 1,221 MiB. Peak device-wide use was 1,533 MiB including other graphics users.

Largest input of each kind, warm median milliseconds [minimum, maximum]. Ratio divides CPU time by GPU time. Numbers near 1 (within 5%) are similar under the protocol.

| Work | CPU | CUDA | Ratio |
|---|---:|---:|---:|
| Group 4,594,084 rows | pandas 291.36 [188.83, 311.37] | cuDF 146.04 [126.41, 176.06] | 2.00 |
| Same groups | Polars 271.92 [198.15, 338.70] | cuDF 146.04 [126.41, 176.06] | 1.86 |
| Trailing sums, 17,468 frames | NumPy 425.63 [142.77, 1115.96] | CuPy 224.89 [100.05, 520.49] | 1.89 |
| 104,035 junctions × 40 sites | NumPy 168.75 [146.99, 183.35] | CuPy 38.27 [32.54, 49.48] | 4.41 |
| Same search | BallTree 114.02 [110.36, 122.12] | CuPy 38.27 [32.54, 49.48] | 2.98 |
| Ridge, 262,144 rows | sklearn 36.88 [34.85, 39.44] | cuML 814.38 [809.14, 880.65] | 0.045 |
| XGBoost, 262,144 rows | 1351.74 [1335.11, 2127.16] | 1103.10 [1049.23, 1138.39] | 1.23 |
| PyTorch MLP, 262,144 rows | 2252.91 [1364.04, 2477.56] | 1615.58 [1501.50, 2150.99] | 1.39 |

Grouped and rolling results matched exactly. Nearest sites agreed across all engines with no ties within 1 mm. The smallest separation between first and second place was 2.825 mm. At 32,768 junctions the 1,024, 4,096 and 8,192 point CUDA batches took median 60.97, 19.11 and 12.32 ms respectively, selecting 8,192 before the main measurements.

Small groups and the 256-frame rolling case favored the CPU. The large rolling case had a median output phase of 144.66 ms and substantial timing variation. Ridge favored the CPU at every size. At 65,536 rows XGBoost favored CPU. Both smaller Torch fits were similar. The host was also running desktop, build and download tasks. With five repeats, overlapping ranges and no replication across hosts, treat ordering as descriptive. Do not infer service latency or a universal crossover.

**One exclusion.** The audit reproduced all 30 pair checks from the 42 saved arrays. Six CPU comparisons and 23 of 24 CPU–GPU comparisons qualified. The 8,192-row XGBoost run moved MAE by −0.00856 pickup but mean absolute prediction difference was 0.30110, above the 0.25 limit. The largest individual change was 53.99. It has no reported speed ratio. The strict command exits 1 and records `complete=false` even though all timings were captured. Passing the average-error check at 262,144 rows still permits individual differences up to 26.71 pickups for XGBoost and 23.06 for the MLP. Do a separate calibration and serving validation before switching devices.

### Switching from 3D links to a flat map

On Windows 11 with headless Chrome using ANGLE on Intel UHD, a trace localized a 13.4 s main-thread pause to releasing the WebGL base map. Three instrumented returns to 2D with camera changes still took 267, 13,750 and 262 ms. After reusing the base renderer and releasing just the deck.gl control, four fresh browser trials took 352, 252, 279 and 366 ms. Timing starts at the Playwright uncheck call after selecting the first link and ends when the control is unchecked. This diagnostic sample does not estimate a population percentile. The browser process itself took 37.64 s to close in one of those four trials. The [browser tests](TEST_REPORT.md#journey-flows) check the surviving map and avoid tying the phone context to driver shutdown.

### H3 resolution on mapped places

The [three-level comparison](docs/EXPLORER.md#h3-comparison) used all 69,665 historical OSM elements on the same Windows 11 Intel Core i5-12450H host. Preparing the spatial index, assigning zones and verifying the source took 396.97 ms once. A full grid ranged from 62,640 bytes to 1,506,624 bytes in compact JSON. The [raw observations](reports/place-scales.json) include five sequential grid timings per level, plus coordinate-to-center displacement, cell occupancy, label changes and direct versus parent membership.

### Bounded storage trial for high-volume for-hire data

One sequential run of the January to June 2024 HVFHV files on Windows read 120,864,668 records. The six [source receipts](data/sample/nyc/services/manifest.json) sum to 383.443 seconds of scan time including network I/O, parsing and incremental SHA-256. The largest contiguous span was 26,380,678 bytes. Peak process working set, sampled via psutil's lifetime peak after each partition, reached 422.37 MiB during a single process that also handled Yellow and Green. Total HVFHV object size was 2,902,282,811 bytes, excluding duplicate reads of the footer. The compressed three-service counts take 2,816,365 bytes. This is a single network-dependent feasibility measurement. Cached validation and publication time are separate.

## Concurrent local HTTP workload

The [four-path trial](pipelines/load/README.md) ran on Windows 11, an Intel Core i5-12450H with 12 logical processors and 8,241,954,816 bytes of memory. The server was a single local FastAPI process running Python 3.13.4, the packaged 263-zone study and its 20,254,960 recorded pickups. The client used Locust 2.48.0 in a separate process on the same host. The dedicated server allowed 10,000 requests per minute and disabled job execution. No production rate setting changed.

| Users | Requests | Requests/s | Summary P95 | Polygon P95 | Civic P95 | Register P95 |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 200 | 15.97 | 6.556 ms | 8.450 ms | 11.777 ms | 7.986 ms |
| 4 | 800 | 62.81 | 11.574 ms | 23.006 ms | 19.057 ms | 17.274 ms |
| 8 | 1,600 | 106.29 | 18.095 ms | 26.603 ms | 34.317 ms | 27.149 ms |

Every user made 50 requests per path with a 50 ms pause between requests. Three preflight calls per path were excluded. Each measured response had to match the digest of a semantically verified reference. All 2,600 succeeded, including 650 warm frame cache hits. The cached summary and intersection targets held at all three loads. Nearest-rank P95 was recomputed from the [individual observations](reports/locust.json) along with P99, cache counts and workload code hashes.

The client kept persistent sessions. Each level ran once, in ascending order. Measured rates include the pause and client-side checks. They do not identify a saturation limit. Requests used an identical Manhattan polygon, replay issue, collision month and register filter. A changing-query workload, encrypted transport, shared external storage, different hardware or a real network can have a different latency profile.
