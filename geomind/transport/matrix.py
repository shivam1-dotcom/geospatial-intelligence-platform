"""Sparse routing for many destinations, retaining ordered turns and exact leg costs."""

import math
from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from geomind.transport.network import Network
from geomind.transport.search import Costs, NoPath, PathResult


@dataclass(frozen=True)
class ShortestTree:
    source: int
    distance: np.ndarray
    parent: np.ndarray

    def minimum(self, net: Network) -> np.ndarray:
        """Objective value to the cheapest incoming edge for every junction."""
        optimum = np.full(net.n, np.inf)
        np.minimum.at(optimum, net.v, self.distance[: net.m])
        optimum[self.source] = 0
        return optimum

    def path(self, net: Network, target: int) -> PathResult:
        if self.source == target:
            return PathResult((), 0, "sparse")
        candidates = net.incoming(target)
        if not len(candidates) or not np.isfinite(self.distance[candidates]).any():
            raise NoPath("No admissible route to this stop")
        edge = int(candidates[self.distance[candidates].argmin()])
        chain: list[int] = []
        while edge != net.m + self.source:
            if edge < 0 or edge >= net.m or len(chain) >= net.m:
                raise ValueError("Broken shortest path predecessor")
            chain.append(edge)
            edge = int(self.parent[edge])
        return PathResult(tuple(reversed(chain)), 0, "sparse")


@dataclass(frozen=True)
class Legs:
    seconds: np.ndarray
    metres: np.ndarray
    paths: dict[tuple[int, int], PathResult]


class MatrixRouter:
    """An edge-state graph with one virtual departure vertex per physical junction."""

    def __init__(self, net: Network):
        self.net = net
        degree = np.diff(net.ptr)[net.v]
        offsets = np.r_[0, degree.cumsum()].astype("i")
        rows = np.repeat(np.arange(net.m, dtype="i"), degree)
        following = net.ptr[net.v[rows]] + np.arange(len(rows), dtype="i") - offsets[rows]
        valid = np.ones(len(rows), dtype=bool)
        for e, j in net.forbidden:
            valid[offsets[e] + j - net.ptr[net.v[e]]] = False
        # The arc from a virtual source pays for its first edge just like any transition.
        self.column = np.concatenate([following[valid], np.arange(net.m, dtype="i")])
        sizes = np.bincount(rows[valid], minlength=net.m)
        self.offsets = np.r_[0, sizes.cumsum(), sizes.sum() + net.ptr[1:]].astype("i")

    def graph(self, scenario: Costs) -> csr_matrix:
        size = self.net.m + self.net.n
        return csr_matrix(
            (scenario.weight[self.column], self.column, self.offsets),
            shape=(size, size),
            copy=False,
        )

    def tree(self, graph: csr_matrix, node: int, limit: float = math.inf) -> ShortestTree:
        if node < 0 or node >= self.net.n:
            raise ValueError("Invalid origin")
        distance, parent = dijkstra(
            graph, directed=True, indices=self.net.m + node, limit=limit, return_predecessors=True
        )
        return ShortestTree(node, distance, parent)

    def matrix(self, nodes: list[int], scenario: Costs) -> Legs:
        """Bound memory to one predecessor vector regardless of stop count."""
        graph = self.graph(scenario)
        n = len(nodes)
        seconds = np.full((n, n), np.inf)
        metres = np.full((n, n), np.inf)
        paths = {}
        for i, node in enumerate(nodes):
            tree = self.tree(graph, node)
            for j, dest in enumerate(nodes):
                try:
                    leg = tree.path(self.net, dest)
                except NoPath:
                    continue
                paths[i, j] = leg
                seconds[i, j] = scenario.seconds[list(leg.edges)].sum()
                metres[i, j] = self.net.length[list(leg.edges)].sum()
        return Legs(seconds, metres, paths)
