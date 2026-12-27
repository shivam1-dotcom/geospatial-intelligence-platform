from pathlib import Path

import numpy as np
import pytest
from shapely import LineString

from geomind.traffic.corridors import Adjustment, compare, orient, parse_label
from geomind.transport.contracts import Directions
from geomind.transport.search import PathResult, costs
from geomind.transport.service import Streets


def test_label_heading_and_projection():
    assert parse_label("FDR N 25th - 63rd St") == ("FDR Drive", "N")
    assert parse_label("CVE NB GCP - WILLETS") == ("Clearview Expressway", "N")
    assert parse_label("FDR N - TBB E 11") is None and parse_label("ANY E exit") is None
    xy = np.array([[0.0, 0.0], [0.0, 100.0]])
    np.testing.assert_equal(orient(xy, "S"), xy[::-1])
    assert orient(xy, "W") is None
    roads = [
        LineString(xy),
        LineString(xy[::-1]),
        LineString(xy + np.array([26.0, 0])),
        LineString([(-15, 0), (15, 0)]),
        LineString(xy * 0.01),
    ]
    good, dist, ratio = compare(roads[0], np.array(roads))
    assert good.tolist() == [True, False, False, False, False] and dist[2] == 26
    assert ratio[1] < 0 and ratio[0] == pytest.approx(1.0)


def test_bounded_costs_retain_closures_and_missing_arcs(streets):
    edges = np.arange(3)
    source = np.arange(3)
    sensors = np.array([81, 82, 83])
    base = costs(streets)
    factors = np.array([5.0, np.nan, 0.5])
    change = Adjustment(streets, base, edges, source, factors, sensors)
    assert change.cost.seconds[0] == 4 * base.seconds[0]
    np.testing.assert_equal(change.cost.seconds[1:], base.seconds[1:])
    assert change.coverage(PathResult((0, 1, 2), 0, "astar"))["sensors"] == [81, 83]
    assert change.coverage(PathResult((), 0, "astar"))["matched_metres"] == 0
    banned = costs(streets, closed=[int(streets.way[0])])
    assert np.isinf(Adjustment(streets, banned, edges, source, factors, sensors).cost.seconds[0])
    with pytest.raises(ValueError):
        Adjustment(streets, costs(streets, metric="distance"), edges, source, factors, sensors)


def test_directional_slowdown_is_case_specific():
    service = Streets(Path("data/sample/osm-nyc"))
    query = Directions(
        start=(-73.94829, 40.71773), end=(-73.99929, 40.69158), algorithm="bidirectional"
    )
    baseline = service.execute(query)
    result = service.execute(query.model_copy(update={"traffic_interval": 357}))
    old = result["traffic"]["unadjusted_choice"]
    new = result["routes"][0]
    assert old["matched_metres"] > 0 and 4616271 in old["sensors"]
    candidate = new["traffic"]
    assert candidate["covered_fraction"] == 0
    extra = candidate["unmonitored_tie_multiplier"] - 1
    first = old["same_path_adjusted_seconds"] + extra * old["unmonitored_seconds"]
    second = candidate["same_path_adjusted_seconds"] + extra * candidate["unmonitored_seconds"]
    assert first == pytest.approx(second, abs=0.05)
    assert old["same_path_base_seconds"] == baseline["routes"][0]["seconds"]
    assert old["same_path_adjusted_seconds"] >= new["seconds"] >= old["same_path_base_seconds"]
    assert result["traffic"]["departure"] == "2024-06-18T17:30:00-04:00"
    assert result["request_id"] != baseline["request_id"]
    assert baseline["routes"] == service.execute(query)["routes"]
    with pytest.raises(ValueError):
        service.execute(query.model_copy(update={"traffic_interval": 1610}))
