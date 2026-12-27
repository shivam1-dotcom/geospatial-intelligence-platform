"""API presentation never revives an invalid performance comparison."""

import hashlib
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api import create_app
from backend.core import Access
from backend.hardware import routes
from geomind.io import read_json, write_json

REPORTS = Path("reports")
PATH = "/experiments/acceleration"
SOURCE = REPORTS / "acceleration.json"
AUDIT = REPORTS / "acceleration-audit.json"


def test_authenticated_experiment_has_the_original_tables():
    token = "local-hardware-view-only-test"
    url = "/api/v1" + PATH
    with TestClient(create_app(access=Access(viewer_key=SecretStr(token)))) as client:
        assert client.get(url).status_code == 401
        assert client.get(url + "/receipt").status_code == 401
        client.headers.update({"Authorization": "Bearer " + token})
        view = client.get(url)
        data = view.json()
        assert view.status_code == 200 and data["historical"]
        assert data["audit"] == {k: v for k, v in read_json(AUDIT).items() if k in data["audit"]}
        assert len(data["engines"]) == 14
        assert sum(len(w["rows"]) for w in data["engines"]) == 42
        assert data["audit"]["warm_calls"] == 210
        assert data["hardware"]["nvml"]["name"] == read_json(SOURCE)["hardware"]["nvml"]["name"]
        for item in data["comparisons"]:
            assert (item["faster"] is not None) == item["eligible"]
            assert (item["median_ratio"] is not None) == item["eligible"]
        bad = [c for c in data["comparisons"] if not c["eligible"]]
        assert len(bad) == 1 and bad[0]["task"] == "boost" and bad[0]["size"] == 8192
        assert bad[0]["consistency"]["prediction_mad"] > 0.25
        raw = client.get(url + "/receipt")
        assert raw.content == SOURCE.read_bytes()
        assert len(raw.content) == data["bytes"]
        sha = hashlib.sha256(raw.content).hexdigest()
        assert sha == data["audit"]["receipt"] and raw.headers["etag"] == f'"{sha}"'
        assert "attachment" in raw.headers["content-disposition"]
        assert json.loads(raw.content)["tasks"] == data["tasks"]


@pytest.mark.parametrize(
    "case", ["absent", "unreadable", "corrupt", "incomplete", "unverified", "inflated"]
)
def test_only_verified_receipts_can_be_downloaded(tmp_path, case):
    app = FastAPI()
    app.include_router(routes(tmp_path))
    trial = tmp_path / SOURCE.name
    evidence = tmp_path / AUDIT.name
    trial.write_bytes(SOURCE.read_bytes())
    checks = read_json(AUDIT)
    write_json(evidence, checks)
    with TestClient(app) as client:
        assert client.get(PATH).status_code == 200
        if case == "absent":
            evidence.unlink()
        elif case == "unreadable":
            trial.write_text("[]")
        elif case == "corrupt":
            trial.write_bytes(trial.read_bytes() + b" ")
        elif case == "unverified":
            checks["raw_checks"] = None
            write_json(evidence, checks)
        elif case == "incomplete":
            checks["raw_checks"]["verified_outputs"] -= 1
            write_json(evidence, checks)
        else:
            data = read_json(trial)
            data["comparisons"][0]["median_ratio"] = 123.4
            write_json(trial, data)
            checks["receipt"] = hashlib.sha256(trial.read_bytes()).hexdigest()
            write_json(evidence, checks)
        for suffix in ("", "/receipt"):
            error = client.get(PATH + suffix)
            assert error.status_code == 503
            assert str(tmp_path) not in error.text
