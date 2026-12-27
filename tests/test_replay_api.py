"""Read-only browser playback, authorization and per-connection clock semantics."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from starlette.websockets import WebSocketDisconnect

from backend.api import create_app
from backend.core import Access
from geomind.streaming.clock import Clock, Command

TOKEN = "viewer-for-replay-testing-only"
RESOURCE = "/api/v1/replay"
WS = RESOURCE + "/ws"
START = 16220


@pytest.fixture(scope="module")
def client():
    with TestClient(
        create_app(access=Access(viewer_key=SecretStr(TOKEN), requests_minute=1000))
    ) as c:
        yield c


def test_clock_transition_speed_and_end():
    c = Clock(96, 2, 0)
    c.advance(2, Command(playing=True, speed=10))
    assert c.wait(3) == 89
    c.advance(32, Command(speed=360))
    assert c.index == 2 and c.elapsed_s == 300 and c.wait(32) == pytest.approx(600 / 360)
    c.advance(34, Command(playing=False))
    assert (c.index, c.elapsed_s) == (3, 120)
    c.advance(234, Command(playing=True, speed=1))
    assert c.wait(234) == 780
    c.advance(237, Command(index=50, elapsed_s=500))
    assert c.index == 50 and c.elapsed_s == 500
    c.advance(238, Command(speed=60))
    assert c.elapsed_s == 501
    c.advance(10000)
    assert c.index == 95 and not c.playing and c.elapsed_s == 0
    with pytest.raises(ValueError, match="backwards"):
        c.advance(9999)
    for invalid in [
        {"index": True},
        {"speed": True},
        {"elapsed_s": -5},
        {"elapsed_s": 10},
        {"index": None},
        {"horizon": 45},
        {"seek": 0},
        {"speed": "60"},
    ]:
        with pytest.raises(ValidationError):
            Command.model_validate(invalid)


def test_http_is_issue_time_only(client: TestClient):
    assert client.get(RESOURCE + "/context").status_code == 401
    assert client.get(RESOURCE + "/context", headers={"Authorization": TOKEN}).status_code == 401
    headers = {"Authorization": "Bearer " + TOKEN}
    context = client.get(RESOURCE + "/context", headers=headers).json()
    assert context["historical"] and context["shuttle"]["simulated"]
    result = client.get(
        RESOURCE + f"/frame?index={START}&horizon=30&model=xgboost", headers=headers
    )
    assert result.is_success, result.text
    f = result.json()
    assert "actual" not in f and f["forecast"]["horizon"] == 30
    assert f["forecast"]["model"] == "xgboost" and f["vehicle"]["simulated"]
    assert len(f["released"]["pickups"]) == 263
    for q in ["index=999999", "index=-2", "index=1&model=unsupported", "index=1&horizon=40"]:
        assert client.get(RESOURCE + "/frame?" + q, headers=headers).status_code == 422


def test_clock_runs_and_sessions_are_independent(client: TestClient):
    with (
        client.websocket_connect(WS, headers={"Origin": "http://testserver"}) as a,
        client.websocket_connect(WS) as b,
    ):
        a.send_json(
            {"index": START, "token": TOKEN, "playing": True, "elapsed_s": 880, "speed": 360}
        )
        assert a.receive_json()["frame"]["index"] == START
        next_frame = a.receive_json()
        assert next_frame["frame"]["index"] == START + 1 and next_frame["serial"] == 1
        a.send_json({"playing": False})
        paused = a.receive_json()
        assert not paused["playing"]
        b.send_json({"index": 0, "token": TOKEN})
        first = b.receive_json()
        assert not first["playing"] and first["frame"]["released"] is None
        a.send_json({"speed": 10, "model": "stgcn", "horizon": 60})
        still = a.receive_json()
        assert still["elapsed_s"] == paused["elapsed_s"] and still["frame"]["index"] == START + 1
        assert still["speed"] == 10 and still["frame"]["forecast"]["model"] == "stgcn"
        a.send_json({"model": None, "playing": True})
        assert a.receive_json()["frame"]["forecast"]["model"] == "lightgbm"
        b.send_json({"index": 1})
        assert b.receive_json()["frame"]["index"] == 1
        a.send_json({"index": 17467, "playing": True})
        end = a.receive_json()
        assert not end["playing"] and end["frame"]["forecast"] is None
    with client.websocket_connect(WS) as a:
        a.send_json(
            {"token": TOKEN, "index": paused["frame"]["index"], "elapsed_s": paused["elapsed_s"]}
        )
        assert a.receive_json()["frame"] == paused["frame"]


def test_no_data_before_access_origin_or_validation(client: TestClient):
    for target, headers in [
        (WS, {"Origin": "https://example.org"}),
        (WS, {"Origin": "null"}),
        (WS + "?token=example", {}),
    ]:
        with (
            pytest.raises(WebSocketDisconnect) as err,
            client.websocket_connect(target, headers=headers),
        ):
            pytest.fail("rejected connection opened")
        assert err.value.code == 1008
    with client.websocket_connect(WS) as channel, pytest.raises(WebSocketDisconnect) as err:
        channel.send_json({"token": "incorrect"})
        channel.receive_json()
    assert err.value.code == 4401
    for command in [
        {"playing": 1},
        {"speed": 0},
        {"index": 10000000},
        {"token": "later"},
        {},
        {"model": "unknown"},
    ]:
        with client.websocket_connect(WS) as channel, pytest.raises(WebSocketDisconnect) as err:
            channel.send_json({"token": TOKEN})
            assert channel.receive_json()["frame"]
            channel.send_json(command)
            channel.receive_json()
        assert err.value.code == 1008
    with client.websocket_connect(WS) as channel, pytest.raises(WebSocketDisconnect) as err:
        channel.send_text("a" * 4097)
        channel.receive_json()
    assert err.value.code == 1008


def test_socket_quota(monkeypatch, tmp_path: Path):
    # No heavy ancillary releases are needed to test quota behavior.
    for kind in ("ANOMALIES", "ENVIRONMENT", "STREETS", "TRAFFIC"):
        monkeypatch.setenv("GEOMIND_" + kind, str(tmp_path))
    with (
        TestClient(create_app(access=Access(requests_minute=1))) as c,
        c.websocket_connect(WS) as channel,
    ):
        channel.send_json({})
        assert channel.receive_json()["frame"]["vehicle"] is None
        with pytest.raises(WebSocketDisconnect) as err:
            channel.send_json({"playing": True})
            channel.receive_json()
        assert err.value.code == 4429
