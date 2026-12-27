# Offline NYC study

GeoMind aggregates derived from [NYC TLC Yellow Taxi trips](https://data.cityofnewyork.us/Transportation/2024-Yellow-Taxi-Trip-Data/rwwi-khbc) and [TLC taxi zones](https://data.cityofnewyork.us/Transportation/NYC-Taxi-Zones/d3c5-ddgc). January–June 2024, processing version and hashes in snapshot.json. Source attribution and modifications follow [NYC Open Data public policies](https://cityofnewyork.github.io/opendatatsm/publicpolicies.html). The City supplies data without a guarantee of accuracy. No City endorsement is implied.

Filtered mapped pickups and usable arrivals, aggregated into UTC 15-minute counts. The -1 sentinel means missing. Geometries joined by LocationID, projected then simplified by 14 metres, rounded to five decimal places and exported in WGS84. Display geometry is unsuitable for cadastral work. Flow files retain at most 16 most common destinations per origin. Trip-level files are excluded.

The offline backdrop derives from [Census Bureau TIGER/Line roads](https://www.census.gov/cgi-bin/geo/shapefiles/index.php?layergroup=Roads&year=2024) and 2024 county cartographic boundaries. Regional crop, classes and simplifications are in geomind/ingestion/cartography.py. See cartography.json for dates and attribution. Base lines are decorative geography without traffic, legal direction or speed. Geographic labels are editorial map annotations.

Regenerate from a prepared full profile with `geomind publish --profile full --basemap --output data/replay`. Use a new destination to preserve the reference snapshot.

The optional graph challenger has its own manifest and compressed archive. `challenger.json` describes the 2,877 common June issues. Each of the three arrays in `replay-stgcn.npz` is issue-major with columns in snapshot zone order. Graph output is withheld at issues without a full 60-minute window, even for its shorter heads. The archive is distinct from the original six-model selection.

`analysis.parquet` holds the complete repaired polygons in WGS84 with zone IDs and full-precision anchor coordinates. API intersections and Copilot point queries use this GeoParquet source. In-browser drawing and rendering use the lighter simplified GeoJSON. A boundary selection may differ at the display scale.

The [patterns archive](patterns/manifest.json) contains complete, reconciled trip-pair and distance counts by pickup period. It supplements the top-16 rankings without changing any training input. See [definitions, coverage and rebuild instructions](../../../docs/MOBILITY.md).
