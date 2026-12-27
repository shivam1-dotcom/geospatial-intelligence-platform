"""Closed-interval reviews. Responses depend only on verified historical releases."""

from datetime import date
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from backend.snapshot import Snapshot
from geomind.anomalies import investigate, release
from geomind.io import read_json

LayerKey = Literal["june", "july", "travel", "pm25", "precip_mm"]


def routes(root: Path, data: Snapshot, traffic: Path, environment: Path) -> APIRouter:
    api = APIRouter(prefix="/anomalies", tags=["Anomaly review"])
    lock = Lock()

    @lru_cache(maxsize=1)
    def archive() -> dict[str, release.Layer]:
        layers = {}
        june = root / "demand"
        if (june / "manifest.json").is_file():
            meta = read_json(june / "manifest.json")
            if meta["source"]["dataset"] == data.meta["dataset"]:
                layers["june"] = release.june(
                    june, data.meta["dataset"], data.zones, data.pickups, data.stamp(meta["first"])
                )
                later = root / "later"
                if (later / "manifest.json").is_file():
                    layers["july"] = release.july(
                        later, data.meta["dataset"], data.zones, layers["june"].release
                    )
        if (root / "sensors" / "manifest.json").is_file():
            layers.update(release.monitors(root / "sensors", traffic, environment))
        return layers

    def load() -> dict[str, release.Layer]:
        try:
            with lock:
                return archive()
        except (OSError, KeyError, TypeError, IndexError, ValueError, OverflowError) as exc:
            raise HTTPException(
                503, "Incompatible anomaly release. Check the source and review manifests."
            ) from exc

    def select(key: str) -> release.Layer:
        if key not in (layers := load()):
            raise HTTPException(404, "This review period is unavailable in the installed data")
        return layers[key]

    @api.get("/context")
    def context() -> dict:
        """Available locations, dates, methods, activity and historical calibration windows."""
        layers = load()
        return {
            "available": bool(layers),
            "layers": [v.context() for v in layers.values()],
            "notice": "Historical review candidates. Rarity scores do not confirm incidents.",
        }

    @api.get("")
    def queue(
        layer: LayerKey,
        method: str | None = Query(None, max_length=24),
        kind: investigate.Kind = "reviews",
        site: str | None = Query(None, min_length=1, max_length=40),
        start: date | None = None,
        end: date | None = None,
        order: investigate.Order = "rare",
        offset: int = Query(0, ge=0),
        limit: int = Query(12, ge=1, le=200),
    ) -> dict:
        """Page through review candidates or unscored cells. Dates are inclusive and local."""
        return investigate.queue(
            select(layer), method, kind, site, start, end, order, offset, limit
        )

    @api.get("/detail")
    def detail(
        layer: LayerKey,
        site: str = Query(min_length=1, max_length=40),
        index: int = Query(ge=0),
        method: str | None = Query(None, max_length=24),
    ) -> dict:
        """Compare the same reading across methods, locations and nearby historical intervals."""
        return investigate.detail(select(layer), index, site, method)

    return api
