import hashlib
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api import create_app
from backend.cache import FrameCache
from backend.core import Access


def test_cache_is_bounded_under_evictions_and_parallel_reads():
    cache = FrameCache(lambda k: (bytes([k[0]]) * k[1], False), capacity=3, byte_limit=15)
    assert cache.get((1, 6, None))[1] == "MISS"
    assert cache.get((2, 6, None))[1] == "MISS"
    assert cache.get((1, 6, None))[1] == "HIT"
    cache.get((3, 6, None))
    assert (2, 6, None) not in cache.cache
    with ThreadPoolExecutor(8) as pool:
        values = list(pool.map(cache.get, [(i % 8, 2, None) for i in range(100)]))
    assert [v.body[0] for v, _ in values] == [i % 8 for i in range(100)]
    assert cache.bytes == 6 and len(cache.cache) == 3
    assert cache.get((8, 30, None))[1] == "MISS"
    assert cache.get((8, 30, None))[1] == "MISS"
    assert cache.bytes == 6


def test_immutable_cache_stays_behind_access_checks_and_model_validation():
    key = "offline-test-reader-only"
    with TestClient(create_app(access=Access(viewer_key=SecretStr(key)))) as api:
        i = api.app.state.data.meta["test_start"]
        headers = {"Authorization": "Bearer " + key}
        path = f"/api/v1/mobility/statistics?index={i}&horizon=15"
        fresh = api.get(path, headers=headers)
        assert fresh.headers["x-geomind-cache"] == "MISS"
        tag = fresh.headers["etag"]
        assert tag == '"' + hashlib.sha256(fresh.content).hexdigest() + '"'
        assert "authorization" in {s.strip().lower() for s in fresh.headers["vary"].split(",")}
        assert api.get(path, headers={"If-None-Match": tag}).status_code == 401
        valid = api.get(path, headers=headers | {"If-None-Match": '"other", W/' + tag})
        assert valid.status_code == 304 and valid.content == b""
        assert valid.headers["x-geomind-cache"] == "HIT"
        for name in ["demand", "uncertainty"]:
            res = api.get(path.replace("mobility/statistics", "forecast/" + name), headers=headers)
            assert res.content == fresh.content and res.headers["x-geomind-cache"] == "HIT"
        alternate = api.get(path + "&model=week", headers=headers)
        assert (
            alternate.json()["model"] == "week" and alternate.headers["x-geomind-cache"] == "MISS"
        )
        assert api.get(path + "&model=unknown", headers=headers).status_code == 422
        assert api.get("/api/v1/mobility/statistics?index=1", headers=headers).status_code == 200
        assert (
            api.get(
                "/api/v1/forecast/demand?index=1", headers=headers | {"If-None-Match": "*"}
            ).status_code
            == 404
        )
        assert len(api.app.state.frames.cache) == 3


def test_different_snapshots_get_independent_payloads():
    key = (10, 60, None)
    first = FrameCache(lambda _: (b'{"x":2}', False))
    next_version = FrameCache(lambda _: (b'{"x":4}', False))
    initial, _ = first.get(key)
    updated, outcome = next_version.get(key)
    assert outcome == "MISS" and initial.etag != updated.etag
    assert first.get(key) == (initial, "HIT")
