import numpy as np
import pandas as pd
import pytest

from geomind.anomalies.conditional import Context, lag_grid, matrix
from geomind.config import NY


def make():
    t = pd.date_range("2024-01-01", "2024-04-30", freq="15min", tz=NY)
    y = np.random.default_rng(6).poisson(12, (len(t), 4)).astype("f")
    geo = np.column_stack([np.arange(4), np.arange(4)])
    peers = np.array([[1, 2], [0, 3], [1, 3], [0, 1]])
    return t, y, geo, peers


def test_current_local_and_future_changes_cannot_modify_expectation():
    t, y, geo, neighbors = make()
    a = Context.build(t, y, geo, neighbors)
    idx = np.array([7250, 9260, 10141])
    places = np.array([1, 3, 2])
    before = matrix(a.design(idx, places))
    for q, (i, j) in enumerate(zip(idx, places, strict=True)):
        delta = y.copy()
        delta[i, j] += 430
        delta[i + 1 :] += 50
        b = Context.build(t, delta, geo, neighbors)
        np.testing.assert_equal(before[[q]], matrix(b.design(np.array([i]), np.array([j]))))
        neighbor = neighbors[j, 0]
        delta[i, neighbor] += 1
        c = Context.build(t, delta, geo, neighbors)
        assert c.design(idx, places)["nearby"][q] == a.design(idx, places)["nearby"][q] + 1
    neighbors[0, 0] = 0
    with pytest.raises(ValueError):
        Context.build(t, y, geo, neighbors)


def test_wall_time_historical_offsets_and_no_negative_wraparound():
    t, y, geo, w = make()
    a = Context.build(t, y, geo, w)
    i = t.get_loc(pd.Timestamp("2024-03-11 04:00", tz=NY))
    j = t.get_loc(pd.Timestamp("2024-03-04 04:00", tz=NY))
    assert i - j == 668 and a.weekly[i, 1] == j
    row = a.design(np.array([i]), np.array([3]))
    assert row["same_weekday"][0] == pytest.approx(np.mean(y[a.weekly[i], 3]))
    missing = t.get_loc(pd.Timestamp("2024-03-17 02:00", tz=NY))
    x = a.design(np.array([missing]), np.array([0]))
    assert np.isnan(x["prior_week"][0])
    assert np.isfinite(x["same_weekday"][0])
    with pytest.raises(ValueError):
        a.design(np.array([10]), np.array([1]))
    with pytest.raises(ValueError):
        lag_grid(t[::-1])
