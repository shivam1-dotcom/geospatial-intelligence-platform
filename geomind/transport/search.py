"""Turn-aware label-setting algorithms. A state is the last directed edge traversed."""

import heapq
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import groupby
from typing import Literal

import numpy as np

from geomind.transport.network import Network, metres

Metric = Literal["distance", "time"]
Algorithm = Literal["astar", "dijkstra", "bidirectional"]


@dataclass(frozen=True)
class Costs:
    seconds: np.ndarray
    weight: np.ndarray
    metric: Metric


def costs(
    net: Network,
    metric: Metric = "time",
    *,
    closed: Sequence[int] = (),
    delays: Mapping[int, float] | None = None,
    avoid_motorways: bool = False,
) -> Costs:
    """Scenario multipliers apply to complete OSM ways. No change to the shared graph."""
    if metric not in ("distance", "time"):
        raise ValueError("Unsupported route objective")
    changes = delays or {}
    if any(not 1 <= x <= 20 for x in changes.values()):
        raise ValueError("Delay factors must be between one and twenty")
    if set(changes) & set(closed):
        raise ValueError("A closed way cannot also have a delay")
    seconds = net.seconds.copy()
    affected = list(set(closed) | set(changes))
    if affected:
        mask = np.isin(net.way, affected)
        if len(np.unique(net.way[mask])) != len(affected):
            raise ValueError("Unknown OSM way in road scenario")
        for key, factor in changes.items():
            seconds[net.way == key] *= factor
        seconds[np.isin(net.way, closed)] = math.inf
    if avoid_motorways:
        ids = [i for i, k in enumerate(net.kinds) if k in ("motorway", "motorway_link")]
        seconds[np.isin(net.category, ids)] = math.inf
    weight = seconds if metric == "time" else np.where(np.isfinite(seconds), net.length, math.inf)
    return Costs(seconds, weight, metric)


@dataclass(frozen=True)
class PathResult:
    edges: tuple[int, ...]
    expanded: int
    algorithm: str


class NoPath(ValueError):
    """Snapped junctions are unreachable under these restrictions."""


def _chain(parent: dict[int, int], current: int) -> list[int]:
    chain = [current]
    while current in parent:
        current = parent[current]
        chain.append(current)
    return chain


def search(
    net: Network, start: int, end: int, scenario: Costs, algorithm: Algorithm = "astar"
) -> PathResult:
    if min(start, end) < 0 or max(start, end) >= net.n:
        raise ValueError("Invalid junction")
    if algorithm not in ("dijkstra", "astar", "bidirectional"):
        raise ValueError("Unknown routing algorithm")
    if start == end:
        return PathResult((), 0, algorithm)
    if algorithm == "bidirectional":
        return _bidirectional(net, start, end, scenario.weight)
    goal = net.xy(end)
    scale = 1 / net.fastest if scenario.metric == "time" else 1.0
    weight = scenario.weight
    dist: dict[int, float] = {}
    prev: dict[int, int] = {}
    queue: list[tuple[float, float, int]] = []
    expanded = 0
    h: dict[int, float] = {}

    def push(e: int, value: float) -> None:
        dist[e] = value
        estimate = 0.0
        if algorithm == "astar":
            node = int(net.v[e])
            if node not in h:
                h[node] = metres(*net.xy(node), *goal) * scale
            estimate = h[node]
        heapq.heappush(queue, (value + estimate, value, e))

    for e in net.out(start):
        if weight[e] < math.inf:
            push(e, float(weight[e]))
    while queue:
        _, d, e = heapq.heappop(queue)
        if dist[e] != d:
            continue
        expanded += 1
        if net.v[e] == end:
            return PathResult(tuple(reversed(_chain(prev, e))), expanded, algorithm)
        for j in net.out(int(net.v[e])):
            value = d + float(weight[j])
            if value < dist.get(j, math.inf) and (e, j) not in net.forbidden:
                prev[j] = e
                push(j, value)
    raise NoPath("No legal connection under the selected restrictions")


def _bidirectional(net: Network, start: int, end: int, weight: np.ndarray) -> PathResult:
    # Forward distance includes the meeting edge. Reverse distance starts at its end.
    dist = [
        {e: float(weight[e]) for e in net.out(start) if weight[e] < math.inf},
        {int(e): 0.0 for e in net.incoming(end) if weight[e] < math.inf},
    ]
    prev: list[dict[int, int]] = [{}, {}]
    queues = [[(d, e) for e, d in side.items()] for side in dist]
    for q in queues:
        heapq.heapify(q)
    best, meeting = min(
        ((dist[0][e], e) for e in dist[0].keys() & dist[1].keys()), default=(math.inf, -1)
    )
    expanded = 0
    while queues[0] and queues[1] and queues[0][0][0] + queues[1][0][0] < best:
        side = int(queues[1][0][0] < queues[0][0][0])
        d, e = heapq.heappop(queues[side])
        if d != dist[side][e]:
            continue
        expanded += 1
        neighbors = net.incoming(int(net.u[e])) if side else net.out(int(net.v[e]))
        for neighbor in neighbors:
            j = int(neighbor)
            left, right = (j, e) if side else (e, j)
            value = d + float(weight[right])
            if (
                value >= dist[side].get(j, math.inf)
                or weight[j] == math.inf
                or (left, right) in net.forbidden
            ):
                continue
            dist[side][j] = value
            prev[side][j] = e
            heapq.heappush(queues[side], (value, j))
            joined = value + dist[1 - side].get(j, math.inf)
            if joined < best:
                best, meeting = joined, j
    if meeting < 0:
        raise NoPath("No legal connection under the selected restrictions")
    path = _chain(prev[0], meeting)[::-1] + _chain(prev[1], meeting)[1:]
    return PathResult(tuple(path), expanded, "bidirectional")


def alternatives(
    net: Network, start: int, end: int, scenario: Costs, method: Algorithm, count: int = 1
) -> list[PathResult]:
    """Return the optimum and up to two distinct alternatives using repeated penalization."""
    if not 1 <= count <= 3:
        raise ValueError("Choose one to three paths")
    result = [search(net, start, end, scenario, method)]
    if count == 1 or not result[0].edges:
        return result
    penalized = scenario.weight.copy()
    candidate = result[0]
    for _ in range(count * 2):
        penalized[list(candidate.edges)] *= 1.45
        candidate = search(
            net, start, end, Costs(scenario.seconds, penalized, scenario.metric), method
        )
        if all(candidate.edges != p.edges for p in result):
            result.append(candidate)
            if len(result) == count:
                break
    return sorted(result, key=lambda path: float(scenario.weight[list(path.edges)].sum()))


def describe(net: Network, route: PathResult, scenario: Costs, *, detail: bool = True) -> dict:
    edges = list(route.edges)
    coords: list[list[float]] = []
    steps = []
    for way, group in groupby(edges, key=lambda e: int(net.way[e])):
        group_edges = list(group)
        if detail:
            e = group_edges[0]
            steps.append(
                {
                    "way": way,
                    "name": net.name(e),
                    "class": net.kinds[net.category[e]],
                    "metres": round(float(net.length[group_edges].sum()), 2),
                    "seconds": round(float(scenario.seconds[group_edges].sum()), 3),
                }
            )
        for j in group_edges:
            coords.extend(net.coordinates(j)[int(bool(coords)) :].tolist())
    return {
        "algorithm": route.algorithm,
        "expanded": route.expanded,
        "edges": len(edges),
        "metres": round(float(net.length[edges].sum()), 2),
        "seconds": round(float(scenario.seconds[edges].sum()), 3),
        "geometry": {"type": "LineString", "coordinates": coords} if coords else None,
        "steps": steps,
    }
