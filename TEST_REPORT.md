# Verification

## Release checks

### Hosted verification

[Run #17](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52446831909) on `83c1af8` passed both Ubuntu jobs and all 29 steps. The [verified comparison](reports/hosted-verification.json) records the two artifact digests, measured coverage and every recovered test name. The [reproduction guide](docs/DELIVERY.md) describes the inputs and isolation.

| Suite | Passed | Failed | Skipped | Deselected |
|---|---:|---:|---:|---:|
| Python | 917 | 0 | 0 | 0 |
| Chromium | 62 | 0 | 0 | 0 |

The Python job covered **95.56% of backend lines**. Both downloaded ZIPs matched GitHub's SHA-256 values. Comparing JUnit identities to the five checked local reports confirmed that every original Python case passed, including the 16 previously skipped and ten previously deselected cases. Every original browser case also passed. The checks covered the 429 response regression, Redis workers, S3 deliveries, Kafka recovery, PostGIS access policies and the native spatial audit.

Hosted verification re-hashed the 29 selected public files and rebuilt all 232 register entries from file and service receipts. The local full-archive check independently read all 226 stored files. The CI study reproduced every model artifact, 263 zone boundaries and the January data quality totals. The hosted jobs use temporary services and make no deployment.

### Local release matrix

The [five-environment matrix](reports/test-matrix.json) at [4350412](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/commit/4350412112aa790579d32aa27abbce5e92f7839f) covers **902 distinct Python cases** on Windows with Python 3.13.4. All passed. No case was left unexecuted. The [collection procedure](docs/DELIVERY.md) matches JUnit class and case names, requires corresponding coverage statements and treats a failure in any job as a failure overall.

| Local environment | Passed in job | Additional unique cases | Seconds |
|---|---:|---:|---:|
| CPU, local files, CPU Torch and real study inputs | 883 | 883 | 441 |
| PostGIS, restricted reader and native schema comparison | 12 | 9 | 29 |
| Tracking, drift and telemetry | 10 | 4 | 188 |
| Queue, worker and S3-compatible object storage | 13 | 5 | 107 |
| Kafka broker recovery | 1 | 1 | 13 |

The first job skipped 19 cases. The service jobs covered all 19 and repeated some shared checks. The union covers **3,361 of 3,516 backend statements (95.59%)**, 12,432 of 15,992 GeoMind package statements (77.74%) and 15,793 of 19,508 across both (80.96%). Imported test tooling emitted deprecation warnings. Browser, database migration scripts, orchestration, cloud modules and GPU kernels are outside those Python coverage denominators.

The [independent Ubuntu verification](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52174664666) at `bf5af30` passed 876 Python tests and 62 Chromium flows, with 94.94% backend line coverage. It skipped 16 checks and deselected ten that use locally acquired data. Counts across machines overlap and should never be added together.

On a clean Windows installation of just the default environment, `python -m pytest -q -m "not real"` passed 824 cases in 228 seconds. The job skipped 43 and deselected ten. Some optional modules skip at collection, so the default and expanded environments have different case counts. The job emitted four deprecation warnings from FastAPI and SWIG bindings.

Two additional reproducibility commands compare the [nine decision cases](docs/CASES.md) and [fleet margin sensitivity](reports/fleet-economics.json) with their archives. The [publication check](docs/reports/README.md) rebuilds both papers, compares Markdown and PDF drawing commands, validates bookmarks, and resolves all 55 evidence links. `python -m scripts.check_docs` checks links between tracked files and local heading anchors. It does not crawl third-party sites.

### Standalone and container comparison

The [standalone check](reports/base-smoke.json) used a new uv environment, Python 3.13.4 and 73 packages from the default lock including developer tools. It passed without optional extensions. A first attempt using the research probe received the documented 503 for native XGBoost explanations. Explicit `base` mode now verifies the default LightGBM TreeSHAP identities. The full probes still require XGBoost.

The [combined image](reports/staging.json) ran without networking and rejected anonymous access. Its batch and online outputs agreed. Offline candidate training reproduced the active release. The standard Compose check on existing volumes returned a previously completed result. A [second run with the access overlay](reports/compose-auth.json) used a new queue namespace. The submitted state was queued. One worker attempt delivered four prediction frames. All three environments produced the same uncompressed result digest, including a repeat submission. The viewer could replay both frames but could not access jobs. Both Compose runs used 83 OpenAPI paths, PostGIS and two imported tracking runs. These checks ran on the local machine without publishing images.

## Development history

At the first mobility gate, 33 Python tests passed, with one isolated PostGIS test skipped in the default environment and executed separately. Backend line coverage was 464/484 (95.9%). Including ingestion, database, model training and CLI code, the initial total was 1,632/2,305 (70.8%). See later runs below for expanded coverage. A test client dependency emits an HTTPX deprecation warning.

Phase 1 ran `pytest -q` (3 passed), `ruff check .` and `mypy geomind` with Python 3.13.4 on Windows. A permissions issue in the host's existing pytest temp directory was isolated using a fresh project-specific base temp.

Phase 5 checked the API, a separate live PostgreSQL 17.12 + PostGIS 3.7 integration test, Next production compilation and two Playwright cases on Chrome. The one-hour zone query on the warehouse with both datasets used pickups_202401_ts_zone_id_idx. EXPLAIN ANALYZE recorded 3.328 ms execution for eight input rows, excluding 8.876 ms planning.

Phase 10 exercised common random numbers, vehicle accounting, inventory delays, issue-time leakage boundaries, solver feasibility and role checks. The report suite compares HTTP and CLI content after regeneration, verifies ID rejection, validates selection sums and checks that historical windows omit forecasts. Four browser tests on the production export passed before adding the report download case.

The expanded five-test Playwright suite passed on installed Chrome with the production build, including mobile, model selection, simulating 850 cars, invalid constraints and download of both HTML and JSON for a 20% fleet reduction. The first run of the expanded suite matched the framework route announcer too. The corrected test targets the application sidebar and checks the infeasibility message explicitly.

Two further integration checks passed in 19.97 seconds. They exercised the offline CLI and repeated real January training in a disposable home. A six-round LightGBM fit with the same seed, code, threads and inputs reproduced the native booster checksum and test scores. Published forecasts matched fresh inference. The integrity check rejected a deliberately corrupted disposable copy. Prepare the development profile first to run the latter test.

The road unit suite uses an explicit NetworkX graph whose vertices encode incoming edge and whose arcs are admissible turns. All three custom algorithms matched this reference in 1,536 searches, counting zero-length and unreachable pairs. Checks also include coordinate order, directions, scenario validation, archive tampering and distinct penalized alternatives. Run `pytest -q tests/test_osm.py tests/test_roads.py` with the streets extra to include XML streaming.

`pytest -q tests/test_street_api.py tests/test_tours.py tests/test_roads.py tests/test_access.py tests/test_osm.py` passed 18 tests on Windows. The six dispatch tests include exhaustive permutation cost checks, independent violation counting, infeasible capacities and shift budgets and an off-duty vehicle. The Windows-specific file release test passed again after moving the PBF worker to its own process.

The production export passed all seven Playwright cases with a single Chrome worker. The street cases exercised delay requests, matched network IDs in exported JSON, three nearby candidates, a catchment, feasible and infeasible tours and phone point selection with panel hide/show. Commands and data assumptions appear in [routing](docs/ROUTING.md).

Eleven replay, scenario and report tests passed with the two research challengers. The suite checks archived counts and MAEs for all eight models at every horizon, valid issue tails, distinct run identity and the training revision of each XGBoost member. The separate booster publication step checked 2,271,268 outputs and the TreeSHAP sum on 6,144 sampled rows. [Verification manifest](data/sample/nyc/xgboost.json).

- DOT quality checks cover polyline decoding, corroborated escape repair, coordinate mismatch, proximity weights, out-of-period perturbation, time bins, conflicting observations, duplicate handling, valid zeros and the spring clock gap. All five tests in `tests/test_dot.py` passed.

- Four traffic learning tests and six replay tests passed on CPU. Checked causal lags, unchanging historical features and calibration under later perturbation, partial-neighbour support, training-only clustering, effect decay, both neural weight reloads, hourly coverage, hash failures, API validation and numerical agreement on all published sensor series. The only cross-run difference in scores was at most 5.83e-11 seconds in daily forest sums. The FastAPI test client emitted an upstream HTTPX deprecation warning.

- `frontend/e2e/traffic.spec.ts` passed against the local production export with Chrome. Manually reviewed the [rendered screen](docs/screens/traffic.png) and the linked sensor's interval, model and geography.

- Nine road integration tests passed, including the seven-probe direction check, unsupported labels, missing intervals, closed edges, upper cap, tie equation and isolation of per-request costs. The four Chrome routing and traffic cases exercised directions, restrictions, reach, tour, phone input, historical presets, scenario clearing and export.

- Two ACS acquisition and four interpolation tests passed. They include premature EOF, duplicate GEO_ID, label pairs, invalid annotation codes, water-only areas, weighted margins, incompatible projections, overlapping and incomplete reporting regions.

- Tested directed service surfaces against all-pairs Dijkstra on the restricted street fixture and verified population conservation at three grid spacings. Checked 24 additional sampled real paths using independent bidirectional search. [Results](reports/access-check.json).

- The ten ranking and location-allocation cases verify mixed-direction scores, equal candidates, contradictory preferences, brute-force optimality for both objectives at p=1/2/3, disjoint incremental reach and hard constraints. Three API checks cover full tract GeoJSON with gzip and identity encodings, site layer agreement, CLI identifiers and absent archives.

- All 30 site, access, Census and PLUTO tests passed together. The eight land-use cases check input exclusions, provenance, positive industrial floor area, radius counting, unknowns and category consistency across ranking, map and optimization.

- Locations production build and TypeScript check passed. Two Chrome tests passed after switching exact select matching to accessible combobox names. Verified reranking, profile changes, radius observations, radar, export ordering and a phone scenario where a three-site plan fails just below its entered budget and succeeds at equality. The separate traffic case passed after sharing the debounced request hook.

- Seven satellite input tests passed. They exercise all nine contracts, unsafe URLs, ephemeral access redaction, outward extent rounding, type and CRS validation, no interpolation, and deliberate pixel checksum mismatch. Static checks passed for the new package.

- All 12 satellite tests passed together. The five grid cases cover normalized difference calculations, small denominators, a complete-spectrum mosaic, cloud expansion, missing native cells, voting, QA bit flags and a named-band polygon clip. The documented Central Park rectangle also produced a real 160 × 208 three-band EPSG:32618 raster.

- Six spatial evaluation cases exercise paired date exclusion, 1.28 km separation, normalization guards, irregular overlapping windows, unavailable labels, threshold ties and tree serialization. For the fitted forest, 8,471 vectors matched the sklearn probabilities to a maximum difference of 1.67 × 10⁻¹⁵.

- Five neural imagery tests passed on CPU. They independently checked all eight orientations and each of four networks for output geometry, missing-label gradients, finite parameter gradients, strict safetensors reloads and, for paired change, symmetry under swapping dates.

- Regional imagery · 30 tests passed covering catalog contracts, masks and ratios, spatial separation, five architectures, reload and symmetry, regional comparisons, raster encoding, nearest-cell inspection, hash verification and HTTP caching. The [independent coordinate audit](reports/atlas-check.json) found zero disagreements after correcting the display transform. Static checks passed for 105 Python service and library files.

- Satellite browser workflow · Production build succeeded. The initial desktop run began before the API accepted connections. Both tests passed against the ready server. Both passed again with an injected first-image failure, retry, divider manipulation, date placement assertion, cell export, model and change review, mobile date switching and overflow checks.

- Environment ingestion · Five tests passed for the ZIP, fixed-width, CSV, DEM and source query contracts. Ruff and mypy passed. Local verification used the already downloaded national files via `--mirror`, plus fresh FloodNet metadata and extracts over HTTPS.

- Environmental tables · 21 tests passed including monitor-method changes, duplicate observation rejection, invalid flags, traces, deployment timing, timezone conversion and impossible flood durations. [Reproduction](docs/ENVIRONMENT.md).

- Interpolation · 31 environmental tests passed. Checked constant reproduction, exact observations, independent conditional variance, collinearity, insufficient coverage, deterministic randomization, block resampling and a leakage test that replaces held-out and future readings.

- Environmental forecasts · 36 tests passed. Replacing future observations left fitted parameters and calibration unchanged. Reloaded JSON coefficients and text-format boosters reproduced all issued test predictions and probabilities. Static checks passed for 111 source files.

- Forecast archive · 39 environmental tests passed including UTC accumulation boundaries, rejected units and locations, strict missing-hour propagation and invariance of fitted parameters and predictions to changing the entire 2025 outcome panel. Ruff and mypy passed after making the alternate clock argument list explicit.

- Parks · Four tests verified fragmented rings and interior holes, overlapping records, nested reweighting and a 144-tract comparison against direct geometry intersections. Confirmed that the published map includes Central Park, Prospect Park, Van Cortlandt Park and Flushing Meadows-Corona Park.

- Terrain · Four tests passed for missing-cell arithmetic, conservation, ties, high/low score direction, shoreline distances, GeoTIFF metadata and AUC. Recomputed 512 direct source interpolations. Maximum storage and lookup error was below 0.000004 m. [Receipt](reports/terrain-check.json).

- 52 environmental tests passed, including cloud and water masks, aligned blocks, maximum pair distance, sparse versus dense log determinants and agreement with PySAL. [Independent heat checks](reports/heat-check.json) sampled 128 tracts using explicit cell centre containment. All 1,152 distributions matched. Maximum absolute mean error over 811 nonempty cases was below 0.000002°C. Ruff and mypy passed.

- 82 targeted environment and API tests passed. Coverage includes authenticated viewer queries, offline availability, missing predictions, all temperature and timing variants, land masks and traceable event counts. Four dependency deprecation warnings, no failure. Ruff and mypy passed.

- The initial browser run reproduced a direct chart click selecting the last hovered day. Chart selection now derives the index from the event position. Added arrow, Home, End and Enter keyboard navigation. Rebuilt and ran `e2e/environment.spec.ts` and `e2e/traffic.spec.ts` in Chrome. All four passed, including the 390 px mobile layout, transient HTTP failure, exact export comparison and a calendar boundary.

- Nine pickup anomaly tests passed with PyTorch installed. Checked exact held-out reload on 128 observations and numerical consistency across inference batches. The separate replay on 2,048 sampled real June quarters matched ranks exactly using saved scores. Recomputed scores had maximum absolute difference 4.77 × 10⁻⁷. Ruff and mypy passed.

- 20 anomaly tests passed after a fresh sensor publication, including UTC elapsed time through the spring clock jump, repeated paired readings, sparse histories, unavailable telemetry, invalid measurements, bounded workloads, tie weighting and exact July replay. The sensor content ID remained `36e7ac4040f8a564`. Ruff and mypy passed.

- 38 targeted anomaly and API tests passed. After adding location and date totals, repeated all 14 anomaly API tests. Every method reconciled to published counts at both grains. Exercised authenticated read access, input validation, empty results, gaps, archive mismatch, directional paging and the June 30 comparison. Four deprecation warnings from dependencies. Ruff and mypy passed.

- Production build and TypeScript checks passed. Three Chrome scenarios in `e2e/anomalies.spec.ts` passed after fixing JSON signed-zero behavior and scoping the date error assertion. Exercised the phone layout at 390 px, empty traffic declines, missing records, station comparison, score changes, evidence downloads, prior-interval cutoff and clickable links from the overview.

- After migration 003 ran `test_warehouse.py` and `test_analytics_reader.py` against an isolated PostgreSQL 17.12 and PostGIS 3.7 instance. Four passed. The new role could read exactly two relations in geo. The full study contained 47,866 zone-days, 4,594,084 quarters and 20,254,960 pickups. Attempts to select from underlying tables and an empty write were refused even with read-only mode disabled. Role recreation and weak input were rejected. Ruff and mypy passed.

- Six API and geography tests passed, including an intersection inside the original polygon that was outside the simplified display polygon, coverage of every stored anchor and the previous display-only file format. Four dependency warnings. Ruff and mypy passed.

- 25 query and role tests passed with the warehouse enabled. Seven aggregate queries and twelve spatial queries returned the same ordering and values on DuckDB and PostGIS (absolute distance tolerance 0.00001 m). All 182 daily totals matched the independent profiles. The March 10 denominator was 92 quarters per zone. Missing coverage withheld totals. Changed bindings, appended statements, new tables, oversized responses and unauthorized credentials were rejected. The first local run exposed a session-only DuckDB option. Set it after connecting. Ruff and mypy passed.

- All 15 tests in `test_explanations.py` and `test_forecasting.py` passed. Exercised every published horizon for three native estimators, lag timing, invalid requests, integrity rejection and numerical reconciliation. Four dependency warnings. [The independent rescore](reports/forecast-explanations.json) also checked the complete held-out archive. Ruff and mypy passed.

- `e2e/forecast.spec.ts` and `e2e/mobility.spec.ts` each passed two cases in Chrome. The exported LightGBM terms reconstructed the selected point, the UI changed to coefficient terms for a GLM selection and the prior playback and phone checks passed.

### Copilot console

The production static build passed TypeScript validation. Chrome exercised selecting a forecast zone, generating a neighbourhood report, changing only its period, matching the printable report and JSON, changing views, restoring history and clearing chat. A separate path checked failed configuration and request retries, cancellation, refusals, editable text and a citation-backed definition. A 390 × 844 viewport exercised the access field, map return and satellite divider. The first cancellation run caught the submit button taking over a cancel click. Distinct button identities and explicit default prevention passed the delayed-response test. Run `npm test -- e2e/copilot.spec.ts` from `frontend` against the running demo.

### Analytical benchmark

The first 88-case run revealed two inaccurate SQL equality flags for augmented comparison rows. Added a raw-row copy and mutation test. The corrected frozen evaluations passed 47/47 statement checks in each of three environments. See [accuracy and failure details](BENCHMARKS.md#geomind-copilot). All 26 dedicated warehouse integration checks passed against PostgreSQL 17.12 and PostGIS 3.7 using separate loader and restricted reader credentials. The benchmark separately covers calendar counts, candidate selection, actual and perturbed metadata, and sparse route costs.

### Historical replay

- `pytest -q tests/test_stream*.py` with `GEOMIND_TEST_KAFKA=1` passed 24 tests with an isolated real broker, including recovery after an interrupted offset commit. The combined API/stream command `pytest -q tests/test_api.py tests/test_replay_api.py tests/test_stream*.py` passed 32 locally with one optional broker skip after shutdown.
- Two [full-day parity trials](BENCHMARKS.md#historical-stream-ingestion) reconstructed all 25,248 zone-quarters and tested both transports. A separate 360x mixed publication acknowledged 1,214 events.
- Production build and two Chrome tests in `frontend/e2e/replay.spec.ts` passed. Covered actual frame advancement over WebSockets, pause, speed choices, a model and horizon change, downloaded JSON with release cutoff, June totals, street coverage, historical GPS labelling and a 390 px viewport spanning the March clock change. The initial locator for a wrapped select timed out and was replaced with its accessible combobox role.

### Cross-engine checks

- Two `tests/test_spark_inputs.py` tests passed, including shared boundaries and unmatched OSM elements. Actual Spark results are in the [full reconciliation](reports/spark-reconciliation.json). Sedona matched all assignments and Spark matched 4,594,084 published pickup cells.
- Both [dbt builds](reports/dbt-results.json) passed four models and 16 tests with two adapter threads. The distinct PostgreSQL login could not read `geo.fact_trips`, update the source view or create objects in `geo`. It owned only the reporting schema used by this exercise. The full dataset had 182 dates and 47,866 zone-day records. Day sizes ranged from 92 to 96 quarters, all covered.
- Five `tests/test_release_audit.py` cases passed. [Airflow on WSL2](reports/airflow-results.json) executed all five tasks for both inputs on the first attempt in 44.34 s and 50.98 s respectively. Timings include task runner overhead with the runtime on a mounted drive. All 135 installed distributions matched the Linux lock. A subsequent redundant dry-run install check hit a WSL connection timeout. No distributed scheduler or rebuild task was exercised in these results.

### Native package and tracking checks

Eight lifecycle gate and ledger tests passed. They include changing every test-period label, removing readiness support, perturbing earlier observations, refusing an underfit model, checking integrity during rollback and racing two operators at one generation. A separate integration test in the locked MLflow environment passed against actual local SQL, native Booster files, registered versions, repeating a run, alias verification and a mismatched registry tag. These use the deterministic small panel fixture.

- The combined API and model operations run passed 19 checks in the base environment, with two optional integration skips. The MLflow integration and Evidently distribution check passed separately in the isolated tracking runtime. An expanded seven-check run there included three API scenarios, the real distribution comparison, synthetic level and mix changes, short-period behavior and a geography reconciliation. All passed. Both full-data monitor runs agreed on all original data and metrics after adding geography. All 5 × 263 zone summaries reconciled to their pooled metrics.

- Production TypeScript build and two `frontend/e2e/lifecycle.spec.ts` browser scenarios passed twice. They covered native scoring for two registry versions, time stepping, exports, activation history, mobile window selection, zone drill-down, bias and insufficient-date behavior. Screenshots confirmed that selecting JFK moves the map to the airport.

### Analytical worker integration

Ran `python -m pytest -q tests/test_jobs_api.py tests/test_job_queue.py` with the services extra, `GEOMIND_TEST_REDIS`, `GEOMIND_TEST_S3`, `GEOMIND_TEST_BUCKET` and local AWS credentials. **12 passed** in 59.54 seconds with Python 3.13.4, Redis 8.12.2 and SeaweedFS 4.59 over loopback. Without these services the Redis and bucket tests skip explicitly. Use an isolated disposable test namespace and bucket.

- Simultaneous submissions and claims converged on one ID and one current lease for each queue implementation. Recovery, cancellation, timed retries, operator permission checks, restart, corruption and failure paths passed.
- An initial comparison included elapsed solver time in the equality check. Wall-clock readings differed. The corrected test checks nonnegative timings separately and compares all remaining fields of the allocation, reference and five policies.
- A second independent worker wrote a complete 96-issue, 263-zone forecast to object storage. Every frame matched the three 32-issue direct calls. The downloaded bytes matched the published digest and ETag, with no local artifact copy.

### PostGIS migration and recovery

The snapshot integration suite includes `tests/test_release_mart.py`, `tests/test_analytics_reader.py` and `tests/test_copilot_queries.py`. Use a scratch instance with the warehouse extra, `GEOMIND_VERIFY_WAREHOUSE=1`, the owner connection settings and a separate `GEOMIND_ANALYTICS_DSN` after migration and reader provisioning. The same role was granted access to the two approved views in each database on one local cluster.

| PostgreSQL 17.12, PostGIS 3.7 | Checks | Time |
|---|---:|---:|
| Fresh compact database | 26 passed | 12.61 s |
| Existing full warehouse plus `test_warehouse.py` | 27 passed | 14.50 s |
| New database restored from the compact archive | 26 passed | 13.42 s |

The recovery trial used a 1,728,098-byte custom `pg_dump` archive, an empty database from template0 and `pg_restore --exit-on-error --single-transaction --no-owner`. Before rerunning the seed checks, the reader views returned 263 zones, 47,866 zone-days, 20,254,960 recorded pickups and 4,594,084 of 4,594,084 expected observations. This tested database restore on one cluster. Cross-host disaster recovery and role restoration require separate rehearsals.

### Request telemetry

19 tests passed in 16.27 seconds using the services environment and the telemetry, API, cache, replay and replay API modules. The test collector decoded OTLP protobuf on loopback, confirmed trace parentage and verified that the supplied access key, longitude, private request body, baggage and vendor state were absent. A prior assertion caught a missing route prefix on nested routers. The repeat verified the full template without the job ID. This covers export at the HTTP boundary, independent of a monitoring dashboard.

### Reports and background work

Five Chrome checks passed in 31.6 s against the Windows production export and the SQLite worker. The [job cases](frontend/e2e/jobs.spec.ts) verify repeat downloads without duplicate jobs, 12 forecasts on a 390 × 844 viewport and conservation of 945 vehicles across a submitted allocation. All three artifact types passed digest verification. Both existing Fleet cases also passed. The TypeScript check passed after adding the new tests.

### Deployment checks

The first live loopback check on the Windows export covered 66 OpenAPI paths by discovery, then exercised selected operations. It reproduced 122,966 March pickups in zone 230 from raw release bins across the DST change, confirmed zero XGBoost prediction discrepancy, received a private 304, advanced two socket frames, checked four forecast issues across two zones and verified the SHA-256 of the queued result. The second submission returned the first record. Eleven script tests and two credential bootstrap tests passed. These results only cover the local SQLite/DuckDB mode.

The isolated MLflow test ran twice against a fresh local database. It inserted both release packages on the first import and retrieved and checked the same two on the second. Simulating a modified source revision caused the subsequent import to fail closed. Two tests passed in 85.05 s including startup. The Compose hook is checked separately.

### Compose recovery

Six negative-path backup tests passed. On the isolated local Docker host, PostgreSQL 17 with PostGIS 3.6.4 produced a 1,731,881-byte custom archive. The backup and checks took 11.630 s. Restore to a new database and comparison took 19.092 s. [Digest report](reports/compose-restore.json) covers 47,866 daily measurements and the ordered names, boroughs, anchors and full polygon geometries of 263 zones. This exercise used the existing role definitions and compact database. The archive stays outside Git.

The Compose worker produced the same SHA-256 as the SQLite worker for the first four historical issues and zones 132 and 230. The initial check incorrectly expected a strong ETag on the compressed representation. After handling the weak gzip validator, the live test verified both response bodies against the original digest and matched the direct API. One intervening attempt lost the WSL connection. Four Chrome cases then passed on the Windows production export, including refusal to save a truncated substitute.

The role, telemetry, job, backup and deployment test group passed 25 tests with two live-service skips in 56.80 s. The latest Chrome download checks completed four cases in 2.4 minutes including browser teardown. API and worker roles remain separate from the collector token.

### Image integrity

Two container audit tests simulated changed bytes, missing files and missing installations. The first version used Python's installed file list and missed the specific missing-path warning. Reading RECORD directly detects missing files reliably. On the isolated WSL test host, two failed filesystem writes damaged a Werkzeug and a Databricks SDK module during the first tracking build. A separate export failed with an I/O error. The rebuilt image passed the installation check, MLflow CLI startup, export and a second independent scan of all 42,399 hashed files in 167 distributions. The initial API scan verified 15,722 files in 91 distributions. Package metadata verification complements the lock hashes. It is not a signature on an image.

### Google Cloud templates

Terraform 1.17.3 with the signed Google provider 8.12.0 passed validate and [six mock-provider tests](infra/gcp/tests/plans.tftest.hcl). Coverage includes the zero-service default, restricted foundation, full optional plan, public access rejection, digest pinning and an incomplete SQL credential configuration. These checks cannot establish live IAM, quotas, cost, API behavior or reachability.

## Local deployment profiles

The default Compose configuration and all eight profiles rendered with Docker Compose 5.8.1 on WSL2. `python -m scripts.check_compose` validated 17 services. A Kafka 4.3.0 KRaft container listened on loopback port 19092. With `GEOMIND_TEST_KAFKA=1`, running all four `tests/test_stream*.py` modules passed 24 tests, including real broker recovery, in 17.47 s with three binding deprecation warnings. The container was stopped after testing. See the [profile instructions](infra/containers/README.md#optional-pipeline-profiles).

All six [Kubernetes objects](infra/kubernetes/README.md) rendered with kubectl 1.38.0 and Kustomize 5.8.3. The locked validator accepted the template and correctly failed on `--require-digest`. This is a local schema and configuration check. The six Terraform tests use mock-provider plans only. No live cloud environment or billable service was created.

### Scenario checks

The facility comparison suite and existing site checks passed 12 tests. The production web build then passed 11 Playwright checks across expansion, fleet, site and routing suites in 46.8 s. The first phone run surfaced a real contention response and an ambiguous alert locator. The repeat includes an explicit test injecting HTTP 429 on the read-only solver route to reproduce retry timing. It verifies cancellation on a changed service type and checks the resulting live export. Other checks include an infeasible EV budget, coverage across tracts, one required hub, an actual OSM way closure, travel-time change, both path geometries and reference fleet conservation.

### Container integration

The [default local stack](reports/compose-smoke.json) ran with seven healthy services and three successful initialization tasks. [Restore verification](reports/compose-restore.json) used a separate database. The [monitoring profile](reports/monitoring-stack.json) was exercised separately with tracing enabled. All eight provisioned panel queries had at least one finite result in the last verification. The four Prometheus alerts also passed rule tests with fixture series. These checks do not provision infrastructure or deliver alerts outside the local cluster.

### Journey flows

Run `npm test -- e2e/patterns.spec.ts e2e/arcs.spec.ts` under `frontend/` against the production build. Set `GEOMIND_URL` to the origin and `GEOMIND_BROWSER=chrome` for system Chrome. The 3D check uses a separate headless SwiftShader browser. Set `GEOMIND_GPU_BROWSER=1` to repeat `e2e/arcs.spec.ts` on the native driver.

All three passed after isolating the graphics test. The separate native run on Intel UHD via Direct3D 11 also completed the 3D assertions. With the original shared browser, one following phone test timed out at viewport setup before navigation. A driver teardown can outlast a passing assertion. The 3D test now requires the base canvas to survive while the deck.gl canvas is removed. The phone test disables WebGL2 and verifies retry from a 503 response and a selectable fallback. See the [tested corridor](docs/MOBILITY.md#airport-example).

### Explorer

`npm test -- e2e/explorer.spec.ts e2e/mobility.spec.ts e2e/patterns.spec.ts` passed nine Chrome tests on the exported application. These include nonoverlapping cluster controls, detail paging, a PNG containing source attribution, offset-preserving UTC intervals through the New York spring change, geographic selection, phone layouts and recovery after HTTP 503. The first pass used an overly strict field-label selector. Resolving the Category dropdown by accessible role let both place tests exercise the same control reliably.

- Service archive and API. The joint service, range and pattern API suite passed 37 tests. A follow-up check against all 12 preflight metadata records passed with six service construction tests. Ruff passed and mypy checked 208 modules. A separate source-pinned build reproduced the published NPZ and manifest hashes. The March weekend overnight test verifies 59 hours across ten dates. The JFK plus LaGuardia weekend evening query independently recovers 172,219 Yellow pickups.

- City records and map explorer. All 56 ingestion, build, API and explorer tests passed, including verified local data reconstruction. Ruff and mypy passed across 212 source modules. The API keeps the Queens airport selection at borough level for event permits and handles Newark outside the five-borough scope. Invalid month, metric and group combinations return 422. A missing release returns 503.

### Five-environment verification

The [earlier matrix](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/blob/6c87e2e7922aa2851aacf3dfcb58a10df7362bd2/reports/test-matrix.json) for `5d2db72` identifies 810 unique Python cases on Windows with Python 3.13.4. The baseline passed 794 with 16 skipped in 300 seconds. PostGIS added six, MLflow, Evidently and telemetry added four, Redis and S3 added five, and broker recovery added one. All 810 ran successfully at least once. Repeated tests count once. The [reproduction guide](docs/DELIVERY.md) specifies exactly how to combine results.

| Code | Executed | Statements | Line coverage |
|---|---:|---:|---:|
| FastAPI and workers | 3,220 | 3,375 | 95.41% |
| Data, models and CLI | 11,633 | 15,310 | 75.98% |
| Combined | 14,853 | 18,685 | 79.49% |

Two separate aggregator tests passed after this run. They check conflicting outcomes, duplicate identifiers, repeat and supplementary cases, invalid inputs and changed statement sets. This evidence excludes browser tests, the CUDA trials, infrastructure and external orchestrators.

The [first hosted run](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52156963369) passed 790 Python tests with 13 skipped and seven real-data tests deselected on Ubuntu, with 94.73% backend line coverage. It failed the browser gate after 48 of 49 passed. Its screenshot showed a rate-limited job list. Browser clients now share a dedicated 2,000-request test budget, and the UI retains accepted receipts during throttled reads. Production defaults are unchanged.

### Local staging

The [earlier staging receipt](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/blob/607f2485c39f757e168b6c3119a729c2f5400dc4/reports/staging.json) includes successful isolated serving and 120-round candidate training, with the same release ID, and a following 80-path Compose probe using existing volumes. The first Compose API start exited 135 after a WSL loop device read error. The affected services started on retry. The probe checked two imported MLflow runs, four cached forecast frames through Redis and object storage, the PostGIS reader and WebSocket replay. The earlier fresh submission is covered separately. No registry publication or cloud run was attempted.

### Parks

The park integration tests read synthetic OSM and GeoParquet inputs and published checked GeoJSON and NPZ files in a disposable directory. Six park tests passed, including the expected 66% footprint in a tract containing an overlapping park, a lake, a private parcel and incomplete OSM relations. A mismatched projection, changed access archive and inconsistent population weights were rejected.

### Hosted browser recovery

[Ubuntu verification for `fcb3486`](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52158612617) completed successfully. The runner passed 790 Python tests in 103.05 seconds with 13 skipped and seven deselected, reported 3,197 of 3,375 backend lines executed (94.73%), then passed all 50 browser tests in two minutes. The new browser regression sends a 429 response for the first history refresh following an accepted job. It checks that the receipt remains visible, a read retries after the requested delay, and only one submission was issued.

### Source register

All 19 Python checks passed with a complete reconstruction of the 232-receipt register. The [hosted API run](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52159970117) passed 808 tests, skipped 13, deselected eight, reported 94.86% backend coverage and passed 50 browser tests before the new UI was added. The local production UI then passed all ten catalog, jobs and mobility tests. Both new catalog checks passed again after a CSS adjustment. The phone test measures clearance between icon and text at 375 pixels.

### Location evidence, preferences and load tests

The 37-case location, civic and container group passed, including raw-source reproduction, changed labels, mismatched source versions, changed validation selection and a reconstructed paired interval. Ruff and mypy passed with 216 backend and data modules. Replacing a test double missing the zone index with the bundled snapshot verified that a missing research file leaves the civic map usable.

The first 11-case Chrome run caught an order-sensitive comparison of saved preferences. After comparing the six actual settings, all 11 passed in 41.6 seconds. It covers a blocked storage API, corrupt defaults, sign-out, separate bookmark confirmation, the settings reset, map rendering, H3 comparisons and sensitivity, study export, filters and the source register. The three load contract tests passed. A separate [Locust run](BENCHMARKS.md#concurrent-local-http-workload) completed all 2,600 requests without status, cache or digest failures. The client emitted two geventhttpclient deprecation warnings.

## Release verification through the source registry and settings

[Ubuntu run 52163198752](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52163198752) on `ddbed1f` passed. The locked environment ran 831 Python tests with 13 skips, 9 locally sourced tests deselected and one dependency warning. The two-minute browser run passed all 56 checks. Combined Python coverage was 77% rounded (19,130 statements, 4,434 missed). The API package alone reached 94.87% (3,452 statements, 177 missed). These figures exclude the separate local service matrix.

The [catalog and file dictionary](DATA_DICTIONARY.md) received eight offline checks on Windows and one live read-only comparison to the migrated PostgreSQL instance. All passed. Browser rendering caught an overlapping pair of labels in the initial trips diagram. The revised model rendered successfully in Chrome with 11 separate diagrams.

[Hosted verification 52164441455](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52164441455) on `054d110` passed 839 Python and 56 browser checks. It skipped 14 and deselected nine Python tests. API coverage was 94.84%. [The API reference](docs/API.md) subsequently passed two targeted Python tests, three browser tests with no external traffic and frontend type checking locally. The full handler test covered all 84 HTTP operations including the dynamic job URLs.

[Hosted verification 52165708846](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52165708846) on `2f86c03` passed 841 Python tests and all 59 browser checks, with 14 skips, nine deselections and 94.88% API coverage. Subsequent Windows checks passed 13 schema/dictionary tests against the real PostGIS instance and 23 CLI/stream tests. The replay test initially compared the printed offsets instead of the instants. The corrected assertion also checks the exact lag. The [60× CLI example](docs/CLI.md) emitted two consecutive issues in a paced local run.

### Client release

The production export at [93a6bdf](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/commit/93a6bdfb9b7561c50b17163f941bec5c2d4abd17) passed 59 of 59 Playwright tests locally on Windows, one Chrome 159 worker in 4.1 minutes. Coverage includes deferred panels, phone viewports, reports, offline API reference, map selections and WebGL arc teardown. The test process alone used the higher loopback request limit. The [independent Ubuntu job](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52171465545) passed the paper rebuild, documentation link check, 876 Python tests and 59 browser flows with 94.94% backend coverage. See [startup variation](BENCHMARKS.md#startup-variation-and-deferred-panels) for the individual timing misses.

### Browser verification of the recorded scenario

At [bf5af30](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/commit/bf5af3046f5cc0cd57ddbba552387904b1b29f00), Chrome passed **62 of 62 Playwright tests** in 4.1 minutes against the production export on Windows. The three new [fleet checks](frontend/e2e/fleet.spec.ts) verify the result heading and download control after scrolling at desktop, tablet and phone sizes.

The 68.05-second [recording](docs/demo/GeoMind-Walkthrough.mp4?raw=true) used the separate base installation. Running `geomind report` against its [exported inputs](docs/demo/GeoMind-Scenario.json) reproduced the [HTML](docs/demo/GeoMind-Scenario.html) byte for byte, with SHA-256 `01738ef388c3f659aa34249c14cbb3e9e733254764600ba8a0f55abbc89da7d0`. The [offline review](docs/demo/index.html) loaded the video, compared all five policy counts against that export and resolved local links without requesting the network in Chrome at 320, 390, 1,024 and 1,420 CSS pixels wide.

The [packaging check](scripts/demo_package.py) reproduced the complete report on the default installation. Two builds with the same port yielded identical bytes. Deliberately changing a served count, substituting HTML, mismatching the recording ID and supplying a damaged video header each caused the expected rejection on a temporary copy. The separate playback test decoded all 68.05 seconds using FFmpeg.

### Shutdown and recovery checks

The [staging record](reports/staging.json) identifies the dashboard, API and network-isolated image from `bf5af30`. Seven long-running services became healthy and three setup jobs completed. Sixteen deployment tests passed again. The combined image rejected anonymous requests, matched online and batch predictions and trained a candidate with the same release digest while disconnected. Docker flagged the environment name `GEOMIND_REQUIRE_AUTH` in the combined image build. Its value is a boolean, with credentials supplied separately at runtime.

After the standard probe, the MLflow server logged a shutdown but its parent exited 137. The Docker OOM flag was false. The isolated `docker compose stop -t 60 tracking` run completed in 16 seconds with code zero. The first authenticated check then observed the same forced shutdown for the API, after HTTP shutdown and without an OOM flag. Both the API and MLflow now have the worker's one-minute window. The [configuration check](scripts/check_compose.py) caught each of the three missing settings in memory on both Compose models.

The [final authenticated run](reports/compose-auth.json) at Compose revision `7fdbe3b` used a second fresh namespace. The worker processed the queued request in one attempt and returned the same digest as the standalone demo and the earlier runs. A second submission reused it. Both viewer replay frames arrived, the viewer was denied job access, and both anonymous requests failed. **All ten containers exited zero** after the final stop.

A file-based Chrome rehearsal found that local `download` links navigated in the original tab instead of saving another copy. The review now opens its supporting files in separate tabs. At each of the four tested widths, the script played and sought within the film, inspected the recording, opened the JSON and the HTML, and checked the shared ID. It also opened both PDF paths on desktop.
