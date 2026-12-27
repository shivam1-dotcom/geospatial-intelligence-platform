# Model card · closed-quarter pickup expectation

Use the native LightGBM text model and [manifest](manifest.json) only to review an observed quarter. This is an estimate conditional on current activity in **other** zones. Do not issue it as a forecast. Individual location counts are observed Yellow Taxi trips.

The [implementation](../../geomind/anomalies/conditional.py) samples 400,000 March–May 2024 zone-quarters without replacement with seed 42. Fit 160 rounds with a Poisson objective. Zone column indices and local weekdays are categorical. Input order is in the manifest. Inputs include lagged counts, an average of twelve nearby quarters in the previous four same weekdays, within-day and weekly calendar features, US holidays, location, the current count at five nearest other zones and current totals excluding the target. The repeated-hour months are outside the supported range. Missing reference cells after the spring clock change remain unknown.

Tests perturb the current target and all later values and reproduce its inputs exactly. Native save/reload reproduced 1,000 predictions. [Study receipt](../../reports/anomaly-conditional.json) · [Protocol](../../EXPERIMENTS.md#anomaly-follow-up-registered-before-scoring-july).

A network-wide change can move both predictors and outcomes, masking regional shocks. Biased coverage, shifting travel patterns, fare supply and recent counts from unusual periods can affect the expectation. The Poisson objective targets the mean. It does not establish conditional variance or calibrated incident probabilities. The thresholds are empirical and separate from the fitted model.
