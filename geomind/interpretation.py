"""Issue-specific explanations for the archived Poisson mean, in natural log units."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from geomind.forecasting.models import LogLinear
from geomind.io import checksum, read_json

LABELS = {
    "zone": "Taxi zone identifier",
    "x_km": "Projected easting (km)",
    "y_km": "Projected northing (km)",
    "area_km2": "Zone area (km²)",
    "airport_km": "Nearest JFK or LGA anchor (km)",
    "month": "Calendar month",
    "weekday": "Day of week (Monday = 0)",
    "slot": "Local quarter (midnight = 0)",
    "weekend": "Weekend",
    "holiday": "US holiday",
    "peak": "Morning or evening peak",
    "sin_clock": "Daily cycle · sine",
    "cos_clock": "Daily cycle · cosine",
    "sin_week": "Weekly cycle · sine",
    "cos_week": "Weekly cycle · cosine",
    "lag15": "Last available 15 minutes",
    "last30": "Last available 30 minutes",
    "last60": "Last available hour",
    "mean60": "Mean quarter over prior hour",
    "std60": "Quarter variation over prior hour",
    "min60": "Smallest quarter over prior hour",
    "max60": "Largest quarter over prior hour",
    "ema": "Smoothed recent demand",
    "momentum": "Change since preceding quarter",
    "day": "Same window a day earlier",
    "week": "Same window a week earlier",
    "neighbor_lag": "Recent pickups in five nearby zones",
    "neighbor_trend": "Change in nearby pickups over 45 min",
}
NATIVE = ("poisson", "lightgbm", "xgboost")


@dataclass(frozen=True)
class Breakdown:
    features: list[str]
    weights: np.ndarray
    base: np.ndarray
    log_mean: np.ndarray
    estimate: np.ndarray
    method: str

    def check(self, expected: np.ndarray) -> dict[str, float]:
        total = self.base + self.weights.astype(np.float64).sum(axis=1)
        if (
            self.weights.shape != (len(expected), len(self.features))
            or not all(
                np.isfinite(v).all() for v in (self.log_mean, total, expected, self.estimate)
            )
            or self.estimate.shape != expected.shape
            or np.any(expected <= 0)
        ):
            raise ValueError("Invalid model contributions")
        gap = float(np.max(abs(total - self.log_mean)))
        replay = float(np.max(abs(self.estimate - expected)))
        if (
            gap > 2e-4
            or not np.allclose(self.estimate, expected, rtol=2e-6, atol=1e-6)
            or not np.allclose(np.exp(self.log_mean), self.estimate, rtol=3e-6, atol=1e-7)
        ):
            raise ValueError("Local explanation differs from the recorded model")
        return {"max_sum_error": gap, "max_prediction_error": replay}


@dataclass(frozen=True)
class Native:
    name: str
    run: str
    sha256: str
    model: Any
    threads: int = 1

    def score(self, x: pd.DataFrame) -> np.ndarray:
        if self.name == "lightgbm":
            return self.model.predict(x, num_threads=self.threads, validate_features=True)
        if self.name == "xgboost":
            return self.model.inplace_predict(x)
        return self.model.predict(x)

    def contributions(self, x: pd.DataFrame) -> Breakdown:
        estimate = self.score(x)
        if self.name == "poisson":
            glm = self.model
            values = LogLinear.matrix(x, glm.columns)
            betas = ((values - glm.mean) / glm.scale) * glm.beta
            base = np.full(len(x), glm.intercept)
            raw = base + betas.sum(axis=1)
            if np.any(raw < -18) or np.any(raw > 12):
                raise ValueError("Clipped prediction is outside the additive interpretation range")
            return Breakdown(
                glm.columns, betas, base, raw, estimate, "Standardized log-linear terms"
            )
        if self.name == "xgboost":
            import xgboost as xgb

            matrix = xgb.DMatrix(x, nthread=self.threads)
            values = self.model.predict(matrix, pred_contribs=True)
            margin = self.model.predict(matrix, output_margin=True)
        else:
            values = self.model.predict(x, pred_contrib=True, num_threads=self.threads)
            margin = self.model.predict(x, raw_score=True, num_threads=self.threads)
        return Breakdown(
            list(x.columns), values[:, :-1], values[:, -1], margin, estimate, "Exact TreeSHAP"
        )


def load_native(
    root: Path, receipt: Path, book: dict, name: str, horizon: int, threads: int = 1
) -> Native:
    if horizon not in (15, 30, 60) or name not in NATIVE:
        raise ValueError("No local decomposition for this model or horizon")
    h = str(horizon)
    if name == "xgboost":
        path = root / "xgboost" / h / "xgboost.ubj"
        challenge = book["challengers"][name]
        trained = read_json(path.parent / "run.json")
        digest = trained["files"][path.name]
        run = challenge["id"]
        if trained["id"] != challenge["members"][h]:
            raise ValueError("Incorrect challenger model version")
    else:
        trained = read_json(receipt)
        path = root / h / ("lightgbm.txt" if name == "lightgbm" else "poisson.json")
        digest = trained["artifacts"][h + "/" + path.name]
        run = book["id"]
        if trained["id"] != run:
            raise ValueError("Incorrect forecast model version")
    if trained["config"]["dataset"] != book["dataset"] or checksum(path) != digest:
        raise ValueError("Model integrity check failed")
    model: Any
    if name == "lightgbm":
        import lightgbm as lgb

        model = lgb.Booster(model_file=str(path))
    elif name == "xgboost":
        import xgboost as xgb

        model = xgb.Booster(params={"nthread": threads})
        model.load_model(path)
        model.set_param({"nthread": threads})
    else:
        model = LogLinear.load(path)
    return Native(name, run, digest, model, threads)
