import gzip
import json
from copy import copy
from pathlib import Path

import h3
import numpy as np
import pytest
import shapely
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api import create_app
from backend.core import Access
from backend.explorer import Window, routes, summarize
from geomind.geospatial.places import Places, memberships
from geomind.io import checksum, read_json, write_json

URL = "/api/v1/map/"
TOKEN = "test-local-readonly-map-explorer"
LAYER = Path("data/sample/osm-nyc")


@pytest.fixture(scope="module")
def http():
    with TestClient(
        create_app(access=Access(viewer_key=SecretStr(TOKEN))),
        headers={"Authorization": "Bearer " + TOKEN},
    ) as client:
        yield client


def fetch(http, resource, **params):
    response = http.get(URL + resource, params=params)
    assert response.status_code == 200, response.text[:200]
    return response.json()


def test_temporal_coverage(http):
    data = http.app.state.data
    full = fetch(http, "window", start=0, end=data.meta["bins"])
    assert full["pickups"] == data.meta["total"]
    assert full["arrivals"] == int(data.arrivals.sum(dtype=np.float64))
    assert full["intervals"] == 17_468
    assert len(full["zones"]) == 263
    start = next(i for i in range(96 * 68, 96 * 71) if data.stamp(i).startswith("2024-03-10T00:00"))
    day = fetch(http, "window", start=start, end=start + 92, ids=[138, 132])
    assert day["start"] == "2024-03-10T00:00:00-05:00"
    assert day["end"] == "2024-03-11T00:00:00-04:00"
    assert [p["zone_id"] for p in day["zones"]] == [138, 132]
    assert day["pickups"] == sum(
        int(data.pickups[start : start + 92, data.lookup[i]].sum()) for i in [138, 132]
    )
    actual = fetch(http, "window", start=342, end=346)
    frame = data.frame(342, 60)
    for key, column in (("actual", "pickups"), ("arrivals", "arrivals")):
        assert [row[column] for row in actual["zones"]] == frame[key]


def test_missing_is_never_zero(http):
    data = copy(http.app.state.data)
    data.pickups = np.array([[np.nan, 0], [1, 0]])
    data.arrivals = np.array([[2, 0], [5, np.nan]])
    result = summarize(data, Window(start=0, end=2, ids=data.ids[:2]))
    assert result.pickups is result.arrivals is None
    first, second = result.zones
    assert first.missing_pickup_bins == second.missing_arrival_bins == 1
    assert first.arrivals == 7 and second.pickups == 0


@pytest.mark.parametrize(
    "params",
    [
        {"start": -1, "end": 15},
        {"start": 2, "end": 2},
        {"start": 10, "end": 5},
        {"start": 2, "end": 17469},
        {"start": 1, "end": 4, "ids": [21, 21]},
        {"start": 2, "end": 3, "ids": [999]},
        {"start": 2, "end": 3, "day": "Friday"},
    ],
)
def test_reject_bad_range(http, params):
    assert http.get(URL + "window", params=params).status_code == 422


def test_direct_h3_counts_and_filter_scope(http):
    totals = []
    for level in (7, 8, 9):
        data = fetch(http, "places", resolution=level)
        assert data["matched"] == sum(cell["count"] for cell in data["cells"]) == 69665
        assert data["geography"] == "full"
        assert data["unassigned"] == data["source"]["unassigned"] > 0
        assert data["source"]["sha256"] == checksum(LAYER / "places.jsonl.gz")
        assert sum(data["source"]["categories"].values()) == data["matched"]
        for cell in data["cells"]:
            assert h3.get_resolution(cell["cell"]) == level
            assert cell["ring"][0] == cell["ring"][-1]
            assert len(cell["ring"]) == 7
        totals.append(len(data["cells"]))
    assert totals[0] < totals[1] < totals[2]
    filtered = fetch(http, "places", ids=http.app.state.data.ids, resolution=7)
    assert not filtered["unassigned"]
    assert filtered["matched"] + data["unassigned"] == data["matched"]
    assert fetch(http, "places", q="xyznotaplace6543221")["cells"] == []


def test_details_paginate_and_reconcile(http):
    subset = {"resolution": 7, "category": "shop", "ids": [230, 48, 164]}
    grid = fetch(http, "places", **subset)
    assert grid["matched"] > 2
    top = grid["cells"][0]
    resource = "places/" + top["cell"]
    a = fetch(http, resource, **subset, limit=1)
    b = fetch(http, resource, **subset, offset=1, limit=2)
    assert a["version"] == b["version"] == grid["source"]["version"]
    assert a["total"] == b["total"] == top["count"] > 2
    assert fetch(http, resource, **subset, offset=a["total"])["places"] == []
    rows = a["places"] + b["places"]
    assert len({v["ref"] for v in rows}) == 3
    for row in rows:
        assert row["zone_id"] in subset["ids"]
        assert row["category"] == "shop"
        lon, lat = row["point"]
        assert h3.latlng_to_cell(lat, lon, 7) == top["cell"]
        assert row["ref"].startswith(("way/", "node/"))
    assert http.get(URL + resource, params={"resolution": 9}).status_code == 422


def test_name_search_reconciles_with_raw_archive(http):
    needle = "hospital"
    with gzip.open(LAYER / "places.jsonl.gz", "rb") as rows:
        expected = sum(needle in json.loads(row)[5].casefold() for row in rows)
    grid = fetch(http, "places", q="  HOSPital ")
    assert grid["matched"] == expected > 0
    assert sum(v["count"] for v in grid["cells"]) == expected
    assert fetch(http, "places", category="hospital")["matched"] == 104


@pytest.mark.parametrize(
    "resource,params",
    [
        ("places", {"resolution": 10}),
        ("places", {"ids": [21, 21]}),
        ("places", {"q": "a" * 81}),
        ("places", {"category": "unknown"}),
        ("places", {"ids": [-4]}),
        ("places", {"limit": 300}),
        ("places/invalid", {}),
        ("places/000000000000000", {}),
        ("places/882a107289fffff", {"limit": 101}),
    ],
)
def test_invalid_filters(http, resource, params):
    assert http.get(URL + resource, params=params).status_code == 422


def test_zone_border_and_unassigned():
    zones = np.array([shapely.box(0, 0, 1, 1), shapely.box(1, 0, 2, 1)])
    labels, n = memberships(np.array([(1, 0.5), (0.8, 0.5), (-1, 1)]), [9, 4], zones)
    assert labels.tolist() == [4, 9, 0] and n == 1
    assert not labels.flags.writeable
    with pytest.raises(ValueError, match="positive"):
        memberships(np.empty((0, 2)), [], zones)


def test_missing_or_corrupt_layer_isolated(http, tmp_path):
    data = http.app.state.data
    app = FastAPI()
    app.include_router(routes(data, tmp_path))
    client = TestClient(app)
    assert client.get("/map/places").status_code == 503
    write_json(tmp_path / "observations.json", read_json(LAYER / "observations.json"))
    (tmp_path / "places.jsonl.gz").write_bytes(b"wrong release")
    assert client.get("/map/places").status_code == 503
    assert client.get("/map/window", params={"start": 0, "end": 1}).status_code == 200
    with pytest.raises(ValueError, match="receipt"):
        Places(tmp_path, data.ids, data.geometries)


def test_openapi_and_keys(http):
    endpoints = http.app.openapi()["paths"]
    for path in ("window", "places", "places/{cell}"):
        assert URL + path in endpoints
        assert http.get(URL + path, headers={"Authorization": "Bearer invalid"}).status_code == 401


def test_density_uses_native_elements(http):
    import base64
    import io

    from PIL import Image

    peaks = []
    for s in (250, 500, 1000):
        layer = fetch(http, "intensity", category="hospital", sigma_m=s)
        assert layer["matched"] == layer["volume"] == 104
        assert layer["metric_epsg"] == 32618
        assert layer["display_epsg"] == 3857
        png = Image.open(io.BytesIO(base64.b64decode(layer["png"], validate=True)))
        assert png.size == (512, 512)
        assert "OpenStreetMap" in png.info["Source"]
        assert "Open Database License" in png.info["Source"]
        peaks.append(layer["peak_per_km2"])
    assert peaks[0] > peaks[1] > peaks[2] > 0
    all_places = fetch(http, "intensity")
    assert all_places["matched"] == all_places["volume"] == 69665
    params = {"category": "shop", "ids": [230, 12]}
    assert (
        fetch(http, "intensity", **params)["matched"] == fetch(http, "places", **params)["matched"]
    )
    empty = fetch(http, "intensity", q="xyznotaplace6543221")
    assert empty["png"] is None and empty["peak_per_km2"] == 0
    for filters in ({"sigma_m": 35}, {"resolution": 8}, {"ids": [999]}):
        assert http.get(URL + "intensity", params=filters).status_code == 422
