"""Read-only issue-time replay with a separate historical clock for every connection."""

import asyncio
from collections import Counter, deque
from collections.abc import Callable
from functools import lru_cache
from threading import Lock
from time import monotonic
from typing import cast
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from prometheus_client import Counter as Metric
from prometheus_client import Gauge
from pydantic import ValidationError

from backend.core import Access
from geomind.streaming.archive import Archive, Frame, Horizon
from geomind.streaming.clock import Clock, Command, Open

CONNECTED = Gauge("geomind_replay_connections", "Connected historical replay sessions")
FRAMES = Metric("geomind_replay_frames", "Issue-time frames sent to authenticated connections")


def allowed(ws: WebSocket) -> bool:
    origin = ws.headers.get("origin")
    if not origin:
        # Non-browser clients still have to authenticate in their first message.
        return True
    if origin in {"http://127.0.0.1:3000", "http://localhost:3000"}:
        return ws.url.hostname in {"127.0.0.1", "localhost"}
    try:
        parts = urlsplit(origin)
        return bool(
            parts.scheme in ({"https"} if ws.url.scheme == "wss" else {"http", "https"})
            and parts.netloc.lower() == ws.headers.get("host", "").lower()
            and parts.hostname
            and not (
                parts.username or parts.password or parts.path or parts.query or parts.fragment
            )
        )
    except ValueError:
        return False


async def receive(ws: WebSocket, timeout: float) -> str:
    async with asyncio.timeout(timeout):
        packet = await ws.receive()
    if packet["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(packet.get("code", 1000))
    text = packet.get("text")
    if not isinstance(text, str) or not 1 <= len(text.encode("utf8")) <= 4096:
        raise ValueError("Require one short JSON command")
    return text


def routes(factory: Callable[[], Archive], access: Access) -> APIRouter:
    api = APIRouter(prefix="/replay", tags=["Replay"])
    gate = Lock()
    load_gate = Lock()
    cached = lru_cache(maxsize=1)(factory)
    clients: Counter[str] = Counter()

    def archive() -> Archive:
        try:
            with load_gate:
                return cached()
        except (ValueError, OSError, KeyError) as exc:
            raise HTTPException(
                503, "Historical releases failed verification. Check the deployed archives."
            ) from exc

    @api.get("/context")
    def context() -> dict:
        """Clock range, releases and the geometry of the simulated vehicle and sensors."""
        return archive().context()

    @api.get("/frame", response_model=Frame)
    def frame(
        index: int = Query(ge=0),
        horizon: int = Query(15, json_schema_extra={"enum": [15, 30, 60]}),
        model: str | None = Query(None, max_length=64),
    ) -> Frame:
        """A single historical issue. The last visible pickup bin starts 30 minutes earlier."""
        if horizon not in (15, 30, 60):
            raise ValueError("Choose a horizon of 15, 30 or 60 minutes")
        return archive().frame(index, cast(Horizon, horizon), model)

    @api.websocket("/ws")
    async def stream(ws: WebSocket) -> None:
        host = ws.client.host if ws.client else "unknown"
        if not allowed(ws) or ws.query_params:
            await ws.close(code=1008)
            return
        with gate:
            busy = clients[host] >= 6 or clients.total() >= 32
            if not busy:
                clients[host] += 1
        if busy:
            await ws.close(code=1013)
            return
        try:
            await ws.accept()
            first = Open.model_validate_json(await receive(ws, 10))
            token = first.token.get_secret_value() if first.token else ""
            if access.role_for(token) is None:
                await ws.close(code=4401, reason="Access key required")
                return
            del token
            data = await run_in_threadpool(archive)
            clock = Clock(len(data.data.pickups), data.data.meta["default_index"], monotonic())
            clock.advance(monotonic(), first)
            del first
            with CONNECTED.track_inprogress():
                await playback(ws, data, clock, min(access.requests_minute, 120))
        except WebSocketDisconnect:
            pass
        except (ValueError, ValidationError):
            await ws.close(code=1008, reason="Invalid command or unsupported selection")
        except TimeoutError:
            await ws.close(code=1001, reason="Replay session timed out")
        except HTTPException:
            await ws.close(code=1011, reason="Archive unavailable")
        finally:
            with gate:
                clients[host] -= 1
                if not clients[host]:
                    del clients[host]

    return api


async def playback(ws: WebSocket, archive: Archive, clock: Clock, limit: int) -> None:
    recent: deque[float] = deque([monotonic()])
    serial = 0
    while True:
        item = await run_in_threadpool(archive.frame, clock.index, clock.horizon, clock.model)
        async with asyncio.timeout(10):
            await ws.send_json(
                dict(
                    frame=item.model_dump(mode="json"),
                    serial=serial,
                    playing=clock.playing,
                    speed=clock.speed,
                    elapsed_s=clock.elapsed_s,
                    horizon=clock.horizon,
                    model=clock.model,
                )
            )
        FRAMES.inc()
        serial += 1
        try:
            raw = await receive(ws, clock.wait(monotonic()))
        except TimeoutError:
            if not clock.playing:
                raise
            clock.advance(monotonic())
            continue
        now = monotonic()
        while recent and recent[0] <= now - 60:
            recent.popleft()
        if len(recent) >= limit:
            await ws.close(code=4429, reason="Too many replay commands")
            return
        recent.append(now)
        command = Command.model_validate_json(raw)
        if not command.model_fields_set:
            raise ValueError("Empty command")
        clock.advance(now, command)
