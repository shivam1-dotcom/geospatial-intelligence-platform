# Paired land cover by TLC zone

The [imagery archive](../imagery/README.md) supplies image and model provenance. [Taxi zone geometry](../nyc/README.md) sets reporting boundaries. The full-precision polygons are reprojected to UTM 18N. Pixel centre assignment favors the smallest zone ID on ties. Zone 0 is an accounting bin for all remaining regional pixels and is excluded from any taxi-zone request.

`areas.json` has 264 rows. `model` and `reference` contain 3×3 transition matrices in **cell counts** from 2018 rows to 2023 columns. Each axis is water, vegetation and built. A cell covers 0.0004 km². Use only paired support in both versions. `grid_cells` counts all cells in the scene assigned to the zone. `common_cells` counts those with all four labels. Each entry of `ndvi` is a sum over locations with valid NDVI in both years, including water. Divide by `ndvi_cells` to obtain each mean. Do not average zone means. `area_km2` describes the complete zone polygon, including any part outside the footprint.

Contains modified Copernicus Sentinel data 2018 and 2023. The annual reference adapts [Impact Observatory, Microsoft and Esri land cover](https://planetarycomputer.microsoft.com/dataset/io-lulc-annual-v02) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Changes include class aggregation, masking and tabulation over paired cells. This derived reference also uses Sentinel observations. Its differences are a sensitivity check. Neither classifier is field evidence. No inference that a specific parcel changed follows from these tables.

Run `geomind satellite summarize` after rebuilding the inputs in the [imagery study](../../../docs/IMAGERY.md). Deployment reads this table without GDAL.
