"""Directed service-time surfaces on a turn-aware street network."""

from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from geomind.transport.matrix import MatrixRouter
from geomind.transport.network import Network
from geomind.transport.search import costs


@dataclass(frozen=True)
class Travel:
    net: Network
    graph: csr_matrix
    reverse: csr_matrix

    @classmethod
    def from_network(cls, net: Network) -> "Travel":
        graph = MatrixRouter(net).graph(costs(net))
        return cls(net, graph, graph.T.tocsr())

    def surface(self, nodes: np.ndarray, inbound: bool = True) -> np.ndarray:
        """To any candidate, or from any facility. Virtual states encode legal first edges."""
        net = self.net
        nodes = np.unique(nodes).astype("i4")
        if len(nodes) == 0 or nodes.min() < 0 or nodes.max() >= net.n:
            raise ValueError("Expected valid facility junctions")
        if inbound:
            # Every possible final edge is a sink. Transpose transitions but retain their cost.
            sinks = np.flatnonzero(np.isin(net.v, nodes))
            if len(sinks) == 0:
                out = np.full(net.n, np.inf)
            else:
                out = dijkstra(self.reverse, indices=sinks, directed=True, min_only=True)[
                    net.m :
                ].copy()
        else:
            dist = dijkstra(self.graph, indices=nodes + net.m, directed=True, min_only=True)
            out = np.full(net.n, np.inf)
            np.minimum.at(out, net.v, dist[: net.m])
        out[nodes] = 0.0
        return out

    def to_population(
        self, facilities: np.ndarray, demand: np.ndarray, inbound: bool
    ) -> np.ndarray:
        seconds = self.surface(facilities, inbound)[demand]
        if np.isnan(seconds).any() or (seconds < 0).any():
            raise ValueError("Invalid travel time")
        return seconds.astype("f")
