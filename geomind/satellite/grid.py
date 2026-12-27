"""Fixed analysis grids, georeferenced exports, and projected polygon clips."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import rasterio as rio
from affine import Affine
from rasterio.mask import mask
from rasterio.warp import transform_geom
from rasterio.windows import Window
from shapely.geometry import mapping, shape

from geomind.io import staged
from geomind.satellite.catalog import EPSG, NORTH, SIDE, WEST

NA = -32768
S2_BANDS = ("blue", "green", "red", "nir", "swir16", "swir22")
INDICES = ("ndvi", "ndwi", "ndbi", "evi")
FEATURES = (*S2_BANDS, *INDICES)
OPT_YEARS = (2018, 2023)
TEMP_YEARS = (2018, 2023, 2024)
H = SIDE // 20


def transform(resolution: int = 20) -> Affine:
    return Affine(resolution, 0, WEST, 0, -resolution, NORTH)


def slabs(step: int = 128, size: int = H) -> Iterator[Window]:
    for y in range(0, size, step):
        yield Window(0, y, size, min(size - y, step))


@contextmanager
def grid(
    path: Path,
    description: Sequence[str],
    resolution: int = 20,
    categorical: bool = False,
    scale: float = 1.0,
    **tags: str,
) -> Iterator[rio.io.DatasetWriter]:
    if SIDE % resolution != 0 or not description or len(set(description)) != len(description):
        raise ValueError("Resolution must divide extent and band names must be unique")
    n = SIDE // resolution
    with (
        staged(path) as tmp,
        rio.open(
            tmp,
            "w",
            driver="GTiff",
            count=len(description),
            width=n,
            height=n,
            dtype="uint8" if categorical else "int16",
            transform=transform(resolution),
            crs=EPSG,
            nodata=0 if categorical else NA,
            tiled=True,
            blockxsize=256,
            blockysize=256,
            compress="deflate",
            predictor=2,
        ) as ds,
    ):
        ds.descriptions = tuple(description)
        ds.scales = tuple(float(scale) for _ in description)
        ds.update_tags(**tags)
        yield ds


def read(ds: rio.DatasetReader, keys: Sequence[str], window: Window | None = None) -> np.ndarray:
    """Read only named bands and restore missing cells and physical units."""
    if not keys or len(set(keys)) != len(keys) or set(keys) - set(ds.descriptions):
        raise ValueError("Select distinct available bands")
    indexes = [ds.descriptions.index(name) + 1 for name in keys]
    data = ds.read(indexes, window=window, masked=True, out_dtype="float32").filled(np.nan)
    for i, k in enumerate(indexes):
        data[i] *= ds.scales[k - 1]
        data[i] += ds.offsets[k - 1]
    return data


def clip(source: Path, area: dict, out: Path, bands: Sequence[str] = ()) -> dict:
    """Extract a polygon on the original grid. Input follows RFC 7946 longitude-latitude order."""
    g = shape(area["geometry"] if area.get("type") == "Feature" else area)
    if (
        g.geom_type not in ("Polygon", "MultiPolygon")
        or not g.is_valid
        or g.is_empty
        or not (-180 <= g.bounds[0] < g.bounds[2] <= 180 and -85 <= g.bounds[1] < g.bounds[3] <= 85)
    ):
        raise ValueError("Supply a valid nonempty WGS84 polygon")
    if out.resolve() == source.resolve():
        raise ValueError("Keep the source raster unchanged")
    with rio.open(source) as ds:
        if ds.crs is None or ds.nodata is None:
            raise ValueError("Clip requires a georeferenced raster and declared nodata")
        if bands and (len(set(bands)) != len(bands) or set(bands) - set(ds.descriptions)):
            raise ValueError("Unavailable or duplicate bands")
        indexes = [ds.descriptions.index(b) + 1 for b in bands] if bands else list(ds.indexes)
        values, affine = mask(
            ds, [transform_geom(4326, ds.crs, mapping(g))], crop=True, indexes=indexes
        )
        if not np.any(values != ds.nodata):
            raise ValueError("Clip contains no valid samples")
        settings = ds.profile | {
            "height": values.shape[1],
            "width": values.shape[2],
            "transform": affine,
            "count": len(indexes),
        }
        with staged(out) as tmp, rio.open(tmp, "w", **settings) as dst:
            dst.write(values)
            dst.descriptions = tuple(ds.descriptions[i - 1] for i in indexes)
            dst.scales = tuple(ds.scales[i - 1] for i in indexes)
            dst.offsets = tuple(ds.offsets[i - 1] for i in indexes)
            dst.update_tags(**ds.tags())
        return {
            "shape": list(values.shape),
            "affine": list(affine)[:6],
            "crs": str(ds.crs),
            "bands": [ds.descriptions[i - 1] for i in indexes],
            "output": str(out),
        }
