# Source and data notices

The initial repository contains no explicit software license. This release adds no grant of permission for the original source code. The repository owner can specify a license separately. Third-party software, data, fonts, cartography and model materials retain their own terms.

## Where to look

- The [source register](DATA_SOURCES.md) records providers, file versions, license status, attribution, limitations and acquisition procedures. Inspect the source-specific README files in [data/sample](data/sample) and the [packaged file index](docs/FILES.md) for individual artifacts.
- NYC Taxi and Limousine Commission trip records and taxi zones, other NYC agency records, US Census Bureau estimates and cartography are credited to their respective providers. Trip record metadata lists the license as unspecified. This project uses derived summaries and a separate path for acquiring the original records.
- Road, network and place data include © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) under the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). See [network provenance](data/sample/osm-nyc/README.md) and the [routing methodology](docs/ROUTING.md).
- [Imagery and reference maps](docs/IMAGERY.md) have separate credits for Sentinel, Landsat and derived labels. The [environment studies](docs/ENVIRONMENT.md) describe additional weather, air quality, terrain and green-space sources.
- Python and JavaScript packages are identified in [uv.lock](uv.lock) and [package-lock.json](frontend/package-lock.json). The dashboard uses Inter and IBM Plex Mono through Fontsource. The [PDF generator](scripts/briefs) uses ReportLab’s bundled Bitstream Vera and standard PDF fonts.

Keep source attribution with exported maps and reports. Confirm permitted reuse for the particular artifacts, territory and purpose before external redistribution. No endorsement by a data provider or technology vendor is implied.
