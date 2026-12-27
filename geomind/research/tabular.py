"""Tabular comparisons. All feature sets are projections of one issue-time design."""

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import nbinom
from sklearn.ensemble import RandomForestRegressor

from geomind.forecasting.models import LogLinear, fit_lightgbm
from geomind.io import write_json

METHODS = ("lightgbm", "xgboost", "catboost", "forest", "negative-binomial")
FEATURES = ("standard", "without-neighbors", "weather", "transfer", "cold-start")


def design(
    x: pd.DataFrame, t: np.ndarray, variant: str, weather: pd.DataFrame | None = None
) -> pd.DataFrame:
    if variant not in FEATURES:
        raise ValueError("Unknown feature set")
    if variant == "weather":
        if weather is None or len(x) != len(t):
            raise ValueError("Missing aligned lagged weather")
        if not all(col.startswith("lag_weather_") for col in weather.columns):
            raise ValueError("Only lagged weather columns allowed")
        if t.min() < 0 or t.max() >= len(weather):
            raise ValueError("Weather issue index outside study")
        return pd.concat([x.reset_index(drop=True), weather.iloc[t].reset_index(drop=True)], axis=1)
    if variant == "cold-start":
        return x[
            [
                "x_km",
                "y_km",
                "area_km2",
                "airport_km",
                "month",
                "weekday",
                "slot",
                "weekend",
                "holiday",
                "peak",
                "sin_clock",
                "cos_clock",
                "sin_week",
                "cos_week",
            ]
        ]
    if variant in ("without-neighbors", "transfer"):
        remove = ["neighbor_lag", "neighbor_trend"]
        if variant == "transfer":
            remove.append("zone")
        return x.drop(columns=remove)
    return x


@dataclass
class CountNB:
    """NB2 generalized linear model. Fit dispersion from training residuals only."""

    columns: list[str]
    mean: list[float]
    scale: list[float]
    beta: list[float]
    intercept: float
    dispersion: float
    ridge: float

    @classmethod
    def fit(cls, x: pd.DataFrame, y: np.ndarray, ridge: float = 0.003) -> "CountNB":
        y = np.asarray(y, dtype=np.float64)
        if not len(y) or np.any(y < 0) or not np.isfinite(y).all() or y.sum() == 0 or ridge < 0:
            raise ValueError("Require nonnegative counts with positive total and nonnegative ridge")
        warm = LogLinear.fit(x, y)
        mu = warm.predict(x)
        alpha = float(np.clip((((y - mu) ** 2 - y).sum() / max((mu**2).sum(), 1)), 0.001, 5))
        a = (LogLinear.matrix(x, warm.columns) - warm.mean) / warm.scale

        def objective(theta: np.ndarray) -> tuple[float, np.ndarray]:
            eta = a @ theta[1:] + theta[0]
            r = 1 / alpha
            # Omit terms constant in beta. logaddexp prevents overflow at extreme iterates.
            logden = np.logaddexp(eta, np.log(r))
            loss = np.mean((y + r) * logden - y * eta) + 0.5 * ridge * np.dot(theta[1:], theta[1:])
            score = (y + r) * np.exp(eta - logden) - y
            gradient = np.r_[np.mean(score), a.T @ score / len(y) + ridge * theta[1:]]
            return float(loss), gradient

        result = minimize(
            objective,
            np.r_[warm.intercept, warm.beta],
            jac=True,
            method="L-BFGS-B",
            options={"maxiter": 200, "ftol": 1e-11},
        )
        if not result.success:
            raise ValueError("Negative binomial convergence failure: " + str(result.message))
        return cls(
            warm.columns,
            warm.mean,
            warm.scale,
            result.x[1:].tolist(),
            float(result.x[0]),
            alpha,
            ridge,
        )

    def predict(self, x: pd.DataFrame) -> np.ndarray:
        a = (LogLinear.matrix(x, self.columns) - self.mean) / self.scale
        return np.exp(np.clip(a @ self.beta + self.intercept, -18, 12))

    def bounds(self, mu: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        r = 1 / self.dispersion
        p = r / (r + mu)
        return nbinom.ppf(0.05, r, p), nbinom.ppf(0.95, r, p)

    def save(self, path: Path) -> None:
        write_json(path, asdict(self))


@dataclass
class Fitted:
    kind: str
    estimator: Any
    params: dict
    threads: int

    def predict(self, x: pd.DataFrame) -> np.ndarray:
        if self.kind == "catboost":
            raw = self.estimator.predict(x, prediction_type="Exponent", thread_count=self.threads)
        else:
            raw = self.estimator.predict(x)
        values = np.asarray(raw, dtype="f")
        if values.shape != (len(x),) or not np.isfinite(values).all():
            raise ValueError("Invalid prediction")
        return np.maximum(0, values)

    def save(self, root: Path) -> None:
        root.mkdir(parents=True, exist_ok=True)
        if self.kind == "negative-binomial":
            self.estimator.save(root / "coefficients.json")
        if self.kind == "lightgbm":
            self.estimator.booster_.save_model(str(root / "lightgbm.txt"))
        if self.kind == "xgboost":
            self.estimator.save_model(root / "xgboost.ubj")
        if self.kind == "catboost":
            self.estimator.save_model(str(root / "catboost.cbm"))
        if self.kind == "forest":
            # Only native numeric arrays are stored. Never unpickle an experiment.
            arrays = {}
            for j, tree in enumerate(self.estimator.estimators_):
                for name in ("feature", "threshold", "children_left", "children_right", "value"):
                    arrays[f"{j}_{name}"] = getattr(tree.tree_, name)
            np.savez_compressed(root / "forest.npz", **arrays)


def forest_predict(path: Path, x: pd.DataFrame) -> np.ndarray:
    values = x.to_numpy(dtype="float32")
    if not np.isfinite(values).all():
        raise ValueError("Forest replay requires finite input")
    predicted = np.zeros(len(x))
    with np.load(path, allow_pickle=False) as arrays:
        n = len(arrays.files) // 5
        for j in range(n):
            features, threshold, left, right, means = [
                arrays[f"{j}_{name}"]
                for name in ("feature", "threshold", "children_left", "children_right", "value")
            ]
            nodes = np.zeros(len(x), dtype=int)
            for _ in range(len(left)):
                idx = np.where(left[nodes] != -1)[0]
                if not len(idx):
                    break
                here = nodes[idx]
                nodes[idx] = np.where(
                    values[idx, features[here]] <= threshold[here], left[here], right[here]
                )
            else:
                raise ValueError("Invalid tree structure")
            predicted += means[nodes, 0, 0]
    return predicted / n


def fit(
    kind: str,
    x: pd.DataFrame,
    y: np.ndarray,
    seed: int,
    threads: int,
    rounds: int = 120,
    overrides: dict | None = None,
) -> Fitted:
    params: dict[str, Any]
    overrides = overrides or {}
    if kind == "lightgbm":
        booster = fit_lightgbm(x, y, seed, threads, rounds, **overrides)
        return Fitted(kind, booster, booster.get_params(), threads)
    if kind == "negative-binomial":
        nb = CountNB.fit(x, y)
        return Fitted(
            kind, nb, {"alpha": nb.dispersion, "ridge": nb.ridge, "columns": nb.columns}, threads
        )
    if kind == "forest":
        params = {
            "n_estimators": min(rounds, 48),
            "max_depth": 16,
            "min_samples_leaf": 12,
            "max_features": 0.75,
            "max_samples": 0.4,
            "n_jobs": threads,
            "random_state": seed,
        } | overrides
        estimator = RandomForestRegressor(**params)
    elif kind == "xgboost":
        from xgboost import XGBRegressor

        params = {
            "n_estimators": rounds,
            "learning_rate": 0.09,
            "max_depth": 7,
            "min_child_weight": 20,
            "objective": "count:poisson",
            "subsample": 0.9,
            "colsample_bytree": 0.9,
            "reg_lambda": 2,
            "tree_method": "hist",
            "device": "cpu",
            "n_jobs": threads,
            "random_state": seed,
        } | overrides
        estimator = XGBRegressor(**params)
    elif kind == "catboost":
        from catboost import CatBoostRegressor

        params = {
            "iterations": rounds,
            "learning_rate": 0.09,
            "depth": 7,
            "loss_function": "Poisson",
            "verbose": False,
            "thread_count": threads,
            "random_seed": seed,
            "allow_writing_files": False,
        } | overrides
        estimator = CatBoostRegressor(**params)
    else:
        raise ValueError(f"Unknown regressor {kind}")
    estimator.fit(x, y)
    return Fitted(kind, estimator, params, threads)
