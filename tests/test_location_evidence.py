"""Check that aggregate evidence belongs to the active layer and matches the protocol."""

from functools import lru_cache
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.civic import routes
from backend.snapshot import Snapshot
from geomind.ingestion.civic import RECEIPT
from geomind.io import checksum, fingerprint, read_json, write_json
from scripts.location_scale import run

BUNDLE = Path("data/sample/nyc")
REPORT = Path("reports/location-scale.json")


@lru_cache(maxsize=1)
def data() -> Snapshot:
    return Snapshot(BUNDLE)


def client(path: Path) -> TestClient:
    app = FastAPI()
    app.include_router(routes(data(), path))
    return TestClient(app)


def test_current_location_report_and_recoverable_missing_evidence(tmp_path):
    evidence = tmp_path / "report.json"
    with client(evidence) as http:
        assert http.get("/map/civic/scale-study").status_code == 503
        assert http.get("/map/civic").is_success
        original = read_json(REPORT)
        write_json(evidence, original)
        response = http.get("/map/civic/scale-study")
        assert response.is_success and response.json() == original
        for name, sha in original["code_sha256"].items():
            assert checksum(Path(name)) == sha
        assert original["june"]["9"]["training_reports"] == 20818
        assert original["coverage"]["2024-06"]["included"] == 7493
        assert original["choice"] == 9
        assert original["primary"]["high"] < 0
        assert original["june"]["10"]["vs_7"]["low"] > 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        (("id",), "altered"),
        (("dataset",), "wrong dataset"),
        (("civic",), "0000000000000000"),
        (("source_sha256", "2024-03"), "9" * 64),
        (("coverage", "2024-01", "included"), 9),
        (("choice",), 8),
        (("calendar", "train"), [1, 2, 3, 4]),
        (("june", "10", "vs_7", "delta_nats"), -1.0),
        (("june", "8", "gain_over_uniform_nats"), 2.0),
        (("sensitivity", 0, "training_end_month"), 2),
        (("sensitivity", 3, "june", "9", "training_reports"), 999),
        (("primary_by_day", 0, "sum_delta"), 2.0),
        (("primary_by_day", 0, "events"), 500),
        (("resampling", "block_days"), 1),
    ],
)
def test_reject_modified_evidence_even_with_new_fingerprint(tmp_path, field, value):
    path = tmp_path / "bad.json"
    raw = read_json(REPORT)
    node = raw
    for k in field[:-1]:
        node = node[k]
    node[field[-1]] = value
    if field != ("id",):
        raw["id"] = fingerprint({k: v for k, v in raw.items() if k != "id"})
    write_json(path, raw)
    with client(path) as http:
        response = http.get("/map/civic/scale-study")
        assert response.status_code == 503 and str(path) not in response.text


@pytest.mark.real
@pytest.mark.skipif(
    not (Path("data/civic") / RECEIPT).is_file(), reason="Local city extracts required"
)
def test_reproduce_location_scale_training_and_holdout():
    assert run(Path("data"), BUNDLE) == read_json(REPORT)
