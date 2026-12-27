from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from backend.api import create_app
from geomind.cli import app
from geomind.io import read_json


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())


def test_census_land_and_zone_visibility(client):
    meta = client.get("/api/v1/census/context").json()
    for encoding in ("gzip", "identity"):
        response = client.get("/api/v1/census/tracts", headers={"Accept-Encoding": encoding})
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/geo+json")
        features = response.json()["features"]
        assert len(features) == meta["mapped_tracts"] == 2324
        assert sum(r["properties"]["population"] for r in features) == meta["totals"]["population"]
    rows = client.get("/api/v1/census/zones").json()["zones"]
    assert len(rows) == 263 and rows[0]["population"] is None
    assert abs(sum(r["population"] or 0 for r in rows) - meta["zones"]["covered_population"]) < 0.01


def test_screen_layer_and_assignment(client, tmp_path):
    base = "/api/v1/sites/"
    data = client.get(base + "context").json()
    assert len(data["profiles"]) == 8 and data["candidates"] == 40
    query = read_json(Path("examples/restaurant.json"))
    info = client.post(base + "screen", json=query).json()
    best = info["sites"][0]
    save = tmp_path / "rank.json"
    result = CliRunner().invoke(
        app, ["sites", "screen", "examples/restaurant.json", "--output", str(save)]
    )
    assert result.exit_code == 0 and read_json(save)["id"] == info["id"]
    body = {"ids": [best["id"]], "business": query["business"]}
    layer = client.post(base + "layer", json=body).json()
    assert layer["access"]["within"] == pytest.approx(best["values"]["catchment"])
    assert layer["newly_covered"] == pytest.approx(best["values"]["gap"])
    assert len(layer["support"]) == 2324
    assert sum(d["role"] == "peer" for d in layer["nearby"]) == best["values"]["rivals"]
    assert client.post(base + "layer", json=body | {"ids": [0]}).status_code == 422
    assert client.post(base + "screen", json={"weights": {"foo": 2}}).status_code == 422
    opts = {"business": "charging", "areas": ["Manhattan"], "p": 2}
    network = client.post(base + "allocate", json=opts).json()
    assert network["feasible"] and network["admissible_sets"] == 28
    assert network["best"]["within"] >= network["individual_ranking"]["within"]
    assert client.post(base + "allocate", json=opts | {"p": 6}).status_code == 422


def test_optional_archives_can_be_removed(monkeypatch, tmp_path):
    for name in ("GEOMIND_SITES", "GEOMIND_CENSUS"):
        monkeypatch.setenv(name, str(tmp_path))
    c = TestClient(create_app())
    for path in ("/api/v1/sites/context", "/api/v1/census/context"):
        assert c.get(path).json() == {"available": False}
    assert c.get("/api/v1/census/zones").status_code == 503
    assert c.post("/api/v1/sites/screen", json={}).status_code == 503
