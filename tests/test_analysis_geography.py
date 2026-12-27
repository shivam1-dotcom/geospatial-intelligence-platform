from pathlib import Path

import shapely
from fastapi.testclient import TestClient
from shapely.geometry import shape

from backend.api import create_app
from backend.snapshot import Snapshot
from geomind.io import read_json


def test_full_boundary_and_display_remain_distinct():
    app = create_app()
    data = app.state.data
    assert data.precise and len(data.geometries) == 263
    assert shapely.covers(data.geometries, shapely.points(data.anchors)).all()
    key = data.lookup[230]
    display = shapely.make_valid(shape(data.features[key]["geometry"]))
    extra = data.geometries[key].difference(display)
    point = extra.representative_point()
    assert not display.covers(point)
    with TestClient(app) as c:
        entry = c.get("/api/v1/spatial/nearest", params={"lon": point.x, "lat": point.y}).json()
        assert 230 in entry["contains"]
        ring = list(point.buffer(0.000001).exterior.coords)
        match = c.post("/api/v1/spatial/query", json={"ring": ring}).json()
        assert 230 in match["ids"] and "full" in match["method"]


def test_existing_snapshots_keep_display_compatibility(tmp_path):
    import json
    import os
    import shutil

    root = Path("data/sample/nyc")
    meta = read_json(root / "snapshot.json")
    meta["files"].pop("analysis.parquet")
    for name in meta["files"]:
        try:
            os.link(root / name, tmp_path / name)
        except OSError:
            shutil.copyfile(root / name, tmp_path / name)
    (tmp_path / "snapshot.json").write_text(json.dumps(meta), encoding="utf-8")
    snap = Snapshot(tmp_path)
    assert not snap.precise
    assert snap.geometries[0].equals_exact(shape(snap.features[0]["geometry"]), 0)
