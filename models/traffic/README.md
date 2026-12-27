# NYC sensor travel time

**Question** · How long will it take to traverse a monitored link, using the median of the next quarter's DOT travel-time reports as a proxy? This retrospective task assumes the previous interval's reports are available at the boundary. Publication delays beyond the reported receipt time are unknown.

**Input and target** · [NYC DOT](../../DATA_SOURCES.md) supplied the only road measurements. The 76 eligible major-road links have a frozen definition and a plausible relation between shape length, speed and duration. Interpret the source units as mph and seconds. Clock and seasonal features describe the issue time. Log travel time, speed, report counts and missingness enter through completed bins only. Check [excluded observations and coverage](../../DATA_QUALITY_REPORT.md) before generalizing. There is no direct observation of the exact experience of any one driver.

## Reproduce

From the repository root in a synchronized environment with the research and deep extras, run the following. The first command contacts NYC Open Data if an asset is absent. The remainder work on local files.

```bash
geomind data traffic
geomind data process-traffic
geomind traffic-study
geomind publish-traffic
pytest -q tests/test_dot.py tests/test_traffic_study.py tests/test_traffic_replay.py
```

Train on May 2024, after one week of history for learned predictions. Calibrate a separate absolute residual radius per link on June 1–14. Test once per quarter on June 15–30. Predict where the prior measurement exists and evaluate where the target also exists. All scores below use 114,387 matched observations. The target is the median duration reported within the quarter that begins at the issue time. The time-of-day reference uses all of May. Learned models fit log change relative to the last reading, with restored values clipped to the same 5–3,600 second support as the cleaning policy.

| Method | MAE (seconds) | RMSE (seconds) | 90% interval coverage |
|---|---:|---:|---:|
| Previous quarter | 45.612 | 134.842 | 90.93% |
| Weekday / weekend slot median | 78.184 | 197.380 | 90.25% |
| Pooled ordinary least squares | 46.077 | 125.843 | 90.99% |
| Random forest | 43.577 | 122.476 | 90.84% |
| XGBoost using own history | 42.177 | 121.131 | 90.83% |
| XGBoost with nearby links | 42.180 | 121.277 | 90.87% |
| LSTM | 43.231 | 123.980 | 90.82% |
| Graph convolution + LSTM | 43.346 | 124.072 | 90.81% |

The prespecified XGBoost model with neighbours reduced MAE by 3.43 s relative to the previous reading. The paired 95% interval is 3.09–3.77 s, using 5,000 three-day circular moving-block draws over all links together. Its MAE difference from local XGBoost was +0.003 s (−0.066 to +0.071). The graph LSTM difference from the shared LSTM was +0.115 s (+0.050 to +0.180). Endpoint proximity did not demonstrate an improvement. The short evaluation period and multiple comparisons limit inference.

**Operational caution** · The primary model's mean 90% interval width was 221.93 seconds and its worst link achieved just 83.17% coverage. Calibration relies on stable residual distributions. Reported coverage is empirical, with no guarantee on the next day or rare incidents. Longer journeys contribute more absolute seconds of error. Spatial selection favours continuously monitored roads, and implausibly low measurements were screened out.

**Artifacts** · [Experiment and daily sufficient statistics](../../reports/traffic-study.json) carry source hashes, estimator settings, training traces, versions, order statistics and paired comparisons. Each native UBJ file was reloaded and rescored during fitting. LSTM has 2,593 parameters and the graph variant has 2,849. Both use an eight-step sequence, a shared encoder, one 16-unit LSTM and a regression head. The graph variant adds a linear transform of pooled endpoint neighbours at each step. The two weights-only SafeTensors contain the fixed adjacency. No pickle is required. Regenerate features with `geomind.traffic.features.design` in the exact sensor order in the report. Refit the forest from its recorded settings. Inference for the offline historical interface reads [published arrays](../../data/sample/traffic) and requires no deep learning runtime.
