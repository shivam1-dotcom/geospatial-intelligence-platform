import numpy as np
import pytest

if pytest.importorskip("rasterio"):
    import rasterio as rio
    from rasterio.warp import transform_geom
    from shapely.geometry import box, mapping

    from geomind.satellite.catalog import EPSG, NORTH, WEST
    from geomind.satellite.grid import NA, H, clip, grid, read, slabs, transform
    from geomind.satellite.prepare import (
        clear,
        encode,
        indices,
        majority,
        mosaic,
        reflectance,
        thermal_valid,
    )


def test_indices_physical_reflectance_and_null_rules():
    values = np.array([0.04, 0.08, 0.12, 0.52, 0.20, 0.11])[:, None, None]
    result = indices(values)
    np.testing.assert_allclose(
        result[:, 0, 0],
        [0.4 / 0.64, -0.44 / 0.60, -0.32 / 0.72, 1.0 / (1 + 0.52 + 0.72 - 0.3)],
        atol=1e-6,
    )
    assert np.isnan(indices(np.zeros((6, 3, 2)))[:3]).all()
    assert np.isnan(indices(np.array([0.5, 0.3, 0.45, 0.05, 0.34, 0.07])[:, None, None])[3, 0, 0])
    values[0, 0, 0] = np.nan
    assert np.isnan(indices(values)[3]).all()
    assert encode(np.array([0.78329, -0.7, np.nan])).tolist() == [7833, -7000, NA]
    with pytest.raises(ValueError):
        encode(np.array([4.9]))


def test_mask_expansion_complete_spectra_and_missing_dn():
    m = np.full((5, 5), 4, dtype=np.uint8)
    m[2, 2] = 9
    ok = clear(m)
    assert ok.sum() == 16 and not ok[1, 2]
    with pytest.raises(ValueError):
        clear(m + 20)
    d = np.full((10, 10), 2000, dtype=np.uint16)
    d[1, 1] = 0
    d[6, 0] = 1000
    a = reflectance(d, 0.0001, -0.1, 2)
    assert np.isnan(a[0, 0]) and a[3, 0] == pytest.approx(0.075, abs=1e-6)
    x = np.stack([a, np.ones_like(a)])
    y = np.full_like(x, 0.2)
    fallback = np.ones_like(ok)
    fallback[1, 1] = False
    obs, source = mosaic(x, y, ok, fallback)
    assert source[0, 0] == 2 and source[2, 3] == 2 and source[4, 4] == 1
    assert np.isnan(obs[:, 1, 1]).all() and source[1, 1] == 0
    np.testing.assert_allclose(obs[:, 0, 0], [0.2, 0.2])
    with pytest.raises(ValueError):
        mosaic(x[:, :4], y, ok, fallback)
    with pytest.raises(ValueError):
        reflectance(d[:, :9], 1.0, 0.0, 2)
    with pytest.raises(ValueError):
        reflectance(d, 1.0, 0.0, 4)


def test_majority_includes_mixed_vegetation_and_excludes_unknowns():
    raw = np.array([[1, 1, 2, 11, 7, 2, 7, 7, 8, 8], [1, 7, 4, 5, 2, 7, 0, 7, 8, 8]])
    np.testing.assert_array_equal(majority(raw), [[1, 2, 0, 3, 0]])
    with pytest.raises(ValueError):
        majority(raw + 12)


def test_surface_temperature_quality_bits_and_uncertainty():
    pixel = np.array([64, 64 + 128, 1, 2, 4, 8, 16, 32, 0, 0, 0, 0, 21824])
    sat = np.zeros_like(pixel)
    sat[8] = 1
    qa = np.full_like(pixel, 300)
    qa[9:11] = [-9999, 301]
    dn = np.full_like(pixel, 46000)
    dn[11] = 0
    assert np.where(thermal_valid(pixel, sat, qa, dn))[0].tolist() == [0, 1, 12]
    assert np.where(thermal_valid(pixel, sat, qa, dn, None))[0].tolist() == [0, 1, 10, 12]


def test_real_projection_round_trip_and_named_band_clip(tmp_path):
    assert sum(w.height for w in slabs(113)) == H
    a = tmp_path / "original.tif"
    b = tmp_path / "clip.tif"
    values = np.stack([np.ones((H, H), dtype=np.int16) * i for i in (2500, 5000)])
    with grid(a, ["red", "green"], scale=0.0001, source="unit test") as dst:
        dst.write(values)
    geom = transform_geom(
        EPSG, 4326, mapping(box(WEST + 101, NORTH - 199, WEST + 179, NORTH - 121))
    )
    row = clip(a, geom, b, ["green"])
    assert row["shape"] == [1, 4, 4] and row["bands"] == ["green"]
    with rio.open(b) as ds:
        assert ds.crs.to_epsg() == EPSG and ds.tags()["source"] == "unit test"
        assert ds.transform.c == transform().c + 100 and ds.transform.f == NORTH - 120
        np.testing.assert_allclose(read(ds, ["green"]), 0.5)
        with pytest.raises(ValueError):
            read(ds, ["red"])
    for arg in ({"type": "Point", "coordinates": [-74.0, 41.0]}, mapping(box(1, 2, 3, 4))):
        with pytest.raises(ValueError):
            clip(a, arg, b)
    with pytest.raises(ValueError):
        clip(a, geom, b, ["red", "red"])
    with pytest.raises(ValueError):
        clip(a, geom, a)
