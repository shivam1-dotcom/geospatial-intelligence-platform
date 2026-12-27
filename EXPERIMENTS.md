# Experiments

Preregistered main comparison uses January–April training, May validation and calibration, June testing. Choose on validation MAE. Report forward pickup count errors, interval quality, and simulated fleet outcomes separately.

Reference run command: `geomind train --profile full`. Model options frozen before scoring include 120 Poisson LightGBM rounds, 48 leaves, learning rate 0.085, row cap 400,000 per horizon, seed 42 and two CPU threads. The comparison set is previous available 15-minute rate, previous day, previous week, historical zone-time average, Poisson regression and LightGBM. Test results cannot change selection.

The full [machine-readable run](reports/forecast-run.json) and [model card](MODEL_CARD.md) provide counts, definitions, uncertainty, subgroup results and selected parameters. Checks recompute all 18 MAEs from held-out arrays. Forecasting is a historical as-if stream. A 15-minute delay is a design assumption, not TLC publication latency.
