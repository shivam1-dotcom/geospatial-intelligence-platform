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

## Land surface heat

Run these after the [imagery analysis](IMAGERY.md), Census preparation and terrain screen. Install the `raster` extra for the grid work and `research` for the regression.

```sh
geomind environment heat
python -m scripts.check_heat
geomind environment regress
```

**What the readings mean** · These are daytime Landsat surface temperatures in degrees Celsius. Thermal observations have roughly 100 m native support and are distributed on a 30 m grid. A roof, pavement or tree canopy can have a very different temperature from the surrounding air. The scenes differ in weather and visibility. Three snapshots cannot establish a warming trend or personal heat exposure.

### Regional comparison

The [design](../EXPERIMENTS.md#urban-surface-heat-protocol) pairs dense built and vegetated blocks within 3 km in the full 30.72 km image square, including land outside NYC. The trailing 120 m along the east and south edges do not form whole 300 m blocks. Require valid cloud, water and uncertainty masks. The table uses the main 4 K quality cutoff. The last column instead refers to the NYC land and ACS overlay, which covers only a portion of the thermal grid.

| Overpass | Matched built blocks | Distinct vegetated blocks | Mean difference, °C | 2.5–97.5% resampling range | NYC population with support |
|---|---:|---:|---:|---:|---:|
| Sep 3, 2018 | 1,635 | 126 | +6.41 | 6.07 to 6.75 | 57.3% |
| Sep 1, 2023 | 1,513 | 129 | +6.20 | 5.88 to 6.53 | 46.6% |
| Sep 3, 2024 | 1,602 | 137 | +5.55 | 5.18 to 5.90 | 54.8% |

Use 2023 optical and annual classes for the 2024 contrast. Resample 1.5 km groups of built blocks together over 1,000 draws. Reused comparisons, spatial dependence between groups, weather, land classification and sensor error limit interpretation of this range. The [3 to 5 K sensitivity runs](../reports/heat.json) matter. For 2023 the supported population varies from 10.2% to 63.7%, while the mean difference ranges from 5.84 to 6.20°C.

**Scenario** · Distribute tract residents uniformly across all land cell centres. For each temperature bin multiply its fraction of all tract land by the ACS population estimate. Keep missing land unknown. In the 2023 scene, 166,121 modeled residents coincide with measured surfaces of 35°C or more, among 4.02 million with support. Adding 2°C uniformly to the observed grid raises the count to about 1.05 million. This operation simply moves the cutoff. It has no weather dynamics or health interpretation.

### Why a spatial error model?

A linear regression of mean temperature against NDVI, NDBI, log(1 + population density) and projected coordinates left geographically clustered errors. On 1,129 eligible tracts, Moran's I was 0.450. A spatial error fit with six neighbours reduced filtered residual I to −0.029 (499 permutations, descriptive p = 0.098). AIC fell from 3,415 to 2,897 on the same observations.

Use standardized predictors, a symmetrized nearest-neighbour graph with row normalization and a Gaussian error u = λWu + ε. The graph has three components. The likelihood includes a sparse log determinant as in the [PySAL spatial error discussion](https://pysal.org/spreg/notebooks/15_ML_estimation_spatial_error.html). A separate [spreg.ML_Error](https://pysal.org/spreg/generated/spreg.ML_Error.html) fit on 200 sampled tracts with rebuilt weights agreed to better than 10⁻⁸ across all parameters. Reported standard errors condition on the estimated λ. Permutations after fitting are diagnostics and do not give exact tests of model validity.

[Specification checks](../reports/spatial-error.json) show why individual coefficients call for caution. With both indices, 0.1 higher NDVI is associated with 1.23°C lower surface temperature, ranging from 1.15 to 1.25°C lower for four to eight neighbours. Adding mean tract elevation changes this to 1.16°C lower. NDVI and NDBI correlate at −0.971. Removing NDVI flips the NDBI coefficient from −0.56 to +1.71°C per 0.1. Avoid using these unstable associations as intervention effects.

## Publish a portable study

After all of the above steps, run `geomind environment publish`. The default [release directory](../data/sample/environment) includes an array dictionary and content manifest. Use `--target` to build an alternate release. The publisher requires the matching standard [census](../data/sample/census) and [park](../data/sample/osm-nyc/parks) bundles. It checks the per-tract GEOID order, population, land cell totals, forecast support, gauge trace flags, monitored hours and sensor counts before exposing a manifest. Retain these three bundles together.

## Query a release

Start `geomind serve`. Paths below use the `/api/v1/environment` prefix. The read-only study accepts a viewer key when access controls are enabled. Override the package locations with `GEOMIND_ENVIRONMENT`, `GEOMIND_CENSUS` and `GEOMIND_PARKS` if required.

```sh
curl http://127.0.0.1:8000/api/v1/environment/context
curl -H 'Content-Type: application/json' -d '{"layer":"heat","year":2023,"borough":"Brooklyn","qa":4,"cutoff_c":35,"offset_c":2}' http://127.0.0.1:8000/api/v1/environment/study
```

| POST study layer | Controls | Interpretation |
|---|---|---|
| heat | year 2018, 2023, 2024 · qa 3, 4, 5 · cutoff_c 20 to 50 · offset_c −5 to 5 | 0.5°C steps. The shift affects only the scenario counts. The matched contrast always describes the regional image. Filtered residuals exist for 2023 at 4 K only. |
| air | day in 2023–24 · method selected, nearest, idw_1, idw_2, idw_3 or ordinary_kriging | Station observations, independent next-day hindcasts and same-day interpolated PM2.5. Mask out unsupported tract reference points. The kriging covariance uses all of 2023 and is retrospective. |
| rain | day in 2023–25 | Individual gauge totals, flags, forecasts and ≥1 mm wet probabilities. No tract interpolation of these sparse local totals. |
| terrain | threshold in multiples of 5 · cohort full_2024, 2024 or 2023 · sites all, tidal or non_tidal | Cells meeting the terrain cutoff. Maximum absolute sensitivity of tract mean to alternate tile joins. Deployment and episode filters affect markers only. The validation table always covers citywide full-2024 sites with the selected tidal designation. |
| parks | radius_m 300, 500, 800, 1000, 1500 · residential_only true or false | The optional sensitivity mask distributes residents on land outside mapped parks. It does not identify residential buildings. |

For all but rain, pass a `borough` name or use the NYC default. Match the `geoid` array and `census` version to the map at `/api/v1/census/tracts`. Outside the selection all tract fields are null. Air measurements always include regional monitors as the interpolation uses sites across borders. A null exposure count on an unobserved tract is distinct from zero observed residents above a threshold.

- GET `/series?layer=rain&station=USW00014732&day=2025-10-30&days=31` includes the end day. Use a station ID from a study on the same date. Target dates select the observation and forecast product. Series truncate at archive boundaries.
- GET `/episodes?sensor=Q-beach-84-st-0me680&year=2023` lists recorded events by start year, with GMT stamps and duration.
- GET `/parks` supplies the ODbL map geometry with credit to [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

## Dashboard walkthrough

Open **Environment → Heat**, then move Shift to +2°C and switch between baseline and scenario counts. The denominator and quality cap appear above the comparison. Select **Thermal coverage** to see where the image is incomplete. Select **Air** to compare a day with nine reporting locations (June 7, 2023) to one with thirteen (July 5, 2024). Under **Rain**, August 6, 2024 illustrates a large station-only forecast miss. October 30, 2025 uses the separate archived-forecast study. Click a prior day on the history chart or use arrows and Enter. **Flood** includes sensor episode tables. **Parks** can display the actual park polygons above the estimated proximity layer.

![Heat study with adjustable threshold and shift](screens/environment.png)

![Green space proximity and mapped park areas](screens/parks.png)
