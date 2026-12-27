"""Render a single aligned, pseudomercator display grid from the analytical GeoTIFFs."""

from functools import lru_cache
from pathlib import Path
from time import perf_counter

import numpy as np
import rasterio as rio
from PIL import Image
from pyproj import Transformer
from rasterio.warp import transform_bounds

from geomind.io import checksum, fingerprint, staged, verify_bundle, write_json
from geomind.satellite.atlas import HEAT, IMAGES, YEARS, Atlas
from geomind.satellite.catalog import BBOX, EPSG, NORTH, SIDE, WEST
from geomind.satellite.grid import INDICES, H, read
from geomind.satellite.split import archive
from geomind.satellite.study import PREDICTIONS

PROJECTED = transform_bounds(EPSG, 3857, *BBOX, densify_pts=41)
PIXELS = H
WGS84 = transform_bounds(3857, 4326, *PROJECTED)
LAND = (("Water", "266eb9"), ("Vegetation", "60cd82"), ("Built", "bea17e"))
RAMPS: dict[str, tuple[float, float, int, list[tuple[float, str]]]] = {
    "ndvi": (
        -1.0,
        0.025,
        81,
        [
            (-1, "0b2137"),
            (-0.15, "255780"),
            (0, "88a2a8"),
            (0.15, "caaf85"),
            (0.32, "dfd680"),
            (0.5, "91c959"),
            (0.7, "208355"),
            (1, "0a443f"),
        ],
    ),
    "ndwi": (
        -1.0,
        0.025,
        81,
        [
            (-1, "524262"),
            (-0.4, "926157"),
            (-0.08, "c8ae86"),
            (0, "74b9ad"),
            (0.25, "278cb5"),
            (0.65, "255eae"),
            (1, "0d2269"),
        ],
    ),
    "ndbi": (
        -1.0,
        0.025,
        81,
        [
            (-1, "113557"),
            (-0.55, "14745f"),
            (-0.1, "b1cc8d"),
            (0.10, "edbd86"),
            (0.45, "be5946"),
            (1, "7a2440"),
        ],
    ),
    "delta": (
        -2.0,
        0.02,
        201,
        [
            (-2, "65194a"),
            (-0.3, "d74e55"),
            (-0.12, "e9a17c"),
            (0, "374258"),
            (0.12, "73c697"),
            (0.3, "31ac78"),
            (2, "096338"),
        ],
    ),
    "surface": (
        -10.0,
        0.5,
        161,
        [
            (-10, "162d63"),
            (22, "407cb7"),
            (26, "7dd7d4"),
            (30, "ffe391"),
            (35, "ff9f57"),
            (40, "e34b44"),
            (45, "922349"),
            (70, "4a1f42"),
        ],
    ),
    "uncertainty": (
        0.0,
        0.1,
        151,
        [
            (0, "153963"),
            (2, "2aaea5"),
            (3, "bfe5be"),
            (4, "e6c470"),
            (5, "f28949"),
            (8, "a13354"),
            (15, "651645"),
        ],
    ),
    "strength": (
        0.0,
        0.01,
        101,
        [(0, "572049"), (0.45, "eb7c70"), (0.65, "f9c986"), (0.8, "91d8be"), (1, "138481")],
    ),
    "change": (
        0.0,
        0.005,
        201,
        [
            (0, "162b41"),
            (0.12, "405778"),
            (0.28, "9e779b"),
            (0.45, "ea9280"),
            (0.62, "efbb67"),
            (1, "fff8ae"),
        ],
    ),
}
RAMPS["evi"] = RAMPS["ndvi"]


def colour(v: str) -> list[int]:
    return list(bytes.fromhex(v))


@lru_cache(maxsize=2)
def pixel_index(resolution: int) -> np.ndarray:
    """Inverse-project each display centre without GDAL's approximate transformer."""
    if resolution not in (20, 30):
        raise ValueError("Unknown source scale")
    n = SIDE // resolution
    a, b, c, d = PROJECTED
    op = Transformer.from_crs(3857, EPSG, always_xy=True)
    horizontal = a + (np.arange(PIXELS) + 0.5) * (c - a) / PIXELS
    index = np.full((PIXELS, PIXELS), n * n, dtype="int32")
    for start in range(0, PIXELS, 64):
        end = min(PIXELS, start + 64)
        vertical = d - (np.arange(start, end) + 0.5) * (d - b) / PIXELS
        east, north = op.transform(*np.meshgrid(horizontal, vertical))
        x = np.floor((east - WEST) / resolution).astype("int32")
        y = np.floor((NORTH - north) / resolution).astype("int32")
        valid = (x >= 0) & (x < n) & (y >= 0) & (y < n)
        index[start:end][valid] = y[valid] * n + x[valid]
    index.flags.writeable = False
    return index


def project(a: np.ndarray, resolution: int = 20) -> np.ndarray:
    if a.shape != (SIDE // resolution,) * 2:
        raise ValueError("Unexpected display grid shape")
    # The last value supplies transparent fill beyond the projected footprint.
    return np.append(a.ravel(), np.zeros(1, dtype=a.dtype))[pixel_index(resolution)]


def palette_png(
    path: Path, codes: np.ndarray, palette: list[list[int]], resolution: int = 20
) -> None:
    if codes.dtype != np.uint8 or int(codes.max()) > len(palette) or len(palette) > 255:
        raise ValueError("Unknown map classes")
    img = Image.fromarray(project(codes, resolution))
    img.putpalette(bytes([0, 0, 0] + [v for rgb in palette for v in rgb]))
    with staged(path) as tmp:
        img.save(tmp, format="PNG", transparency=0, compress_level=7)


def categoric(root: Path, name: str, a: np.ndarray, key: tuple[tuple[str, str], ...]) -> dict:
    palette = [colour(rgb) for _, rgb in key]
    palette_png(root / name, a, palette)
    return {
        "labels": [s for s, _ in key],
        "colors": ["#" + c for _, c in key],
        "counts": np.bincount(a.ravel(), minlength=len(key) + 1).tolist(),
        "resolution": 20,
    }


def levels(a: np.ndarray, key: str) -> tuple[np.ndarray, list[list[int]], dict]:
    low, step, n, stops = RAMPS[key]
    domain = low + step * np.arange(n)
    locations, swatches = zip(*stops, strict=True)
    rgb = np.array([colour(c) for c in swatches])
    palette = (
        np.stack([np.interp(domain, locations, x) for x in rgb.T], axis=1)
        .round()
        .astype("uint8")
        .tolist()
    )
    supported = np.isfinite(a)
    v = a[supported]
    if v.size == 0:
        raise ValueError("All map samples missing")
    high = round(float(domain[-1]), 5)
    out = np.zeros(a.shape, dtype="uint8")
    out[supported] = np.clip(1 + np.rint((v - low) / step), 1, n).astype("uint8")
    return (
        out,
        palette,
        {
            "min": low,
            "max": high,
            "step": step,
            "valid": int(v.size),
            "mean": float(v.mean(dtype="float64")),
            "p05_p50_p95": np.percentile(v, [5, 50, 95]).tolist(),
            "clamped": int(((v < low) | (v > high)).sum()),
            "stops": [[k, "#" + s] for k, s in stops],
        },
    )


def continuous(root: Path, name: str, a: np.ndarray, key: str, resolution: int = 20) -> dict:
    codes, palette, description = levels(a, key)
    palette_png(root / name, codes, palette, resolution)
    return {**description, "resolution": resolution}


def composite(path: Path, channels: np.ndarray, maximum: float) -> dict:
    if len(channels) != 3:
        raise ValueError("Three reflectance bands are required")
    valid = np.isfinite(channels).all(axis=0)
    bands = []
    for x in channels:
        limited = np.clip(np.nan_to_num(x, nan=0) / maximum, 0, 1)
        plane = np.rint(255 * limited ** (1 / 1.65)).astype("uint8")
        bands.append(project(plane))
    alpha = project(valid.astype("uint8") * 255)
    raster = Image.fromarray(np.stack([*bands, alpha], axis=2))
    with staged(path) as tmp:
        raster.save(tmp, format="WEBP", quality=88, method=4)
    return {"valid": int(valid.sum()), "gamma": 1.65, "maximum": maximum, "resolution": 20}


def render(silver: Path, gold: Path, dest: Path, meta: dict) -> dict:
    images = {}
    index = []
    for y in YEARS:
        print("Render", y, flush=True)
        with rio.open(silver / f"optical-{y}.tif") as ds:
            for kind, keys, hi in (
                ("natural", ("red", "green", "blue"), 0.33),
                ("infrared", ("nir", "red", "green"), 0.48),
            ):
                name = f"{kind}-{y}.webp"
                images[name] = composite(dest / name, read(ds, keys), hi)
            for key in INDICES:
                values = read(ds, [key])[0]
                name = f"{key}-{y}.png"
                images[name] = continuous(dest, name, values, key)
                if key == "ndvi":
                    index.append(values)
        for kind, root in (
            ("classification", gold),
            ("reference", silver),
            ("source", silver),
            ("strength", gold),
        ):
            name = f"{kind}-{y}.png"
            with rio.open(root / f"{kind}-{y}.tif") as ds:
                if kind == "strength":
                    images[name] = continuous(dest, name, read(ds, ["max_class_score"])[0], kind)
                else:
                    labels: tuple[tuple[str, str], ...] = LAND
                    if kind == "source":
                        a, b = meta["optical"][str(y)]["dates"]
                        labels = ((a, "4772ad"), (b, "f7bc62"))
                    images[name] = categoric(dest, name, ds.read(1), labels)
    images["delta.png"] = continuous(dest, "delta.png", index[1] - index[0], "delta")
    del index
    with rio.open(gold / "change-score.tif") as ds:
        images["change.png"] = continuous(
            dest, "change.png", read(ds, ["change_score"])[0], "change"
        )
    with rio.open(gold / "transition.tif") as ds:
        images["review.png"] = categoric(
            dest,
            "review.png",
            ds.read(1),
            (
                ("No signal", "253748"),
                ("Maps differ", "5587b9"),
                ("Paired only", "af7ed6"),
                ("Both signals", "f1ad4d"),
                ("Review cluster", "ff6461"),
            ),
        )
    with rio.open(gold / "split.tif") as ds:
        images["split.png"] = categoric(
            dest,
            "split.png",
            ds.read(1),
            (("Training", "258e87"), ("Validation", "9273b7"), ("Test", "e2b664")),
        )
    for y in HEAT:
        with rio.open(silver / f"thermal-{y}.tif") as ds:
            for kind, k in (("surface", "surface_c"), ("uncertainty", "uncertainty_k")):
                name = f"{kind}-{y}.png"
                images[name] = continuous(dest, name, read(ds, [k])[0], kind, 30)
    return images


def run(home: Path, dest: Path) -> dict:
    start = perf_counter()
    silver, meta = archive(home)
    gold = home / "gold" / "satellite"
    report = verify_bundle(gold, PREDICTIONS)
    if report["archive"] != meta["id"]:
        raise ValueError("Input imagery and predictions differ")
    with rio.Env(GDAL_CACHEMAX=32 * 1024 * 1024):
        images = render(silver, gold, dest, meta)
    if set(images) != set(IMAGES):
        raise ValueError("Missing imagery layers")
    west, south, east, north = PROJECTED
    lon, lat = Transformer.from_crs(3857, 4326, always_xy=True).transform(
        (west + east) / 2, (south + north) / 2
    )
    payload = {
        "study": report["id"],
        "footprint": list(BBOX),
        "bounds": list(WGS84),
        "projected_bounds": list(PROJECTED),
        "side": PIXELS,
        "center": [lon, lat],
        "projection": "EPSG:3857",
        "analysis_crs": "EPSG:32618",
        "images": images,
        "files": {k: checksum(dest / k) for k in IMAGES},
        "optical": meta["optical"],
        "thermal": meta["thermal"],
        "attribution": meta["attribution"],
        "disclaimer": report["notice"],
        "region": report["region"],
        "selected": report["selected"],
        "fits": report["test"],
        "validation": report["validation"],
        "holdout": report["holdout"],
    }
    write_json(dest / "manifest.json", {**payload, "id": fingerprint(payload)})
    atlas = Atlas(dest)
    example = atlas.inspect(lon, lat)
    return {
        "atlas": atlas.meta["id"],
        "study": report["id"],
        "bytes": sum((dest / k).stat().st_size for k in IMAGES),
        "planes": len(images),
        "centre_check": example,
        "seconds": perf_counter() - start,
    }
