"""Time-ordered training, validation-only selection, calibration and held-out scoring."""

import gc
import platform
import subprocess
import time
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np
import psutil
from threadpoolctl import threadpool_limits

from geomind.config import HORIZONS, Settings
from geomind.forecasting.features import VERSION, Features, Split
from geomind.forecasting.metrics import EDGES, Intervals, losses, slices
from geomind.forecasting.models import LogLinear, fit_lightgbm
from geomind.io import checksum, fingerprint, read_json, staged, write_json
from geomind.lake.panel import Panel


def revision() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL, text=True
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return "source-package"


def collect(
    f: Features, split: Split, h: int, models: dict[str, Any]
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """Batch inference keeps the entire test feature matrix out of memory."""
    t, z = f.rows(split, h)
    truth = np.empty(len(t), dtype="f")
    pred: dict[str, np.ndarray] = {}
    for start in range(0, len(t), 65536):
        part = slice(start, start + 65536)
        e = f.examples(t[part], z[part], h)
        truth[part] = e.y
        forecasts = e.baselines | {name: model.predict(e.x) for name, model in models.items()}
        for name, values in forecasts.items():
            if name not in pred:
                pred[name] = np.empty(len(t), dtype="f")
            pred[name][part] = np.maximum(0, values)
    if not len(t) or not np.isfinite(truth).all():
        raise ValueError(f"No valid {split} data")
    return t, z, truth, pred


def train_horizon(f: Features, h: int, dest: Path, threads: int, rounds: int = 120) -> dict:
    start = time.perf_counter()
    dest.mkdir(parents=True, exist_ok=True)
    study = f.panel.study
    train = f.examples(*f.rows("train", h, study.max_train_rows), h)
    row_count = len(train.y)
    names = list(train.x)
    scale = float(np.mean(np.abs(train.y - train.baselines["week"])))
    glm = LogLinear.fit(train.x, train.y)
    glm.save(dest / "poisson.json")
    tree = fit_lightgbm(train.x, train.y, study.seed, threads, rounds)
    tree.booster_.save_model(str(dest / "lightgbm.txt"))
    gain = tree.booster_.feature_importance(importance_type="gain")
    importance = {
        name: round(float(value / max(1, sum(gain))), 6)
        for name, value in zip(names, gain, strict=True)
    }
    reference = {
        col: {"mean": float(train.x[col].mean()), "std": float(train.x[col].std())} for col in names
    }
    del train
    gc.collect()
    models = {"poisson": glm, "lightgbm": tree}
    _, _, truth, pred = collect(f, "validation", h, models)
    validation = {name: losses(truth, p, scale) for name, p in pred.items()}
    champion = min(validation, key=lambda name: (validation[name]["mae"], name))
    del truth, pred
    _, _, truth, pred = collect(f, "calibration", h, models)
    calibrated = {name: Intervals.fit(truth, p.astype(float)) for name, p in pred.items()}
    del truth, pred
    # Freeze the decision and interval widths before touching held-out labels.
    frozen = {
        "champion": champion,
        "validation": validation,
        "calibration": {k: asdict(v) for k, v in calibrated.items()},
        "features": names,
        "training_examples": row_count,
        "seed": study.seed,
        "scale": scale,
        "rounds": rounds,
        "parameters": tree.get_params(),
        "gain": importance,
        "reference": reference,
    }
    write_json(dest / "selection.json", frozen)
    t, z, y, results = collect(f, "test", h, models)
    scores = {name: losses(y, p, scale, calibrated[name]) for name, p in results.items()}
    groups = {name: slices(f, t, z, y, p, calibrated[name], scale) for name, p in results.items()}
    with staged(dest / "predictions.npz") as tmp:
        archive: dict[str, Any] = {"t": t, "z": z, "truth": y, **results}
        np.savez_compressed(tmp, **archive)
    labels: tuple[Split, ...] = ("train", "validation", "calibration", "test")
    details = frozen | {
        "horizon": h,
        "test": scores,
        "slices": groups,
        "seconds": round(time.perf_counter() - start, 3),
        "bounds": {label: list(f.bounds(label, h)) for label in labels},
    }
    write_json(dest / "metrics.json", details)
    return details


def train(
    cfg: Settings,
    horizons: tuple[int, ...] = HORIZONS,
    *,
    spatial: bool = True,
    rounds: int = 120,
    force: bool = False,
) -> dict:
    start = time.perf_counter()
    if not horizons or len(set(horizons)) != len(horizons) or rounds < 1:
        raise ValueError("Use distinct horizons and at least one boosting round")
    panel = Panel.read(cfg)
    code = revision()
    conf = {
        "dataset": panel.dataset,
        "study": panel.study.model_dump(mode="json"),
        "features": VERSION,
        "spatial": spatial,
        "horizons": list(horizons),
        "rounds": rounds,
        "threads": cfg.threads,
        "requirements": {
            pkg: version(pkg) for pkg in ("scikit-learn", "lightgbm", "numpy", "pandas", "scipy")
        },
        "code_digest": fingerprint(
            [checksum(p) for p in sorted(Path(__file__).parent.glob("*.py"))]
        ),
    }
    run_id = fingerprint(conf)
    root = cfg.home / "models" / cfg.profile
    path = root / run_id
    registry = root / "latest.json"
    meta_file = path / "run.json"
    if meta_file.is_file() and not force:
        run = read_json(meta_file)
        if all(
            (path / f).exists() and checksum(path / f) == sha for f, sha in run["artifacts"].items()
        ):
            write_json(registry, {"run_id": run_id})
            return run
    with threadpool_limits(limits=cfg.threads):
        f = Features(panel, spatial=spatial)
        metrics = {}
        for h in horizons:
            metrics[str(h)] = train_horizon(f, h, path / str(h), cfg.threads, rounds)
    result = {
        "id": run_id,
        "config": conf,
        "revision": code,
        "created": datetime.now(UTC).isoformat(),
        "host": {
            "cpu": platform.processor(),
            "cores": psutil.cpu_count(),
            "ram_bytes": psutil.virtual_memory().total,
            "system": platform.system(),
            "python": platform.python_version(),
        },
        "edges": list(EDGES),
        "metrics": metrics,
        "duration_s": round(time.perf_counter() - start, 3),
        "artifacts": {
            p.relative_to(path).as_posix(): checksum(p)
            for p in sorted(path.glob("*/*"))
            if p.is_file()
        },
    }
    write_json(meta_file, result)
    write_json(registry, {"run_id": run_id})
    return result


def latest(cfg: Settings, run_id: str | None = None) -> tuple[Path, dict]:
    root = cfg.home / "models" / cfg.profile
    run_id = run_id or read_json(root / "latest.json")["run_id"]
    if len(run_id) != 16 or not run_id.isalnum():
        raise ValueError("Invalid run identifier")
    path = root / run_id
    run = read_json(path / "run.json")
    if run["config"]["dataset"] != read_json(cfg.gold / "manifest.json")["dataset"]:
        raise ValueError("Model and panel versions differ")
    for name, digest in run["artifacts"].items():
        if (
            not (path / name).resolve().is_relative_to(path.resolve())
            or checksum(path / name) != digest
        ):
            raise ValueError("Artifact failed integrity check")
    return path, run
