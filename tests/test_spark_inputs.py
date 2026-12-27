"""The independent spatial reference needs only the core venv and checked-in files."""

from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest
import shapely

from geomind.io import checksum
from pipelines.spark.prepare import check, pair_table, prepare
from pipelines.spark.reconcile import verified


def test_reference_handles_boundary_ties_and_missing():
    polygons = np.array([shapely.box(0, 0, 1, 1), shapely.box(1, 0, 2, 1)])
    places = [["node", 11, "park", 1, 0.5, ""], ["way", 11, "park", 3, 3, ""]]
    rows = pair_table(polygons, np.array([7, 9]), places).to_pylist()
    assert [(r["element"], r["zone_id"]) for r in rows] == [("node", 7), ("node", 9), ("way", 0)]
    with pytest.raises(ValueError, match="unique"):
        pair_table(polygons, np.array([7, 9]), places + places)
    with pytest.raises(ValueError, match="polygon"):
        pair_table(polygons, np.array([7, 7]), places)


def test_spatial_only_archive_and_integrity(tmp_path: Path, monkeypatch):
    data = Path("data")
    meta = prepare(data, tmp_path, spatial_only=True)
    assert meta["poi"] == 69665 and meta["unmatched"] == 3184 and meta["extra_matches"] == 0
    assert meta["silver"] == {} and "panel" not in meta
    path = tmp_path / "geos.parquet"
    assert pq.ParquetFile(path).metadata.num_rows == meta["pair_rows"]
    with pytest.raises(ValueError, match="checksum"):
        check(path, "0" * 64)
    with pytest.raises(ValueError, match="dependency"):
        verified(data, tmp_path, path)
    jar = tmp_path / "fixture"
    jar.write_bytes(b"test")
    monkeypatch.setattr("pipelines.spark.reconcile.JAR_SHA256", checksum(jar))
    assert verified(data, tmp_path, jar) == meta
    path.write_bytes(b"incomplete")
    with pytest.raises(ValueError, match="GEOS"):
        verified(data, tmp_path, jar)
