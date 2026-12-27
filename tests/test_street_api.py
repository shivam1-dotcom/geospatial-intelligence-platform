from fastapi.testclient import TestClient
from pydantic import SecretStr
from typer.testing import CliRunner

from backend.api import create_app
from backend.core import Access
from geomind.cli import app
from geomind.io import read_json, write_json


def test_route_integration(streets, tmp_path, monkeypatch):
    monkeypatch.setenv("GEOMIND_STREETS", str(tmp_path))
    client = TestClient(create_app())
    base = "/api/v1/routes/"
    meta = client.get(base + "context").json()
    assert meta["available"] and meta["id"] == streets.meta["id"]
    a, b = streets.xy(0), streets.xy(2)
    anchors = client.get(base + "labels", params={"lon": a[0], "lat": a[1], "zoom": 14}).json()
    assert anchors and len(anchors) == len({row["text"] for row in anchors})
    assert (
        client.get(base + "labels", params={"lon": a[0], "lat": a[1], "zoom": 4}).status_code == 422
    )
    query = {"start": a, "end": b, "algorithm": "bidirectional", "count": 2}
    route = client.post(base + "directions", json=query)
    assert route.is_success and len(route.json()["routes"]) == 2
    assert route.json()["routes"][0]["metres"] > 0
    assert client.post(base + "directions", json=query | {"end": [0, 0]}).status_code == 422
    assert (
        client.post(base + "directions", json=query | {"scenario": {"closed": [1234]}}).status_code
        == 422
    )
    assert client.post(base + "isochrone", json={"start": a, "minutes": 1}).json()["cells"] > 0
    tour = client.post(
        base + "tour",
        json={
            "stops": [{"id": "pickup", "point": b}],
            "vehicles": [{"id": "car", "start": a}],
            "budget_ms": 40,
        },
    )
    assert tour.json()["feasible"]
    assert client.post(base + "nearest", json={"start": a}).status_code == 503
    write_json(tmp_path / "in.json", query)
    result = CliRunner().invoke(
        app,
        [
            "route",
            "directions",
            str(tmp_path / "in.json"),
            "--streets",
            str(tmp_path),
            "--output",
            str(tmp_path / "out.json"),
        ],
    )
    assert result.exit_code == 0
    assert read_json(tmp_path / "out.json")["request_id"] == route.json()["request_id"]


def test_routing_without_database_and_permissions(tmp_path, monkeypatch):
    monkeypatch.setenv("GEOMIND_STREETS", str(tmp_path))
    viewer = "a" * 30
    operator = "b" * 30
    with TestClient(
        create_app(access=Access(viewer_key=SecretStr(viewer), operator_key=SecretStr(operator)))
    ) as c:
        c.headers["Authorization"] = "Bearer " + viewer
        assert c.get("/api/v1/routes/context").json() == {"available": False}
        assert c.post("/api/v1/routes/nearest", json={"start": [-73.99, 40.75]}).status_code == 403
        c.headers["Authorization"] = "Bearer " + operator
        assert c.post("/api/v1/routes/nearest", json={"start": [-73.99, 40.75]}).status_code == 503
