# Experiments

Preregistered main comparison uses January–April training, May validation and calibration, June testing. Choose on validation MAE. Report forward pickup count errors, interval quality, and simulated fleet outcomes separately.

Reference run command: `geomind train --profile full`. Model options frozen before scoring include 120 Poisson LightGBM rounds, 48 leaves, learning rate 0.085, row cap 400,000 per horizon, seed 42 and two CPU threads. The comparison set is previous available 15-minute rate, previous day, previous week, historical zone-time average, Poisson regression and LightGBM. Test results cannot change selection.

The full [machine-readable run](reports/forecast-run.json) and [model card](MODEL_CARD.md) provide counts, definitions, uncertainty, subgroup results and selected parameters. Checks recompute all 18 MAEs from held-out arrays. Forecasting is a historical as-if stream. A 15-minute delay is a design assumption, not TLC publication latency.

## Paired fleet experiment

Run `uv run python scripts/fleet_study.py` from the project root. [Rows](reports/fleet-paired.csv) and [study configuration](reports/fleet-study.json) are versioned. In each of 30 June dates at 08, 12, 18 and 22 local time, predict one hour and reset a synthetic fleet of 1,500 cars from lagged arrivals. Generate a common stream from observed pickup volumes and training OD summaries for each seed (11, 42, 97). Only the scorer sees realized counts. Means below weight all 360 scenarios equally. A 5,000-draw percentile bootstrap resamples dates, keeping each day's times and seeds together.

| Policy | Requests served | Empty km | Modeled cost ($) | Served vs stay, 95% paired interval |
|---|---:|---:|---:|---:|
| Fixed stock | 4598.55 | 0 | 0 | Reference |
| Uniform target | 4240.24 | 1318.65 | 1569.20 | −390.52 to −326.12 |
| Zone-time mean | 4667.94 | 397.20 | 472.67 | 56.23 to 82.95 |
| Point forecast | 4674.97 | 381.41 | 453.88 | 66.91 to 85.91 |
| Risk adjusted | 4657.45 | 287.60 | 342.25 | 51.98 to 66.32 |

The average gain for the point forecast over the historical target is 7.04, with a paired interval from −4.30 to 18.33. This does not establish superiority. Relative to staying put, each extra modeled service costs about $5.94 in repositioning under the assumed rates. This excludes driver compensation, revenue, additional loaded travel and welfare effects. The conclusion depends on lagged starting supply, no queue, truncated destination support, duration model and linear travel approximations. The bootstrap captures variation among these dates, not external validity, temporal dependence across dates or a causal intervention effect.

## Neural comparison protocol

Freeze the mobility reference. Run `uv run --extra deep python scripts/neural_study.py --profile full` after `geomind data weather` and `geomind spatial build-graph --profile full`. Use the same development and test boundaries as the reference. Preserve the same study graph, reporting lag, 1,536 training times per seed without replacement, 263 nodes, six epochs, width 16, dropout 0.1, batch 16 and AdamW optimizer for each paired full-data contrast. Compare connectivity and delayed IFS inputs in a 2 × 2 design with seeds 42, 11 and 97. Include GRU and TCN controls at seed 42. Choose the epoch minimizing average horizon-normalized MAE at hourly validation issues only. Calibrate prediction bands on May 17–31. Use common issue rows for all three heads so that the shorter-horizon tests end just before their single-head counterparts. Compare with the archived boosters and seasonal history on exactly those rows. Keep reference decisions unchanged. The smaller January experiment uses 768 issue times, four epochs and one seed, and evaluates additional temporal and graph families separately.

After each factorial completes, run `uv run python scripts/neural_results.py --profile full`. It joins single-head reference predictions by (time, zone) and rejects unpaired windows. Average daily absolute-error sums across seeds before calculating each delta. A circular three-day block bootstrap (5,000 replicates, seed 42) keeps all zones and leads in each date together. It weights days by eligible counts and handles partial final days. A negative MAE difference favors the first estimator. Intervals quantify variability across this period conditional on the fitted models. They do not reflect retraining uncertainty, causal effects or multiplicity adjustment. A two-sided Moran permutation test checks queen-weighted spatial structure in mean zone residuals.

## Tabular challengers and transfer

Use `uv run --extra research python scripts/tabular_study.py --profile dev` after processing January data and downloading the weather archive. Use the full profile for June. The full protocol applies a common 400,000 example training cap and three seeds to 60-minute LightGBM feature contrasts. The standard, no-neighbour and 12-hour lagged IFS models use identical input indices for a given seed. Node coordinates, recent local observations and calendar features are held fixed. Weather is a single-grid delayed estimate. The protocol cannot evaluate archived weather forecast vintages. The negative binomial model estimates a moment-based NB2 dispersion from training-only residuals, then optimizes the ridge-penalized likelihood. It reports separate parametric and calibrated interval coverage. XGBoost and CatBoost have count objectives. The random forest is depth- and sample-bounded.

Geographic transfer excludes every training, validation and calibration row from the held borough. Drop zone ID and all neighbour summaries to avoid passing target-area observations into training. The warm-start model can see the target area's already reported pickup history at each new issue. The cold-start model sees only projected coordinates, area, airport distance and calendar fields. Both are scored on the same locations. Post-hoc volume strata can use archived counts for descriptive grouping only. Inspect the absolute errors as well as the difference. A gain from recent local counts does not show that the model transfers accurately without them.

### January development run

All 11 [candidate and holdout runs](reports/tabular-dev.json) completed after explicitly serializing numeric daily arrays. The 58-zone sample is intentionally narrow. The regular 60-minute candidates share 38,802 held-out zone windows. XGBoost MAE was 10.844, LightGBM 11.074, LightGBM without neighbour signals 11.189, weather-augmented LightGBM 11.239, random forest 11.436, CatBoost 11.656 and NB2 13.836. The paired interval for change after adding delayed weather included zero. Do not infer a citywide ranking from this small profile.

The geographic holdout covered three Queens and four Brooklyn zones in this subset. Queens MAE rose from 20.106 with local lags to 95.305 without local history. Brooklyn rose from 1.726 to 15.180. Geographic extrapolation without recent observations was quite poor. The two transfer designs differ in input availability and remaining operational feasibility. Only seven evaluation dates were available, too few for a precise assessment.

## Beyond the reference horizons

Use `uv run --extra research python scripts/temporal_study.py` after a complete full-profile reference training. Run individual groups via `--methods sarima rolling quantile 180 1440`. Keep the existing latest reference model unchanged.

- Citywide SARIMA fits a seasonal difference on log hourly counts with ARMA(1,1) dynamics, drift and a 24-hour period. At 18:00 the 17:00–18:00 hourly total is still unavailable, so the seasonal prediction is two steps beyond the latest complete reported hour. An independent test compares this calculation against a filter cut off at the issue. Sum zone forecasts only for an explicitly labeled operational comparison. The archive model can use more recent quarter-hours.
- Use expanding chronological origins at the start of March and April, with the previous months for training. Score hourly origins before the next embargo, cap each training fold at 100,000 rows and use eight seeded Optuna trials, including the reference parameter set. No May or June outcomes enter that search.
- Estimate 5th, median and 95th quantiles separately. Preserve a count of crossings before rearrangement. Use nonnegative sorting, then a nonshrinking split-conformal correction on the May calibration period. Inspect airport coverage separately.
- Store longer-window experiments outside the dashboard registry. A previous-day 24-hour window usually cannot be known at the specified issue time. The day baseline uses the documented persistence fallback when seasonal data are unavailable.

### Citywide results on June 2024

The [25 fitted comparisons](reports/tabular-full.json) use the same frozen dataset and deterministic per-seed sampling. These exploratory comparisons followed the initial reference release. Reusing June to identify another promising model does not provide an independent confirmation of its future advantage.

| Seed 42, standard features | 15 min MAE | 30 min MAE | 60 min MAE | 60 min coverage |
|---|---:|---:|---:|---:|
| LightGBM reference | 1.184 | 1.970 | 3.448 | 89.95% |
| XGBoost | 1.128 | 1.866 | 3.222 | 90.08% |
| Random forest | 1.161 | 1.947 | 3.409 | 90.09% |
| CatBoost | 1.183 | 1.999 | 3.540 | 90.16% |
| NB2 | 1.343 | 2.341 | 4.220 | 89.81% |

Averaging the daily absolute errors for seeds 42, 11 and 97 before the block bootstrap gives the following 60-minute contrasts. Negative change means that the first design makes fewer errors. Brackets indicate 95% intervals across resampled dates.

- **Neighbour lags** reduced MAE by 0.0104 pickups per zone-window [−0.0175, −0.0029] compared with removing the two neighbour features. Only 22 of 30 dates improved. Seed 42 individually favored the smaller model by 0.0043. The aggregate improvement is small. The standard seed 42 model still leaves spatially structured residuals (mean zone bias Moran's I 0.310, permutation p = 0.001).
- **Weather** increased MAE by 0.0419 [+0.0143, +0.0735]. Ten dates improved. A single grid point, measurement latency and a single test month limit generalization. This cannot determine whether issuing actual forecasts of upcoming conditions would help.
- **Unseen geography** compares two refits at seed 42, each excluding the target borough. Local histories reduced MAE from 7.311 to 1.948 in Queens (change −5.364 [−5.563, −5.153]) and from 1.791 to 1.020 in Brooklyn (−0.771 [−0.816, −0.728]). Both improved on all 30 dates. Even warm transfer missed the nominal 90% band in both areas, with 87.35% and 86.47% empirical coverage respectively. Recalibration merits testing before transferring any pickup service.

The report stores means of absolute LightGBM TreeSHAP contributions on the raw log-rate scale. Correlated histories can redistribute credit between features. No attribution establishes a causal effect.

### Extended study findings

| Forecast unit | Validation choice or design | June MAE | June observations | Empirical coverage |
|---|---|---:|---:|---:|
| [Citywide hour](reports/extended-sarima.json) | SARIMA | 699.144 | 720 | 86.39% |
| Citywide hour | Previous week | 641.679 | 720 | — |
| Citywide hour | Sum of reference forecasts | 375.242 | 720 | — |
| [Zone hour](reports/extended-quantile.json) | Quantile median | 3.527 | 756,651 | 93.29% |
| [Zone 3 hours](reports/extended-180.json) | LightGBM | 8.619 | 754,547 | 89.76% |
| [Zone 24 hours](reports/extended-1440.json) | Log-linear Poisson | 56.050 | 732,455 | 87.33% |

- The seasonal time-series model had a 57.465 higher MAE than previous week, with a paired 95% interval [−174.262, 280.923] that includes zero. It underperformed the finer-grain summed zone model by 323.902 [209.497, 442.924]. This comparison mixes information availability and algorithm differences. The separate [hourly export](reports/hourly-forecast.csv) makes the aggregation explicit.
- Quantiles crossed before rearrangement on 1.12% of held-out rows. The calibration correction was zero. Width averaged 15.789, with airport coverage 87.15%. Wider aggregate bands still left airport gaps.
- Three-hour LightGBM improved on the previous week MAE of 10.612. At 24 hours the simpler Poisson model led in May, yet LightGBM achieved 52.473 on June data. Retain the prespecified May selection to illustrate this rank reversal. Many rolling 24-hour windows overlap and cannot count as independent replicates.
- The [forward search](reports/extended-rolling.json) chose 96 leaves, 180 minimum examples per leaf, learning rate 0.11350 and 160 rounds with March–April mean MAE 3.241, against 3.352 for the reference settings. Selection used these two folds. This score is optimistic as an estimate of generalization. No dashboard model changes result from tuning.

## Matched graph study

Run `uv run --extra deep python scripts/neural_study.py --profile full` after constructing the graph and weather panel. Run the tabular study, then `uv run python scripts/neural_results.py --profile full --tabular`. Repeat with `dev` for the development architectures. The paired evaluation reads checksummed predictions and verifies the common run, full zone ordering and actual timestamp indices.

Each June comparison has exactly 2,877 issues and 263 zones, or 756,651 examples per horizon. Restrict all model heads to the joint window. Scores here can therefore differ from single-head replay. The graph and identity rows average absolute errors over three separately fitted seeds. The other estimators each have a single fit. See the [reproducible daily contrasts](reports/neural-full.json) and [individual fits](reports/neural-full.csv).

| Model | 15 min MAE | 30 min MAE | 60 min MAE |
|---|---:|---:|---:|
| Previous week | 1.561 | 2.606 | 4.435 |
| LightGBM | 1.184 | 1.970 | 3.448 |
| XGBoost | 1.128 | 1.866 | 3.222 |
| STGCN on four static and one dynamic support | 1.150 | 1.903 | 3.315 |
| Same architecture with self edges | 1.171 | 1.950 | 3.417 |
| STGCN plus delayed weather | 1.184 | 1.971 | 3.455 |
| Self edges plus delayed weather | 1.178 | 1.965 | 3.448 |
| Temporal convolution | 1.172 | 1.954 | 3.427 |
| GRU | 1.197 | 2.026 | 3.585 |

For next-hour demand, subtract the second estimator's MAE from the first. The same three-day paired block method applies to all rows.

| Contrast | Difference | 95% interval | Dates favoring first |
|---|---:|---:|---:|
| Graph minus self only | −0.102 | [−0.132, −0.070] | 29/30 |
| Graph minus LightGBM | −0.132 | [−0.192, −0.074] | 24/30 |
| Graph minus XGBoost | +0.093 | [+0.045, +0.147] | 7/30 |
| Graph with weather minus graph | +0.140 | [+0.092, +0.185] | 6/30 |
| Graph with weather minus self with weather | +0.007 | [−0.042, +0.054] | 14/30 |

Connectivity helped in the primary no-weather comparison. The evidence with delayed weather is inconclusive. XGBoost outperformed the graph here. The two families have different inductive biases, training sample designs and budgets. The graph has recurrent history and shared multi-horizon supervision. The tabular booster is fitted separately per horizon. This study cannot establish a general ranking of the model families. Repeated use of the June sample also limits conclusions about the future.

The [12 January fits](reports/neural-dev.csv) add compact LSTM, fusion transformer, N-BEATS, GCN, GAT and DCRNN designs. They scored 12.075, 11.806, 11.239, 11.317, 11.267 and 11.839 MAE respectively at 60 minutes. On this small subset (38,802 common windows) the graph minus XGBoost difference of +0.205 had a wide [−0.469, +0.955] interval. Treat these as architecture checks. [All daily statistics](reports/neural-dev.json).

## Transport · major-road link reports

[Methods, assumptions and results](models/traffic/README.md) · [Machine-readable study](reports/traffic-study.json) · [Profile and response statistics](data/sample/traffic/manifest.json)

Classify a quarter as slow when speed is below 60% of its own link's May 85th percentile. In the June test, 49.55% of observed weekday peak quarters (07–10 and 16–19 local) qualified, versus 28.08% of remaining weekday quarters and 26.73% of weekend quarters. These are observed link-quarters, with no volume weighting. For each link, build a May weekday/weekend reference from the 15-minute clock median, collapse to hourly ratios, then fit five K-means groups (20 starts, seed 42). The silhouette of 0.220 indicates weak separation. A delay score uses the travel-time deviation from its May slot median divided by the largest of 1.4826 MAD, 15 seconds and 10% of the median. Flag positive deviations of 3.5 or more for investigation.

Fit a non-negative first-order autoregression on log deviations from the training clock, clipped to ±2. The one-hop term pools available endpoint neighbours. Scale coefficients when necessary to limit total persistence to 0.99. For a one-time shock, apply this operator to a log change for up to eight steps, holding the unshocked path fixed. On 112,424 paired test windows the log MAE was 0.14456 versus 0.14334 without the spatial term. Treat propagation as a scenario under estimated associations. There is no evidence of improved accuracy or physical queue transmission.

## Experiment 7 · stability of location rankings

[Study](reports/site-study.json) · [Assumptions](docs/SITES.md). With the ten-minute TOPSIS screen, Bowery and Hester Street led restaurant candidates in roughly 68% of 512 priority perturbations. East 23rd Street and Madison Avenue led cafés in roughly 91%. The five leading locations for both dining profiles persisted at five and fifteen minutes, with order changes possible. The hospital weighted-sum and TOPSIS lists shared just one of five. Prompt decision-makers to review the objective and sensitivity before selecting sites.

The [initial warehouse screen](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/blob/14de1b5/reports/site-study.json) ranked an Upper East Side intersection first despite no mapped warehouse evidence nearby. After reviewing this failure, I added a PLUTO storage criterion and required positive local evidence. Among the 28 remaining candidates, 4th Avenue and Baltic Street in Brooklyn led the revised TOPSIS screen in 410 of 512 perturbations. The surrounding 800 m included 25 industrial lots reporting 467,510 ft² of storage or loft space. The weighted sum led with East 183rd Street and Tiebout Avenue in the Bronx. Both methods selected the same five leaders. This is an exploratory specification change, with no independent market outcome verification.

## Experiment 8 · imagery protocol

Choose two late-August scenes four calendar days apart across 2018 and 2023. Use a later fill date in each year only when the primary is invalid. Preserve the contributing-date map. The 20 m grid is 1,536 cells per side. Split it before fitting into a 4 by 4 array of 384-cell squares. The following rows run north to south. T denotes training, V validation and H the held-out target. Both dates of a pixel always remain together.

```
H T T V
T V H T
T H V T
V T T H
```

Remove a 32-cell border from each square for development and evaluation. The resulting gap between neighbouring cores is 1.28 km. Fit normalization on training cores only and evaluate the identical retained reference pixels for every model. Select segmentation models by macro IoU on validation, then report test confusion, per-class precision, recall, F1, IoU and Dice by year and pooled. For paired change use only co-observed cells with supported reference in both years. Tune thresholds on validation. Include unchanged and post-classification baselines. These are spatial transfer experiments against annual map labels.

The initial Landsat uncertainty cap of 3 K retained 14.8%, 29.5% and 29.7% of the respective grids. Inspecting the QA bands showed the losses came largely from the product uncertainty threshold. Preserve uncapped QA-passing samples and their uncertainty. For exploratory exposure use 4 K as a middle sensitivity setting and report 3 and 5 K separately. This choice is informed by observed coverage. It is neither an accuracy guarantee nor an operational standard.

[Geographic audit](reports/image-split.json) · [Random Forest fit](reports/satellite/random_forest.json). Training cores contained 1,604,998 supported date-pixels. Sample 18,000 per core without replacement. Fit 48 trees of maximum depth 16 and minimum leaf size four with 80% bootstrap samples, using either empirical weights or class balancing per bootstrap. Pooled validation mean IoU rose from 0.8042 to 0.8144 with balancing. On 800,028 held-out date-pixels the selected model achieved 0.7908 mean IoU with vegetation precision 0.5453 and recall 0.8372. It more often agreed with the reference on water and the dominant built category. Only 2,500 of 394,894 matched test cells changed reference category. Accuracy alone would reward predicting stability everywhere.

### Held-out segmentation results

Each row uses all 800,028 labelled date-pixels in four held-out geographic cores. IoU measures agreement with the annual classification. Use class-specific results alongside the mean, given the dominance of built land.

| Model | Validation mean IoU | Test mean IoU | Test vegetation IoU |
|---|---:|---:|---:|
| [Random Forest](reports/satellite/random_forest.json) | 0.8144 | 0.7908 | 0.4930 |
| [U-Net](reports/satellite/unet.json) | 0.8253 | 0.8097 | 0.5435 |
| [DeepLabV3+](reports/satellite/deeplabv3plus.json) | 0.8677 | 0.8628 | 0.6761 |
| [SegFormer](reports/satellite/segformer.json) | 0.8754 | 0.8756 | 0.6949 |

Selected the compact SegFormer by stitched validation mean IoU. Its test water and built IoUs were 0.9572 and 0.9748. The weakest category remained vegetation, at 0.7941 precision and 0.8476 recall. Independently comparing the two predicted maps produced only 0.1496 F1 for reference transitions. The reference and the inputs share a satellite source, so independent survey accuracy remains unknown.

### Paired change and review

The [Siamese model](reports/satellite/siamese.json) froze its validation threshold at 0.502. On the [same 394,894 held-out pairs](reports/imagery.json), 2,500 changed in the reference. Positive-class F1 was 0 for always-stable, 0.0179 for spectral differencing, 0.1204 for Siamese, 0.1496 for comparing class maps and 0.0885 for agreement between both model signals. Accuracy alone rewards always-stable at 99.37%.

The exploratory vegetation-to-built rule combines agreement, primary dates and contiguous groups of at least four cells. Of 213 flagged test cells, 66 matched the reference (31.0% precision, 7.4% recall of 890). The full grid produced 142 review groups covering 198.6 ha. On the 2,280,198 cells shared by predictions and annual labels across both dates, net built estimates differ in sign (+11.2912 versus −0.4820 km²). These observations support visual review only. Independent validation would require other labels, regions and years.

## Environment protocol

Use the two calendar years 2023–24. Compare PM2.5 interpolation on observations withheld by site. Estimate an isotropic exponential variogram on 2023 spatial differences only. Require empirical distance structure and out-of-site skill before recommending ordinary kriging. Tune IDW powers and compare with a station mean and nearest monitor. Freeze the choice on 2023 and evaluate on 2024. The five precipitation gauges are too few for variogram estimation. Keep observations at their locations.

For next-day forecasts, train on 2023, select on January–March 2024, calibrate on April–June, test on July–December. Build from prior site readings and past regional averages, preserving missing dates. These are hindcasts assuming availability of the previous published day. Measure timing and order relative to persistence on identical support. Historical files do not establish original issue vintages.

Screen flood susceptibility independently of the event records. Compare the screen with 2024 counts of reported episodes at sites installed before 2024 and present throughout, including separate checks within the tidal and non-tidal groups. Deployment alone cannot establish uptime. Do not interpret a site with no recorded event as proof of dry conditions. Use no event outcomes to fit the terrain index. Report negative results.

- [PM2.5 interpolation](reports/interpolation.json) · IDW power 1 minus regional mean test MAE was −0.0775 µg/m³, with a 95% circular calendar-block bootstrap interval [−0.1073, −0.0543]. Each of 1,000 resamples draws 14-day blocks and keeps the full daily site vector together. The 2023 variogram had weak empirical support. IDW power 2 scored better in 2024. Retained the 2023 choice.
- For the environmental hindcast, use primary MAE on PM2.5 and daily total precipitation. Add a separate Brier score for precipitation of at least 1 mm, as low MAE can reward always predicting a dry day. Evaluate interval coverage separately for wet days. Use common targets with prior-day observations. Do not fill missing outcomes.

- [Environmental hindcasts](reports/environment-forecast.json) · Selected L1 LightGBM for both station panels. PM2.5 MAE minus persistence was +0.031 µg/m³ [−0.290, +0.398]. Precipitation MAE minus persistence was −1.413 mm [−2.309, −0.572], yet the constant dry predictor won on test MAE. The selected model's marginal interval hides 63.91% wet-day coverage.
- Follow-up precipitation experiment, specified before using 2025 outcomes for performance. Require gauges with a reported 2400 observation hour and both archived precipitation forecasts throughout each day. Compare the raw 48-hour-lead IFS and GFS estimates, equal average, persistence, zero and a fixed distributional model using the two archives. Fit on March–September 2024, calibrate October–December, evaluate once on 2025. Use the median and a logistic occurrence model. Scale calibration errors by 1 + square root of the equal forecast mean and stratify by ensemble totals below 1 mm, 1 to below 10 mm and at least 10 mm with pooled fallback below 20 observations. Test wet-day coverage and score probability against a constant rate. Use a separate source-time sensitivity check.

- Four-gauge 2025 test · [Fixed lead benchmark](reports/precip-outlook.json). Median MAE 1.857 mm vs equal average 2.158, with only a 0.042 mm gap on wet days. Brier difference from a constant baseline −0.095 [−0.115, −0.076]. The learned interval covered 88.0% overall and 78.8% on wet days. Midrange probability calibration needs improvement.

### Terrain screening protocol

Use a 30 m projection aligned with the thermal grid. Within the NYC land mask, compute midrank percentiles for lower elevation, local depression (mean land elevation in a 21 × 21 cell square minus centre elevation), and gentler terrain (negative gradient magnitude). Combine them with fixed weights 0.4, 0.4, 0.2. These are study choices. Compare with equal weights and low elevation alone. No stormwater infrastructure, tide or water-flow model enters the screen.

For the 78 full-2024 FloodNet deployments, use the containing land pixel or the nearest land centre within 60 m. Compare ranks with 2024 recorded episode counts and discrimination of sites with at least one episode. Check the tidal and non-tidal strata independently and report any exclusions and ties. Keep zero reports distinct from verified absence of water. A poor screen remains exploratory. Never use the score as a flood probability or warning.

### Urban surface heat protocol

Compare daytime land surface temperatures in 300 m squares. Within the regional image grid, pair an urban block (at least 90% built labels and mean NDVI ≤0.22) with its nearest vegetated block (at least 65% vegetation labels and NDVI ≥0.45) within 3 km. Require at least 50% optical and 50% thermal support per block and at most 10% water in the annual classes. Use the 2018 and 2023 annual maps as contexts. Apply the 2023 context to 2024 as an explicitly lagged comparison. Run the prespecified 3, 4 and 5 K QA cutoffs. This measures a local surface heat island contrast against vegetation. The design does not require a rural control or establish an air temperature effect.

For the September 2023 scene, aggregate thermal and optical fields to Census tract land. Require at least 50% support and 24 sampled cells of each type. Compare OLS with a maximum-likelihood spatial error model using mean NDVI, NDBI, log population density and projected east/north coordinates. Use a symmetric six-nearest-neighbour graph, row standardized, with four and eight neighbours as sensitivity checks. Describe spatial associations only.

[Results](docs/ENVIRONMENT.md#land-surface-heat) · The 2023 regional contrast was 6.20°C at 4 K quality tolerance. The NYC six-neighbour model reduced filtered spatial dependence. Additional diagnostics removing each index and adding tract elevation reveal an unstable NDBI sign and moderately stable NDVI association. Keep the interpretation descriptive.

## Anomaly review protocol

Freeze the following choices before inspecting any June anomaly scores. The June period has already been used to evaluate demand forecasts. It remains an independent time period for this fit. The study has no labeled incident registry.

1. Compare 15-minute pickup counts in all 263 TLC zones with January and February 2024. For each quarter of the local week, pool that slot and two on each side, wrapping at midnight. Estimate mean, standard deviation, median and MAD. Use floors of one pickup and the square root of the applicable centre for scale. Keep quiet zones in the output. Never infer latent requests.
2. Use absolute Z, absolute scaled MAD, Isolation Forest, novelty LOF, one-class SVM, a dense autoencoder, an LSTM autoencoder, two-sided Page CUSUM and the absolute difference between local Z and the mean Z at the five nearest land reference points. CUSUM subtracts 0.5 per step and limits each input to ±4. Fit learned models to a seed-42 sample in March and April. Use at most eight quarters of current and preceding signals. A score is only available after the selected quarter is observed.
3. Convert each detector to a conservative within-zone upper-tail rank with the May 1–16 comparison period. Count all ties against the detection. Combine mean negative log ranks within five families (Z and MAD, three novelty models, two neural models, CUSUM, spatial), taking their unweighted mean. Re-rank this composite on May 17–31. Use 1% as the review threshold and require a current difference of at least four pickups and 1.5 reference standard deviations. The rank describes rarity against a short reference period. It gives no probability of an incident and no control of the citywide false discovery rate.
4. Report review frequency, sign, time concentration, reference volume, agreement and examples on unchanged June data. On a separate copy of up to 2,048 randomly selected June points with mean and actual each at least eight and within one reference scale of the mean, inject isolated 50% increases, doubling, halving and complete losses. Compare detector sensitivities at 1% and the unmodified review frequency on those same points. Hold earlier observations and neighbours fixed in each perturbation. These artificial challenges do not estimate real-world recall or precision.
5. Report descriptive co-occurrence between two externally dated events and reviews, with a fixed 10:00–17:00 local window against the same hours on the other June Sundays. For [June 9 on Fifth Avenue](https://ny1.com/nyc/all-boroughs/news/2024/06/09/new-yorkers-celebrate-at-annual-puerto-rican-day-parade) use zones 43, 161, 162, 163, 236 and 237. For [June 30 in and around the lower Fifth Avenue route](https://www.nyc.gov/assets/cecm/downloads/pdf/june-2024-pride-street-closures-info.pdf) use 90, 113, 114, 158, 234 and 249. These hand-selected areas are broad comparisons. The tests cannot identify riders, verify an incident, or infer causal effects.

Keep sensor quality separate from mobility changes. Evaluate DOT travel times on the existing test quarters and station measurements on dates after historical model calibration. Give missing, implausible, delayed, and repeated readings explicit quality categories wherever the inputs support them. No event-time archive alone proves a late delivery or a failed device.

[First study](docs/ANOMALIES.md) · The combined score flagged 2,390 natural observations versus 2,411 for the spatial rule, but only 28.6% of injected doublings versus 48.1%. About 95% of natural ensemble reviews were increases. The fixed winter reference and unbounded cumulative state deserve further scrutiny.

### Anomaly follow-up registered before scoring July

The original study has a strong upward imbalance and weak sensitivity. Use independently acquired July 2024 pickups only in this follow-up. Keep all original results and freeze the old detectors. Compare the old ensemble and spatial rule unchanged with two alternatives. No retraining the six-month forecast, no model selection with July.

- Rolling reference uses 12 observations from the preceding four same weekdays at this time and ±15 minutes. The conditional alternative fits a deterministic Poisson LightGBM on a uniform sample of 400,000 March–May cells. Include recent lags, the rolling reference, calendar, geography, contemporaneous neighbours and total pickups in all other zones. Exclude the focal count. These are closed-window diagnostics, unavailable at forecast time.
- Compare absolute signed Poisson deviance residuals to June 1–15 values in four predicted activity bands split at 1, 5 and 20. Require a difference of four or more and at least 1.5 times the larger of one and the square root of the expected count. For each alternative select the largest number of reviews on June 16–30 that does not exceed the original ensemble count, preserving ties. Apply those frozen thresholds to July. Report workload even if it rises.
- For the primary check use the original challenge design on the July grid, including the winter eligibility mask and 2,048 seeded cases. Compare the two original rules with both alternatives on identical points. Repeat on a broader sample of cells with counts ≥8 without a closeness filter, including natural review rates. Evaluate a changed cell only if it crosses the threshold in the injected direction. Use paired day-cluster resampling for uncertainty on the difference in detection rates. Check actual unchanged calendar days and separate the July 4 holiday in workload reports. The decision concerns review efficiency, not signal authenticity.

### Traffic and environment review protocol

- For 76 validated DOT links, compare travel time with its May weekday/weekend quarter median. Scale by the maximum of 15 s, 10% of median and scaled MAD as in the traffic study. Compare absolute scores with each link's June 1–14 distribution. Review June 15–30 where the empirical upper tail is ≤1% and the absolute change is at least 30 s. Withhold missing records and possible repeated telemetry (eight consecutive quarters with identical paired speed and time, from the eighth onward).
- For July–December 2024 PM2.5 and gauge reports, compare a site to its valid observations from January 2023 to June 2024. Use absolute log1p deviations from the log median, preserving the sign of trace instrument noise via a signed transform. Compare against the site distribution. Require ≤1% upper tail and at least 5 µg/m³ or 10 mm change. Show held-out forecast intervals separately. These are study rules for review volume, with no health interpretation.
- Require at least 100 valid comparisons. Treat sensor failures as confirmed only with an explicit upstream status. Missing, suspect readings and delivery delay take separate paths. No delay can be inferred from an observation timestamp alone.

## Copilot evaluation protocol

Keep deterministic mode as the reference deployment. Freeze the parser, tools, evidence templates and retrieval corpus before evaluating the final question set. Maintain executable development queries separately from the final evaluation, including a record of failed cases. Do not include final evaluation phrases as retrieval examples. Treat templated question sets as internal tests. They do not represent production user traffic.

- Assign reference tool sets, geographic selections, unsupported intents and numeric fields independently of generated responses. Check SQL aggregates against source arrays and PostGIS results against independently computed spatial answers. Test roles, time limits, query tampering and unsupported requests separately.
- Score exact primary tool and required downstream tools. Check geography by zone identity and support. For the numeric subset compare integer values exactly, published point estimates within display precision and coordinate distances in metres with a declared tolerance. Report the sample size of each denominator. Count an unsupported answer if the assistant returns a substantive data result on a designated unsupported request.
- Require attribution for substantive answers, including dataset or model reference, geographic domain, temporal support, analytical operation and limits. Report completion and source validity separately. Measure first request and warm latency percentiles including analytical work. Label external model, retrieval store and SQL engine in every benchmark.
- Keep tools authoritative for all facts. Optional language models may propose a plan in a finite vocabulary. Never send credentials, query records or documents to them. Test behavior on rejected model plans and adversarial retrieved instructions, and document any modes whose integration could not be run.

### Local tool-planner development

Verified [Qwen2.5 0.5B Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) and the CPU x64 archive from [llama.cpp b13368](https://github.com/ggml-org/llama.cpp/releases/tag/b13368). The first direct vehicle probe returned help. A [16-question development run](reports/copilot-local-zero.json) with all actions in the constrained schema got seven correct. First retrieval label alone matched twelve. All proposals used the same public type, so valid JSON is plainly insufficient to ensure semantic accuracy. Preserve this result. The next development trial may restrict model proposals using retrieved action labels and short positive and negative examples. Retain deterministic parsing, validated slots and an independent final question set.

[Constrained retrieval shortlist plus five examples](reports/copilot-local-guided.json) scored 8/16 on the same development questions. Median request latency was 1.40 s, up from 0.83 s. The run still confused suitable locations with generic spatial lookup and failed an unsupported question. Try one shorter prompt that describes each retrieved action in plain language. Do not promote the model above the deterministic planner.

[Short candidate descriptions](reports/copilot-local-described.json) regressed to 5/16 with 1.89 s median request time. Repeated requests with a different system prefix can reuse less of the llama.cpp prompt cache. Timing differences also depend on system memory pressure. Do not infer a production rate from this sequence. A final development trial will use stable, shorter instructions and numbered candidate descriptions. Compare the previous trials and keep the stronger approach as an optional assistant. Calculations and geographic slots remain independent of the model.

[Numbered action choices](reports/copilot-local-numbered.json) gave the strongest development model result at 9/16, still below the top search label at 12/16. Median latency was 2.14 s on this run. The model still misrouted both unsupported prompts. Retain this variant only for explicitly requested assistance after validation. It has the highest raw accuracy among the four on the fixed development set. Protect the default application with deterministic plans and a domain gate. No final questions used in these trials.

Nineteen development cases inspected elliptical follow-ups and malformed quantities. Fourteen failed on the initial development planner. The parser could carry an unrelated place into an earlier query, reset filters or drop punctuation in numeric inputs. Validate raw numeric slots and restrict changes to known modifiers. All nineteen passed after correction. These phrases remain in the test suite and are excluded from final evaluation.

### Copilot first evaluation freeze

The [manifest](reports/copilot-freeze.json) records the components at [9c28f08](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/commit/9c28f082bee3d139f946935d7c34a5b1aa5327e7). Hash the analytical tool implementations, vocabulary, database contracts, retrieval, evidence and proposal code. Record the evaluation files and configuration separately. Compare three configurations on identical questions, using the packaged releases throughout.

1. Deterministic planning, NumPy retrieval, DuckDB spatial queries.
2. Deterministic planning, Qdrant local retrieval, PostGIS with the restricted reader.
3. Explicit local Qwen planner assistance, NumPy retrieval, DuckDB spatial queries.

Use in-process FastAPI calls including validation, JSON, analytical tools and HTML rendering. Exclude application construction. Record the first request separately from all later calls, which include the first use of each specialized study. One sequential pass per configuration. Predeclare the complete question file with expected scope and required result classes before running. Include follow-up context as a fixed input to isolate errors. Use a wrong or missing answer as a failure for every applicable end-to-end correctness measure. Count answer coverage separately. Use exact calendar totals, a 0.00001 m distance tolerance and half of the final displayed unit for noninteger estimates. Verify citations against the expected source and release identifiers. Keep rejected and incorrect examples. This internal benchmark includes paraphrases written by the developer. It is separate from production usage and independent human assessment.

### Copilot measurement correction

The [first instrumented run](reports/copilot-auditor-v1.json) captured database row references. The comparison tool later enriched each borough or zone record with weekday and weekend details. Two equality checks compared the additional fields against an unenriched reference. These flags apply to questions 9 and 12. Preserve the first run as a measurement diagnostic. Copy all scalar fields at the query boundary, add a regression test and repeat the entire pass with unchanged questions, planner, model, tools and independent reference. Report all configurations with the corrected measurement code.

Question 30 requests an STGCN estimate at the last June quarter. This model archive excludes the final three issues for matched comparisons. Keep the question in the request-completion denominator, count the absent forecast as unfulfilled, and exclude it from the numeric subset because there is no reference value. A refusal is the appropriate application behavior.

## Streaming acceptance plan

Check the first hour from an interior June date with all transportation and context archives using the same study ID. Reconstruct the zone counts independently from the silver pickup timestamps and compare them with the gold panel. Reinsert duplicate deliveries, out-of-order timestamps inside and outside the allowed delay, a changed record identity and malformed data. Force a restart and a failure before checkpoint commit. Compare local and Kafka outcomes when the broker is available. Record actual rates separately for per-trip and aggregated events. Check the spring day, final issue, forecast embargo, simulated GPS path support, pause/resume, seeks, bad commands, authorization and reconnects in API or browser tests.

## Model operations

The [rollout protocol](benchmarks/lifecycle/PROTOCOL.md) freezes a two-model, 60-minute validation and rollback exercise. It reserves separate dates in late May to check interval readiness. This is a retrospective exercise after publication of the held-out results. June cannot influence the activation decision.

Both [registered candidates](models/operations/README.md) passed the frozen tests. Version 2 had lower May MAE, and the four changes reproduced both the intended history and the MLflow aliases. Its complete batch replay reproduced the archived June predictions and both interval endpoints. [Post-selection diagnostics](BENCHMARKS.md#monitoring-conditional-error) flagged three shifts after standardizing the demand mix despite low marginal drift. Review local calibration before use at airports.

## Experiment 6 · Workload size and CUDA

The [protocol](pipelines/gpu/PROTOCOL.md) fixed input sizes, tolerance and timing boundaries before the runs. Fourteen workers completed 210 warm measurements on one machine. The [results](BENCHMARKS.md#accelerator-study) favor CUDA most clearly for the 40-site spatial scan at city scale. Grouping crossed over only at the largest size. Rolling sums varied widely. CPU Ridge won at all sizes. One small XGBoost comparison failed the consistency rule despite similar average forecast errors. Keep the CPU application available and qualify accelerated execution per workload. These fitting experiments use a different horizon and objective from the serving model.

## Experiment 4 · spatial resolution of a location model

### Protocol fixed before calculation

Estimate the distribution of a **reported, geocoded collision location conditional on one report**. The analysis uses authentic NYPD coordinates, never pickup-zone centroids or inferred passenger positions. Use the six existing 2024 extracts and the same inclusion and polygon tests as [City records](docs/CIVIC.md). These are revised historical records. There is no release-time feed, no claim of prospective forecast skill and no estimate of the probability of an individual crash.

1. Define a common set of H3 resolution 10 cells from the union of cells overlapping each full TLC study polygon, independent of observed reports. Include boundary cells even when only a small part is in the study area. Fail on an assigned report outside that support. Index each event once at resolution 10. Group these cells by logical H3 parents at resolutions 7, 8, 9 or the cell itself at 10. This is a nested comparison, distinct from independently rounding the coordinates at each scale.
2. Use January through March for estimation. Repeat using the January only and January through February prefixes to check sensitivity to sample size. Leave April unused. The May distribution selects one primary scale using mean negative log probability and the three-month fit. Use a single common smoothing fraction of 0.10. Break ties in favor of the coarser scale. Keep June for final comparisons. Do not refit to May or select from the June results.
3. At a given scale, divide each group's observed training share equally among its eligible target cells. Mix with a uniform distribution over all eligible cells for finite predictions at previously unseen locations. Score the same June events at every scale. The uniform reference also defines the uninformative baseline. Repeat the three-month comparison at 0.05 and 0.25 smoothing without using these results to select the primary scale.
4. Primary contrast is the May-selected model minus resolution 7 in June log loss, in natural log units per report. If 7 wins, the contrast is identically zero. Report descriptive paired intervals for every model against 7. Resample whole dates in circular seven-day blocks to 30 days, with 1,999 paired resamples, seed 42 and the 2.5th and 97.5th percentiles. Weight by resampled report count. Dates have unequal counts. A single month offers only a few independent weeks.
5. Also report mean probability loss relative to uniform, the share landing in previously empty training groups, and the share captured by the top tenth of eligible **cells**. Allocate a proportional fraction of boundary ties to avoid ID-dependent ranking. Record dates and excluded counts. No individual coordinates, times, report IDs or cell-level risk scores will be published.

The holdout is specific to this comparison. June has appeared in previous descriptive summaries. Reports are selected by reporting practices and geocoding, repeated locations can be snapped intersections, and cells have different usable land, road and traffic exposure. Performance over discrete cells does not imply accuracy per square meter. H3's [region API](https://h3geo.org/docs/api/regions/) describes the overlap option and the [hierarchy API](https://h3geo.org/docs/api/hierarchy/) defines logical parents. The [Python binding](https://uber.github.io/h3-py/api_quick.html) marks the multi-mode region function experimental.

### Held-out results

[Model card](models/location-scale/README.md) · [Machine-readable results](reports/location-scale.json) · [Protocol revision](https://github.com/shivam1-dotcom/geospatial-intelligence-platform/commit/423bbda7b05fce3a01609354e51e0b09739ec2d5)

There were 20,818 mapped reports for training, 7,699 for selection and 7,493 for final scoring. Each model allocated probability across the same 55,505 fine target cells. Higher resolution splits the groups used to pool reports. The uniform model scored 10.92423 nats per report. Lower log loss is better.

| H3 | Groups | May loss | June loss | June difference from 7 (95% paired interval) | In top tenth | In unseen group |
|---|---:|---:|---:|---:|---:|---:|
| 7 | 231 | 10.59020 | 10.58726 | Reference | 28.36% | 0.04% |
| 8 | 1,360 | 10.49508 | 10.49546 | −0.09180 [−0.09861, −0.08497] | 30.75% | 0.37% |
| 9 | 8,476 | **10.43957** | **10.45568** | **−0.13158 [−0.15462, −0.10798]** | 33.47% | 6.09% |
| 10 | 55,505 | 10.63970 | 10.69525 | +0.10799 [+0.04299, +0.17168] | 43.09% | 36.05% |

The May choice, resolution 9, had lower loss than 7 on each of 30 June dates. The finest ranking captured more reports inside its highest-scored cells but assigned little probability to a substantial share of the remaining reports. Concentration and whole-distribution accuracy answer different questions.

**The result depends on data volume and regularization.** With only January training, resolution 8 had the lowest June loss (10.54302), as it did with January and February (10.50926). At 5% smoothing and three months, resolution 9 retained the lowest loss (10.48242). At 25%, resolution 10 scored 10.45230 against 10.45364 for 9. That small reversal is exploratory. Neither sensitivity result changed the predefined selection. Intervals for the other three scales are descriptive and have no multiple-comparison adjustment. The 474 unplaced June records may have a different distribution.

This is an example of the modifiable areal unit problem. Reassigning events to different groups can change a model ranking even if the fine evaluation cells stay fixed. Location and density results cannot be attributed to individuals. Compare the separate [place aggregation audit](docs/EXPLORER.md#h3-comparison) for boundary and display effects.

## Fleet economics sensitivity protocol

This is a secondary analysis of the previously inspected [1,800 simulated policy outcomes](reports/fleet-paired.csv). It does not select new models or tune the policies. Keep all dates, hours and seeds. Compare the risk-adjusted allocation with the point forecast and fixed stock, the point forecast with the historical average and fixed stock, and the historical average with fixed stock. Define positive change as first policy minus second. Give each of the 360 matched scenarios equal weight.

Report changes in requests served, empty kilometres and modeled cost, and the share of dates on which the first policy served more. Resample 5,000 circular sequences of three consecutive dates, seed 42. Retain all 12 scenarios per date and the same resampled dates for all contrasts. For an illustrative contribution per additional completed request of $0, $5, $6, $8, $10, $15 and $20, report `contribution × service difference − movement cost difference`. It is an assumption in USD, unrelated to the model's shortage penalty. Quote a positive crossover only where the paired resamples have a stable direction for the service contrast and the two costs move in that same direction. This is a trade-off under assumptions, without observed contribution margins or a claim of profit.

Keep these exploratory pointwise intervals separate from the original independent-day study. Use the joint service and cost resamples for each calculation. Retain any inconclusive contrasts. No additional search over hour, fleet size or coverage thresholds.

### Service and movement trade-off

[Implementation](geomind/fleet/sensitivity.py) · [Full estimates and input hashes](reports/fleet-economics.json). Run `python -m scripts.fleet_economics --verify`. Each policy saw the same number of requests for every matched issue and seed. The check also validates conservation, every cost against moved distance and the scenario's assumed speed, and policy means against the original receipt. Date blocks keep seed and time replicates together. These are simulated one-hour outcomes.

| First policy minus second | Extra services, mean [95%] | Movement cost change, USD [95%] | Days with more services | Contribution at crossover, USD [95%] |
|---|---:|---:|---:|---:|
| Point forecast minus stay | 76.42 [68.08, 85.41] | +453.88 [409.86, 494.86] | 30/30 | 5.94 [5.12, 6.91] |
| Historical minus stay | 69.39 [52.91, 86.82] | +472.67 [453.97, 493.39] | 30/30 | 6.81 [5.29, 9.19] |
| Risk-adjusted minus stay | 58.91 [52.42, 66.12] | +342.25 [295.01, 386.56] | 30/30 | 5.81 [4.96, 6.81] |
| Point forecast minus historical | 7.04 [−6.93, 18.98] | −18.79 [−52.26, 10.43] | 19/30 | Unstable |
| Risk-adjusted minus point forecast | −17.52 [−21.56, −13.34] | −111.63 [−129.02, −96.66] | 3/30 | 6.37 [5.28, 7.99] |

The risk-adjusted target adds 35% of the gap between the point and the upper prediction bound. It saved 93.81 empty km per simulated hour relative to the point forecast, with fewer services on average. At an illustrative $6 contribution per service, the estimated net difference of $6.51 favors risk adjustment, with a wide interval from −$14.99 to $28.04. At $8 it favors the point forecast by $28.52, with an interval from $0.13 to $57.16. These adjacent sensitivities illustrate the consequences of a margin assumption. They do not establish a deployment threshold.

The crossover uses the ratio of the paired means and the distribution of paired ratios. The calculation is withheld unless every resample keeps both differences nonzero and of the same sign. The point forecast versus the historical average fails that test. The original independent-day intervals and these three-day block intervals answer related questions under different date-dependence assumptions. Neither accounts for errors in estimated travel times, driver availability, customer requests, policy compliance or contribution margins.
