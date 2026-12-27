import math
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from geomind.interpretation import Breakdown, load_native
from geomind.io import read_json, write_json


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())


@pytest.mark.parametrize("model", ["lightgbm", "poisson", "xgboost"])
def test_terms_reconstruct_the_selected_forecast(client, model):
    if model == "xgboost":
        pytest.importorskip("xgboost")
    d = client.app.state.data
    t = d.meta["default_index"]
    for h, zone in zip((15, 30, 60), (132, 161, 230), strict=True):
        r = client.get(
            "/api/v1/forecast/explain",
            params={"index": t, "zone_id": zone, "model": model, "horizon": h},
        )
        assert r.status_code == 200
        info = r.json()
        assert info["through"] == d.stamp(t - 1) and info["issue"] == d.stamp(t)
        assert info["model"] == model and info["zone_id"] == zone
        weights = [v["log_contribution"] for v in info["terms"]]
        assert sorted(map(abs, weights), reverse=True) == list(map(abs, weights))
        assert info["estimate"] == d.forecasts.at(t, h, model)[0][zone - 1]
        assert math.exp(info["base_log_mean"] + sum(weights)) == pytest.approx(
            info["estimate"], rel=2e-5
        )
        assert info["verification"]["max_sum_error"] < 1e-5
        lag = next(v for v in info["terms"] if v["feature"] == "lag15")
        assert lag["value"] == d.pickups[t - 2, zone - 1]
        assert len(info["artifact_sha256"]) == 64


@pytest.mark.parametrize(
    "params",
    [
        {"index": 0},
        {"model": "week"},
        {"model": "stgcn"},
        {"zone_id": 999},
        {"horizon": 180},
        {"model": "../weights"},
    ],
)
def test_reject_unsupported_decompositions(client, params):
    query = {"index": client.app.state.data.meta["default_index"], "zone_id": 1} | params
    assert client.get("/api/v1/forecast/explain", params=query).status_code == 422


def test_artifact_or_explanation_disagreement_blocks_result(client, tmp_path):
    record = read_json(Path("reports/forecast-run.json"))
    record["artifacts"]["15/poisson.json"] = "0" * 64
    write_json(tmp_path / "receipt.json", record)
    with pytest.raises(ValueError, match="integrity"):
        load_native(
            Path("models/nyc"),
            tmp_path / "receipt.json",
            client.app.state.data.forecasts.info,
            "poisson",
            15,
        )
    z = np.zeros(1)
    bad = Breakdown(["one"], z.reshape(1, 1), z, z, np.ones(1), "fixture")
    with pytest.raises(ValueError, match="differs"):
        bad.check(np.array([2]))
    with pytest.raises(ValueError, match="Invalid"):
        bad.check(np.array([np.nan]))


def test_published_decompositions_reconcile_with_every_horizon():
    from geomind.io import checksum

    record = read_json(Path("reports/forecast-explanations.json"))
    assert all(checksum(Path(k)) == v for k, v in record["sources"].items())
    same = 0
    for h, v in record["horizons"].items():
        assert v["n_per_model"] == (2881 - int(h) // 15) * 263
        for row in v["models"].values():
            assert row["float32_equal"] == v["n_per_model"]
            assert row["local"]["max_sum_error"] < 1e-5
            same += row["float32_equal"]
    assert same == 6813804
