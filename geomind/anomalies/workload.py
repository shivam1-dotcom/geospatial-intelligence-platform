"""Calibrate alternative review rules to a fixed past investigation volume."""

from dataclasses import dataclass

import numpy as np

from geomind.anomalies.ranks import review

BANDS = (1, 5, 20)
METHODS = ("ensemble", "spatial", "rolling", "conditional")


def root_deviance(y: np.ndarray, mu: np.ndarray) -> np.ndarray:
    """Absolute square root of twice the Poisson log likelihood gap, including y=0."""
    if (
        y.shape != mu.shape
        or np.any(y < 0)
        or np.any(mu < 0)
        or not np.isfinite(y).all()
        or not np.isfinite(mu).all()
    ):
        raise ValueError("Nonnegative finite counts and means required")
    m = mu.astype(float).clip(min=1e-6)
    score = m - y
    valid = y > 0
    score[valid] += y[valid] * np.log(y[valid] / m[valid])
    return np.sqrt(2 * np.maximum(0, score))


def normalize(y: np.ndarray, mu: np.ndarray) -> np.ndarray:
    return (y - mu) / np.maximum(1, np.sqrt(mu))


def budget_cut(tail: np.ndarray, eligible: np.ndarray, limit: int) -> float:
    """Never split a tie. The next observable tail must exceed the count budget."""
    if (
        tail.shape != eligible.shape
        or eligible.dtype != bool
        or limit < 0
        or not np.isfinite(tail).all()
        or (tail <= 0).any()
        or (tail > 1).any()
    ):
        raise ValueError("Invalid review budget")
    values = np.sort(tail[eligible])
    if len(values) <= limit:
        return 1.0
    index = np.searchsorted(values, values[limit], side="left")
    return float(values[index - 1]) if index else 0.0


def flags(
    tail: np.ndarray, y: np.ndarray, mu: np.ndarray, z: np.ndarray, cutoff: float
) -> np.ndarray:
    if not 0 <= cutoff <= 1:
        raise ValueError("Expected a fractional cutoff")
    delta = y - mu
    if cutoff in (0, 1):
        valid = (tail <= cutoff) & (abs(delta) >= 4) & (abs(z) >= 1.5)
    else:
        valid = review(tail, delta, z, cutoff)
    return (np.sign(delta) * valid).astype("int8")


@dataclass(frozen=True)
class Deviance:
    sorted_samples: tuple[np.ndarray, ...]

    @classmethod
    def fit(cls, y: np.ndarray, mu: np.ndarray) -> "Deviance":
        values = root_deviance(y, mu)
        groups = np.digitize(mu, BANDS)
        samples = tuple(np.sort(values[groups == k]) for k in range(len(BANDS) + 1))
        if min(map(len, samples)) < 100:
            raise ValueError("Sparse calibration stratum")
        return cls(samples)

    def score(self, y: np.ndarray, mu: np.ndarray) -> np.ndarray:
        values = root_deviance(y, mu)
        groups = np.digitize(mu, BANDS)
        out = np.empty(y.shape, dtype=float)
        for k, ref in enumerate(self.sorted_samples):
            part = groups == k
            out[part] = (1 + len(ref) - np.searchsorted(ref, values[part], side="left")) / (
                len(ref) + 1
            )
        return out


def summarize(b: np.ndarray) -> dict:
    if b.ndim != 2 or len(b) % 96 or not np.isin(b, (-1, 0, 1)).all():
        raise ValueError("Expected whole summer days and directional flags")
    counts = abs(b).reshape(len(b) // 96, -1).sum(1)
    return {
        "n": int(b.size),
        "reviews": int(counts.sum()),
        "up": int((b > 0).sum()),
        "down": int((b < 0).sum()),
        "rate": float(counts.sum() / b.size),
        "by_day": counts.tolist(),
        "peak_day": int(counts.argmax() + 1),
        "july_4": int(counts[3]) if len(counts) == 31 else None,
    }


def paired(a: np.ndarray, b: np.ndarray, day: np.ndarray, seed: int = 42) -> dict:
    """Difference in proportions. Resample complete groups of paired cases by date."""
    if len(a) == 0 or day.shape != a.shape or b.shape != a.shape or a.ndim != 1:
        raise ValueError("Incompatible paired indicators")
    unique, idx = np.unique(day, return_inverse=True)
    sizes = np.bincount(idx)
    delta = np.bincount(idx, weights=a.astype(float) - b.astype(float))
    rng = np.random.default_rng(seed)
    samples = rng.integers(len(unique), size=(2000, len(unique)))
    draw = delta[samples].sum(1) / sizes[samples].sum(1)
    return {
        "difference": float(delta.sum() / len(a)),
        "q025_q975": np.quantile(draw, [0.025, 0.975]).tolist(),
        "days": len(unique),
        "seed": seed,
        "draws": len(draw),
    }
