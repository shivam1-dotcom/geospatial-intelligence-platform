import logging
from dataclasses import asdict
from types import SimpleNamespace

import httpx
import numpy as np
import pytest

from geomind.satellite.catalog import (
    BBOX,
    EPSG,
    HOSTS,
    IO_CLASSES,
    LABEL,
    NORTH,
    SCENES,
    WEST,
    validate,
)


def item(scene):
    return {
        "id": scene.item,
        "bbox": [-75, 40, -73, 41],
        "collection": scene.group,
        "properties": {"proj:epsg": EPSG, "datetime": scene.date + "T12:00:00Z"},
        "assets": {
            name: {
                "href": "https://" + HOSTS[scene.group] + "/" + name + ".tif",
                "file:values": [{"values": [k], "summary": v} for k, v in IO_CLASSES.items()],
                "raster:bands": [
                    {
                        "data_type": band.dtype,
                        "nodata": band.nodata,
                        "scale": band.scale,
                        "offset": band.offset,
                        "spatial_resolution": band.resolution,
                    }
                ],
            }
            for name, band in scene.bands.items()
        },
    }


def test_every_contract_has_provenance_and_rejects_mismatches():
    for scene in SCENES:
        data = item(scene)
        assert validate(data, scene)["item"] == scene.item
        source = asdict(scene.source())
        assert all(source.values())
        band = next(iter(scene.bands))
        assert scene.asset(data, band).schema_version.endswith("window-v1")
        data["assets"][band]["raster:bands"][0]["scale"] += 0.001
        with pytest.raises(ValueError, match="band"):
            validate(data, scene)
        data = item(scene)
        data["properties"]["proj:epsg"] = 4326
        with pytest.raises(ValueError, match="CRS"):
            validate(data, scene)
        if scene.group == LABEL:
            data = item(scene)
            data["assets"][band]["file:values"][0]["summary"] = "changed"
            with pytest.raises(ValueError, match="dictionary"):
                validate(data, scene)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/a.tif",
        "http://" + HOSTS[SCENES[0].group] + "/x.tif",
        "https://" + HOSTS[SCENES[0].group] + "/a.tif?sig=sample",
        "https://" + HOSTS[SCENES[0].group] + "/a.tif#p",
    ],
)
def test_only_public_approved_assets(url):
    scene = SCENES[0]
    data = item(scene)
    data["assets"]["scl"]["href"] = url
    with pytest.raises(ValueError, match="URL"):
        validate(data, scene)


def test_signed_authorization_stays_in_memory():
    pytest.importorskip("rasterio")
    from geomind.satellite.acquire import PrivateURLs, signed

    base = "https://" + HOSTS[LABEL] + "/asset.tif"

    def sign(req):
        return httpx.Response(200, json={"href": base + "?sig=temporary"})

    with httpx.Client(transport=httpx.MockTransport(sign)) as client:
        assert signed(client, base).startswith(base + "?")
        with pytest.raises(ValueError):
            signed(client, base + "2")
    log = logging.makeLogRecord({"msg": "opening %s", "args": (base + "?sig=temporary",)})
    assert PrivateURLs().filter(log)
    assert "temporary" not in log.getMessage()


def test_native_windows_preserve_full_extent_and_original_pixels(tmp_path, monkeypatch):
    rio = pytest.importorskip("rasterio")
    from affine import Affine

    from geomind.satellite import acquire

    shape = SimpleNamespace(
        transform=Affine(30, 0, WEST - 9, 0, -30, NORTH + 5), width=2000, height=2000
    )
    w = acquire.native_window(shape)
    assert tuple((w.col_off, w.row_off, w.width, w.height)) == (0, 0, 1025, 1025)
    shape.width = 1024
    with pytest.raises(ValueError, match="outside"):
        acquire.native_window(shape)
    assert BBOX[2] - BBOX[0] == BBOX[3] - BBOX[1]
    monkeypatch.setattr(acquire, "BBOX", (WEST + 10, NORTH - 70, WEST + 60, NORTH - 20))
    matrix = np.arange(120, dtype=np.uint16).reshape(10, 12)
    source = tmp_path / "one.tif"
    path = tmp_path / "out.tif"
    with rio.open(
        source,
        "w",
        driver="GTiff",
        dtype="uint16",
        height=10,
        width=12,
        count=1,
        transform=Affine(10, 0, WEST, 0, -10, NORTH),
        crs=EPSG,
        nodata=0,
    ) as ds:
        ds.write(matrix, 1)
    with rio.open(source) as ds:
        meta = acquire.extract(ds, SCENES[0], "red", path)
        with pytest.raises(ValueError, match="dimensions"):
            acquire.extract(ds, SCENES[0], "scl", path)
    assert acquire.verify(path, meta)["shape"] == [5, 5]
    with rio.open(path) as ds:
        np.testing.assert_array_equal(ds.read(1), matrix[2:7, 1:6])
        assert tuple(ds.bounds) == acquire.BBOX
    with pytest.raises(ValueError, match="changed"):
        acquire.verify(path, {**meta, "native_sha256": "bad"})
