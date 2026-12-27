from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from geomind.config import Settings
from geomind.ingestion.registry import receipt
from geomind.ingestion.weather import SOURCE, features, lagged


def test_no_future_or_too_recent_weather() -> None:
    t = pd.date_range("2024-03-09", periods=96, tz="UTC", freq="h")
    data = pd.DataFrame({"x": np.arange(len(t))}, index=t)
    times = pd.date_range("2024-03-10T01:45", periods=5, tz="America/New_York", freq="15min")
    before = lagged(data, times)
    assert before.iloc[:, 0].tolist() == [18, 19, 19, 19, 19]
    data.loc[t[20] :, "x"] = 999
    pd.testing.assert_frame_equal(lagged(data, times), before)
    with pytest.raises(ValueError):
        lagged(data.drop(t[18]), times)
    with pytest.raises(ValueError):
        lagged(data, times, 0)


@pytest.mark.real
@pytest.mark.skipif(
    not receipt(Path("data"), SOURCE).is_file(), reason="Download Open-Meteo history first"
)
def test_actual_weather_contract() -> None:
    times = pd.date_range(
        "2024-01-01", "2024-07-01", inclusive="left", freq="15min", tz="America/New_York"
    )
    x = features(Settings(), times)
    assert x.shape == (17468, 6)
    assert x.lag_weather_rain.max() > 0 and x.lag_weather_snowfall.max() > 0
