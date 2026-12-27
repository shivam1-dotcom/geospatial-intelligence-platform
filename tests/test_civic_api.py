from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api import create_app
from backend.civic import routes
from backend.core import Access
from geomind.geospatial.civic import FULL_STREET, TITLES

BASE = "/api/v1/map/civic"
TOKEN = "offline-city-data-viewer"


@pytest.fixture(scope="module")
def client():
    with TestClient(
        create_app(access=Access(viewer_key=SecretStr(TOKEN))),
        headers={"Authorization": "Bearer " + TOKEN},
    ) as http:
        yield http


def fetch(client, layer, **params):
    response = client.get(BASE, params={"layer": layer, **params})
    assert response.is_success, response.text
    data = response.json()
    totals = data["totals"]
    assert data["label"] == TITLES[layer]
    assert data["source"].startswith("https://data.cityofnewyork.us/d/")
    assert totals == data["breakdown"][data["measure"]]
    assert totals["reported"] == totals["mapped"] + totals["unplaced"]
    assert totals["mapped"] == sum(v["value"] for v in data["values"])
    assert totals["selected"] == sum(v["value"] for v in data["values"] if v["selected"])
    return data


def test_original_reports_and_points(client):
    assert client.get(BASE, headers={"Authorization": "Bearer invalid"}).status_code == 401
    receipt = client.get(BASE + "/manifest").json()
    r = fetch(client, "crashes")
    assert receipt["release"] == r["release"] and r["time_basis"] == "crash_date"
    assert r["support"] == "zone" and len(r["values"]) == 263
    assert [v["zone_id"] for v in r["values"]] == list(range(1, 264))
    assert r["totals"] == dict(reported=45568, unplaced=2880, mapped=42688, selected=42688)
    assert r["breakdown"]["injured"]["unplaced"] == 1896
    assert r["breakdown"]["killed"]["mapped"] == 124
    assert sum(m["selected"] for m in r["monthly"]) == 42688
    m = fetch(client, "crashes", month="2024-01", ids=[230, 161])
    assert m["totals"]["reported"] == 7542
    assert m["totals"]["selected"] == m["monthly"][0]["selected"]
    assert fetch(client, "crashes", measure="cyclists")["totals"]["reported"] == 2247


def test_no_false_resolution_or_duplicate_permits(client):
    selection = [132, 138]
    r = fetch(client, "permits", ids=selection)
    assert r["support"] == "borough" and r["time_basis"] == "permit_start"
    assert len(r["values"]) == 5
    assert all(v["zone_id"] is None for v in r["values"])
    assert [v["label"] for v in r["values"] if v["selected"]] == ["Queens"]
    assert r["totals"]["reported"] == 18019
    assert r["totals"]["selected"] == 3908
    assert sum(m["selected"] for m in r["monthly"]) > 3908
    closure = fetch(client, "permits", measure="starts", group=FULL_STREET)
    assert closure["breakdown"]["permits"]["selected"] == 1275
    assert closure["totals"]["selected"] == 1377
    assert sum(x["selected"] for x in closure["monthly"]) == 1377
    outside = fetch(client, "blockfaces", ids=[1])
    assert outside["unsupported"] == [1]
    assert outside["totals"]["selected"] == 0
    assert outside["totals"]["reported"] == 11185


def test_inventory_filters(client):
    active = fetch(client, "meters", group="Active")
    assert active["time_basis"] == "inventory" and active["monthly"] == []
    assert active["totals"]["reported"] == 12798
    assert fetch(client, "meters", group="Unknown")["totals"]["mapped"] == 37
    assert fetch(client, "blockfaces", group="Commercial Only")["totals"]["mapped"] == 605
    assert fetch(client, "facilities")["totals"]["mapped"] == 33618
    assert fetch(client, "facilities", group="SCHOOLS (K-12)")["totals"]["reported"] == 3108


@pytest.mark.parametrize(
    "params",
    [
        {"layer": "blockfaces", "month": "2024-05"},
        {"layer": "meters", "measure": "injured"},
        {"layer": "crashes", "group": "Active"},
        {"month": "2024-09"},
        {"ids": [161, 161]},
        {"ids": [1000]},
        {"layer": "live"},
        {"lat": 41},
    ],
)
def test_invalid_civic_filters(client, params):
    assert client.get(BASE, params=params).status_code == 422


def test_missing_release_cannot_fall_back_to_bundled_city(tmp_path):
    app = FastAPI()
    app.include_router(routes(SimpleNamespace(path=tmp_path, meta={})))
    with TestClient(app) as http:
        assert http.get("/map/civic").status_code == 503
