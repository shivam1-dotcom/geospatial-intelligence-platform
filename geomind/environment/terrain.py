"""Build an exploratory topographic screen independently of recorded water events."""

from pathlib import Path

import numpy as np
import rasterio as rio
from pyproj import Transformer
from rasterio.windows import Window
from scipy.ndimage import map_coordinates, uniform_filter
from scipy.stats import rankdata

from geomind.environment.sources import TILES, dem, dem_check, dem_info
from geomind.environment.tracts import Grid
from geomind.geospatial.zones import NY_METRIC
from geomind.ingestion.registry import resolve
from geomind.io import staged

GEO = Transformer.from_crs(NY_METRIC, 4269, always_xy=True)
BANDS = ("elevation_m", "local_depression_m", "slope_percent", "terrain_index")
WEIGHTS = (0.4, 0.4, 0.2)


def surface(home: Path, grid: Grid, divide: float = -74.0) -> tuple[np.ndarray, dict]:
    """Exact inverse projection and bilinear interpolation of the two source tiles."""
    if not -74.0012 <= divide <= -73.9988:
        raise ValueError("Choose a boundary inside the shared elevation tiles")
    h, w = grid.labels.shape
    t = grid.transform
    x = t.c + t.a * (np.arange(w) + 0.5)
    z = np.full((h, w), np.nan, dtype="float32")
    seam = np.full_like(z, np.nan)
    hashes = {}
    for tile in sorted(TILES):
        path = resolve(home, dem(tile))
        meta = resolve(home, dem(tile, "xml"))
        dem_info(meta, tile)
        dem_check(path, tile)
        hashes[path.name] = path.parent.name
        hashes[meta.name] = meta.parent.name
        east = tile.endswith("074")
        with rio.open(path) as data:
            # Read a small contiguous source strip per target block. Work in centre coordinates.
            for start in range(0, h, 64):
                end = min(start + 64, h)
                y = t.f + t.e * (np.arange(start, end) + 0.5)
                lon, lat = GEO.transform(*np.meshgrid(x, y))
                col, row = (~data.transform) @ (lon, lat)
                u, v = col - 0.5, row - 0.5
                ok = (u >= 0) & (u < data.width - 1) & (v >= 0) & (v < data.height - 1)
                if not ok.any():
                    continue
                i, j = int(v[ok].min()), int(u[ok].min())
                bottom, right = int(v[ok].max()) + 2, int(u[ok].max()) + 2
                raw = data.read(1, window=Window(j, i, right - j, bottom - i), masked=True).filled(
                    np.nan
                )
                values = np.full(lon.shape, np.nan, dtype="float32")
                values[ok] = map_coordinates(
                    raw, [v[ok] - i, u[ok] - j], order=1, prefilter=False, mode="nearest"
                )
                if east:
                    seam[start:end] = values
                else:
                    shared = np.isfinite(seam[start:end]) & np.isfinite(values)
                    seam[start:end] = np.where(shared, np.abs(values - seam[start:end]), np.nan)
                use = (lon >= divide) if east else (lon < divide)
                z[start:end][use] = values[use]
    mask = grid.labels >= 0
    if not np.isfinite(z[mask]).all() or np.any(np.abs(z[mask]) > 300):
        raise ValueError("Elevation sampling failed on NYC land")
    diff = seam[mask & np.isfinite(seam)]
    return z, {
        "sources": hashes,
        "seam_land": len(diff),
        "seam_absolute_median_p95_max_m": np.quantile(diff, [0.5, 0.95, 1]).tolist()
        if len(diff)
        else [],
        "land_min_median_max_m": np.quantile(z[mask], [0, 0.5, 1]).tolist(),
    }


def percentiles(z: np.ndarray) -> np.ndarray:
    if not z.size or not np.isfinite(z).all():
        raise ValueError("Finite values required to rank terrain")
    return ((rankdata(z, method="average") - 0.5) * 100 / len(z)).astype("float32")


def terrain(
    z: np.ndarray, land: np.ndarray, resolution: int = 30, window: int = 21
) -> dict[str, np.ndarray]:
    if (
        land.shape != z.shape
        or land.dtype != bool
        or z.ndim != 2
        or not land.any()
        or resolution <= 0
        or window % 2 != 1
        or window <= 1
        or not np.isfinite(z[land]).all()
    ):
        raise ValueError("Unsupported terrain grid")
    base = np.where(land, z, 0.0).astype(float)
    support = uniform_filter(land.astype(float), size=window, mode="constant")
    local = uniform_filter(base, size=window, mode="constant")
    depression = np.full(z.shape, np.nan, dtype="float32")
    depression[land] = (local[land] / support[land] - z[land]).round(4)
    dy, dx = np.gradient(z, resolution)
    slope = np.hypot(dy, dx) * 100
    lower = percentiles(-z[land])
    dip = percentiles(depression[land])
    flatter = percentiles(-slope[land])

    def fill(v: np.ndarray) -> np.ndarray:
        plane = np.full(land.shape, np.nan, dtype="float32")
        plane[land] = v
        return plane

    return {
        "elevation_m": fill(z[land]),
        "local_depression_m": depression,
        "slope_percent": fill(slope[land]),
        "terrain_index": fill(WEIGHTS[0] * lower + WEIGHTS[1] * dip + WEIGHTS[2] * flatter),
        "equal": fill((lower + dip + flatter) / 3),
        "low": fill(lower),
    }


def export(path: Path, grid: Grid, planes: dict[str, np.ndarray]) -> None:
    with (
        staged(path) as tmp,
        rio.open(
            tmp,
            "w",
            driver="GTiff",
            count=len(BANDS),
            crs=NY_METRIC,
            dtype="float32",
            height=grid.labels.shape[0],
            width=grid.labels.shape[1],
            nodata=-9999.0,
            tiled=True,
            compress="deflate",
            predictor=3,
            transform=grid.transform,
        ) as ds,
    ):
        ds.descriptions = BANDS
        for i, key in enumerate(BANDS, 1):
            ds.write(np.nan_to_num(planes[key], nan=-9999.0), i)
        ds.update_tags(
            attribution="USGS 3DEP, historical editions, resampled and ranked by GeoMind",
            disclaimer="Relative terrain screen only. No estimate of flood probability or water depth.",
        )
