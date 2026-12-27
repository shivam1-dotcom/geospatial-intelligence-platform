import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.traffic import routes
from geomind.io import read_json, write_json
from geomind.traffic.behavior import recorders, response, summary
from geomind.traffic.features import Panel
from geomind.traffic.replay import Replay

ROOT = Path("data/sample/traffic")


def test_clusters_are_train_only_and_shock_is_stable():
    rng = np.random.default_rng(42)
    speeds = rng.uniform(10, 70, (14 * 96, 8)).astype("f")
    w = np.roll(np.eye(8, dtype="f"), 1, axis=0)
    panel = Panel(7000 / speeds, speeds, np.ones_like(speeds, dtype="uint16"), w)
    meta, arrays = summary(panel, 8 * 96, 10 * 96)
    panel.speed[10 * 96 :] = 12
    panel.seconds[10 * 96 :] = 590
    after, more = summary(panel, 8 * 96, 10 * 96)
    for key in ("groups", "reference_mph", "clusters", "silhouette"):
        assert meta[key] == after[key]
    assert meta["propagation"]["neighbors"] == after["propagation"]["neighbors"]
    np.testing.assert_equal(arrays["expected_seconds"], more["expected_seconds"])
    assert after["slow_share"] == [1.0] * 8
    assert meta["periods"] != after["periods"]
    params = {"self": 0.7, "neighbors": 0.1}
    effects = response(w, params, 0, 1)
    assert effects.shape == (5, 8) and effects[0, 0] == pytest.approx(1)
    assert effects[1, 1] > 0 and effects[1, 2] == 0 and effects[2, 2] > 0
    assert (np.diff(effects.max(axis=1)) < 0).all()
    assert not response(w, params, 3, 0).any()
    with pytest.raises(ValueError):
        response(w, params, 3, -1)


def test_recorder_hours_exclude_unsampled():
    info = {
        "segmentid": "1",
        "requestid": "2",
        "lon": -74.0,
        "lat": 40.73,
        "boro": "X",
        "street": "T",
        "fromst": "A",
        "tost": "B",
        "direction": "EB",
        "vehicles": 0,
        "stamp": pd.Timestamp("2024-01-01 10:00:00", tz="America/New_York"),
    }
    sites = recorders(
        pd.DataFrame(
            [
                info,
                info | {"vehicles": 12, "stamp": info["stamp"] + pd.Timedelta("15min")},
                info | {"direction": "WB"},
            ]
        )
    )
    assert len(sites) == 2 and sites[0]["hourly"][10] == 6
    assert sites[0]["hourly"][9] is None and sites[1]["hourly"][10] == 0
    assert sites[0]["support"][10] == 2 and sum(sites[0]["support"]) == 2


def test_archive_integrity(tmp_path):
    shutil.copy(ROOT / "manifest.json", tmp_path)
    meta = read_json(tmp_path / "manifest.json")
    meta["steps"] += 4
    write_json(tmp_path / "manifest.json", meta)
    with pytest.raises(ValueError, match="manifest"):
        Replay(tmp_path)


def test_missing_archive_still_serves_context(tmp_path):
    app = FastAPI()
    app.include_router(routes(tmp_path))
    client = TestClient(app)
    assert not client.get("/traffic/context").json()["available"]
    assert client.get("/traffic/snapshot?t=10").status_code == 503


def test_replay_metrics_from_arrays():
    s = Replay(ROOT)
    observed = np.isfinite(s.arrays["speed"])
    assert s.meta["observed"] == observed.sum()
    for model, scores in s.meta["models"].items():
        values = s.arrays["pred_" + model]
        matched = observed & np.isfinite(values)
        assert matched.sum() == scores["n"] and np.isfinite(values).sum() == s.meta["issued"]
        assert np.nanmean(np.abs(values - s.arrays["seconds"]), dtype="float64") == pytest.approx(
            scores["mae_seconds"], abs=1.0e-4
        )
        assert (np.isfinite(values) & ~observed).any()
    for t, model, key in ((-1, None, None), (0, "nonsense", None), (0, None, 0)):
        with pytest.raises(ValueError):
            s.snapshot(t, model, key)


def test_replay_http_and_impact():
    app = FastAPI()
    app.include_router(routes(ROOT))
    client = TestClient(app)
    data = client.get("/traffic/context").json()
    assert len(data["sensors"]) == data["links"] == 76 and len(data["models"]) == 8
    first = client.get("/traffic/snapshot?t=120").json()
    i = next(k for k, p in enumerate(first["seconds"]) if p and first["prediction"][k])
    selected = first["link_ids"][i]
    replay = client.get(f"/traffic/snapshot?t=120&link={selected}&model=lstm").json()
    assert replay["history"]["prediction"][-1] == replay["prediction"][i]
    assert len(replay["history"]["prediction"]) == 96
    assert replay["lower"][i] <= replay["prediction"][i] <= replay["upper"][i]
    sim = client.get(f"/traffic/shock?t=120&link={selected}&delay=0.5").json()
    assert sim["kind"] == "simulation" and sim["change_fraction"][0][i] == 0.5
    assert sim["shocked_seconds"] == pytest.approx(1.5 * replay["seconds"][i])
    assert client.get(f"/traffic/shock?t=120&link={selected}&delay=5").status_code == 422
    data = client.get("/traffic/recorders").json()
    assert sum(s["n"] for s in data["sites"]) == data["summary"]["retained"]
