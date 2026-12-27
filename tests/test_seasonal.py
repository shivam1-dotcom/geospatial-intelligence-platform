import numpy as np
import pytest

from geomind.research.seasonal import two_step


@pytest.mark.optional
def test_two_step_against_truncated_filter_and_future_changes() -> None:
    pytest.importorskip("statsmodels")
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    rng = np.random.default_rng(42)
    t = np.arange(700)
    x = rng.poisson(30 + 9 * np.sin(2 * np.pi * t / 24)).astype(float)
    forecast, param = two_step(x, 450)
    cutoff = 600
    original = x.copy()
    x[cutoff - 1 :] += 120
    changed, _ = two_step(x, 450)
    assert changed[cutoff] == pytest.approx(forecast[cutoff])
    prefix = np.log1p(original[: cutoff - 1])
    model = SARIMAX(
        prefix, order=(1, 0, 1), seasonal_order=(0, 1, 0, 24), simple_differencing=True, trend="c"
    )
    direct = model.filter([param[n] for n in model.param_names]).forecast(steps=2)
    assert forecast[cutoff] == pytest.approx(np.expm1(direct[-1] + prefix[cutoff - 24]), abs=1e-6)
