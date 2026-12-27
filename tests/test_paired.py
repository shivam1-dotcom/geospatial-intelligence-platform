import numpy as np
import pandas as pd
import pytest

from geomind.research.paired import daily, pool, residual_moran


def test_common_days_and_block_draws() -> None:
    t = pd.date_range("2024-03-09", periods=95, freq="h", tz="America/New_York")
    y = np.zeros((len(t), 2))
    a = daily(t, y, y + 2)
    b = daily(t, y, y + 5)
    assert a.counts.tolist() == [48, 46, 48, 48]
    import json

    decoded = json.loads(json.dumps(a.record(), allow_nan=False))
    assert decoded["counts"] == [48, 46, 48, 48]
    assert decoded["totals"] == [96, 92, 96, 96]
    assert a.contrast(b)["paired_block_95"] == [-3.0, -3.0]
    assert a.contrast(b)["better_dates"] == 4
    assert pool([a, b]).mae == 3.5
    with pytest.raises(ValueError):
        a.contrast(daily(t[:-1], y[:-1], y[:-1]))
    with pytest.raises(ValueError):
        daily(t, y, y + np.nan)


def test_mean_bias_moran() -> None:
    weights = np.array([[0, 1, 0, 0], [1, 0, 0, 0], [0, 0, 0, 1], [0, 0, 1, 0]], float)
    assert residual_moran(np.zeros((6, 4)), weights)["moran_i"] is None
    err = np.tile([-1, -1, 1, 1], (5, 1))
    assert residual_moran(err, weights)["moran_i"] == 1
    assert residual_moran(err[:, [0, 2, 1, 3]], weights)["moran_i"] == -1
