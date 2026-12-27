"""Expanding origins, causal hyperparameter search and split conformalized quantiles."""

from datetime import date
from pathlib import Path

import numpy as np
from sklearn.metrics import mean_pinball_loss

from geomind.config import Settings
from geomind.forecasting.features import Features
from geomind.forecasting.metrics import losses, radius
from geomind.forecasting.models import fit_lightgbm


def rolling_indices(
    f: Features, start: date, end: date, cap: int, seed: int
) -> tuple[np.ndarray, ...]:
    """For hour-ahead models, train on earlier rows and test on hourly starts."""
    begin = f.panel.offset(start)
    stop = f.panel.offset(end)
    high = begin - 4 - f.lag + 1
    low = 7 * 96 + f.lag
    if begin >= stop or high <= low or end > f.panel.study.validation:
        raise ValueError("Choose an advancing fold contained entirely in the development prefix")
    size = (high - low) * f.N
    keys = np.sort(np.random.default_rng(seed).choice(size, min(size, cap), replace=False))
    t, z = low + keys // f.N, keys % f.N
    issues = np.arange(begin, stop - 4 - f.lag + 1, 4)
    vt = np.repeat(issues, f.N)
    vz = np.tile(np.arange(f.N), len(issues))

    def good(i: np.ndarray) -> np.ndarray:
        return (f.missing[i + 4] == f.missing[i]) & (
            f.missing[i - f.lag] == f.missing[i - f.lag - 4]
        )

    train_ok = good(t)
    val_ok = good(vt)
    return t[train_ok], z[train_ok], vt[val_ok], vz[val_ok]


def tune(cfg: Settings, f: Features, trials: int = 8, cap: int = 100000) -> dict:
    """All trial scores and the selected configuration use data strictly before May."""
    import optuna

    if cfg.profile != "full":
        raise ValueError("The two monthly origins require the full study")
    folds = [(date(2024, 3, 1), date(2024, 4, 1)), (date(2024, 4, 1), date(2024, 5, 1))]
    study = optuna.create_study(
        direction="minimize", sampler=optuna.samplers.TPESampler(seed=42, n_startup_trials=4)
    )
    study.enqueue_trial(
        {"num_leaves": 48, "min_child_samples": 65, "learning_rate": 0.085, "rounds": 120}
    )
    prepared = []
    receipts = []
    for a, b in folds:
        t, z, u, v = rolling_indices(f, a, b, cap, 42)
        prepared.append(
            (f.design(t, z, 60), f.target(t, z, 4), f.design(u, v, 60), f.target(u, v, 4))
        )
        receipts.append(
            {
                "train_rows": len(t),
                "score_rows": len(u),
                "latest_training_target_end": f.panel.times[t.max() + 4].isoformat(),
                "first_issue": f.panel.times[u.min()].isoformat(),
                "last_issue": f.panel.times[u.max()].isoformat(),
            }
        )

    def objective(trial) -> float:
        params = {
            "num_leaves": trial.suggest_categorical("num_leaves", [16, 32, 48, 64, 96]),
            "min_child_samples": trial.suggest_categorical("min_child_samples", [30, 65, 110, 180]),
            "learning_rate": trial.suggest_float("learning_rate", 0.035, 0.15, log=True),
        }
        rounds = trial.suggest_categorical("rounds", [80, 120, 160])
        errors = []
        for train_x, train_y, val_x, val_y in prepared:
            estimator = fit_lightgbm(train_x, train_y, 42, cfg.threads, rounds, **params)
            errors.append(float(np.mean(np.abs(estimator.predict(val_x) - val_y))))
        trial.set_user_attr("mae_per_fold", errors)
        return float(np.mean(errors))

    study.optimize(objective, n_trials=trials, n_jobs=1)
    return {
        "folds": receipts,
        "criterion": "Mean of March and April MAE, one-hour leads on hourly origins",
        "winner": study.best_params,
        "winner_value": study.best_value,
        "trials": [
            {
                "n": t.number,
                "params": t.params,
                "score": t.value,
                "folds": t.user_attrs["mae_per_fold"],
            }
            for t in study.trials
        ],
    }


def ordered(raw: np.ndarray) -> np.ndarray:
    if raw.ndim != 2 or raw.shape[1] != 3 or not np.isfinite(raw).all():
        raise ValueError("Expect three finite quantiles")
    return np.sort(np.maximum(raw, 0), axis=1)


def adjustment(y: np.ndarray, q: np.ndarray) -> float:
    if len(q) != len(y) or (y < 0).any():
        raise ValueError("Invalid quantile calibration inputs")
    return radius(np.maximum.reduce([q[:, 0] - y, y - q[:, 2], np.zeros_like(y)]))


def coverage(y: np.ndarray, q: np.ndarray, delta: float = 0) -> dict:
    lo = np.maximum(q[:, 0] - delta, 0)
    hi = q[:, 2] + delta
    return {
        "n": len(y),
        "coverage": float(np.mean((lo <= y) & (y <= hi))),
        "mean_width": float(np.mean(hi - lo)),
        "pinball_05": float(mean_pinball_loss(y, lo, alpha=0.05)),
        "pinball_50": float(mean_pinball_loss(y, q[:, 1], alpha=0.5)),
        "pinball_95": float(mean_pinball_loss(y, hi, alpha=0.95)),
    }


def quantiles(cfg: Settings, f: Features, root: Path) -> dict:
    """Estimate .05, .50 and .95 conditional quantiles, sort crossings, reserve calibration."""
    t, z = f.rows("train", 60, max_rows=cfg.study.max_train_rows)
    y = f.target(t, z, 4)
    x = f.design(t, z, 60)
    root.mkdir(parents=True, exist_ok=True)
    estimators = []
    for alpha in (0.05, 0.5, 0.95):
        tree = fit_lightgbm(x, y, cfg.study.seed, cfg.threads, objective="quantile", alpha=alpha)
        tree.booster_.save_model(str(root / f"q{int(alpha * 100)}.txt"))
        estimators.append(tree)
    del x, y

    def batch(t: np.ndarray, z: np.ndarray) -> np.ndarray:
        prediction = np.empty((len(t), 3))
        for start in range(0, len(t), 32768):
            index = slice(start, start + 32768)
            frame = f.design(t[index], z[index], 60)
            prediction[index] = np.stack([model.predict(frame) for model in estimators], axis=-1)
        return prediction

    t, z = f.rows("validation", 60)
    val = coverage(f.target(t, z, 4), ordered(batch(t, z)))
    t, z = f.rows("calibration", 60)
    delta = adjustment(f.target(t, z, 4), ordered(batch(t, z)))
    t, z = f.rows("test", 60)
    y = f.target(t, z, 4)
    raw = batch(t, z)
    q = ordered(raw)
    airport = f.panel.zones.zone_id.isin([1, 132, 138]).to_numpy()[z]
    return {
        "horizon": 60,
        "validation": val,
        "raw_crossing_fraction": float((np.diff(raw, axis=1) < 0).any(axis=1).mean()),
        "radius": delta,
        "median_errors": losses(y, q[:, 1]),
        "ordered": coverage(y, q),
        "calibrated": coverage(y, q, delta),
        "calibrated_airports": coverage(y[airport], q[airport], delta),
    }
