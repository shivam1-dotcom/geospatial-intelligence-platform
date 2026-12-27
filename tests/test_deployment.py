from pathlib import Path

import httpx
import pytest

from geomind.io import read_json
from scripts.check_stack import local, march, task


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org:9000",
        "http://127.0.0.1:9000/api",
        "http://name@localhost:9000",
        "http://localhost:8000?debug=yes",
        "http://localhost:8080#context",
        "http://localhost:4000@other",
        "http://127.0.0.1",
        "http://localhost:8000.invalid",
        "http://localhost.example.org:9000",
    ],
)
def test_smoke_can_only_send_operator_requests_to_loopback(url):
    with pytest.raises(ValueError):
        local(url)
    assert local("http://127.0.0.1:8080/") == "http://127.0.0.1:8080"
    assert local("http://[::1]:8080") == "http://[::1]:8080"


def test_smoke_rejects_cross_origin_job_location():
    def answer(request):
        assert request.url.path == "/api/v1/jobs"
        return httpx.Response(202, headers={"Location": "https://example.org/result"})

    with httpx.Client(base_url="http://localhost:9000", transport=httpx.MockTransport(answer)) as c:
        with pytest.raises(RuntimeError, match="job URL"):
            task(c, 0, "release")


def test_smoke_calendar_checks_support_and_integrity():
    meta = read_json(Path("data/sample/nyc/snapshot.json"))
    assert march(230, meta) > 0
    meta["files"]["history.npz"] = "invalid"
    with pytest.raises(RuntimeError, match="checksum"):
        march(230, meta)


def test_tracking_check_sets_positive_limits_and_validates_all_imports():
    import json

    from scripts.check_stack import experiments

    versions = read_json(Path("models/operations/catalog.json"))["state"]["versions"]
    runs = [
        dict(
            info={"status": "FINISHED"},
            data={
                "tags": [
                    {"key": "release", "value": v["id"]},
                    {"key": "origin", "value": "historical import"},
                    {"key": "source_run", "value": v["run_id"]},
                    {"key": "source_revision", "value": v["revision"]},
                ]
            },
        )
        for v in versions
    ]

    def answer(request):
        if request.url.path == "/health":
            return httpx.Response(200)
        assert json.loads(request.content)["max_results"] > 0
        if request.url.path.endswith("/experiments/search"):
            return httpx.Response(
                200,
                json={"experiments": [{"experiment_id": "1", "name": "NYC historical releases"}]},
            )
        return httpx.Response(200, json={"runs": runs})

    with httpx.Client(
        base_url="http://localhost:5001", transport=httpx.MockTransport(answer)
    ) as api:
        assert experiments(api)["verified_imports"] == 2
        runs.append(runs[0])
        with pytest.raises(RuntimeError, match="Duplicate"):
            experiments(api)
        del runs[1:]
        with pytest.raises(RuntimeError, match="missing"):
            experiments(api)


@pytest.mark.parametrize("count", [0, 2])
def test_tracking_check_requires_exactly_one_release_experiment(count):
    from scripts.check_stack import experiments

    def answer(request):
        if request.url.path == "/health":
            return httpx.Response(200)
        records = [{"name": "Default", "experiment_id": "0"}]
        records.extend(
            {"name": "NYC historical releases", "experiment_id": str(i + 1)} for i in range(count)
        )
        return httpx.Response(200, json={"experiments": records})

    with httpx.Client(
        base_url="http://localhost:5001", transport=httpx.MockTransport(answer)
    ) as client:
        with pytest.raises(RuntimeError, match="experiment missing or duplicated"):
            experiments(client)


def test_role_check_cannot_use_remote_or_otherwise_invalid_origins():
    from scripts.check_stack import roles

    with pytest.raises(ValueError):
        roles("https://example.org", 0, "dummy", compose=True)


def test_internal_auth_contract(monkeypatch):
    from fastapi.testclient import TestClient
    from pydantic import SecretStr

    from backend.api import create_app
    from backend.core import Access
    from infra.containers import check_access

    tokens = {"viewer": "role-test-viewer-000000000", "collector": "role-test-collector-000000"}
    access = Access(
        viewer_key=SecretStr(tokens["viewer"]),
        metrics_key=SecretStr(tokens["collector"]),
        operator_key=SecretStr("role-test-operator-0000000000"),
        require_auth=True,
    )
    with TestClient(create_app(access=access)) as client:

        def fetch(path, role):
            return client.get(
                path, headers={"Authorization": "Bearer " + tokens[role]} if role else {}
            ).status_code

        monkeypatch.setattr(check_access, "status", fetch)
        check_access.verify()
        monkeypatch.setattr(check_access, "status", lambda *_: 200)
        with pytest.raises(RuntimeError, match="Unexpected"):
            check_access.verify()
