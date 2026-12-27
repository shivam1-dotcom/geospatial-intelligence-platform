# Experiment 6 · Does this NYC workload benefit from the GPU?

Freeze the input releases, problem sizes, precision, repetitions and interpretation rules before timing either execution path. Run one worker process per engine. Use the same Linux interpreter, machine and CPU thread cap for comparative results. A portable CPU-only run can validate functionality on a separate machine, but cannot serve as the denominator for a speed comparison.

## Workloads

Use the checked-in Yellow Taxi release, full street graph and site candidates. Check SHA-256 digests before timing. Integer groupings preserve zeros. Reject incomplete coverage for this experiment. Use nested samples under seed 42. The elementary operations are computational benchmarks, separate from model selection and operational validation.

| Work | CPU reference | GPU path | Input sizes |
|---|---|---|---|
| Sum pickups and arrivals by New York service date and taxi zone | pandas, plus Polars | cuDF | 65,536, 524,288 and all 4,594,084 zone-quarters |
| Derive four-quarter trailing pickup sums for each zone | NumPy | CuPy | 256, 2,048 and 17,468 consecutive citywide frames |
| Closest of 40 candidates by great-circle distance | NumPy exhaustive, plus scikit-learn BallTree | CuPy exhaustive | 4,096, 32,768 and 104,035 real street junctions |
| Linear demand model with L2 penalty | scikit-learn Ridge | cuML Ridge | 8,192, 65,536 and 262,144 training rows |
| Histogram boosted trees | XGBoost CPU | XGBoost CUDA | Same training sets |
| Two hidden layers of 64 ReLU units | PyTorch CPU | PyTorch CUDA | Same training sets |

All distances use a 6,371,008.8 m sphere in float64. This is a spatial screening measure. Evaluate all candidate identities and distances. Keep even the simpler exhaustive CPU baseline and compare against the tree index, including construction. Tune the CUDA chunk size independently with 1,024, 4,096 and 8,192 junctions at the middle problem size. Use the fastest median that fits in memory. Report the calibration timings separately from the main trials.

## Model inputs and matched work

Predict one quarter of realized pickups. Train on January through April 2024 after seven days of history. Evaluate on the same fixed random 32,768 cells from June for each fit. Use a one-quarter reporting delay. The newest quarter starts at issue minus 30 minutes. Include its pickups and arrivals, the preceding available hour's pickup sum, one-day and one-week lags, zone coordinates and local calendar terms. Standardize inputs on each training sample. Freeze samples across all engines. No tuning or ranking on June. Scores check computational agreement on this benchmark only.

- Ridge uses double precision and penalty 1. Fit an intercept.
- XGBoost uses the histogram algorithm for 64 rounds with Poisson loss, 128 bins, depth 6 and learning rate 0.15. Use one common seed and all rows and columns per round. Require the fitted configuration to report the requested device.
- Use the same initialized PyTorch weights and seeded permutations for both devices. Train for three epochs on log1p counts with mean squared error and Adam. Use batches of 2,048, float32 and no mixed precision or TF32. Convert back to pickups and clip negative forecasts at zero. The models are timing probes and do not replace the deployed forecasts.

## Measurement

A warm trial starts with identical, preloaded host arrays and ends when all results are back on the host. Include data conversions, index construction or fitting, synchronization, device transfers and result materialization. Record input transfer, compute and output transfer separately where the library exposes those boundaries. File verification, input construction, interpreter and import time are outside this clock. Record preparation and first call separately. Report process wall time for the complete multi-size worker, including preparation and checks.

Use one first call then five timed repetitions per size, including complete refits. Limit CPU math and estimator parallelism to two threads. Report each timing, median, range and ratio of medians. Describe differences under 5% as similar. Five repetitions are descriptive, with no inference to a different machine. Report package versions and device details. Sample process RSS and device-wide used memory while running. Device readings include unrelated desktop use. Record missing observations explicitly. Keep graphics memory headroom and stop the affected worker cleanly on an allocation error. Isolate each library and retain CPU results if a CUDA dependency is unavailable.

## Consistency gates

Compare canonical outputs from the same sample before interpreting speed. Retain a digest of the input arrays and outputs, plus maximum differences. Any failed gate disqualifies a speed comparison.

- Require identical grouped keys and integer totals, and identical trailing sums.
- Require matching nearest candidates and absolute distance errors below 1 mm. Report any ties separately.
- Require finite aligned predictions. For Ridge use maximum absolute difference below 0.001 pickup. For histogram trees and neural nets allow different floating-point trajectories. Check both mean absolute prediction difference and the difference in held-out MAE. The former must be at most 0.25 pickup. The latter must be at most the larger of 0.03 pickup and 3% of reference MAE. Publish both metrics even for a failed check.
- Treat a device fallback, missing measurement, data mismatch, training failure or failed consistency check as a separate outcome. Never calculate a GPU speed ratio for CPU fallback.
