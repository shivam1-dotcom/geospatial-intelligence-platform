# Engineering log

## 2026-12-27 • Phase 1

- Inspected main at e2cc9b9. The initial repository contained only a title.
- Checked Windows 11, i5-12450H, 7.68 GiB usable RAM, about 13.7 GiB free on the working volume at preflight, Python 3.13.4 and Node 24.16.0. NVIDIA GTX 1650, 4 GiB, driver 610.91. System PyTorch reports CPU only. Docker, psql and Terraform absent from PATH.
- Inspected official TLC Parquet schemas, zone archive and lookup. Established the [architecture](ARCHITECTURE.md), [release gates](ROADMAP.md) and data assumptions before implementation.
- Locked Python dependencies with uv. Added dev and full study settings, atomic JSON writes and CLI diagnostics. Three foundation tests, Ruff and mypy passed. On hosts with inaccessible shared temp folders set PYTEST_ADDOPTS to a dedicated workspace --basetemp.

## Phase 2 • Verified TLC bronze and spatial dimension

- Downloaded and independently revalidated all six monthly Yellow Taxi Parquet files, lookup and shapefile using `geomind data download --profile full` and `geomind data validate --profile full`.
- `geomind spatial build-zones` joined 263 unique IDs and stored projected GeoParquet. Tests include archive integrity dependencies, typed schema, refresh, retries, tamper detection, polygon repair and metric area. Ruff and mypy passed, 6 tests passed.
- Added green and high-volume FHV variants to the download and validation commands. The forecasting study remains restricted to Yellow Taxi.

## Phase 3 • Partitioned lake

- Cleaned six real files, built 4,594,084 cells, reconciled 20,254,960 mapped pickups, and verified a no-op repeat. See [quality report](DATA_QUALITY_REPORT.md).
- Tested non-existent and repeated wall times, idempotence, duplicate evidence, quarantine, missing coverage, unit conversion and panel joins. Nine tests passed, Ruff and mypy clean.

## Phase 3 • Spatial warehouse

- Added 2 transactional PostGIS migrations with advisory locks and drift checks, load and reconciliation commands, spatial indexes, query examples, ER diagram and backup guidance.
- On PostgreSQL 17.12 / PostGIS 3.7, applied both migrations, verified an empty second migration and repeated the dev load (172,608 cells, 2,840,334 pickups). The Times Square point query returned zone 230. DuckDB Spatial independently checked 263 valid zones and 20,254,960 pickups on full.
- Development query plan scanned the January partition by its ts/zone_id index. The first example execution measured 2.709 ms for a four-bin aggregate. This individual EXPLAIN execution is not a latency distribution.

## Phase 4 • Spatial analysis

- Implemented projected overlays, Voronoi and square grids, point lookup, nearest geometry, inverse-distance interpolation, H3 resolution comparison, density and clustering. H3 refuses taxi zone rows.
- Ran `geomind spatial explore --profile full` on log1p zone totals. Global Moran's I was 0.763 for five nearest neighbours, 0.761 for queen contiguity, 0.742 for 4 km inverse-distance edges. Each two-sided randomization p value was 0.001 across 999 permutations. See [spatial estimates](reports/spatial.json).
- Twelve automated checks passed and the optional database test was gated during the full load. Ruff and mypy passed.

## Phase 5 • Replay data service

- Published a compact offline six-month study with 263 simplified shapes, 15-minute pickup and arrival matrices, flow summaries and Census backdrop. Source and transformations in [the sample](data/sample/nyc/README.md).
- FastAPI supports geometry, search, intersection, nearest, history, time series, OD flows, hotspots, CSV, Prometheus, optional API keys with role checks and request throttling. Four API tests passed. Type and lint checks passed.

## Phase 5 • Native browser interaction

- Built the Next.js production export and exercised desktop and phone layouts in Chrome with Playwright. Verified map selection, geographic search, layer changes, linked timeline, play/pause and CSV export.
- A missing WebGL worker delayed initial render. Bundled the worker and separated ordinary canvas navigation from opt-in MapLibre extrusion, keeping replay available on resource-constrained hardware. Do not infer hardware 3D performance from the canvas result.
- Verified a real PostGIS full import, 4,594,084 quarter-hours by zone, and 47,866 daily rows across 263 zones. The integration test passed separately on a temporary Windows PostgreSQL 17.12/PostGIS 3.7 instance. The full transfer took minutes, particularly arrivals foreign key validation. Silver trip rows stayed in Parquet.

## Phases 6–7 • Causal forecasting

- Added a 15-minute availability delay and strict target purging across four chronological segments. Unit tests mutate unknown future counts in all zones, check 5 horizon shapes, clock and mask semantics, zero counts and model round trips. Four passed with clean Ruff and mypy.
- Ran the 58-zone January development profile. LightGBM won validation at all three core horizons against previous interval, day, week, zone-time average and a regularized Poisson GLM. Full evidence follows in EXPERIMENTS.md.

## Phase 8 • Forecast service

- Completed full run 4a655819fdc76909 in 136.391 seconds on CPU. All 18 combinations of six estimators and three horizons are included. Added an online booster command, immutable prediction arrays, model metrics, per-zone bounds, calibrated interval coverage and a test of online/offline agreement.
- Seven replay and API checks passed. The [model card](MODEL_CARD.md) describes a significant airport coverage gap at 60 minutes and sparse-zone limitations.

## Phase 9 • Constrained positioning

- Implemented a separable pickup shortfall objective as integer network flow and a mixed-integer budget alternative. Rejected invalid requests and infeasible coverage, price and travel combinations.
- Four optimizer tests passed including 30 seeded random cases, explicit cost, no movement and coverage checks. Every accepted matrix conserves the original car count at each origin.

## Phase 10 • Historical scoring and stress scenarios

- Implemented issue-time fleet planning, shared event streams and five comparison strategies. Configurable events, coverage, empty movement caps, operating budget, trip duration variation and closures are available via HTTP and CLI.
- Eight combined solver and scenario tests passed, including bounds, causal mutation, reproducibility and exact vehicle release. Executed 1,800 policy replays on the checked-in NYC snapshot. The [paired results](reports/fleet-study.json) favor point forecasts over staying put in this simulation. The interval comparison with historical allocation is inconclusive.

### Phase 10 • Report reproducibility

- Added a standalone print-ready brief, JSON evidence and CLI replay with content verification. Exported a simulated Times Square analysis and regenerated it from JSON (same ID 418f08feedd43da1). The server validates scope and recomputes results. Viewer access cannot invoke restricted dispatch indirectly.
- Added an unshocked reference for the selected policy to separate strategy choice from the effect of a stress scenario. Six API, replay and report tests passed, including mismatched input rejection.

### Phase 10 • Dashboard integration

- Connected planning and simulation to the time, model and horizon controls. Show directional movements, export data and separate the reference scenario from counterfactual policies. Invalidated stale outputs. All five Playwright cases passed on Chrome.
- Executed the one-command development build. Loaded 58 zones and 2,840,334 pickups, then generated report 9c3508d78d28bb17. Collected repeatable browser and HTTP [measurements](BENCHMARKS.md).

## Mobility release gate

All sixteen first-workflow checks now have local evidence. Added setup instructions, a [six-minute walkthrough](docs/DEMO.md), repeat-training verification and a release status matrix. The isolated PostGIS run is distinct from the default suite. The live-service and field-effect limitations still apply.

## Phase 11 • Temporal zone graphs

- Built and checked real graphs for 58 and 263 zones. The [full graph receipt](reports/graph.json) records 12,294,229 qualifying inter-zone trips, the last ending at 03:44:58 UTC on May 1, two seconds before the exclusive embargo cutoff. Only January–April silver files are read for this graph.
- Three tests passed, covering directionality, tie handling, row normalization, calendar bands, the exclusive cutoff and node alignment. Prepared optional CPU PyTorch and PyTorch Geometric dependencies. No forecast accuracy is implied by graph construction.

### Historical weather input

- Verified a 4,680-hour ECMWF IFS archive from Open-Meteo, including 712 nonzero rain hours and 91 nonzero snow hours. Checked UTC, units, range, coordinates and continuity. Two tests passed for the real join and delayed spring transition. A lagged observation proxy cannot certify an original issue vintage.

### Neural implementation

- Added a separate causal dataset and PyTorch/PyG model library. Tested all nine variants for finite nonnegative predictions, backpropagation and safe weight round trips. Changing a neighbour affected the connected model and left the disconnected control invariant.
- A three-epoch real January pilot with delayed weather selected epoch two on validation. Added a frozen full-study protocol to compare graph connectivity and lagged weather independently. The new model family does not replace the reference forecast archive.

- Implemented common-calendar evaluation with matched block resampling and spatial residual diagnostics. Two tests passed including the 23-hour spring-transition day and graphs with exactly known residual autocorrelation. The separate trained-weight restore and tamper-detection check also passed.

### Tabular research

- Added XGBoost, CatBoost, bounded random forests, training-fitted NB2 count regression and a common LightGBM comparison. Native numeric model reloads matched predictions. Seven checks passed for artifact round trips, interval validity, weather feature restrictions and complete geographic separation.
- Added block-paired feature and geographic comparisons, calibrated uncertainty, bias maps via Moran statistics, and LightGBM log-scale TreeSHAP contribution checks against raw predictions.

- The first dev benchmark export converted NumPy sufficient statistics to strings, blocking resampling. Replaced both writers with explicit numeric list export, and added a JSON round-trip regression check. Rebuild the daily tables from unrounded model predictions.

### Citywide graph replay

- Published the prespecified no-weather graph-only seed 42 model (10,744 parameters) and its 756,651 held-out observations per horizon. [Model card](models/nyc/stgcn/README.md). June 60-minute MAE was 3.356 and mean error −1.005. Reference selection stays fixed.
- Added a separate model run identity for reports and allocation records, bounds checks for the last partial horizons and an optional dashboard archive. Ten replay, plan and report checks passed. TypeScript passed. The reference deployment still needs no deep-learning runtime.

- The corrected scientific export passed both paired tests. Re-executed all eleven development regressions, including two completely excluded borough groups and warm versus cold local history. Numeric block contrasts now serialize correctly. The results show why current pickup history matters in sparse geographic transfer.

### Extended forecast designs

- Added a forward-only two-step citywide seasonal model, rolling-origin Optuna search, calibrated quantile regressors and isolated 180- and 1,440-minute fits. Three tests passed, including equality to a truncated Statsmodels filter, no effect from future changes, ordered quantiles, conformal adjustment and fold embargoes.

## Phase 12 • Historical street data

- Inspected the actual New York Geofabrik PBF, verified header, extent, SHA-256, node/way coordinates, access tags and relation roles. Added pinned acquisition and local import with a copy isolated from later edits. Cache reuse passed. Kept OSM derivatives separately attributed.
- Six acquisition and extraction tests passed. A tiny deterministic OSM file checks node IDs and E7 coordinates, one-way handling, building summaries, a hospital marker and a turn relation. Started the statewide extract with a disk-backed location cache.

- Compiled compact directed arrays, one copy of each physical shape, ordered forbidden turns, junction snapping and scenario costs. Tested Dijkstra, A* and bidirectional Dijkstra on all ordered junction pairs in a directed fixture with disconnected components. Three algorithms × 64 pairs × two objectives × four scenarios agreed with NetworkX, including unreachable cases. Seven road and extraction tests passed.

- Built a sparse transition graph for multi-stop cost matrices and facility searches with a virtual departure at each junction. Verified all costs against individual pathfinding in three scenarios on a directed fixture. Equal-distance ties can have different travel times. Matrix checks measure the optimized cost, turn legality and actual leg duration independently. Three tests passed including H3 catchments, facility deduplication and snap bounds.

- All 25 citywide tabular experiments completed. XGBoost had the smallest observed MAE in that set. Lagged weather made predictions worse on average, while neighbour lags had a small positive effect. Held-out boroughs benefited from recent local counts, with subnominal interval coverage. Saved full scores, residual tests and block intervals. The reference model selection stays frozen.

- Added bounded operator routes and CLI commands for a single trip, nearest facility, catchment and constrained multi-stop tours. The suite passed 18 checks including an exhaustively scored TSP, multi-depot pickup and delivery, capacity/time/distance rejection, assignment replay, independent role checks, CLI parity and missing data. The first statewide extract completed its outputs but Windows held the temporary index open at cleanup. Isolated the native reader in a subprocess and verified removal on the small fixture. Repeating the full extraction.

- Extended study completed the seasonal forecast, eight rolling trials, three quantile regressions and isolated 180- and 1,440-minute studies. Recorded the June 24-hour selection reversal, conditional airport gaps and hourly comparisons in [experiments](EXPERIMENTS.md).

- Second statewide scan completed in 369.6 s, with four identical hashes and successful cleanup. Published the attributed, separately licensed database. All four search implementations agreed on 16 real-network objectives. Independent checks accepted three of four assignment proposals in the eight-stop example. [Evidence](BENCHMARKS.md).

- Added map picking, route and alternative comparison, closures, per-way delays, closest facilities, H3 reach, stop configuration, capacity and time controls, advanced requests and JSON export. Production build and all seven Chrome tests passed, including a phone viewport and infeasible assignment. Captured [routing](docs/screens/routes.png) and [reach](docs/screens/reach.png) from the running app.

- Completed 14 full and 12 development neural fits. Matched timestamps and zones against reference and XGBoost predictions. Graph structure helped without weather, while delayed weather worsened both primary models. Graph MAE fell below LightGBM and remained higher than XGBoost at every horizon. [Evidence and paired intervals](EXPERIMENTS.md).

- Replayed every XGBoost prediction from its native UBJ file. All 2,271,268 values matched. The initial publication check caught differing Git heads during training. The training implementation fingerprints agreed, so the revised manifest preserves exact member revisions as well as the shared source ID. Verified explanation additivity on 6,144 rows. Eleven model, report and scenario tests passed.

- Added the matched forecast comparison, error-difference intervals, XGBoost TreeSHAP attribution, and a separate street-name layer that follows the close-zoom route map. Production TypeScript and export succeeded. Confirmed the forecast and both route cases in Chrome and reviewed refreshed route and reach screenshots.

### NYC DOT acquisition

- Inspected the official catalog, field dictionaries, actual response headers, licensing and historical timestamp coverage. Verified a daily CSV fallback after a two-month grouped geometry request timed out. Reconciled 61 partitions to 2,123,513 provider-reported link observations and fetched 69,283 independent sampled volume counts. Added a frozen topology export and ran the cached workflow again.
- Six open-data and ingestion tests passed, covering shape, type and column errors, truncated downloads, duplicate cache paths, content decoding and independent totals.

- Decoded the frozen road topology. Reconciled two escape serializations against the plain coordinate lists. Kept 76 links on May-only eligibility and 69,267 separate recorder observations. Ran five cleaning and geometry tests, lint and type checks. [Full audit](reports/traffic-quality.json).

- Implemented a prespecified next-quarter sensor study. Use May after a one-week warm-up, June 1–14 to fit link-specific interval radii and June 15–30 to evaluate. Include persistence, weekday/weekend clock, pooled linear regression, random forest, XGBoost with and without proximal links, shared LSTM and GCN-LSTM. Four feature, calibration and saved-model tests passed, including future perturbation. Freeze the main XGBoost specification with endpoint neighbours before the final replay.

- Completed the eight-model [sensor experiment](models/traffic/README.md) twice. Preserved forecasts for 611 missing targets and confirmed identical aggregate scores. Validated the hashes and held-out predictions before publishing [DOT replay](data/sample/traffic). Added recorder profiles, hotspot frequency, five speed-pattern clusters, robust delay scores, a bounded propagation model and API. Six replay tests passed.

- Connected the independent DOT archive to the [traffic map](docs/screens/traffic.png). Added clickable links and point overlays, chart and hour controls, model results, hotspots, delay response and separate volume counters. Production build and Chrome test passed including forecast selection, time changes, scenario response, export verification and recorder switching.

- Added an optional, direction-checked DOT-to-OSM association, scenario-aware optimal routes and a fixed-path sensitivity threshold for unobserved streets. Verified 28 time and path pairs with two search algorithms. Nine road tests passed. [Walkthrough and caveats](docs/ROUTING.md#historical-corridor-scenarios).

### Phase 13 · Site and accessibility analysis

- Preflighted 2018–2022 ACS definitions, dates, rights, file sizes and tract coverage. Switched the missing-key API query to public bulk tables. Validated 20 archives including TIGER tract and area-water polygons, with the same 2,327 NYC tracts across all seven tables. [Receipts](reports/census-sources.json). Both ingestion tests passed.

- Joined 2,327 tracts, retained raw uncertainty codes and checked employment and commuting identities. Subtracted area water and constructed a sparse crosswalk to 263 TLC zones. Reconciled 99.81% assigned and the remainder outside the overlap. [Audit](reports/population.json).

- Selected 40 named intersections from 44,755 eligible junctions and published 88 turn-aware access surfaces. The first build exited under host memory pressure. A second caught an early cleanup error and the corrected run completed in 17.67 seconds. [All 24 independent route comparisons](reports/access-check.json) matched within 0.00003 s and three grid and graph tests passed.

- Completed the first eight profiles, AHP consistency checks, TOPSIS and weighted scores, 512 perturbations and exact location-allocation under user costs and budget. Three API and ten decision tests passed. Found a limitation in the all-purpose warehouse candidate universe and initiated a December 2023 PLUTO land-use check.

- Inspected and pinned PLUTO 23v3.1. The updated warehouse screen admits 28 of 40 junctions and uses observed industrial storage or loft space. Refreshed the [sensitivity study](reports/site-study.json) and independently checked 24 road paths. Both scoring methods now share five warehouse leaders with different orderings. No parcel, demand or profit inference.

- Completed the Locations workspace. Inspect catchments by tract, click through population estimates and margins, compare two sites with radar and raw values, inspect peers and complementary uses, adjust costs and weights and solve a network. Verified the [desktop](docs/screens/locations.png) and phone interactions and the linked export.

## Phase 14 · Regional imagery

- Inspected real STAC items, licenses, live byte-range responses and native pixel samples from Element 84 and Microsoft Planetary Computer. The USGS Annual NLCD bucket required requester billing, so no requests were authorized there beyond an anonymous catalog check. Chose the licensed 2018 and 2023 Impact Observatory annual maps as **model-derived reference labels**. Validated all nine item contracts and started downloading 42 native windows. Seven source tests passed.

- Ingested all 42 native raster windows (258,643,984 bytes) and rebuilt nine georeferenced analytical products. Resolved a dataset-writer annotation failure, ran the 12 tests and clipped a real three-band example. Recorded the uncertainty sensitivity decision and geographic split before fitting. [Imagery guide](docs/IMAGERY.md).

- Checked [spatial support](reports/image-split.json), trained both forest weighting variants, exported bounded numerical arrays and verified the selected forest. Published its [held-out confusion and class metrics](reports/satellite/random_forest.json). Six additional tests passed. Began neural comparisons on the same geographic splits.

- Implemented and gradient-tested U-Net, DeepLabV3+, SegFormer and the shared-weight Siamese network. Fitted [U-Net](reports/satellite/unet.json) and replayed its saved weights on held-out input. The initial post-classification change result had only 5.4% precision. A high land-cover score cannot establish reliable change detection.

- All four segmenters completed. The [compact SegFormer](reports/satellite/segformer.json) had the best stitched validation score (0.8754). Preserved the CPU fits, including [DeepLabV3+](reports/satellite/deeplabv3plus.json), with reload checks. Continuing with paired change and regional inference.

- Completed the Siamese fit, verified both selected weights by replaying held-out predictions, and exported [regional review areas](reports/imagery.json). The class difference baseline led on change F1. Net built direction remains unresolved. A coordinate audit caught approximate reprojection errors in the browser images. The replacement exact centre lookup passed [all four checks](reports/atlas-check.json). The 30-layer API runs without GDAL or Torch.

- Completed [Satellite](docs/IMAGERY.md#compare-the-dates). Compared historical scenes with the keyboard and pointer, inspected maps and matched the exported cell to the service response. Moved a date badge clear of zoom controls after inspecting the desktop capture. Added a network retry and verified the error recovery in Chrome.

## Phase 15 · Urban environment

- Verified both yearly AirData tables, inspected daily observations and cross-checked NOAA station files, sampled historical USGS elevation grids, and verified the municipal FloodNet exports against the official data dictionary. Recorded public access, vintages, source restrictions and the study protocol. Found 1,024 episodes at 68 of 257 deployed sensors in the historical selection. The tables contain no continuous uptime record.

- Ran `geomind environment download` with the preflight federal files and live municipal queries. Validated [16 files](reports/environment-sources.json), 176,804,738 bytes. Cross-checked NOAA records and retained the two unreported days as genuine gaps.

- Built the four [measurement tables](docs/ENVIRONMENT.md). The PM2.5 selection retained 8,274 unique site-days at 13 sites. Verified 1,024 UTC flood events and 257 deployment records. All matched by sensor ID and deployment dates. Twenty-one environmental tests passed.

- Held out monitor neighbourhoods and compared [six spatial estimators](docs/ENVIRONMENT.md#how-much-can-monitors-tell-us-between-stations). IDW power 1 chosen on 2023 is deployable as a historical estimate inside spatial support. Kept kriging experimental. Tested that altering target observations, proximal stations and future data cannot change the corresponding fitted predictions.

- Trained next-day environmental regressors and wet-day classifiers. All saved predictions replayed exactly. Published the [weak results and calibration gaps](reports/environment-forecast.json). Inspected historical forecast vintages as a follow-up with an independent year.

- Fitted an [independent 2025 precipitation benchmark](reports/precip-outlook.json). The learned median improved on both source forecasts, their average and the dry baseline. Wet-day coverage still fell short. Model reloading, a one-hour timing sensitivity check and 39 environmental tests passed.

- Resolved 1,946 park ways and 108 multipolygons. Verified nested area overlays and compared two residential masks and a 400 m integration approximation. [500 m green-space study](reports/parks.json).

- Projected two USGS terrain grids over 864,138 land cells. Tested 512 direct source reads and shifted the boundary both ways. Checked [the terrain screen](reports/terrain.json) against the 78 continuously deployed locations by dates. Weak inland ranking, strong dependence on tidal site mix and no justification for an operational warning.

- Paired 300 m built and vegetated blocks, counted support for three overpasses at three quality cutoffs and [checked the 2023 regression](reports/spatial-error.json) against PySAL. A separate point-in-polygon implementation matched all 1,152 tested histograms. The two spectral indices are strongly correlated and unstable when included together.

- Built the [offline environmental release](data/sample/environment) twice, both with content ID `f4290250e57f72d7`. Matched tract identifiers, full land counts and published populations before joining, and checked each observation, flag and episode inventory. The 59 environmental tests passed.

- Published five read-only [environmental queries](docs/ENVIRONMENT.md#query-a-release), linked station histories, sensor episodes and park geometry. Reconciled all nine heat and quality combinations, borough partitions and every recorded water event.

- Released the Environment view with linked map and tract inspection, heat scenarios, PM2.5 coverage and interpolation, gauge history and weather outlooks, terrain validation, sensor episodes and [park polygons](docs/screens/parks.png). Inspected [the heat screen](docs/screens/environment.png) and verified four desktop and phone tests in Chrome.

## Phase 15b · Anomaly detection

- Defined [historical comparison and perturbation tests](EXPERIMENTS.md#anomaly-review-protocol) before scoring. Verified two external dates. The event comparisons use preselected time bands and taxi zones. The sources contain no labels of operational incidents.

- Implemented calendar-aware weekly comparisons, spatial residuals, Page CUSUM, trailing sequence construction and conservative dual calibration. Six component tests passed, including the March clock jump, Sunday-to-Monday wrapping, tie handling, future independence and full recomputation of isolated perturbations.

- Ran all nine detectors. Published the [model weights and fit sample](models/anomalies), [evaluation](reports/anomaly-evaluation.json) and [June ranks](data/sample/anomalies/demand). At the frozen threshold, 2,390 reviewed cells of 757,440, 1,712 episodes. Weak sensitivity to moderate individual changes. All nine tests passed.

- Acquired and cleaned the July TLC monthly partition in isolation, before inspecting any July scores. Registered a [comparison of rolling and conditional expectations](EXPERIMENTS.md#anomaly-follow-up-registered-before-scoring-july) with June workload constraints and a separate July test.

- Fitted the [conditional pickup model](models/anomalies-conditional) on 400,000 March–May windows. Verified that changing the target or future values cannot change its inputs and confirmed the correct weekly wall time across daylight saving. Produced 1,540,128 June and July paired estimates and the [independent July receipt](reports/anomaly-conditional.json).

- Completed [independent July scoring](reports/anomaly-july.json) and [retrospective workload matching](reports/anomaly-workload.json). At 1,636 reviews, conditional sensitivity to injected doublings was 59.8% versus 47.8% for spatial contrast. The frozen rules produced different July volumes. All four preserved those original decisions in the archive.

- Added [site-level review and quality flags](data/sample/anomalies/sensors) across 76 road links, 13 air monitors and five gauges. All 1,760 missing entries are excluded from the physical review queue.

- Added a viewer-safe [historical review API](docs/ANOMALIES.md#read-the-offline-archives). Reconciled per-location and daily review counts against each method and measured the same-time peer values against the original June observations.

- Bound the overview's prior-hour review list to the same availability lag used in forecasting. Checked exact inclusion at the start and end of the replay, the default selection and the June 14 evening example. Normalized rounded negative zeros for exact browser export equivalence. All 16 API tests passed.

- Shipped the [Anomaly explorer](docs/screens/anomalies.png). Choose among five historical archives, inspect one time or a full date range, compare detection rules on the same observation and export the queue, peer map and evidence. The overview now links earlier reviews and reports the selected forecast, validation error and monthly coverage.

## Phase 16 · GeoMind Copilot

- Registered [numerical, spatial, routing and attribution checks](EXPERIMENTS.md#copilot-evaluation-protocol). Inspected the warehouse daily materialization, source panel, zone anchors, snapshot, spatial APIs and application roles. Added forward migration 003 for two aggregate and geographic views, with a separate no-inheritance login script.

- Applied the migration and provisioned the restricted role in the isolated test database. Reconciled both panels. Verified login defaults, ordinary grants, denied table access and protection against replacing a role. [Database guide](database/README.md#restricted-analytical-login).

- Comparing PostGIS and the offline map exposed 3 cm of anchor rounding in a Times Square distance. Added an analytical GeoParquet file to the release with full repaired boundaries and original anchor precision. Republished the full snapshot. Its dataset ID, counts and preexisting member hashes were unchanged.

- Implemented [seven bounded query operations](docs/COPILOT.md). All 19 paired tests reconciled on DuckDB and PostGIS including 12 spatial lookups and the March DST boundary. The full-precision geometry removed the measured anchor discrepancy.

- Added [verified local contributions](MODEL_CARD.md#local-forecast-explanations) for the Poisson GLM, LightGBM and XGBoost. Regenerated all 6,813,804 native estimates from the release. Every value matched at stored precision and 9,216 sampled explanations passed the additivity check. The endpoint accepts the selected zone, model, issue and horizon.

- Integrated the local explanation with **Forecast**. Select one zone, request the decomposition and expand or download the full signed list. Four forecast and mobility browser scenarios passed, including a switch between explanation methods.

- Added typed chat state, local date parsing and place resolution against the actual zone metadata. All ten brief examples reached their intended analytical intent in development tests. Covered misleading origin-to-destination requests, ambiguous names, date boundaries, fleet increments and unsupported quantities. Offline parser and SQL suite passed 101 tests. The separate warehouse integration was deselected by environment.

- Connected the history, comparison, hotspot, spatial lookup, map and neighbourhood brief tools. Seven direct execution tests passed against the shipped panel, including separate Brooklyn and Queens calendar checks, coverage failure, both Gi* tails, empty geography and a four-query report.

- Linked forecast totals, zone intervals, local explanations and simulated placement. Eleven tests passed across four forecast families, two explanation methods and whole or incremental fleet scenarios. Reconstructed all placements from returned movements and checked the residual targets independently.

- Connected the directional street graph, mapped AHP/TOPSIS shortlist, existing hospital and other profile access, and ACS population tools. The four place scenarios passed, covering time versus distance, snapped points, warehouse exclusions, insufficient candidates, unsupported land and resident sums at two thresholds. The application can reuse the same cached network.

- Built native-grid [zonal imagery summaries](docs/IMAGERY.md#what-changed-inside-the-taxi-zones). Every 2018–2023 model and reference transition reconciles with the regional study. Three tests passed including regeneration and an independent cell-centre audit. Only 224 zones have some comparable labels and the vegetation estimates disagree in sign over their matched area.

- Integrated imagery and retrospective pickup reviews. Twenty-one checks passed, including June and July queue reconciliation with the existing application, travel-independent pickup selection, matched spectral means and refusal outside the scene. The review API and the conversation can share one verified detector catalog.

- Indexed 23 method notes plus 263 zone records with a fitted 64-dimensional latent semantic model. Seventeen checks passed. All six NumPy and Qdrant comparisons had identical top three results and score differences below 1e-5. An altered passage was excluded before fitting. [Retrieval details](docs/COPILOT.md#retrieval).

- Started an authenticated llama.cpp process on loopback using verified Apache-2.0 Qwen weights, without a remote provider. Twenty-six provider contract checks passed. The initial raw model was unreliable at 7/16 on the development prompts. Logged all proposals separately from analytics.

- Completed the grounded orchestrator. Fifteen example questions, including the ten in the brief, now execute through retrieval and analytical tools. The combined engine, provider and planner suite passed 131 checks. Four [local development trials](EXPERIMENTS.md#local-tool-planner-development) kept every incorrect proposal. The numbered variant scored 9/16. Deterministic mode takes precedence. No model-supplied SQL, data or raw answers.

- Exposed stateless Copilot JSON, context and portable HTML at `/api/v1/copilot`. The report uses the same analytical result and includes a chart, scope, receipt and query evidence with no executable scripts. Thirty-seven API, role, HTML and regression checks passed. Existing street, site and anomaly endpoints can share data with Copilot.

- Added a Copilot console to the desktop and mobile layouts. Linked selection, maps, tract fields, imagery, follow-ups and evidence downloads passed three Chrome tests. A role filter restricts suggested actions. Corrected cancel behavior and scope retention. A later [test set](benchmarks/copilot/questions.jsonl) fixes 88 previously unused requests before any scoring.
- [Offline evaluation](reports/copilot-frozen-offline.json) at the [first freeze](reports/copilot-freeze.json) completed all 88 requests. The first SQL instrument retained mutable references. Copying raw rows before analytical postprocessing corrected two false alarms. All 47 SQL executions matched independent calculations. Two requested SQL tasks still failed end to end. The assistant returned one unsupported substantive answer (refused rides). Preserve these results and run the same cases under the two optional configurations before any planner revisions.

- Completed [three measured configurations](BENCHMARKS.md#geomind-copilot) on one locked question set. PostGIS with Qdrant matched offline grading on all 88 cases. All 26 warehouse integration checks passed. The local Qwen trial added a correct answer on one phrasing with more latency. It selected only 40 of 81 proposed labels correctly, so deterministic mode remains the default. Subsequent changes will be graded explicitly as development work.

- Completed phase 16. Strengthened the pickup availability guard, domain vocabulary, number handling, and named definitions. Added tests with alternate phrasings. The Copilot suites passed 259 checks with the warehouse pair separately verified. [Development reruns](BENCHMARKS.md#development-regression) passed all available numeric and SQL tasks in three modes and withheld unsupported results. The unavailable final STGCN prediction remains a documented refusal.

## Phase 17 · Historical streams

- Implemented a versioned event envelope and the transactional SQLite transport and sink. Twelve tests passed for the eight payload types, delayed release, partitioned checkpoints, event-time aggregation, restart, late events, duplicates, transient failures and fingerprint-only quarantine. Validated the June silver file schema and UTC range before adding the pickup source.

- Verified an issue-time archive across TLC releases, interval forecasts, lagged anomaly reviews, weather, road observations, missing sensors and a separately labelled simulated shuttle. Released taxi counts and arrivals end a full quarter before issue. The replay test replaced every later count and confirmed an unchanged frame. All 19 stream tests passed with the real Kafka integration enabled.

- Reconciled two full-day [streaming trials](BENCHMARKS.md#historical-stream-ingestion) on 121,633 authentic June pickups. The local and broker transports matched every gold cell. Separate CLI publication at 360x delivered and consumed 1,214 mixed events across two release times and two Kafka partitions without retries.

- Added the as-of HTTP API and authenticated WebSocket with pause, resume, speed changes, fractional progress, seek, reconnect, per-session clocks, command bounds and Prometheus counters. The combined API and stream suite passed 32 checks. The broker-specific test was already verified in the separate 24-test run.

- Published the [interactive replay](docs/STREAMING.md#try-it-in-the-dashboard), with forecast and release windows, individual prediction bounds, a visibly simulated shuttle, delayed rain, link coverage and exports. Desktop and phone Chromium tests passed. The production client can run the release player with the checked-in bundle alone.

- Verified Spark 3.5.8, Temurin 17.0.21.1 and the Sedona 1.9.1 shaded SQL extension in local two-thread mode. All 263 WGS84 representative points were covered by their exact polygons. Prepared the independent GEOS assignment baseline for 69,665 OSM elements, retaining 3,184 unmatched records. Both source and edge-case tests passed.

- Completed the optional [Spark and Sedona audit](pipelines/spark/README.md) under WSL2. The independent SQL calculations matched all six months of pickup counts and every OSM point assignment, including unmatched elements. Published timings and source digests. No cluster was provisioned.

- Built the [PostGIS reporting marts](pipelines/dbt/README.md) using a dedicated restricted reporting login. Four models and 16 data tests succeeded twice. The first incremental table held 49,664 zone-days across full and development versions, the repeat inserted zero rows. [Sanitized report](reports/dbt-results.json).

- Completed the [Airflow verification workflow](pipelines/airflow/README.md) on both NYC releases. The full bundle yielded 18,168,829 forecast values across 24 model and horizon checks. The 58-zone build yielded 700,176 across 18 checks. Both wrote receipts after checking the source again. This closes the local pipeline verification phase.

## Phase 18 · Model lifecycle

- Locked the optional MLflow and Evidently dependencies and [rollout protocol](benchmarks/lifecycle/PROTOCOL.md) before fitting either operational candidate. The published app benchmark remains separate.

- Added content-addressed native LightGBM packages and independent readiness calculation. Five tests passed on small synthetic panels, including an underfit rejection, altered held-out labels, corrupt bytes, invalid intervals and changed readiness observations. These fixture results are separate from the two planned citywide fits.

- The real [60-minute rehearsal](models/operations/README.md) logged both fits in MLflow 3.19, registered native artifacts, validated fresh scores four times and verified both aliases after activation, promotion, rollback and restoration. A complete Parquet export and 25,511 one-issue outputs agreed with the original point forecasts and both bounds. Added a [full parity check](scripts/check_rollout.py) and a fixed drift comparison protocol.

- Connected the local catalog to the read-only forecast routes. A diagnostic run confirmed all three API scenarios with the locked tracking environment and a separate test reconciled zone aggregates to citywide losses. Added the weekly spatial breakdown for a fresh monitoring run.

- Completed Phase 18 with the [registry](docs/screens/registry.png) and [monitoring map](docs/screens/monitoring.png). Both Chrome tests passed again after adjusting the map to follow the selected zone. The full-data rerun matched every earlier metric and added five spatial slices with 263 zones each.

## Phase 19 · Services, deployment and hardware

- Locked the service dependencies separately. Checked the Linux packages against signed upstream repository indexes before extracting the local Redis and Docker binaries in the dedicated runtime. Redis 8.12.2 ran with authentication on loopback and a disposable in-memory database. All seven queue and local storage checks passed with SQLite and Redis. The Docker client, daemon binary, Compose v5.8.1 and Buildx v0.39.1 reported their versions. Container startup still requires separate validation.

- Added [analytical jobs](docs/JOBS.md), recovery on API restart, a separate worker and digest-verified downloads. Verified a local Redis worker against five dispatch policies and a SeaweedFS 4.59 S3 round trip against 96 issues in three synchronous batches. Docker 29.10.2 also ran an isolated Alpine test and created a private bridge in the dedicated runtime.

- Added a compact PostGIS path for offline deployments. The first fresh-database test caught a shortened manifest identifier in a full SHA-256 field. After correction, checks passed on both an empty database and the existing warehouse. Each exposed 47,866 NYC zone-days and 20,254,960 pickups once.

- Added bounded historical frame caching and conditional requests. Eighteen checks passed with two service-dependent skips. Coverage includes concurrent eviction, isolation of releases, model changes, viewer access, invalid queries and unavailable forecasts. The benchmark now counts observed cache hits.

- Added [HTTP telemetry](docs/OPERATIONS.md#request-telemetry), OpenAPI bearer support and worker metrics. A loopback collector received real OTLP spans for a successful spatial query and an invalid body. Corrected nested FastAPI route templates to preserve the version prefix in logs and metrics.

- Connected the [Reports console](docs/screens/jobs.png) to the worker. Operators can submit studies, monitor active jobs, cancel publication, retry failures and download verified results. The dashboard reads eligibility dates and the deployed horizon from the API.

- Locked the isolated Linux CUDA environment and [hardware comparison protocol](pipelines/gpu/PROTOCOL.md) before measurement. Keep complete outputs and absolute error checks even when a timing comparison is disqualified. The portable app continues to use the CPU environment.

- Built a hash-checked [benchmark input path](pipelines/gpu/sources.py) and host/device memory sampler. Three input checks verified complete histories, the one-quarter reporting gap under label perturbation, normalized features, repeatable node samples and alignment of all 40 site points to the road graph. These are CPU-side preparation checks.

- Added [isolated benchmark workers](pipelines/gpu/README.md) for six tasks with five repeated trials, transfer timing, adaptive size selection for closest-site kernels, process and device memory observations, equality gates and separate fallback status. Seven input and comparison tests passed. A preliminary Windows check exercised all six primary CPU paths. It flagged the optional Polars baseline as absent before installation.

- Retested Windows with all eight CPU paths, including Polars and BallTree, in the small automatic benchmark. Zero failed checks. Six CUDA paths were unavailable there. [Compose](infra/containers/README.md) now packages the frontend, API, PostGIS, object store, queue, worker and tracking UI. The [deployment check](scripts/check_stack.py) passed end to end on the single-process Windows path.

- [PostGIS recovery](infra/containers/README.md#back-up-and-rehearse-recovery) verified through the Compose warehouse. Migrations 001–004 and seeding succeeded on a clean database. A separate database restored from a custom archive reproduced the restricted daily and geometry views [byte for byte](reports/compose-restore.json).

- Integrated a [local monitoring profile](infra/monitoring/README.md), worker completion timestamps and a distinct metrics credential. The collector path needs no job access. Added checks for the stored alerts, dashboard queries and correlation between an HTTP request and an exported trace.

- [GCP infrastructure](infra/gcp/README.md) includes protected storage, BigQuery GIS, optional Cloud SQL, IAM-restricted Cloud Run, Pub/Sub, GKE, Cloud Monitoring and a manual training job specification. Six mock-provider plans passed. No live cloud calls were required to validate plans.

- The tracking container imported both historical releases on startup. A repeat fetched each model and card, verified both pairs and created zero duplicates. The server's REST search rejected an omitted page size. The live retry with an explicit limit returned both expected validation scores and source revisions.

- A local 120-round [candidate run](reports/candidate-local.json) reproduced the active model and its card byte for byte with no deployment. The [BigQuery import bundle](reports/bigquery-bundle.json) reconciled 47,866 local zone-days and 263 polygons to 20,254,960 pickups. Nine training and export tests passed. No data was uploaded.

- Added isolated Compose profiles for Kafka, Spark/Sedona, a manual Airflow verification run and a CUDA benchmark worker. The [rendered configuration audit](scripts/check_compose.py) checked 17 services, ten in the default stack, and eight profiles. Two tests reject unsafe changes. Configuration checks alone do not exercise the optional images.

- The Compose Kafka 4.3.0 broker served the live recovery test. All 24 streaming tests passed in 17.47 seconds. The [Kubernetes validator](infra/kubernetes/README.md) also accepted six local objects against the pinned v1.38.0 schema and rejected release mode without a real image digest. No cluster was contacted.

- Extended the simulator with [facility additions](docs/SITES.md#comparing-facilities-with-the-mapped-network), independent city and borough coverage reconciliation, overlap accounting, user-entered prices and a matched slowdown test. Twelve site and expansion checks passed, including CLI and HTTP agreement on 9,880 candidate trios.

- The [simulator](docs/screens/expansion.png) now includes all three facility types, tract-level before and after maps and a road closure test that recomputes both routes from matching endpoints. A rapid type change on a phone exposed a busy solver. A short debounce and bounded server-directed retries prevent obsolete results from replacing the new selection. Eleven browser interactions passed on the second run.

- Ran the [six-workload CUDA study](BENCHMARKS.md#accelerator-study) using a GTX 1650 in the separate runtime. All 210 warm measurements were captured. The strict run failed the registered 8,192-row XGBoost consistency check. The audit regenerated every input, verified 42 outputs and repeated all 30 comparisons, keeping the exclusion. Nineteen CPU tests passed.

- Added two authenticated hardware study reads. The API recomputes eligibility and ratios from the recorded timings and checks the full audit before serving a download. All 33 focused checks passed including rejection of altered, missing and incomplete evidence.

- Added the Model Lab [Hardware view](docs/screens/hardware.png) with CPU-only and CPU–CUDA timing comparisons, selectable input sizes and warm trials, first calls, phase timings, memory, tuning and quality gates. Chrome verified the underlying JSON digest and the exclusion. A phone retry test initially selected the framework's empty route announcement. Scoping it to the panel fixed the assertion and both checks passed.

- Ran all ten [default Compose services](reports/compose-smoke.json) together. The March PostGIS query matched 122,966 archived pickups for zone 230, the completed worker artifact matched direct inference, two WebSocket frames arrived, and both MLflow imports retained provenance. A second network test sent a fresh four-issue forecast through Redis and S3. It completed in one attempt.
- [Local monitoring](reports/monitoring-stack.json) ran with the tracking server stopped. Submitted replay, cache and worker requests. Initially five of eight Grafana queries returned finite values. After two more scrapes all eight returned finite observations. Both Prometheus targets were up, four rules were present and a fresh Jaeger trace matched the HTTP request. Twenty stack verification tests passed.

- Refined the [expansion map](docs/screens/expansion.png) to keep place labels clear of each other, draw them above the tract shading and distinguish zero gain from zero coverage. All 18 destinations fit in the desktop rail at 1,366 × 812. Seven browser checks passed including shorter-screen navigation and phone interaction.

- [Rebuilt the complete origin-destination matrix](docs/MOBILITY.md) from six verified monthly partitions. All 12,624 time-block and origin counts and 69,169 directed pairs matched. The 58-zone demonstration reconciles trips outside its extent separately. Ten build and integrity checks and 33 API and deployment checks passed. Added historical filters, complete CSV, time profiles, airport counts and distance distributions.

- Verified the [Compose role overlay](reports/compose-auth.json). Anonymous analysis returned 401 and unauthenticated replay closed with 4401. A viewer replayed two frames but could not manage jobs. nginx has no metrics route. On the internal API only the collector of the three tested identities could read metrics, and its token failed on analysis. A mistaken public 403 expectation was corrected to 404. Twenty focused tests passed.

- Added [mobility patterns](docs/screens/patterns.png), [flow selection](docs/screens/flows.png) and [optional 3D arcs](docs/screens/arcs.png) to the web console. The two NYC airports produced 172,219 weekend evening pickups, 166,446 with valid mapped pairs. A 138-row Manhattan export summed to the same 98,065 as the matrix and header JSON. Six browser checks passed, including changed origin search, phone retry and WebGL fallback.

- Isolated intermittent 3D shutdown stalls to releasing the native graphics context. Reusing one base map reduced four observed transitions to 252–366 ms. Verified a single remaining canvas on both Intel graphics and SwiftShader. Documented the isolated [browser runs](TEST_REPORT.md#journey-flows), including a timeout in the earlier shared process.

- Implemented the [time-window and place APIs](docs/EXPLORER.md). All 69,665 OSM elements reconcile separately at resolutions 7, 8 and 9. Assigning a zone at the center of a level-9 cell would change 9,898 labels. The service uses original element positions before aggregation. Ran 43 API checks, including missing bins, zero counts, daylight saving, filtering, pagination, unavailable source and archive verification.

- Added [projected kernel density maps](docs/EXPLORER.md#mapped-place-intensity) for the 21 observed OSM categories. The live server retained the mass of all 104 hospital elements at each bandwidth. Maximum displayed rates were 7.58, 3.00 and 1.06 elements per km² at 250, 500 and 1,000 m. Verified footprint, projected units, north-up preview, boundary padding, null map, source credit and three layers of filtering. All 29 map checks and Python type checks passed.

- Published [Explorer layers](docs/EXPLORER.md#in-the-console) for custom time windows, occupied H3 cells, zoomable place clusters, projected heatmaps and four Census measures. Checked nine browser interactions on desktop and phone layouts. The first screenshot exposed over-shaded streets in the place detail. Opening a cell now dims the surrounding grid, marks the selected element and keeps its source link visible.

- Inspected all [12 monthly TLC comparison footers](reports/service-preflight.json) before the extended scan. Downloaded and verified all six Green files. Added a [bounded remote reader](geomind/ingestion/ranged.py) that reuses the local schema check and verifies status, offsets, ETags, length and SHA-256. Its real January Green scan reproduced the archived file digest and all 56,551 rows. Passed eleven ingestion and lake tests, including partial content, retries, source change and multi-group reconstruction.

### Cross-service pickup audit · monthly partitions

- Added resumable, source-pinned Yellow, Green and high-volume for-hire vehicle pickup counts. The reader verifies offline inputs or the entire remote object before publishing a partition. Cached counts have their own checksum, row reconciliation and source checks.
- Nine focused tests passed for range semantics, nulls, unknown zones, date boundaries, repeated hours, the spring gap, retained coincident pickups and corrupted files. The real January–June Yellow and Green inputs passed monthly reconciliation. The full high-volume scan is in progress.

- Published and reloaded a separate January release for the development profile. The 58 selected zones contain 2,840,334 Yellow, 33,079 Green and 8,541,481 high-volume for-hire pickup records. Another 11,121,684 mapped high-volume records are outside the selection. Release `ae36b5db1b76967f` passed the hourly checks. The joint unit and real-data run passed 21 tests and mypy on 207 modules.

- Published January–June cross-service archive `767579a94dd8a17d`. All 18 files reconcile. The 12 additional schemas match the inspected footers. An independent, source-pinned publication from cached counts reproduced both the manifest and the counts byte for byte. See the quality report for the audit of 141,536,568 source rows.

- Added the Services tab under Mobility. One calendar follows the user across the three retrospective views. Verified one-click service switching, two thematic scales, linked charts, selected-zone totals, borough and airport selection, CSV, JSON and failed-download feedback in Chrome. The initial mobile locator also targeted Next's route announcer. Narrowing it to the panel verified the actual alert. Both new tests passed on rerun. Both existing Patterns and Flows tests also passed.

- Preflighted five additional city catalogs and projected exports. Verified record units, actual bounds, coordinate availability, ID duplication, update dates and terms. Permit data supports borough-level comparisons. Parking and facility inventories are newer than the historical replay.

- Implemented `geomind data civic` for two historical archives and three inventories with content-addressed CSVs, separate count queries and source update checks. Eleven ingestion tests passed, including upstream changes and truncated extracts. The real January–June police extract has 45,568 distinct report IDs. 2,719 lack coordinates.

- Built five aggregate civic layers from 237,388 source records. `geomind data process-civic --bundle data/sample/nyc` produced `5a89b523d3c3e66c`. The 19 construction and ingestion tests include an independent real-data rebuild. Corrected two NumPy argument types and reran the tests with mypy across 211 modules. See the [reconciliation](DATA_QUALITY_REPORT.md#nyc-civic-layers) for unplaced records and non-additive permit counts.

- The new Civic tab keeps month-based reports separate from dated inventories and draws only borough-level permit labels. The first desktop test used an exact HTML label containing nested options. Targeting the accessible combobox name resolved it. After refining mapped extents and the distinction between permit IDs and start records, the production build and all ten Civic, Explorer, Services and Patterns checks passed on Chrome in 42.4 seconds.

- Added GitHub Actions verification for pushes, pull requests and manually triggered checks. The workflow pins five upstream actions to reviewed release SHAs, checks the lock, lint and types, measures backend line coverage, then exercises the offline dashboard, browser suite and HTTP/WebSocket release checks. Licensed raw extracts and service-specific trials remain separate. Actionlint 1.7.12 accepted the workflow locally. Hosted results are tracked independently.

- Audited the five local test environments at `5d2db72`. All 810 distinct Python cases executed, including each of the 16 baseline skips. [The matrix](reports/test-matrix.json) records case fingerprints, input checksums and line coverage. The first hosted browser run found a throttled queue refresh. Commit `fcb3486` preserves the receipt immediately and retries reads after a server-specified delay. Added a regression test that counts writes and verifies the delay.

- GitHub Actions [passed](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52158612617) after the browser fix. Added a manually gated release workflow and checked its isolated candidate, stateless image and Compose probes on local Docker. A resource error during the first WSL launch required restarting the API. The full retry passed. No publication or cloud deployment occurred. Added an end-to-end park calculation on synthetic OSM and GeoParquet inputs.

- Published source register `ad5680422434f384`. Verified 226 stored objects and six full-file stream receipts. Linked the accepted and excluded counts for each Yellow pickup month to the exact receipt. Added provider and field search, category and checksum filters, paging, local copy and JSON export. See [source definitions and commands](DATA_SOURCES.md#searchable-source-register).

- Preregistered experiment 4 before computing comparative scores. Resolution 9 minimized May log loss and improved on 7 by 0.13158 nats per report across 7,493 mapped June reports. Resolution 10 had higher top-decile capture and lower robustness to unseen cells. Both the CLI reconstruction and the daily-sum interval reproduced. Added the [study panel](docs/screens/location-scale.png), [model card](models/location-scale/README.md), [protocol](EXPERIMENTS.md#experiment-4--spatial-resolution-of-a-location-model) and [evidence](reports/location-scale.json).
- [Settings](docs/EXPLORER.md#workspace-settings-and-privacy) saves map and timeline defaults separately from bookmarks and credentials. All eleven desktop and phone release checks passed after normalizing the order of preference values for the reset confirmation. An unavailable clipboard or blocked storage leaves the map usable.
- Added a separate Python 3.13 environment for Locust and a four-path bounded load mix with semantic checks and SHA-256 verification. The client runs against an isolated loopback process with no active workers. Three contract tests rejected malformed bodies, incomplete latency vectors and unsupported addresses.
- The full local Locust trial passed 2,600 response checks. The eight-client P95s were 18.095 ms for cached summaries and 26.603 ms for polygon intersections. The [receipt](reports/locust.json) includes individual response times, code hashes, build reference and environment. The isolated test server was stopped after verification.

- Exported [39 PostGIS relations](database/SCHEMA.md) from the migrated local instance in a read-only transaction. Checked 45 foreign keys across 11 rendered diagrams and documented the compact and full loaders. All five initial offline and live checks passed. The release inventory has a [separate reader guide](DATA_DICTIONARY.md).

- Verified [the 100-file analytical sample](docs/FILES.md). Reconciled the Yellow hourly series and both complete movement counts with the primary panel, including tests of all valid forward-window lengths. Eight dictionary tests passed. [The guide](DATA_DICTIONARY.md) covers source fields, units, geography, missing values, forecast alignment, and downstream simulations.

- Rendered the [build, service, decision sequence and service isolation diagrams](ARCHITECTURE.md) in local Chrome. Replaced the single wide chain with four smaller diagrams and cross-referenced the actual schema and release checks.

- Documented 84 HTTP operations in the OpenAPI schema, including minimum access and working NYC requests. Checked all 84 through FastAPI with the documented roles. The three dynamic job URLs used an isolated submission, cancellation, retry, worker execution and real result. The first test caught three missing descriptions. All seven targeted checks passed after correction, with the optional trace exporter skipped in the base environment.

- Shipped the [offline API reference](docs/API.md) with same-origin assets, editable OpenAPI inputs, permission labels, response previews, original downloads and an in-memory key. Both API contract tests and three browser checks passed. The phone view fit at 390 px and all off-origin requests were blocked during testing. Ran the documented Python example against the local service.

- Added `geomind db audit` and ran the [read-only release check](reports/schema-audit.json). All 34 parent tables, 166 columns, 45 parent foreign keys and 263 zone geometries passed. Compared 47,866 compact/full zone-days and 1,798 development zone-days against separate local inputs. Verified the reader can select exactly the two permitted relations in `geo`. Tests also removed a parent key and altered a field type in memory, catching both changes without DDL. All 13 checks passed without warnings after updating SQLAlchemy result handling.

- The [terminal workflows](docs/CLI.md) now support native forecast recomputation from the packaged weights without any training directory. Local fits keep an explicit source and cannot fall back after an error. Added bounded `geomind replay` JSON Lines with optional pacing. Windows ran two issues at 60× and all 23 terminal/stream checks passed after comparing offset-aware instants. Static types passed for 221 Python source files. The 17-service Compose configuration passed under WSL.

- Reanalyzed the existing 1,800 policy outcomes for a contribution-margin sensitivity study. Kept all 360 request streams paired and resampled three-day blocks. Reconciled the means and all 35 assumed-margin comparisons using a second implementation. The [results](reports/fleet-economics.json) include service, cost, distance and paired intervals. The point versus historical crossover was withheld because of sign changes.

- Reproduced [nine decision cases](docs/CASES.md) twice from editable inputs. Verified all five policies per fleet scenario, a direction-specific detour and site coverage at two speeds. Aligned the CLI heavy-rain case to the dashboard's 20% volume and 40% time increases. Seven integration checks passed and the new assumptions are asserted explicitly.

- Published a [technical study](docs/reports/GeoMind-Technical.md) for all eight questions and an [executive decision brief](docs/reports/GeoMind-Executive.md). Built both PDF and Markdown editions from the archived results. Reviewed all 17 pages, corrected three rounding differences in the narrative and checked reproduction with the isolated print dependencies.
- Reconciled 902 distinct passing Python cases on five Windows environments. All 19 optional cases ran against their corresponding services. The backend reached 95.59% coverage. The matching [Ubuntu job](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52168330625) passed 876 Python tests and 59 browser flows. Added tracked-link and paper verification to continuous integration.

- Kept the five-second first-load observation and extended browser measurements to three Chrome processes per build. Loading 15 panels on demand reduced decoded overview scripts from 808,516 to 591,638 bytes. The separate scenarios do not establish a speedup. The targeted [startup check](reports/startup-split.json) recorded a 2,001 ms p95 with one of 30 navigations over three seconds. The production [capture](reports/browser.json) reached 147 ms p95 from zone selection to idle data.

- Both service images and the combined image built from the dashboard at `93a6bdf`. A [disconnected container](reports/staging.json) served the application and retrained the same release without cloud resources. The standard stack retrieved a cached job. An [isolated queue with roles](reports/compose-auth.json) then proved a fresh worker could produce the same digest in one attempt. Both Compose stop commands returned successfully. Later rehearsals also check the exit code of each container.
- A default installation with 73 packages and no extras passed the [base verification](reports/base-smoke.json). Split the server check into explicit LightGBM-only and research modes after observing a 503 for missing optional XGBoost on that installation. Added a CI trial using runtime dependencies only, with browser rehearsal and report recreation.

- The video review exposed a real layout issue. On a 1600 × 900 recording the scenario type controls obscured the result heading and report button after an automatic scroll. A browser test reproduced the failure. Reserving room for the sticky controls and positioning them below mobile navigation fixed it. All five fleet flows passed locally, including direct click-target checks at desktop, tablet and phone sizes.

- Recorded a [68-second browser demonstration](docs/demo/GeoMind-Walkthrough.mp4?raw=true) of a 20% fleet reduction. The exported JSON regenerated its exact HTML on the default installation. Tested the [offline review](docs/demo/index.html) across four viewport widths. The full local production browser suite passed 62 of 62 checks in 4.1 minutes. The [simulator screenshot](docs/screens/simulator.png) uses the same five strategies and 1,200-car scenario as the video.

- Verified [the updated application on Ubuntu](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52174664666). The runtime-only rehearsal succeeded, the expanded job passed 876 Python and 62 Chromium checks, and the default Windows installation separately passed 824 Python checks. Added reproducible [packaging](scripts/demo_package.py) with full report comparison, recording checks and an offline archive. Repeat builds matched. Four damaged input trials failed as expected.

- Investigated exit 137 from the MLflow parent on a constrained WSL host. The web server had already shut down and Docker recorded no OOM kill. With a 60-second window the separate stop check took 16 seconds and exited zero. Set a one-minute grace period on the tracking service to match the worker.

- Staged the updated API and dashboard images and re-ran the isolated training and prediction checks. The active model release matched the retrained candidate. Seven services became healthy, three setup jobs exited successfully, and the standalone, default Compose and two authenticated jobs had an identical result digest.
- The first authenticated stop exposed slow Python teardown in the API. Extended the shutdown window there too. Both effective Compose models passed the audit, which detected six deliberately omitted settings. A second fresh authenticated job passed and every [final exit code](reports/compose-auth.json) was zero. The rehearsals remained local. No image was pushed to a registry.

- Retested the extracted review in Chrome. Changed local file links to match observed file handling and preserve the selected strategy. Verified playback and seeking, five strategy choices, both scenario IDs and the two paper links.

### 2026-12-29 · Hosted verification

- [Run #14](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52178406232) passed 876 Python checks and 62 browser flows. The Python report listed 16 skips. Marker selection also omitted ten real-data checks.
- Split the [workflow](.github/workflows/verify.yml) into independent browser and Python jobs. Pushes to main keep their own runs. The Python job provisions disposable PostGIS, Redis, S3-compatible storage and Kafka services, restores the [verified study](tests/fixtures/verification/README.md) and runs every marker. An incomplete test report now fails verification.
- [Run #16](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52445821451) executed every case and caught a platform-dependent civic archive digest. Reproduced both release IDs by varying only the ZIP creator marker. Pinned that byte to the original encoding, added a byte-for-byte regression test and reran the location study. Only code hashes and the receipt ID changed.
- [Run #17](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/actions/runs/52446831909) passed all 917 Python tests and 62 browser tests on `83c1af8`. The [case comparison](reports/hosted-verification.json) confirms zero skipped or missing baseline cases. A separate clean Windows checkout passed 103 targeted tests, including the civic rebuild and native imagery check.
