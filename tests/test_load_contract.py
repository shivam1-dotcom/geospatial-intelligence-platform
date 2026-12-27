"""A local performance trial must reject incorrect bodies and missing samples."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from geomind.io import read_json
from pipelines.load.contract import PATH, Case, cases, origin, reference, summarize


def test_workload_matches_the_live_contract_of_the_packaged_api():
    with TestClient(create_app()) as api:
        context = api.get(PATH + "context").json()
        plan = cases(context)
        assert {c.name for c in plan} == {"polygon", "summary", "civic", "sources"}
        for c in plan:
            result = api.request(c.method, c.path, json=c.body)
            assert result.status_code == 200
            check = reference(c, result.content, context)
            assert check["bytes"] == len(result.content) and len(check["sha256"]) == 64
            data = result.json()
            if c.name == "summary":
                data["forecast"] = data["forecast"][:-1]
            elif c.name == "polygon":
                data["ids"] = [230, 230]
            elif c.name == "sources":
                data["assets"][0]["scope"] = "window"
            else:
                data["totals"]["unplaced"] += 1
            with pytest.raises(ValueError, match="semantic"):
                reference(c, json.dumps(data).encode(), context)


def test_nearest_rank_thresholds_and_cold_or_failed_calls():
    row = summarize("polygon", list(range(1, 101)), 100, 0, 0)
    assert row["p95_ms"] == 95 and row["p99_ms"] == 99 and row["median_ms"] == 50.5
    assert row["valid"] and row["meets_target"]
    assert not summarize("summary", [1], 1, 0, 0)["valid"]
    assert not summarize("summary", [1], 1, 1, 1)["meets_target"]
    assert not summarize("summary", [300], 1, 0, 1)["meets_target"]
    assert summarize("sources", [99], 1, 0, 0)["meets_target"] is None
    for values in ([1, 2], [float("nan")], [-1], []):
        with pytest.raises(ValueError):
            summarize("summary", values, 1, 0, 1)


def test_loopback_and_workload_guards():
    assert origin(8322) == "http://127.0.0.1:8322"
    for port in (-1, 0, 443, 65536, "8322@other"):
        with pytest.raises(ValueError):
            origin(port)
    context = read_json(Path("data/sample/nyc/snapshot.json"))
    with pytest.raises(ValueError):
        cases({**context, "zone_ids": [1]})
    with pytest.raises(ValueError):
        reference(Case("unknown", "/"), b"{}", context)
