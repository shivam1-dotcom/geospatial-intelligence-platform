import numpy as np
import pytest

pytest.importorskip("rasterio")

from geomind.environment.heat import block_average, classes, contrast, filtered


def test_block_pairing_with_unequal_native_resolutions():
    mask = np.array([[1, 0, 0], [0, 1, 0]], bool)
    built = np.repeat(np.repeat(mask, 15, axis=0), 15, axis=1)
    groups = classes(np.where(built, 0.1, 0.6), np.where(built, 3, 2))
    np.testing.assert_equal(groups["urban"], mask)
    np.testing.assert_equal(groups["green"], ~mask)
    t = np.repeat(np.repeat(np.where(mask, 40.0, 32.0), 10, axis=0), 10, axis=1)
    report = contrast(groups, t)
    assert report["matched"] == 2 and report["mean_difference_c"] == 8
    assert report["q025_q975_by_origin_group"] is None
    assert report["median_distance_m"] == 300
    t[:6, :10] = np.nan
    assert contrast(groups, t)["matched"] == 1
    with pytest.raises(ValueError):
        contrast(groups, t[:10])


def test_cloud_water_thresholds_and_block_trimming():
    planes = np.array(
        [[[3420, 3500, 3600, 3199, -32768]], [[398, 400, 401, 310, 390]], [[0, 0, 0, 100, 0]]]
    )
    np.testing.assert_allclose(
        filtered(planes, 4), [[34.2, 35, np.nan, np.nan, np.nan]], equal_nan=True
    )
    assert np.isnan(filtered(planes, 3)).all()
    assert np.isfinite(filtered(planes, 5)).sum() == 3
    a = np.ones((34, 34))
    a[30:] = 9
    m, p = block_average(a, 20)
    assert m.shape == (2, 2) and np.all(m == 1) and np.all(p == 1)
    assert not classes(np.full((15, 15), 0.6), np.ones((15, 15)))["green"].any()
    with pytest.raises(ValueError):
        filtered(planes, 10)


def test_spatial_resampling_deterministic_and_respects_maximum_distance():
    mask = np.zeros((25, 25), bool)
    mask[::5, ::5] = True
    groups = {"urban": mask, "green": np.roll(mask, 1, axis=1)}
    a = np.repeat(np.repeat(np.where(mask, 37.0, 32.0), 10, axis=0), 10, axis=1)
    report = contrast(groups, a)
    assert report["matched"] == 25 and report["origin_groups"] == 25
    assert report["q025_q975_by_origin_group"] == [5.0, 5.0]
    assert report == contrast(groups, a)
    distant = np.zeros_like(mask)
    distant[0, 0] = True
    g = {"urban": distant, "green": np.rot90(distant)}
    assert contrast(g, a)["matched"] == 0
    assert contrast({"urban": mask, "green": np.zeros_like(mask)}, a)["matched"] == 0
