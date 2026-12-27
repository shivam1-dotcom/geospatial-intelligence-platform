from itertools import pairwise, product

import networkx as nx
import numpy as np
import pytest

from geomind.transport.network import Network
from geomind.transport.search import NoPath, alternatives, costs, describe, search


def test_network_topology_and_snap(streets: Network, tmp_path):
    net = streets
    assert net.meta["turn_rules"] == 2
    assert net.meta["blocked_nodes_in_extract"] == 1
    assert net.m == 15 and net.n == 8
    assert net.components == 2
    assert net.snap((-73.99, 40.75)) == (0, 0.0)
    e = np.flatnonzero(net.way == 11)
    assert len(net.coordinates(int(e[0]))) == 3
    np.testing.assert_equal(net.coordinates(e[0]), net.coordinates(e[1])[::-1])
    with pytest.raises(ValueError, match="far"):
        net.snap((0.0, 0.0))
    with pytest.raises(ValueError, match="longitude"):
        net.snap((187.0, 40.0))
    (tmp_path / "roads.npz").write_bytes(b"modified")
    with pytest.raises(ValueError, match="checksum"):
        Network(tmp_path)


@pytest.mark.parametrize("metric", ["time", "distance"])
def test_all_pairs_against_explicit_turn_graph(streets: Network, metric):
    net = streets
    for variant in [{}, {"closed": [15]}, {"delays": {14: 5, 16: 2}}, {"avoid_motorways": True}]:
        scenario = costs(net, metric, **variant)
        reference = nx.DiGraph()
        for e in range(net.m):
            if not np.isfinite(scenario.weight[e]):
                continue
            reference.add_edge(("start", net.u[e]), e, weight=scenario.weight[e])
            reference.add_edge(e, ("end", net.v[e]), weight=0)
            for j in net.out(net.v[e]):
                if np.isfinite(scenario.weight[j]) and (e, j) not in net.forbidden:
                    reference.add_edge(e, j, weight=scenario.weight[j])
        for start, end in product(range(net.n), repeat=2):
            try:
                optimum = (
                    0.0
                    if start == end
                    else nx.shortest_path_length(
                        reference, ("start", start), ("end", end), weight="weight"
                    )
                )
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                optimum = np.inf
            for method in ["dijkstra", "astar", "bidirectional"]:
                if not np.isfinite(optimum):
                    with pytest.raises(NoPath):
                        search(net, start, end, scenario, method)
                    continue
                res = search(net, start, end, scenario, method)
                assert scenario.weight[list(res.edges)].sum() == pytest.approx(optimum)
                assert not any(pair in net.forbidden for pair in pairwise(res.edges))
                if start != end:
                    assert net.u[res.edges[0]] == start and net.v[res.edges[-1]] == end
                    assert all(net.v[a] == net.u[b] for a, b in pairwise(res.edges))


def test_route_details_and_alternatives(streets):
    net = streets
    start, end = 0, 2
    base = costs(net)
    fastest = search(net, start, end, base)
    short = search(net, start, end, costs(net, "distance"))
    assert set(net.way[list(short.edges)]) == {11, 12}
    assert 14 in net.way[list(fastest.edges)]
    assert 14 not in net.way[list(search(net, start, end, costs(net, closed=[14])).edges)]
    paths = alternatives(net, start, end, base, "astar", 3)
    assert 2 <= len({p.edges for p in paths}) == len(paths) <= 3
    durations = [base.seconds[list(path.edges)].sum() for path in paths]
    assert durations == sorted(durations)
    item = describe(net, fastest, base)
    assert item["geometry"]["coordinates"][0] == list(net.xy(start))
    assert item["geometry"]["coordinates"][-1] == list(net.xy(end))
    assert item["steps"][0]["name"] == "Street 13"
    assert describe(net, search(net, start, start, base), base)["geometry"] is None
    for args in [{"closed": [299]}, {"delays": {11: 0.99}}, {"delays": {11: 2}, "closed": [11]}]:
        with pytest.raises(ValueError):
            costs(net, **args)
