"""Query and download the same source records through authenticated HTTP."""

from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api import create_app
from backend.catalog import routes
from backend.core import Access
from geomind.io import read_json, write_json

URL = "/api/v1/datasets/registry"


def test_filtered_page_equals_export_and_respects_role():
    token = "viewer-key-for-the-register-test"
    with TestClient(create_app(access=Access(viewer_key=SecretStr(token)))) as client:
        assert client.get(URL).status_code == 401
        client.headers.update({"Authorization": "Bearer " + token})
        assert client.get("/api/v1/datasets").json()["sources"][0]["month"] == "2024-01"
        page = client.get(URL, params={"scope": "stream", "limit": 2}).json()
        assert page["matched"] == 6 and len(page["assets"]) == 2
        assert page["registry"]["categories"]["Mobility"] == 21
        assert page["query"] == {"category": None, "q": "", "scope": "stream"}
        response = client.get(URL + ".json", params={"scope": "stream"})
        assert response.status_code == 200
        assert page["selection_id"] in response.headers["Content-Disposition"]
        data = response.json()
        assert len(data["assets"]) == 6 and data["assets"][:2] == page["assets"]
        assert sum(a["bytes"] for a in data["assets"]) == page["matched_bytes"]
        assert all(a["scope"] == "stream" for a in data["assets"])
        next_page = client.get(URL, params={"scope": "stream", "offset": 2, "limit": 2}).json()
        assert data["assets"][2:4] == next_page["assets"]
        assert next_page["selection_id"] == page["selection_id"]
        search = client.get(
            URL, params={"q": "fhvhv PULocationID 2024-03", "category": "Mobility"}
        ).json()
        assert search["matched"] == 1 and search["assets"][0]["period"] == "2024-03"
        assert search["selection_id"] != page["selection_id"]
        assert client.get(URL, params={"q": search["assets"][0]["sha256"]}).json()["matched"] == 1
        assert client.get(URL, params={"q": "unknown field"}).json()["matched"] == 0
        for params in (
            {"q": "a" * 121},
            {"limit": 51},
            {"offset": -1},
            {"category": "none"},
            {"scope": "secret"},
            {"name": "x"},
        ):
            assert client.get(URL, params=params).status_code == 422
        assert client.get(URL + ".json?limit=1").status_code == 422


def test_unpublished_and_corrupt_register_return_safe_errors_and_recover(tmp_path):
    source = Path("data/sample/nyc")
    app = FastAPI()
    app.include_router(
        routes(SimpleNamespace(path=tmp_path, meta=read_json(source / "snapshot.json")))
    )
    with TestClient(app) as client:
        path = "/datasets/registry"
        assert client.get(path).status_code == 503
        data = read_json(source / "register.json")
        write_json(tmp_path / "register.json", {**data, "id": "0" * 16})
        bad = client.get(path + ".json")
        assert bad.status_code == 503 and str(tmp_path) not in bad.text
        write_json(tmp_path / "register.json", data)
        assert client.get(path).json()["registry"]["id"] == data["id"]
