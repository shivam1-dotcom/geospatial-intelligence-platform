from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.core import Access
from backend.snapshot import Snapshot
from geomind.io import read_json

BUNDLE = Path("data/sample/nyc")


def test_forecast_replay_matches_experiment() -> None:
    s = Snapshot(BUNDLE)
    for h in (15, 30, 60):
        info = s.forecasts.info
        assert info
        record = info["horizons"][str(h)]
        assert record["champion"] == min(
            record["validation"], key=lambda k: record["validation"][k]["mae"]
        )
        start = s.forecasts.start
        n = h // 15
        truth = np.lib.stride_tricks.sliding_window_view(s.pickups[start:], n, axis=0).sum(axis=-1)
        for model, row in record["test"].items():
            p = s.forecasts.matrix(h, model)[: len(truth)]
            assert np.isfinite(p).sum() == row["n"]
            assert np.abs(p.astype(float) - truth).mean() == pytest.approx(row["mae"], abs=1e-6)
            point, lo, hi = s.forecasts.at(start, h, model)
            assert (lo >= 0).all() and (lo <= point).all() and (point <= hi).all()


def test_empty_forecast_dates_and_model_selection() -> None:
    with TestClient(create_app(BUNDLE, Access())) as client:
        data = client.get("/api/v1/models").json()
        assert data["id"] == read_json(Path("reports/forecast-run.json"))["id"]
        start = client.app.state.data.forecasts.start
        assert client.get(f"/api/v1/forecast/demand?index={start - 1}").status_code == 404
        assert client.get(f"/api/v1/forecast/demand?index={start}&model=unknown").status_code == 422
        actual = client.get(f"/api/v1/forecast/uncertainty?index={start}&model=week").json()
        assert actual["model"] == "week" and len(actual["forecast"]) == len(actual["actual"])
        assert client.get(f"/api/v1/mobility/trend?index={start - 1}").json()["forecast"] is None
        assert len(client.get(f"/api/v1/mobility/trend?index={start}").json()["forecast"]) == 96


@pytest.mark.real
@pytest.mark.skipif(
    not Path("data/models/full/latest.json").exists(), reason="Requires a local trained study"
)
def test_online_prediction_matches_snapshot() -> None:
    from geomind.config import Settings
    from geomind.export_run import predict_issue

    s = Snapshot(BUNDLE)
    if read_json(Path("data/models/full/latest.json"))["run_id"] != s.forecasts.info["id"]:
        pytest.skip("Latest study is a different version")
    i = s.meta["default_index"]
    online = predict_issue(Settings(profile="full"), i)
    assert np.allclose(
        list(online["counts"].values()), s.forecasts.at(i, 60, "lightgbm")[0], rtol=1e-6
    )
