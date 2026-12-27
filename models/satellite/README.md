# Regional cover and change model card

Use the models to compare broad land classes in the [study grid](../../docs/IMAGERY.md) and prioritize visual review. They have no independent field validation. They cannot identify buildings, events at individual properties, permits or verified development.

The inputs are paired August 2018 and 2023 Sentinel-2 mosaics on a 20 m grid. Each date uses six reflectance bands and four spectral indices. Annual labels come from a separate classification of related Sentinel-2 observations. Stronger agreement on large homogeneous areas may obscure errors on small or mixed features. Both years for a given location always belong to the same spatial split. All neural weights were trained from scratch. Load the numerical forest archive or Safetensors files through [the checked loader](../../geomind/satellite/study.py). The [fit reports](../../reports/satellite) contain preprocessing constants, hashes, training parameters, timing and per-class metrics.

**Land cover** · SegFormer led on stitched validation mean intersection over union (0.8754). On 800,028 held-out date pixels it achieved 0.8756. Vegetation IoU was 0.6949 with precision 0.7941 and recall 0.8476. Its maximum class score is uncalibrated. The published regional grids include locations used for training. Only the held-out cores measure spatial transfer.

**Change** · On 394,894 paired holdout locations, 2,500 labels changed. An always-stable rule is already 99.37% accurate. Positive-class F1 is more informative here. Siamese differencing scored 0.1204 at its frozen validation threshold. Comparing the two predicted maps scored 0.1496. Agreement between both rules improved precision to 0.1788 but retained only 5.88% of labeled changes. These are descriptive comparisons on one geographic holdout.

The stricter vegetation-to-built review rule flagged 213 held-out cells. Only 66 matched that transition in the annual maps. The two sources disagree even on the sign of net built change over their shared footprint. Obtain independent multi-date labels and measure transfer across years and regions before drawing conclusions about urban growth.

See [full matrices and region estimates](../../reports/imagery.json). Contains modified Copernicus Sentinel data 2018, 2023. Annual labels adapted from Impact Observatory, Microsoft and Esri, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
