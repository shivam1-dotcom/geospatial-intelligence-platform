import geopandas as gpd
import numpy as np
import pytest
from shapely import box

from geomind.sites.places import classify
from geomind.sites.support import disaggregate, snap
from geomind.sites.travel import Travel
from geomind.transport.search import NoPath, costs, search


def test_nearest_travel_respects_direction_and_turns(streets):
    net = streets
    times = Travel.from_network(net)
    baseline = costs(net)
    actual = np.full((net.n, net.n), np.inf)
    for origin in range(net.n):
        for dest in range(net.n):
            try:
                path = search(net, origin, dest, baseline, "dijkstra")
                actual[origin, dest] = baseline.seconds[list(path.edges)].sum()
            except NoPath:
                continue
    nodes = np.arange(net.n)
    for targets in [*([j] for j in nodes), [1, 2, 5]]:
        chosen = np.asarray(targets)
        np.testing.assert_allclose(
            times.to_population(chosen, nodes, True), actual[:, chosen].min(axis=1), rtol=1e-6
        )
        np.testing.assert_allclose(
            times.to_population(chosen, nodes, False), actual[chosen].min(axis=0), rtol=1e-6
        )
    with pytest.raises(ValueError):
        times.surface(np.array([]))
    assert not np.allclose(actual, actual.T)


def test_grid_support_conserves_population_per_tract():
    area = gpd.GeoDataFrame(
        {"population": [400, 0, 200]},
        geometry=[box(0, 0, 500, 500), box(500, 0, 1000, 500), box(0, 600, 700, 800)],
        crs=32618,
    )
    for step in (100, 250, 800):
        points = disaggregate(area, step)
        assert points.population.sum() == pytest.approx(600)
        np.testing.assert_allclose(points.groupby("tract").population.sum(), [400, 200])
        np.testing.assert_allclose(points.groupby("tract").share.sum(), [1, 1])
        assert points.area_m2.sum() == pytest.approx(390000)
        assert all(
            area.geometry.iloc[row.tract].contains(point)
            for row, point in zip(
                points.itertuples(), gpd.points_from_xy(points.x, points.y), strict=True
            )
        )
    with pytest.raises(ValueError):
        disaggregate(area.to_crs(4326))


def test_venue_labels_and_snap(streets):
    assert classify({"amenity": "cafe"}) == "cafe"
    assert classify({"amenity": "food_court"}) == "restaurant"
    assert classify({"building": "warehouse"}) == "warehouse"
    assert classify({"office": "logistics"}) == "logistics"
    assert classify({"amenity": "parcel_locker"}) == "locker"
    assert classify({"amenity": "bank"}) is None
    from geomind.sites.support import project

    xy = project(np.array([streets.xy(i) for i in streets.core]))
    idx, d = snap(streets, xy)
    np.testing.assert_equal(idx, streets.core)
    assert d.max() < 1e-7
