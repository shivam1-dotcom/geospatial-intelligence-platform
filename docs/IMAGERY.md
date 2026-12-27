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

## Training and spatial evaluation

```sh
geomind satellite train --model random_forest
geomind satellite train --model unet
geomind satellite train --model deeplabv3plus
geomind satellite train --model segformer
geomind satellite train --model siamese
```

All fits use the same [spatial split](../reports/image-split.json). The first fit also exports the split raster. Background label 0 is ignored in loss and evaluation. Standardize each of the ten bands using valid cells from the training cores on both dates. Replace missing values with that training mean. For the forest use normalized pixel features with a fixed training sample, then compare initial and class-balanced fits on all validation labels.

The [architectures](../geomind/satellite/vision.py) are compact implementations of published designs. They have original weights fitted locally and make no claim of parity with the papers' experiments.

- [U-Net](https://arxiv.org/abs/1505.04597) joins encoder and decoder features at matched resolutions through three upsampling levels.
- [DeepLabV3+](https://arxiv.org/abs/1802.02611) uses a small separable convolution encoder, an image pooling path, three atrous rates matched to the 8 × 8 latent grid and a low-resolution skip path.
- [SegFormer](https://arxiv.org/abs/2105.15203) uses four overlapping embedding stages, spatially reduced self-attention, depthwise feed-forward mixing and a pointwise multiscale decoder.
- [Siamese differencing](https://arxiv.org/abs/1810.08462) shares the full U-Net encoder across dates and decodes the absolute feature differences. The binary task detects change in either direction. Estimating a transition's direction requires the two independent land maps.

Train with fixed seed 42 and batches of eight 64 × 64 patches. Apply a common random quarter turn and reflection to all bands, dates and targets. Use inverse square-root class frequency in cross-entropy. For paired change add 0.3 times the soft foreground Dice loss. AdamW uses weight decay 0.001 and a cosine learning-rate schedule. Choose checkpoints using non-overlapping validation patches, with four epochs of patience and a ceiling of twelve. Re-evaluate the chosen weights on overlapping windows, blending probabilities with a separable Hann taper bounded below at 0.05 and a 32-cell step. Use the stitched validation results for model selection. In paired detection choose the positive-class F1 threshold on stitched validation only, then freeze it. No test tile contributes pixels to a validation prediction.

Each fit publishes a [machine-readable report](../reports/satellite) and lossless numerical weights. The tests include date-exchange symmetry, alignment under rotations and reflections, ignored pixels, backpropagation in every branch, and serialization. These are compact CPU experiments. Small-scale objects, mixed cells and a single pair of dates impose limits on any use for planning.

## Generate and audit the interactive map

After preparing the observations and obtaining the weights and fit reports, run

```sh
geomind satellite analyse
geomind satellite publish
python -m scripts.check_atlas
```

The analysis checks the input split and artifact hashes. It replays stitched held-out inference before computing regional maps. The [comparison](../reports/imagery.json) includes the confusion matrices, positive-class prevalence, held-out numbers and whole-region descriptions. The [model card](../models/satellite) explains their limits.

| File in `data/gold/satellite` | Values |
|---|---|
| classification-YYYY.tif | 1 water, 2 vegetation, 3 built, 0 missing |
| strength-YYYY.tif | Maximum class score, scale 0.0001 |
| change-score.tif | Paired change score, scale 0.0001 |
| transition.tif | 1 neither rule, 2 class difference alone, 3 paired alone, 4 both, 5 review subset, 0 missing |
| split.tif | 1 train, 2 validation, 3 test, 0 guard band |

Publish transforms each display cell centre back to the native study grid and selects its containing pixel. This creates an aligned 1,536 × 1,536 Web Mercator view. Discrete labels retain their categories. The quantitative PNGs use bounded bins and transparent missing values. The nearest-cell API reports those same bins. Use native-grid GeoTIFFs for statistics and area. The [independent check](../reports/atlas-check.json) queries projected map centres against source files for a class, an index, temperature and review flags.

Use the local `/api/v1/satellite/context` catalog, fetch its exact `/layer/{name}` resources and inspect coordinates with `/api/v1/satellite/inspect?lon=-73.97&lat=40.78`. The browser can operate from the included [offline copy](../data/sample/imagery) alone.

## Compare the dates

![Aligned before and after comparison](screens/satellite.png)

Open **Satellite** to swipe between both dates. Drag the central handle or use arrow keys, Home or End. Select **Indices** for [the same extent in NDVI](screens/indices.png). Click any covered location for the acquisition dates, reference labels, scores and index values. Open **Change** to compare the estimates on common support. Jump from a flagged review area to the original imagery. Export analysis downloads the view settings, sampled location, study identifiers, dates, evaluation and attributions.

## What changed inside the taxi zones?

Run `geomind satellite summarize` with the raster extra after both imagery publication and the full mobility publication. See the [paired area dictionary](../data/sample/imagery-zones/README.md), [zonal reducer](../geomind/satellite/zonal.py) and [result](../reports/imagery-areas.json). It is possible to get different answers to an apparently similar question simply by changing the geography.

| Spatial support | Matched cover area | Model vegetation net | Reference vegetation net | Mean NDVI in 2018 → 2023 |
|---|---:|---:|---:|---:|
| Entire regional footprint | 912.0792 km² | −10.7508 km² | −0.1344 km² | 0.2348 → 0.2325 |
| Observed portions of TLC zones | 447.1164 km² | −5.9060 km² | +0.3408 km² | 0.2899 → 0.2919 |

The second row covers 224 of 263 zones to some extent. It does not represent all NYC land. The full-scene result includes western areas outside NYC. NDVI uses 2,307,470 matched cells regionally and 1,129,789 matched cells inside TLC boundaries. The stricter four-label intersection for class areas has 2,280,198 and 1,117,791 cells respectively. Spectral greenness and a discrete vegetation label are different quantities. Direction disagreements remain unresolved, and even agreement cannot establish physical change. Labels and spectral data are correlated.

`pytest -q tests/test_satellite_zonal.py` checks the released transition sums and support bounds. With native rasters present it regenerates the table, independently identifies cell centres inside Times Square with Shapely and compares paired NDVI sums.
