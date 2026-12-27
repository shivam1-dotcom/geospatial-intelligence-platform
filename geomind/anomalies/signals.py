"""Training-only seasonal reference and 15-minute historical pickup signals."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

from geomind.config import NY

WEEK = 7 * 96
LENGTH = 8
ALLOWANCE = 0.5


def clock(t: pd.DatetimeIndex) -> np.ndarray:
    if t.tz is None or not t.is_unique or not (t[1:] - t[:-1] == pd.Timedelta(minutes=15)).all():
        raise ValueError("Use a contiguous time axis with a timezone")
    local = t.tz_convert(NY)
    if (local.minute % 15).any() or local.second.any() or local.microsecond.any():
        raise ValueError("Quarter boundaries required")
    return (local.dayofweek * 96 + local.hour * 4 + local.minute // 15).to_numpy(dtype=int)


def check_counts(y: np.ndarray) -> None:
    if (
        y.ndim != 2
        or not np.isfinite(y).all()
        or (y < 0).any()
        or not np.equal(y, np.floor(y)).all()
    ):
        raise ValueError("Require a complete panel of observed nonnegative counts")


def scale(s: np.ndarray, center: np.ndarray) -> np.ndarray:
    return np.maximum(np.maximum(s, np.sqrt(center)), 1.0)


@dataclass(frozen=True)
class Season:
    mean: np.ndarray
    sd: np.ndarray
    median: np.ndarray
    mad: np.ndarray
    support: np.ndarray

    @classmethod
    def fit(cls, y: np.ndarray, key: np.ndarray) -> "Season":
        check_counts(y)
        if len(y) != len(key) or key.ndim != 1 or key.min() < 0 or key.max() >= WEEK:
            raise ValueError("Inconsistent weekly calendar")
        n = y.shape[1]
        m, s, med, mad = (np.empty((WEEK, n), dtype=np.float32) for _ in range(4))
        counts = np.zeros(WEEK, dtype=int)
        by_slot = [np.flatnonzero(key == i) for i in range(WEEK)]
        for i in range(WEEK):
            indices = np.concatenate([by_slot[(i + j) % WEEK] for j in range(-2, 3)])
            counts[i] = len(indices)
            if len(indices) < 10:
                raise ValueError("Need at least two reference weeks")
            a = y[indices].astype(float)
            m[i] = a.mean(axis=0)
            s[i] = scale(a.std(axis=0, ddof=1), m[i])
            med[i] = np.median(a, axis=0)
            mad[i] = scale(1.4826 * np.median(abs(a - med[i]), axis=0), med[i])
        return cls(m, s, med, mad, counts)

    def arrays(self) -> dict[str, np.ndarray]:
        return {k: getattr(self, k) for k in ("mean", "sd", "median", "mad", "support")}


def update(pos: np.ndarray, neg: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    x = np.clip(z, -4, 4)
    return np.maximum(pos + x - ALLOWANCE, 0), np.maximum(neg - x - ALLOWANCE, 0)


def cusum(z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Reset after a gap and prevent an extreme observation dominating indefinitely."""
    if z.ndim != 2 or not len(z):
        raise ValueError("Expected a time by location matrix")
    pos = np.zeros(z.shape, dtype=np.float32)
    neg = np.zeros_like(pos)
    data = np.nan_to_num(z, nan=0)
    for i in range(len(z)):
        a, b = update(pos[i - 1], neg[i - 1], data[i])
        known = np.isfinite(z[i])
        pos[i] = np.where(known, a, 0.0)
        neg[i] = np.where(known, b, 0.0)
    return pos, neg


@dataclass(frozen=True)
class Batch:
    z: np.ndarray
    robust: np.ndarray
    spatial: np.ndarray
    change: np.ndarray
    sequence: np.ndarray
    features: np.ndarray


def transform(
    z: np.ndarray,
    mad: np.ndarray,
    spatial: np.ndarray,
    pos: np.ndarray,
    neg: np.ndarray,
    window: np.ndarray,
) -> Batch:
    if window.ndim != 3 or window.shape[1:] != (LENGTH, 2):
        raise ValueError("Invalid trailing feature sequence")
    # The signed inverse hyperbolic sine damps scale without erasing small changes.
    delta = z - window[:, -2, 0]
    recent = window[:, -4:-1, 0].mean(axis=1)
    x = np.column_stack([z, mad, spatial, delta, recent])
    return Batch(
        z, mad, spatial, np.maximum(pos, neg), np.arcsinh(window), np.arcsinh(x).astype("f")
    )


@dataclass(frozen=True)
class Signals:
    y: np.ndarray
    reference: Season
    key: np.ndarray
    z: np.ndarray
    spatial: np.ndarray
    pos: np.ndarray
    neg: np.ndarray

    @classmethod
    def build(
        cls, y: np.ndarray, key: np.ndarray, season: Season, weights: np.ndarray
    ) -> "Signals":
        check_counts(y)
        n = y.shape[1]
        if (
            weights.shape != (n, n)
            or np.any(weights < 0)
            or not np.allclose(weights.sum(1), 1)
            or weights.diagonal().any()
            or key.shape != (len(y),)
            or key.min() < 0
            or key.max() >= WEEK
            or season.mean.shape != (WEEK, n)
        ):
            raise ValueError("Invalid contrast geometry or calendar")
        data = y.astype("f", copy=False)
        z = (data - season.mean[key]) / season.sd[key]
        contrast = z - (csr_matrix(weights.astype("f")) @ z.T).T
        pos, neg = cusum(z)
        return cls(data, season, key, z, contrast, pos, neg)

    def batch(self, t: np.ndarray, j: np.ndarray, replace: np.ndarray | None = None) -> Batch:
        """Query arbitrary cells or independently replace only their most recent observation."""
        if (
            t.ndim != 1
            or j.shape != t.shape
            or (t < LENGTH - 1).any()
            or (t >= len(self.y)).any()
            or (j < 0).any()
            or (j >= self.y.shape[1]).any()
        ):
            raise ValueError("Out-of-range signal request")
        times = t[:, None] - np.arange(LENGTH - 1, -1, -1)
        win = np.stack([a[times, j[:, None]] for a in (self.z, self.spatial)], axis=-1)
        slot = self.key[t]
        ref = self.reference
        y = self.y[t, j]
        z, space = self.z[t, j], self.spatial[t, j]
        pos, neg = self.pos[t, j], self.neg[t, j]
        if replace is not None:
            if replace.shape != t.shape:
                raise ValueError("Wrong replacement shape")
            check_counts(replace[:, None])
            y = replace.astype("f")
            z = (y - ref.mean[slot, j]) / ref.sd[slot, j]
            space = space + (z - self.z[t, j])
            pos, neg = update(self.pos[t - 1, j], self.neg[t - 1, j], z)
            win[:, -1, 0] = z
            win[:, -1, 1] = space
        robust = (y - ref.median[slot, j]) / ref.mad[slot, j]
        return transform(z, robust, space, pos, neg, win)
