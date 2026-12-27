"""Daily causal panel and held-out interval checks."""

import json

import numpy as np
import pytest

from geomind.environment.forecast import (
    DATES,
    candidates,
    features,
    partitions,
    radius,
    reliability,
    trial,
)


def sample():
    rng = np.random.default_rng(42)
    rain = rng.exponential(4, (len(DATES), 3)) * (rng.random((len(DATES), 3)) < 0.24)
    return rain, np.array([[580, 4490], [590, 4495], [610, 4550]], float)


def test_full_calendar_prior_day_features_are_stable_before_issue():
    z, points = sample()
    z[169, 0] = np.nan
    cols, a = features(z, points)
    day = 530
    z[day:] = 500
    _, b = features(z, points)
    np.testing.assert_allclose(a[: day + 1], b[: day + 1], equal_nan=True)
    assert np.all(b[day + 1, :, cols.index("lag_1")] == 500)
    assert np.isnan(a[170, 0, cols.index("lag_1")])
    assert a[170, 0, cols.index("lag_2")] == z[168, 0]
    assert a[170, 0, cols.index("region_previous")] == pytest.approx(z[169, 1:].mean())


def test_exact_dates_missing_targets_and_split_disjointness():
    z, _ = sample()
    z[0, 0] = np.nan
    z[400, 1] = np.nan
    masks = partitions(z)
    ok = sum(masks.values())
    assert ok.max() == 1 and not ok[0].any() and ok[1, 0] == 0
    assert list(ok[399:403, 1]) == [1, 0, 0, 1]
    for mask, day in zip(
        masks.values(), ("2023-01-02", "2024-01-01", "2024-04-01", "2024-07-01"), strict=True
    ):
        assert DATES[np.flatnonzero(mask.any(1))[0]].strftime("%Y-%m-%d") == day
    with pytest.raises(ValueError):
        partitions(z[1:])


def test_frozen_calibration_radius_and_reliability_boundaries():
    z = np.arange(1, 11, dtype=float)
    assert radius(z, np.zeros_like(z), np.ones(10, bool)) == 10
    with pytest.raises(ValueError):
        radius(z, np.zeros_like(z), z < 4)
    p = np.array([0, 0.3, 1, 1])
    rows = reliability(p, np.array([0, 0.4, 1, 7]), np.ones(4, bool))
    assert rows[-1] == {"bin_from": 0.8, "n": 2, "probability": 1, "observed": 1}


@pytest.mark.parametrize("kind", ["precip_mm", "pm25"])
def test_no_heldout_targets_in_fit_and_serialized_predictions(kind):
    z, points = sample()
    z[-3, 0] = np.nan
    bundle, report, forecast = trial(z, points, kind)
    frozen = json.loads(json.dumps(bundle, allow_nan=False))
    names, x = features(z, points)
    assert names == frozen["features"]
    predicted, wet = candidates(frozen, x)
    support = np.isfinite(forecast["forecast"])
    assert support[-3, 0] and not support[-2, 0]
    assert not support[DATES < "2024-07-01"].any()
    assert (forecast["upper"][support] >= forecast["lower"][support]).all()
    np.testing.assert_array_equal(
        predicted[bundle["selected"]][support], forecast["forecast"][support]
    )
    if kind == "precip_mm":
        assert all(p.min() >= 0 and p.max() <= 1 for p in wet.values())
        assert "wet_interval" in report
    else:
        assert not wet and "probability" not in forecast
    z[DATES >= "2024-07-01"] = 120
    updated, other, _ = trial(z, points, kind)
    assert bundle == updated
    assert other["test"] != report["test"]
