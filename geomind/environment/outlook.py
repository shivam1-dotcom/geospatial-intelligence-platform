"""Independent year check against precipitation archived at a 48-hour nominal lead."""

from pathlib import Path
from time import perf_counter

import numpy as np
from threadpoolctl import threadpool_limits

from geomind.environment.forecast import WET, infer, radius, reliability, train_numeric
from geomind.environment.interpolation import block_difference, loss
from geomind.environment.outlook_data import DAYS, MODELS, SITES, inputs, totals
from geomind.io import checksum, fingerprint, read_json, staged, write_json

VARIABLES = ["log_ifs", "log_gfs", "log_mean", "log_difference", "lower_log", "upper_log"]


def predictors(ifs: np.ndarray, gfs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if ifs.shape != gfs.shape or ifs.shape != (len(DAYS), len(SITES)):
        raise ValueError("Expected two calendar × gauge panels")
    avg = (ifs + gfs) / 2
    levels = np.stack(
        [ifs, gfs, avg, np.abs(ifs - gfs), np.minimum(ifs, gfs), np.maximum(ifs, gfs)], axis=-1
    )
    if np.any(levels < 0):
        raise ValueError("Cannot use negative precipitation")
    return np.log1p(levels), avg


def strata(avg: np.ndarray) -> np.ndarray:
    return np.digitize(avg, [1, 10])


def estimate(bundle: dict, x: np.ndarray, avg: np.ndarray) -> dict[str, np.ndarray]:
    complete = np.isfinite(avg)
    _, amount = infer(bundle["amount"], x)
    probability, _ = infer(bundle["occurrence"], x)
    point = np.where(complete, amount.clip(min=0), np.nan)
    bounds = np.asarray(bundle["radii"])[strata(avg)] * (1 + np.sqrt(avg))
    return {
        "estimate": point,
        "probability": np.where(complete, probability, np.nan),
        "lower": (point - bounds).clip(min=0),
        "upper": point + bounds,
    }


def fit(x: np.ndarray, avg: np.ndarray, obs: np.ndarray) -> dict:
    good = np.isfinite(obs) & np.isfinite(avg)
    tr = good & ((DAYS >= "2024-03-01") & (DAYS < "2024-10-01"))[:, None]
    cal = good & ((DAYS >= "2024-10-01") & (DAYS < "2025-01-01"))[:, None]
    fraction = (obs[tr] >= WET).mean() if tr.any() else 0.0
    if tr.sum() < 200 or cal.sum() < 90 or not 0 < fraction < 1:
        raise ValueError("Insufficient outlook training support")
    bundle = {
        "amount": train_numeric(x[tr], obs[tr], False),
        "occurrence": train_numeric(x[tr], (obs[tr] >= WET).astype(int), True),
        "base_rate": float(fraction),
        "radii": [0.0, 0.0, 0.0],
        "features": VARIABLES,
        "lead_hours": 48,
    }
    median = estimate(bundle, x, avg)["estimate"]
    scale = 1 + np.sqrt(avg)
    normalized = obs / scale
    pred = median / scale
    bins = strata(avg)
    groups = [cal & (bins == i) for i in range(3)]
    radii = [radius(normalized, pred, g if g.sum() >= 20 else cal) for g in groups]
    return {
        **bundle,
        "radii": radii,
        "train": int(tr.sum()),
        "calibration": int(cal.sum()),
        "groups": [int(g.sum()) for g in groups],
    }


def compare(y: np.ndarray, first: np.ndarray, second: np.ndarray, test: np.ndarray) -> dict:
    days = DAYS.year == 2025
    return block_difference(y[days], first[days], second[days], test[days])


def study(
    ifs: np.ndarray, gfs: np.ndarray, obs: np.ndarray
) -> tuple[dict, dict, dict[str, np.ndarray]]:
    x, avg = predictors(ifs, gfs)
    bundle = fit(x, avg, obs)
    issued = estimate(bundle, x, avg)
    amounts = issued["estimate"]
    p = issued["probability"]
    before = np.roll(obs, 1, axis=0)
    before[0] = np.nan
    test = (DAYS.year == 2025)[:, None] & np.isfinite(obs) & np.isfinite(before) & np.isfinite(avg)
    if not test.any():
        raise ValueError("No comparable 2025 forecasts")
    wet = obs >= WET
    wet_days = test & wet
    totals_by_method = {
        "previous_day": before,
        "dry": np.zeros_like(avg),
        "ifs": ifs,
        "gfs": gfs,
        "mean": avg,
        "median_model": amounts,
    }

    def bands(mask: np.ndarray) -> dict:
        lower, upper = issued["lower"], issued["upper"]
        if not mask.any():
            return {"n": 0, "coverage": None}
        return {
            "n": int(mask.sum()),
            "coverage": float(((obs >= lower) & (obs <= upper))[mask].mean()),
            "width": float((upper - lower)[mask].mean()),
        }

    def scores(mask: np.ndarray) -> dict:
        return (
            {k: loss(obs, pred, mask) for k, pred in totals_by_method.items()} if mask.any() else {}
        )

    trained = float(bundle["base_rate"])
    brier = {
        "constant": float(((trained - wet[test]) ** 2).mean()),
        "logistic": float(((p[test] - wet[test]) ** 2).mean()),
    }
    brier_gap = compare(np.zeros_like(avg), (p - wet) ** 2, (trained - wet) ** 2, test)
    report = {
        "training": {
            k: bundle[k] for k in ("train", "calibration", "groups", "radii", "base_rate")
        },
        "test": scores(test),
        "wet": scores(wet_days),
        "interval": bands(test),
        "wet_interval": bands(wet_days),
        "brier": brier,
        "reliability": reliability(p, obs, test),
        "wet_1mm_share": float(wet[test].mean()),
        "brier_minus_constant": brier_gap,
        "median_minus_dry": compare(obs, amounts, totals_by_method["dry"], test),
        "median_minus_average": compare(obs, amounts, avg, test),
        "by_station": {k: scores(test & (np.arange(len(SITES)) == i)) for i, k in enumerate(SITES)},
    }
    return bundle, report, {**issued, "observed": obs, "mean": avg, "gfs": gfs, "ifs": ifs}


def run(
    home: Path, model_dir: Path, output: Path, mirror: Path | None = None, refresh: bool = False
) -> dict:
    started = perf_counter()
    hourly, y, source = inputs(home, output.with_name("outlook-sources.json"), mirror, refresh)
    ifs, gfs = (totals(hourly[k]) for k in MODELS)
    with threadpool_limits(limits=1, user_api="blas"):
        bundle, result, grids = study(ifs, gfs, y)
        path = model_dir / "precip-outlook.json"
        write_json(path, {**bundle, "source": source["id"], "station_order": SITES})
        x, average = predictors(ifs, gfs)
        replay = estimate(read_json(path), x, average)
        if not all(np.array_equal(grids[k], a, equal_nan=True) for k, a in replay.items()):
            raise ValueError("Outlook reload mismatch")
        # Shift the entire daily window one hour earlier for a timing sensitivity check.
        i4, g4 = (totals(hourly[k], 4) for k in MODELS)
        alternate = study(i4, g4, y)[1]
    dest = home / "gold" / "environment"
    test = DAYS.year == 2025
    with staged(dest / "outlook.npz") as tmp:
        np.savez_compressed(tmp, allow_pickle=False, **{k: v[test] for k, v in grids.items()})
    summary = {
        "source": source["id"],
        "weights": checksum(path),
        "replay": "exact",
        "stations": source["sites"],
        "first": "2025-01-01",
        "last": "2025-12-31",
        "primary": result,
        "utc_minus_four": {k: alternate[k] for k in ("test", "wet_interval", "brier")},
        "outlook_sha256": checksum(dest / "outlook.npz"),
        "notice": "Open-Meteo fixed lead archive. Each hourly value has a nominal 48-hour lead. A daily sum can span several model runs. The study assumes a 05 UTC boundary. Original delivery times are unknown.",
    }
    write_json(dest / "outlook.json", {**summary, "id": fingerprint(summary)})
    write_json(output, {**summary, "seconds": perf_counter() - started})
    return {k: result[k] for k in ("test", "wet_interval", "interval", "brier")}
