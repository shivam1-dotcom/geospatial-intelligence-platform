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
        original = [key for key in record["validation"] if key not in s.forecasts.challengers]
        assert len(original) == 6
        assert record["champion"] == min(original, key=lambda k: record["validation"][k]["mae"])
        start = s.forecasts.start
        n = h // 15
        truth = np.lib.stride_tricks.sliding_window_view(s.pickups[start:], n, axis=0).sum(axis=-1)
        for model, row in record["test"].items():
            p = s.forecasts.matrix(h, model)[: len(truth)]
            assert np.isfinite(p).sum() == row["n"]
            assert np.nanmean(np.abs(p.astype(float) - truth)) == pytest.approx(
                row["mae"], abs=1e-6
            )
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


def test_graph_has_a_distinct_origin_and_no_partial_tail() -> None:
    with TestClient(create_app(BUNDLE, Access())) as client:
        data = client.app.state.data
        c = data.forecasts.challengers["stgcn"]
        i = data.meta["default_index"]
        req = {"index": i, "model": "stgcn", "horizon": 60}
        r = client.get("/api/v1/forecast/demand", params=req)
        assert r.status_code == 200 and r.json()["model"] == "stgcn"
        assert (
            client.get(
                "/api/v1/forecast/demand",
                params={"index": c["stop"], "model": "stgcn", "horizon": 15},
            ).status_code
            == 404
        )
        assert (
            client.get(
                "/api/v1/forecast/demand",
                params={"index": c["stop"], "model": "lightgbm", "horizon": 15},
            ).status_code
            == 200
        )
        brief = client.post("/api/v1/reports/generate", json=req | {"scenario": req}).json()
        assert brief["model_run"] == brief["citywide_fleet"]["run"] == c["id"]
        assert brief["model_revision"] == c["revision"]
        assert brief["holdout_metrics"] == c["horizons"]["60"]["test"]


def test_verified_boosted_forecasts_extend_each_eligible_tail() -> None:
    with TestClient(create_app(BUNDLE, Access())) as client:
        data = client.app.state.data
        boost = data.forecasts.challengers["xgboost"]
        assert {boost["revision"]} == {
            read_json(Path(f"models/nyc/xgboost/{h}/run.json"))["config"]["source"]
            for h in (15, 30, 60)
        }
        for h in (15, 30, 60):
            k = str(h)
            audit = boost["contributions"][k]
            assert audit["native_rows"] == boost["horizons"][k]["test"]["n"]
            assert audit["max_native_delta"] < 1e-4 and audit["max_additive_delta"] < 2e-4
            paired = boost["comparisons"][k]
            assert paired["n"] == boost["comparisons"]["60"]["n"]
            assert paired["mae"]["stgcn_graph"] - paired["mae"]["xgboost"] == pytest.approx(
                paired["paired"]["stgcn_graph minus xgboost"]["delta_mae"]
            )
            final = boost["stop"] - h // 15
            assert data.forecasts.resolve(final + 1, h, "xgboost") is None
            request = {"index": final, "horizon": h, "model": "xgboost"}
            result = client.post("/api/v1/reports/generate", json=request)
            assert result.status_code == 200
            record = result.json()
            assert record["model_run"] == boost["id"]
            assert record["model_revision"] == boost["revisions"][k]
            assert record["summary"]["prediction"] > 0
