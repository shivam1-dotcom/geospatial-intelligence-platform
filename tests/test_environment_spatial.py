"""Spatial invariants, including an explicit holdout contamination experiment."""

import numpy as np
import pytest

from geomind.environment.fields import METHODS, Variogram, fit, support, weights
from geomind.environment.interpolation import block_difference, loss, split_predictions

SQUARE = np.array([[0, 0], [1, 0], [0, 1], [1, 1]], float)
VAR = Variogram(0.3, 1.6, 2.1)


@pytest.mark.parametrize("method", METHODS)
def test_interpolators_reproduce_constants_and_stations(method):
    x = np.vstack([SQUARE, [[0.5, 0.5]]])
    w, var = weights(SQUARE, x, method, VAR)
    np.testing.assert_allclose(w @ np.full(4, 4.3), 4.3)
    if method != "mean":
        np.testing.assert_allclose(w[:4], np.eye(4))
    if method not in ["nearest"]:
        np.testing.assert_allclose(w[-1], 0.25)
    if var is not None:
        assert var.min() >= 0
        # Error variance from the covariance definition, independent of the multiplier sign.
        cov = VAR.covariance(np.linalg.norm(SQUARE[:, None] - SQUARE, axis=2)) + 0.3 * np.eye(4)
        v = VAR.covariance(np.linalg.norm(SQUARE - 0.5, axis=1))
        assert var[-1] == pytest.approx(1.9 - 2 * w[-1] @ v + w[-1] @ cov @ w[-1])


def test_guard_unsupported_extrapolation_and_coincident_sites():
    xy = np.array([[0.5, 0.5], [1.1, 1.1], [2, 2]])
    keep, dist, n = support(SQUARE, xy)
    assert keep.tolist() == [True, False, False] and (n == 4).all() and dist.min() > 0
    assert not support(SQUARE * 30, np.array([[15.0, 15.0]]))[0][0]
    assert not support(SQUARE[:3], xy)[0].any()
    assert not support(np.zeros_like(SQUARE), xy)[0].any()
    with pytest.raises(ValueError, match="coincident"):
        weights(np.zeros_like(SQUARE), xy, "ordinary_kriging", VAR)
    with pytest.raises(ValueError):
        Variogram(-1, 2, 1)


def test_out_of_fold_no_neighbor_or_future_leakage():
    xy = np.array(
        [[0, 0], [1.1, 0], [4, 3], [8, 1], [7, 7], [11, 3], [4, 10], [3, -2], [0, 6]], float
    )
    rng = np.random.default_rng(42)
    z = rng.normal(size=(106, len(xy))) + 6
    z[::4, 4] = np.nan
    train = np.arange(len(z)) < 80
    a, _, qa = split_predictions(xy, z, train, 0)
    assert qa["excluded"] == [0, 1]
    z[:, :2] = 100
    b, _, qb = split_predictions(xy, z, train, 0)
    assert qa == qb
    for m in METHODS:
        np.testing.assert_allclose(a[m], b[m])
    z[~train, 2:] += 32
    c, _, qc = split_predictions(xy, z, train, 0)
    assert qa == qc
    for m in METHODS:
        np.testing.assert_allclose(a[m][train], c[m][train])
        np.testing.assert_allclose(a[m][~train] + 32, c[m][~train])


def test_robust_fit_has_reproducible_permutation_diagnostic():
    x = np.c_[np.arange(10), np.zeros(10)]
    data = np.random.default_rng(42).normal(size=(90, 1)) * x[:, 0]
    model, qa = fit(x, data, 99)
    assert qa["rho"] > 0.99 and qa["one_sided_p"] <= 0.05
    assert model.partial_sill > 0
    assert fit(x, data, 99)[1] == qa
    with pytest.raises(ValueError, match="Insufficient"):
        fit(x, data[:25])


def test_paired_calendar_bootstrap_has_expected_sign_and_support():
    a = np.zeros((32, 4))
    ok = np.ones_like(a, dtype=bool)
    ok[:3, :1] = False
    p = a + 3
    p[~ok] = np.nan
    res = block_difference(a, a + 2, p, ok, 6)
    assert res["q025_q975"] == [-1, -1] and res["estimate"] == -1
    assert loss(a, p, ok)["n"] == 125
    with pytest.raises(ValueError):
        loss(a, p, ~ok)
