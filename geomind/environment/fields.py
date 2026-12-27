"""Distance-based point interpolation with a finite empirical support envelope."""

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.optimize import nnls
from scipy.spatial import Delaunay, QhullError
from scipy.spatial.distance import cdist
from scipy.stats import rankdata

from geomind.environment.observations import DATES
from geomind.geospatial.zones import NY_METRIC

PROJECT = Transformer.from_crs(4326, NY_METRIC, always_xy=True)
METHODS = ("mean", "nearest", "idw_1", "idw_2", "idw_3", "ordinary_kriging")
MAX_NEAREST_KM = 12
MIN_NEIGHBOURS = 4
SEARCH_KM = 25


def panel(df: pd.DataFrame, value: str) -> tuple[list[dict], np.ndarray, np.ndarray]:
    stations = df.drop_duplicates("station").set_index("station").sort_index()
    points = (
        np.column_stack(PROJECT.transform(stations.lon.to_list(), stations.lat.to_list())) / 1000
    )
    columns = [
        {"id": k, "name": r["name"], "point": [r.lon, r.lat]} for k, r in stations.iterrows()
    ]
    z = df.pivot(index="date", columns="station", values=value).reindex(
        index=DATES, columns=stations.index
    )
    return columns, points, z.to_numpy(dtype=float)


@dataclass(frozen=True)
class Variogram:
    """Exponential semivariogram for h>0. Scale in km, variance in squared physical units."""

    nugget: float
    partial_sill: float
    scale_km: float

    def __post_init__(self) -> None:
        if (
            not np.isfinite([self.nugget, self.partial_sill, self.scale_km]).all()
            or self.nugget < 0
            or self.partial_sill < 0
            or self.scale_km <= 0
        ):
            raise ValueError("Invalid exponential covariance")

    def covariance(self, d: np.ndarray) -> np.ndarray:
        return self.partial_sill * np.exp(-d / self.scale_km)

    def summary(self) -> dict:
        return {**asdict(self), "range_95_km": float(-self.scale_km * np.log(0.05))}


def fit(
    loc: np.ndarray, z: np.ndarray, permutations: int = 0, seed: int = 42
) -> tuple[Variogram, dict]:
    """Pairwise Gaussian-consistent median scale, then weighted nonnegative least squares."""
    if loc.ndim != 2 or loc.shape[1] != 2 or z.ndim != 2 or z.shape[1] != len(loc):
        raise ValueError("Incompatible station arrays")
    d = cdist(loc, loc)
    i, j = np.triu_indices(len(loc), 1)
    diff = np.abs(z[:, i] - z[:, j])
    overlap = np.isfinite(diff).sum(0)
    usable = (overlap >= 45) & (d[i, j] > 0.05)
    if usable.sum() < 10:
        raise ValueError("Insufficient spatial pairs with overlapping readings")
    i, j, overlap = i[usable], j[usable], overlap[usable]
    dist = d[i, j]
    y = 0.5 * (np.nanmedian(diff[:, usable], axis=0) / 0.6744897501960817) ** 2
    weights = np.sqrt(overlap / overlap.mean())
    best = None
    for h in np.geomspace(0.25, max(dist.max(), 1.0), 64):
        x = np.stack([np.ones(len(dist)), 1 - np.exp(-dist / h)], axis=1)
        coef, resid = nnls(x * weights[:, None], y * weights)
        if best is None or resid < best[0]:
            best = (resid, Variogram(float(coef[0]), float(coef[1]), float(h)))
    if best is None:
        raise ValueError("Failed to fit spatial covariance")
    err, g = best
    # Permute coordinates of whole stations, preserving dependence among pairs.
    active = np.unique(np.r_[i, j])

    def unit_rank(a: np.ndarray) -> np.ndarray:
        rank = rankdata(a)
        rank -= rank.mean()
        return rank / max(float(np.linalg.norm(rank)), 1e-12)

    ranks = unit_rank(y)
    rho = float(unit_rank(dist) @ ranks)
    p = None
    if permutations:
        rng = np.random.default_rng(seed)
        index = np.arange(len(loc))
        exceed = 0
        for _ in range(permutations):
            index[active] = rng.permutation(active)
            statistic = unit_rank(d[index[i], index[j]]) @ ranks
            exceed += int(statistic >= rho - 1e-12)
        p = (1 + exceed) / (1 + permutations)
    bands = []
    for low, high in zip((0, 5, 10, 20, 30, 45), (5, 10, 20, 30, 45, np.inf), strict=True):
        keep = (dist >= low) & (dist < high)
        if np.any(keep):
            bands.append(
                {
                    "from_km": low,
                    "to_km": high if np.isfinite(high) else None,
                    "pairs": int(keep.sum()),
                    "median_gamma": float(np.median(y[keep])),
                    "median_km": float(np.median(dist[keep])),
                }
            )
    return g, {
        "sites": len(active),
        "pairs": len(dist),
        "bands": bands,
        "minimum_overlap": int(overlap.min()),
        "maximum_distance_km": float(dist.max()),
        "rho": rho,
        "permutations": permutations,
        "seed": seed,
        "one_sided_p": p,
        "weighted_rmse": float(err / np.sqrt(len(dist))),
    }


def support(loc: np.ndarray, query: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Require interpolation inside the hull, proximity and several nearby observations."""
    if loc.ndim != 2 or loc.shape[1] != 2 or query.ndim != 2 or query.shape[1] != 2 or not len(loc):
        raise ValueError("Need nonempty station coordinates in km")
    d = cdist(query, loc)
    nearest = d.min(axis=1)
    n = (d <= SEARCH_KM).sum(axis=1)
    inside = np.zeros(len(query), dtype=bool)
    if len(loc) >= MIN_NEIGHBOURS:
        try:
            inside = Delaunay(loc).find_simplex(query) >= 0
        except QhullError:
            pass
    return inside & (nearest <= MAX_NEAREST_KM) & (n >= MIN_NEIGHBOURS), nearest, n


def weights(
    loc: np.ndarray, query: np.ndarray, method: str, model: Variogram | None = None
) -> tuple[np.ndarray, np.ndarray | None]:
    """Rows are targets. Both arrays must use the same planar kilometre system."""
    if (
        method not in METHODS
        or not len(loc)
        or not np.isfinite(loc).all()
        or not np.isfinite(query).all()
    ):
        raise ValueError("Unknown interpolator or invalid locations")
    d = cdist(query, loc)
    variance = None
    if method == "mean":
        w = np.full_like(d, 1 / len(loc))
    elif method == "nearest":
        w = np.eye(len(loc))[d.argmin(1)]
    elif method.startswith("idw_"):
        weight = np.maximum(d, 1e-8) ** -int(method[-1])
        w = weight / weight.sum(axis=1, keepdims=True)
    else:
        if model is None or model.partial_sill + model.nugget <= 0:
            raise ValueError("Kriging requires positive fitted variance")
        if len(np.unique(loc, axis=0)) != len(loc):
            raise ValueError("Merge coincident station sites")
        # Ordinary kriging with sum-to-one constraint and independent site noise.
        cov = model.covariance(cdist(loc, loc)) + np.eye(len(loc)) * model.nugget
        aug = np.ones((len(loc) + 1, len(loc) + 1))
        aug[:-1, :-1] = cov
        aug[-1, -1] = 0
        target = model.covariance(d)
        sol = np.linalg.solve(aug, np.c_[target, np.ones(len(query))].T).T
        w = sol[:, :-1]
        variance = model.partial_sill + model.nugget - (w * target).sum(1) - sol[:, -1]
        if np.any(variance < -1e-8):
            raise ValueError("Negative conditional variance")
        variance = variance.clip(min=0)
    # At an observed coordinate, return that reading even with a nonzero nugget.
    if method != "mean":
        same = d < 1e-8
        hit = same.any(1)
        w[hit] = same[hit] / same[hit].sum(1, keepdims=True)
        if variance is not None:
            variance[hit] = 0
    if not np.allclose(w.sum(axis=1), 1):
        raise ValueError("Point weights fail constant reproduction")
    return w, variance
