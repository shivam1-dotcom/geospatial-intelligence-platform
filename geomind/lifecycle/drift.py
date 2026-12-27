"""Separate input movement, performance deterioration and conditional error shifts."""

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import wasserstein_distance

from geomind.forecasting.metrics import EDGES

SAMPLE = 32768
REPEATS = 2000
THRESHOLD = 0.10
INPUTS = ("lag15", "last60", "std60", "ema", "day", "week", "neighbor_lag", "neighbor_trend")
COLUMNS = (*INPUTS, "forecast")


@dataclass(frozen=True)
class Errors:
    """One record per historical issue-zone, grouped by local issue date."""

    day: np.ndarray
    prediction: np.ndarray
    observed: np.ndarray

    def totals(self) -> tuple[np.ndarray, np.ndarray]:
        if (
            self.prediction.shape != self.observed.shape
            or self.day.shape != self.observed.shape
            or self.day.ndim != 1
            or not len(self.day)
            or min(self.prediction.min(), self.observed.min()) < 0
            or not np.isfinite(self.prediction + self.observed).all()
        ):
            raise ValueError("Expected aligned finite, nonnegative counts")
        _, day = np.unique(self.day, return_inverse=True)
        bins = np.digitize(self.prediction, EDGES)
        shape = int(day.max()) + 1, len(EDGES) + 1
        count = np.zeros(shape, dtype=np.int64)
        errors = np.zeros(shape, dtype=float)
        np.add.at(count, (day, bins), 1)
        np.add.at(errors, (day, bins), self.prediction.astype(float) - self.observed)
        return count, errors


def _blocks(n: int, rng: np.random.Generator) -> np.ndarray:
    starts = rng.integers(n, size=(REPEATS, (n + 1) // 2))
    return np.stack([starts, (starts + 1) % n], axis=2).reshape(REPEATS, -1)[:, :n]


def conditional(reference: Errors, current: Errors, seed: int) -> dict:
    """Compare forecast minus observation, standardized to the reference forecast mix."""
    n0, e0 = reference.totals()
    n1, e1 = current.totals()
    mask = (
        (n0.sum(axis=0) >= 100)
        & (n1.sum(axis=0) >= 100)
        & (n0.min(axis=0) > 0)
        & (n1.min(axis=0) > 0)
    )
    weights = n0[:, mask].sum(axis=0).astype(float)
    delta = None
    bounds = None
    band_data = []
    reference_mae = float(np.abs(reference.prediction.astype(float) - reference.observed).mean())
    support = dict(reference=int(n0[:, mask].sum()), current=int(n1[:, mask].sum()))
    signal = False
    if mask.any():
        weights /= weights.sum()
        mean0 = e0[:, mask].sum(axis=0) / n0[:, mask].sum(axis=0)
        mean1 = e1[:, mask].sum(axis=0) / n1[:, mask].sum(axis=0)
        delta = float((mean1 - mean0) @ weights)
        for j, k in enumerate(np.flatnonzero(mask)):
            band_data.append(
                dict(
                    band=int(k),
                    weight=float(weights[j]),
                    reference=float(mean0[j]),
                    current=float(mean1[j]),
                    n_reference=int(n0[:, k].sum()),
                    n_current=int(n1[:, k].sum()),
                )
            )
        if min(len(n0), len(n1)) >= 6:
            rng = np.random.default_rng(seed)

            def replicates(count: np.ndarray, error: np.ndarray) -> np.ndarray:
                days = _blocks(len(count), rng)
                by_band = error[:, mask][days].sum(axis=1) / count[:, mask][days].sum(axis=1)
                return by_band @ weights

            before = replicates(n0, e0)
            after = replicates(n1, e1)
            bounds = np.quantile(after - before, [0.025, 0.975]).tolist()
            signal = bool(
                (bounds[0] > 0 or bounds[1] < 0) and abs(delta) > THRESHOLD * reference_mae
            )
    return dict(
        delta=delta,
        interval=bounds,
        threshold=THRESHOLD * reference_mae,
        signal=signal,
        bands=band_data,
        support=support,
        reference_days=len(n0),
        current_days=len(n1),
    )


def movement(reference: pd.DataFrame, current: pd.DataFrame) -> tuple[dict, Any]:
    """Check Evidently's normalized distances against SciPy on the same finite sample."""
    from evidently import DataDefinition, Dataset, Report
    from evidently.presets import DataDriftPreset

    for frame in (reference, current):
        if (
            tuple(frame.columns) != COLUMNS
            or not len(frame)
            or not np.isfinite(frame.to_numpy()).all()
        ):
            raise ValueError("Incomplete monitoring inputs")
    definition = DataDefinition(numerical_columns=list(COLUMNS))
    preset = DataDriftPreset(
        columns=list(COLUMNS), method="wasserstein", threshold=THRESHOLD, include_tests=False
    )
    result = Report([preset]).run(
        current_data=Dataset.from_pandas(current, data_definition=definition),
        reference_data=Dataset.from_pandas(reference, data_definition=definition),
    )
    metrics = result.dict()["metrics"]
    columns = {m["config"]["column"]: m["value"] for m in metrics if m["config"].get("column")}
    if set(columns) != set(COLUMNS):
        raise ValueError("Missing Evidently comparison")
    details = []
    for name in COLUMNS:
        x, y = reference[name], current[name]
        score = float(columns[name])
        expected = wasserstein_distance(x, y) / max(float(np.std(x)), 0.001)
        if not np.isclose(score, expected, rtol=2e-6, atol=1e-7):
            raise ValueError(f"Unexpected drift metric for {name}")
        details.append(
            dict(
                column=name,
                distance=score,
                signal=score >= THRESHOLD,
                reference_mean=float(x.mean()),
                current_mean=float(y.mean()),
                missing_reference=int(x.isna().sum()),
                missing_current=int(y.isna().sum()),
            )
        )
    return dict(
        n_reference=len(reference), n_current=len(current), threshold=THRESHOLD, columns=details
    ), result
