"""Run the documented API examples against the unmodified full offline release."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api import create_app
from backend.core import Access
from backend.reference.guide import BODIES, PARAMS, PREFIX, TITLES


@pytest.fixture
def reference(tmp_path: Path, monkeypatch):
    for key in (
        "GEOMIND_REDIS_URL",
        "GEOMIND_S3_BUCKET",
        "GEOMIND_S3_ENDPOINT",
        "GEOMIND_ANALYTICS_DSN",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GEOMIND_JOB_DIR", str(tmp_path))
    monkeypatch.setenv("GEOMIND_JOB_MODE", "external")
    access = Access(
        require_auth=True,
        operator_key=SecretStr("operator-reference-tests"),
        viewer_key=SecretStr("viewer-reference-tests"),
    )
    with TestClient(create_app(access=access, static=tmp_path / "no-dashboard")) as api:
        yield api


def test_all_reference_requests(reference: TestClient) -> None:
    spec = reference.get("/openapi.json").json()
    paths = spec["paths"]
    assert {p.removeprefix(PREFIX) for p in paths} == set(TITLES)
    used_bodies, used_params = set(), set()
    operator = {"Authorization": "Bearer operator-reference-tests"}
    headers = {
        "public": {},
        "viewer": {"Authorization": "Bearer viewer-reference-tests"},
        "operator": operator,
    }
    job_url = None
    total = 0
    for path, methods in paths.items():
        key = path.removeprefix(PREFIX)
        for method, op in methods.items():
            total += 1
            assert op["summary"] and op.get("description"), (key, method)
            role = op["x-minimum-role"]
            if key.startswith("jobs/{key}"):
                assert role == "operator"
                continue
            url = path
            params = {}
            for item in op.get("parameters", []):
                if "example" not in item:
                    assert not item.get("required"), (key, item)
                    continue
                name = item["name"]
                used_params.add((key, name))
                if item["in"] == "path":
                    url = url.replace("{" + name + "}", str(item["example"]))
                else:
                    params[name] = item["example"]
            body = None
            if "requestBody" in op:
                body = op["requestBody"]["content"]["application/json"]["example"]
                used_bodies.add(key)
            if role == "operator":
                assert reference.request(method, url, headers=headers["viewer"]).status_code == 403
            response = reference.request(
                method, url, headers=headers[role], params=params, json=body
            )
            assert response.is_success, (key, response.status_code, response.text[:220])
            assert len(response.content) > 0, key
            if method == "post" and key == "jobs":
                job_url = response.headers["location"]
    assert total == 84
    assert used_bodies == set(BODIES)
    assert used_params == {(k, p) for k, values in PARAMS.items() for p in values}
    # Live identifiers only exist after an actual submission. Reuse its location.
    assert job_url is not None and job_url.startswith(PREFIX + "jobs/")
    assert reference.get(job_url, headers=operator).json()["status"] == "queued"
    assert reference.post(job_url + "/cancel", headers=operator).json()["status"] == "cancelled"
    assert reference.post(job_url + "/retry", headers=operator).json()["status"] == "queued"
    assert reference.app.state.jobs.once()
    assert reference.get(job_url + "/result", headers=operator).is_success


def test_static_docs_without_a_dashboard(reference: TestClient) -> None:
    page = reference.get("/docs")
    assert page.is_success
    assert "https://" not in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert "connect-src 'self'" in page.headers["content-security-policy"]
    assert reference.get("/redoc", follow_redirects=False).headers["location"] == "/docs"
    for asset, media in (
        ("reference.css", "text/css"),
        ("reference.js", "text/javascript"),
        ("mark.svg", "image/svg+xml"),
    ):
        url = "/docs/" + asset
        response = reference.get(url)
        assert url in page.text
        assert response.is_success and response.headers["content-type"].startswith(media)
    assert reference.get("/docs/guide.py").status_code == 404
    assert all(path.startswith(PREFIX) for path in reference.get("/openapi.json").json()["paths"])
