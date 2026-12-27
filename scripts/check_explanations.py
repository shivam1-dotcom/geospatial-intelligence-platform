"""Audit all native June replays and fixed samples of local contributions."""

import platform
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import numpy as np
from threadpoolctl import threadpool_limits

from backend.explain import replay_features
from backend.snapshot import Snapshot
from geomind.config import HORIZONS
from geomind.interpretation import NATIVE, load_native
from geomind.io import checksum, write_json


def run(home: Path = Path("."), n: int = 1024, seed: int = 42, threads: int = 2) -> dict:
    start = perf_counter()
    d = Snapshot(home / "data/sample/nyc")
    f = d.forecasts
    if not f.info:
        raise ValueError("Missing fit")
    with threadpool_limits(limits=threads):
        x = replay_features(d)
        results = {}
        for h in HORIZONS:
            models = {
                m: load_native(
                    home / "models/nyc", home / "reports/forecast-run.json", f.info, m, h, threads
                )
                for m in NATIVE
            }
            archive = {m: f.matrix(h, m) for m in models}
            stop = len(d.pickups) - h // 15 + 1
            cols = len(d.ids)
            checks = {m: 0.0 for m in models}
            same = {m: 0 for m in models}
            print("Rescoring", h, "minutes", flush=True)
            for first in range(f.start, stop, 128):
                issue = np.arange(first, min(first + 128, stop))
                i = np.repeat(issue, cols)
                j = np.tile(np.arange(cols), len(issue))
                design = x.design(i, j, h)
                for key, model in models.items():
                    pred = model.score(design).astype("float32")
                    reference = archive[key][i - f.start, j]
                    if not np.allclose(reference, pred, rtol=2e-6, atol=1e-6):
                        bad = np.flatnonzero(~np.isclose(reference, pred, rtol=2e-6, atol=1e-6))[0]
                        raise ValueError(
                            f"{key} {h} native mismatch at {i[bad]}, {d.ids[j[bad]]}: {pred[bad]} vs {reference[bad]}"
                        )
                    checks[key] = max(checks[key], float(np.max(np.abs(reference - pred))))
                    same[key] += int((reference == pred).sum())
            details = {}
            size = (stop - f.start) * cols
            sample = np.random.default_rng(seed + h).choice(size, n, replace=False)
            i, j = np.unravel_index(sample, (stop - f.start, cols))
            design = x.design(i + f.start, j, h)
            for key, model in models.items():
                breakdown = model.contributions(design)
                check = breakdown.check(archive[key][i, j])
                details[key] = {
                    "run": model.run,
                    "file": model.sha256,
                    "method": breakdown.method,
                    "float32_equal": same[key],
                    "max_float32_error": checks[key],
                    "local": check,
                    "mean_absolute_log_contribution": {
                        k: float(a)
                        for k, a in zip(
                            breakdown.features, abs(breakdown.weights).mean(0), strict=True
                        )
                    },
                }
            results[str(h)] = {
                "n_per_model": size,
                "explanations_per_model": len(i),
                "seed": seed + h,
                "zones_in_sample": len(set(j.tolist())),
                "models": details,
            }
    return {
        "dataset": d.meta["dataset"],
        "release": d.meta["files"]["analysis.parquet"],
        "host": platform.processor(),
        "platform": platform.platform(),
        "threads": threads,
        "version": {k: version(k) for k in ("numpy", "pyproj", "lightgbm", "xgboost", "geopandas")},
        "sources": {
            k: checksum(home / k)
            for k in (
                "backend/explain.py",
                "geomind/interpretation.py",
                "geomind/forecasting/features.py",
            )
        },
        "seconds": round(perf_counter() - start, 3),
        "horizons": results,
        "notice": "Exact contribution method for native tree ensembles and signed coefficient terms for the GLM. Checked after recomputing predictors from the release. Uncertainty intervals come from separate historical calibration.",
    }


if __name__ == "__main__":
    report = run()
    write_json(Path("reports/forecast-explanations.json"), report)
    for period, data in report["horizons"].items():
        print(period, data["n_per_model"], {k: v["local"] for k, v in data["models"].items()})
