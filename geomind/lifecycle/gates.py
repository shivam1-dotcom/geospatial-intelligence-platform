"""Selection and interval readiness. No test-period outcomes enter these functions."""

import hashlib
import inspect
import json
import math
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from geomind.config import HORIZONS
from geomind.forecasting import features, metrics
from geomind.forecasting.features import Features, Split
from geomind.forecasting.metrics import EDGES, Intervals, losses
from geomind.geospatial import statistics
from geomind.interpretation import LABELS
from geomind.io import checksum

if TYPE_CHECKING:
    from lightgbm import Booster

POLICY = "nyc-ops-1"
LIMITS = dict(mae_ratio=1.0, rmse_ratio=1.1, coverage=0.88, width_ratio=1.25)


def digest(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def contract(f: Features, minutes: int) -> dict:
    p = f.panel
    study = p.study
    if minutes not in HORIZONS or not f.spatial or f.lag != 1:
        raise ValueError("Use spatial 15, 30 or 60 minute features with one quarter delay")
    days = (study.test - study.calibration).days
    if days < 3:
        raise ValueError("At least three local dates required for readiness")
    boundary = study.test - timedelta(days=days // 3)
    t = p.offset(study.validation)
    frame = f.design(np.array([t]), np.array([0]), minutes)
    if set(frame) != set(LABELS) or any(x != np.dtype("float32") for x in frame.dtypes):
        raise ValueError("Unrecognized feature schema")
    return {
        "dataset": p.dataset,
        "period": study.model_dump(mode="json"),
        "zones": p.zones.zone_id.astype(int).tolist(),
        "horizon": minutes,
        "readiness": boundary.isoformat(),
        "feature_version": features.VERSION,
        "feature_sources": {
            m.__name__: checksum(Path(inspect.getfile(m))) for m in (features, statistics, metrics)
        },
        "schema": [{"name": key, "type": "float32", "label": LABELS[key]} for key in frame.columns],
        "edges": list(EDGES),
        "policy": POLICY,
        "limits": LIMITS.copy(),
    }


def predict(model: "Booster", x: pd.DataFrame, threads: int = 1) -> np.ndarray:
    if list(x.columns) != model.feature_name() or not np.isfinite(x.to_numpy()).all():
        raise ValueError("Feature names, order or values invalid")
    point = np.asarray(model.predict(x, num_threads=threads), dtype=np.float32)
    if point.shape != (len(x),) or not np.isfinite(point).all() or (point < 0).any():
        raise ValueError("Invalid count forecast")
    return point


def score_rows(
    f: Features, model: "Booster", minutes: int, split: Split, threads: int = 1
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Preserve time-major alignment. Missing support blocks a release."""
    first, stop = f.bounds(split, minutes)
    t, z = f.rows(split, minutes)
    if len(t) != (stop - first) * f.N:
        raise ValueError(f"Incomplete {split} support")
    actual = f.target(t, z, f.horizon(minutes))
    point, week = np.empty_like(actual), np.empty_like(actual)
    for start in range(0, len(t), 32768):
        part = slice(start, start + 32768)
        x = f.design(t[part], z[part], minutes)
        week[part] = np.where(x.week < 0, x.lag15 * (minutes // 15), x.week)
        point[part] = predict(model, x, threads)
    return t, actual, point, week


def gates(result: dict) -> dict[str, bool]:
    """Decisions always use the current policy, never a self-declared pass bit."""
    v, r = result["selection"], result["readiness"]
    items = {}
    for stage in (v, r):
        if stage["model"]["n"] != stage["week"]["n"] or stage["model"]["n"] <= 0:
            raise ValueError("Unequal evaluation support")
        for group in ("week", "model"):
            row = stage[group]
            keys = ["mae", "rmse"] + (["mean_width", "coverage"] if stage is r else [])
            if (
                any(not math.isfinite(row[k]) or row[k] < 0 for k in keys)
                or row.get("coverage", 0) > 1
            ):
                raise ValueError("Invalid validation metric")
    for key in ("mae", "rmse"):
        items[key] = v["model"][key] <= LIMITS[key + "_ratio"] * v["week"][key]
    items["coverage"] = r["model"]["coverage"] >= LIMITS["coverage"]
    items["width"] = r["model"]["mean_width"] <= LIMITS["width_ratio"] * r["week"]["mean_width"]
    return items


def validate(f: Features, model: "Booster", minutes: int, threads: int = 1) -> dict:
    """Fit provisional widths before the readiness window, then recalibrate for use."""
    boundary = f.panel.offset(pd.Timestamp(contract(f, minutes)["readiness"]).date())
    _, y, p, week = score_rows(f, model, minutes, "validation", threads)
    selection = dict(model=losses(y, p), week=losses(y, week))
    t, y, p, week = score_rows(f, model, minutes, "calibration", threads)
    ok = t + minutes // 15 + f.lag <= boundary
    hold = t >= boundary
    if not ok.any() or not hold.any() or (ok & hold).any():
        raise ValueError("Invalid temporal support for readiness")
    readiness = {}
    for name, point in (("model", p), ("week", week)):
        provisional = Intervals.fit(y[ok], point[ok].astype(float))
        readiness[name] = losses(y[hold], point[hold], intervals=provisional)
    calibration = Intervals.fit(y, p.astype(float))
    result = dict(
        selection=selection,
        readiness=readiness,
        provisional_n=int(ok.sum()),
        embargo_n=int((~(hold | ok)).sum()),
        intervals=asdict(calibration),
    )
    return result | {"checks": gates(result)}
