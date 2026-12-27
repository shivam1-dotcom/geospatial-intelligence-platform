"""Independently check the center of sampled published map cells against analytical GeoTIFFs."""

from pathlib import Path

import numpy as np
import rasterio as rio
from pyproj import Transformer

from geomind.io import write_json
from geomind.satellite.atlas import Atlas


def check(root: Path = Path("data"), viewer: Path = Path("data/sample/imagery")) -> dict:
    atlas = Atlas(viewer)
    rng = np.random.default_rng(42)
    targets = (
        ("ndvi-2023", "optical-2023.tif", "ndvi"),
        ("classification-2018", "classification-2018.tif", "land_cover"),
        ("surface-2024", "thermal-2024.tif", "surface_c"),
        ("review", "transition.tif", "review"),
    )
    points = []
    a, b, c, d = atlas.bounds
    for x, y in rng.integers(0, atlas.shape, size=(1000, 2)):
        pos = atlas.inverse.transform(
            a + (x + 0.5) * (c - a) / atlas.shape, d - (y + 0.5) * (d - b) / atlas.shape
        )
        try:
            p = atlas.inspect(*pos)
        except ValueError:
            continue
        assert p["col"] == x and p["row"] == y
        points.append(p)
    tr = Transformer.from_crs(4326, 32618, always_xy=True)
    xy = [tr.transform(*p["sample"]) for p in points]
    layers = {}
    for key, name, band in targets:
        info = atlas.meta["images"][key + ".png"]
        base = "gold" if key in ("classification-2018", "review") else "silver"
        valid = errors = 0
        with rio.open(root / base / "satellite" / name) as ds:
            ix = ds.descriptions.index(band) + 1
            for p, s in zip(points, ds.sample(xy, indexes=ix), strict=True):
                value = p["values"][key]
                if float(s[0]) == ds.nodata:
                    errors += int(value is not None)
                    continue
                valid += 1
                if "labels" in info:
                    errors += int(info["labels"][int(s[0]) - 1] != value)
                else:
                    expected = float(s[0]) * ds.scales[ix - 1]
                    errors += int(
                        value is None or abs(value - expected) > info["step"] * 0.5 + 1e-5
                    )
        layers[key] = {"valid": valid, "disagreements": errors}
    return {
        "archive": atlas.meta["id"],
        "requested": 1000,
        "sampled": len(points),
        "seed": 42,
        "layers": layers,
    }


if __name__ == "__main__":
    result = check()
    print(result)
    write_json(Path("reports/atlas-check.json"), result)
    if any(x["disagreements"] > 0 for x in result["layers"].values()):
        raise ValueError("Map cell and native sample differ beyond display rounding")
