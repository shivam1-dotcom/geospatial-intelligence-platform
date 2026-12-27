# XGBoost pickup models

These three fit artifacts estimate realized yellow-taxi pickups per TLC zone in the 15, 30 or 60 minutes after an issue. Use the [TLC data preparation](../../../README.md) and [model card](../../../MODEL_CARD.md) for eligibility, geography, time availability and limitations. Each numeric subdirectory contains an XGBoost UBJ file and the full fitting receipt with exact features, sampled training rows, time split scores, revision and data ID. The preselected 120 boosting rounds used Poisson count loss, CPU histogram trees, depth seven, subsampling and seed 42. Training used at most 400,000 examples per horizon from January through April 2024. May contains the validation period and disjoint calibration window. June is evaluation only.

| Minutes | June rows | MAE | Marginal 90% coverage | Airport coverage |
|---|---:|---:|---:|---:|
| 15 | 757,440 | 1.128 | 90.15% | 77.74% |
| 30 | 757,177 | 1.866 | 90.07% | 77.12% |
| 60 | 756,651 | 3.222 | 90.08% | 78.80% |

The [publication manifest](../../../data/sample/nyc/xgboost.json) identifies the three models together as `9dd6f4252cbe97c7`. All members share a training implementation fingerprint. The Git head advanced between fits. Each member retains its exact training revision in the manifest and exported reports. All 2,271,268 unrounded predictions were rescored using the native boosters. The maximum absolute difference from the frozen predictions was zero. For each horizon the script samples 2,048 held-out rows without replacement and checks TreeSHAP contributions, including bias, against the log mean. Maximum additive discrepancy was below 0.000005. Contributions are descriptive and sensitive to correlated features.

This exploratory comparison is separate from the original six-way contest. No promotion or live service decision follows from scores on a reused evaluation period. Coverage at airport zones was materially below nominal. Do not use pickup totals as a measure of unobserved passenger requests.

After the tabular and graph [studies](../../../EXPERIMENTS.md), run `uv run --extra research python scripts/publish_boost.py`. The app reads the resulting verified arrays without loading the model library. To score new feature matrices, load the matching UBJ with `xgboost.Booster.load_model` and call `inplace_predict` on the ordered columns returned by `Features.design` in the original coordinate and calendar system.
