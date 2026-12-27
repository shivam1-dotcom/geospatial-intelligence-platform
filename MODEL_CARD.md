# NYC Yellow Taxi pickup counts

This card describes the default reference shown in Forecast. The same dashboard exposes experimental challengers, a separate model-release exercise, and specialist studies. Check the prediction unit, availability clock and holdout on each card before comparing values.

| Model or study | Question and evaluation unit | Read next |
|---|---|---|
| Yellow taxi LightGBM | Future pickups over 15, 30 and 60 minutes per taxi zone | [Decision and scorecard](#decision) |
| XGBoost | Matched pickup windows and raw log-rate contributions | [Challenger card](models/nyc/xgboost/README.md) |
| STGCN | Three forecast horizons over a training-only 263-node graph | [Graph card](models/nyc/stgcn/README.md) |
| Deployment exercise | Native model, validation gate, promotion journal and rollback | [Operational card](models/operations/README.md) |
| Traffic | Travel measurements on monitored road links | [Sensor card](models/traffic/README.md) |
| Anomaly analysis | Pickup deviations and the conditional likelihood of unusual counts | [Detectors](models/anomalies/README.md) and [conditional checks](models/anomalies-conditional/README.md) |
| Reported collision locations | Probability per cell conditional on an observed, located report | [Resolution card](models/location-scale/README.md) |
| Image analysis | Spatially separated land-cover labels and change evidence | [Satellite card](models/satellite/README.md) |
| Environment | Station and gauge experiments under explicit publication assumptions | [Environment card](models/environment/README.md) |
| Language model and tool selection | English analytical questions, evidence and appropriate declines | [Model configuration](docs/COPILOT.md) and [frozen benchmark](BENCHMARKS.md#geomind-copilot) |

The [site screen](docs/SITES.md), [road planner](docs/ROUTING.md) and [fleet optimizer](docs/CASES.md) implement decision rules. Their validation concerns rank sensitivity, feasibility or simulated outcomes. Use the [technical report](docs/reports/GeoMind-Technical.md) for paired statistical comparisons.

## Decision

Estimate recorded meter activations by taxi zone for the next 15, 30 or 60 minutes at quarter-hour boundaries. This archived experiment supports retrospective planning. It cannot infer unserved passengers, driver supply, exact locations, passenger waits or live traffic conditions.

## Study and methods

The [TLC input manifest](reports/tlc-receipts.json) identifies the January through June 2024 files. The [quality report](DATA_QUALITY_REPORT.md) reconciles the complete 263-zone panel. Use UTC arithmetic and New York civil time for calendar effects. All windows are left-closed and right-open.

- Fit January 1 through April 30. Fit-stage statistics use only that period. Exclude windows that cross cutoffs and leave a 15-minute availability embargo. Allow a week for lag history. The seed-42 training cap draws 400,000 distinct rows per horizon from the training prefix. Evaluation uses every eligible issue and zone.
- Select by mean absolute error on May 1–16. Calibrate on May 17–31. Freeze model and interval selection. June 1–30 is the final chronological test.
- Simulate a stream with 15 minutes of reporting latency. At 18:00 the most recent count is the 17:30–17:45 interval. TLC's actual publication delay is much longer. No forecasts in this study represent predictions available from the public archive in real time.
- Compare persistence extrapolated from the latest available interval, previous local day and week, training zone/quarter/weekend mean, regularized Poisson regression and a LightGBM count model. Missing seasonal history falls back to persistence in baselines and a negative sentinel in trees.
- Calendar features, lagged pickup statistics, EMA, pickup momentum, projected zone attributes and five-nearest-zone lag features use only information available at issue time. No realized future weather, fare, arrival or trip duration features. Holiday flags are US public holidays. Distances to airports and spatial relationships use interior reference points.
- The selected LightGBM estimators use a Poisson objective, 120 rounds, 48 leaves, 0.085 learning rate, minimum 65 training examples per leaf, L2 regularization 2 and feature fraction 0.9. Native boosters and GLM coefficients live in [models/nyc](models/nyc). The dashboard replays recorded out-of-sample predictions.

## June scorecard

[Run 4a655819fdc76909](reports/forecast-run.json) used code revision b59aa95 and dataset f9a0cfd4c17ed85c. LightGBM won on validation for all three horizons. Mean absolute error is pickups per zone-window. WAPE is the sum of absolute errors divided by the sum of actuals.

| Minutes | Test windows | Last week MAE | Zone-time mean MAE | Poisson MAE | LightGBM MAE | LightGBM WAPE | 90% coverage |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 15 | 757,440 | 1.561 | 1.347 | 1.373 | 1.184 | 25.43% | 90.06% |
| 30 | 757,177 | 2.606 | 2.374 | 2.280 | 1.970 | 21.16% | 89.97% |
| 60 | 756,651 | 4.435 | 4.308 | 3.929 | 3.448 | 18.52% | 89.95% |

A zone-hour crosses four 15-minute bins. Consecutive hour-ahead outcomes overlap. Aggregate scores are descriptive. The report provides segment MAE, RMSE, bias, WAPE, training seasonal-scaled MAE, Poisson deviance with a 1e-6 prediction floor, lower and upper pinball loss, interval width and coverage. WAPE on an all-zero slice is undefined. Many cells have zero outcomes, so inspect both absolute and volume-weighted errors.

## Uncertainty and limitations

The forecast value determines a fixed calibration stratum, split at 0.5, 2, 5, 12, 30, 80 and 160. Use the ceiling of (n+1) times 0.9 as the ordered absolute residual rank, capped at n. Sparse strata with fewer than 40 examples use the pooled quantile. Clip negative lower endpoints to zero. Spatial and serial dependence and drift limit the exchangeability assumption. These are marginal empirical prediction intervals. Do not add endpoints to obtain citywide uncertainty.

**Important limitation.** June 60-minute coverage was 79.35% at airports (1, 132 and 138) and 86.94% for the upper half by training pickup volume. The lower half had MAE 0.403 but WAPE 182.2% due to sparse counts. Do not rely on these estimates as a staffing guarantee. Consider spatially stratified calibration on a fresh development window, then evaluate a later untouched month. The geographic experiment covers one city and half a year. Zone definitions, vendor changes, special events, seasonality and business mix can all shift.

## Reproduce

Run `geomind data download --profile full`, `geomind data process --profile full` and `geomind train --profile full`. Inspect `geomind evaluate --profile full`. A single native booster can be scored with `geomind forecast --profile full --index 14660 --horizon 60`. `pytest tests/test_replay.py` verifies published MAEs directly from bundled arrays. The online parity check requires the corresponding local training files.

## Additional model family

The [joint graph forecaster](models/nyc/stgcn/README.md) is independently versioned. Its dashboard option leaves the original selection untouched. Its separate 60-minute June MAE was 3.356 with 89.98% marginal coverage. Direct short-horizon comparisons require the common issue support in [experiments](EXPERIMENTS.md).

The later [XGBoost series](models/nyc/xgboost/README.md) ships native files, full-horizon replay and feature attribution checks. Next-hour June MAE was 3.222. The nominal 90% intervals covered 78.80% of airport windows. The research comparison leaves the initial reference decision unchanged. The [matched evaluation](EXPERIMENTS.md) restricts all strategies to the same 2,877 issue times for all three horizons.

## Local forecast explanations

Select a single zone and LightGBM, Poisson GLM or XGBoost during the published June test. The API accepts `GET /api/v1/forecast/explain?index=14660&zone_id=230&horizon=60&model=lightgbm`. The supplied XGBoost weights require `--extra research` to explain. Normal replay reads the prediction archive without the model package.

The [service](backend/explain.py) regenerates the original input row from the released observations, training calendar and full-precision geography. The count lags end at the reporting cutoff. A one-day and one-week lag use the matching local time. The service checks the fitted file hash, design order, native score and prediction archive before returning [signed contributions](geomind/interpretation.py).

For the GLM each term is a standardized transformed feature times its learned coefficient. The intercept supplies the base. For the tree models the native TreeSHAP algorithm gives feature contributions and a model-specific base. In both cases use `exp(base_log_mean + sum(log_contribution))` to recover the mean. A +0.1 contribution changes the multiplicative factor by exp(0.1). Summing on the pickup scale is incorrect. The displayed prior-week baseline is an independent comparison. Many features encode related information, and credit can shift between them. A positive sign describes a fitted association. It cannot establish a local event, trend cause or business intervention effect.

[Full verification](reports/forecast-explanations.json) · Reproduce with `uv sync --locked --extra research` then `python -m scripts.check_explanations`. Every June estimate from the three models and three horizons reproduced its stored float32 value. Each of nine fixed samples used 1,024 rows. The largest additive discrepancy was 0.00000451 log units. For interpretation, retain the separate empirical prediction interval and the airport coverage caveat.
