"""One published day ahead. Use lagged observations only, with a fixed positional calendar."""

from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from lightgbm import Booster, Dataset, train
from scipy.special import expit
from sklearn.linear_model import LogisticRegression, Ridge
from threadpoolctl import threadpool_limits

from geomind.environment.fields import panel
from geomind.environment.interpolation import block_difference, loss
from geomind.environment.observations import DATES, FILES
from geomind.io import checksum, fingerprint, read_json, staged, verify_bundle, write_json

BOUNDARIES = ("2024-01-01", "2024-04-01", "2024-07-01")
TARGETS = {"pm25": "pm25.parquet", "precip_mm": "precipitation.parquet"}
WET = 1.0


def features(z: np.ndarray, coords: np.ndarray) -> tuple[list[str], np.ndarray]:
    """Do all shifts on a dense day × station matrix, before excluding missing records."""
    if z.ndim != 2 or z.shape != (len(DATES), len(coords)) or coords.shape[1] != 2:
        raise ValueError("Forecast grid and station coordinates do not match")
    obs = pd.DataFrame(z)
    lag = obs.shift()
    region = lag.mean(axis=1)
    x: dict[str, np.ndarray] = {}
    for k in (1, 2, 3, 7, 14):
        v = obs.shift(k)
        x[f"lag_{k}"] = v.to_numpy()
        x[f"missing_{k}"] = v.isna().to_numpy(float)
    for k in (3, 7, 28):
        rolling = lag.rolling(k, min_periods=1)
        x[f"mean_{k}"] = rolling.mean().to_numpy()
        x[f"max_{k}"] = rolling.max().to_numpy()
        x[f"support_{k}"] = rolling.count().to_numpy() / k
        x[f"region_{k}"] = np.broadcast_to(
            region.rolling(k, min_periods=1).mean().to_numpy()[:, None], z.shape
        )
    x["region_previous"] = np.broadcast_to(region.to_numpy()[:, None], z.shape)
    phase = 2 * np.pi * DATES.dayofyear.to_numpy() / 365.25
    for name, a in (
        ("annual_sin", np.sin(phase)),
        ("annual_cos", np.cos(phase)),
        ("weekday", DATES.dayofweek.to_numpy()),
    ):
        x[name] = np.broadcast_to(a[:, None], z.shape)
    for i, name in enumerate(("east_km", "north_km")):
        x[name] = np.broadcast_to(coords[:, i], z.shape)
    return list(x), np.stack(list(x.values()), axis=2)


def partitions(z: np.ndarray) -> dict[str, np.ndarray]:
    if z.ndim != 2 or len(z) != len(DATES):
        raise ValueError("Require two calendar years")
    usable = np.isfinite(z)
    usable[1:] &= np.isfinite(z[:-1])
    usable[0] = False
    result = {}
    for label, start, end in zip(
        ("train", "select", "calibrate", "test"),
        ("2023-01-01", *BOUNDARIES),
        (*BOUNDARIES, "2025-01-01"),
        strict=True,
    ):
        result[label] = usable & ((DATES >= start) & (DATES < end))[:, None]
    if any(not v.any() for v in result.values()):
        raise ValueError("No complete adjacent-day pairs in one or more time periods")
    return result


def train_numeric(x: np.ndarray, target: np.ndarray, binary: bool) -> dict:
    # Train-only imputation and scaling for linear models. Native NaNs for trees.
    median = np.nanmedian(x, axis=0)
    if not np.isfinite(median).all() or not np.isfinite(target).all():
        raise ValueError("Insufficient feature support")
    filled = np.where(np.isfinite(x), x, median)
    mean = filled.mean(axis=0)
    std = filled.std(axis=0)
    std[std < 1e-8] = 1
    scaled = (filled - mean) / std
    if binary:
        fitted = LogisticRegression(C=0.25, max_iter=500, random_state=42).fit(scaled, target)
        intercept = float(fitted.intercept_[0])
        coef = fitted.coef_[0]
    else:
        reg = Ridge(alpha=50).fit(scaled, target)
        intercept = float(reg.intercept_)
        coef = reg.coef_
    params = {
        "objective": "binary" if binary else "regression_l1",
        "learning_rate": 0.045,
        "num_leaves": 9,
        "min_data_in_leaf": 45,
        "lambda_l2": 5,
        "verbosity": -1,
        "seed": 42,
        "deterministic": True,
        "force_col_wise": True,
        "num_threads": 2,
    }
    model = train(params, Dataset(x, label=target), num_boost_round=64)
    return {
        "median": median.tolist(),
        "mean": mean.tolist(),
        "std": std.tolist(),
        "coef": coef.tolist(),
        "intercept": intercept,
        "binary": binary,
        "parameters": params,
        "rounds": model.current_iteration(),
        "tree": model.model_to_string(),
    }


def infer(fit: dict, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    shape = x.shape[:2]
    flat = x.reshape(-1, x.shape[-1])
    filled = np.where(np.isfinite(flat), flat, fit["median"])
    scaled = (filled - fit["mean"]) / fit["std"]
    score = (scaled @ fit["coef"] + fit["intercept"]).reshape(shape)
    tree = Booster(model_str=fit["tree"]).predict(flat, num_threads=2)
    return (expit(score) if fit["binary"] else score), np.asarray(tree).reshape(shape)


def candidates(bundle: dict, x: np.ndarray) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    columns = bundle["features"]
    lag = x[:, :, columns.index("lag_1")]
    ridge, trees = infer(bundle["amount"], x)
    predictions = {
        "persistence": lag,
        "week_mean": x[:, :, columns.index("mean_7")],
        "ridge": ridge,
        "lightgbm_l1": trees,
    }
    probability = {}
    if bundle["target"] == "precip_mm":
        predictions["dry"] = np.zeros_like(lag)
        logit, boost = infer(bundle["occurrence"], x)
        probability = {
            "prior_day": (lag >= WET).astype(float),
            "base_rate": np.full_like(lag, bundle["train_wet_fraction"]),
            "logistic": logit,
            "lightgbm_binary": boost,
        }
        predictions = {k: y.clip(min=0) for k, y in predictions.items()}
    return predictions, probability


def radius(y: np.ndarray, pred: np.ndarray, mask: np.ndarray, coverage: float = 0.9) -> float:
    residual = np.abs(y[mask] - pred[mask])
    n = len(residual)
    k = int(np.ceil(coverage * (n + 1)))
    if not 0 < k <= n or not np.isfinite(residual).all():
        raise ValueError("Insufficient calibration examples")
    return float(np.partition(residual, k - 1)[k - 1])


def reliability(prob: np.ndarray, y: np.ndarray, mask: np.ndarray) -> list[dict]:
    rows = []
    for label in range(5):
        sel = mask & (np.minimum(4, np.floor(prob * 5)) == label)
        if np.any(sel):
            rows.append(
                {
                    "bin_from": label / 5,
                    "n": int(sel.sum()),
                    "probability": float(prob[sel].mean()),
                    "observed": float((y[sel] >= WET).mean()),
                }
            )
    return rows


def trial(z: np.ndarray, coords: np.ndarray, key: str) -> tuple[dict, dict, dict[str, np.ndarray]]:
    if key not in TARGETS:
        raise ValueError("Unknown environmental forecast")
    names, x = features(z, coords)
    spans = partitions(z)
    tr, sel, cal, te = (spans[k] for k in ("train", "select", "calibrate", "test"))
    bundle: dict = {"features": names, "target": key, "amount": train_numeric(x[tr], z[tr], False)}
    wet = z >= WET
    if key == "precip_mm":
        bundle.update(
            {
                "occurrence": train_numeric(x[tr], wet[tr].astype(int), True),
                "train_wet_fraction": float(wet[tr].mean()),
                "wet_mm": WET,
            }
        )
    points, probs = candidates(bundle, x)
    validation = {k: loss(z, p, sel) for k, p in points.items()}
    selected = min(validation, key=lambda k: validation[k]["mae"])
    point = points[selected]
    q = radius(z, point, cal)
    # Raw PM can be slightly negative. Only the precipitation interval is physically truncated.
    lower = (point - q).clip(min=0) if key == "precip_mm" else point - q
    upper = point + q
    inside = (z >= lower) & (z <= upper)
    choice = None
    brier = {}
    if probs:

        def scores(mask: np.ndarray) -> dict:
            return {k: float(np.mean((p[mask] - wet[mask]) ** 2)) for k, p in probs.items()}

        prior = scores(sel)
        choice = min(prior, key=lambda k: prior[k])
        brier = {
            "threshold_mm": WET,
            "selected": choice,
            "validation": prior,
            "test": scores(te),
            "reliability": reliability(probs[choice], z, te),
            "test_wet_fraction": float(wet[te].mean()),
        }

    def interval(mask: np.ndarray) -> dict:
        if not mask.any():
            return {"n": 0, "coverage": None}
        return {
            "n": int(mask.sum()),
            "coverage": float(inside[mask].mean()),
            "mean_width": float((upper - lower)[mask].mean()),
        }

    days = DATES >= BOUNDARIES[-1]
    report = {
        "support": {k: int(v.sum()) for k, v in spans.items()},
        "observed_test": int(np.isfinite(z[days]).sum()),
        "selected": selected,
        "selection_scores": validation,
        "test": {k: loss(z, p, te) for k, p in points.items()},
        "selected_minus_persistence": block_difference(
            z[days], point[days], points["persistence"][days], te[days]
        ),
        "interval": {**interval(te), "target": 0.9, "radius": q},
        "occurrence": brier,
    }
    if probs:
        report["wet_interval"] = interval(te & wet)
        report["wet_mae"] = (
            float(np.abs(point[te & wet] - z[te & wet]).mean()) if (te & wet).any() else None
        )
    bundle.update({"selected": selected, "wet_classifier": choice, "radius": q})
    # Store predictions whenever yesterday was available, even if today's observation is absent.
    issued = days[:, None] & np.isfinite(x[:, :, 0])
    arrays = {
        "observed": z,
        "forecast": np.where(issued, point, np.nan),
        "lower": np.where(issued, lower, np.nan),
        "upper": np.where(issued, upper, np.nan),
    }
    if choice:
        arrays["probability"] = np.where(issued, probs[choice], np.nan)
    return bundle, report, arrays


def run(home: Path, model_dir: Path, output: Path) -> dict:
    start = perf_counter()
    root = home / "silver" / "environment"
    meta = verify_bundle(root, FILES)
    results = {}
    packed = {}
    catalog = {}
    with threadpool_limits(limits=1, user_api="blas"):
        for target, file in TARGETS.items():
            names, coords, y = panel(pd.read_parquet(root / file), target)
            fit, result, arrays = trial(y, coords, target)
            spec = {**fit, "boundary_dates": BOUNDARIES, "stations": names, "archive": meta["id"]}
            path = model_dir / f"{target}-day.json"
            write_json(path, {**spec, "id": fingerprint(spec)})
            reloaded = read_json(path)
            _, x = features(y, coords)
            pts, probs = candidates(reloaded, x)
            for name, p in (
                ("forecast", pts[fit["selected"]]),
                ("probability", probs.get(fit["wet_classifier"])),
            ):
                if p is not None:
                    issued = np.isfinite(arrays[name])
                    if not np.array_equal(p[issued], arrays[name][issued]):
                        raise ValueError("Serialized environmental forecasts did not replay")
            results[target] = {**result, "weight_sha256": checksum(path), "replay": "exact"}
            catalog[target] = names
            for k, v in arrays.items():
                packed[target + "_" + k] = v
    destination = home / "gold" / "environment"
    with staged(destination / "daily.npz") as tmp:
        np.savez_compressed(tmp, allow_pickle=False, **packed)
    report = {
        "archive": meta["id"],
        "targets": results,
        "stations": catalog,
        "boundary_dates": list(BOUNDARIES),
        "daily_sha256": checksum(destination / "daily.npz"),
        "scope": "Next published day using observations through the preceding day. Historical availability is assumed. Separate pooled calibration by target. No live feed or original release vintages.",
    }
    write_json(destination / "daily.json", {**report, "id": fingerprint(report)})
    write_json(output, {**report, "seconds": perf_counter() - start})
    return results
