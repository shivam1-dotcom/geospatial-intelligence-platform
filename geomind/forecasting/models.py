"""Portable count models. Keep coefficients as JSON and boosters as native text."""

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import pandas as pd
from sklearn.linear_model import PoissonRegressor
from sklearn.preprocessing import StandardScaler

from geomind.io import read_json, write_json


class Predictor(Protocol):
    def predict(self, x: pd.DataFrame) -> np.ndarray: ...


@dataclass
class LogLinear:
    columns: list[str]
    mean: list[float]
    scale: list[float]
    beta: list[float]
    intercept: float

    @classmethod
    def fit(cls, x: pd.DataFrame, y: np.ndarray) -> "LogLinear":
        # Stabilize large count features under a log link and standardize on training data.
        cols = [
            "sin_clock",
            "cos_clock",
            "sin_week",
            "cos_week",
            "weekend",
            "holiday",
            "peak",
            "lag15",
            "last60",
            "ema",
            "day",
            "week",
            "area_km2",
            "airport_km",
        ]
        if "neighbor_lag" in x:
            cols.append("neighbor_lag")
        values = cls.matrix(x, cols)
        scaler = StandardScaler()
        reg = PoissonRegressor(alpha=0.05, max_iter=300, tol=1e-6)
        reg.fit(scaler.fit_transform(values), y)
        return cls(
            cols,
            scaler.mean_.tolist(),
            scaler.scale_.tolist(),
            reg.coef_.tolist(),
            float(reg.intercept_),
        )

    @staticmethod
    def matrix(x: pd.DataFrame, columns: list[str]) -> np.ndarray:
        a = x[columns].to_numpy(dtype=float, copy=True)
        a[:, 7:] = np.log1p(np.maximum(0, a[:, 7:]))
        return a

    def predict(self, x: pd.DataFrame) -> np.ndarray:
        a = (self.matrix(x, self.columns) - self.mean) / self.scale
        return np.exp(np.clip(a @ self.beta + self.intercept, -18, 12))

    def save(self, path: Path) -> None:
        write_json(path, asdict(self))

    @classmethod
    def load(cls, path: Path) -> "LogLinear":
        return cls(**read_json(path))


def fit_lightgbm(
    x: pd.DataFrame, y: np.ndarray, seed: int, threads: int, rounds: int = 120, **kwargs
):
    import lightgbm as lgb

    params: dict[str, Any] = {
        "objective": "poisson",
        "learning_rate": 0.085,
        "num_leaves": 48,
        "min_child_samples": 65,
        "reg_lambda": 2.0,
        "feature_fraction": 0.9,
        "random_state": seed,
        "n_estimators": rounds,
        "deterministic": True,
        "force_col_wise": True,
        "verbosity": -1,
        "n_jobs": threads,
    } | kwargs
    model = lgb.LGBMRegressor(**params)
    model.fit(x, y)
    return model
