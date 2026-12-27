import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api import create_app
from backend.core import Access

TOKEN = "offline-test-read-only-token"
URL = "/api/v1"


@pytest.fixture(scope="module")
def client():
    return TestClient(
        create_app(access=Access(viewer_key=SecretStr(TOKEN))),
        headers={"Authorization": "Bearer " + TOKEN},
    )


def test_catalog_versions_match_aliases_and_monitoring(client):
    info = client.get(URL + "/models/registry").json()
    assert info["source"] == "export" and info["monitored"]
    assert info["history"][-1]["active"] == info["active"]
    assert [v["card"]["rounds"] for v in info["versions"]] == [80, 120]
    assert info["aliases"][-1]["champion"] == info["versions"][1]["version"]
    assert info["history"][2]["action"] == "rollback"
    report = client.get(URL + "/models/monitoring").json()
    assert report["id"] == info["active"] and report["generation"] == info["generation"]
    assert sum(r["all"]["n"] for r in report["daily"]) == report["test"]["all"]["n"]
    assert len(report["periods"]) == 5 and report["periods"][-1]["conditional"]["interval"] is None
    assert len(report["periods"][0]["distribution"]["columns"]) == 9


def test_online_batch_and_challenger_are_real_and_read_only(client):
    start = client.app.state.data.meta["test_start"]
    info = client.get(URL + "/models/registry").json()
    index = start + 20
    ids = [230, 132]
    single = client.get(URL + "/forecast/online", params={"index": index, "zone_ids": ids})
    assert single.status_code == 200
    row = single.json()
    assert row["zone_ids"] == ids and row["active"] and row["historical"]
    point = row["frames"][0]
    assert (
        point["observed_until_exclusive"] == client.app.state.data.stamp(index - 1)
        and "actual" not in point
    )
    assert (
        point["forecast"]
        == client.app.state.data.forecasts.at(index, 60, "lightgbm")[0][
            client.app.state.data.keys(ids)
        ].tolist()
    )
    batch = client.post(
        URL + "/forecast/batch", json={"issues": [index, index + 1], "zone_ids": ids}
    )
    assert batch.status_code == 200 and batch.json()["frames"][0] == point
    prior = client.get(
        URL + "/forecast/online",
        params={"index": index, "zone_ids": ids, "release": info["versions"][0]["id"]},
    ).json()
    assert not prior["active"] and prior["frames"][0]["forecast"] != point["forecast"]
    assert (
        client.get(
            URL + "/forecast/online", params={"index": index, "release": "0" * 64}
        ).status_code
        == 404
    )
    assert client.get(URL + "/forecast/online", params={"index": start - 1}).status_code == 422
    for payload in (
        {"issues": [index], "zone_ids": [230, 230]},
        {"issues": [index], "actual": [1]},
        {"issues": [index, index]},
        {"issues": list(range(start, start + 33))},
    ):
        assert client.post(URL + "/forecast/batch", json=payload).status_code == 422
    assert (
        client.get(URL + "/models/registry", headers={"Authorization": "Bearer bad"}).status_code
        == 401
    )
    assert client.post(URL + "/models/registry", json={}).status_code == 403


def test_invalid_and_missing_exports_return_service_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv("GEOMIND_DEPLOYMENT_DIR", str(tmp_path))
    client = TestClient(create_app())
    assert client.get(URL + "/models/registry").status_code == 503
    log = json.loads(Path("models/operations/catalog.json").read_text())
    log["state"]["active"] = "wrong"
    (tmp_path / "catalog.json").write_text(json.dumps(log))
    assert client.get(URL + "/models/monitoring").status_code == 503
