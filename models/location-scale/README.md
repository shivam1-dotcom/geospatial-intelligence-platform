# Model card · resolution and reported location

## Intended use

Compare the spatial scale of a discrete probability model on the same historical study area. Use it to design aggregation and validation studies. The output is a distribution conditional on a geocoded collision report. It has no traffic volume, vehicle distance, street exposure or person-level denominator. It should not drive individual risk assessments, enforcement or real-time responses.

## Information and assumptions

The six monthly NYPD extracts are identified by SHA-256 in the [receipt](../../reports/location-scale.json). The target is an H3 resolution 10 cell overlapping a TLC study polygon. The support depends on polygons alone. Logical parent cells at coarser resolutions pool counts. Each eligible child receives an equal share of its group's probability, including children at the boundary. This allocation represents neither uniform land area nor uniform population.

For a group with training count *c*, sample size *N*, *k* eligible children and *M* eligible cells in the study, a child receives

```text
P(child) = (1 - smoothing) * c / (N * k) + smoothing / M
```

Zero-count groups receive positive probability from the uniform component. The primary fit uses 10% smoothing. The model discards fine-cell predictions after scoring and publishes aggregate statistics and daily differences. The dataset contains revised event records, with no guaranteed as-of publication schedule. Results describe a retrospective split.

## Evaluation and limitations

January through March fit the distribution, April is excluded, May selects a scale and June is held out. See the [frozen design and results](../../EXPERIMENTS.md#experiment-4--spatial-resolution-of-a-location-model). Resolution 9 had the lowest primary May and June log loss. Resolution 10 captured more reports in its top tenth with greater exposure to unseen cells. Training duration and smoothing affected rankings. The uncertainty interval reflects resampling dates in one month and omits selection, geocoding and future reporting uncertainty. The experiment does not test other cities.

## Reproduce

Use the locked project environment, full NYC replay, and the same [city sources](../../docs/CIVIC.md). Source revisions can change counts. Rebuilding a different vintage is a new experiment.

```sh
python -m scripts.location_scale --verify
python -m pytest -q tests/test_location_scale.py tests/test_location_evidence.py
```

Omit `--verify` and set `--output runs/new-location-study.json` to write a comparison elsewhere. The report identifies the input geography, cell support, source files, code hashes, H3 versions, split and block-resampling method. No pretrained binary is required for this count model.
