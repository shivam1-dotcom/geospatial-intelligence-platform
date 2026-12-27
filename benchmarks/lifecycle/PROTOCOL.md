# Historical rollout rehearsal, protocol v1

This protocol is for an operations exercise on a previously reported dataset. The June benchmark was already published when these rules were written. It cannot serve as a new blind test. Neither the app's historical selection nor that test report changes as a result of this rehearsal.

## Scope

- Refit two native LightGBM Poisson boosters at 60 minutes on the released full New York panel. Use the original causal spatial features and a one-quarter availability lag. Use the January to April training window, seed 42, 400,000 sampled training examples, two CPU threads and the existing hyperparameters except for 80 and 120 rounds. Check the original 120-round predictions separately.
- Exclude examples whose final observation plus availability lag crosses a split boundary. Require finite nonnegative forecasts for all eligible issues and zones in each gate. Check exact feature order, horizon, dataset, model digest and calendar contract. Do not deserialize pickled Python objects.
- Use 1 through 16 May for selection. Require validation MAE at most the same-hour previous-week baseline MAE and RMSE at most 1.10 times baseline RMSE. Use the existing missing-week fallback to the last available quarter scaled to the horizon.
- Fit provisional 90% split-conformal radii on 17 through 26 May. Withhold the trailing window and lag at the new boundary. Check those radii on 27 through 31 May. Require pooled coverage at least 88% and mean interval width no more than 1.25 times the baseline's, with both calibrated by forecast size. These are engineering tolerances. They do not guarantee conditional calibration. Refit the final radius table on all of the original 17 through 31 May calibration window.
- Use MLflow as the experiment tracker and registered model catalog. Verify downloaded artifacts. Recompute readiness before each change to serving. Only a validated package can join the active history. Log actor, reason, old and new IDs and an increasing generation. Reject stale writes. A normal replacement must have no higher validation MAE. Rollback may return only to a previously active, still eligible package from the same contract.
- To test a complete change sequence, first activate the weaker eligible model in an isolated namespace, then promote the stronger, roll back once and restore the validation winner. Break ties by fewer rounds. If fewer than two meet the gates, report the failed checks without relaxing them. Do not deploy to an external service.

## Monitoring after selection

Monitor the fixed winner on complete June issues. Report MAE, bias, WAPE, coverage and interval width by day and week. Keep airport diagnostics separate. Use a May reference for input and forecast distribution drift. Report reference choice, statistic, thresholds, missing values, and sample count explicitly. Flag a pooled weekly coverage below 88% or MAE above 1.20 times reference for review.

For conditional drift, compare mean forecast error within fixed predicted-demand bands. Standardize the band differences to a common mix, resample complete local dates in blocks and report uncertainty and support. A signal means a change worth investigating. It cannot identify a causal mechanism or prove that a new model will generalize. Monitoring never activates a model automatically. Run the training and validation workflow again with a newly frozen historical window and operator approval before changing a deployment.

## Monitoring implementation choices

The following details are set after the validation rehearsal and before running the drift study. Use May 1-16 as the reference and successive seven-day windows from June 1, retaining the two-day tail. Compare lag15, last60, std60, ema, day, week, neighbor_lag, neighbor_trend and forecast. Use Evidently normalized Wasserstein distance with a 0.10 threshold on a fixed-seed uniform sample of up to 32,768 rows per period. Use every eligible row for metrics and conditional error.

For conditional error use the eight original forecast-size strata with at least 100 observations on each side and representation on every date. Weight changes by the reference distribution on common support. Resample reference and current dates independently in circular two-date blocks with 2,000 replicates. Require six dates per sample for a percentile interval. Flag changes whose 95% interval excludes zero and absolute magnitude exceeds 10% of reference MAE. These exploratory alerts do not adjust for multiple comparisons. Short windows remain descriptive.
