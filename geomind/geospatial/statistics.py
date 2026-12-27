"""Spatial dependence diagnostics with explicit weights and seeded randomization."""

from typing import Any, Literal

import geopandas as gpd
import numpy as np
from scipy.sparse import csr_matrix
from scipy.spatial.distance import cdist

from geomind.geospatial.zones import NY_METRIC

Mode = Literal["queen", "distance", "knn"]


def weights(
    zones: gpd.GeoDataFrame, mode: Mode = "knn", k: int = 5, radius_m: float = 4000
) -> np.ndarray:
    """Row-normalize weights. Islands have zero rows and no local significance."""
    z = zones.to_crs(NY_METRIC).reset_index(drop=True)
    if len(z) < 2:
        raise ValueError("At least two zones required")
    if mode == "queen":
        w = np.zeros((len(z), len(z)))
        i, j = z.sindex.query(z.geometry, predicate="intersects")
        w[i, j] = 1
        np.fill_diagonal(w, 0)
    else:
        pts = z.representative_point()
        xy = np.column_stack((pts.x, pts.y))
        d = cdist(xy, xy)
        np.fill_diagonal(d, np.inf)
        if mode == "knn":
            if k < 1:
                raise ValueError("k must be positive")
            w = np.zeros_like(d)
            np.put_along_axis(w, np.argsort(d, kind="stable")[:, : min(k, len(z) - 1)], 1, axis=1)
        elif mode == "distance" and radius_m > 0:
            w = np.where(d <= radius_m, 1 / np.maximum(1, d), 0)
        else:
            raise ValueError("Unknown weights or invalid threshold")
    totals = w.sum(axis=1, keepdims=True)
    return np.divide(w, totals, out=np.zeros_like(w), where=totals > 0)


def fdr(p: np.ndarray) -> np.ndarray:
    """Benjamini-Hochberg adjusted p values, in original order."""
    order = np.argsort(p)
    out = np.empty(len(p))
    sorted_q = p[order] * len(p) / np.arange(1, len(p) + 1)
    out[order] = np.clip(np.minimum.accumulate(sorted_q[::-1])[::-1], 0, 1)
    return out


def spatial_tests(
    values: np.ndarray, w: np.ndarray, permutations: int = 999, seed: int = 42
) -> dict[str, Any]:
    """Unconditional random labelling null for global and local statistics."""
    x = np.asarray(values, dtype=float)
    n = len(x)
    if n < 3 or w.shape != (n, n) or not np.isfinite(x).all() or x.std() == 0 or w.sum() <= 0:
        raise ValueError("Require finite, varying observations and a nonempty graph")
    if permutations < 9 or permutations > 9999 or np.any(w < 0) or np.diag(w).any():
        raise ValueError("Invalid permutation budget or weights")
    rng = np.random.default_rng(seed)
    z = (x - x.mean()) / x.std()
    sims = np.column_stack([z] + [rng.permutation(z) for _ in range(permutations)])
    lag = csr_matrix(w) @ sims
    lisa = sims * lag
    moran = lisa.sum(axis=0) / w.sum()
    degree = w.sum(axis=0) + w.sum(axis=1)
    geary = (
        (n - 1)
        * ((degree[:, None] * sims**2).sum(axis=0) - 2 * lisa.sum(axis=0))
        / (2 * w.sum() * n)
    )
    star = (w > 0).astype(float) + np.eye(n)
    count = star.sum(axis=1)
    denom = np.sqrt(count * (n - count) / (n - 1))
    gi = (csr_matrix(star) @ sims) / np.where(denom > 0, denom, 1)[:, None]

    def p_value(a: np.ndarray, expected: float | np.ndarray) -> np.ndarray:
        diff = np.abs(a - expected)
        return (1 + (diff[..., 1:] >= diff[..., 0:1] - 1e-12).sum(axis=-1)) / (permutations + 1)

    local_q = fdr(p_value(lisa, -w.sum(axis=1, keepdims=True) / (n - 1)))
    gi_q = fdr(np.where((count == n) | (count == 1), 1.0, p_value(gi, 0.0)))
    return {
        "moran_i": float(moran[0]),
        "moran_p": float(p_value(moran, -1 / (n - 1))),
        "geary_c": float(geary[0]),
        "geary_p": float(p_value(geary, 1.0)),
        "permutations": permutations,
        "islands": int((count == 1).sum()),
        "local": [
            {
                "local_i": float(lisa[i, 0]),
                "local_q": float(local_q[i]),
                "gi_z": float(gi[i, 0]) if 1 < count[i] < n else None,
                "gi_q": float(gi_q[i]),
                "quadrant": ("H" if z[i] > 0 else "L") + ("H" if lag[i, 0] > 0 else "L")
                if count[i] > 1
                else None,
            }
            for i in range(n)
        ],
    }


def cluster_points(
    xy: np.ndarray, method: str = "dbscan", *, scale: float = 300, k: int = 5
) -> np.ndarray:
    """Cluster original point coordinates in metres, or standardized descriptive features."""
    from sklearn.cluster import DBSCAN, HDBSCAN, KMeans

    algorithms = {
        "dbscan": DBSCAN(eps=scale, min_samples=k),
        "hdbscan": HDBSCAN(min_cluster_size=k),
        "kmeans": KMeans(n_clusters=k, random_state=42, n_init=10),
    }
    if method not in algorithms:
        raise ValueError("Unknown clustering method")
    return algorithms[method].fit_predict(xy)


def density(xy: np.ndarray, query: np.ndarray, bandwidth_m: float) -> np.ndarray:
    """Kernel estimate in events per square km for actual projected event points."""
    from sklearn.neighbors import KernelDensity

    model = KernelDensity(bandwidth=bandwidth_m).fit(xy)
    return np.exp(model.score_samples(query)) * len(xy) * 1e6
