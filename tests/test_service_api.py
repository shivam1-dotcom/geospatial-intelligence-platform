"""Offline cross-service filters, elapsed clocks and exports."""

import csv
import io
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api import create_app
from backend.core import Access
from backend.services import routes

URL = "/api/v1/mobility/services"
KEY = "offline-services-test-viewer"
KINDS = ("yellow", "green", "fhvhv", "total")


@pytest.fixture(scope="module")
def client():
    with TestClient(
        create_app(access=Access(viewer_key=SecretStr(KEY))),
        headers={"Authorization": "Bearer " + KEY},
    ) as http:
        yield http


def fetch(client, **params):
    response = client.get(URL, params=params)
    assert response.is_success, response.text
    r = response.json()
    total = r["totals"]
    selected = [z for z in r["zones"] if z["selected"]]
    for key in KINDS:
        for table in [r["dates"], r["local_hours"], r["areas"], selected]:
            assert sum(row[key] for row in table) == total[key]
    assert total["total"] == total["yellow"] + total["green"] + total["fhvhv"]
    assert (
        total["hours"]
        == sum(g["hours"] for g in r["dates"])
        == sum(g["hours"] for g in r["local_hours"])
    )
    assert sum(a["origins"] for a in r["areas"]) == len(selected)
    return r


def test_three_streams_match_all_audits(client):
    assert client.get(URL, headers={"Authorization": "Bearer invalid"}).status_code == 401
    r = fetch(client)
    receipt = client.get(URL + "/manifest").json()
    assert receipt["release"] == r["release"]
    assert receipt["dataset"] == r["dataset"]
    assert r["historical"]
    assert len(r["dates"]) == 182 and len(r["zones"]) == 263
    assert len(r["local_hours"]) == 24 and len(r["months"]) == 6
    assert r["totals"]["hours"] == 4367 and r["totals"]["yellow"] == 20254960
    for k, raw in [("yellow", 20332093), ("green", 339807), ("fhvhv", 120864668)]:
        rows = receipt["totals"][k]
        assert rows["raw"] == raw == rows["pickups"] + sum(rows["excluded"].values())
        assert rows["pickups"] == r["totals"][k] == sum(g[k] for g in r["months"])
        assert len(receipt["sources"][k]) == 6
    assert receipt["totals"]["fhvhv"]["excluded"]["unresolved_pickup_clock"] == 79
    assert len(r["airports"]) >= 2


def test_spring_exposure_and_calendar_context(client):
    r = fetch(client, days="weekend", month="2024-03", period="overnight", ids=[230])
    actual = r["totals"]
    assert actual["dates"] == 10 and actual["hours"] == 59
    assert [v["hours"] for v in r["local_hours"]] == [10, 10, 9, 10, 10, 10]
    assert [g["label"] for g in r["dates"] if g["hours"] < 6] == ["2024-03-10"]
    assert actual["total"] == r["months"][2]["total"]
    assert r["areas"][0]["label"] == "Manhattan"
    assert sum(x["total"] for x in r["zones"]) > actual["total"]
    assert len(r["months"]) == 6


def test_airports_and_export(client):
    params = dict(days="weekend", period="evening", ids=[132, 138])
    r = fetch(client, **params)
    assert r["totals"]["yellow"] == 172219
    assert r["areas"][0]["label"] == "Queens"
    response = client.get(URL + ".csv", params=params)
    assert response.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert [int(x["zone_id"]) for x in rows] == [132, 138]
    assert all(x["release"] == r["release"] for x in rows)
    for k in KINDS:
        assert sum(int(x[k]) for x in rows) == r["totals"][k]
    assert len(client.get(URL + ".csv").text.splitlines()) == 264
    many = fetch(client, ids=list(range(1, 60)), days="weekday")
    assert len([x for x in many["zones"] if x["selected"]]) == 59


@pytest.mark.parametrize(
    "params",
    [
        dict(ids=[7, 7]),
        dict(ids=[264]),
        dict(month="2024-12"),
        dict(month="all"),
        dict(days="Sunday"),
        dict(period="night"),
        dict(unknown=True),
    ],
)
def test_invalid_query(client, params):
    for suffix in ("", ".csv"):
        assert client.get(URL + suffix, params=params).status_code == 422


def test_missing_archive_fails_locally(tmp_path):
    app = FastAPI()
    app.include_router(routes(SimpleNamespace(path=tmp_path, meta={}, pickups=np.empty((0, 0)))))
    with TestClient(app) as c:
        assert c.get("/mobility/services").status_code == 503
