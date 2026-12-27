"""Exercise release validation without installing the Airflow scheduler in the app."""

import json
from pathlib import Path

import pytest

from pipelines.airflow.dags.geomind_release import audit

NYC = Path("data/sample/nyc")


def test_receipt_is_stable_and_separate_from_publication(tmp_path):
    inventory = audit.inventory(NYC)
    calendar = audit.verify_counts(NYC)
    metrics = audit.verify_predictions(NYC)
    assert inventory["dataset"] == calendar["dataset"] == metrics["dataset"]
    assert metrics["scored_values"] == 18168829
    assert len(metrics["evaluations"]) == 24
    proof = audit.attest(NYC, tmp_path, inventory, calendar, metrics)
    assert audit.attest(NYC, tmp_path, inventory, calendar, metrics) == proof
    assert audit.sha(tmp_path / (proof["release"] + ".json")) == proof["sha256"]
    with pytest.raises(ValueError, match="changed"):
        audit.attest(NYC, tmp_path, inventory | {"release": "other"}, calendar, metrics)


def test_inconsistent_archive_stops_before_scoring(tmp_path):
    m = audit.read(NYC / "snapshot.json")
    f = audit.read(NYC / "forecast.json")
    (tmp_path / "snapshot.json").write_text(json.dumps(m))
    (tmp_path / "forecast.json").write_text(json.dumps(f | {"dataset": "different"}))
    with pytest.raises(ValueError, match="Mismatched"):
        audit.inventory(tmp_path)
    (tmp_path / "forecast.json").write_text(json.dumps(f))
    (tmp_path / "snapshot.json").write_text(
        json.dumps(m | {"files": {"../outside": "bad", **m["files"]}})
    )
    with pytest.raises(ValueError, match="path mismatch"):
        audit.inventory(tmp_path)


def test_score_and_cutoff_drift(monkeypatch):
    read = audit.read

    def changed(path):
        item = read(path)
        if path.name == "forecast.json":
            item["horizons"]["15"]["test"]["lightgbm"]["mae"] += 0.1
        return item

    monkeypatch.setattr(audit, "read", changed)
    with pytest.raises(ValueError, match="Prediction replay failed"):
        audit.verify_predictions(NYC)
    monkeypatch.setattr(audit, "read", lambda path: read(path) | {"test_start": 10})
    with pytest.raises(ValueError, match="timeline"):
        audit.verify_counts(NYC)


def test_manual_rebuild_requires_separate_stage(tmp_path, monkeypatch):
    monkeypatch.setenv("GEOMIND_ROOT", str(tmp_path))
    monkeypatch.delenv("GEOMIND_REBUILD", raising=False)
    monkeypatch.delenv("GEOMIND_RELEASE_DIR", raising=False)
    assert audit.build() == {"mode": "verify"}
    monkeypatch.setenv("GEOMIND_REBUILD", "full")
    with pytest.raises(ValueError, match="staging"):
        audit.build()
    monkeypatch.setenv("GEOMIND_RELEASE_DIR", "runs/builds/../../data/sample/nyc")
    with pytest.raises(ValueError, match="staging"):
        audit.build()
    monkeypatch.setenv("GEOMIND_RELEASE_DIR", "runs/builds/trial")
    monkeypatch.setenv("GEOMIND_EXECUTABLE", "not an executable")
    with pytest.raises(ValueError, match="installed"):
        audit.build()


def test_scheduler_has_no_writes_to_source_by_default(monkeypatch):
    monkeypatch.delenv("GEOMIND_ROOT", raising=False)
    monkeypatch.delenv("GEOMIND_RELEASE_DIR", raising=False)
    assert audit.directory() == NYC.resolve()
