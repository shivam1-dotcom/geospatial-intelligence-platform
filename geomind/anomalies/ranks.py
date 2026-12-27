"""Disjoint per-location reference periods for detector tails and ensemble rarity."""

import numpy as np

METHODS = ("z", "mad", "isolation", "lof", "svm", "dense", "lstm", "cusum", "spatial")
COLUMNS = (*METHODS, "ensemble")
FAMILIES = (("z", "mad"), ("isolation", "lof", "svm"), ("dense", "lstm"), ("cusum",), ("spatial",))
ALPHA = 0.01


def rank(reference: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Numerator of the finite sample upper tail rank. Treat ties conservatively."""
    if (
        reference.ndim != 2
        or values.ndim != 2
        or reference.shape[1] != values.shape[1]
        or not 1 <= len(reference) < 65535
        or not np.isfinite(reference).all()
        or not np.isfinite(values).all()
    ):
        raise ValueError("Need compatible finite observations for each comparison")
    sorted_values = np.sort(reference, axis=0)
    out = np.empty(values.shape, dtype="uint16")
    for j, row in enumerate(sorted_values.T):
        out[:, j] = len(row) + 1 - np.searchsorted(row, values[:, j], side="left")
    return out


def combine(ranks: np.ndarray, denominator: int) -> np.ndarray:
    if (
        ranks.shape[-1] != len(METHODS)
        or denominator < 2
        or np.any(ranks < 1)
        or np.any(ranks > denominator)
        or not np.isfinite(ranks).all()
    ):
        raise ValueError("Invalid detector ranks")
    strength = -np.log(ranks.astype("float64") / denominator)
    terms = [strength[..., [METHODS.index(m) for m in group]].mean(-1) for group in FAMILIES]
    return np.mean(terms, axis=0)


def calibrate(
    raw: np.ndarray, first: int, second: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if raw.ndim != 3 or raw.shape[2] != len(METHODS) or not 0 < first < second < len(raw):
        raise ValueError("Require two disjoint periods before the test")
    base = raw[:first]
    ranks = np.stack([rank(base[:, :, i], raw[first:, :, i]) for i in range(len(METHODS))], axis=2)
    score = combine(ranks, first + 1)
    end = second - first
    composite = rank(score[:end], score[end:])
    return (
        np.concatenate([ranks[end:], composite[..., None]], axis=2),
        score[:end],
        np.array([first + 1] * len(METHODS) + [end + 1], dtype=int),
    )


def individual(
    reference: np.ndarray, ensemble: np.ndarray, zones: np.ndarray, test: np.ndarray
) -> np.ndarray:
    """Reproduce full-batch ranks at individual points, including isolated perturbations."""
    if (
        reference.ndim != 3
        or test.shape != (len(zones), len(METHODS))
        or ensemble.ndim != 2
        or reference.shape[1] != ensemble.shape[1]
        or not np.isfinite(test).all()
        or np.any(zones < 0)
        or np.any(zones >= reference.shape[1])
    ):
        raise ValueError("Counterfactual rows differ from calibration support")
    ranks = np.zeros((len(test), len(COLUMNS)), dtype="uint16")
    for j in np.unique(zones):
        active = zones == j
        scores = rank(reference[:, j, :], test[active])
        strength = combine(scores, len(reference) + 1)
        ranks[active, :-1] = scores
        ranks[active, -1] = rank(ensemble[:, [j]], strength[:, None]).ravel()
    return ranks


def review(tail: np.ndarray, delta: np.ndarray, z: np.ndarray, cutoff: float = ALPHA) -> np.ndarray:
    if tail.shape != z.shape or delta.shape != z.shape or not 0 < cutoff < 1:
        raise ValueError("Invalid review inputs")
    return (tail <= cutoff) & (np.abs(delta) >= 4) & (np.abs(z) >= 1.5)


def severity(tail: np.ndarray) -> np.ndarray:
    """0–100 transform. Each 10× reduction in historical tail share adds 33⅓ points."""
    if not np.isfinite(tail).all() or (tail <= 0).any() or (tail > 1).any():
        raise ValueError("Invalid rarity")
    return np.minimum(100, -np.log10(tail) * 100 / 3)
