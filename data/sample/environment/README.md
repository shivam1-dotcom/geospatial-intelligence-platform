# Historical environmental sample

Run `geomind environment publish` after the [reproduction steps](../../../docs/ENVIRONMENT.md). The adjacent [manifest](manifest.json) records source versions, validations, attributions, evaluation periods, clocks and file digests. Its inventory excludes this note. This sample also needs the matching [Census map](../census) and [ODbL park database](../osm-nyc/parks).

| File | Contents |
|---|---|
| tracts.npz | Census GEOID, borough, estimated population and planar land reference points in EPSG:32618 divided by 1,000 for kilometres |
| terrain.npz | Tract elevation, depression, slope, score, maximum boundary sensitivity, bin edges, cell counts and land totals |
| heat.npz | Tract mean NDVI, NDBI, vegetation and built fractions, surface temperature, bin edges, quality-specific counts and support |
| residual.npy | Filtered September 2023 spatial error, in °C, for the eligible tracts |
| daily.npz | 2023–2024 site-day measurements, July–December 2024 historical predictions, 90% interval endpoints and ≥1 mm precipitation probabilities |
| quality.npz | Number of hourly readings supporting PM2.5, trace flag for precipitation |
| outlook.npz | 2025 four-gauge observations, archived forecast totals, median estimates, probabilities and interval endpoints |
| sensors.json | Deployment coverage, network details and year-specific recorded episode counts |
| events.json.gz | Recorded episode times in GMT, peak inches, duration and minutes above four inches, keyed by sensor ID |

NumPy files contain only typed arrays. Load with `allow_pickle=False`. Columns follow the listed stations or census order. A missing measurement uses NaN in NumPy and null in JSON. The first histogram bin is below the first edge. Each subsequent bin includes its lower edge.

## Sources and permitted use

Read [source and license details](../../../DATA_SOURCES.md#regional-environmental-observations) and the [imagery credits](../imagery). Derived from US EPA AQS, NOAA NCEI, USGS 3DEP and Landsat, US Census Bureau, modified Copernicus Sentinel data, Impact Observatory land cover via Esri, and [FloodNet (New York University and The City University of New York)](https://www.floodnet.nyc/data-downloads) via NYC DEP and NYC Open Data. Daily weather forecast totals and calibrations derived from [Open-Meteo](https://open-meteo.com/), ECMWF and NOAA under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See upstream terms before any new retrievals. Data rights remain with their respective publishers.

These historical analyses do not establish conditions at a home or address. For current conditions, consult the appropriate official agencies.
