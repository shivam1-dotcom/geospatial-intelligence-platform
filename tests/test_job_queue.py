"""Shared queue conformance tests. The integration variant uses an actual Redis server."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from backend.jobs import queue
from backend.jobs.artifacts import Artifacts
from backend.jobs.queue import Conflict, Queue, RedisStore, Result, SQLiteStore


@pytest.fixture(params=["sqlite", "redis"])
def jobs(request, tmp_path):
    if request.param == "redis":
        if not os.getenv("GEOMIND_TEST_REDIS"):
            pytest.skip("Requires a local Redis test process")
        store = RedisStore(os.environ["GEOMIND_TEST_REDIS"], "test" + uuid4().hex)
    else:
        store = SQLiteStore(tmp_path / "jobs.sqlite")
    return Queue(store, 15)


def launch(q: Queue, index: int = 14):
    return q.submit("forecast", "test", {"index": index, "flags": {"a": 1, "b": False}})


def test_idempotent_submit_claim_and_cancel(jobs):
    with ThreadPoolExecutor(4) as pool:
        tasks = list(pool.map(lambda _: launch(jobs), range(8)))
        claims = list(pool.map(lambda _: jobs.claim(), range(8)))
    assert len({t.id for t in tasks}) == 1
    assert sum(x is not None for x in claims) == 1
    job = next(x for x in claims if x is not None)
    assert job.attempts == 1 and job.status == "running"
    assert "payload" not in job.summary().model_dump()
    assert jobs.control(job.id, "cancel").status == "cancelled"
    assert jobs.claim() is None
    with pytest.raises(Conflict):
        jobs.finish(job, Result(sha256="a" * 64, bytes=2))
    assert launch(jobs).status == "cancelled"
    assert jobs.control(job.id, "retry").attempts == 0
    assert jobs.finish(jobs.claim(), Result(sha256="b" * 64, bytes=1)).status == "succeeded"
    with pytest.raises(Conflict):
        jobs.control(job.id, "retry")
    assert jobs.claim() is None
    with pytest.raises(KeyError):
        jobs.get("../x")


def test_recovered_leases_and_attempt_limit(jobs, monkeypatch):
    now = 0.0
    monkeypatch.setattr(queue, "timestamp", lambda: now)
    job = launch(jobs)
    old = jobs.claim()
    now += 16
    recovered = jobs.claim()
    assert old.id == recovered.id and old.revision != recovered.revision
    with pytest.raises(Conflict):
        jobs.finish(old, None)
    jobs.finish(recovered, None, "temporary", transient=True)
    assert jobs.claim() is None
    now += 5
    assert jobs.claim().attempts == 3
    now += 16
    assert jobs.claim() is None
    assert jobs.get(job.id).status == "failed"
    jobs.control(job.id, "retry")
    permanent = jobs.finish(jobs.claim(), None, "rejected")
    assert permanent.status == "failed" and permanent.attempts == 1


def test_recency_and_distinct_requests(jobs, monkeypatch):
    moments = iter((0.0, 2.0))
    monkeypatch.setattr(queue, "timestamp", lambda: next(moments))
    old = launch(jobs, 2)
    new = launch(jobs, 3)
    assert old.id != new.id
    assert [t.id for t in jobs.store.recent(0, 2)] == [new.id, old.id]
    assert jobs.store.recent(1, 1)[0].id == old.id
    assert not jobs.store.recent(2, 1)


def test_content_verification(tmp_path):
    store = Artifacts(tmp_path)
    ref = store.put({"trips": 12})
    assert json.loads(store.get(ref)) == {"trips": 12}
    path = tmp_path / "jobs" / (ref.sha256 + ".json")
    path.write_bytes(b'{"trips":10}')
    with pytest.raises(ValueError, match="integrity"):
        store.get(ref)
    with pytest.raises(ValueError):
        store.put({"invalid": float("nan")})
