# NYC DOT historical sensor sample

Modified from City of New York Department of Transportation [traffic speeds](https://data.cityofnewyork.us/d/i4gi-tjb9) and [traffic volume counts](https://data.cityofnewyork.us/d/7ym2-wayt) via NYC Open Data. [NYC terms](https://www.nyc.gov/main/terms-of-use) apply. This retrospective research output has no City endorsement or guarantee of fitness.

- `links.json` stores frozen WGS84 geometry in longitude and latitude order. It is aligned to every link-indexed array.
- `replay.npz` holds June 15–30, 2024 observations, report counts, standardized differences, estimates, training references and calibration radii. Each row advances 15 minutes, starting at midnight EDT. Missing floating-point values use NaN. A missing target can have a forecast. A zero report count means no valid observation.
- `recorders.json` stores separate hourly medians of sampled 15-minute vehicle counts, support and request boundaries. Directions can share a position. An empty hour is null.
- `manifest.json` binds the files, study, model metrics, clusters, conditional response and attribution to one content ID.

See the [model card](../../../models/traffic/README.md), [quality audit](../../../DATA_QUALITY_REPORT.md) and [source registry](../../../DATA_SOURCES.md) for reconstruction instructions, transformations and assumptions.
