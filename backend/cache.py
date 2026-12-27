"""Process-local, snapshot-scoped response cache for immutable historical frames."""

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from threading import Lock

from fastapi import HTTPException, Request, Response
from prometheus_client import Counter

HITS = Counter("geomind_frame_cache", "Immutable frame cache lookups", ["outcome"])
type Key = tuple[int, int, str | None]


@dataclass(frozen=True, slots=True)
class Entry:
    body: bytes
    has_forecast: bool
    etag: str


class FrameCache:
    """Bound stored payload bytes and key count. Work outside the lock on misses."""

    def __init__(
        self,
        loader: Callable[[Key], tuple[bytes, bool]],
        capacity: int = 256,
        byte_limit: int = 4 * 1024 * 1024,
    ):
        self.loader = loader
        self.capacity = capacity
        self.limit = byte_limit
        self.lock = Lock()
        self.cache: OrderedDict[Key, Entry] = OrderedDict()
        self.bytes = 0

    def get(self, key: Key) -> tuple[Entry, str]:
        with self.lock:
            entry = self.cache.get(key)
            if entry:
                self.cache.move_to_end(key)
                return entry, "HIT"
        body, has_forecast = self.loader(key)
        entry = Entry(body, has_forecast, '"' + sha256(body).hexdigest() + '"')
        if len(body) <= self.limit and self.capacity > 0:
            with self.lock:
                if key not in self.cache:
                    self.cache[key] = entry
                    self.bytes += len(body)
                    while self.bytes > self.limit or len(self.cache) > self.capacity:
                        _, old = self.cache.popitem(last=False)
                        self.bytes -= len(old.body)
        return entry, "MISS"

    def response(self, request: Request, key: Key, require_forecast: bool = False) -> Response:
        entry, outcome = self.get(key)
        HITS.labels(outcome).inc()
        if require_forecast and not entry.has_forecast:
            raise HTTPException(
                404, "No held-out forecast for this issue. Use the published test period."
            )
        headers = {
            "Cache-Control": "private, no-cache",
            "Vary": "Authorization",
            "ETag": entry.etag,
            "X-GeoMind-Cache": outcome,
        }
        # GET conditional validation uses the weak comparison rule.
        tags = request.headers.get("if-none-match", "").split(",")
        if any(tag.strip().removeprefix("W/") in ("*", entry.etag) for tag in tags):
            return Response(status_code=304, headers=headers)
        return Response(entry.body, media_type="application/json", headers=headers)
