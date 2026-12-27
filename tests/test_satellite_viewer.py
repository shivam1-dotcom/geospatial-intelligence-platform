import io
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.api import create_app
from geomind.io import read_json
from geomind.satellite.atlas import IMAGES, Atlas, decode

ROOT = Path("data/sample/imagery")


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())


def test_verified_remote_sensing_context_and_caching(client):
    d = client.get("/api/v1/satellite/context").json()
    assert d["available"] and d["id"] == read_json(Path("reports/atlas.json"))["atlas"]
    assert len(d["images"]) == len(IMAGES)
    assert max(d["validation"], key=d["validation"].get) == d["selected"]
    assert d["holdout"]["replayed"]["land_cover"] == d["fits"][d["selected"]]["n"]
    for name in ("ndvi-2023.png", "natural-2018.webp", "classification-2023.png", "change.png"):
        url = "/api/v1/satellite/layer/" + name
        r = client.get(url)
        assert r.status_code == 200
        assert r.headers["content-type"] == "image/" + name.split(".")[-1]
        with Image.open(io.BytesIO(r.content)) as im:
            assert im.size == (d["side"], d["side"])
            im.load()
        assert client.get(url, headers={"if-none-match": r.headers["etag"]}).status_code == 304
    for x in ("unknown.png", "manifest.json", "a.tif", "not_a_file", "%2e%2e%5cconfig.py"):
        assert client.get("/api/v1/satellite/layer/" + x).status_code == 404


def test_query_samples_same_projected_center_and_dates(client):
    a = Atlas(ROOT)
    lon, lat = a.meta["center"]
    p = client.get("/api/v1/satellite/inspect", params={"lon": lon, "lat": lat}).json()
    assert p["id"] == a.meta["id"]
    assert a.position(*p["sample"]) == (p["col"], p["row"])
    for year in (2018, 2023):
        v = p["values"]
        assert v[f"source-{year}"] in a.meta["optical"][str(year)]["dates"]
        assert -1 <= v[f"ndvi-{year}"] <= 1
        assert (
            v[f"classification-{year}"] in a.meta["images"][f"classification-{year}.png"]["labels"]
        )
    assert v["delta"] == pytest.approx(v["ndvi-2023"] - v["ndvi-2018"], abs=0.04)
    for bad in [(0, 0), (1.0, 100.0), (180.1, 0.0), ("nan", 20)]:
        assert (
            client.get(
                "/api/v1/satellite/inspect", params={"lon": bad[0], "lat": bad[1]}
            ).status_code
            == 422
        )


def test_absent_archive_and_half_step(tmp_path, monkeypatch):
    monkeypatch.setenv("GEOMIND_IMAGERY", str(tmp_path))
    client = TestClient(create_app())
    assert client.get("/api/v1/satellite/context").json() == {"available": False}
    assert client.get("/api/v1/satellite/layer/change.png").status_code == 503
    values = decode(np.array([0, 1, 5], dtype="uint8"), {"min": -1, "step": 0.25})
    np.testing.assert_allclose(values, [np.nan, -1, 0])


def test_display_bins_and_nodata():
    pytest.importorskip("rasterio")
    from geomind.satellite.render import levels

    v = np.array([[np.nan, 0.205, -0.204, 1, -1]], dtype="float32")
    codes, colors, info = levels(v, "ndvi")
    assert codes[0, 0] == 0 and codes.max() == len(colors)
    np.testing.assert_allclose(decode(codes, info), v, atol=info["step"] * 0.5, equal_nan=True)
    with pytest.raises(ValueError):
        levels(v[:, :1], "ndvi")
