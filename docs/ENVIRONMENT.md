# Urban environment

Use the [source notes](../DATA_SOURCES.md#regional-environmental-observations), [receipts](../reports/environment-sources.json), [measurement audit](../reports/environment-qa.json) and [evaluation protocol](../EXPERIMENTS.md#environment-protocol) with this study. Its purpose is historical screening and method comparison. For current conditions and warnings use the appropriate local agencies.

## Reproduce the measurement archive

```sh
uv sync --locked --extra raster
geomind environment download
geomind environment prepare
```

With an activated environment, these commands acquire all 16 files and build four compressed Parquet tables plus a manifest in `data/silver/environment`. Optionally pass `--mirror DIRECTORY` to download to reuse original federal files by their exact published name. Only use a trusted, unmodified copy. The command fetches any missing files. Use `--refresh` to request new source versions while preserving the old content-addressed objects.

| Table | Grain and column definitions |
|---|---|
| pm25 | One site and local date. Station combines state, county and site codes with leading zeros. PM2.5 is the arithmetic mean of hourly samples in µg/m³. Preserve hours, percent, method, monitor occurrence code, event inclusion and original datum. |
| precipitation | One gauge and source day. `precip_mm` is daily precipitation in mm. `trace` indicates precipitation below the reporting threshold. M, Q and S flags and raw observing time preserve the reporting context. |
| deployments | One FloodNet sensor ID. Contains name, point, borough, installation and removal dates, tidal influence, local low-point offset in inches and a full-2024 deployment flag. |
| events | One episode per sensor and GMT start. End time, maximum depth in inches, duration and minutes above four inches. The ingestion verifies elapsed time to three seconds. |

All published point coordinates use longitude, latitude. NAD83 monitor coordinates are transformed to WGS84. Air quality uses a regional rectangle between 74.50° and 73.48° W and 40.28° and 41.18° N. The final series include sites in New York and New Jersey. A site can switch methods. The pipeline rejects unreviewed simultaneous qualifying monitors at the same site. A gap can reflect installation dates, reporting or the completeness screen. Missing days remain missing.

The study retains one slightly negative daily mean as published. It indicates measurement noise near zero. Displayed estimates and counts use explicit units. No individual health outcome or parcel-level flood diagnosis can be inferred from these data.

## How much can monitors tell us between stations?

Run `geomind environment interpolate`. The [study](../reports/interpolation.json) removes the target station and every other station within two kilometres. In particular, both Queens College records are removed together. It predicts the missing reading from the remaining **same-day** values. Separate next-day forecasts cannot use those contemporaneous values.

For [ordinary kriging](https://pro.arcgis.com/en/pro-app/3.6/tool-reference/spatial-analyst/how-kriging-works.htm) GeoMind assumes an unknown constant daily mean and a stationary isotropic covariance. Fit an exponential spatial component and an independent nugget using 2023 only, omitting the entire withheld group. Pairs need 45 shared days. Estimate a robust semivariance as half the squared median absolute difference divided by 0.67449², a Gaussian scaling convention. Fit nonnegative components over 64 scale candidates, weighting each squared residual by overlap. Enforce weights summing to one. The model-based error variance assumes this covariance is correct. It does not include parameter or instrument bias uncertainty.

Rank correlation of pair semivariance with distance on the full 2023 fit was 0.244. Permuting whole station locations 999 times with seed 42 gave a one-sided p of 0.116. The evidence fell short of the 0.05 gate for recommending kriging. Keep it as an experiment. The 2023 mean absolute error selected inverse distance with power 1. The frozen [configuration](../models/environment/pm25-spatial.json) includes that choice, geometry and input version.

| Method | 2023 selection MAE | 2024 MAE | 2024 inside display support |
|---|---:|---:|---:|
| Other station mean | 1.548 | 1.200 | 1.312 |
| Nearest | 1.875 | 1.323 | 1.438 |
| IDW power 1 | **1.506** | 1.123 | 1.256 |
| IDW power 2 | 1.530 | **1.091** | **1.250** |
| IDW power 3 | 1.592 | 1.108 | 1.305 |
| Ordinary kriging | 1.588 | 1.164 | 1.262 |

Units are µg/m³. All 4,636 test site-days use the same cases. The last column restricts the test to 1,720 cases inside the remaining station hull, within 12 km of one station and 25 km of at least four. The displayed field uses these same geometry constraints. The higher test skill of power 2 is a finding for future trials. Selecting it with these test data would bias performance estimates.

## One published day ahead

Run `geomind environment forecast`. The [next-day study](../reports/environment-forecast.json) uses a full calendar at each station. Shift observations before dropping rows. Train on 2023 station-days with available lag one and target, select by MAE on January through March 2024, calibrate on April through June and evaluate July through December. Issue forecasts when the previous observation is present even if the outcome will be missing. The paired comparison requires an observed outcome.

Use lags of 1, 2, 3, 7 and 14 days, prior means, maxima and coverage over 3, 7 and 28 days, prior regional means, annual phase, weekday and location. Ridge and logistic regression use training medians and scales. LightGBM uses 64 deterministic rounds up to nine leaves per tree. Compare against persistence, a seven-day mean and, for precipitation, a dry guess. Calibrate a symmetric 90% interval with the finite-sample absolute residual order statistic pooled by target. Bound precipitation below by zero. The wet-day classifier scores the probability of ≥1 mm using the mean squared probability error (Brier score). This threshold is a study convention.

| July–December 2024 | PM2.5, µg/m³ | Precipitation, mm |
|---|---:|---:|
| Paired site-days | 2,363 | 920 |
| Persistence MAE | 2.729 | 4.200 |
| Selected LightGBM MAE | 2.760 | 2.787 |
| Best test MAE, descriptive | 2.631 ridge | 2.699 always dry |
| Pooled interval coverage | 84.98% | 90.98% |

The selected monitor-only models have little decision value. The PM2.5 change relative to persistence is inconclusive. Precipitation MAE is 10.29 mm on wet days, when the interval covers only 63.91%. Wet-day Brier score was 0.1874 versus 0.1879 for a fixed training rate. Treat the estimates as a historical benchmark. Daily values assume a previous-day reporting schedule that these revised archives cannot establish.

## Does forecast information improve the precipitation model?

Run `geomind environment outlook` after the environmental download. The [separate experiment](../reports/precip-outlook.json) uses four gauges reporting 2400 throughout 2024–25. Teterboro lacks a consistent observation hour. The [Open-Meteo archive](../reports/outlook-sources.json) supplies hourly estimates at a nominal 48-hour lead. Sum the 24 preceding-hour amounts ending 06 UTC through 05 UTC the following day. This approximates a day in Eastern standard time. Repeating the **entire** study one hour earlier checks sensitivity. Missing any forecast hour removes that total.

Train on March through September 2024 using 856 gauge-days. Use the logs of one plus the two precipitation totals, their absolute difference, average, maximum and minimum. Fit a LightGBM conditional median for amount and a logistic regression for probability of at least 1 mm. Only these forecast inputs enter the predictions. Prior observed precipitation appears solely in the persistence baseline.

Calibrate on 368 gauge-days in October through December. Divide absolute residuals by one plus the square root of the two-model mean, expressed in mm. Take the finite-sample 90% residual order statistic separately at mean totals below 1, from 1 to below 10 and at least 10 mm. Their counts were 279, 64 and 25. The predeclared pooled fallback below 20 was unused. Restore scale at prediction time. Bound precipitation below by zero.

| Mean absolute error in mm | 2025, all 1,460 cases | 386 wet cases |
|---|---:|---:|
| Yesterday | 4.167 | 9.342 |
| Always dry | 2.500 | 9.325 |
| ECMWF IFS | 2.433 | 6.598 |
| NOAA GFS | 2.214 | 6.842 |
| Equal average | 2.158 | 6.121 |
| Learned median | **1.857** | **6.080** |

Compared with the average, the 14-day paired calendar-block 95% interval for the MAE difference was [−0.617, −0.062] mm. A UTC−4 day gave 1.960 mm for the median and 2.188 mm for the average. The predicted wet-day probability reduced Brier error from 0.1947 to 0.0997 relative to a constant training frequency. In the 20–40% bin actual occurrence reached 52.1%. Check [reliability by bin](../reports/precip-outlook.json) before interpreting these probabilities.

The 90% interval covered 88.0% overall and 78.8% of wet days. Real delivery timestamps remain unknown. This is a test of archived forecast information. Differences from the station-only experiment also reflect a different year and site set.

## Park proximity

After [preparing the site study](SITES.md), run `geomind environment parks` with the streets extra. This reads the January 2024 OpenStreetMap extract, resolves rings including interior exclusions, and selects park ways and multipolygons without a restrictive access tag. Unmarked access does not establish public entry. The point-only features are excluded from the polygon analysis. Compute straight-line buffers in EPSG:32618, union overlaps and intersect each with the tract land geometry.

The [results](../reports/parks.json) compare several residential support assumptions. At 500 m, spreading ACS residents uniformly over land yields 90.39% within reach of park area. Removing parks from the residential denominator gives 90.34% (about 7.79 million). A check on 14,493 tract land fragments gave 7.81 million using distance to polygon area and 7.21 million with the earlier point-based park inventory. The geometric representation and feature inclusion rules both differ. The metric ignores fences, routes, entrances, hours and access rights. The [derived database](../data/sample/osm-nyc/parks) is distributed under ODbL.

## Topography and recorded flooding

```sh
geomind environment terrain
python -m scripts.check_terrain
```

The first command requires the prepared 2022 tract land layer, municipal sensor tables and historical 3DEP inputs. For each 30 m cell centre, transform from EPSG:32618 to NAD83. Use bilinear interpolation on the native source cells and a fixed join at longitude 74° W. The GeoTIFF in `data/gold/environment/terrain.tif` contains elevation in metres, local depression in metres, slope percent and the terrain index. The mask excludes Census water.

The [protocol](../EXPERIMENTS.md#terrain-screening-protocol) ranks low elevation, local depression and gentle slopes within NYC land. Combine the three 0–100 ranks with fixed weights 40%, 40% and 20%. The score measures relative terrain characteristics. A score of 75 has no probabilistic interpretation. The model omits rain intensity, pipes, tides, obstructions, pumping, water routing and local drainage. Never use it for emergency decisions.

### What did the independent sensors show?

Compare sensor scores with 2024 recorded episodes at sites present for the entire year according to deployment metadata. AUC here measures ranking of sites with a report versus sites without one, scoring ties at one half. Sensor outages, site selection, street topography and obstructions can all distort the apparent agreement. Credit [FloodNet (New York University and The City University of New York)](../DATA_SOURCES.md#regional-environmental-observations).

| Cohort | Sites | With a report | Episodes | Screen AUC | Elevation alone AUC |
|---|---:|---:|---:|---:|---:|
| All | 78 | 30 | 580 | 0.678 | 0.768 |
| Tidal | 27 | 19 | 557 | 0.678 | 0.803 |
| Non-tidal | 51 | 11 | 23 | 0.536 | 0.565 |

**Decision** · Keep the [screen](../reports/terrain.json) exploratory. Most episodes came from tidal sites. Inland agreement was weak even when using a simpler low-elevation rank. The test cannot establish citywide predictive accuracy.

The source editions differ in 5,530 overlapping land cells, with absolute discrepancies of 0.50 m at the median and 2.44 m at the 95th percentile. Moving the join by ±0.001° changed the tract mean by up to 2.91 points. The map exposes the largest change from either variant. The independent [bilinear check](../reports/terrain-check.json) verifies the computation against each selected source. It cannot establish the accuracy of the underlying heights.
