from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from geomind.forecasting.features import Features
from geomind.io import read_json
from geomind.lake.panel import Panel
from geomind.research.tabular import METHODS, CountNB, design, fit, forest_predict


def test_holdout_features_and_weather(panel: Panel) -> None:
    f = Features(panel)
    a = f.examples(*f.rows("train", 60, 100), 60)
    assert "lag15" not in design(a.x, a.t, "cold-start")
    assert "zone" not in design(a.x, a.t, "transfer")
    assert not any("neighbor" in c for c in design(a.x, a.t, "without-neighbors"))
    weather = pd.DataFrame({"lag_weather_x": np.arange(len(panel.times))})
    x = design(a.x, a.t, "weather", weather)
    assert np.array_equal(x.lag_weather_x, a.t)
    with pytest.raises(ValueError):
        design(a.x, a.t, "weather", weather.rename(columns={"lag_weather_x": "future"}))


@pytest.mark.parametrize("kind", METHODS)
def test_count_regressors_and_archives(panel: Panel, kind: str, tmp_path: Path) -> None:
    if kind in ("xgboost", "catboost"):
        pytest.importorskip(kind)
    f = Features(panel)
    a = f.examples(*f.rows("train", 60, 1200), 60)
    v = f.examples(*f.rows("validation", 60, 200), 60)
    model = fit(kind, a.x, a.y, 42, 1, rounds=6)
    p = model.predict(v.x)
    assert len(p) == len(v.y) and np.isfinite(p).all() and (p >= 0).all() and p.std() > 0
    model.save(tmp_path)
    if kind == "forest":
        restored = forest_predict(tmp_path / "forest.npz", v.x)
    elif kind == "negative-binomial":
        loaded = CountNB(**read_json(tmp_path / "coefficients.json"))
        restored = loaded.predict(v.x)
        low, high = loaded.bounds(restored)
        assert (low >= 0).all() and (high >= low).all() and np.isfinite(high).all()
    elif kind == "lightgbm":
        import lightgbm as lgb

        restored = lgb.Booster(model_file=str(tmp_path / "lightgbm.txt")).predict(
            v.x, num_threads=1
        )
    elif kind == "xgboost":
        from xgboost import XGBRegressor

        estimator = XGBRegressor(n_jobs=1)
        estimator.load_model(tmp_path / "xgboost.ubj")
        restored = estimator.predict(v.x)
    elif kind == "catboost":
        from catboost import CatBoostRegressor

        cb = CatBoostRegressor()
        cb.load_model(str(tmp_path / "catboost.cbm"))
        restored = cb.predict(v.x, thread_count=1, prediction_type="Exponent")
    np.testing.assert_allclose(p, restored, rtol=1e-6)


def test_geography_holdout(panel: Panel) -> None:
    from dataclasses import replace

    from geomind.research.benchmark import Spec, rows

    zones = panel.zones.assign(borough=["Held", "Other", "Held", "Other"])
    f = Features(replace(panel, zones=zones))
    spec = Spec("lightgbm", "transfer", holdout="Held")
    for part in ("train", "validation", "calibration"):
        _, z = rows(f, spec, part)
        assert set(z) == {1, 3}
    assert set(rows(f, spec, "test")[1]) == {0, 2}
    with pytest.raises(ValueError):
        Spec("lightgbm", "standard", holdout="Held")
