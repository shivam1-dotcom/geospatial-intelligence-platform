import numpy as np
import pytest

rio = pytest.importorskip("rasterio")

from geomind.environment.terrain import export, percentiles, terrain  # noqa: E402
from geomind.environment.tracts import Grid, aggregate, exposure, histogram  # noqa: E402
from geomind.environment.water import agreement, sample_sites  # noqa: E402


def fixture_grid():
    labels = np.zeros((7, 7), dtype="int16")
    labels[2:, :] = 1
    labels[:, 3:] = -1
    return Grid(
        rio.transform.from_origin(0, 210, 30, 30),
        labels,
        np.array([6, 15]),
        (slice(2, 5), slice(0, 3)),
    )


def test_exact_edges_and_conservation_with_missing_tracts():
    labels = np.array([[0, 0, 1, 1, -1], [0, 0, 1, 1, 1]])
    z = np.array([[5, 6, 9, np.nan, 300], [5, 4, 7, 3, 11]], float)
    count, avg = aggregate(labels, z, 3)
    np.testing.assert_allclose(avg, [5, 7.5, np.nan], equal_nan=True)
    np.testing.assert_equal(count, [4, 4, 0])
    bins = histogram(labels, z, 3, np.array([5, 9]))
    np.testing.assert_equal(bins, [[1, 3, 0], [1, 1, 2], [0, 0, 0]])
    support, over = exposure(bins, np.array([4, 5, 0]), np.array([8, 10, 80]))
    np.testing.assert_allclose(support, [8, 8, 0])
    np.testing.assert_allclose(over, [[6, 0], [6, 4], [0, 0]])
    with pytest.raises(ValueError):
        exposure(bins, np.array([4, 3, 0]), np.ones(3))
    with pytest.raises(ValueError):
        histogram(labels, z, 3, np.array([9, 5]))


def test_terrain_depression_invariance_and_water_exclusion(tmp_path):
    q = fixture_grid()
    support = q.labels >= 0
    z = np.full(q.labels.shape, 8, dtype=float)
    flat = terrain(z, support, 30, 3)
    np.testing.assert_allclose(flat["terrain_index"][support], 50)
    z[4, 1] = 3
    t = terrain(z, support, 30, 3)
    shifted = terrain(z + 9, support, 30, 3)
    np.testing.assert_equal(t["terrain_index"], shifted["terrain_index"])
    assert t["local_depression_m"][4, 1] == pytest.approx(40 / 9, abs=0.0001)
    assert t["terrain_index"][4, 1] > 75 and np.isnan(t["low"][4, 4])
    with pytest.raises(ValueError):
        percentiles(np.array([np.nan]))
    path = tmp_path / "terrain.tif"
    export(path, q, t)
    with rio.open(path) as ds:
        assert ds.crs.to_epsg() == 32618 and ds.transform == q.transform and ds.count == 4
        np.testing.assert_allclose(
            ds.read(4, masked=True).filled(np.nan), t["terrain_index"], equal_nan=True
        )


def test_shoreline_match_uses_true_distance_and_rejects_far_pixels():
    q = fixture_grid()
    row, col, d = sample_sites(q, np.array([46, 105, 165]), np.array([195, 195, 195]))
    assert col[:2].tolist() == [1, 2] and row[:2].tolist() == [0, 0]
    np.testing.assert_allclose(d, [1, 30, np.nan], equal_nan=True)


def test_recorded_event_rank_with_ties_and_one_class():
    hits = np.array([0, 0, 1, 4])
    score = agreement(np.array([0, 1, 1, 4]), hits)
    assert score["auc_any_record"] == 0.875 and score["with_recorded_event"] == 2
    assert agreement(np.ones(4), hits)["auc_any_record"] == 0.5
    assert agreement(hits, np.zeros(4))["auc_any_record"] is None
    assert agreement(np.array([]), np.array([]))["spearman"] is None
    with pytest.raises(ValueError):
        agreement(np.array([1]), np.array([1, 2]))
