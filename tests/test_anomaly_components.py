import numpy as np
import pandas as pd
import pytest

from geomind.anomalies import ranks, signals


def setup(seed=7):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2024-01-01", tz="America/New_York", freq="15min", periods=3500)
    y = rng.poisson(10, (len(dates), 4)).astype("f")
    key = signals.clock(dates)
    ref = signals.Season.fit(y[:2000], key[:2000])
    w = (1 - np.eye(4)) / 3
    return y, key, ref, w


def test_midnight_weekly_wrap_quiet_cells_and_spring():
    times = pd.date_range(
        "2024-01-01", tz="America/New_York", freq="15min", periods=2 * signals.WEEK
    )
    z = np.zeros((len(times), 2))
    z[-1, 1] = 20
    k = signals.clock(times.tz_convert("UTC"))
    ref = signals.Season.fit(z, k)
    assert ref.mean[0, 1] == ref.mean[1, 1] == 2 and ref.mean[2, 1] == 0
    assert (ref.sd[:, 0] == 1).all() and (ref.mad[:, 0] == 1).all()
    spring = pd.date_range("2024-03-10 01:45", tz="America/New_York", freq="15min", periods=4)
    assert np.diff(signals.clock(spring)).tolist() == [5, 1, 1]
    for invalid in (spring.tz_localize(None), spring[[0, 2]], spring + pd.Timedelta(minutes=1)):
        with pytest.raises(ValueError):
            signals.clock(invalid)
    with pytest.raises(ValueError):
        signals.Season.fit(z[:500], k[:500])


def test_sparse_spatial_signal_and_no_later_information():
    y, key, ref, w = setup()
    s = signals.Signals.build(y, key, ref, w)
    t = np.arange(2030, 2070)
    j = t % 4
    a = s.batch(t, j)
    assert np.allclose(a.spatial, s.z[t, j] - (s.z[t] @ w.T)[np.arange(len(j)), j], atol=1e-6)
    changed = y.copy()
    changed[2070:] += 500
    b = signals.Signals.build(changed, key, ref, w).batch(t, j)
    for name, x in vars(a).items():
        np.testing.assert_equal(x, getattr(b, name))
    with pytest.raises(ValueError):
        s.batch(np.arange(5), np.zeros(5, int))
    with pytest.raises(ValueError):
        signals.Signals.build(y, key, ref, np.eye(4))


def test_isolated_point_injections_match_recomputing_the_entire_history():
    y, key, ref, w = setup()
    s = signals.Signals.build(y, key, ref, w)
    before = y.copy()
    i, j = np.array([2291]), np.array([2])
    for value in (0, 9, 60, 900):
        a = s.batch(i, j, np.array([value]))
        changed = y.copy()
        changed[i, j] = value
        b = signals.Signals.build(changed, key, ref, w).batch(i, j)
        for name, x in vars(a).items():
            np.testing.assert_allclose(x, getattr(b, name), atol=2e-5)
    np.testing.assert_equal(s.y, before)
    for minus in (-1, 0.1, np.nan, np.inf):
        with pytest.raises(ValueError):
            s.batch(i, j, np.array([minus]))


def test_sequential_change_statistic_does_not_bridge_unknowns():
    z = np.array([0, 1, 2, 6, np.nan, -3, -1, 0.1]).reshape(-1, 1)
    p, n = signals.cusum(z)
    assert np.allclose(p.ravel(), [0, 0.5, 2, 5.5, 0, 0, 0, 0])
    assert np.allclose(n.ravel(), [0, 0, 0, 0, 0, 2.5, 3, 2.4])


def test_finite_ranks_include_all_ties_and_separate_calibration_windows():
    x = np.array([[1, 2, 2, 3]]).T
    assert ranks.rank(x, np.arange(5)[:, None]).ravel().tolist() == [5, 5, 4, 2, 1]
    raw = np.random.default_rng(42).integers(0, 12, size=(600, 6, len(ranks.METHODS)))
    raw[:250, 0] = 0
    values, base, den = ranks.calibrate(raw, 150, 250)
    assert den.tolist() == [151] * 9 + [101]
    assert values.shape == (350, 6, 10)
    t, j = np.indices((350, 6)).reshape(2, -1)
    actual = ranks.individual(raw[:150], base, j, raw[250 + t, j])
    np.testing.assert_equal(actual, values[t, j])
    raw[400:] = 10000
    after, _, _ = ranks.calibrate(raw, 150, 250)
    np.testing.assert_equal(after[:150], values[:150])
    with pytest.raises(ValueError):
        ranks.calibrate(raw, 150, 150)


def test_review_gate_and_information_scale():
    tail = np.array([0.1, 0.01, 0.001, 0.0001, 1.0])
    assert np.allclose(ranks.severity(tail), [100 / 3, 200 / 3, 100, 100, 0])
    z = np.array([9, 1.5, 1, -2, 9.0])
    delta = np.array([100, 4, 5, -4, 100])
    assert ranks.review(tail, delta, z).tolist() == [False, True, False, True, False]
    assert not ranks.review(tail, delta * 0.1, z).any()
    for out in (0, 2, -1, np.nan):
        with pytest.raises(ValueError):
            ranks.severity(np.array([out]))
