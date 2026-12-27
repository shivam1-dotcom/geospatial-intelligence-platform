# Forecasting urban mobility

GeoMind AI / Technical report / New York City / First half of 2024

Eight experiments on spatial prediction, model transfer, vehicle allocation and site selection. Evidence from New York City, with a chronological holdout in June 2024.

*Map in the PDF* · January to June yellow taxi pickups by TLC zone.

**22.3% lower hourly error than the prior week**

LightGBM reached a mean absolute error of 3.448 pickups per zone. Connectivity helped a neural model. Neither result alone justifies dispatch changes. Paired simulations show the practical value depends on the comparison policy.

Evidence | [panel-full.json](../../reports/panel-full.json) · [zones.geojson.gz](../../data/sample/nyc/zones.geojson.gz) · [forecast-run.json](../../reports/forecast-run.json) · [fleet-study.json](../../reports/fleet-study.json)

## What the archive can establish

Of 20,332,093 NYC TLC yellow taxi records, 20,254,960 met the pickup inclusion rules. We estimate future recorded pickups. Supply constraints and rejected requests remain unobserved.

### A clock shared by every zone

The 263 TLC polygons define a fixed panel of 17,468 quarter hours. We preserve 3,283,660 zeros among 4,594,084 cells. We use UTC for elapsed time and New York local time for calendar effects. A 15-minute delay approximates an internal stream. Public TLC files arrive much later.

| Period in 2024 | Role | Decision |
| --- | ---: | ---: |
| Jan 1 to Apr 30 | Fit | Train only on eligible windows |
| May 1 to 16 | Select | Lowest validation MAE |
| May 17 to 31 | Calibrate | Freeze residual bands |
| Jun 1 to 30 | Evaluate | Score all eligible issues |

The reference samples 400,000 training rows per horizon at seed 42. It fits a Poisson LightGBM model with 120 rounds, 48 leaves and learning rate 0.085. No target crosses a split. A week of history precedes the first training example.

### Inference across dates

For the feature and graph contrasts we pair absolute errors on the same rows, average over available fits, and resample circular three-day blocks 5,000 times. Percentile limits preserve within-date dependence. Negative changes favor the first model.

> **Scope of inference**
>
> Intervals condition on trained models and one month. They omit refitting uncertainty and multiple-testing adjustments. Later use of June for exploratory studies cannot independently confirm the best challenger.

Evidence | [tlc-receipts.json](../../reports/tlc-receipts.json) · [panel-full.json](../../reports/panel-full.json) · [DATA_QUALITY_REPORT.md](../../DATA_QUALITY_REPORT.md) · [EXPERIMENTS.md](../../EXPERIMENTS.md)

## Good averages can hide weak coverage

May selected LightGBM for all three horizons. At one hour, 756,651 held-out zone forecasts yield 3.448 mean absolute error (MAE), 10.99 root mean square error and 18.52% weighted absolute percentage error.

### June MAE in pickups per forecast window

| Method | 15 min | 30 min | 60 min |
| --- | ---: | ---: | ---: |
| Extrapolate last count | 1.435 | 2.744 | 5.720 |
| Prior day | 1.837 | 3.213 | 5.747 |
| Prior week | 1.561 | 2.606 | 4.435 |
| Zone and calendar mean | 1.347 | 2.374 | 4.308 |
| Poisson regression | 1.373 | 2.280 | 3.929 |
| LightGBM | 1.184 | 1.970 | 3.448 |

Within each of eight forecast-size groups we calibrate an absolute-error radius for 90% coverage. Small samples borrow the pooled radius. Lower bounds stop at zero. Dependence and drift make coverage an empirical quantity.

### One-hour prediction interval audit

| Subset | Rows | Coverage | Width | Bias |
| --- | ---: | ---: | ---: | ---: |
| All | 756,651 | 89.95% | 13.70 | -0.13 |
| Airports | 8,631 | 79.35% | 69.21 | -2.83 |
| Peak | 220,920 | 90.17% | 16.54 | -0.05 |
| Off-peak | 535,731 | 89.85% | 12.53 | -0.17 |

Bias equals prediction minus observation. Airports need local calibration. Summing zone endpoints cannot recover a valid city interval.

Evidence | [forecast-run.json](../../reports/forecast-run.json) · [MODEL_CARD.md](../../MODEL_CARD.md) · [hourly-forecast.csv](../../reports/hourly-forecast.csv)

## A small gain from nearby pickups

Adding two neighbour features reduced next-hour MAE by 0.0104 pickups. The 95% interval for the signed change is [-0.0175, -0.0029]. The gain reverses in one fit.

### Paired LightGBM ablation

Keep the training rows fixed within each seed. Hold local lags, coordinates and calendar inputs constant. Remove the five-nearest-zone lag and trend summaries together. Each fit has the same tree budget and uses the same June targets.

| Seed | With neighbours | Without | Difference |
| --- | ---: | ---: | ---: |
| 42 | 3.4478 | 3.4436 | +0.0042 |
| 11 | 3.4448 | 3.4554 | -0.0106 |
| 97 | 3.4242 | 3.4490 | -0.0248 |

The standard model improved on 22 of 30 dates after averaging errors across seeds. A single-seed decision would be fragile at this scale. The estimated benefit concerns a paired feature bundle. It cannot isolate the contribution of either summary.

### Spatial structure remains

Average each zone's signed residual over the test month, then compare neighbours linked by shared boundaries or vertices. For the standard seed-42 fit, global Moran's I is 0.310 with a two-sided permutation p of 0.001 over 999 permutations.

> **Interpretation**
>
> Local reporting patterns, common shocks or omitted regional features could all produce clustered errors. The diagnostic supports checking residual maps and local calibration. It cannot distinguish these mechanisms.

Evidence | [tabular-full.json](../../reports/tabular-full.json) · [forecast-explanations.json](../../reports/forecast-explanations.json) · [MODEL_CARD.md](../../MODEL_CARD.md)

## Connectivity helps, XGBoost leads

The spatiotemporal graph convolutional network (STGCN) beats its self-edge control and the reference LightGBM. XGBoost has lower MAE on the same 2,877 issue times and 263 zones.

### Matched errors in pickups

| Model | 15 min | 30 min | 60 min |
| --- | ---: | ---: | ---: |
| Previous week | 1.561 | 2.606 | 4.435 |
| LightGBM | 1.184 | 1.970 | 3.448 |
| STGCN, self edges | 1.171 | 1.950 | 3.417 |
| STGCN, connected | 1.150 | 1.903 | 3.315 |
| XGBoost | 1.128 | 1.866 | 3.222 |
| Temporal convolution | 1.172 | 1.954 | 3.427 |
| Gated recurrent unit | 1.197 | 2.026 | 3.585 |

Construct graph relations from adjacency, distance and 12,294,229 cross-zone training trips. Add time-dependent flows. Match graph and self-edge fits on three seeds, 1,536 issue times per seed, six epochs and validation-selected checkpoints.

### Connected STGCN minus comparison model at 60 minutes

- STGCN, self edges  -0.102 [-0.132, -0.070]
- LightGBM  -0.132 [-0.192, -0.073]
- XGBoost  +0.093 [+0.044, +0.147]

Points and lines show MAE differences and 95% intervals. Other families have one fit and different budgets. The graph shares supervision across horizons. Comparing it with a separate booster per horizon combines several design choices.

Evidence | [neural-full.json](../../reports/neural-full.json) · [graph.json](../../reports/graph.json) · [neural-full.csv](../../reports/neural-full.csv)

## Delayed weather raised forecast error

Adding lagged weather increased hourly MAE by 0.042 in LightGBM and by 0.140 in the graph model. A forecast of future conditions could behave differently.

### What was available at the decision time?

The experiment uses a single ECMWF IFS grid location with a 12-hour delay. Restricting features to the past avoids using the weather that subsequently occurred during a target window. A revised historical archive cannot recover every original publication vintage.

### Next-hour MAE change and 95% paired intervals

- LightGBM + weather  +0.042 [+0.014, +0.074]
- STGCN + weather  +0.140 [+0.092, +0.185]
- Links if weather given  +0.007 [-0.042, +0.054]

The first two rows add weather to the indicated architecture. They improve on 10 and 6 of 30 dates, respectively. The final row adds connectivity when both arms have weather. That interval spans zero.

### Why a negative finding matters

A citywide signal can duplicate season or time features. A long delay can miss the onset of precipitation. Both are plausible explanations. This design cannot separate them or estimate the causal effect of rain on taxis.

> **Next experiment**
>
> Archive forecasts with issue and receipt times, align each grid cell to a zone, and compare on a new season. Freeze event definitions before analysis. Keep the current weather-free reference until a forward comparison supports a change.

Evidence | [tabular-full.json](../../reports/tabular-full.json) · [neural-full.json](../../reports/neural-full.json) · [weather-source.json](../../reports/weather-source.json)

## More detail can dilute probability

Using geocoded NYPD collision reports, May selects H3 resolution 9. At that scale the June log loss is lower than at resolution 7 on 30 dates. The finest model concentrates more reports in its leading cells.

All models assign probability over the same 55,505 eligible resolution-10 cells. Pool 20,818 January to March reports at each scale. Divide a group's mass equally among eligible target cells, mix in 10% uniform mass, leave April unused and select in May.

### June location prediction conditional on a mapped report

| H3 scale | Groups | Log loss | Top 10% | Unseen |
| --- | ---: | ---: | ---: | ---: |
| Resolution 7 | 231 | 10.5873 | 28.4% | 0.0% |
| Resolution 8 | 1,360 | 10.4955 | 30.7% | 0.4% |
| Resolution 9 | 8,476 | 10.4557 | 33.5% | 6.1% |
| Resolution 10 | 55,505 | 10.6952 | 43.1% | 36.0% |

Log loss is mean negative log probability in nats per report. The last two columns show the share of reports in the highest-scored tenth of cells and in groups with no training reports. We retained 7,493 June reports and could not place 474.

The primary change was -0.1316 nats [-0.1546, -0.1080] using 1,999 seven-day circular block draws. Missing coordinates could have a distinct distribution. There is no road exposure denominator. These estimates do not measure crash risk per traveller.

> **Sensitivity**
>
> January alone favors resolution 8 in June. With all training months and 25% smoothing, resolution 10 edges ahead. Those analyses are exploratory. The registered May selection stands.

Evidence | [location-scale.json](../../reports/location-scale.json) · [location_scale.py](../../scripts/location_scale.py) · [CIVIC.md](../../docs/CIVIC.md)

## Moving fewer cars saves money

Following the point forecast gains 76.42 services over holding position [66.91, 85.91]. Adjusting for uncertainty lowers spending but serves fewer requests than the point forecast.

On 30 dates at 08, 12, 18 and 22 local time, reset 1,500 cars from lagged arrivals. For each of three seeds, all rules see the same generated trip stream. Min-cost flow targets stock under travel limits. The risk rule adds 35% of the gap from the point estimate to the upper bound.

### Mean outcomes across 360 paired one-hour scenarios

| Target | Moved | Served | Empty km | Cost, USD |
| --- | ---: | ---: | ---: | ---: |
| Hold current positions | 0.0 | 4,598.5 | 0.0 | 0.00 |
| Distribute uniformly | 373.0 | 4,240.2 | 1,318.7 | 1,569.20 |
| Use time and day type | 159.7 | 4,667.9 | 397.2 | 472.67 |
| Follow point forecast | 153.9 | 4,675.0 | 381.4 | 453.88 |
| Adjust for uncertainty | 123.1 | 4,657.5 | 287.6 | 342.25 |

The primary interval resamples whole dates independently 5,000 times. A secondary analysis resamples three-day blocks. The latter compares contributions per completed trip after deducting modeled repositioning.

> **Risk adjustment minus point forecast**
>
> The change is -17.52 services [-21.56, -13.34] and -111.63 dollars [-129.02, -96.66]. Their ratio implies a crossover of &#36;6.37 per completion [&#36;5.28, &#36;7.99].

Recorded pickups seed simulated requests. Destinations use truncated training flows. Constant speeds, approximate durations, no waiting queue and hourly resets limit transfer to real shifts. No driver or passenger outcomes were observed.

Evidence | [fleet-study.json](../../reports/fleet-study.json) · [fleet-economics.json](../../reports/fleet-economics.json) · [fleet-paired.csv](../../reports/fleet-paired.csv)

## The best device depends on the task

Same-host Linux comparison on 12th Gen Intel Core i5-12450H and NVIDIA GeForce GTX 1650 with 4 GiB. CPU thread cap 2. The largest workloads show gains for spatial search and losses for ridge regression.

### Warm medians at the largest input size

| Task, CPU / GPU | Input | CPU ms | GPU ms | Ratio |
| --- | ---: | ---: | ---: | ---: |
| Group, pandas / cuDF | 4,594,084 | 291.36 | 146.04 | 2.00x |
| Rolling, NumPy / CuPy | 17,468 | 425.63 | 224.89 | 1.89x |
| Nearest, NumPy / CuPy | 104,035 | 168.75 | 38.27 | 4.41x |
| Nearest, BallTree / CuPy | 104,035 | 114.02 | 38.27 | 2.98x |
| Ridge, sklearn / cuML | 262,144 | 36.88 | 814.38 | 0.05x |
| XGBoost | 262,144 | 1,351.74 | 1,103.10 | 1.23x |
| PyTorch MLP | 262,144 | 2,252.91 | 1,615.58 | 1.39x |

Input counts rows, city frames for rolling sums and junctions for nearest search against 40 anchors. Divide CPU time by GPU time. Five warm repetitions include fitting or index construction, host transfers and synchronization. Imports and data loading are outside the measurements.

> **One failed equivalence check**
>
> At 8,192 training rows, XGBoost's mean absolute prediction difference was 0.301, above the 0.25 limit. We withhold its speed ratio. The strict benchmark records an incomplete result.

Hardware, libraries, precision and input size matter. An average-error tolerance can mask large single-row differences. Validate serving predictions, calibration and memory before moving a production task.

Evidence | [acceleration.json](../../reports/acceleration.json) · [acceleration-audit.json](../../reports/acceleration-audit.json) · [PROTOCOL.md](../../pipelines/gpu/PROTOCOL.md)

## A stable leader can hide a fragile list

Across eight profiles, test 512 sets of criterion weights per ranking. The top hospital anchor persists under perturbation. Changing the ranking method changes most of its shortlist.

For each ten-minute profile, TOPSIS ranks candidates by relative distance from ideal and worst combinations. Independently multiply each weight by a uniform draw from 0.70 to 1.30, normalize and rerank. Keep candidates and measurements fixed.

| Profile | Sites | Wins | Retained | Other rule |
| --- | ---: | ---: | ---: | ---: |
| Cafe | 40 | 91.0% | 83.4% | 4 / 5 |
| Charging | 40 | 70.7% | 87.4% | 4 / 5 |
| Hospital | 40 | 100.0% | 88.7% | 1 / 5 |
| Hub | 40 | 73.8% | 92.1% | 3 / 5 |
| Pharmacy | 40 | 99.6% | 76.2% | 3 / 5 |
| Restaurant | 40 | 67.6% | 91.9% | 4 / 5 |
| Retail | 40 | 100.0% | 93.8% | 4 / 5 |
| Warehouse | 28 | 80.1% | 91.5% | 5 / 5 |

Wins counts how often the original leader stays first. Retained is the mean share of the initial top five still present. The last column counts shared sites when a normalized weighted sum replaces TOPSIS with the original weights.

> **A screening decision**
>
> For charging, Bowery & Hester Street stays in the leading five in 98.8% of draws. That stability concerns analyst preferences. It provides no estimate of revenue or likelihood of site approval.

© OpenStreetMap contributors, ODbL 1.0. Junctions proxy sites. Mapped facilities can be incomplete. Industrial land filters narrow warehouse eligibility.

Evidence | [site-study.json](../../reports/site-study.json) · [site-build.json](../../reports/site-build.json) · [SITES.md](../../docs/SITES.md)

## Local history matters in new areas

Exclude an entire borough from fitting, model selection and interval calibration. When recent pickup history is available at issue time, errors fall in both held-out areas. Coverage still falls short.

Both refits remove zone identifiers and neighbour inputs. The cold-start model uses calendar, coordinates, area and airport distance. The warm model also sees previously reported local pickups in the target borough. We compare one seed at the one-hour horizon.

### June MAE in held-out boroughs

- Queens / cold  7.311
- Queens / warm  1.948
- Brooklyn / cold  1.791
- Brooklyn / warm  1.020

| Borough | Rows | Change | 95% interval | Warm cover |
| --- | ---: | ---: | ---: | ---: |
| Queens | 198,513 | -5.364 | [-5.563, -5.153] | 87.35% |
| Brooklyn | 175,497 | -0.771 | [-0.816, -0.728] | 86.47% |

The change is warm minus cold. A calendar-only service with static geography faces a harder problem than one with local telemetry. Each held-out borough benefits on every June date. Their absolute MAEs reflect very different volumes.

> **Limits of transfer**
>
> A warm-start model still needs a local observation stream. Values below the 90% interval target suggest reserving local dates for recalibration. Testing two boroughs of one city cannot establish transfer to another city.

Evidence | [tabular-full.json](../../reports/tabular-full.json) · [EXPERIMENTS.md](../../EXPERIMENTS.md) · [MODEL_CARD.md](../../MODEL_CARD.md)

## What should change next

Retain the May-selected reference for replay. Prioritize prospective testing of better challengers, capture what was actually available at issue time and measure field outcomes before acting.

### Forecasting and decision quality are separate

The graph ablation and neighbour feature comparison support using spatial context. The delayed weather design did worse. XGBoost merits a new forward test under the same information and compute budget. The historical fleet rule remains a useful control because its service difference from the reference is inconclusive.

### Other evidence has its own validation limits

Against model-derived land-cover labels, the selected SegFormer reached 0.8756 mean intersection over union on a spatial split. This measures agreement with a map product. Changed pixels need independent inspection before making a land-use claim.

On a frozen set of English questions, all required checks passed on 54 of 64 offline answers and 55 of 64 with the local language model. Review source records, tool choices and geographic constraints. Later development on these items does not yield a new holdout.

> **How to audit**
>
> Start with the versioned run and input receipts. Follow EXPERIMENTS.md for splits, seeds and commands. Use BENCHMARKS.md for hardware and timing, DATA_SOURCES.md for attribution, and the technical JSON links on each page for unrounded estimates.

Panel f9a0cfd4c17ed85c   /   Forecast run 4a655819fdc76909   /   NYC TLC. Study archives contain fitted comparisons, negative results and exclusions. Deployment in a public cloud and causal effects in the field remain untested.

Evidence | [imagery.json](../../reports/imagery.json) · [copilot-frozen-offline.json](../../reports/copilot-frozen-offline.json) · [copilot-frozen-local.json](../../reports/copilot-frozen-local.json) · [BENCHMARKS.md](../../BENCHMARKS.md)
