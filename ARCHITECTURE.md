# GeoMind AI architecture

## Decision and boundary

A dispatcher replays a historical New York issue time, compares realized Yellow Taxi pickups with estimates for the following 15, 30 or 60 minutes, and tests how to allocate a finite number of available cars. Every result carries a source, time window and model or scenario identifier. A pickup represents a recorded transaction. Driver supply, unmet requests, trip assignment and counterfactual outcomes require explicit simulation assumptions.

## Build and publish a study

```mermaid
flowchart TD
  T[TLC trips and zones] --> B[(Source hashes and receipts)]
  B --> S[DuckDB monthly checks]
  S --> Q[Row exclusions and quarantine]
  S --> G[Accepted trips and repaired zones]
  G --> W[(Panel, movement pairs and profiles)]
  W --> F[As-of features and training graph]
  F --> M[Train, select and calibrate]
  M --> R[June scoring and replay files]
  W --> P[(Optional PostGIS)]
  W --> V{Release checks}
  R --> V
  V -->|verified| H[(Offline study)]
  V -->|failed| E[Keep previous release]
```

The unit of publication is a dataset version and its compatible geography, forecast and extension manifests. A version is checked before readers rely on it. Read [field and time definitions](DATA_DICTIONARY.md) and [foreign-key diagrams](database/SCHEMA.md) together. The optional warehouse has a compact daily seed path and a separate full panel loader. It is never required for local map navigation.

## Serve an interactive decision

```mermaid
flowchart TD
  Browser[Next.js, MapLibre and deck.gl]
  Browser -->|HTTP and WebSocket| Service[FastAPI access and request limits]
  Service --> Frames[Replay and forecast readers]
  Service --> Planner[Allocation and paired simulation]
  Service --> Tools[Copilot actions]
  Frames --> Files[(Verified release files)]
  Planner --> Files
  Tools --> Files
  Tools -. optional .-> Reader[(PostGIS read views)]
  Service --> Export[Reports and queued work]
  Export --> Results[(Local files or object storage)]
```

Map geometry, fonts and charts can be served from local assets. The single-process service serves the static export and API on one port. The Compose frontend instead proxies the API. The urban, street, environment and image readers open independent releases as needed. Observation times and terms stay attached to each source. Independent sensor and city layers cannot silently enter the demand training set.

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as FastAPI
  participant D as Study
  participant P as Planner
  B->>A: Request issue, zones, horizon, model
  A->>D: Resolve snapshot and valid window
  D-->>A: Observed, point, lower, upper
  A-->>B: Map values and coverage
  B->>A: Submit scenario and seed
  A->>P: Check fleet, costs and feasible moves
  P->>D: Read delayed supply proxy and training flows
  alt Feasible plan
    P->>P: Solve and replay matched requests
    P-->>A: Moves, cost and simulated service
    A-->>B: Compare policies and export
  else Infeasible constraints
    P-->>A: Explanation
    A-->>B: Correct bounds or starting positions
  end
```

FastAPI separates access control from model or tool selection. The assistant cannot grant roles. A local installation with no configured keys gives operator access to loopback clients. In a shared installation, require authentication, isolate credentials and use distinct viewer, operator and scrape keys. See [deployment settings](infra/containers/README.md) and [assistant boundaries](docs/COPILOT.md).

## Optional services and isolation

```mermaid
flowchart TD
  HTTP[HTTP entry point] --> API[API replica]
  API -->|job ID and revision| R[(Redis)]
  R -->|leased work| WK[Worker]
  WK -->|result bytes| S[(S3-compatible bucket)]
  WK -->|commit current lease| R
  API -->|fetch and verify| S
  API -->|aggregates only| PG[(PostGIS)]
  API -. metrics .-> PR[Prometheus]
  PR --> GR[Grafana]
  API -. traces .-> J[Jaeger]
```

A local SQLite queue and filesystem support the same job contract. [The Compose topology](infra/containers/README.md) adds process isolation. An authenticated [stateless image](infra/gcp/README.md) can omit job submission altogether. [MLflow tracking and rollback](docs/OPERATIONS.md), [Kafka event replay](docs/STREAMING.md), [Spark and Sedona](pipelines/spark/README.md), [dbt](pipelines/dbt/README.md), [Airflow](pipelines/airflow/README.md) and [accelerator studies](pipelines/gpu/README.md) run independently of this request path.

### Contracts

1. Connectors stream to a temporary file, validate content and hash before publishing. An acquisition ledger binds source URL, retrieval time, schema, terms and checksum. Refreshes preserve previous bytes. No embedded access keys.
2. Monthly partitions use a bounded DuckDB working set. Normalize vendor-specific columns, separate rejected records, retain duplicate evidence, and audit reconciliation. Preserve observed zero cells only inside known coverage. No interpolation across missing months.
3. Use UTC instants for arithmetic and New York wall time for calendars. Reject impossible or ambiguous local times without offsets and mask affected coverage. Validate and dissolve source polygons by TLC identifier. Use projected metres for local calculations and WGS84 for browser features. No synthetic pickup points.
4. Each issue predicts a forward sum. Feature windows end at the availability cutoff. Fit transformations, seasonal statistics and graph edges on the development prefix only. Use January–April for training, May for validation and interval calibration, and June once for testing. Exclude labels straddling a split. Never tune on June.
5. Version the feature contract, split boundaries, training options, code, seeds, metrics and artifacts. Precompute the historical replay to bound web memory. A small offline sample supports a deterministic local launch. A separate full build downloads and trains.
6. Optimize integral origin-to-destination car movements subject to conservation, reachability, coverage and scenario settings. Score policies on identical event streams. Mark modelled availability, travel and service outcomes in all views.
7. The API validates requests and reads published snapshots. A dashboard uses stable zone IDs to link maps, charts and tables, and makes all comparisons at one issue time. A bounded, read-only tool layer keeps generated text out of the data plane.
8. Start with a single local process and file artifacts. PostGIS is the shared spatial warehouse. Compose adds isolated backing services. Cloud, distributed, LLM and GPU paths require explicit configuration. No paid deployment is part of bootstrapping.

## Validation gates

- Reconcile input, accepted, excluded and quarantined rows. Verify geographic joins, DST, zero/missing, checksum integrity and idempotence.
- Change future counts and check feature invariance. Compare baselines with boosted predictions on a chronologically withheld set. Report errors, sample sizes and interval coverage by group.
- Verify units, travel eligibility, vehicle conservation, capacity and infeasibility. Compare counterfactuals without claiming operational savings.
- Exercise API contracts, desktop and narrow-screen controls, map selection, report export and fresh-install commands. Measure performance under stated conditions. Publish skipped checks separately.

## Storage paths

`data/bronze/<sha256>/<asset>` contains immutable source bytes. A sibling receipt records provenance. `data/manifests/<asset>.json` points at the validated version. `data/silver/zones.parquet` stores EPSG:32618 geometries, interior label points and square kilometres. `geomind data list` prints local receipts.

The DuckDB working set defaults to two threads and a 512 MB engine limit. Monthly silver files isolate reprocessing. An hour lookup transforms valid New York times to UTC. Gold derives profiles from the complete citywide coverage probe, then applies the requested geography. A panel manifest tracks input and output hashes, configuration and row counts. The local command uses a single writer. Stop writers before replacing inputs used by an active training run.

[PostGIS](database/README.md) is optional and loaded from verified files through a single transaction. Monthly UTC partitions on event facts allow partition pruning. DuckDB Spatial provides an independent geometry verification. The offline flow needs neither a database server nor network-installed extensions.

## Spatial methods

Calculations use UTM 18N around NYC. Network approximations use within-zone representative points. Each weights matrix has no diagonal and rows sum to one except zero-degree islands. Global Moran and Geary tests and local Moran use row-standardized weights. Gi* uses binary neighbours including self. Local p values use unconditional permutations across all zones with a fixed seed and separate Benjamini-Hochberg correction by statistic. Islands receive no local significance. Neighbour sensitivity and area aggregation matter for interpretation. A change in areal boundaries changes the estimand (MAUP).

The API reads immutable replay bundles containing timestamped aggregate matrices and compressed WGS84 display layers. Checksums are verified on startup. Matrix offsets refer to real UTC quarter-hours even across clock changes. Simplification is for display and selection. Projected source geometry remains authoritative. Large data stays on the server.

## Browser

The static Next.js export runs behind FastAPI. The client loads local fonts, a compressed Census backdrop and simplified taxi zones. A Web Mercator canvas provides the two-dimensional map. MapLibre adds an optional WebGL mode. Time changes fetch one lightweight frame and a daily series. The app cancels stale requests. A single issue time and ordered zone identifiers drive the chart and CSV. Charts display realized historical outcomes for retrospective comparisons, including later intervals in the day. These outcomes never enter feature construction.

## Forecast contract

For 15-minute index t and horizon h bins, the target sums t through t+h−1. With the default delay, input counts end at t−2. Day and week lags match New York local time and check that the full lagged window is known. Ineligible lags are flagged. Features exclude trip ends and unavailable future weather. The average baseline pools each training zone by local slot and weekend. Fit and normalize only on training. Select on first-half validation MAE. Freeze conformal widths on a later calibration window before evaluating test. Predictions are nonnegative. A seeded uniform sample caps training memory. Test rows are never sampled.

Forecast arrays are float32 time-major matrices in compressed NumPy archives, opened without pickle. The replay service checks snapshot and model identifiers, validates file digests, caches up to eight decompressed model-horizon matrices and returns marginal bounds. A request before the test period gets observations only in history and an explicit 404 from the forecast endpoint. A model that was selected on all of May would not be available for that month.

Fleet arcs connect independent origin supplies to allowed destinations including a stay option. Lower bounds on coverage consume destination demand. The remaining units cross marginal benefit arcs into a common sink. Penalties decline to zero once expected capacity is covered. The unbudgeted flow objective rounds to 0.001 USD. Budgeted plans add a spending constraint with integral variables. Post-solve checks reject violations. The MIP exposes the reported gap. Minimum-cost flow returns the optimum of the discretized problem.

### Decision boundary

POST /api/v1/fleet/allocate accepts a typed scenario. The adapter resolves a published issue time, allocates stock by lagged drop-offs or validates manual stock, and computes constrained flows. It never passes realized pickups to the solver. POST /api/v1/simulation/compare creates one seeded request tape **after** defining the issue-time inputs. Each feasible policy uses the same events. A min-heap per zone enforces vehicle release times, including empty repositioning. If a fixed current fleet violates coverage, stay-put is explicitly excluded. A positive service duration prevents a car serving simultaneous requests twice.

The objective charges for empty distance and time, and for uncovered expected pickups under a per-car capacity proxy. Risk adjustment interpolates between the point and upper bound. This is a heuristic for the decision target, not a probabilistic guarantee. The event engine instead models travel and service time. A good proxy objective need not maximize actual simulated service. The API distinguishes both quantities.

### Publication

A report request contains the replay coordinates, selected zone IDs, model choice and optional citywide scenario. The server recomputes values, retains the original file hashes and distinguishes marginal zone bounds from aggregate totals. Content IDs exclude runtime measurements. JSON can be passed to the CLI to verify a replay and regenerate the HTML copy. The HTML includes no remote assets or executable code.

### Typed graph input

Run `geomind spatial build-graph --profile full` after processing. Checksum the zone layer and contributing training partitions. Build a queen graph from projected intersections, an inverse-distance graph within 6 km, separately normalized directed incoming and outgoing matrices and eight incoming graphs by local six-hour band and weekend. Flows exclude self trips and require completion before validation minus the reporting lag. Each row reads its neighbours' columns. Retain eight strong edges per non-geometric flow row by default, break ties in stable zone order and keep islands empty. Geography and time band are known at issue time. Full-study descriptive maps and OD summaries are outside this path.

Optional deep models use the [PyG base installation](https://pytorch-geometric.readthedocs.io/en/latest/install/installation.html) and [uv explicit CPU wheel index](https://docs.astral.sh/uv/guides/integration/pytorch/). Install with `uv sync --locked --extra deep`. Combine extras in a single sync to retain them.

### Neural challengers

All challengers receive eight complete lagged pickup and arrival bins, aligned day and week histories, prior daily and weekly totals, coordinates, area, airport indicator, calendar encodings and learned node identities. The separate target reader sums 1, 2 and 4 future quarters. The seasonal skip is a fixed blend of extrapolated recent activity (40%), previous local day (20%) and previous local week (40%). For a nonexistent or ambiguous seasonal timestamp, use elapsed day lags. A positive multiplicative residual with a small prior floor keeps predictions nonnegative.

The custom spatiotemporal model uses residual, gated, dilated causal convolutions and a PyG DenseGraphConv message layer. It learns a softmax mixture of four static supports and an issue-band-specific flow matrix. The identity variant keeps the trainable matrix shapes and removes cross-zone messages. Other encoders implement GCN, masked graph attention, a bidirectional one-step diffusion GRU, LSTM, GRU, TCN, a generic three-block backcast model and a reduced temporal fusion model with variable selection, gated residuals and horizon queries over past memory. These compact variants are described by the source, not exact reproductions of published scores. Export uses Safetensors for parameters and separately verified graph, config and weather fingerprints.

### Street engine

The ODbL road database has its own distribution directory, checksum manifest and data lineage. A streaming state extract produces ordered E7 coordinates, way direction and access tags, tagged amenities, building summaries and simple via-node restrictions. Split at intersections. Index each physical shape once with signed references for forward and reverse. A directed edge is the search state so a turn can depend on its predecessor. All algorithms use positive distances on a sphere or assumed per-class travel times. A* uses the great-circle lower bound divided by the highest modeled speed for time. Reverse search excludes the meeting edge's cost to count it once. Never infer streets from taxi zone identifiers. Mutations to closures and delays apply only to the submitted scenario.

The [routing service](docs/ROUTING.md) uses a sparse edge-transition matrix with one virtual departure per junction. Turn constraints survive both single-trip and many-destination searches. Hold one origin tree at a time, retain just the selected legs, then pass those integer matrices to the solver. Check each route independently of OR-Tools before choosing among candidates. An API process admits one active street job at a time. The CLI and HTTP service share the same schemas and network loader.

### Independent road observations

NYC DOT archives → daily validated speed and travel-time Parquet → fixed link × 15-minute array, per-window observation count, link catalog, proximity operator and manifest. A separate branch transforms recorder points and sampled counts into Parquet. The two sources use different identifiers and time support. No taxi zone trip supplies a road speed. Proximity considers endpoints within 600 metres, up to four neighbours before symmetrization, exponential decay with a 350 m scale and row normalization. There are 137 undirected pairs and one isolated link. A proximity edge alone is insufficient evidence of travel direction or a legal turn.

The traffic UI reads verified link, recorder and replay files on demand. An optional crosswalk in the separately attributed OSM directory binds a graph ID and a sensor archive ID. Each historical directions request copies its own time costs and applies completed-quarter slowdowns only to covered edges. Nearby links in the learning graph do not establish an OSM match.

### Census support

The five-year source tables and group definitions are registered separately. Silver stores raw boundaries and paired estimates and margins in GeoParquet. Gold stores land-only geometry, one row per tract–zone intersection with the area weight, and additive zone estimates. Sampling uncertainty and spatial allocation assumptions are distinct. Neither operation moves taxi pickups off their native zones.

The [site pipeline](docs/SITES.md) keeps separately attributed Census and street archives, linked by a content fingerprint. The directed inbound and outbound cost matrices share one 400 m tract-fragment support. Runtime decisions can change weights, thresholds or eligible sites without recomputing the road graph.

**Land use** · The pinned PLUTO importer reads a nine-column projection in bounded batches. A second pass verifies the digest and queries projected radius neighbours in each batch, emitting aggregate evidence per junction. Warehouse eligibility applies before normalizing scores, generating coverage layers or selecting facility sets. The site service checks compatible Census and site releases and keeps immutable travel matrices in process.

The browser requests tract land once per mounted study and pairs its ordered geometry with scalar arrays. Cached projected paths and viewport culling keep 2,324 polygons out of the DOM. A keyed request hook cancels superseded submissions, invalidates old results during input changes and suppresses export until the new analysis is ready. The API repeats candidate and feasibility checks independently of browser controls.

**Raster inputs** · Check the reviewed list of STAC hosts, item IDs, CRS, nominal sizes, dates, band encodings and label dictionary. Acquire public item documents verbatim. Read only the native cloud-optimized GeoTIFF windows intersecting the study. The immutable window contains the original sample integers on the original grid, losslessly re-encoded in GeoTIFF. Verify the native array hash on write and the object digest on read. Keep original transform, pixel offsets, source checksum when published, and the local digest separately. Rasterio stays in the optional raster environment.

Optical processing reads bounded slabs. A common source mask selects the full spectrum, records the supplying date and keeps undefined ratios separate. Annual map categories use exact 2 × 2 grid nesting. Thermal fields use a separate 30 m grid with nearest-cell QA. Each output is atomically replaced and the set receives a hash-checked manifest. [Layer definitions](docs/IMAGERY.md).

For geographic validation, assign both years of every pixel to the same core before scaling. Keep entire training, validation and test cores apart with 64 excluded cells between them. Fit the feature transformer on the training cores. A shared evaluator accumulates class confusion, transitions and per-core effects. For neural predictions blend soft class scores over overlapping windows with a tapered weight and a positive floor. Forest exports are plain NumPy node arrays with depth and index validation.

Regional inference verifies the selected training artifacts and input split, checks the held-out matrices, and writes georeferenced predictions with a content manifest. The [display publisher](geomind/satellite/render.py) derives a separate projection and bounded palette for offline use. The [reader](geomind/satellite/atlas.py) validates the catalog, caches decoded index planes and returns the same values the map encodes. The API restricts filenames to the published inventory and supports private conditional requests. This separates training and GIS dependencies from the display server.

[Environment ingestion](geomind/environment/sources.py) uses the content-addressed registry for EPA ZIPs, NOAA station metadata and CSVs, paired USGS XML and GeoTIFFs and two independently schema-checked NYC tables. Clocks stay explicit. PM2.5 summaries use the local day, precipitation uses the gauge reporting day and FloodNet records use GMT. One ingestion path accepts previously retrieved federal files, under the same validators as HTTPS. No untrusted archive is extracted into the filesystem.

The environment silver tables separate measurements from deployment metadata. Validate the inventory relationship before export and attach the exact source digest set to the published manifest. Analyses can read the four compact tables without fetching new national archives or interpreting provider schemas at query time.

The original station panel remains frozen. A [second observation reader](geomind/environment/outlook_data.py) checks the 2025 gauge clock and aligns only the requested archived lead times. Both experiments preserve separate model, input and output hashes, allowing comparison without rewriting previous evaluation dates.

Park proximity reuses the Census tract identifiers and independently computed residential integration points. The [derived park database](data/sample/osm-nyc/parks) remains inside the ODbL data partition. Environmental release assembly verifies its tract IDs, records its version and joins it by position only after alignment.

The [shared land grid](geomind/environment/tracts.py) uses integer tract positions on the optical or thermal lattice. Count supported observations independently of the full land denominator. Binned exposure functions keep missing areas outside both observed low and high totals. The [terrain implementation](geomind/environment/terrain.py) has no access to water records. Only the subsequent [comparison step](geomind/environment/water.py) reads the sensors.

A citywide thermal cell denominator supports tract exposure, while regional 300 m comparisons use the image footprint independently. The spatial regression joins elevation by verified tract order, filters by coverage, row normalizes geographic weights and maximizes a sparse Gaussian likelihood. The 2023 six-neighbour residual vector uses missing values for all omitted tracts.

The environment publisher checks the exact order and versions of the study outputs, Census geography and ODbL park tables. It keeps meteorological forecast inputs separate from gauge-only predictions. The service can load the [release](data/sample/environment) using the base installation without GDAL raster drivers, PySAL or a training environment.

The anomaly study consumes the verified mobility panel directly. Seasonal reference, training, score calibration, composite calibration and retrospective evaluation are disjoint. It uses closed windows and cannot supply features to earlier pickup forecasts. Perturbed cases are isolated from ordinary historical outputs and retained only as aggregate validation evidence.

The later [conditional benchmark](geomind/anomalies/conditional.py) reads a separate July partition for evaluation. It never changes the original full study, model manifests, replay timeline or issue-time feature store. All same-quarter cross-zone features exclude the target cell. Explicit calendar index lookups avoid assuming that a local week always has 672 quarters.

### Anomaly review

The [review service](backend/anomalies.py) reads three [verified archives](geomind/anomalies/release.py) without loading the fit stack. A process lock prevents concurrent first-load copies. The June reader replays original gates using authenticated history and integer ranks. July displays pre-rounding decisions and lower-precision tails. Sensor readers bind every column to the geography of the verified source release. All views expose the original measurement grain. Data quality has precedence over rarity. [Study and endpoints](docs/ANOMALIES.md).

### Copilot query execution

[Typed intent → generated parameterized SELECT](geomind/copilot/queries.py) → canonical validation → [temporary DuckDB views or dedicated PostGIS login](geomind/copilot/database.py). Each local query has a fresh read-only connection sharing immutable Arrow inputs. The remote path uses two owner-backed views, session privilege checks, a bounded row count and timeouts. SQL text from users and model providers cannot reach the executor. [Security model](docs/COPILOT.md).

## Read-only Copilot

A request carries a bounded message, optional typed prior context, map selection and replay controls. A hybrid method and geography index supplies relevant passages. Optional model proposals are constrained to a numbered list. Place matching, validation of calendar and domain constraints, authorization and actual execution remain in the application. Static dispatch calls existing immutable study services, the bounded SQL compiler or the in-memory scenario solver. Street, site, explanation and anomaly data are shared with the analytical API. There is no free-form query evaluator. A per-process admission limit bounds chat computation.

Returned evidence includes a stable receipt, sources, calibrated bounds or study-specific caveats, tool calls, chart values, map identifiers and validated follow-up state. The standalone HTML export uses the executed result, escapes text and omits remote embeds and scripts. Chat and report responses set no-store. The API has no server-side chat-history table. See [execution and local model controls](docs/COPILOT.md).

## Historical event processing

The source archive retains original observation times. A second clock records the **assumed release time in the replay**. A replay issue can expose observations only when this second clock has reached them. Taxi quarter totals can appear 15 minutes after the end of a bin. June predictions come from the previously evaluated fixed models. Monthly files have no live arrival timestamps. The replay never trains or revises a model.

The lightweight event path is an append-only SQLite log. The optional Kafka path reads and writes the same versioned messages. Each consumer keeps a durable offset per transport, topic and partition. Store accepted event identities, rejected payload fingerprints, event-time windows, diagnostics and checkpoint changes in one SQLite transaction. Commit broker offsets after this transaction. Replaying an unacknowledged batch must produce the same totals. Watermarks belong to each partition and event family. The reporting layer can sum committed window contributions across partitions.

Keep the historical dashboard independent of a broker. A connection-local WebSocket controls a bounded archive cursor. Each frame uses the same typed event constructors, including release-time checks. Seeking, pausing or reconnecting one session cannot affect another. Vehicle tracks are explicitly simulated from the directed road model. Dates, traffic, weather and detector coverage can differ. An unavailable source must retain its missing state.

### Historical event delivery

[Streaming](docs/STREAMING.md) separates pickup occurrence, assumed availability and delivery offset. The verified silver scanner reads only origin, UTC pickup time and local row ordinal. A second publisher turns archived releases into typed zonal totals, predictions, retrospective flags, traffic, weather, quality notices and simulated vehicle positions. The SQLite log and Kafka share a transactional SQLite sink. It stores unique source keys, window state, latest observations, quarantine digests and consumer offsets together. Kafka acknowledges only after the sink commits. Keep one durable sink per consumer group and a distinct reader per analytical job.

### Optional batch checks

[PostGIS reporting transformations](pipelines/dbt/README.md) read the aggregate views with a separate restricted login. Target rows are keyed by dataset, zone and New York civil date. They preserve observed support, null percentages for missing or zero baselines and the 92-quarter spring transition. [Spark and Sedona](pipelines/spark/README.md) cross-check trip aggregation and exact WKB spatial assignments independently, with a local two-thread launcher and no dependency on a live database.

### Publication boundary

An [on-demand Airflow DAG](pipelines/airflow/README.md) wraps an optional isolated build and two independent verification tasks. It checks source identities before and after the read, reconstructs calendar-aware counts and recomputes errors and coverage directly from archived arrays. Small run summaries travel through the Airflow metadata store. The atomic local receipt ties dataset, file-set digest, validator and numerical checks together. Operational approval remains separate from these integrity checks.

### Model deployment and drift

[MLflow](docs/OPERATIONS.md) owns experiment runs, native Booster copies, version metadata and aliases. The serving authority is a local transaction journal with an expected generation per change. A package is keyed by a full SHA-256 over its card, which also hashes the native weights. At promotion and rollback the operator tool verifies the registered copy, dataset, feature signature and source versions, then recalculates both pre-test evaluation windows. Aliases can be reconciled independently after a network interruption.

FastAPI uses a pinned version per request. A portable catalog export omits private storage, credentials and database state. Single-issue and batch routes share one feature contract and delay. A separate post-selection monitoring run processes matured labels and reports Evidently distances, standardized residual shifts, performance slices and zone metrics. An alert never retrains or activates a model directly.

### Analytical jobs

The [job service](docs/JOBS.md) validates a discriminated union of forecast, report and simulation requests. The API hashes the normalized request, source bundle and forecast release where applicable. Workers revalidate inputs and check bundle identity. A SQLite transaction or Redis script changes a job only if the caller holds its current revision. Execution is at least once after lease recovery. Only a current worker can publish the pointer to a result. The API checks the length and SHA-256 on every download from local disk or a private S3-compatible bucket.

### Replay response cache

The application validates the complete frame before serializing it into a process-local cache. Each immutable data snapshot gets its own cache of up to 256 entries and 4 MiB of response bodies. The key identifies the issue, horizon and requested model. Authorization and rate limiting precede conditional GET handling. Statistics, demand and uncertainty can share the same bytes. The forecast endpoints still require a prediction. The response includes an ETag and `X-GeoMind-Cache`. Promotions, native inference, user queries and jobs are outside this cache.

## Deployment boundary

[Compose](infra/containers/README.md) publishes the nginx origin and MLflow on loopback. An isolated initializer creates independent owner, reader, queue, object and monitoring credentials. Migration is the only application task with the warehouse owner key. The API uses the read-only SQL connection. API and worker use the same immutable image with identical prediction contracts. The offline processes use DuckDB, SQLite and a local artifact folder. The networked deployment substitutes PostGIS, Redis and a private S3-compatible bucket. Optional [monitoring](infra/monitoring/README.md) uses a separate API credential with no user role in authenticated mode. Monitoring and experiment tracking are outside the request path.

### Hardware experiments

[Isolated workers](pipelines/gpu/README.md) materialize identical host arrays, check device choice and return typed NumPy outputs. A separate [audit](scripts/check_acceleration.py) reconstructs inputs from the sample release, compares digests, recomputes error and suppresses ineligible timing ratios. Only the two JSON records are published. The production serving path needs no CUDA runtime.

### Retrospective mobility

The [mobility archive](docs/MOBILITY.md) joins verified partitions to local time in DuckDB. It stores two compressed count arrays next to the historical release. The HTTP service loads them on first use, checks pickup and matrix totals, returns bounded summary JSON and streams complete OD rows for CSV. It keeps valid zero counts separate from unavailable measurements. Forecast features and operational graphs do not read these files.

The [mobility panel](frontend/components/MobilityPanel.tsx) shares the selected origins with the replay browser. Month, weekday group and six-hour window key a cancellable historical query. Corridor selection narrows the link list and CSV, keeping the full borough matrix for context. The default projected SVG links and lazily requested deck.gl layer share derived widths, endpoints and a keyboard list. The analytical JSON includes the underlying counts. See the [filter and denominator contract](docs/MOBILITY.md).

The [map service](backend/explorer.py) reads bounded slices of the published time arrays. Its optional [place index](geomind/geospatial/places.py) verifies OSM independently on first use, joins the native coordinates to analytical boundaries and lazily materializes three immutable H3 arrays under a lock. A bad place receipt leaves the time service available. [Filter and resolution audit](docs/EXPLORER.md).

For optional large TLC objects, the [HTTP range adapter](geomind/ingestion/ranged.py) reads a [Parquet footer and selected batches](https://arrow.apache.org/docs/python/generated/pyarrow.parquet.ParquetFile.html). It requires an exact [If-Match](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/If-Match) validator on each range. Consecutive spans include the header, all column bytes, interleaved metadata and final footer exactly once in SHA-256. The ETag verifies the remote version during transfer. The SHA-256 verifies bytes. Consumers must withhold publication until the last row count and digest check. The transport caps a compressed span at 64 MiB and projects 65,536-row batches from one row group at a time. The raw archive path remains available through the standard download command.

The optional TLC service archive is a sibling of the OD archive. Its release ID commits to ordered zones, the Yellow snapshot, the three streams' input hashes, and the little-endian hourly counts. A separate receipt fingerprint covers acquisition time and transport. A streamed rebuild and a full-file rebuild can therefore have identical data identities. Publication validates each month before assembly and compares the entire Yellow series. The API reads the immutable sidecar on first access. No forecast, simulation or training job consumes this cross-service study.

City extracts use explicit source fields, a separate server-side control count, monthly partitions for historical data and a 100,000-row ceiling. A second catalog read rejects a source that changed during a live acquisition. A verified, cached rebuild does not query those services. The five civic layers have two spatial supports (covered points and reported boroughs) and two time contracts (date of observation or dated inventory). They do not feed the Yellow feature pipeline.

### Release boundary

[Verification](docs/DELIVERY.md) uses two independent Linux runners. The browser job builds the dashboard and rehearses the packaged release with runtime dependencies alone. The Python job validates the [study fixture](tests/fixtures/verification/README.md) and rebuilds the January data in a separate directory. It reconstructs the full trained model from published replay arrays, observed counts and weights. Each restored artifact must match the training receipt.

The [integration runner](scripts/ci_services.py) creates a unique Compose project for PostGIS, Redis, S3-compatible storage and Kafka. Only loopback ports are exposed. The owner account initializes both warehouse datasets. A separate restricted reader runs the analytics queries. Test credentials and volumes expire with the project. A failed data or service check leaves the dashboard job free to report its own result.

A separate manual action calls verification and stages the Compose services. A second image copies the static export into the API, enforces authenticated access and has no queue writes. In isolation it also supports the candidate training entry point. Probes run with temporary credentials and no cloud connectivity. Optional publication tags this exact tested image by commit and records the registry digest. Infrastructure deployment remains separate.

### Warehouse release verification

The [database audit](database/README.md#audit-a-release-without-writing-to-the-database) rebuilds expected SQLAlchemy and GeoAlchemy2 metadata from the reviewed catalog. Alembic compares parent definitions in a read-only database transaction. PostgreSQL identifies inherited copies of foreign keys. The check separately compares primary key order, projected geometry, daily observations and optional reader privileges. [Numbered SQL migrations](database/migrations) remain the sole schema writer.
