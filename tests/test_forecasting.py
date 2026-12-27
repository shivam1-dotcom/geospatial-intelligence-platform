from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from geomind.forecasting.features import Features
from geomind.forecasting.metrics import Intervals, losses
from geomind.forecasting.models import LogLinear, fit_lightgbm
from geomind.lake.panel import Panel


def test_availability_future_and_neighbor_invariance(panel: Panel) -> None:
    first = Features(panel)
    t = np.array([2300, 2300, 2300])
    z = np.array([0, 1, 2])
    other = panel.counts.copy()
    other[2299:] = 900.0
    altered = Features(replace(panel, counts=other))
    for h in [15, 30, 60, 180, 1440]:
        a = first.examples(t, z, h)
        b = altered.examples(t, z, h)
        pd.testing.assert_frame_equal(a.x, b.x)
        assert np.array_equal(a.x.lag15, panel.counts[2298, :3])
        assert all(np.allclose(v, b.baselines[k]) for k, v in a.baselines.items())
        assert not np.allclose(a.y, b.y)
        assert np.array_equal(a.y, panel.counts[2300 : 2300 + h // 15, :3].sum(axis=0))


def test_splits_and_mask(panel: Panel) -> None:
    bad = panel.counts.copy()
    bad[2200, :] = np.nan
    f = Features(replace(panel, counts=bad))
    for horizon in [15, 30, 60]:
        spans = [
            f.bounds(split, horizon) for split in ["train", "validation", "calibration", "test"]
        ]
        for i in range(3):
            assert spans[i][1] - 1 + horizon // 15 + f.lag <= spans[i + 1][0]
        t, z = f.rows("test", horizon)
        assert np.isfinite(f.examples(t, z, horizon).y).all()
        assert t[-1] + horizon // 15 == len(bad)
        assert not set(range(2201 - horizon // 15, 2201)) & set(t)
    with pytest.raises(ValueError):
        f.bounds("train", 35)


def test_zero_counts_and_intervals() -> None:
    scores = losses(np.zeros(10), np.zeros(10))
    assert scores["wape"] is None and scores["mase"] is None and scores["mae"] == 0
    cal = Intervals.fit(np.arange(100.0), np.ones(100))
    lo, hi = cal.apply(np.arange(100.0))
    assert (lo >= 0).all() and (lo <= np.arange(100.0)).all() and (hi >= np.arange(100.0)).all()
    assert losses(np.arange(100.0), np.arange(100.0), 1, cal)["coverage"] == 1
    with pytest.raises(ValueError):
        losses(np.ones(2), np.array([0, -1]))


def test_models_roundtrip(panel: Panel, tmp_path: Path) -> None:
    import lightgbm as lgb

    f = Features(panel)
    t, z = f.rows("train", 60, max_rows=2000)
    train = f.examples(t, z, 60)
    test = f.examples(*f.rows("test", 60), 60)
    glm = LogLinear.fit(train.x, train.y)
    glm.save(tmp_path / "model.json")
    assert np.allclose(glm.predict(test.x), LogLinear.load(tmp_path / "model.json").predict(test.x))
    predictions = []
    for _ in range(2):
        model = fit_lightgbm(train.x, train.y, 42, 1, rounds=6)
        predictions.append(model.predict(test.x))
        assert np.min(predictions[-1]) >= 0 and len(predictions[-1]) == len(test.y)
        model.booster_.save_model(str(tmp_path / "trees.txt"))
        assert np.allclose(
            lgb.Booster(model_file=str(tmp_path / "trees.txt")).predict(test.x), predictions[-1]
        )
    assert np.allclose(*predictions)
