import csv
import io

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api import create_app
from backend.core import Access

URL = "/api/v1/mobility/"
TOKEN = "offline-viewer-pattern-study"


@pytest.fixture(scope="module")
def client():
    with TestClient(
        create_app(access=Access(viewer_key=SecretStr(TOKEN))),
        headers={"Authorization": "Bearer " + TOKEN},
    ) as http:
        yield http


def fetch(client, **kwargs):
    response = client.get(URL + "patterns", params=kwargs)
    assert response.is_success, response.text
    return response.json()


def check_totals(r):
    assert sum(map(sum, r["matrix"])) == r["paired"]
    assert (
        sum(r["distances"].values()) == r["pickups"] == r["paired"] + sum(r["unresolved"].values())
    )
    assert sum(z["pickups"] or 0 for z in r["zones"]) == r["pickups"]
    assert sum(z["to_zone"] for z in r["zones"]) == r["paired"]
    assert sum(z["same"] or 0 for z in r["zones"]) == r["same_zone"]
    for key in ("hours", "weekdays"):
        assert sum(g["total"] for g in r[key]) == r["pickups"]
        assert sum(g["intervals"] for g in r[key]) == r["intervals"]
    assert sum(z["trips"] for z in r["corridor"]["links"]) == r["corridor"]["shown"]
    assert all(z["origin"] != z["destination"] for z in r["corridor"]["links"])


def test_complete_od_not_truncated_by_map(client):
    r = fetch(client, limit=1)
    check_totals(r)
    assert r["historical"] and r["airports"] == [1, 132, 138]
    assert len(r["corridor"]["links"]) == 1
    assert r["pickups"] == 20254960 and r["paired"] == 20122087
    assert r["zones"][131]["pickups"] == 916774 and r["dates"] == 182
    assert r["unresolved"] == dict(invalid_time=5550, unmapped=127323, outside_study=0)
    with client.stream("GET", URL + "od.csv", params=dict(limit=1)) as response:
        assert response.status_code == 200
        reader = csv.DictReader(response.iter_lines())
        rows = 0
        total = 0
        for row in reader:
            assert row["archive"] == r["archive"]
            rows += 1
            total += int(row["trips"])
        assert total == r["paired"] and rows == 263 * 263


def test_service_date_filters_and_dst_boundary(client):
    r = fetch(client, month="2024-03", days="weekend", period="overnight", ids=[132, 230])
    check_totals(r)
    assert r["intervals"] == 10 * 6 * 4 - 4 and r["dates"] == 10
    assert r["zones"][0]["pickups"] is None
    assert r["hours"][2]["intervals"] == 36 and r["hours"][2]["dates"] == 9
    assert r["hours"][2]["mean"] == round(r["hours"][2]["total"] / 9, 3)
    assert r["hours"][6]["mean"] is None and r["weekdays"][4]["mean"] is None
    assert r["months"][2]["total"] == r["pickups"]
    assert [z["zone_id"] for z in r["zones"] if z["origin"]] == [132, 230]
    data = client.app.state.data
    mask = [
        i
        for i in range(len(data.pickups))
        if data.stamp(i).startswith("2024-03-")
        and int(data.stamp(i)[11:13]) < 6
        and int(data.stamp(i)[8:10]) in [2, 3, 9, 10, 16, 17, 23, 24, 30, 31]
    ]
    assert int(data.pickups[np.ix_(mask, data.keys([132, 230]))].sum()) == r["pickups"]


def test_day_kind_and_dayparts_partition_totals(client):
    common = dict(month="2024-04", ids=[230])
    all_days = fetch(client, **common)
    for key, options in [
        ("days", ("weekday", "weekend")),
        ("period", ("overnight", "morning", "afternoon", "evening")),
    ]:
        subsets = [fetch(client, **common, **{key: option}) for option in options]
        for r in subsets:
            check_totals(r)
        for field in ("intervals", "pickups", "paired", "same_zone"):
            assert sum(r[field] for r in subsets) == all_days[field]


def test_corridor_limits_links_and_download_only(client):
    params = dict(
        origin_area="Queens",
        destination_area="Manhattan",
        month="2024-06",
        ids=[132, 138, 230],
        limit=5,
    )
    r = fetch(client, **params)
    check_totals(r)
    a, b = [r["areas"].index(k) for k in ("Queens", "Manhattan")]
    corridor = r["corridor"]
    assert corridor["paired"] == r["matrix"][a][b] > 0 and not corridor["same_zone"]
    assert {x["origin"] for x in corridor["links"]} <= {132, 138}
    assert sum(map(sum, r["matrix"])) > corridor["paired"]
    response = client.get(URL + "od.csv", params=params)
    assert "text/csv" in response.headers["content-type"]
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert len(rows) == 2 * 69 and sum(int(row["trips"]) for row in rows) == corridor["paired"]
    assert {row["origin"] for row in rows} == {"132", "138"}
    empty = params | {"ids": [230]}
    assert not fetch(client, **empty)["corridor"]["links"]
    assert len(client.get(URL + "od.csv", params=empty).text.splitlines()) == 1


@pytest.mark.parametrize(
    "params",
    [
        dict(days="friday"),
        dict(month="2025-01"),
        dict(month="2024-15"),
        dict(ids=[230, 230]),
        dict(ids=[9999]),
        dict(period="dawn"),
        dict(origin_area="Queens"),
        dict(limit=121),
        dict(pickup_ids=[230]),
        dict(origin_area="Queens", destination_area="Elsewhere"),
    ],
)
def test_invalid_queries_fail_before_opening_stream(client, params):
    for path in ("patterns", "od.csv"):
        assert client.get(URL + path, params=params).status_code == 422


def test_patterns_without_sidecar_do_not_borrow_another_city(tmp_path):
    from types import SimpleNamespace

    from fastapi import FastAPI

    from backend.patterns import routes

    app = FastAPI()
    app.include_router(routes(SimpleNamespace(path=tmp_path, meta={}, pickups=np.empty((0, 0)))))
    with TestClient(app) as http:
        assert http.get("/mobility/patterns").status_code == 503
