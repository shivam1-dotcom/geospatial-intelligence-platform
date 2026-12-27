import csv
import io

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api import create_app
from backend.core import Access
from backend.snapshot import sums


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app(access=Access(requests_minute=10000)))


def test_snapshot_contract(client: TestClient) -> None:
    meta = client.get("/api/v1/context").json()
    assert meta["total"] == np.nansum(client.app.state.data.pickups, dtype=np.float64)
    assert client.get("/api/v1/health").json()["zones"] == len(meta["zone_ids"])
    assert client.get("/api/v1/cities").json()[0]["id"] == "nyc"
    assert client.get("/api/v1/datasets").json()["dataset"] == meta["dataset"]
    assert client.get("/metrics").text.find("geomind_request_duration") >= 0
    assert client.get("/api/v1/map/layers").json()[0] == "actual"
    geo = client.get("/api/v1/geometries")
    assert len(geo.json()["features"]) == len(meta["zone_ids"])
    assert geo.headers["X-Request-ID"]
    assert client.get("/api/v1/geometries?layer=base").json()["features"]


def test_filter_and_geography(client: TestClient) -> None:
    assert client.get("/api/v1/zones?q=Times%20Sq&limit=1").json()["items"][0]["zone_id"] == 230
    assert client.get("/api/v1/zones?bbox=-74,40.7,-73.9,40.8").json()["total"] > 0
    assert client.get("/api/v1/zones?bbox=200,1,20,30").status_code == 422
    assert 230 in client.get("/api/v1/spatial/nearest?lon=-73.985&lat=40.758").json()["contains"]
    poly = [[-73.99, 40.75], [-73.98, 40.75], [-73.98, 40.76], [-73.99, 40.76]]
    assert 230 in client.post("/api/v1/spatial/query", json={"ring": poly}).json()["ids"]
    assert client.post("/api/v1/spatial/query", json={"ring": [[0, 0]] * 3}).status_code == 422
    assert client.get("/api/v1/mobility/flows?origin=999").status_code == 422
    assert client.get("/api/v1/mobility/flows?origin=230").json()[0]["origin"] == 230
    assert "method" in client.get("/api/v1/mobility/hotspots").json()


def test_time_and_export(client: TestClient) -> None:
    idx = client.get("/api/v1/context").json()["default_index"]
    result = client.get(f"/api/v1/mobility/statistics?index={idx}&horizon=30").json()
    assert sum(result["actual"]) > 0
    trend = client.get(f"/api/v1/mobility/trend?index={idx}&horizon=30").json()
    assert trend["actual"][idx - trend["start"]] == sum(result["actual"])
    assert client.get("/api/v1/mobility/statistics?index=0&horizon=31").status_code == 422
    assert client.get("/api/v1/mobility/trend?index=99&ids=0").status_code == 422
    res = client.get(f"/api/v1/reports/zones.csv?index={idx}&horizon=30&ids=230")
    records = list(csv.DictReader(io.StringIO(res.text)))
    assert len(records) == 1 and records[0]["zone_id"] == "230"
    assert np.allclose(sums(np.array([1, 2, 3, np.nan]), 2), [3, 5, np.nan, np.nan], equal_nan=True)


def test_roles_and_rate_limits() -> None:
    viewer = "a" * 30
    operator = "b" * 30
    with TestClient(
        create_app(
            access=Access(
                viewer_key=SecretStr(viewer), operator_key=SecretStr(operator), requests_minute=2
            )
        )
    ) as c:
        assert c.get("/api/v1/zones").status_code == 401
        c.headers["Authorization"] = "Bearer " + viewer
        assert c.get("/metrics").status_code == 403
        assert c.get("/api/v1/zones").is_success
        c.headers["Authorization"] = "Bearer " + operator
        assert c.get("/metrics").is_success
        assert c.get("/api/v1/zones").status_code == 429
        assert c.get("/api/v1/health").status_code == 200
