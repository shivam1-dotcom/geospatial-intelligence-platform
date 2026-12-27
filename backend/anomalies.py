"""Closed-interval reviews. Responses depend only on verified historical releases."""

from collections.abc import Callable
from datetime import date
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Literal

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from backend.snapshot import Snapshot
from geomind.anomalies import investigate, release
from geomind.io import read_json, verify_bundle

LayerKey = Literal["june", "july", "travel", "pm25", "precip_mm"]


LayerLoader = Callable[[], dict[str, release.Layer]]


def catalog(root: Path, data: Snapshot, traffic: Path, environment: Path) -> LayerLoader:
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

    def read() -> dict[str, release.Layer]:
        with lock:
            return archive()

    return read


def routes(
    root: Path,
    data: Snapshot,
    traffic: Path,
    environment: Path,
    *,
    loader: LayerLoader | None = None,
) -> APIRouter:
    api = APIRouter(prefix="/anomalies", tags=["Anomaly review"])
    lock = Lock()
    get = loader or catalog(root, data, traffic, environment)

    def load() -> dict[str, release.Layer]:
        try:
            return get()
        except (OSError, KeyError, TypeError, IndexError, ValueError, OverflowError) as exc:
            raise HTTPException(
                503, "Incompatible anomaly release. Check the source and review manifests."
            ) from exc

    def select(key: str) -> release.Layer:
        if key not in (layers := load()):
            raise HTTPException(404, "This review period is unavailable in the installed data")
        return layers[key]

    @lru_cache(maxsize=1)
    def flags() -> tuple[dict, np.ndarray, np.ndarray] | None:
        # Overview only reads the June flags and ensemble ranks.
        path = root / "demand"
        if not (path / "manifest.json").exists():
            return None
        meta = verify_bundle(path, ("signals.npz", "ranks.npz"))
        if meta["source"]["dataset"] != data.meta["dataset"]:
            return None
        with np.load(path / "signals.npz", allow_pickle=False) as s:
            signs = s["direction"]
        with np.load(path / "ranks.npz", allow_pickle=False) as ranks:
            tails = ranks["ensemble"]
        if (
            meta["source"]["zone_ids"] != data.ids
            or meta["start"] != data.stamp(meta["first"])
            or meta["first"] != data.meta["test_start"]
            or meta["stop"] != len(data.pickups)
            or signs.shape != data.pickups[meta["first"] :].shape
            or tails.shape != signs.shape
        ):
            raise ValueError("Incompatible review series")
        return meta, signs, tails

    @api.get("/recent")
    def recent(issue: int = Query(ge=0)) -> dict:
        """Ensemble reviews from up to four closed quarters with the forecast reporting lag."""
        data.check(issue, 15)
        lag = int(data.meta["period"]["availability_lag_bins"])
        start = data.meta["test_start"]
        end = issue - lag
        if end <= start:
            return {"available": False}
        try:
            with lock:
                x = flags()
        except (OSError, KeyError, TypeError, ValueError, IndexError, OverflowError) as exc:
            raise HTTPException(503, "Incompatible pickup review archive") from exc
        if not x:
            return {"available": False}
        meta, signs, tails = x
        first = max(start, end - 4)
        a, b = first - start, end - start
        row, col = np.nonzero(signs[a:b])
        den = meta["denominators"][meta["methods"].index("ensemble")]
        items = []
        for t, j in zip(row + a, col, strict=True):
            items.append(
                {
                    "site": str(data.ids[j]),
                    "time": data.stamp(start + int(t)),
                    "index": int(t),
                    "direction": int(signs[t, j]),
                    "severity": investigate.rarity(float(tails[t, j]) / den),
                }
            )
        items.sort(key=lambda v: (v["severity"], v["index"]), reverse=True)
        return {
            "available": True,
            "release": meta["id"],
            "lag": lag,
            "issue": data.stamp(issue),
            "from": data.stamp(first),
            "through": data.stamp(end),
            "intervals": end - first,
            "items": items,
        }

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
