"""Turn verified held-out predictions into portable web and audit artifacts."""

import shutil
from pathlib import Path
from typing import Any

import numpy as np

from geomind.config import Settings
from geomind.forecasting.train import latest
from geomind.io import checksum, read_json, staged, write_json


def export_run(
    cfg: Settings, output: Path, run_id: str | None = None, evidence: Path | None = None
) -> dict:
    path, run = latest(cfg, run_id)
    meta = read_json(output / "snapshot.json")
    if run["config"]["dataset"] != meta["dataset"]:
        raise ValueError("Model and snapshot refer to different datasets")
    info = {
        "id": run["id"],
        "dataset": meta["dataset"],
        "created": run["created"],
        "revision": run["revision"],
        "duration_s": run["duration_s"],
        "edges": run["edges"],
        "horizons": {},
        "files": {},
        "available_after_bins": cfg.study.availability_lag_bins,
    }
    shape = (meta["bins"] - meta["test_start"], len(meta["zone_ids"]))
    for h, metrics in run["metrics"].items():
        if int(h) not in (15, 30, 60):
            continue
        archive = output / f"replay-{h}.npz"
        with np.load(path / h / "predictions.npz", allow_pickle=False) as test:
            t = test["t"] - meta["test_start"]
            z = test["z"]
            if np.min(t) < 0 or np.max(t) + int(h) // 15 > shape[0] or np.max(z) >= shape[1]:
                raise ValueError("Invalid assignment to test panel")
            dense: dict[str, Any] = {}
            for model in metrics["test"]:
                array = np.full(shape, np.nan, dtype="float32")
                array[t, z] = test[model]
                if np.isfinite(array).sum() != len(t) or np.nanmin(array) < 0:
                    raise ValueError("Invalid or duplicate predictions")
                dense[model] = array
            with staged(archive) as tmp:
                np.savez_compressed(tmp, **dense)
        info["files"][archive.name] = checksum(archive)
        info["horizons"][h] = {
            k: metrics[k]
            for k in (
                "champion",
                "test",
                "validation",
                "calibration",
                "features",
                "training_examples",
                "gain",
                "rounds",
                "seconds",
                "parameters",
            )
        }
        if evidence:
            model_dir = evidence / "models" / "nyc" / h
            model_dir.mkdir(parents=True, exist_ok=True)
            for artifact in ("poisson.json", "lightgbm.txt", "selection.json"):
                shutil.copyfile(path / h / artifact, model_dir / artifact)
        info["horizons"][h]["segments"] = {
            name: {
                key: row
                for key, row in slices.items()
                if key
                in ("airports", "upper_volume_half", "lower_volume_half", "weekday", "weekend")
            }
            for name, slices in metrics["slices"].items()
        }
    if not info["horizons"]:
        raise ValueError("No supported dashboard horizons in this run")
    if evidence:
        write_json(evidence / "reports" / "forecast-run.json", run)
    write_json(output / "forecast.json", info)
    return {"run": run["id"], "horizons": list(info["horizons"]), "bundle": output}


def predict_issue(cfg: Settings, issue: int, horizon: int = 60, run_id: str | None = None) -> dict:
    """Online scoring example using only the issue's available lag/clock features."""
    import lightgbm as lgb

    from geomind.forecasting.features import Features
    from geomind.lake.panel import Panel

    path, run = latest(cfg, run_id)
    f = Features(Panel.read(cfg), spatial=run["config"]["spatial"])
    if str(horizon) not in run["metrics"] or issue < f.panel.offset(cfg.study.test):
        raise ValueError("Choose a trained horizon and a held-out issue")
    model = lgb.Booster(model_file=str(path / str(horizon) / "lightgbm.txt"))
    x = f.design(np.full(f.N, issue), np.arange(f.N), horizon)
    pred = model.predict(x, num_threads=cfg.threads, validate_features=True)
    return {
        "run": run["id"],
        "model": "lightgbm",
        "index": issue,
        "horizon": horizon,
        "issue": f.panel.times[issue].isoformat(),
        "counts": dict(zip(map(int, f.panel.zones.zone_id), map(float, pred), strict=True)),
    }
