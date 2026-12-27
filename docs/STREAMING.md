# Historical replay and delivery

This exercise replays a fixed New York archive. NYC TLC publishes monthly files. Individual arrival times at an operator, actual vehicle trajectories and live conditions are unavailable. Every delay below is an assumption for a reproducible study. [Source inventory](../DATA_SOURCES.md) and [recovery benchmark](../BENCHMARKS.md#historical-stream-ingestion).

## Local log

From the repository root in the installed environment, try four release times starting at midnight New York time. Each command emits JSON.

```sh
geomind stream publish --start 2024-06-18T00:00:00-04:00 --steps 4 --topic mixed
geomind stream consume --topic mixed --reader demo
geomind stream inspect --reader demo --kind zone --limit 10
geomind stream inspect --reader demo --kind prediction --limit 10
```

The default source is the small offline archive. Add `--speed 1`, `10`, `60` or `360` to pace successive releases in elapsed historical seconds. Each release flushes before waiting. The first one is immediate. Without a speed, publications run at full throughput. With speed 360 a 15-minute interval takes 2.5 seconds plus any excess processing time. Select a forecast with `--model xgboost --horizon 60`. Only complete supported forecast periods are available. Missing predictions stay absent.

After the [six-month acquisition and build](../README.md), replay individual silver pickup records. This time the starting timestamp is the first **pickup** quarter. Use a separate topic and reader. Repeat the consume command until it reports zero received to handle large jobs.

```sh
geomind stream publish --source trips --start 2024-06-18T00:00:00-04:00 --steps 4 --topic trips
geomind stream consume --topic trips --reader receipts --limit 250000
geomind stream inspect --reader receipts --kind trip --limit 5
```

Every command accepts `--state` for the SQLite file, default `runs/stream.sqlite`. The archive and raw pickups represent different granularities of the same trips. Never sum the two. Use separate readers for different source experiments. A new reader starts at the beginning. Rerunning an unchanged publication with an existing reader yields duplicates. A seek backwards for a separate study requires a fresh reader and topic. Retain the same state file and reader to resume.

## What was available

The publisher uses UTC elapsed time across transitions to daylight saving time. Local dates use America/New_York. Intervals include the start and exclude the end. For an issue at 10 am in New York the rules are as follows.

| Record | Observation shown or released at 10 am |
|---|---|
| Raw trip | Each verified pickup in 9:30–9:45. Key is file month plus stable row ordinal. No fare, rider or destination fields. |
| Zone | Counts of pickups and arrivals for 9:30–9:45, including observed zeros. Missing counts generate warnings. |
| Prediction | Forecast issued at 10 am with bounds for the next 15, 30 or 60 minutes. Taxi feature inputs end at 9:45. |
| Review | Five-family retrospective flags for the released pickup quarter only. No confirmed incident labels. |
| Link | Recorded DOT link means for 9:45–10:00 with sample counts. Missing links generate warnings. |
| Gauge | The most recent daily rain value is from two local dates earlier. Release occurs once at local midnight with a full day of lag. |
| Vehicle | A simulated point at 10 am. A separate directed route for each leg joins Times Square and JFK zone anchors on the [OSM extract](ROUTING.md), with two minutes of terminal dwell per leg. |
| Quality | An explicit missing measurement on a covered series. Outside the study window the corresponding layer is unavailable. |

Some indicators are deliberately delayed further than others. No observed taxi target at or after the issue is included in a replay forecast. Ancillary feeds are for context only. Model training, archived forecasts, panel selection and retrospective evaluation are independent of message timing.

## Delivery contract

The [versioned Pydantic envelope](../geomind/streaming/events.py) includes the study, source, immutable source key, UTC occurrence and availability, and a tagged payload. A source key is unique within its study, source and kind. A second delivery with different content is quarantined as a conflict. Invalid, conflicting and late deliveries are counted and identified by digest in quarantine. The local log itself retains original payloads. Keep its file private.

For each reader, partition, source, study and kind, the watermark is the maximum observed event timestamp less the configured lateness, initially 1,800 seconds. A quarter closes when its end reaches the watermark. Later arrivals into a closed window cannot revise it. Late arrivals inside open windows can revise totals. Group by subject, measure and partition. For link readings, divide the sum of travel seconds by the count of quarter reports. The sink also maintains a latest typed event by occurrence, with stable identity as the tie breaker. Sparse final windows stay open until more records arrive or the caller explicitly seals a completed bounded run with an aware boundary.

SQLite WAL transactions include identity checks, watermarks, sums, latest records, counts, quarantine and checkpoints. A transient lock or retryable application error retries with exponential backoff, up to three attempts by default. On failure, resume the same command after resolving the cause. Each successful local transaction precedes the synchronous Kafka offset acknowledgement. Redelivery of a locally committed prefix is harmless. A broker ahead of the local state, a disappeared partition history or a truncated tail requires restore or a new full replay. Keep one consuming process per group with a durable local database. This design provides idempotent effects within that database. It does not guarantee atomic external side effects, replicated consumer state or automatic failover. For indefinite production use add partition ownership, checkpoint backup and retention policies. The study log and identity index otherwise grow with traffic.

## Kafka and fault injection

Install the `streaming` extra using `uv sync --locked --extra streaming` or add it to the extras already in use. The optional [Confluent Python client](https://docs.confluent.io/kafka-clients/python/current/overview.html) connects to `127.0.0.1:19092` by default. Use a disposable local [Apache Kafka](https://kafka.apache.org/downloads/) broker for the audit. Configure two default partitions, single-node internal offsets replication, automatic topic creation and a short retention period. The benchmark uses a new topic per invocation. The producer enables idempotence, requests all replica acknowledgements and keys by study, source, kind and subject.

```sh
geomind stream publish --transport kafka --start 2024-06-18T00:00:00-04:00 --topic demo-kafka --steps 4 --speed 360
geomind stream consume --transport kafka --topic demo-kafka --reader example-kafka --idle 5
geomind stream inspect --reader example-kafka --kind weather
python -m scripts.check_stream --hours 24 --cpu "Intel Core i5-12450H" --kafka --runtime "Kafka 4.3.0 single KRaft broker, 2 partitions, Java 24.0.2, 384 MiB heap" --output runs/ingestion.json
```

The last command also requires the verified silver June partition and full gold panel. Omit `--kafka` and `--runtime` for a local-only check. The audit intentionally materializes one bounded source for a paired comparison. Normal publications iterate through batches. Set `GEOMIND_TEST_KAFKA=1` to include real recovery checks in `pytest tests/test_stream*.py`. Without this setting they skip.

Configure other brokers with `GEOMIND_KAFKA_BOOTSTRAP`, `GEOMIND_KAFKA_PROTOCOL` (SSL or SASL_SSL), `GEOMIND_KAFKA_CA` and, for SASL, the `GEOMIND_KAFKA_USERNAME`, `GEOMIND_KAFKA_PASSWORD` and `GEOMIND_KAFKA_MECHANISM` environment variables. Supply credentials through the local environment or a secret manager. Plaintext is limited to loopback and the development service names. The benchmark targets only local deployments.

## Browser and API

`GET /api/v1/replay/context` lists the historical range and source versions. `GET /api/v1/replay/frame?index=16220&horizon=15` returns one issue. An optional model selects a published challenger. The observation and prediction intervals appear separately. The general mobility and forecast exploration endpoints intentionally include outcomes for hindcast evaluation. Use the replay endpoints for an as-of view.

Connect to `/api/v1/replay/ws` using the same host and the [FastAPI WebSocket protocol](https://fastapi.tiangolo.com/advanced/websockets/). Use TLS for any shared deployment. Send a JSON opening message within ten seconds. A viewer or operator key goes in its `token` field when access control is enabled. Never pass keys through the URL. For an unauthenticated local workspace, send the following messages separately.

```jsonl
{"index":16220,"playing":true,"speed":360,"horizon":15}
{"playing":false}
{"index":16221,"speed":10,"horizon":60,"model":"xgboost"}
{"playing":true}
```

The first response, each command acknowledgement and each new quarter include the full `frame`, monotonically increasing per-connection `serial`, speed, play state, horizon, requested model and `elapsed_s` since issue. A null model restores the validation winner. Speed changes and pauses preserve partial quarters. To reconnect, send the last index, elapsed seconds and controls with a fresh token. Each connection has its own clock. A slow or suspended client can skip frames, so use the CLI transport for complete durable delivery. Both use the same release builder.

The socket rejects query parameters and cross-origin browser requests outside the local dev origin. It accepts 4 KiB commands, up to 120 per minute or the lower configured request limit. Connections are bounded per worker at six per host and 32 in total. Paused sessions time out after 30 minutes. Set reverse proxy timeouts above the expected idle interval and forward the upgrade and original host. The HTTP throughput counters and separate replay connection and frame counters are exposed at `/metrics`.

### Try it in the dashboard

Open **Replay**. The first evening with overlapping feeds is selected when the DOT archive is installed. Choose June 18, 2024 at 00:30 ET, then advance one quarter. The first two pickup totals are 587 and 435. Select a zone on the map or a ranked row for its individual bounds. The amber path shows the simulated shuttle. Reduced-motion users see its position at each update. Choose **Export** for a JSON copy of the release and study identifiers. A connection failure freezes playback, disables export, and attempts to restore the last frame paused. Press Play to continue.

![The June replay with time controls, issue and release times, simulated route and taxi zone counts](screens/replay.png)
