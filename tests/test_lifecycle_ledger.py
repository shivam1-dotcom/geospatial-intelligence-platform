"""Validate serving decisions in a local namespace independently of the catalog client."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from geomind.forecasting.features import Features
from geomind.lifecycle import ledger
from geomind.lifecycle.ledger import Ledger
from geomind.lifecycle.package import load_package, location, train_candidate


@pytest.fixture
def registry(panel, tmp_path):
    f = Features(panel)
    store = Ledger(tmp_path)
    versions = []
    for version, rounds in enumerate((80, 120, 19), 1):
        run = train_candidate(tmp_path, f, 60, rounds, 1)
        card, _ = load_package(tmp_path, run["id"])
        receipt = run | dict(
            name="test", version=version, run_id=f"test-{version}", artifact_sha256=card["sha256"]
        )
        store.record(receipt)
        store.record(receipt)
        versions.append(run["id"])
    return store, versions, dict(f=f, minutes=60, actor="test operator", reason="integration test")


def test_change_lifecycle_and_conflict(registry):
    store, (a, b, weak), kw = registry
    assert store.status()["generation"] == 0
    with pytest.raises(ValueError, match="No active"):
        store.targets()
    with pytest.raises(ValueError, match="gates"):
        store.change(weak, action="promote", expected=0, **kw)
    with pytest.raises(ValueError, match="previously"):
        store.change(b, action="rollback", expected=0, **kw)
    first = store.change(a, action="promote", expected=0, **kw)
    assert first["generation"] == 1 and first["previous"] is None
    with pytest.raises(ValueError, match="Stale"):
        store.change(b, action="promote", expected=0, **kw)
    generation, champion, alt = store.targets()
    assert alt and alt["id"] == b
    store.mirrored(generation, champion["version"], alt["version"])
    store.change(b, action="promote", expected=1, **kw)
    with pytest.raises(ValueError, match="Retry"):
        store.mirrored(generation, 1, 2)
    with pytest.raises(ValueError, match="Higher"):
        store.change(a, action="promote", expected=2, **kw)
    assert store.change(a, action="rollback", expected=2, **kw)["previous"] == b
    summary = Ledger(store.home).status()
    assert summary["generation"] == 3 and summary["active"] == a
    assert len(summary["history"]) == 3 and len(summary["aliases"]) == 1
    with pytest.raises(sqlite3.IntegrityError, match="Append only"), store.transaction(True) as db:
        db.execute("DELETE FROM changes")


def test_bad_metadata_and_corruption_are_rejected(registry):
    store, (a, b, _), kw = registry
    receipt = store.status()["versions"][0]
    with pytest.raises(ValueError, match="Unverified"):
        store.record(receipt | {"artifact_sha256": "other"})
    with pytest.raises(ValueError, match="one registered"):
        store.record(receipt | {"name": "other"})
    with pytest.raises(ValueError, match="tracking receipt"):
        store.record(receipt | {"version": 12})
    with pytest.raises(ValueError, match="operator"):
        store.change(b, action="promote", expected=0, **(kw | {"actor": " "}))
    with pytest.raises(ValueError, match="Unregistered"):
        store.change("not-a-version", action="promote", expected=0, **kw)
    store.change(a, action="promote", expected=0, **kw)
    store.change(b, action="promote", expected=1, **kw)
    (location(store.home, a) / "model.txt").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="integrity"):
        store.change(a, action="rollback", expected=2, **kw)
    assert store.status()["active"] == b


def test_concurrent_operators_only_one_commit(registry, monkeypatch):
    store, (a, b, _), kw = registry
    sync = Barrier(2)
    original = ledger.verify

    def synchronized(*args):
        result = original(*args)
        sync.wait(timeout=30)
        return result

    monkeypatch.setattr(ledger, "verify", synchronized)
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [
            pool.submit(store.change, x, action="promote", expected=0, **kw) for x in (a, b)
        ]
    assert sorted(str(op.exception()) for op in attempts) == ["None", "Stale deployment generation"]
    assert store.status()["generation"] == 1
