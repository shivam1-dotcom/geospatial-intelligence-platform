import hashlib
import os
import subprocess
import sys
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api import create_app
from backend.core import Access

OP = "unit-test-operator-secret"
VIEWER = "unit-test-viewer-secret"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.delenv("GEOMIND_REDIS_URL", raising=False)
    monkeypatch.delenv("GEOMIND_S3_BUCKET", raising=False)
    monkeypatch.delenv("GEOMIND_S3_ENDPOINT", raising=False)
    monkeypatch.setenv("GEOMIND_JOB_DIR", str(tmp_path))
    monkeypatch.setenv("GEOMIND_JOB_MODE", "external")
    return tmp_path


def staff():
    return TestClient(
        create_app(
            access=Access(
                requests_minute=5000, operator_key=SecretStr(OP), viewer_key=SecretStr(VIEWER)
            )
        ),
        headers={"Authorization": "Bearer " + OP},
    )


def test_api_lifecycle_security_and_artifact(setup):
    with staff() as api:
        first = api.app.state.data.meta["test_start"]
        path = "/api/v1/jobs"
        task = {"kind": "report", "analysis": {"index": first, "ids": [230, 132]}}
        assert api.post(path, json={"kind": "script"}).status_code == 422
        assert (
            api.post(path, json={"kind": "forecast", "issues": [first, first]}).status_code == 422
        )
        assert api.post(path, json={"kind": "forecast", "issues": [0]}).status_code == 422
        assert (
            api.post(
                path, json={"kind": "report", "analysis": {"index": first, "ids": [300]}}
            ).status_code
            == 422
        )
        assert api.get(path, headers={"Authorization": "Bearer " + VIEWER}).status_code == 403
        assert (
            api.post(path, json=task, headers={"Authorization": "Bearer " + VIEWER}).status_code
            == 403
        )
        pipelines = api.get("/api/v1/pipelines").json()
        assert pipelines["queue"] == "sqlite" and pipelines["mode"] == "external"
        assert pipelines["can_manage"] and pipelines["forecast"]["first"] == first
        assert pipelines["forecast"]["last"] == len(api.app.state.data.pickups) - 4
        assert not api.get(
            "/api/v1/pipelines", headers={"Authorization": "Bearer " + VIEWER}
        ).json()["can_manage"]
        created = api.post(path, json=task)
        assert created.status_code == 202 and created.json()["status"] == "queued"
        url = created.headers["location"]
        assert api.get(url + "/result").status_code == 409
        assert api.post(path, json=task).headers["location"] == url
        assert "payload" not in api.get(url).json()
        assert api.post(url + "/cancel").json()["status"] == "cancelled"
        assert not api.app.state.jobs.once()
        assert api.post(url + "/retry").json()["status"] == "queued"
        assert api.app.state.jobs.once()
        job = api.get(url).json()
        assert job["status"] == "succeeded" and job["attempts"] == 1
        assert api.get(path + "?limit=1").json() == [job]
        assert api.get(path + "?offset=1").json() == []
        assert api.post(url + "/cancel").status_code == 409
        result = api.get(url + "/result")
        assert job["result"]["sha256"] == hashlib.sha256(result.content).hexdigest()
        assert result.json() == api.post("/api/v1/reports/generate", json=task["analysis"]).json()
        assert api.get(path + "/" + "0" * 64).status_code == 404
        p = next((setup / "artifacts/jobs").glob("*.json"))
        p.write_bytes(b"untrusted")
        assert api.get(url + "/result").status_code == 503


def test_background_worker_and_restart(setup, monkeypatch):
    with staff() as api:
        first = api.app.state.data.meta["test_start"]
        url = api.post(
            "/api/v1/jobs",
            json={"kind": "forecast", "issues": [first, first + 1], "zone_ids": [230]},
        ).headers["location"]
    monkeypatch.setenv("GEOMIND_JOB_MODE", "local")
    with staff() as api:
        end = time.monotonic() + 75
        while time.monotonic() < end:
            state = api.get(url).json()
            if state["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.2)
        assert state["status"] == "succeeded"
        actual = api.get(url + "/result").json()
        assert actual.pop("submitted_generation") == actual["generation"]
        assert (
            actual
            == api.post(
                "/api/v1/forecast/batch", json={"issues": [first, first + 1], "zone_ids": [230]}
            ).json()
        )
        assert api.app.state.jobs.thread.is_alive()
    assert not api.app.state.jobs.thread.is_alive()


def test_infeasible_parameters_and_temporary_storage(setup, monkeypatch):
    with staff() as api:
        first = api.app.state.data.meta["test_start"]
        url = api.post(
            "/api/v1/jobs",
            json={
                "kind": "simulation",
                "scenario": {"index": first, "vehicles": 50, "minimum": 100},
            },
        ).headers["location"]
        worker = api.app.state.jobs
        worker.once()
        state = api.get(url).json()
        assert state["status"] == "failed" and "incompatible" in state["error"]

        def offline(_):
            raise OSError("private connection information")

        monkeypatch.setattr(worker.results, "put", offline)
        url = api.post(
            "/api/v1/jobs", json={"kind": "report", "analysis": {"index": first}}
        ).headers["location"]
        worker.once()
        state = api.get(url).json()
        assert state["status"] == "queued" and state["attempts"] == 1
        assert "private" not in state["error"] and state["next_at"] > state["updated"]


@pytest.mark.optional
def test_independent_redis_worker(setup, monkeypatch):
    if not os.getenv("GEOMIND_TEST_REDIS"):
        pytest.skip("Requires loopback Redis")
    monkeypatch.setenv("GEOMIND_REDIS_URL", os.environ["GEOMIND_TEST_REDIS"])
    monkeypatch.setenv("GEOMIND_JOB_NAMESPACE", "tests" + uuid4().hex)
    with staff() as api:
        first = api.app.state.data.meta["test_start"]
        assert api.get("/api/v1/pipelines").json()["queue"] == "redis"
        spec = {
            "kind": "simulation",
            "scenario": {"index": first, "vehicles": 700, "seed": 11, "volume_multiplier": 1.2},
        }
        url = api.post("/api/v1/jobs", json=spec).headers["location"]
        subprocess.run([sys.executable, "-m", "backend.worker", "--once"], check=True, timeout=160)
        assert api.get(url).json()["status"] == "succeeded"
        result = api.get(url + "/result").json()
        direct = api.post("/api/v1/simulation/run", json=spec["scenario"]).json()
        for run in (result, direct):
            series = run["comparison"]
            assert len(series["results"]) == 5
            for row in (run["allocation"], series["reference"], *series["results"]):
                assert row.pop("solver_ms") >= 0
        assert result == direct


@pytest.mark.optional
def test_redis_worker_s3_delivery(setup, monkeypatch):
    if not all(
        os.getenv(k) for k in ("GEOMIND_TEST_REDIS", "GEOMIND_TEST_BUCKET", "GEOMIND_TEST_S3")
    ):
        pytest.skip("Requires a local Redis instance and private S3 test bucket")
    monkeypatch.setenv("GEOMIND_REDIS_URL", os.environ["GEOMIND_TEST_REDIS"])
    monkeypatch.setenv("GEOMIND_S3_BUCKET", os.environ["GEOMIND_TEST_BUCKET"])
    monkeypatch.setenv("GEOMIND_S3_ENDPOINT", os.environ["GEOMIND_TEST_S3"])
    monkeypatch.setenv("GEOMIND_JOB_NAMESPACE", "tests" + uuid4().hex)
    with staff() as api:
        first = api.app.state.data.meta["test_start"]
        assert api.get("/api/v1/pipelines").json()["storage"] == "s3"
        issues = list(range(first, first + 96))
        task = {"kind": "forecast", "issues": issues}
        url = api.post("/api/v1/jobs", json=task).headers["location"]
        subprocess.run([sys.executable, "-m", "backend.worker", "--once"], check=True, timeout=200)
        record = api.get(url).json()
        assert record["status"] == "succeeded" and record["attempts"] == 1
        response = api.get(url + "/result")
        assert record["result"]["sha256"] == hashlib.sha256(response.content).hexdigest()
        assert response.headers["etag"] == '"' + record["result"]["sha256"] + '"'
        delivery = response.json()
        assert len(delivery["zone_ids"]) == 263 and len(delivery["frames"]) == 96
        for section in range(0, 96, 32):
            direct = api.post(
                "/api/v1/forecast/batch", json={"issues": issues[section : section + 32]}
            ).json()
            assert direct["frames"] == delivery["frames"][section : section + 32]
        assert not (setup / "artifacts").exists()
        assert api.post("/api/v1/jobs", json=task).json() == record


def test_stateless_deployment_does_not_publish_queue_routes_or_persist_jobs(setup, monkeypatch):
    monkeypatch.setenv("GEOMIND_JOB_MODE", "disabled")
    with staff() as api:
        first = api.app.state.data.meta["test_start"]
        cfg = api.get("/api/v1/pipelines").json()
        assert not cfg["can_manage"] and not cfg["tasks"]
        assert cfg["mode"] == "disabled" and cfg["queue"] is None and cfg["storage"] is None
        assert "/api/v1/jobs" not in api.get("/openapi.json").json()["paths"]
        assert api.get("/api/v1/jobs").status_code == 404
        assert api.post(
            "/api/v1/jobs", json={"kind": "report", "analysis": {"index": first}}
        ).status_code in (404, 405)
        assert api.post("/api/v1/reports/generate", json={"index": first}).status_code == 200
        assert api.post("/api/v1/forecast/batch", json={"issues": [first]}).status_code == 200
        assert api.app.state.jobs.thread is None
        with pytest.raises(RuntimeError, match="Queue disabled"):
            _ = api.app.state.jobs.queue
    assert not list(setup.iterdir())
