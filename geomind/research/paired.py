"""Paired chronological evaluation utilities for aligned arrays in issue × zone order."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix


@dataclass(frozen=True)
class Daily:
    dates: list[str]
    totals: np.ndarray
    counts: np.ndarray

    def __post_init__(self) -> None:
        if (
            len(self.dates) != len(self.totals)
            or self.counts.shape != self.totals.shape
            or (self.counts <= 0).any()
            or not np.isfinite(self.totals).all()
        ):
            raise ValueError("Invalid daily sufficient statistics")

    @property
    def mae(self) -> float:
        return float(self.totals.sum() / self.counts.sum())

    def record(self) -> dict:
        """Persist numeric arrays as JSON lists, never as formatted NumPy strings."""
        return {"dates": self.dates, "totals": self.totals.tolist(), "counts": self.counts.tolist()}

    def contrast(self, other: "Daily", length: int = 3, reps: int = 5000, seed: int = 42) -> dict:
        """Paired circular moving-block bootstrap. Keep days, zones and within-day leads together."""
        if self.dates != other.dates or not np.array_equal(self.counts, other.counts):
            raise ValueError("Pair identical evaluation windows before resampling")
        n = len(self.dates)
        if length < 1 or length > n or reps < 100:
            raise ValueError("Invalid block bootstrap")
        rng = np.random.default_rng(seed)
        starts = rng.integers(0, n, size=(reps, (n + length - 1) // length))
        take = ((starts[:, :, None] + np.arange(length)) % n).reshape(reps, -1)[:, :n]
        diff = self.totals - other.totals
        draws = diff[take].sum(axis=1) / self.counts[take].sum(axis=1)
        return {
            "delta_mae": self.mae - other.mae,
            "paired_block_95": np.quantile(draws, [0.025, 0.975]).tolist(),
            "better_dates": int((diff < 0).sum()),
            "dates": n,
            "block_days": length,
            "replicates": reps,
            "seed": seed,
        }


def daily(times: pd.DatetimeIndex, truth: np.ndarray, pred: np.ndarray) -> Daily:
    if (
        times.tz is None
        or not times.is_monotonic_increasing
        or not times.is_unique
        or len(times) != len(truth)
        or truth.shape != pred.shape
        or truth.ndim != 2
    ):
        raise ValueError("Use aligned time-major zone matrices with unique aware timestamps")
    if not np.isfinite(truth).all() or not np.isfinite(pred).all():
        raise ValueError("Explicitly align valid paired rows")
    dates, which, counts = np.unique(
        times.strftime("%Y-%m-%d"), return_inverse=True, return_counts=True
    )
    residual = np.abs(pred.astype("float64") - truth).sum(axis=1)
    return Daily(dates.tolist(), np.bincount(which, weights=residual), counts * truth.shape[1])


def pool(runs: list[Daily]) -> Daily:
    if not runs or any(
        s.dates != runs[0].dates or not np.array_equal(s.counts, runs[0].counts) for s in runs
    ):
        raise ValueError("Replicates must cover identical observations")
    return Daily(runs[0].dates, np.mean([s.totals for s in runs], axis=0), runs[0].counts)


def residual_moran(
    error: np.ndarray, adjacency: np.ndarray, permutations: int = 999, seed: int = 42
) -> dict:
    """Test spatial structure in per-zone mean forecast bias using random labelling."""
    if (
        error.ndim != 2
        or adjacency.shape != (error.shape[1], error.shape[1])
        or not np.isfinite(error).all()
    ):
        raise ValueError("Provide a finite time-major error panel and matching weights")
    x = error.mean(axis=0, dtype="float64")
    x -= x.mean()
    n = len(x)
    if not x.any() or adjacency.sum() <= 0 or n < 3:
        return {"moran_i": None, "p_two_sided": None}
    scale = n / (float(adjacency.sum()) * np.dot(x, x))
    weights = csr_matrix(adjacency)
    observed = float(scale * (x @ (weights @ x)))
    rng = np.random.default_rng(seed)
    null = -1 / (n - 1)
    perm = rng.permuted(np.broadcast_to(x, (permutations, n)), axis=1)
    simulated = scale * (perm * (weights @ perm.T).T).sum(axis=1)
    p = float((1 + (np.abs(simulated - null) >= abs(observed - null)).sum()) / (permutations + 1))
    return {
        "moran_i": observed,
        "p_two_sided": p,
        "permutations": permutations,
        "weights": "queen",
        "seed": seed,
    }
