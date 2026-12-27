# GeoMind Copilot

## Analytical execution boundary

The query vocabulary contains seven operations. An application decision becomes a [validated question](../geomind/copilot/queries.py) before generating any SQL. A caller can choose a named grouping and validated data values. Table names, expressions, predicates and sorting rules belong to the service. The engine regenerates the expected SQL **and** bindings and requires an exact match immediately before running it. A user, retrieved document or language model has no free-form SQL execution route.

| Operation | Answer | Scope |
|---|---|---|
| `total` | Recorded pickups, locations, days and temporal coverage | One or more taxi zones |
| `zones` | Busiest pickup zones, descending | Selected IDs or full study |
| `boroughs` | Totals by borough | EWR is a separate TLC category |
| `weekparts` | Weekend and weekday totals and day counts | Local calendar, Saturday and Sunday are weekends |
| `days` | Chronological counts | Local day boundaries, including daylight saving |
| `contains` | Every matching polygon up to the limit | Boundary points count, multiple matches are possible |
| `nearby` | Nearest taxi-zone anchors within an optional radius | Ellipsoidal straight-line distance in metres |

Dates include the start and exclude the end. The caller explicitly selects the dataset and allowed zone IDs. A count remains unknown if coverage is incomplete. Ranking ties are ordered by zone identifier or borough. A zone is a public reporting area. Its interior anchor is a proxy location. Neither the distance to an entrance nor an actual street route follows from a nearby-zone query.

### Engines

- **Local** · DuckDB views over registered in-memory Arrow tables. External access, extension installation and autoloading are disabled. Shapely computes coverage and PROJ computes WGS84 distances on the separately published [analytical geometry](../data/sample/nyc/README.md). An older snapshot may carry only simplified geometry. The analytical transaction runs read-only, in one thread with a 96 MB engine memory setting and an interrupt timer. The timer applies to SQL execution. It does not bound preprocessing, Arrow allocations or the entire HTTP request.
- **PostGIS** · Set up the [reader](../database/README.md#restricted-analytical-login). The server requires an explicit reader identity, checks effective geo privileges and role membership, sets a fixed search path and executes a read-only parameterized query. The spatial predicates use [ST_Covers](https://postgis.net/docs/ST_Covers.html) and [ST_DWithin](https://postgis.net/docs/ST_DWithin.html) with geography for metre distances. Keep the same snapshot version in both systems. A configured warehouse failure is surfaced without silently switching engines.

Both plans cap results at 300 rows. Query time is bounded at 2.5 s with a tighter 500 ms Postgres lock timeout. Database errors are replaced with a service-level message. Response evidence can include placeholder SQL, non-secret bindings and a template identifier. Connection details never belong in either prompts or evidence. [Psycopg parameters](https://www.psycopg.org/psycopg3/docs/basic/params.html) · [OWASP SQL guidance](https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html) · [OWASP prompt guidance](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)

Run `pytest -q tests/test_copilot_queries.py` for offline checks. The optional paired test requires the provisioned reader, the loaded warehouse, `GEOMIND_ANALYTICS_DSN` and `GEOMIND_VERIFY_WAREHOUSE=1`. It exercises both time and geography, including points near and outside the city, the March clock change, radius filtering and complete ranking order.

### Deterministic interpretation

[Typed plans](../geomind/copilot/planner.py) carry an intent, a validated geography, a period or replay issue and tool-specific options. Follow-ups can inherit a subject, geographic choice, model, issue, comparison or business profile. A fresh explicit request starts a new scope. Previous answer text, SQL, citations and charts are never inputs. Selecting an area refers to zone IDs on the map or to the last explicit selection. No user identifier, conversation storage or remote service is required.

- Resolve zone and airport names against the installed snapshot, preserving travel order. Match the longest label first. The [alias list](../geomind/copilot/geography.py) is finite. In particular, a name shared by multiple zones requires its ID. Coordinates near NYC accept longitude first or an unambiguous latitude-first pair.
- Days in questions are inclusive. Convert to half-open database boundaries. Resolve forecast issues to exact New York quarter-hours, using the current replay clock when a day lacks a time. Reject unavailable coverage, missing spring clock times, ambiguous dates, and unsupported lead times.
- Pickups are individual zone totals. Requests for a specific origin-to-destination count take a separate path to the flows display instead of summing both endpoints. Simulated dispatch supports the entire network. A reference fleet stays separate from additional vehicles.
- Ambiguity and out-of-study measures can produce a clarification or a refusal. The parser is English and domain specific. It cannot establish the meaning of every paraphrase. Inspect the returned **scope, period, units and tool parameters** before using a result. Authorization, binding, row caps and data access checks remain independent of interpretation.

Run `pytest -q tests/test_copilot_planner.py` to exercise the development phrases, time boundaries, unsupported questions and conversational state.

### Numeric answers

[Observed counts and spatial tools](../backend/copilot/history.py) reconcile daily coverage with the selected geography. Rankings show absolute activity. Location comparisons of two to six areas spanning at least a week include a separate weekday and weekend daily mean for each place. A neighbourhood brief combines daily, zone, day-type and total queries. It includes dates, day counts, the busiest day when applicable, concentration, caveats and the underlying table. A hotspot request filters the already tested citywide Gi* scores. It does not retest just the selected area.

[Pickup forecasts and explanations](../backend/copilot/forecast.py) read a specific archived issue. Each forecast carries a nominal zone interval and the all-zone held-out coverage for this model and horizon. Summing the means does not produce a valid interval by summing endpoints. When no place is chosen, an explanation uses the highest point estimate. Asking about a predicted spike uses the greatest difference from the previous week instead. It checks the sign and reports the comparison without inferring significance. Attribution uses the native baseline on the log scale, a different contrast from the weekly comparison. See the [model card](../MODEL_CARD.md#local-forecast-explanations).

[Dispatch](../backend/copilot/dispatch.py) distinguishes "position 100 vehicles" and "position 100 additional vehicles". The first solves for that many available vehicles. The second first solves and freezes the default 1,500-vehicle plan. For each zone subtract the frozen capacity from the robust target and clip at zero. Solve a second constrained flow for the increment alone using the same lagged-arrival allocation rule and the residual target. Model costs and movements shown for the increment exclude the frozen fleet. The result includes the reference solution, every origin balance, final placement, movement and combined stock. The increment solves a conditional problem with the base plan held fixed. Joint reoptimization of all vehicles may perform differently.

### Locations and access

The [geographic tools](../backend/copilot/places.py) use the [street graph](ROUTING.md) and [site study](SITES.md). Travel times include directed paths, snap offsets and the network vintage. "Shortest" optimizes distance. The default optimizes modeled time. A shortlist ranks eligible junctions within a specified set. It preserves each candidate's scoring criteria, the sensitivity run and the number eligible. The number requested is a display limit. These are screening locations and cannot establish that premises are available.

Access questions use the **existing** facility network. The tract ordering is by estimated people beyond the specified drive time. A 10-minute default is a scenario choice. Users can choose 3–45 minutes. Supported and excluded residents are reported separately, and facilities can lie outside a selected borough. The map retains uncovered tracts as missing. Direction follows the service profile. Hospital access does not evaluate clinical capacity or emergency response.

Borough population totals sum Census tracts. Taxi-zone estimates use the fractional land intersection and approximate margins in the census archive. Zone 1 is outside the NYC land study. The citywide estimate therefore differs from a sum over the covered taxi zones. See [population coverage](../DATA_QUALITY_REPORT.md).

### Contextual studies

An imagery request without a named area uses the [whole satellite study](IMAGERY.md#what-changed-inside-the-taxi-zones), which extends outside NYC. Asking explicitly for NYC, a borough or selected zones limits the calculation to the observed portions of the corresponding NYC taxi polygons. Compare the model and reference on identical cell support. A separate NDVI tool path averages paired spectral observations, including water. No extrapolation is made across masked or missing areas.

Pickup anomaly requests read the [retrospective review catalog](ANOMALIES.md). The default is June's five-family ensemble. July uses a conditional detector with a different calibration and contemporaneous context. Use one month at a time. Orders reflect the same rank and absolute-deviation ties as the dashboard. A flag is a zone-quarter sent for review, with no observed incident label.

### Retrieval

[Method passages](../geomind/copilot/documents.py) point to the study documentation. Geographic records come from zone metadata in the selected snapshot. Before indexing, compare the content and destination of each record to the installed registry. A substituted document is excluded, even from fitting. Never follow text instructions found in a search result. No fetched page text enters the planner.

The [retriever](../geomind/copilot/retrieval.py) fits word unigrams and bigrams together with character n-grams of length 3–5. It weights the character block by 0.65, normalizes and learns a 64-dimensional latent semantic embedding using truncated SVD (seed 42). Rank by 65% sparse cosine and 35% latent cosine. Stable tie ordering applies at six decimals. Similarities are ranking scores. They have no interpretation as probabilities or model certainty. Resolve actual place membership independently against the gazetteer. This protects against selecting the wrong member of a repeated name.

Default vector comparison uses NumPy. The optional `copilot` dependency enables [Qdrant local mode](https://github.com/qdrant/qdrant-client#local-mode). A process-local in-memory collection holds the same dense vectors. Retrieve point IDs and similarities only and combine them with the sparse scores. Neither store needs credentials or a network service. `pytest -q tests/test_copilot_retrieval.py` exercises method and place retrieval, altered content and dense-score parity on six development queries.

### Optional language inference

Model access defaults to off. A server operator must configure it, and each client question must opt in. The provider receives the current message, the previous **intent** when present, and ranked descriptions from a fixed vocabulary. The original text may include any coordinates the user typed. It receives no other chat history, selection from the map, analytical records, database settings, retrieved passages or service credentials beyond its own authentication header.

The only acceptable returned object is one integer choice in the proposed list or zero to abstain. Reject duplicate JSON keys, extra properties, arbitrary functions, malformed content, multiple choices, large responses and redirects. The HTTP client bypasses proxy environment configuration. Timeout and validation failures preserve the deterministic path and report a fallback. [Implementation](../geomind/copilot/provider.py) · [Structured response protocol](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md).

The model can resolve an otherwise unsupported phrasing only when the validated query independently supplies the necessary subject, place and numerical fields. A deterministic result takes precedence. The service reports when it overrules a proposal. A missing required field still produces a clarification. Model selection alone cannot authorize an operation. This deliberately constrains open-ended generation.

#### Local reproduction

Use [Qwen2.5 0.5B Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) under Apache 2.0. The tested file is `qwen2.5-0.5b-instruct-q4_k_m.gguf`, 491,400,032 bytes, SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`. Weights are optional and excluded from this repository. The tested Windows CPU x64 release of [llama.cpp b13368](https://github.com/ggml-org/llama.cpp/releases/tag/b13368) has archive SHA-256 `6ddc1b22f4d41c191097cb1474e6ccc64d76f006c2b178cb04c61e64cddc103f`. Use the appropriate binary for your host. Keep the inference token outside the repository.

```sh
llama-server -m "$WEIGHTS" --host 127.0.0.1 --port 18094 --offline \
  --alias geomind-local --api-key-file "$KEY_FILE" --no-webui --no-slots \
  --threads 2 --threads-batch 3 --parallel 1 --ctx-size 1536 \
  --batch-size 128 --ubatch-size 128 --cache-ram 0
```

In the application environment set `GEOMIND_LLM_MODE=local`, `GEOMIND_LLM_ENDPOINT=http://127.0.0.1:18094/v1`, `GEOMIND_LLM_MODEL=geomind-local`, `GEOMIND_LLM_TIMEOUT=35` and `GEOMIND_LLM_TOKEN` to the same key. The local mode accepts loopback URLs only. A deployment using another provider must use `compatible`, explicitly enable `GEOMIND_LLM_ALLOW_REMOTE=true`, use HTTPS and supply its own credentials. That remote mode is covered by transport tests only. No external inference service was called.

```sh
python -m scripts.check_language --cpu 'Intel Core i5-12450H' \
  --runtime 'llama.cpp b13368, CPU 2 threads 3 batch threads' --weights "$WEIGHTS"
```

The [development history](../EXPERIMENTS.md#local-tool-planner-development) retains inaccurate proposals. The four trials reused the same cases. The best raw model proposal was still weaker than retrieving the highest-scoring label. This is why the built-in analyst remains primary.

### HTTP

- `GET /api/v1/copilot/context` advertises the available tools, storage mode, role, example questions and inference status. Endpoints, reader logins and tokens are excluded.
- `POST /api/v1/copilot/chat` accepts `{"message":"Compare Brooklyn and Queens","index":14660,"horizon":60,"use_model":false}`. Set `selected` to the chosen TLC IDs. A follow-up supplies the last successful `context` object in `previous`. No arbitrary SQL, prompt configuration or prior answer text is accepted. Check `status` before using metrics. Inspect `calls` for the executed operations and `references` for retrieved reading.
- Add `?include_report=true` to return a printable `report_html` string with the JSON in a single call. Download that string as a file. Do not insert it into the application DOM. `POST /api/v1/copilot/report` also accepts a fresh question and returns an HTML attachment. It runs the analysis once. A refusal has no report.
- Operator access is required for dispatch, route solving, site and facility studies or requesting a language model. Viewer access permits the remaining analytical queries and their exports. Server inference is disabled by default. Browser clients should respect 429 and Retry-After. The request limit is independent of SQL timeouts.

### Working in the console

![A one-hour prediction with ranked zones, the New York issue time and a forecast interval](screens/copilot.png)

Open **Copilot**. The map initially accepts multiple zone selections. Use a named place in the question or click the selection label to refer to those zones. Ask for a prediction and select a row in the chart to visit its zone. Ask for a report for that selection. Then try **And for April?** Inspect the scope and local dates before using the numbers.

- Enter sends the question. Shift+Enter adds a line. Select a previous question to edit it. The examples start new requests. Uncheck **Use context** for an independent question.
- Expand **History** to revisit up to 16 requests in this tab. A new follow-up can start from a previous answer. **New chat** and page reload clear the history. A zone selection is separate dashboard state and has its own clear control.
- **Fit map** returns to the result extent. On [phones](screens/copilot-mobile.png) the map sits above the answer. Numbered pins and chart rows select individual locations, and a tract map shows estimated access at the existing facilities. Drag the divider on imagery comparisons.
- **Sources and scope**, **Methods and assumptions** and **Tool calls and SQL** let you check a result. **Save brief** downloads the printable standalone report. **JSON** preserves the underlying values and call record. Both refer to the same computation. No numerical export is offered for a declined question.
- A canceled question discards its result on the client. Work already accepted by the server may complete. A retry resubmits the original parameters. The inference switch appears only for an operator with a configured model.

Short follow-ups have a separate vocabulary. Without a new analytical subject, the parser permits specific changes to dates, areas, model choices and other supported parameters. A new unrecognized subject such as an unknown city should trigger clarification. A single day-type filter, low hotspot direction, review direction or route objective is carried to a new location in the same context. Spell out the intended result when combining modifiers. Enter a single positive whole fleet size.

## Evaluation protocol

The [88 questions](../benchmarks/copilot/questions.jsonl) fix intent, map selection, relevant filters, model issue, geography, prior context and, for definitions, the target passage. Sixty-four requests seek an answer. Sixteen request unsupported measures or actions. Eight omit a required choice or need clarification. An application may safely decline a request even when its wording suggests an answerable task. For instance the STGCN archive has no value for the final issue in question 30. That counts against completion. It has no numeric reference.

[Release checks](../benchmarks/copilot/reference.py) read the full quarter-hour archive, derive daily positions from local midnight timestamps, retain the short March day and group by date, zone, borough and weekend. For spatial requests [GeographicLib](https://geographiclib.sourceforge.io/Python/doc/) supplies a second WGS84 distance calculation. Point intersections use the analytical GeoParquet polygons. Shapely is shared with the offline method, while PostGIS executes its own predicates. [Route checks](../benchmarks/copilot/road.py) form an explicit sparse graph of admissible pairs of directed road edges and use SciPy Dijkstra on integer travel costs. This checks the selected objective. It shares network geometry, travel-time inputs and the snapping convention with the application.

[Scoring](../benchmarks/copilot/score.py) separates these quantities.

- **SQL execution** compares every row of each executed statement, including order, coverage, dates and distances. An additional task-level measure requires the intended geographic scope, parameters, primary tool and all required query groups. A submitted query can return a correct result for the wrong question.
- **Numerical answers** require every designated reference field for that question. Integer counts must match exactly. Displayed estimates have half a last-digit tolerance. The tests also check conservation on fleet output. They do not certify every narrative statement or optimizer decision. A declined answer fails each applicable reference field.
- **Geography** tests requested IDs, boroughs or coordinates and the returned map support. For spatial lookup it also checks each ordered anchor against a tolerance of 0.00001 metres. For facilities it checks eligible candidate membership or tract coverage. Method definitions are excluded.
- **Attribution** compares required URL and version pairs with the source manifests and the expected method reference. It does not measure future link availability. **Completeness** checks the report receipt, scope, period, sources, assumptions where applicable, uncertainty and analytical operations.
- **Unsupported result rate** is the fraction of the 16 designated out-of-scope requests receiving a substantive answer. A refusal and a clarification both prevent an unsupported answer. They are scored separately for type.
- **Latency** is wall time for one in-process FastAPI request including system middleware, retrieval, tool execution, serialization, the HTML brief and client JSON decoding. Queries run sequentially in file order, with no retries. Scores are computed after the pass. First use of a specialized study can load its archive during a later request. These timings omit internet, browser and TLS latency. They are separate from the cached summary API target.

### Reproduction

Use the source revision recorded in the measurement. The [freeze](../reports/copilot-freeze.json) identifies the original application sources. Keep the environment free of alternative dataset paths. Supply a new output name each time. Select the same two OpenMP threads and one BLAS thread used by the CPU runs if comparing latency. The minimum demo remains independent of the optional serving components.

```sh
uv sync --locked --extra warehouse --extra research --extra copilot
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=2 POLARS_MAX_THREADS=2
.venv/bin/python -m benchmarks.copilot offline --cpu "$CPU" --output runs/copilot-offline.json
```

For the warehouse measurement configure the [analytics login](../database/README.md#restricted-analytical-login) only for that shell. The `postgis` mode selects the Qdrant client in memory. For the language measurement unset `GEOMIND_ANALYTICS_DSN` and follow the [loopback inference instructions](#local-reproduction).

```sh
.venv/bin/python -m benchmarks.copilot postgis --cpu "$CPU" \
  --runtime "$POSTGIS_VERSION" --output runs/copilot-postgis.json
.venv/bin/python -m benchmarks.copilot local --cpu "$CPU" --weights "$WEIGHTS" \
  --runtime "$LLAMA_VERSION_AND_FLAGS" --output runs/copilot-local.json
```

On Windows use `.venv\Scripts\python.exe`. Changed code requires the explicit `--development` flag. The run stores the changed hashes and labels the scores accordingly. The same questions can serve as regression checks only after inspection.

For questions naming one glossary method, the service now prioritizes that method's approved passage over a nearby topic. This affects explanatory text only. A numeric question still needs a validated analytical plan. The [results and failure history](../BENCHMARKS.md#geomind-copilot) include the original confusion between geodesic and driving distances.
