"""Binned kernel density on projected OSM coordinates, with a separate display raster."""

import base64
import io
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from PIL import Image, PngImagePlugin
from pyproj import Transformer
from scipy.ndimage import gaussian_filter, map_coordinates

STEP = 100  # metre cells
DISPLAY = 512
WIDTHS = (250, 500, 1000)
UTM = 32618
Bounds = tuple[float, float, float, float]
TO_METRIC = Transformer.from_crs(4326, UTM, always_xy=True)
TO_DISPLAY = Transformer.from_crs(4326, 3857, always_xy=True)
FROM_DISPLAY = Transformer.from_crs(3857, UTM, always_xy=True)
COLORS = [
    (20, 47, 101, 0),
    (28, 121, 175, 105),
    (11, 204, 197, 178),
    (136, 243, 203, 212),
    (255, 204, 113, 230),
    (255, 115, 67, 252),
]


@dataclass(frozen=True)
class Mesh:
    xmin: float
    ymin: float
    shape: tuple[int, int]
    sample: np.ndarray


@lru_cache(maxsize=2)
def mesh(bounds: Bounds) -> Mesh:
    west, south, east, north = bounds
    if not -76 <= west < east <= -72 or not 39 <= south < north <= 42:
        raise ValueError("Expected an NYC area bounding box")
    left, bottom, right, top = TO_METRIC.transform_bounds(*bounds, densify_pts=64, errcheck=True)
    margin = STEP + 4 * max(WIDTHS)
    xmin, ymin = np.floor(np.asarray([left, bottom]) / STEP) * STEP - margin
    xmax, ymax = np.ceil(np.asarray([right, top]) / STEP) * STEP + margin
    shape = (int((ymax - ymin) / STEP), int((xmax - xmin) / STEP))
    if max(shape) > 1000:
        raise ValueError("The analysis area exceeds the local grid budget")
    x0, y0, x1, y1 = TO_DISPLAY.transform_bounds(*bounds, errcheck=True)
    mid = (np.arange(DISPLAY) + 0.5) / DISPLAY
    u, v = np.meshgrid(x0 + (x1 - x0) * mid, y1 + (y0 - y1) * mid)
    x, y = FROM_DISPLAY.transform(u, v, errcheck=True)
    sample = np.stack([(y - ymin) / STEP - 0.5, (x - xmin) / STEP - 0.5])
    sample.flags.writeable = False
    return Mesh(float(xmin), float(ymin), shape, sample)


def density(xy: np.ndarray, grid: Mesh, sigma: int) -> np.ndarray:
    """Elements per square kilometre. Pad the grid so the full kernel mass is retained."""
    if sigma not in WIDTHS:
        raise ValueError("Use a smoothing distance of 250, 500 or 1000 metres")
    if xy.ndim != 2 or xy.shape[1] != 2 or not np.isfinite(xy).all():
        raise ValueError("Expected a finite coordinate matrix")
    x, y = TO_METRIC.transform(xy[:, 0], xy[:, 1], errcheck=True)
    r, c = (
        np.floor((q - offset) / STEP).astype(np.intp)
        for q, offset in ((y, grid.ymin), (x, grid.xmin))
    )
    rad = 4 * sigma / STEP
    if any(
        (indices < rad).any() or (indices >= n - rad).any()
        for indices, n in zip((r, c), grid.shape, strict=True)
    ):
        raise ValueError("Element outside the padded analysis area")
    hist = np.zeros(grid.shape, dtype=np.float64)
    np.add.at(hist, (r, c), 1)
    return gaussian_filter(hist, sigma / STEP, mode="constant", truncate=4.0) * (1000 / STEP) ** 2


def render(xy: np.ndarray, bounds: Bounds, sigma: int, credit: str) -> dict:
    """Sample the projected surface into a north-up Web Mercator image for display only."""
    grid = mesh(bounds)
    values = density(xy, grid, sigma)
    surface = map_coordinates(values, grid.sample, order=1)
    peak = float(surface.max())
    ticks = np.linspace(0, 1, len(COLORS))
    info = {
        "bounds": bounds,
        "metric_epsg": UTM,
        "display_epsg": 3857,
        "cell_m": STEP,
        "image_pixels": DISPLAY,
        "peak_per_km2": peak,
        "levels": [
            {"value": float(t**2 * peak), "color": "#" + bytes(rgba[:3]).hex()}
            for t, rgba in zip(ticks, COLORS, strict=True)
        ],
        "volume": round(float(values.sum() * (STEP / 1000) ** 2), 8),
    }
    if peak == 0:
        return {**info, "png": None}
    index = np.rint(np.sqrt(surface / peak) * 255).astype(np.uint8)
    colors = np.column_stack(
        [np.interp(np.linspace(0, 1, 256), ticks, channel) for channel in zip(*COLORS, strict=True)]
    )
    pixels = np.rint(colors).astype(np.uint8)[index]
    buf = io.BytesIO()
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Source", credit)
    metadata.add_text(
        "Description", f"Estimated mapped elements/km2. Gaussian sigma {sigma} m. Peak {peak:.5f}."
    )
    Image.fromarray(pixels).save(buf, format="PNG", pnginfo=metadata, compress_level=3)
    return {**info, "png": base64.b64encode(buf.getvalue()).decode("ascii")}
