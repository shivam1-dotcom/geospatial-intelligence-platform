# Yellow Taxi quality report

Dataset `f9a0cfd4c17ed85c` covers January–June 2024. Source [receipts](reports/tlc-receipts.json) and [partition checksums](reports/panel-full.json) accompany this report.

Of 20,332,093 source rows, **20,254,960** have a mapped, in-period pickup time and location. The quarantine contains 77,133 rows. One reason per rejected row is assigned in priority order.

| Month | Raw | Kept | Outside month | Unmapped origin | Other rejected | Duplicate candidates | Unusable end time | Unmapped destination | Invalid distance | Negative fares |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2024-01 | 2,964,624 | 2,952,588 | 18 | 12,018 | 0 | 0 | 733 | 19,506 | 34 | 37,275 |
| 2024-02 | 3,007,526 | 2,996,418 | 15 | 11,093 | 0 | 1 | 745 | 17,880 | 45 | 40,504 |
| 2024-03 | 3,582,628 | 3,568,957 | 23 | 13,648 | 0 | 0 | 943 | 21,726 | 103 | 58,254 |
| 2024-04 | 3,514,289 | 3,501,432 | 9 | 12,848 | 0 | 0 | 995 | 22,911 | 124 | 57,369 |
| 2024-05 | 3,723,833 | 3,709,937 | 33 | 13,863 | 0 | 0 | 1,051 | 24,862 | 115 | 59,744 |
| 2024-06 | 3,539,193 | 3,525,628 | 51 | 13,514 | 0 | 0 | 1,083 | 24,997 | 138 | 61,468 |

## Interpretation

The complete grid has 17,468 UTC quarter-hours × 263 TLC zones. Of 4,594,084 cells, 3,283,660 were observed zeros and 0 were marked missing. Each covered interval requires at least one mapped citywide pickup. This test cannot establish complete vendor reporting.

- Read wall time in America/New_York. The spring gap is absent in UTC. Quarantine nonexistent and unresolved fall-back pickups. Mask both repeated hours for a vintage with naive clocks.
- Detect candidate duplicates by hashing all source fields. Retain them because TLC supplies no unique trip ID. row_id is a zero-based physical row in the specific monthly input.
- Keep mapped pickups with unusable trip end, destination, fare or distance. Null invalid fields independently. Duration must be positive and at most 24 hours. Convert 0–150 reported miles to km and flag other values. The upper threshold is a study rule. Retain negative fares, which may include corrections.
- Arrival counts miss trips originating outside mapped zones and those beginning before the dataset. Zero arrivals are conditional on pickup coverage. End-time and destination flags can overlap.
- The training flow graph only includes trips with a valid mapped destination and end time before validation. Full-period statistics are retrospective.

Reproduce with `geomind data process --profile full` then `python scripts/quality_report.py`. Inspect rejection records under `data/quarantine/yellow`.

## OSM extraction

Two complete scans of the pinned archive produced identical SHA-256 values for ways, controls, place observations and building summaries. [Receipt](reports/osm-extract.json). The second completed in 369.6 s including Windows worker startup. The clip contains 80,511 tagged drivable ways, 69,665 mapped amenity and other place objects and 1,168,578 accepted simple building polygons. The streaming filter excluded 622 clipped or invalid candidate ways whose first vertex was inside the study area. Of 18,237 simple via-node turn rules identified statewide, 4,002 matched applicable junctions and directions in the study graph. The extract flagged 2,454 unsupported restriction relations statewide. Those statewide counts are not New York City coverage rates.

The [compiled database](data/sample/osm-nyc/) contains 148,437 physical segments, 104,035 junctions, 235,164 directed edges, 4,216 forbidden edge pairs and 1,703 strongly connected components before turn rules. The largest component has 99,342 junctions. Only these are available for snapping. Audit the reported offsets when interpreting results. Facility candidates are OSM features, which can duplicate institutions or represent centroid points outside entrances.

## Road measurements

[Daily exclusions, training support and reproducible hashes](reports/traffic-quality.json) come from `geomind data process-traffic`. In 2,123,513 DOT reports, 446,426 non-positive or non-finite pairs and 8,474 remaining extremes failed the prespecified plausibility ranges of 2–100 mph and 5–3,600 s. Zero may include stationary vehicles and equipment errors. This policy can underrepresent gridlock. The other 1,668,613 reports survived. Keep the legacy status distribution in the daily audit. Drop duplicate measurements and reject conflicting reports at a link and time.

Two snapshots on May 1 covered 123 of 125 link IDs. Sixty IDs had two encodings with different counts of backslashes before pipes, identical raw coordinate fields and matching definitions. Strip exactly eight or six excess escapes in that position only, require distinct encodings that normalize to one line for repairs, decode E5 deltas and check bounds, steps and length. At least two and 80% of usable distinct plain coordinates must match decoded vertices within 3 m. Two encodings were truncated and four failed the coordinate gate. This internal check does not independently establish road alignment or direction.

For the 117 initial eligible geometries, the median ratio of shape metres to median May speed times reported travel time was 0.4503, consistent with the assumed 0.44704 m/s per mph. Exclude 29 sparse links (<70% training coverage) and 12 whose geometry lies outside 70–135% of implied length. Among 76 final links 1,297,718 readings populate 437,998 of 445,056 quarter-hours. The remaining windows stay unknown. No June values determine eligibility.

Separately, 69,267 of 69,283 recorder volumes survived on 75 sampled segments. Sixteen failed local-time validation. Preserve valid zeros. Record locations use the assumed EPSG:2263 projection. Never fill non-sampling dates.

## Tract to zone interpolation

Run `geomind data census`, `geomind spatial build-zones` and `geomind spatial population`. The [population audit](reports/population.json) reconciles 2,327 geographies in each of seven ACS tables with TIGER. The tract estimates sum to 8,622,467 residents and 3,282,804 households. All selected counts were available. Income was unavailable for 126 tracts, age for 88 and gross rent for 145. Keep special codes in the field-level audit. Medians remain at their original geography.

Subtract 2022 area water by county using centimetre precision in UTM 18N. Drop the three all-water tracts only after checking that their population is zero. The remaining 2,324 tracts cover 778.18 km² of reported land. Median projected to reported area ratio is 0.9994. Use reported ALAND for tract density. Intersect the projected land with TLC polygons and allocate count totals uniformly over land. Scale the weights down wherever their sum exceeds one. The excess area was 251.13 m². Leave all residuals outside the study unallocated. The 5,075 positive intersections cover an estimated 8,606,198 residents, or 99.81%. An estimated 16,269 remain unallocated. Zone 1 at Newark Airport has no NYC land overlap.

Approximate the margin of error on weighted sums as the square root of the sum of squared, weighted 90% margins. Return missing when any component is unavailable. This approximation assumes independent sampling errors across tracts and excludes boundary and allocation uncertainty. Never treat fragments of the same tract as independent observations. Uniform land weighting is particularly weak in parks and industrial tracts.

## Land-use filter

The [23v3.1 receipt](reports/land-use.json) pins the archive digest, dictionary and nine retained fields. Of 858,598 NYC lots, 1,049 lacked mapped locations. Among the 857,549 mapped records, 2,658 had no land-use label. Of 9,485 industrial or manufacturing records (code 06), 9,479 had coordinates and 3,266 of those reported positive storage or loft space. Negative or infinite floor areas are rejected. Unknown and zero values cannot establish suitability. Aggregate in EPSG:32618 around junctions. Overlapping disks mean their sums cannot measure citywide supply.

## Earth observation

The [ingestion log](reports/satellite-sources.json) records nine items and 42 verified native windows. The [derived grids](reports/satellite-qa.json) total 82,329,897 bytes. Out of 2,359,296 optical cells in each mosaic, the August 2018 primary provided 2,306,267 and its fallback supplied 15,440, leaving 37,589 missing. The August 2023 primary provided 2,318,323, fallback 5,889 and 35,084 remained missing. Annual reference exclusions numbered 17,054 and 17,134 before optical masking. Thermal scene QA retained 99.2%, 97.6% and 98.4% across the three dates. A separate uncertainty cap of 4 K reduces full-grid coverage to 64.9%, 77.1% and 82.1%. The uncapped thermal values and uncertainty remain paired. [Methods and data dictionary](docs/IMAGERY.md).

**Imagery display alignment** · Initial nearest-neighbour warping differed from direct source reads beyond the display rounding tolerance at 32 NDVI locations. Replaced approximate transforms with explicit centre lookups. On a [fixed draw of 1,000 positions](reports/atlas-check.json), 974 fell inside the native grid. All comparable values passed, including 962 NDVI, 966 class, 959 temperature and 957 change-review observations. This tests geographic registration and encoding. It does not establish label accuracy.

Five GHCN station CSVs supplied 3,653 of 3,655 precipitation station-days in 2023–24. Checked daily values plus measurement, quality and source flags against the fixed-width NCEI files. Every overlapping observation matched. Two Teterboro days were absent in both distributions. [Environmental receipts](reports/environment-sources.json) describe the files actually used.

[Environmental measurement audit](reports/environment-qa.json) · From 1,588,086 national EPA rows, 21,008 fell inside the regional selection. Removed 12,220 other durations, 391 superseded monitor rows and 123 incomplete daily summaries. Kept 8,274 unique days by site with six to thirteen monitors reporting per day, including 34 exceptional-event summaries and one negative value (−0.025 µg/m³). All 1,024 FloodNet event durations agreed with their end and start times within 1.2 seconds. Of 257 deployments, 78 were installed before and present throughout 2024 by date.

[OSM park extraction](reports/parks.json) · Inspected 6,717 closed park ways and 393 multipolygon relations in the state file. In the study vicinity, six incomplete ways and three unresolved relations were omitted. One nested relation was excluded statewide. The map stores 2,054 simplified areas. Coverage uses their full resolution. At 500 m the alternative population denominator changed the estimate by about 5,000 people.

- The 30 m land mask covered all 2,324 inhabited or positive-area tracts with total area within 0.002% of the vector source. All 257 FloodNet locations matched within 21 m of a land centre. Elevation vintages overlapped with a maximum difference of 18.55 m. Moving the boundary ±0.001° changed the side of a 75-point screen for roughly 5,740–5,772 modeled residents. [Details](reports/terrain.json).

## Independent July study input

Applied the identical TLC partition checks to July 2024. Of 3,076,903 rows, retained 3,065,128, with 11,728 unmapped pickups and 47 outside July. A single possible duplicate was retained. There are 1,029 unusable end times, 24,358 invalid destinations, 98 invalid distances and 58,383 negative fares. These additional flags do not disqualify a recorded pickup.

- For [sensor anomaly scoring](reports/anomaly-sensors.json), 114,996 road-link quarters, 2,372 PM2.5 site-days and 920 precipitation site-days had both a valid value and enough history. The smallest reference count per sensor was 1,073, 163 and 545 respectively. All 1,760 missing observations remain unscored. Receipt time and confirmed device status are unavailable.

### Matched imagery for geographic questions

The [zone partition](reports/imagery-areas.json) preserves all 2,359,296 cell centres, including a separate outside-zone bin, and both full transition matrices. Zone 230 contains 1,314 cell centres but only 622 have a common land-cover label across two products and dates. The independent Shapely centre test reproduced the valid NDVI count and sums. The [interpretation](docs/IMAGERY.md#what-changed-inside-the-taxi-zones) distinguishes class area and spectral greenness.

### Complete pickup-time flow accounting

[Detailed definitions and counts](docs/MOBILITY.md) distinguish 20,122,087 valid mapped pairs from 5,550 unusable trip ends and 127,323 remaining unmapped destinations. The categories add to 20,254,960. Among mapped pairs, 990,914 begin and end in the same zone. A separate classification keeps 353,861 zero distances and 559 unknown distances. The all-pairs table matches the warehouse exactly. This is a descriptive archive, separate from the training graph.

## Three TLC services, January–June 2024

[Release 767579a94dd8a17d](data/sample/nyc/services/manifest.json) covers 4,367 elapsed hours, 263 TLC origins and 18 files. Each row can have only one rejection reason, applied from left to right.

| Service | Source records | Missing time | Wrong month | Unresolved local clock | Unknown origin | Mapped pickups |
|---|---:|---:|---:|---:|---:|---:|
| Yellow | 20,332,093 | 0 | 149 | 0 | 76,984 | 20,254,960 |
| Green | 339,807 | 0 | 44 | 0 | 924 | 338,839 |
| High-volume for-hire | 120,864,668 | 0 | 0 | 79 | 4,766 | 120,859,823 |
| Total | 141,536,568 | 0 | 193 | 79 | 82,674 | 141,453,622 |

The 79 clock exceptions came from the March HVFHV file. Local 02:00 on March 10 was absent. The ten March weekend dates supply 59 midnight-to-06:00 hours. Counts retain records without requiring a valid fare, distance or destination. Each of the 1,148,521 Yellow zone-hours matches the independent sum of four published 15-minute counts. Both methods use the same source timestamps and eligibility policy, so agreement does not establish completeness of the underlying trip reports.

## NYC civic layers

The [December 27 source receipt and layer audit](data/sample/nyc/civic/manifest.json) records all 237,388 rows, the geometry digest, exact projections and source revisions. There is no cross-table sum with an interpretable unit. The following reconciliation is by source.

| Position-based source | Rows | Missing | (0, 0) | Outside all polygons | Assigned | Ties |
|---|---:|---:|---:|---:|---:|---:|
| Reported collisions, January–June 2024 | 45,568 | 2,719 | 107 | 54 | 42,688 | 0 |
| Facility records, July 2026 update | 34,446 | 0 | 679 | 149 | 33,618 | 0 |
| Meter records, December 2026 update | 15,598 | 0 | 0 | 0 | 15,598 | 0 |

No other malformed coordinates were found. Coverage uses full repaired WGS84 polygons, including their boundaries. The lowest zone ID resolves ties. A point outside remains unassigned regardless of its borough text. Among 26,232 reported injuries across all crash records, 1,896 are on unplaced reports. Among 139 reported deaths, 15 are on unplaced reports. Counts are preliminary and reflect reporting and location completeness. They cannot by themselves support a comparison of road danger.

- Meters have 15,598 unique object IDs. Six meter numbers repeat. Status normalization yields 12,798 active, 2,763 inactive and 37 unknown. No inventory record is deduplicated by number. The separate 11,185 ParkNYC block-face records reconcile by reported borough after case normalization. Neither source supplies free parking spaces.
- The CECM extract has 130,591 start rows from 18,019 distinct event IDs. Each ID maps to one borough, event type and closure category here. 5,104 IDs have starts in multiple months. Across the full period, 1,275 IDs with a full street closure designation correspond to 1,377 start rows. Retain the 122 zero-length intervals and one reversed interval as starts only. No duration, realized attendance or road disruption is derived.

## Spatial resolution comparison

The [location study](reports/location-scale.json) uses the original NYPD report coordinates, the same geocoding rules as the civic layer and a polygon-defined support of 55,505 H3 resolution 10 cells. Each of the 263 zone counts plus unplaced reports matched the published monthly totals. Of 45,568 reports, 42,688 were mapped. There were 2,719 missing locations, 107 zero pairs, 54 outside the study area and zero assignment ties. No assigned record fell outside the precomputed support. April contributes 6,678 mapped records to coverage accounting only. The holdout excludes 474 of 7,967 June reports. The estimated distribution is conditional on inclusion.
