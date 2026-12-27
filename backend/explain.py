"""Reconstruct one issue from released features and prove agreement before display."""

import threading
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from backend.snapshot import Snapshot
from geomind.config import NY, Study

if TYPE_CHECKING:
    from geomind.forecasting.features import Features
    from geomind.interpretation import Native

ROOT = Path(__file__).resolve().parents[1]


def replay_features(data: Snapshot) -> "Features":
    import geopandas as gpd
    import pandas as pd

    from geomind.forecasting.features import Features
    from geomind.geospatial.zones import NY_METRIC
    from geomind.lake.panel import Panel

    if not data.precise:
        raise ValueError("Local contributions need full analytical zone geometry")
    history = Study.model_validate(data.meta["period"])
    times = pd.date_range(data.first, periods=len(data.pickups), freq="15min").tz_convert(NY)
    frame = gpd.GeoDataFrame({"zone_id": data.ids}, geometry=data.geometries, crs=4326).to_crs(
        NY_METRIC
    )
    anchors = gpd.GeoSeries(gpd.points_from_xy(*data.anchors.T), crs=4326).to_crs(NY_METRIC)
    frame["x_m"], frame["y_m"] = anchors.x, anchors.y
    frame["area_km2"] = frame.area / 1e6
    source = Panel(times, frame, data.pickups, data.arrivals, history, data.meta["dataset"])
    return Features(source)


class Explainer:
    def __init__(
        self,
        data: Snapshot,
        models: Path = ROOT / "models/nyc",
        receipt: Path = ROOT / "reports/forecast-run.json",
    ):
        self.data = data
        self.models = models
        self.receipt = receipt
        self.design = lru_cache(maxsize=1)(lambda: replay_features(data))
        self.native = lru_cache(maxsize=9)(self._load)
        self._lock = threading.Lock()

    def _load(self, name: str, horizon: int) -> "Native":
        from geomind.interpretation import load_native

        book = self.data.forecasts.info
        if not book:
            raise ValueError("A published model study is required")
        return load_native(self.models, self.receipt, book, name, horizon)

    def explain(self, index: int, horizon: int, zone_id: int, model: str | None = None) -> dict:
        from geomind.interpretation import LABELS, NATIVE

        d = self.data
        d.check(index, horizon)
        j = d.keys([zone_id])[0]
        name = d.forecasts.resolve(index, horizon, model)
        if name not in NATIVE or not name or not d.forecasts.info:
            raise ValueError("Select LightGBM, Poisson GLM or XGBoost during the held-out period")
        if not self._lock.acquire(timeout=5):
            raise TimeoutError("Explanation engine busy")
        try:
            native = self.native(name, horizon)
            f = self.design()
            row = f.design(np.array([index]), np.array([j]), horizon)
            output = native.contributions(row)
            point, lower, upper = d.forecasts.at(index, horizon, name)
            verification = output.check(point[j : j + 1])
        finally:
            self._lock.release()
        terms: list[dict[str, str | float]] = [
            {
                "feature": feature,
                "label": LABELS[feature],
                "value": float(row[feature].iloc[0]) or 0.0,
                "log_contribution": float(weight) or 0.0,
            }
            for feature, weight in zip(output.features, output.weights[0], strict=True)
        ]
        terms.sort(key=lambda r: abs(float(r["log_contribution"])), reverse=True)
        return {
            "index": index,
            "issue": d.stamp(index),
            "through": d.stamp(index - f.lag),
            "horizon": horizon,
            "zone_id": zone_id,
            "zone": d.zones[j]["name"],
            "model": name,
            "dataset": d.meta["dataset"],
            "run": native.run,
            "artifact_sha256": native.sha256,
            "estimate": float(point[j]),
            "lower": float(lower[j]),
            "upper": float(upper[j]),
            "week": float(d.forecasts.matrix(horizon, "week")[index - d.forecasts.start, j]),
            "method": output.method,
            "base_log_mean": float(output.base[0]),
            "log_mean": float(output.log_mean[0]),
            "baseline": float(np.exp(output.base[0])),
            "terms": terms,
            "verification": verification,
            "notice": "Add the terms to the base on the log scale, then exponentiate. Correlated inputs can share credit. These terms describe the model and cannot establish a cause.",
        }


def routes(service: Explainer) -> APIRouter:
    api = APIRouter(prefix="/forecast", tags=["Forecast"])

    @api.get("/explain")
    def explain(
        index: int = Query(ge=0),
        zone_id: int = Query(ge=1, le=263),
        horizon: int = 60,
        model: str | None = Query(None, max_length=20),
    ) -> dict:
        """Signed local contributions. Every estimate is checked against the replay archive."""
        try:
            return service.explain(index, horizon, zone_id, model)
        except (OSError, ImportError, KeyError, TimeoutError) as exc:
            raise HTTPException(
                503, "Model weights or runtime unavailable. XGBoost needs the research extra."
            ) from exc

    return api
