from datetime import date

import numpy as np
import pytest

from geomind.forecasting.features import Features
from geomind.lake.panel import Panel
from geomind.research.validation import adjustment, coverage, ordered, rolling_indices


def test_crossed_quantiles_sorted_and_calibrated() -> None:
    q = ordered(np.array([[4, -2, 2], [0, 1, 3], [3, 1, 2]]))
    np.testing.assert_array_equal(q, [[0, 2, 4], [0, 1, 3], [1, 2, 3]])
    truth = np.array([5, 3, 0])
    delta = adjustment(truth, q)
    assert delta == 1
    assert coverage(truth, q, delta)["coverage"] == 1
    with pytest.raises(ValueError):
        ordered(np.array([[2, np.nan, 4]]))


def test_rolling_origin_always_purges(panel: Panel) -> None:
    f = Features(panel)
    t, z, u, v = rolling_indices(f, date(2024, 1, 12), date(2024, 1, 17), 1000, 42)
    assert len(t) == len(z) == 1000 and t.max() + 4 + f.lag <= u.min()
    assert np.all(u % 4 == 0) and v.max() == 3
    assert u.max() + 4 + f.lag <= f.panel.offset(date(2024, 1, 17))
    with pytest.raises(ValueError):
        rolling_indices(f, date(2024, 1, 12), date(2024, 1, 20), 1000, 42)
