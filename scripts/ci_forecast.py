"""Restore an audited training run from files already in the published release."""

from __future__ import annotations

import shutil
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np

from geomind.config import HORIZONS, Settings
from geomind.io import checksum, read_json, write_json

METHODS = ("previous", "day", "week", "average", "poisson", "lightgbm")


def predictions(target: Path, bundle: Path, horizon: int, pickups: np.ndarray, start: int):
    """Invert the dense replay format, including Windows ZIP metadata from the original run."""
    with np.load(bundle / f"replay-{horizon}.npz", allow_pickle=False) as replay:
        valid = np.isfinite(replay["lightgbm"])
        offset, z = np.nonzero(valid)
        t = start + offset
        truth = sum(pickups[t + step, z].astype(np.int32) for step in range(horizon // 15))
        arrays = {
            "t": t.astype("<i4"),
            "z": z.astype("<i4"),
            "truth": truth.astype("<f4"),
            **{name: replay[name][valid] for name in METHODS},
        }
    with ZipFile(target, "x") as archive:
        for name, values in arrays.items():
            info = ZipInfo(name + ".npy")
            info.create_system = 0
            info.compress_type = ZIP_DEFLATED
            with archive.open(info, "w", force_zip64=True) as stream:
                np.lib.format.write_array(stream, values, allow_pickle=False)


def restore_model(home: Path, bundle: Path) -> str:
    from geomind.forecasting.train import latest

    run = read_json(Path("reports/forecast-run.json"))
    meta = read_json(bundle / "snapshot.json")
    if (
        run["config"]["dataset"] != meta["dataset"]
        or run["id"] != read_json(bundle / "forecast.json")["id"]
    ):
        raise ValueError("Forecast receipts do not match the release")
    cfg = Settings(home=home, profile="full")
    root = home / "models/full"
    folder = root / run["id"]
    if len(run["id"]) != 16 or not run["id"].isalnum() or root.exists():
        raise ValueError("Expected a new run directory and a valid run identifier")
    with np.load(bundle / "history.npz", allow_pickle=False) as history:
        pickups = history["pickups"]
    for horizon in HORIZONS:
        dest = folder / str(horizon)
        dest.mkdir(parents=True)
        for name in ("lightgbm.txt", "poisson.json", "selection.json"):
            shutil.copyfile(Path("models/nyc") / str(horizon) / name, dest / name)
        write_json(dest / "metrics.json", run["metrics"][str(horizon)])
        predictions(dest / "predictions.npz", bundle, horizon, pickups, meta["test_start"])
    actual = {path.relative_to(folder).as_posix(): checksum(path) for path in folder.glob("*/*")}
    if actual != run["artifacts"]:
        raise ValueError(
            f"Forecast artifact mismatch: {[k for k in actual if actual[k] != run['artifacts'].get(k)]}"
        )
    write_json(folder / "run.json", run)
    latest(cfg, run["id"])
    write_json(root / "latest.json", {"run_id": run["id"]})
    return run["id"]
