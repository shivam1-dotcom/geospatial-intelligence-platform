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
