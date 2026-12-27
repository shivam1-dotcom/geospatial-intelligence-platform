"""Spot check the projected surface against a direct four-pixel weighted source read."""

from contextlib import ExitStack
from pathlib import Path

import numpy as np
import rasterio as rio
from rasterio.warp import transform
from rasterio.windows import Window

from geomind.config import Settings
from geomind.environment.sources import TILES, dem
from geomind.ingestion.registry import resolve
from geomind.io import checksum, write_json


def audit(home: Path, n: int = 512, seed: int = 42) -> dict:
    output = home / "gold" / "environment" / "terrain.tif"
    with ExitStack() as stack:
        sources = {k: stack.enter_context(rio.open(resolve(home, dem(k)))) for k in TILES}
        ds = stack.enter_context(rio.open(output))
        elev = ds.read(1)
        valid = np.flatnonzero(elev.ravel() != ds.nodata)
        take = np.random.default_rng(seed).choice(valid, n, replace=False)
        rows, cols = np.unravel_index(take, elev.shape)
        x, y = rio.transform.xy(ds.transform, rows, cols, offset="center")
        lons, lats = transform(ds.crs, "EPSG:4269", x, y)
        err = []
        west = 0
        for row, col, lon, lat in zip(rows, cols, lons, lats, strict=True):
            west += int(lon < -74)
            source = sources["n41w075" if lon < -74 else "n41w074"]
            i = int(np.floor((source.bounds.top - lat) / source.res[1] - 0.5))
            j = int(np.floor((lon - source.bounds.left) / source.res[0] - 0.5))
            a, b = source.xy(i, j)
            dx, dy = (lon - a) / source.res[0], (b - lat) / source.res[1]
            z = source.read(1, window=Window(j, i, 2, 2)).astype(float)
            expected = np.array([1 - dy, dy]) @ z @ np.array([1 - dx, dx])
            err.append(abs(float(elev[row, col]) - expected))
    if not 0 < west < n or not np.isfinite(err).all() or max(err) > 0.0001:
        raise ValueError("Check elevation alignment")
    return {
        "seed": seed,
        "west": west,
        "east": n - west,
        "n": n,
        "maximum_absolute_m": max(err),
        "sha256": checksum(output),
    }


if __name__ == "__main__":
    result = audit(Settings().home)
    print(result)
    write_json(Path("reports/terrain-check.json"), result)
