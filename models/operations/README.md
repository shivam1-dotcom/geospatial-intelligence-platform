# NYC operations rehearsal model card

These two 60-minute Poisson regressors exercise the [validation and rollback protocol](../../benchmarks/lifecycle/PROTOCOL.md). They predict Yellow Taxi pickup counts per zone for a complete hour starting at the issue time. This is a historical reconstruction for operational testing. Trips that did not take place are unobserved. These estimates cannot establish unmet demand, actual wait times, driver income or the impact of a dispatch decision.

Both candidates trained from the same 400,000 training rows using the [original feature definitions](../../geomind/forecasting/features.py), seed 42, two CPU threads and a 15-minute reporting delay. The [catalog](catalog.json) records git revision, hardware, MLflow run, model ID, version and verified alias for each change. Each package contains a native booster and a card with SHA-256, sample period, feature and policy contract, parameters, version pins, normalized split gain, validation results and calibration widths. Use the locked uv environment for reproduction. MLflow's auxiliary conda specification gave a warning about its pip version under uv. The tracked Python packages and hashes are recorded separately.

| MLflow version | Rounds | Fit seconds | Selection MAE | Check coverage | Mean width | Decision |
|---|---:|---:|---:|---:|---:|---|
| 1 | 80 | 5.33 | 3.5672 | 89.39% | 13.12 | Rehearsal baseline and rollback target |
| 2 | 120 | 8.25 | 3.2645 | 89.79% | 12.70 | Validation winner, restored at generation 4 |
| Previous week | – | – | 3.8106 | 92.10% | 18.17 | Comparator |

Selection used 402,916 issue-zone pairs on May 1-16. Coverage and width here refer only to the later May 27-31 readiness set, following provisional interval fitting on May 17-26. Final interval radii use the full original calibration window. June was already published when this operations study began. It was excluded from every activation and from the ranking. See the [original study](../../MODEL_CARD.md) for held-out performance and weaknesses, including airport coverage.

Version 2 reproduced the original native text after newline normalization. Its downloaded MLflow native file also matches the SHA-256 of the original published booster. [Full parity results](../../reports/rollout-parity.json) cover all 756,651 complete June predictions, lower bounds and upper bounds plus 97 separate one-issue calls. This directory contains a read-only export from an isolated local deployment, without credentials or tracking databases. The operator workflow is documented in [Model operations](../../docs/OPERATIONS.md).
