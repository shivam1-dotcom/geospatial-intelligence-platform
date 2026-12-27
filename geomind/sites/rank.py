"""Multi-criteria screening and deterministic sensitivity analysis."""

from dataclasses import dataclass

import numpy as np

# Saaty random indices for matrix orders 1–11. See docs/SITES.md.
RANDOM_INDEX = (0.0, 0.0, 0.0, 0.58, 0.90, 1.12, 1.24, 1.32, 1.41, 1.45, 1.49, 1.51)
SAMPLES = 512
SEED = 42


def weights(raw: np.ndarray) -> np.ndarray:
    x = np.asarray(raw, dtype=float)
    if x.ndim != 1 or not np.isfinite(x).all() or (x < 0).any() or x.sum() <= 0:
        raise ValueError("Provide non-negative weights with a positive sum")
    return x / x.sum()


def ahp(matrix: np.ndarray) -> tuple[np.ndarray, float]:
    """Principal right eigenvector of a bounded positive reciprocal comparison matrix."""
    a = np.asarray(matrix, dtype=float)
    if (
        a.ndim != 2
        or a.shape[0] != a.shape[1]
        or not 1 <= len(a) < len(RANDOM_INDEX)
        or not np.all(np.isfinite(a))
        or a.min() < 1 / 9 - 1e-7
        or a.max() > 9
        or not np.allclose(a * a.T, 1, atol=1e-5)
        or not np.allclose(a.diagonal(), 1)
    ):
        raise ValueError(
            "Require a reciprocal AHP matrix, unit diagonal and comparisons from 1/9 to 9"
        )
    values, vectors = np.linalg.eig(a)
    best = int(np.argmax(values.real))
    n = len(a)
    index = max(0.0, float(values[best].real) - n) / max(1, n - 1)
    ratio = index / RANDOM_INDEX[n] if n >= 3 else 0.0
    if ratio > 0.10:
        raise ValueError(f"Pairwise priorities conflict (consistency ratio {ratio:.3f} above 0.10)")
    return weights(np.abs(vectors[:, best].real)), ratio


@dataclass(frozen=True)
class Decision:
    """Rows are eligible sites. Positive signs reward high values, negative signs low values."""

    values: np.ndarray
    signs: np.ndarray

    def __post_init__(self) -> None:
        if (
            self.values.ndim != 2
            or len(self.values) < 1
            or self.signs.shape != (self.values.shape[1],)
            or not np.isin(self.signs, [-1, 1]).all()
            or not np.isfinite(self.values).all()
            or (self.values < 0).any()
        ):
            raise ValueError("Invalid decision matrix")

    @property
    def normalized(self) -> np.ndarray:
        span = np.ptp(self.values, axis=0)
        unit = np.divide(
            self.values - self.values.min(axis=0),
            span,
            out=np.full(self.values.shape, 0.5),
            where=span > 0,
        )
        return np.where(self.signs > 0, unit, 1 - unit)

    def scores(self, prior: np.ndarray, method: str) -> np.ndarray:
        w = np.atleast_2d(prior)
        if (
            not np.isfinite(w).all()
            or (w < 0).any()
            or w.shape[1] != len(self.signs)
            or (w.sum(axis=1) <= 0).any()
        ):
            raise ValueError("Invalid preference dimensions")
        w = w / w.sum(axis=1, keepdims=True)
        if method == "weighted":
            return w @ self.normalized.T
        if method != "topsis":
            raise ValueError("Use weighted or topsis")
        norm = np.linalg.norm(self.values, axis=0)
        x = self.values / np.where(norm > 0, norm, 1) * self.signs
        ideal = np.sqrt(np.maximum((w**2) @ ((x - x.max(axis=0)) ** 2).T, 0))
        opposite = np.sqrt(np.maximum((w**2) @ ((x - x.min(axis=0)) ** 2).T, 0))
        return np.divide(
            opposite, ideal + opposite, out=np.full_like(ideal, 0.5), where=(ideal + opposite) > 0
        )


def analyze(
    decision: Decision, w: np.ndarray, method: str, ids: list[int], samples: int = SAMPLES
) -> dict:
    """Conditional stability under independent ±30% changes in stated priorities."""
    if not 20 <= samples <= 5000 or len(ids) != len(decision.values) or len(set(ids)) != len(ids):
        raise ValueError("Expected distinct candidates and 20–5000 runs")
    w = weights(w)
    rng = np.random.default_rng(SEED)
    variants = w * rng.uniform(0.7, 1.3, (samples, len(w)))
    trials = np.vstack((w, variants))
    results = decision.scores(trials, method)
    tie = np.broadcast_to(np.array(ids, dtype=np.int64), results.shape)
    order = np.lexsort((tie, -results), axis=1)
    ranks = np.argsort(order, axis=1) + 1
    rank_range = np.quantile(ranks[1:], [0.05, 0.95], axis=0, method="nearest")
    k = min(5, len(ids))
    overlap = (ranks[1:, order[0, :k]] <= k).mean(axis=1)
    # Leave each criterion out once. Differences are descriptive, never additive TOPSIS credit.
    removed = np.tile(w, (len(w), 1))
    np.fill_diagonal(removed, 0.0)
    usable = removed.sum(axis=1) > 0
    without = np.full((len(w), len(ids)), 0.5)
    if usable.any():
        without[usable] = decision.scores(removed[usable], method)
    return {
        "score": results[0],
        "rank": ranks[0],
        "order": order[0],
        "benefits": decision.normalized,
        "ablation": results[0, :, None] - without.T,
        "rank_low": rank_range[0],
        "rank_high": rank_range[1],
        "win": (ranks[1:] == 1).mean(axis=0),
        "top5": (ranks[1:] <= k).mean(axis=0),
        "stability": {
            "mean_top_set_overlap": float(overlap.mean()),
            "top_k": k,
            "samples": samples,
            "seed": SEED,
            "tie_rule": "Smaller OSM node ID",
            "perturbation": "Independent uniform 0.70–1.30 multipliers on each weight, then normalize.",
        },
    }
