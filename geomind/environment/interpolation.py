"""Blocked PM2.5 validation, with whole-neighbourhood station omissions."""

from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.spatial.distance import cdist

from geomind.environment.fields import METHODS, fit, panel, support, weights
from geomind.environment.observations import DATES, FILES
from geomind.io import checksum, fingerprint, verify_bundle, write_json

BLOCK_KM = 2.0


def split_predictions(
    loc: np.ndarray, z: np.ndarray, train: np.ndarray, target: int, exclusion_km: float = BLOCK_KM
) -> tuple[dict[str, np.ndarray], np.ndarray, dict]:
    if (
        exclusion_km < 0
        or not 0 <= target < len(loc)
        or train.dtype != bool
        or train.shape != (len(z),)
    ):
        raise ValueError("Bad holdout")
    here = loc[[target]]
    donors = cdist(here, loc)[0] > exclusion_km
    available = loc[donors]
    values = z[:, donors]
    fitted, qa = fit(available, values[train])
    predictions = {k: np.full(len(z), np.nan) for k in METHODS}
    supported = np.zeros(len(z), bool)
    masks, keys = np.unique(np.isfinite(values), axis=0, return_inverse=True)
    for label, live in enumerate(masks):
        if live.sum() < 3:
            continue
        rows = np.flatnonzero(keys.ravel() == label)
        stations = available[live]
        samples = values[rows][:, live]
        supported[rows] = support(stations, here)[0][0]
        for key in METHODS:
            w, _ = weights(stations, here, key, fitted)
            predictions[key][rows] = samples @ w[0]
    return (
        predictions,
        supported,
        {
            "excluded": np.flatnonzero(~donors).tolist(),
            "geometry": fitted.summary(),
            "pairs": qa["pairs"],
        },
    )


def loss(actual: np.ndarray, estimate: np.ndarray, mask: np.ndarray) -> dict:
    error = estimate[mask] - actual[mask]
    if not len(error) or not np.isfinite(error).all():
        raise ValueError("Empty or incomparable environmental evaluation")
    return {
        "n": len(error),
        "mae": float(np.abs(error).mean()),
        "rmse": float(np.mean(error**2) ** 0.5),
        "bias": float(error.mean()),
        "p90_absolute_error": float(np.quantile(np.abs(error), 0.9)),
    }


def block_difference(
    actual: np.ndarray,
    a: np.ndarray,
    b: np.ndarray,
    mask: np.ndarray,
    block: int = 14,
    seed: int = 42,
) -> dict:
    """Circular day blocks, keeping all locations together. Negative favours a."""
    if (
        actual.ndim != 2
        or mask.shape != actual.shape
        or len(actual) < block
        or block <= 0
        or not mask.any()
    ):
        raise ValueError("Invalid blocked comparison")
    error = np.where(mask, np.abs(actual - a) - np.abs(actual - b), 0.0).sum(1)
    counts = mask.sum(1)
    rng = np.random.default_rng(seed)
    n = len(counts)
    starts = rng.integers(n, size=(1000, (n + block - 1) // block))
    draw = ((starts[:, :, None] + np.arange(block)) % n).reshape(1000, -1)[:, :n]
    valid = counts[draw].sum(1) > 0
    diffs = error[draw[valid]].sum(1) / counts[draw[valid]].sum(1)
    return {
        "estimate": float(error.sum() / counts.sum()),
        "q025_q975": np.quantile(diffs, [0.025, 0.975]).tolist(),
        "replicates": len(diffs),
        "block_days": block,
        "seed": seed,
    }


def evaluate(loc: np.ndarray, z: np.ndarray, names: list[str]) -> dict:
    train = DATES.year == 2023
    holdout = ~train
    if z.shape != (len(DATES), len(names)) or len(loc) != len(names):
        raise ValueError("Require a complete calendar panel")
    model, diagnostic = fit(loc, z[train], 999)
    estimates = {k: np.full_like(z, np.nan, dtype=float) for k in METHODS}
    covered = np.zeros_like(z, dtype=bool)
    folds = {}
    for j, key in enumerate(names):
        pred, c, info = split_predictions(loc, z, train, j)
        covered[:, j] = c
        folds[key] = {**info, "excluded": [names[i] for i in info["excluded"]]}
        for method in METHODS:
            estimates[method][:, j] = pred[method]
    valid = np.isfinite(z) & np.isfinite(estimates["mean"])
    validation = valid & train[:, None]
    test = valid & holdout[:, None]

    def metrics(selection: np.ndarray) -> dict:
        return {k: loss(z, y, selection) for k, y in estimates.items()} if selection.any() else {}

    candidate = metrics(validation)
    if not candidate:
        raise ValueError("No matching validation days")
    # No observations from 2024 enter this selection step.
    structural = (
        diagnostic["one_sided_p"] <= 0.05
        and diagnostic["rho"] > 0
        and model.partial_sill > 0
        and model.scale_km < diagnostic["maximum_distance_km"] * 0.99
    )
    allowed = [k for k in METHODS if k != "ordinary_kriging" or structural]
    selected = min(allowed, key=lambda k: candidate[k]["mae"])
    results = metrics(test)
    if not results:
        raise ValueError("No matching evaluation days")
    pairs = {
        key: block_difference(
            z[holdout], estimates[selected][holdout], estimates[key][holdout], test[holdout]
        )
        for key in METHODS
        if key != selected
    }
    best_idw = min((k for k in METHODS if k.startswith("idw_")), key=lambda k: candidate[k]["mae"])
    stations = {
        name: {
            "usable": int(test[:, j].sum()),
            "inside": int((test[:, j] & covered[:, j]).sum()),
            "scores": {key: loss(z[:, j], est[:, j], test[:, j]) for key, est in estimates.items()}
            if test[:, j].any()
            else {},
        }
        for j, name in enumerate(names)
    }
    return {
        "target": "Daily PM2.5 in micrograms per cubic metre",
        "selection_year": 2023,
        "test_year": 2024,
        "exclusion_km": BLOCK_KM,
        "folds": folds,
        "model": asdict(model),
        "spatial_structure": structural,
        "diagnostic": diagnostic,
        "variogram": model.summary(),
        "best_idw": best_idw,
        "selected": selected,
        "validation": candidate,
        "test": results,
        "test_inside": metrics(test & covered),
        "test_outside": metrics(test & ~covered),
        "per_station": stations,
        "selected_minus_alternatives": pairs,
        "notice": "The sample contains few locations. Site selection, time-varying bias and exceptional smoke days can affect transfer. Kriging variance conditions on a fitted spatial model.",
    }


def run(home: Path, model_dir: Path, output: Path) -> dict:
    start = perf_counter()
    root = home / "silver" / "environment"
    meta = verify_bundle(root, FILES)
    stations, coords, values = panel(pd.read_parquet(root / "pm25.parquet"), "pm25")
    result = evaluate(coords, values, [s["id"] for s in stations])
    frozen = {
        k: result[k]
        for k in ("model", "spatial_structure", "best_idw", "selected", "selection_year")
    }
    frozen.update({"archive": meta["id"], "station_order": stations})
    model = model_dir / "pm25-spatial.json"
    write_json(model, {**frozen, "id": fingerprint(frozen)})
    report = {
        **result,
        "archive": meta["id"],
        "model_sha256": checksum(model),
        "seconds": perf_counter() - start,
    }
    write_json(output, report)
    return {
        k: report[k] for k in ("selected", "spatial_structure", "test", "test_inside", "seconds")
    }
