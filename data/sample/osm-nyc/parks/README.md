# Park proximity

© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Derived database with modified, simplified geometry. Source snapshot January 1, 2024 from Geofabrik. Public Census land boundaries from TIGER/Line 2022. Preserve attribution, source availability and database licensing when redistributing. Regenerate from [source](../../../../geomind/environment/parks.py) with `geomind environment parks`.

`parks.geojson.gz` contains the 2,054 park areas simplified at four metres for display. `proximity.npz` contains GEOIDs and distance-band fractions. Whole-tract fractions are named `within_METRES`. The `outside_METRES` sensitivity measure excludes the mapped park area from the residential denominator. Both estimates use original boundaries before display simplification.

[Methods and limitations](../../../../docs/ENVIRONMENT.md#park-proximity).
