"""Comparable observed windows, unpooled link calibration and paired day contrasts."""

from datetime import timedelta

import numpy as np

from geomind.research.paired import Daily
from geomind.traffic.prepare import START, TEST, TRAIN


def conformal(y: np.ndarray, pred: np.ndarray, valid: np.ndarray, level: float = 0.9) -> np.ndarray:
    if (
        not 0 < level < 1
        or y.ndim != 2
        or pred.shape != y.shape
        or valid.shape != y.shape
        or not np.all(np.isfinite(y[valid] + pred[valid]))
    ):
        raise ValueError("Invalid calibration inputs")
    widths = []
    for j in range(y.shape[1]):
        scores = np.abs(y[valid[:, j], j] - pred[valid[:, j], j])
        k = int(np.ceil((len(scores) + 1) * level))
        if k > len(scores):
            raise ValueError(f"Too few calibration observations on link {j}")
        widths.append(np.partition(scores, k - 1)[k - 1])
    return np.array(widths)


def evaluate(
    y: np.ndarray, pred: np.ndarray, valid: np.ndarray, train: int = TRAIN, test: int = TEST
) -> tuple[dict, Daily, np.ndarray]:
    if (
        not 0 < train < test < len(y)
        or not np.isfinite(pred[valid]).all()
        or not np.isfinite(y[valid]).all()
        or (pred[valid] <= 0).any()
    ):
        raise ValueError("Incomplete predictions or invalid split")
    width = conformal(y[train:test], pred[train:test], valid[train:test])
    observed = valid[test:]
    actual = y[test:].astype(float)
    err = np.where(observed, pred[test:] - actual, 0)
    n = int(observed.sum())
    totals = np.abs(err).sum(axis=1)
    counts = observed.sum(axis=1)
    days = np.arange(test, len(y)) // 96
    labels, index = np.unique(days, return_inverse=True)
    day = Daily(
        [(START.date() + timedelta(days=int(d))).isoformat() for d in labels],
        np.bincount(index, weights=totals),
        np.bincount(index, weights=counts).astype(int),
    )
    cover = (np.abs(err) <= width) & observed
    observed_values = actual[observed]
    intervals = np.minimum(pred[test:] + width, 3600) - np.maximum(pred[test:] - width, 5)
    by_link = np.divide(
        cover.sum(axis=0),
        observed.sum(axis=0),
        where=observed.sum(axis=0) > 0,
        out=np.zeros(len(width)),
    )
    seen = observed.sum(axis=0) > 0
    return (
        {
            "n": n,
            "mae_seconds": day.mae,
            "rmse_seconds": float(np.sqrt(np.square(err).sum() / n)),
            "bias_seconds": float(err.sum() / n),
            "wape": float(totals.sum() / observed_values.sum()),
            "p90_ae": float(np.quantile(np.abs(err[observed]), 0.90)),
            "coverage_90": float(cover.sum() / n),
            "min_link_coverage": float(by_link[seen].min()),
            "mean_width_seconds": float(intervals[observed].mean()),
            "daily": day.record(),
        },
        day,
        width,
    )
