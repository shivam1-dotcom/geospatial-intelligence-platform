"""Population at observed cells and scenario thresholds."""

import numpy as np


def exposure(
    counts: np.ndarray, total: np.ndarray, population: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Return modeled eligible residents and residents at or above each cutoff per tract."""
    if (
        counts.shape[0] != len(total)
        or total.shape != population.shape
        or counts.ndim != 2
        or (counts < 0).any()
    ):
        raise ValueError("Incompatible exposure arrays")
    observed = counts.sum(axis=1)
    if np.any(observed > total) or np.any(population < 0):
        raise ValueError("Invalid exposure denominators")
    scale = np.divide(population, total, out=np.zeros(len(total), float), where=total > 0)
    supported = observed * scale
    high = counts[:, 1:][:, ::-1].cumsum(1)[:, ::-1] * scale[:, None]
    return supported, high
