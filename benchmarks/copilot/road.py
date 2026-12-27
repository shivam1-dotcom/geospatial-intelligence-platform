"""Independent route costs from a sparse graph of all feasible directed arc pairs."""

import math

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra

from benchmarks.copilot.reference import ROOT


def solve(start: tuple[float, float], end: tuple[float, float], metric: str) -> dict[str, float]:
    with np.load(ROOT / "osm-nyc/roads.npz") as archive:
        u, v, x, y, banned = (archive[k].astype("int64") for k in ("u", "v", "x", "y", "forbidden"))
        costs = archive["duration_ms" if metric == "time" else "distance_cm"].astype("d")
    m = len(u)
    links = csr_matrix((np.ones(m), (u, v)), shape=(len(x), len(x)))
    _, parts = connected_components(links, directed=True, connection="strong")
    core = parts == np.bincount(parts).argmax()

    def snap(point: tuple[float, float]) -> int:
        lon, lat = point
        radius = ((x / 1e7 - lon) * math.cos(math.radians(40.7))) ** 2 + (y / 1e7 - lat) ** 2
        return int(np.where(core, radius, np.inf).argmin())

    a, b = snap(start), snap(end)
    # Each original directed arc becomes a graph node. Connect the source once.
    # Use vectorized integer IDs for a turn ban lookup and retain exact cm or ms.
    order = np.argsort(u, kind="stable")
    left = np.searchsorted(u, v, sorter=order)
    degree = np.searchsorted(u, v, sorter=order, side="right") - left
    i = np.repeat(np.arange(m), degree)
    j = order[np.arange(i.size) + np.repeat(left + degree - np.cumsum(degree), degree)]
    allowed = ~np.isin(i * m + j, banned[:, 0] * m + banned[:, 1])
    outgoing = np.flatnonzero(u == a)
    rows = np.r_[i[allowed], np.full(len(outgoing), m)]
    cols = np.r_[j[allowed], outgoing]
    turns = csr_matrix((costs[cols], (rows, cols)), shape=(m + 1, m + 1))
    paths = dijkstra(turns, indices=m, directed=True)
    best = float(paths[np.flatnonzero(v == b)].min())
    if not math.isfinite(best):
        raise ValueError("No reference path")
    return {"Drive time": best / 60000} if metric == "time" else {"Road length": best / 100000}
