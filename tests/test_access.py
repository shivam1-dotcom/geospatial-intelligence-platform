import gzip
import json
from itertools import pairwise, product

import numpy as np
import pytest
from shapely.geometry import Point, shape

from geomind.io import checksum, write_json
from geomind.transport.access import Facilities, catchment, publish
from geomind.transport.matrix import MatrixRouter
from geomind.transport.search import NoPath, costs, search


@pytest.mark.parametrize("metric", ["time", "distance"])
def test_turn_matrix(streets, metric):
    router = MatrixRouter(streets)
    nodes = [*range(streets.n), 0]
    for scenario in [
        costs(streets, metric),
        costs(streets, metric, closed=[15]),
        costs(streets, metric, delays={14: 3}),
    ]:
        matrix = router.matrix(nodes, scenario)
        for i, j in product(range(len(nodes)), repeat=2):
            try:
                path = search(streets, nodes[i], nodes[j], scenario)
            except NoPath:
                assert (i, j) not in matrix.paths and matrix.seconds[i, j] == np.inf
                continue
            # A distance tie need not have the same duration (or vice versa).
            actual = list(matrix.paths[i, j].edges)
            assert scenario.weight[actual].sum() == pytest.approx(
                scenario.weight[list(path.edges)].sum()
            )
            assert matrix.seconds[i, j] == pytest.approx(scenario.seconds[actual].sum())
            assert matrix.metres[i, j] == pytest.approx(streets.length[actual].sum())
            assert not any(pair in streets.forbidden for pair in pairwise(actual))
            if actual:
                assert streets.u[actual[0]] == nodes[i] and streets.v[actual[-1]] == nodes[j]


def test_facility_and_catchment(streets, tmp_path):
    info = streets.meta
    src = tmp_path / "data"
    src.mkdir()
    snapshot = src / "places.jsonl.gz"
    with gzip.open(snapshot, "wt") as f:
        for i, xy in enumerate([streets.xy(0), streets.xy(2), streets.xy(2), (0.0, 0.0)]):
            f.write(json.dumps(["node", i, "fuel", *xy, "Example"]) + "\n")
    write_json(src / "buildings.json", {})
    write_json(
        src / "extract.json",
        info
        | {
            "counts": {"buildings": 0},
            "places": {"fuel": 4},
            "files": {p.name: checksum(p) for p in src.iterdir()},
        },
    )
    publish(src, tmp_path)
    router = MatrixRouter(streets)
    scenario = costs(streets)
    facilities = Facilities(streets, tmp_path, "fuel")
    result = facilities.nearest(router, 0, scenario, 4)
    assert result["eligible"] == 3
    assert len(result["places"]) == 2
    assert result["places"][0]["route"]["seconds"] == 0
    assert result["places"][1]["route"]["seconds"] > 0
    with pytest.raises(ValueError, match="Unknown"):
        Facilities(streets, tmp_path, "casino")
    contour = catchment(router, 0, scenario, 5)
    assert 1 < contour["reached_junctions"] <= streets.n
    assert shape(contour["geometry"]).contains(Point(streets.xy(0)))
    with pytest.raises(ValueError, match="time"):
        catchment(router, 0, costs(streets, "distance"), 2)
