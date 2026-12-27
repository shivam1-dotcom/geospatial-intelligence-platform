# Source register

The [NYC Taxi and Limousine Commission catalog](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) supplies monthly vendor records. These arrive with a publication delay. All dashboards over these files are historical. TLC does not guarantee completeness. Consult [NYC terms](https://www.nyc.gov/home/terms-of-use.page) and retain source attribution. Avoid inferring license terms from public availability.

| Source | Preflight contract | Resolution |
|---|---|---|
| [Yellow Taxi](https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_yellow.pdf) | January 2024 Parquet, 2,964,624 rows, tpep_pickup_datetime and tpep_dropoff_datetime are naive microsecond timestamps, PULocationID and DOLocationID int32, trip_distance and fare_amount double | Meter record, TLC zone |
| Green Taxi | January 2024 Parquet, 56,551 rows, lpep timestamp prefix and same zone identifiers | Meter record, TLC zone |
| [Zone lookup](https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv) | LocationID, Borough, Zone, service_zone. 264 and 265 are special codes | Zone |
| [Boundary archive](https://d37ci6vzurychx.cloudfront.net/misc/taxi_zones.zip) | Shapefile with PRJ for NAD83 New York Long Island in US survey feet | Polygon |

The default study covers January through June 2024. Validate actual downloads and schema variants on every run. Never assign a taxi-zone count to a precise lat/lon or H3 cell.

See [acquisition receipts](reports/tlc-receipts.json) for immutable digests, times, observed schemas and URLs. The [2024 Yellow Taxi catalog entry](https://data.cityofnewyork.us/Transportation/2024-Yellow-Taxi-Trip-Data/rwwi-khbc) marks the license unspecified. Raw trips and boundaries stay out of Git. [High volume for-hire](https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_hvfhs.pdf) uses pickup_datetime, dropoff_datetime, trip_miles and base_passenger_fare. Verify the file itself with `geomind data download --kind fhvhv` before use.

[NYC Open Data public-use guidance](https://cityofnewyork.github.io/opendatatsm/publicpolicies.html) describes access and attribution. The [offline derived product](data/sample/nyc/README.md) identifies the versions, aggregation and geometry changes. [TIGER roads](https://www.census.gov/cgi-bin/geo/shapefiles/index.php?layergroup=Roads&year=2024) use LINEARID, MTFCC, FULLNAME and RTTYP. [County shapes](https://www2.census.gov/geo/tiger/GENZ2024/shp/) use GEOID, STATEFP and COUNTYFP. Both inputs use EPSG:4269. The [cartography register](data/sample/nyc/cartography.json) records the acquired versions.

The backdrop subtracts 2024 TIGER/Line [area water](https://www2.census.gov/geo/tiger/TIGER2024/AREAWATER/) polygons of at least 100,000 reported square metres to avoid colouring the rivers as land. Checked HYDROID, AWATER, MTFCC and EPSG:4269 on input.

## Historical weather

The [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api) returned 4,680 UTC hours, December 20, 2023 through July 1, 2024. [Receipt](reports/weather-source.json). Requested (40.78, −73.97). Returned (40.808434, −74.0199) at 40 m elevation, one ECMWF IFS grid point at roughly 9 km resolution. This is a citywide proxy. GeoMind uses temperature (°C), relative humidity (%), wind (km/h), rain (mm), snowfall (cm) and WMO weather code. Precipitation is for the preceding hour. The IFS historical product is a gridded model estimate. The forecast evaluation never incorporates a future valid hour. A modeled 12-hour lag does not establish the original publication or revision history.

Weather data by [Open-Meteo](https://open-meteo.com/) and ECMWF, lagged and transformed for this study. See [attribution](https://open-meteo.com/en/licence) and [terms](https://open-meteo.com/en/terms). Data under CC BY 4.0. The public API is limited to non-commercial use. `geomind data weather` caches this fixed query and is separate from the offline demo. Commercial deployments need an authorized provider or plan.
