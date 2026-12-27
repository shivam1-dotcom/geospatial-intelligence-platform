import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from geomind.geospatial.operations import (
    catchment,
    cells,
    distance_m,
    find_zones,
    h3_compare,
    idw,
    nearest,
    transform,
)
from geomind.geospatial.statistics import cluster_points, density, fdr, spatial_tests, weights


def zones() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {"zone_id": range(6)},
        geometry=[box(585000 + i * 100, 4500000, 585100 + i * 100, 4500100) for i in range(6)],
        crs=32618,
    )


def test_metric_operations() -> None:
    z = zones()
    first = transform((585050.0, 4500050.0), 32618, 4326)
    last = transform((585550.0, 4500050.0), 32618, 4326)
    assert distance_m(first, last) == pytest.approx(500, abs=1)
    assert distance_m(first, last, spherical=True) == pytest.approx(500, abs=3)
    assert find_zones(z, [first, last]).zone_id.tolist() == [0, 5]
    assert nearest(z, first).zone_id.tolist() == [0]
    assert cells(z, spacing_m=100).area.sum() == pytest.approx(z.area.sum())
    assert cells(z, [first, last]).area.sum() == pytest.approx(z.area.sum())
    assert catchment(z, [first], 100).area_share.iloc[0] > 0
    with pytest.raises(ValueError):
        distance_m((182, 0), last)


def test_h3_interpolation() -> None:
    points = pd.DataFrame({"lat": [40.7, 40.8], "lon": [-74.0, -74.0]})
    assert all(r["cells"] == 2 for r in h3_compare(points))
    with pytest.raises(ValueError, match="Taxi zone"):
        h3_compare(points.assign(zone_id=1))
    xy = np.array([[0, 0], [100, 0]])
    assert np.allclose(idw(xy, np.array([0.0, 10.0]), np.array([[0.0, 0.0], [50.0, 0.0]])), [0, 5])
    assert density(xy, xy, 20).min() > 0
    assert cluster_points(xy, k=2).tolist() == [0, 0]


def test_weights_and_permutations() -> None:
    x = np.arange(6, dtype=float)
    for mode in ("queen", "distance", "knn"):
        w = weights(zones(), mode, k=1, radius_m=110)
        assert np.allclose(w.sum(axis=1), 1) and not w.diagonal().any()
        result = spatial_tests(x, w, 199)
        assert result == spatial_tests(x, w, 199)
        assert result["moran_i"] > 0.5 and result["geary_c"] < 1
    assert fdr(np.array([0.1, 0.002, 0.5])).tolist() == pytest.approx([0.15, 0.006, 0.5])
    with pytest.raises(ValueError):
        spatial_tests(np.ones(6), w)
