"""Count losses, group diagnostics and split-conformal intervals."""

from dataclasses import dataclass

import numpy as np
from scipy.special import xlogy

from geomind.forecasting.features import Features

LEVEL = 0.90
EDGES = (0.5, 2.0, 5.0, 12.0, 30.0, 80.0, 160.0)


def radius(error: np.ndarray, level: float = LEVEL) -> float:
    if not len(error) or not np.isfinite(error).all() or not 0 < level < 1:
        raise ValueError("Invalid calibration residuals or level")
    rank = min(len(error), int(np.ceil((len(error) + 1) * level)))
    return float(np.partition(error, rank - 1)[rank - 1])


@dataclass(frozen=True)
class Intervals:
    widths: list[float]
    sizes: list[int]
    level: float = LEVEL

    @classmethod
    def fit(cls, y: np.ndarray, pred: np.ndarray, level: float = LEVEL) -> "Intervals":
        if y.shape != pred.shape or (pred < 0).any():
            raise ValueError("Invalid calibration forecasts")
        err = np.abs(y - pred)
        bins = np.digitize(pred, EDGES)
        fallback = radius(err, level)
        widths = []
        sizes = []
        for group in range(len(EDGES) + 1):
            mask = bins == group
            n = int(mask.sum())
            sizes.append(n)
            widths.append(radius(err[mask], level) if n >= 40 else fallback)
        return cls(widths, sizes, level)

    def apply(self, pred: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        radii = np.take(self.widths, np.digitize(pred, EDGES))
        return np.maximum(0, pred - radii), pred + radii


def losses(
    y: np.ndarray, pred: np.ndarray, scale: float | None = None, intervals: Intervals | None = None
) -> dict:
    y = np.asarray(y, dtype=float)
    pred = np.asarray(pred, dtype=float)
    if (
        y.shape != pred.shape
        or not len(y)
        or (y < 0).any()
        or (pred < 0).any()
        or not np.isfinite(y + pred).all()
    ):
        raise ValueError("Require finite nonnegative count vectors")
    diff = y - pred
    mae = float(np.mean(np.abs(diff)))
    positive = np.maximum(pred, 1e-6)
    scores = {
        "n": len(y),
        "mae": mae,
        "rmse": float(np.sqrt(np.mean(diff**2))),
        "wape": float(np.abs(diff).sum() / y.sum()) if y.sum() > 0 else None,
        "mase": mae / scale if scale and scale > 0 else None,
        "bias": float(-diff.mean()),
        "poisson_deviance": float(2 * np.mean(xlogy(y, y / positive) - y + positive)),
    }
    if intervals:
        lo, hi = intervals.apply(pred)
        alpha = (1 - intervals.level) / 2

        def pinball(a: np.ndarray, q: float) -> float:
            return float(np.mean(np.maximum(q * (y - a), (q - 1) * (y - a))))

        scores.update(
            coverage=float(((lo <= y) & (y <= hi)).mean()),
            mean_width=float((hi - lo).mean()),
            lower_pinball=pinball(lo, alpha),
            upper_pinball=pinball(hi, 1 - alpha),
        )
    return {k: round(v, 7) if isinstance(v, float) else v for k, v in scores.items()}


def slices(
    f: Features,
    t: np.ndarray,
    z: np.ndarray,
    y: np.ndarray,
    pred: np.ndarray,
    intervals: Intervals,
    scale: float,
) -> dict:
    zone = f.panel.zones
    demand = np.nanmean(f.c[: f.cut], axis=0)
    busy = demand[z] >= np.median(demand)
    airport = zone.zone_id.isin([1, 132, 138]).to_numpy()[z]
    masks = {
        "upper_volume_half": busy,
        "lower_volume_half": ~busy,
        "peak": f.peak[t],
        "off_peak": ~f.peak[t],
        "weekend": f.weekend[t],
        "weekday": ~f.weekend[t],
        "airports": airport,
        "observed_zero": y == 0,
    }
    masks.update({f"borough_{b}": (zone.borough.to_numpy()[z] == b) for b in zone.borough.unique()})
    return {
        name: losses(y[mask], pred[mask], scale, intervals)
        for name, mask in masks.items()
        if mask.any()
    }
