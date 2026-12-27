"""Small independent spatial likelihood checks using generated design matrices."""

import numpy as np
import pytest

pytest.importorskip("rasterio")
pytest.importorskip("libpysal")
pytest.importorskip("spreg")

from geomind.environment.regression import LABELS, graph, moran, solve, standardize, verify


def design():
    rng = np.random.default_rng(324)
    coords = rng.random((90, 2))
    x, center, scale = standardize(np.c_[rng.normal(size=(90, 3)), coords])
    np.testing.assert_allclose(x[:, 4:] * scale[3:] + center[3:], coords, atol=1e-12)
    w = graph(coords, 6).sparse
    innovation = rng.normal(0, 0.2, len(x))
    noise = np.linalg.solve(np.eye(len(x)) - 0.7 * w.toarray(), innovation)
    y = x @ np.array([30, -1.5, 0.6, -0.2, 0, 0]) + noise
    return x, y, coords, w


def test_sparse_estimates_and_prewhitening_agree_with_reference():
    x, y, c, w = design()
    sol, e = solve(x, y, w)
    beta = np.array(list(sol["coefficients"].values()))
    u = y - x @ beta
    np.testing.assert_allclose(e, u - sol["lambda"] * (w @ u), atol=1e-11)
    det = np.linalg.slogdet(np.eye(len(y)) - sol["lambda"] * w.toarray())[1]
    expected = 0.5 * len(y) * (1 + np.log(2 * np.pi * np.mean(e**2))) - det
    assert np.isclose(sol["negative_log_likelihood"], expected)
    assert np.allclose(list(sol["ols_coefficients"].values()), np.linalg.lstsq(x, y, rcond=None)[0])
    assert tuple(sol["coefficients"]) == LABELS
    assert verify(x, y, c)["maximum_parameter_error"] < 1e-4
    assert sol["lambda"] > 0
    assert sol["aic"] < sol["ols_aic"]


def test_spatial_weights_are_symmetric_before_standardization():
    x, y, c, w = design()
    assert (w.astype(bool) != w.T.astype(bool)).nnz == 0
    assert np.allclose(w.sum(axis=1), 1)
    assert not w.diagonal().any()
    assert moran(np.ones(len(x)), w)["i"] is None
    positive = moran(c[:, 1], w, draws=49)
    assert positive["i"] > 0.8 and positive["p"] == 0.02
    assert positive == moran(c[:, 1], w, draws=49)
    with pytest.raises(ValueError):
        solve(x, y, 2 * w)
    with pytest.raises(ValueError):
        solve(x, y, w, LABELS[1:])
    with pytest.raises(ValueError):
        solve(x, x[:, 2], w)
    with pytest.raises(ValueError):
        graph(c, len(x))
    with pytest.raises(ValueError):
        graph(np.vstack([c, c[0]]), 4)
    for a in (c[:, 0], np.c_[c, c], np.c_[c, np.ones(len(x))], np.c_[c, np.full(len(x), np.nan)]):
        with pytest.raises(ValueError):
            standardize(a)
