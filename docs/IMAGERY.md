# Optical and thermal study

**Question** · Which land-cover patterns are stable enough to inspect at neighbourhood scale? The study covers a 30.72 km square in the New York metropolitan area. It includes New Jersey and parts of the five boroughs. Read the [attributions](../DATA_SOURCES.md), [source receipts](../reports/satellite-sources.json), [raster checks](../reports/satellite-qa.json) and [evaluation protocol](../EXPERIMENTS.md).

## Rebuild from the original sources

Use a separate environment or include other active extras in the sync command. Desktop commands below assume an activated environment.

```sh
uv sync --locked --extra raster --extra deep
geomind satellite download
geomind satellite prepare
geomind satellite clip data/silver/satellite/optical-2023.tif examples/central-park.geojson runs/park.tif --band red --band nir --band ndvi
```

The first command after sync retrieves nine STAC documents. It validates full band contracts before accessing the 42 windows and can resume after a failed source. An optional `--metadata-only --output runs/item-audit.json` skips pixel reads. Original STAC files and raw native windows stay in the content-addressed local lake. Their source coordinates, date, units, pixel hashes, exact windows and grid definitions are recorded. The polygon clip takes a single valid WGS84 GeoJSON polygon or multipolygon. Raster output preserves the source grid, CRS, bands, scales and nodata.

## Data dictionary

The analysis grid uses EPSG:32618 and a northwest corner of 571660 E, 4528340 N. The first pixel centre lies half a cell east and south. All files have internal CRS and affine metadata. Read them through [the grid functions](../geomind/satellite/grid.py) or apply the GeoTIFF scale after masking nodata.

| Name in `data/silver/satellite` | Encoding | Interpretation |
|---|---|---|
| optical-YYYY.tif | 1,536² × 10 signed 16-bit bands, scale 0.0001 | Blue, green, red, NIR, SWIR 1.6 µm and 2.2 µm surface reflectance followed by NDVI, NDWI, NDBI and EVI |
| source-YYYY.tif | 20 m unsigned byte | 1 primary scene, 2 later acquisition, 0 unusable |
| reference-YYYY.tif | 20 m unsigned byte | 1 water, 2 vegetation, 3 built area, 0 excluded |
| thermal-YYYY.tif | 1,024² × 3 signed 16-bit bands, scale 0.01 | Surface °C, ST_QA uncertainty in K, water indicator, all with −32768 raw nodata |

For Sentinel-2 keep scene classes 4–6 and erode that valid region by one 20 m cell using eight neighbours. Average each complete 2 × 2 block of 10 m samples and preserve 20 m SWIR. A single DN of zero invalidates its block. Apply the recorded scale and offset. Use a full six-band observation from the first qualifying acquisition on each pixel. The second scene fills gaps. This records a specific acquisition date at every usable location. Conditions can still vary across seams.

Retain negative reflectance residuals in the spectral bands and floor them at zero when forming ratios. For the following formulas, B, G, R, N and S denote blue, green, red, near infrared and the 1.6 µm shortwave infrared band. A normalized difference requires a denominator over 0.0001. EVI requires a denominator above 0.05 and a result within [−1,1]. Undefined optical values use −32768.

| Index | Formula | Interpretation |
|---|---|---|
| NDVI | (N − R) / (N + R) | Photosynthetically active vegetation signal |
| [NDWI](https://custom-scripts.sentinel-hub.com/sentinel-2/ndwi/) | (G − N) / (G + N) | McFeeters open water signal, potentially confounded by built surfaces |
| NDBI | (S − N) / (S + N) | Built-surface contrast, sensitive to exposed soil and dry surfaces |
| [EVI](https://www.usgs.gov/landsat-missions/landsat-enhanced-vegetation-index) | 2.5 (N − R) / (N + 6R − 7.5B + 1) | Vegetation signal with blue-band correction |

The [annual reference](https://planetarycomputer.microsoft.com/api/stac/v1/collections/io-lulc-annual-v02/items/18T-2023) is a classification of related imagery. Its file-values dictionary defines the labels. Combine trees, flooded vegetation, crops and rangeland. A class needs three agreeing 10 m cells to label a 20 m cell. Omit bare ground, snow, clouds and unresolved mixtures. This preferentially evaluates homogeneous areas.

For Landsat 8 use nearest native samples for both the thermal estimates and QA flags. Reject nonzero QA_PIXEL bits 0–5, saturation flags, fill, negative uncertainty and surface temperatures outside [−50,85] °C. Convert band 10 with DN × 0.00341802 + 149 − 273.15. Keep the water flag separately. Compare reported uncertainty thresholds, remembering that a lower uncertainty cutoff also changes the composition of the retained land. TIRS thermal sampling is 100 m even though USGS distributes these estimates on a 30 m grid.

Contains modified Copernicus Sentinel data 2018, 2023. Annual reference derived from Impact Observatory, Microsoft and Esri, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Landsat imagery courtesy of the U.S. Geological Survey.
