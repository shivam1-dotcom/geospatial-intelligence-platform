# Understanding mobility patterns

The [Yellow Taxi study](../data/sample/nyc/README.md) records pickups in 263 taxi zones. A trip can contribute one pickup without having a known destination, distance or end time. The [complete count archive](../data/sample/nyc/patterns/manifest.json) keeps that distinction visible for every period and selection.

## Coverage and interpretation

| January through June 2024 | Trips |
|---|---:|
| Accepted mapped pickups | 20,254,960 |
| Valid time and both zones mapped | 20,122,087 |
| Of those, same origin and destination | 990,914 |
| End time absent, nonpositive or over 24 hours | 5,550 |
| Remaining trips without a mapped destination | 127,323 |
| Unknown distance, independent of destination | 559 |
| Reported distance zero | 353,861 |

Of 69,169 ordered zone pairs, 43,756 have at least one qualifying record. The older compact list retained 4,042 links accounting for 11,744,309 trips. It remains available for a quick ranking. The matrix includes zero cells and same-zone trips. The flow map omits same-zone links and draws a bounded number of the strongest links. A line connects representative points inside the zones. It gives no evidence about the passenger's actual path or precise location.

All dimensions follow **New York pickup time**. For example, a trip starting late Saturday and ending early Sunday contributes a Saturday origin and destination. The replay timeline instead counts arrivals by drop-off time. Incoming airport flow counts are conditional on the selected origins. In the smaller January demonstration, a valid destination outside the 58-zone profile is counted separately. Trip counts do not measure unmet demand or vehicle supply.

The distance field comes from the TLC meter reading in miles multiplied by 1.609344. The cleaning step treats negative, nonfinite and above-150-mile values as unavailable. Reported zero is its own band. Intermediate bands include the lower boundary and exclude the upper boundary, apart from the open interval between zero and one kilometer. Counts with missing distances remain in pickup totals.

## Rebuild

Prepare the full study using the project [quickstart](../README.md). The `publish` and `build-study` commands now build the archive during a fresh release. To add it independently to an existing, matching release, keep the six cleaned monthly partitions, the warehouse flow table, the study manifest and the published pickup history.

```sh
geomind data patterns --profile full --bundle data/replay
pytest -q tests/test_patterns.py tests/test_patterns_api.py
```

[DuckDB aggregation](../geomind/lake/patterns.py) reads one verified partition at a time, joins UTC pickup hours to a local calendar and uses grouping sets for trip pairs and distance bands. The archive has 48 blocks. Each month contributes four six-hour periods on weekdays and four on weekends. The March daylight-saving gap reduces the number of available hours by one. On a full release all 12,624 origin-period counts must match the observed 15-minute history, and all 69,169 pairs must match the warehouse. The loader checks the manifest, binary digest, shape and reconciliation against the active snapshot. A mismatched archive cannot serve another study.

## HTTP contract

`GET /api/v1/mobility/patterns` returns one [typed summary](../backend/patterns.py). `GET /api/v1/mobility/od.csv` streams one row per valid origin and destination combination, including zero cells. The matching study and filtered time window are recorded in each row. The source archive ID is in both responses.

| Query | Default | Scope |
|---|---|---|
| `month` | All | Study month such as `2024-03`. The month comparison retains all months |
| `days` | `all` | `weekday` means Monday to Friday and `weekend` means Saturday and Sunday. Holidays follow day of week |
| `period` | `all` | `overnight`, `morning`, `afternoon`, `evening` start at 00, 06, 12 and 18 respectively and cover six hours |
| `ids` | All | Repeat for multiple origin zone IDs. Unknown and duplicate values fail validation |
| `origin_area`, `destination_area` | All | Supply both borough labels to focus the links and CSV. Context totals retain the selected origins. EWR is a separate area |
| `limit` | 24 | One to 120 displayed cross-zone links. CSV includes every pair in the chosen scope |

Hourly means use observed quarter hours divided by four as exposure. Day-of-week and month means divide by distinct dates in the selected period. Excluded hours or days have a null mean and zero supporting intervals. The monthly chart compares the same origin and day filters through time. Six months cannot establish an annual seasonal cycle.

```sh
curl 'http://127.0.0.1:8000/api/v1/mobility/patterns?ids=132&ids=138&days=weekend&period=evening'
curl 'http://127.0.0.1:8000/api/v1/mobility/od.csv?month=2024-06&origin_area=Queens&destination_area=Manhattan' -o queens-manhattan.csv
```

The new archive is retrospective. Training and dispatch evaluation retain the separate, time-limited flow graph. No forecast takes its input from this archive.

## Airport example

Open **Mobility → Patterns**, set **Weekends** and **18–24 · Evening**, then select **Use NYC airports** below the airport table. Switch between pickup and destination shading. The [destination view](screens/patterns.png) ranks zones receiving travelers from those two origins. Choose **Flows** and select the Queens row and Manhattan column. **Download matrix** saves all cells in the selection. The header export saves the filters, complete borough context, link sample and highlighted link as JSON.

| Weekend evenings, January through June 2024 | Observed count |
|---|---:|
| Dates with recorded intervals | 52 |
| JFK pickups | 109,913 |
| LaGuardia pickups | 62,306 |
| Combined pickups | 172,219 |
| With a usable end time and destination | 166,446 |
| To Manhattan, including every selected origin | 98,065 |
| Trips on the 24 largest Manhattan links | 41,210 |
| JFK to Times Sq/Theatre District | 4,055 |

The displayed 24 links cover **42.0%** of this corridor. Eight displayed links still yield a complete 138-row CSV with two origins and 69 destinations. A same-zone trip has volume in the matrix but no visible arc. Counts measure completed records under the filters. They cannot establish how many riders were unable to get a cab.

The [default map](screens/flows.png) uses projected SVG curves. Select a curve or use the keyboard-accessible list to isolate a link. The optional [3D view](screens/arcs.png) uses [deck.gl on MapLibre](https://deck.gl/docs/developer-guide/base-maps/using-with-maplibre) with an [ArcLayer](https://deck.gl/docs/api-reference/layers/arc-layer). Width represents the square root of volume relative to the largest link. Heights separate links visually. Endpoints represent taxi zones, so neither height nor the curve measures a route or journey duration. Browsers without WebGL2 keep the 2D map and both exports.

## Compare three TLC services

The optional service comparison counts pickup **records** from Yellow Taxi, Green Taxi and high-volume for-hire vehicle (HVFHV) Parquet files. A combined share has only these three streams in its denominator. Coverage and reporting vary by service. The results describe recorded trips rather than people, unmet demand or a share of all travel. See [TLC metadata and dictionaries](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) and [acquisition notes](../DATA_SOURCES.md).

After publishing the matching Yellow study, choose full file retention or bounded storage. For an immutable local copy use the following commands. The original Yellow files are already registered by the core build.

```sh
geomind data download --profile full --kind green
geomind data download --profile full --kind fhvhv
geomind data services --profile full --bundle data/replay
```

To conserve disk, skip the Green and HVFHV downloads and run the command below. It reads every byte of any missing object over HTTPS, with a conditional ETag and a full SHA-256 check. It keeps counts and source receipts in `data/service-counts`, omitting raw trip storage for those remote inputs. It still transfers about 2.9 GB for the six HVFHV files. Interrupted builds reuse verified months. Use `--refresh` to rebuild those counts. To recover a changed remote object you need the previous source bytes.

```sh
geomind data services --profile full --bundle data/replay --ranged \
  --expected data/sample/nyc/services/manifest.json
```

For a January development release, substitute `--profile dev` in all steps and omit `--expected`. An independently prepared study with a new dataset ID needs its own manifest. The archive is optional. Neither the Yellow model nor the solver reads it. A forecast, zone ranking in a forecast, or strategy replay still refers to Yellow alone.

The publisher checks input hashes, mutually exclusive exclusion counts and every Yellow zone-hour against its four published quarter-hours. It retains coincident pickups because matching times and zones alone do not identify duplicates. All comparisons use elapsed hours indexed by New York local date. A missing spring hour adds no exposure. Ambiguous pickup clocks are rejected. Unmapped zones, records outside the file month and missing timestamps are tracked separately. A valid trip outside the development selection counts toward the source audit but is excluded from the 58-zone panel.

The API accepts an optional `month` (YYYY-MM), `days` (all, weekday or weekend), `period` (all, overnight, morning, afternoon or evening) and repeated `ids` for pickup zones. The four periods are half-open six-hour windows beginning at local midnight.

- [Service mix](http://127.0.0.1:8000/api/v1/mobility/services?days=weekend&period=evening&ids=132&ids=138) returns selected totals, exposure, a local hour profile, dates, boroughs and the monthly comparison. Zone values retain the rest of the city for map context. Filter to `selected=true` to reconcile that table with the totals. The month series retains the other months for comparison.
- [Origin CSV](http://127.0.0.1:8000/api/v1/mobility/services.csv?days=weekend&period=evening&ids=132&ids=138) includes only selected pickup zones. Unknown or repeated zone IDs fail validation.
- [Receipt](http://127.0.0.1:8000/api/v1/mobility/services/manifest) contains the full input digests, schema, exclusions and totals. These endpoints return 503 when no matching, verified archive is available.

### Reading the comparison

Choose **Mobility → Services**. Switch to another service by selecting its row, retaining the same calendar. The bar above the rows uses the selected combined total. The map divides each zone's service count by its own combined pickup count. A gray zone has no denominator. Each service has fixed percentage thresholds over time. Counts use the positive zones' minimum and empirical 25th, 50th, 75th and 95th percentiles, merging tied thresholds. Check the legend before comparing different filters.

![High-volume for-hire share across the 263 pickup zones](screens/services.png)

Choose **Green Taxi → Pickup count** to compare absolute volume. Select an origin on the map, narrow to an area, or use **Use NYC airports** for JFK and LaGuardia. The borough and ranking tables use selected origins. Switch to **Patterns** to check the corresponding Yellow total. Use **Download origins** to reconcile the summed counts or **Export analysis** to keep the profiles, zone context and thresholds.

![Absolute Green Taxi pickups by origin](screens/green.png)
