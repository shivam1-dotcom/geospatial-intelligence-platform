"""Reconcile API selections against the published source experiments."""

from datetime import date
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.core import Access
from geomind.environment.contracts import Air, Heat, Parks, Rain, Terrain
from geomind.environment.service import Environment, count_above
from geomind.environment.stations import Records, estimate
from geomind.io import read_json

BASE = "/api/v1/environment/"
ROOT = Path("data/sample")


@pytest.fixture(scope="module")
def service():
    return Environment(ROOT / "environment", ROOT / "census", ROOT / "osm-nyc" / "parks")


@pytest.fixture(scope="module")
def client():
    key = "environment-release-fixture"
    return TestClient(
        create_app(access=Access(viewer_key=key)), headers={"Authorization": "Bearer " + key}
    )


def test_study_context_and_heat_on_census_geography(client):
    meta = client.get(BASE + "context").json()
    assert meta["primary"] == 4
    path = BASE + "study"
    r = client.post(path, json={"layer": "heat"})
    assert r.status_code == 200
    data = r.json()
    assert data["release"] == meta["id"] and meta["census"] == data["census"]
    assert len(data["geoid"]) == len(data["fields"]["residual_c"]) == data["summary"]["tracts"]
    assert sum(x is not None for x in data["fields"]["residual_c"]) == data["regression"]["n"]
    assert data["id"] == client.post(path, json=data["request"]).json()["id"]
    total = data["summary"]
    assert total["supported"] + total["unknown"] == pytest.approx(total["population"])
    assert data["summary"]["change"] == pytest.approx(total["after"] - total["before"])
    for i, value in enumerate(data["fields"]["surface_c"]):
        if value is None:
            assert data["fields"]["before"][i] is None
            assert not data["fields"]["coverage_pct"][i]


def test_all_dates_and_cutoffs_and_monotone_scenario(service):
    report = read_json(Path("reports/heat.json"))
    for yr in [2018, 2023, 2024]:
        previous = 0
        for cap in (3, 4, 5):
            ref = report["thermal"][f"{yr}_{cap}"]
            data = service.analyze(Heat(year=yr, qa=cap))
            assert data["context_year"] == min(yr, 2023)
            assert ("regression" in data) == (yr == 2023 and cap == 4)
            r = data["summary"]
            assert r["cells"] == ref["cells"]
            assert r["surface_c"] == pytest.approx(ref["mean_c"], abs=1e-5)
            assert r["before"] == pytest.approx(ref["at_least_35_c"])
            assert r["after"] == pytest.approx(ref["at_least_35_c_after_uniform_2_c"])
            assert previous < r["supported"] <= r["population"]
            previous = r["supported"]
    unchanged = service.analyze(Heat(offset_c=0))["summary"]
    cooler = service.analyze(Heat(offset_c=-3.5))["summary"]
    assert cooler["change"] < unchanged["change"] == 0
    with pytest.raises(ValueError):
        count_above(np.ones((2, 2)), np.array([1, 2]), 3)


@pytest.mark.parametrize(
    "request_type,key", [(Heat, "before"), (Terrain, "screened"), (Parks, "near")]
)
def test_boroughs_partition_both_land_and_counts(service, request_type, key):
    city = service.analyze(request_type())
    total = 0
    population = 0
    for borough in service.context()["boroughs"][1:]:
        data = service.analyze(request_type(borough=borough))
        total += data["summary"][key]
        population += data["summary"]["population"]
        assert all(
            x is None
            for x, b in zip(data["fields"][key], service.tracts["borough"], strict=True)
            if b != borough
        )
    assert total == pytest.approx(city["summary"][key])
    assert population == city["summary"]["population"]


def test_historical_air_no_forecasts_and_no_extrapolation(client, service):
    d = client.post(BASE + "study", json={"layer": "air", "day": "2023-06-07"}).json()
    assert d["summary"]["forecasts"] == 0 and d["summary"]["forecast_mean"] is None
    assert d["interpolation"]["method"] == service.meta["spatial"]["selected"]
    assert max(s["observed"] or 0 for s in d["stations"]) > 100
    f = d["fields"]
    valid = np.isfinite(np.array(f["pm25"], float))
    assert np.all(np.array(f["nearest_km"])[valid] <= 12)
    assert np.all(np.array(f["within_25_km"])[valid] >= 4)
    assert valid.sum() == d["summary"]["estimated_tracts"]
    for method in ("ordinary_kriging", "nearest", "idw_1", "idw_2", "idw_3"):
        o = service.analyze(Air(day="2023-06-07", method=method))
        assert o["summary"]["estimated_tracts"] == valid.sum()
        if method == d["interpolation"]["method"]:
            assert o["fields"] == d["fields"]
        else:
            assert o["fields"] != d["fields"]


def test_unsupported_dates_and_points(service):
    rec = Records(
        date(2024, 1, 1), [{"point": [-74.0, 40.7]}], {"observed": np.array([[np.nan], [1.0]])}, {}
    )
    for day in (1, 2):
        output, _ = estimate(
            rec, date(2024, 1, day), np.zeros((2, 2)), service.meta["spatial"], "selected"
        )
        assert np.isnan(output["pm25"]).all()
    with pytest.raises(ValueError):
        service.stations("unknown", date.today())
    with pytest.raises(ValueError):
        service.mask("invalid")


def test_station_forecast_missingness_and_time_boundaries(service, client):
    data = service.analyze(Air(day="2024-07-05"))
    assert data["summary"]["forecast_mean"] > 0
    info = data["stations"][0]
    request = {"layer": "air", "station": info["id"], "day": "2024-07-05", "days": 7}
    history = client.get(BASE + "series", params=request).json()
    rows = history["series"]
    assert rows["observed"][-1] == info["observed"]
    assert rows["forecast"][:2] == [None, None]
    assert history["first"] == "2024-06-29"
    d = service.analyze(Rain(day="2025-01-01"))
    assert d["clock"]["type"] == "archive"
    row = d["stations"][0]
    assert row["mean"] == pytest.approx((row["ifs"] + row["gfs"]) / 2, abs=1e-5)
    assert service.series("rain", row["id"], date(2025, 1, 1), 90)["days"] == 1
    daily = service.analyze(Rain(day="2024-12-31"))
    assert daily["clock"]["type"] == "station"
    assert "ifs" not in daily["stations"][0]
    assert "trace" in daily["stations"][0]
    for extra in ({"days": 367}, {"station": "absent"}, {"day": "2025-01-02"}):
        assert client.get(BASE + "series", params=request | extra).status_code == 422


def test_floodnet_events_and_published_sensitivity(service, client):
    data = client.post(BASE + "study", json={"layer": "terrain"}).json()
    check = data["comparison_citywide_2024"]["terrain_index"]
    assert data["summary"]["events"] == check["events"] == 580
    assert data["summary"]["sites"] == check["n"] == 78
    assert data["summary"]["max_seam_change"] > 2.9
    record = max(data["stations"], key=lambda s: s["count"])
    episodes = client.get(BASE + "episodes", params={"sensor": record["id"], "year": 2024}).json()[
        "events"
    ]
    assert len(episodes) == record["count"]
    assert max(e["peak_inches"] for e in episodes) == record["peak"]
    assert (
        sum(service.analyze(Terrain(cohort=y))["summary"]["events"] for y in ("2023", "2024"))
        == 1024
    )
    inland = service.analyze(Terrain(sites="non_tidal"))
    assert all(not s["tidal"] for s in inland["stations"])
    assert inland["summary"]["events"] == 23
    assert service.analyze(Terrain(threshold=100))["summary"]["screened"] == 0
    assert client.get(BASE + "episodes", params={"sensor": "unknown"}).status_code == 422


def test_park_polygons_and_support(service, client):
    for encoding in ("gzip", "identity"):
        response = client.get(BASE + "parks", headers={"Accept-Encoding": encoding})
        assert response.status_code == 200 and "odbl" in response.headers["link"]
        assert len(response.json()["features"]) == 2054
    for residential in (False, True):
        old = 0
        for radius in service.context()["bands"]:
            d = service.analyze(Parks(radius_m=radius, residential_only=residential))
            assert d["summary"]["near"] >= old
            old = d["summary"]["near"]
            metric = "outside_people" if residential else "area_weighted_people"
            assert old == pytest.approx(service.green["results"][str(radius)][metric], abs=1.0)


@pytest.mark.parametrize(
    "query",
    [
        {"layer": "heat", "cutoff_c": 45.2},
        {"layer": "heat", "offset_c": 5.5},
        {"layer": "heat", "qa": 2},
        {"layer": "air", "day": "2025-01-01"},
        {"layer": "rain", "day": "2024-01-01", "borough": "NYC"},
        {"layer": "terrain", "threshold": 76},
        {"layer": "parks", "radius_m": 0},
        {"layer": "unknown"},
    ],
)
def test_reject_invalid_combinations(query, client):
    assert client.post(BASE + "study", json=query).status_code == 422


def test_optional_environment_unavailable(monkeypatch, tmp_path):
    monkeypatch.setenv("GEOMIND_ENVIRONMENT", str(tmp_path))
    c = TestClient(create_app())
    assert c.get(BASE + "context").json() == {"available": False}
    assert c.post(BASE + "study", json={"layer": "heat"}).status_code == 503
    assert c.get("/api/v1/health").status_code == 200
