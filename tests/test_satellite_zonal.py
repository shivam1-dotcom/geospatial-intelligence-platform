from pathlib import Path

import numpy as np
import pytest

from geomind.io import read_json
from geomind.satellite.atlas import Atlas
from geomind.satellite.zonal import aggregate, archive, build, build_native, transitions

SAMPLE = Path("data/sample")
TABLE = SAMPLE / "imagery-zones"


@pytest.fixture(scope="module")
def release():
    meta = read_json(SAMPLE / "nyc" / "snapshot.json")
    return archive(
        TABLE, Atlas(SAMPLE / "imagery").meta, meta["dataset"], meta["files"]["analysis.parquet"]
    )


def test_all_native_cells_reconcile(release):
    report = read_json(Path("reports/imagery-areas.json"))
    assert release["total"] == report["region"]
    assert len(release["rows"]) == 264
    assert release["total"]["grid_cells"] == 1536**2
    assert aggregate(release["rows"][1:]) == report["mapped"]
    assert all(r["common_cells"] <= r["grid_cells"] for r in release["rows"])
    assert sum(r["common_cells"] > 0 for r in release["rows"][1:]) == report["zones_with_support"]
    zeros = aggregate([release["rows"][1]])
    assert zeros["ndvi"] == [None, None] and not zeros["common_cells"]
    for source in ("model", "reference"):
        assert sum(report["mapped"][source]["net_km2"]) == pytest.approx(0, abs=1e-8)


def test_small_transition_tensor_and_bad_inputs(release):
    ids = np.array([0, 1, 1, 1, 2])
    a = np.array([1, 1, 1, 2, 3])
    b = np.array([2, 1, 1, 3, 3])
    mat = transitions(ids, a, b, 3)
    assert mat.sum() == 5 and mat[0, 0, 1] == 1 and mat[1, 0, 0] == 2 and mat[1, 1, 2] == 1
    with pytest.raises(ValueError):
        transitions(ids, a, np.zeros_like(b), 3)
    with pytest.raises(ValueError):
        aggregate(release["rows"][:1] * 2)
    with pytest.raises(ValueError):
        aggregate([dict(release["rows"][0], common_cells=5)])
    with pytest.raises(ValueError):
        archive(TABLE, Atlas(SAMPLE / "imagery").meta, "0000000000000000", "wrong")


def test_regenerate_and_verify_one_polygon_by_inverse_cell_lookup(
    tmp_path, release, verification_inputs
):
    if verification_inputs is None and not Path("data/gold/satellite/manifest.json").exists():
        pytest.skip("Original TIFFs required for native spatial audit")
    rio = pytest.importorskip("rasterio")
    import geopandas as gpd
    import shapely

    from geomind.satellite.grid import read

    if verification_inputs is None:
        root = Path("data/silver/satellite")
        result = build(Path("data"), SAMPLE / "nyc", SAMPLE / "imagery", tmp_path)
    else:
        root = verification_inputs / "native"
        result = build_native(root, SAMPLE / "nyc", SAMPLE / "imagery", tmp_path)
    assert result["id"] == release["meta"]["id"]
    zones = gpd.read_parquet(SAMPLE / "nyc" / "analysis.parquet").to_crs(32618)
    polygon = zones.loc[zones.zone_id == 230, "geometry"].iloc[0]
    moments = []
    for year in (2018, 2023):
        with rio.open(root / f"optical-{year}.tif") as ds:
            values = read(ds, ["ndvi"])[0]
            x = ds.bounds.left + 20 * np.arange(ds.width) + 10
            y = ds.bounds.top - 20 * np.arange(ds.height) - 10
            mask = shapely.contains_xy(polygon, x[None, :], y[:, None])
            moments.append(values[mask].astype(float))
    row = next(r for r in release["rows"] if r["zone_id"] == 230)
    assert mask.sum() == row["grid_cells"]
    ok = np.isfinite(moments).all(axis=0)
    assert ok.sum() == row["ndvi_cells"]
    assert row["ndvi"] == pytest.approx([r[ok].sum() for r in moments])
