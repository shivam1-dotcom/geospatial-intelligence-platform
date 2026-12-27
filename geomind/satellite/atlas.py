"""Read-only viewer archive. Does not require GDAL, model runtimes or external tile access."""

from functools import cached_property, lru_cache
from pathlib import Path

import numpy as np
from PIL import Image
from pyproj import Transformer

from geomind.io import verify_bundle

YEARS = (2018, 2023)
HEAT = (2018, 2023, 2024)
COLOURS = ("natural", "infrared")
QUANTITIES = ("ndvi", "ndwi", "ndbi", "evi", "strength")
CATEGORY = ("classification", "reference", "source")
SINGLE = ("review", "change", "delta", "split")
TEMPERATURE = ("surface", "uncertainty")
IMAGES = tuple(
    [f"{k}-{y}.webp" for k in COLOURS for y in YEARS]
    + [f"{k}-{y}.png" for k in (*QUANTITIES, *CATEGORY) for y in YEARS]
    + [k + ".png" for k in SINGLE]
    + [f"{k}-{y}.png" for k in TEMPERATURE for y in HEAT]
)


class Atlas:
    def __init__(self, path: Path):
        self.path = path
        self.meta = verify_bundle(path, IMAGES)
        if set(self.meta["images"]) != set(IMAGES):
            raise ValueError("Unexpected image catalog")
        self.forward = Transformer.from_crs(4326, 3857, always_xy=True)
        self.inverse = Transformer.from_crs(3857, 4326, always_xy=True)
        self.bounds = self.meta["projected_bounds"]
        self.shape = self.meta["side"]
        self.codes = lru_cache(maxsize=32)(self._read)
        if not 10 <= self.shape <= 4096:
            raise ValueError("Invalid map extent")

    @cached_property
    def context(self) -> dict:
        return {"available": True, **self.meta}

    def position(self, lon: float, lat: float) -> tuple[int, int]:
        a, b, c, d = self.bounds
        x, y = self.forward.transform(lon, lat)
        if not (a <= x < c and b < y <= d):
            raise ValueError("Point outside the regional imagery footprint")
        return min(self.shape - 1, int((x - a) / (c - a) * self.shape)), min(
            self.shape - 1, int((d - y) / (d - b) * self.shape)
        )

    def _read(self, name: str) -> bytes:
        if name not in self.meta["images"] or not name.endswith(".png"):
            raise ValueError("Unknown indexed layer")
        with Image.open(self.path / name) as raster:
            if raster.mode != "P" or raster.size != (self.shape, self.shape):
                raise ValueError("Invalid map dimensions or encoding")
            return raster.tobytes()

    def inspect(self, lon: float, lat: float) -> dict:
        col, row = self.position(lon, lat)
        a, b, c, d = self.bounds
        centre = self.inverse.transform(
            a + (col + 0.5) * (c - a) / self.shape, d - (row + 0.5) * (d - b) / self.shape
        )
        result = {}
        for file, info in self.meta["images"].items():
            if not file.endswith(".png"):
                continue
            code = self.codes(file)[row * self.shape + col]
            if code == 0:
                value = None
            elif "labels" in info:
                value = info["labels"][code - 1]
            else:
                value = round(float(info["min"] + (code - 1) * info["step"]), 4)
            result[file.removesuffix(".png")] = value
        if all(v is None for v in result.values()):
            raise ValueError("No study cells for this point")
        return {
            "id": self.meta["id"],
            "selected": [lon, lat],
            "sample": list(centre),
            "col": col,
            "row": row,
            "values": result,
            "notice": "Nearest display cell. Values use the published display bins. Blanks mean unavailable.",
        }


def decode(codes: np.ndarray, info: dict) -> np.ndarray:
    x = info["min"] + (codes.astype("float32") - 1) * info["step"]
    x[codes == 0] = np.nan
    return x
