import numpy as np
import pytest
import shapely
from shapely.geometry import box

from geomind.environment.parks import assemble, rings, shares


def test_reconstruct_osm_fragments_preserving_holes():
    nodes = {
        1: (0, 0),
        2: (10, 0),
        3: (10, 10),
        4: (0, 10),
        5: (1, 1),
        6: (3, 1),
        7: (3, 3),
        8: (1, 3),
    }
    members = {10: [1, 2, 3], 11: [1, 4, 3], 20: [5, 6, 7, 8, 5]}
    g = assemble([(10, "outer"), (11, "outer"), (20, "inner")], members, nodes)
    assert g.area == 96
    assert not g.covers(shapely.Point(2, 2))
    with pytest.raises(ValueError, match="outside"):
        assemble([(20, "outer"), (10, "inner"), (11, "inner")], members, nodes)
    with pytest.raises(ValueError):
        rings([[(0, 0), (1, 1)]])
    with pytest.raises(ValueError):
        assemble([(10, "missing")], members, nodes)


def test_park_reweighting_excludes_impossible_residential_cells():
    from geomind.environment.parks import outside_park

    a = outside_park(np.array([0.5, 1, 0.6]), np.array([0.2, 1, 0.0]))
    np.testing.assert_allclose(a, [0.375, np.nan, 0.6], equal_nan=True)
    with pytest.raises(ValueError, match="nested"):
        outside_park(np.array([0.2]), np.array([0.3]))


def test_park_overlay_avoids_duplicate_areas_and_double_counts():
    tracts = np.array([box(0, 0, 100, 100), box(100, 0, 200, 100), box(300, 0, 350, 50)])
    footprints = np.array([box(0, 0, 30, 100), box(20, 0, 50, 100), box(20, 0, 50, 100)])
    np.testing.assert_allclose(shares(tracts, footprints, 0), [0.5, 0, 0], atol=1e-4)
    np.testing.assert_allclose(shares(tracts, footprints, 100), [1, 0.5, 0], atol=1e-4)
    np.testing.assert_allclose(shares(tracts, footprints, 400), 1)
    with pytest.raises(ValueError):
        shares(tracts, footprints, -1)


def test_land_raster_sanity_multiple_tract_batches():
    y, x = np.mgrid[:12, :12]
    t = shapely.box(
        x.ravel() * 200.0, y.ravel() * 200.0, x.ravel() * 200.0 + 200, y.ravel() * 200.0 + 200
    )
    parks = np.array([box(500, 200, 800, 1550), box(1100, 1100, 1700, 1600)])
    values = shares(t, parks, 300)
    merged = shapely.union_all(shapely.buffer(parks, 300, quad_segs=16))
    expected = shapely.area(shapely.intersection(t, merged)) / shapely.area(t)
    np.testing.assert_allclose(values, expected, atol=0.00025)
