# City records and infrastructure

The city layers answer two separate questions. Where do public reports and applications appear during January through June 2024? What did the city inventory in its subsequent published updates? The interface keeps the dates and observation unit visible. The three inventories never enter taxi demand models.

## Geography and units

| Layer key | Unit | Location and time |
|---|---|---|
| `crashes` | One NYPD collision record, or a chosen count reported on it | Original coordinates tested against repaired TLC polygons. Month of crash, New York time |
| `permits` | Distinct approved event IDs or reported start rows | Whole reported borough. Month of permit start, which can be setup |
| `meters` | DOT meter inventory records by status | Point in zone. December 2026 update |
| `facilities` | DCP facilities or programs by group | Point in zone. July 2026 update |
| `blockfaces` | DOT ParkNYC block faces by vehicle category | Whole reported borough. December 2026 update |

An approved start can precede the advertised event. A recurring ID may contribute to multiple monthly counts. Count distinct IDs over the full window to get the union. The full-street filter cuts across event types and cannot be added to them. It does not prove a street was closed. Counts of reports depend on traffic volume, reporting and coordinate completeness. The inventories say nothing about live capacity or availability. See the [source inspection](../DATA_SOURCES.md#collision-reports-permit-starts-and-public-inventory), [row accounting](../DATA_QUALITY_REPORT.md#nyc-civic-layers) and [release metadata](../data/sample/nyc/civic/manifest.json).

## Query the packaged data

Start the standard server. All endpoints are GET requests under `/api/v1`. Open `/docs` on the API for interactive schemas.

```sh
curl "http://127.0.0.1:8000/api/v1/map/civic?layer=crashes&month=2024-05&measure=injured"
curl "http://127.0.0.1:8000/api/v1/map/civic?layer=permits&ids=132&ids=138"
curl "http://127.0.0.1:8000/api/v1/map/civic?layer=meters&group=Active"
curl "http://127.0.0.1:8000/api/v1/map/civic/manifest"
```

Use the returned `measures` and `groups` to select a field and category. `totals.reported` includes records without map positions. `mapped + unplaced = reported`. The `selected` total includes only matching mapped locations. `values` includes context outside the selection, tagged by a boolean. The month profile holds the geography, measurement and group fixed across all six months. Only the first two layers accept month filters.

For a borough layer, repeated zone parameters identify a set of whole boroughs. The two airport IDs above both identify Queens. The result is 3,908 distinct event IDs in Queens, with no inference of activity on airport grounds. Selecting only Newark returns an empty selection and an explicit unsupported ID. Borough results never provide an individual zone value.

## Rebuild

Publish the full Yellow study first so that `data/replay/analysis.parquet` is available. Then run from the repository root.

```sh
geomind data civic
geomind data process-civic --bundle data/replay
pytest -q tests/test_civic_ingest.py tests/test_civic_build.py tests/test_civic_api.py
```

Live acquisition uses the [NYC Open Data public access policy](https://cityofnewyork.github.io/opendatatsm/publicpolicies.html), the City’s per-dataset metadata endpoint, fixed CSV projections, and [grouped month counts](https://dev.socrata.com/docs/functions/date_extract_m.html). The first command stores compressed CSVs, controls and metadata under the content-addressed data root. Subsequent runs verify that local snapshot by default. Use `--refresh` to acquire a new revision deliberately. This can change the study, including the historical reports. Preserve the original data root and receipt for exact reconstruction.

Only aggregate counts and public source receipts ship with the demo. The build verifies the complete geography and all 15 source tables before loading. It keeps missing, invalid, placeholder and out-of-bound coordinates separate. It fails on schema drift, unrecognized boroughs, changing IDs, inconsistent control totals, or negative injury counts. Keep the prepared `civic` folder beside its matching snapshot. An incompatible release returns HTTP 503 on these routes alone.

## Explore the maps

Open **Map explorer → Civic** and choose a layer. Try a month or category and select a location on the map or in the ranking. A zone click selects the entire containing borough when the source only supports borough totals. The borough markers are labels. The shading groups the existing taxi polygons by their borough field, so it is an illustrative footprint rather than an administrative survey.

![Preliminary NYPD crash report coverage by pickup zone](screens/collisions.png)

Switch to **Event permits** and compare the two count units. A February permit with another start in March counts in both monthly bars, but only once across the full period.

![Distinct event IDs and separate start records with borough-level labels](screens/permits.png)

Switch to **Facilities and programs → HEALTH CARE** for a different source vintage. **Export analysis** saves the selected metric, coverage and contextual values. **City source receipts** saves the full quality audit.

![Health care facilities or programs in the 2026 update](screens/facilities.png)

## Compare spatial resolutions

Under **Map explorer → Civic → Reported collisions**, open **Compare spatial resolutions**. The [study panel](screens/location-scale.png) always uses the same citywide June holdout. Changing the month or drawing a selection changes the map only. The January to March fit at 10% smoothing is the primary run. Switch to a shorter training window or a different smoothing fraction to see how the ranking changes. The May selection remains fixed.

The distribution assigns probabilities to a common set of eligible locations. H3 9 had the lowest average June log loss for the primary run. H3 10 put more of the later reports in its top tenth of cells, but many of its cells had no training data. See the [protocol, paired intervals and limitations](../EXPERIMENTS.md#experiment-4--spatial-resolution-of-a-location-model). The [model card](../models/location-scale/README.md) describes the equal allocation among eligible children and why the estimates cannot support personal risk claims.

`GET /api/v1/map/civic/scale-study` returns the aggregate results, cell-set checksum and sufficient daily counts and contrast sums to audit the primary interval. No report coordinates are returned. A missing or incompatible study returns 503 and the map remains available.
