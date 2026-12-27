"""Bundle held-out measurements, matched model results and separate recorder profiles."""

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from geomind.config import Settings
from geomind.io import checksum, fingerprint, read_json, staged, write_json
from geomind.traffic.behavior import recorders, summary
from geomind.traffic.features import iso_at, load
from geomind.traffic.prepare import BINS, TEST

CREDIT = {
    "name": "NYC DOT via NYC Open Data",
    "speeds": "https://data.cityofnewyork.us/d/i4gi-tjb9",
    "counts": "https://data.cityofnewyork.us/d/7ym2-wayt",
    "terms": "https://www.nyc.gov/main/terms-of-use",
}
NOTICE = "Historical major-road samples. Assume mph, seconds and New York time. A forecast uses readings through the prior quarter. Intervals are empirical. No live conditions or citywide coverage."


def publish(cfg: Settings, study: Path, dest: Path) -> dict:
    root = cfg.home / "gold" / "traffic"
    p, links, source = load(root)
    result = read_json(study)
    if (
        source["id"] != result["data"]
        or result["links"] != [link["id"] for link in links]
        or checksum(root / "forecasts.npz") != result["forecast_sha256"]
    ):
        raise ValueError("Incompatible traffic forecasts")
    with threadpool_limits(limits=cfg.threads):
        features, extra = summary(p)
    sites = recorders(pd.read_parquet(root / "recorders.parquet"))
    data: dict[str, Any] = {
        "seconds": p.seconds[TEST:],
        "speed": p.speed[TEST:],
        "samples": p.n[TEST:],
        **extra,
    }
    models = {}
    observed = p.n[TEST:] > 0
    issued = p.n[TEST - 1 : -1] > 0
    score = observed & issued
    with np.load(root / "forecasts.npz", allow_pickle=False) as runs:
        if not np.array_equal(runs["valid"], score) or not np.array_equal(runs["issued"], issued):
            raise ValueError("Forecast coverage mismatch")
        for name, row in result["runs"].items():
            pred = runs[name]
            if not np.array_equal(np.isfinite(pred), issued):
                raise ValueError("Missing issued forecast")
            metric = row["metrics"]
            mae = float(np.abs(data["seconds"][score].astype(float) - pred[score]).mean())
            if abs(mae - metric["mae_seconds"]) > 1.0e-4 or metric["n"] != score.sum():
                raise ValueError("Published predictions disagree with evaluation")
            models[name] = {k: v for k, v in metric.items() if k != "daily"}
            data["pred_" + name] = pred
            data["radius_" + name] = np.array(row["radius_seconds"], dtype="f")
    with staged(dest / "replay.npz") as tmp:
        np.savez_compressed(tmp, allow_pickle=False, **data)
    write_json(dest / "recorders.json", sites)
    write_json(dest / "links.json", links)
    # A single hash binds both the measurements and the labels used by the map.
    meta = {
        "credit": CREDIT,
        "notice": NOTICE,
        "period": result["test"],
        "start": iso_at(TEST),
        "source": source["id"],
        "experiment": result["id"],
        "models": models,
        "primary": result["primary"],
        "steps": BINS - TEST,
        "frequency_minutes": 15,
        "training": result["train"],
        "calibration": result["calibrate"],
        "observed": int(observed.sum()),
        "issued": int(issued.sum()),
        "scored": int(score.sum()),
        "recorder_sites": len(sites),
        "recorders": source["volume"],
        "links": len(links),
        "features": features,
        "files": {
            name: checksum(dest / name) for name in ("replay.npz", "links.json", "recorders.json")
        },
    }
    meta["id"] = fingerprint(meta)
    write_json(dest / "manifest.json", meta)
    return {
        k: meta[k]
        for k in (
            "id",
            "experiment",
            "steps",
            "links",
            "observed",
            "issued",
            "scored",
            "recorder_sites",
        )
    }
