"""Reconcile historical review results with raw counts, calibration and site files."""

from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.anomalies import routes
from backend.api import create_app
from backend.core import Access
from geomind.io import read_json

URL = "/api/v1/anomalies"
ROOT = Path("data/sample")


@pytest.fixture(scope="module")
def client():
    key = "anomaly-viewer-fixture"
    return TestClient(
        create_app(access=Access(viewer_key=key)), headers={"Authorization": "Bearer " + key}
    )


def test_totals_match_every_published_method(client):
    meta = client.get(URL + "/context").json()
    assert meta["available"]
    layers = {v["id"]: v for v in meta["layers"]}
    assert set(layers) == {"june", "july", "pm25", "precip_mm", "travel"}
    for key, layer in layers.items():
        if key == "june":
            expected = read_json(ROOT / "anomalies/demand/manifest.json")["reviews"]
        elif key == "july":
            expected = read_json(ROOT / "anomalies/later/manifest.json")["workload"]
        else:
            expected = {
                layer["methods"][0]["id"]: read_json(ROOT / "anomalies/sensors/manifest.json")[
                    "layers"
                ][key]
            }
        for rule in layer["methods"]:
            match = expected[rule["id"]]
            assert (rule["up"], rule["down"]) == (match["up"], match["down"])
            p = {"layer": key, "method": rule["id"], "limit": 2}
            v = client.get(URL, params=p).json()
            assert v["total"] == rule["up"] + rule["down"] == v["counts"]["reviews"]
            assert v["counts"]["quality"] == layer["gaps"]
            assert v["counts"]["cells"] == len(layer["sites"]) * layer["steps"]
            assert v["release"] == layer["release"]
            assert sum(v["by_day"]) == sum(s["count"] for s in v["by_site"]) == v["total"]
            assert any(
                s["site"] == v["items"][0]["site"] and s["index"] == v["items"][0]["index"]
                for s in v["by_site"]
            )
            for row in v["items"]:
                assert row["tail"] <= rule["cutoff"] + 1e-8
                assert row["direction"] == np.sign(row["delta"])


def test_sequential_pages_and_same_time_peers(client):
    p = {"layer": "june", "kind": "down", "order": "first", "start": "2024-06-30"}
    r = client.get(URL, params=p).json()
    assert r["total"] >= 23
    assert r["items"][4:9] == client.get(URL, params={**p, "limit": 5, "offset": 4}).json()["items"]
    first = r["items"][0]
    times = [v["time"] for v in r["items"]]
    assert times == sorted(times) and all(t.startswith("2024-06-30") for t in times)
    rev = client.get(URL, params={**p, "order": "change"}).json()["items"]
    assert abs(rev[0]["delta"]) == max(abs(t["delta"]) for t in rev)
    d = client.get(
        URL + "/detail", params={"layer": "june", "site": first["site"], "index": first["index"]}
    ).json()
    assert first == d["selected"] and len(d["history"]) == 96
    assert d["history"][first["index"] % 96] == first
    assert len(d["peers"]) == 263 and len(d["comparisons"]) == 10
    assert len(d["evidence"]["neighbors"]) == 5 and d["evidence"]["z"] <= -1.5
    snapshot = client.app.state.data
    i = read_json(ROOT / "anomalies/demand/manifest.json")["first"] + first["index"]
    assert snapshot.stamp(i) == first["time"]
    np.testing.assert_equal([v["observed"] for v in d["peers"]], snapshot.pickups[i])
    assert first["support"] == 1440


def test_july_consistency_and_station_recordings(client):
    for layer in ("july", "pm25", "precip_mm", "travel"):
        item = client.get(URL, params={"layer": layer, "order": "latest"}).json()["items"][0]
        detail = {"layer": layer, "site": item["site"], "index": item["index"]}
        r = client.get(URL + "/detail", params=detail).json()
        assert r["selected"] == item
        if layer == "july":
            assert len(r["comparisons"]) == 4
            assert r["method"] == "conditional"
            assert r["comparisons"][0]["support"] >= 100
            assert r["comparisons"][2]["support"] == 1440
            assert r["history"][0]["time"].endswith("00:00:00-04:00")
        else:
            assert "forecast" in r["evidence"]
            sub = client.get(URL, params={"layer": layer, "site": item["site"]}).json()
            assert item in sub["items"] or sub["total"] > len(sub["items"])
            if layer != "travel":
                assert len(r["history"]) == 31
                assert r["evidence"].get("hours") or "trace" in r["evidence"]


def test_gap_review_and_empty_queue(client):
    for key in ("pm25", "travel"):
        missing = client.get(URL, params={"layer": key, "kind": "quality"}).json()
        assert missing["total"] == missing["counts"]["quality"] > 0
        for item in missing["items"]:
            assert item["observed"] is item["delta"] is item["tail"] is item["severity"] is None
            assert item["quality"] == "missing" and not item["direction"]
    none = client.get(URL, params={"layer": "travel", "kind": "down"}).json()
    assert not none["items"] and none["counts"]["up"] > 0
    assert client.get(URL, params={"layer": "july", "offset": 100000}).json()["items"] == []


@pytest.mark.parametrize(
    "suffix,extra",
    [
        ("", {"limit": 201}),
        ("", {"layer": "unavailable"}),
        ("", {"start": "2024-07-01"}),
        ("", {"start": "2024-06-04", "end": "2024-06-03"}),
        ("", {"order": "unknown"}),
        ("", {"method": "conditional"}),
        ("", {"site": "0"}),
        ("/detail", {"index": 2880, "site": "1"}),
        ("/detail", {"index": 0, "site": "-1"}),
    ],
)
def test_validation(client, suffix, extra):
    assert client.get(URL + suffix, params={"layer": "june", **extra}).status_code == 422


def test_missing_and_incompatible_sources_fail_without_exposing_paths(client, tmp_path):
    from fastapi import FastAPI

    api = FastAPI()
    api.include_router(routes(tmp_path, client.app.state.data, tmp_path, tmp_path))
    c = TestClient(api)
    assert not c.get("/anomalies/context").json()["available"]
    assert c.get("/anomalies?layer=june").status_code == 404
    fresh = FastAPI()
    fresh.include_router(routes(tmp_path, client.app.state.data, tmp_path, tmp_path))
    (tmp_path / "demand").mkdir()
    (tmp_path / "demand/manifest.json").write_text("{}")
    r = TestClient(fresh).get("/anomalies/context")
    assert r.status_code == 503 and str(tmp_path) not in r.text


def test_recent_uses_only_reported_quarters_and_replays_exactly(client):
    snap = client.app.state.data
    start = snap.meta["test_start"]
    lag = snap.meta["period"]["availability_lag_bins"]
    with np.load(ROOT / "anomalies/demand/signals.npz", allow_pickle=False) as a:
        signs = a["direction"]
    for issue in (
        0,
        start + lag,
        start + lag + 1,
        start + 1325 + lag,
        snap.meta["default_index"],
        len(snap.pickups) - 1,
    ):
        r = client.get(URL + "/recent", params={"issue": issue}).json()
        stop = issue - lag - start
        if stop <= 0:
            assert not r["available"]
            continue
        i = max(0, stop - 4)
        assert r["through"] == snap.stamp(issue - lag)
        assert r["intervals"] == stop - i and r["from"] == snap.stamp(start + i)
        assert len(r["items"]) == np.count_nonzero(signs[i:stop])
        for entry in r["items"]:
            assert i <= entry["index"] < stop
            assert entry["time"] == snap.stamp(start + entry["index"])
            assert entry["direction"] == signs[entry["index"], snap.lookup[int(entry["site"])]]
    assert client.get(URL + "/recent", params={"issue": len(snap.pickups)}).status_code == 422


def test_common_tail_round_trips_without_a_negative_zero():
    from math import copysign

    from geomind.anomalies.investigate import number, rarity

    for value in (number(-0.00001), rarity(1)):
        assert value == 0 and copysign(1, value) == 1
