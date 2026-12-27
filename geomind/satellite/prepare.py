"""Clear-sky mosaics, spectral measures, reference harmonization and thermal QA."""

from contextlib import ExitStack
from pathlib import Path
from time import perf_counter

import numpy as np
import rasterio as rio
from rasterio.warp import Resampling, reproject
from rasterio.windows import Window
from scipy.ndimage import binary_dilation

from geomind.io import checksum, fingerprint, verify_bundle, write_json
from geomind.satellite.acquire import path_for
from geomind.satellite.catalog import (
    EPSG,
    IO,
    IO_CLASSES,
    LABEL,
    LANDSAT,
    NOTICE,
    OPTICAL,
    SCENES,
    SIDE,
    THERMAL,
    Scene,
)
from geomind.satellite.grid import (
    FEATURES,
    NA,
    OPT_YEARS,
    S2_BANDS,
    TEMP_YEARS,
    H,
    grid,
    slabs,
    transform,
)

FILES = tuple(
    [f"{part}-{year}.tif" for year in OPT_YEARS for part in ("optical", "source", "reference")]
    + [f"thermal-{y}.tif" for y in TEMP_YEARS]
)
CLASSES = ("water", "vegetation", "built")
UNITS = 10000


def safe_ratio(a: np.ndarray, b: np.ndarray, tolerance: float = 0.0001) -> np.ndarray:
    return np.divide(a, b, out=np.full_like(a, np.nan, dtype=np.float32), where=b > tolerance)


def indices(bands: np.ndarray) -> np.ndarray:
    """Physical reflectance ordered as in S2_BANDS. Undefined ratios stay missing."""
    blue, green, red, nir, swir, _ = np.maximum(bands.astype("f", copy=False), 0)
    ndvi = safe_ratio(nir - red, nir + red)
    ndwi = safe_ratio(green - nir, green + nir)
    ndbi = safe_ratio(swir - nir, swir + nir)
    evi = safe_ratio(2.5 * (nir - red), nir + 6 * red - 7.5 * blue + 1, 0.05)
    evi[np.abs(evi) > 1] = np.nan
    return np.stack([ndvi, ndwi, ndbi, evi])


def encode(x: np.ndarray, units: int = UNITS) -> np.ndarray:
    rounded = np.rint(x * units)
    if np.any(np.isfinite(x) & ((rounded <= NA) | (rounded > 32767))):
        raise ValueError("Raster values exceed signed 16-bit encoding")
    return np.where(np.isfinite(rounded), rounded, NA).astype("int16")


def clear(scl: np.ndarray) -> np.ndarray:
    if not np.isin(scl, np.arange(12)).all():
        raise ValueError("Unknown Sentinel scene class")
    # Retain vegetation, non-vegetated land and water only. Extend exclusions 20 m.
    return ~binary_dilation(~np.isin(scl, (4, 5, 6)), structure=np.ones((3, 3), dtype=bool))


def fold(x: np.ndarray) -> np.ndarray:
    h, w = x.shape
    if h % 2 or w % 2:
        raise ValueError("Expected 2 by 2 nested cells")
    return x.reshape(h // 2, 2, w // 2, 2)


def reflectance(dn: np.ndarray, scale: float, offset: float, ratio: int) -> np.ndarray:
    if ratio == 2:
        block = fold(dn)
        values = np.mean(block, axis=(1, 3), dtype="float32")
        values[np.any(block == 0, axis=(1, 3))] = np.nan
    elif ratio == 1:
        values = dn.astype("float32")
        values[dn == 0] = np.nan
    else:
        raise ValueError("Unsupported pixel nesting")
    return values * scale + offset


def mosaic(
    x: np.ndarray, y: np.ndarray, clear_x: np.ndarray, clear_y: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    if x.shape != y.shape or clear_x.shape != x.shape[1:] or clear_x.shape != clear_y.shape:
        raise ValueError("Misaligned imagery")
    a = clear_x & np.isfinite(x).all(axis=0)
    b = clear_y & np.isfinite(y).all(axis=0)
    source = np.where(a, 1, np.where(b, 2, 0)).astype("uint8")
    result = np.where(a[None], x, y)
    result[:, source == 0] = np.nan
    return result, source


def block(inputs: dict, scene: Scene, win: Window) -> np.ndarray:
    layers = []
    for k in S2_BANDS:
        band = scene.bands[k]
        r = 20 // band.resolution
        d = inputs[k].read(
            1, window=Window(win.col_off * r, win.row_off * r, win.width * r, win.height * r)
        )
        layers.append(reflectance(d, band.scale, band.offset, r))
    return np.stack(layers)


def aligned(path: Path, resolution: int, stack: ExitStack) -> rio.DatasetReader:
    ds = stack.enter_context(rio.open(path))
    n = SIDE // resolution
    if ds.shape != (n, n) or ds.transform != transform(resolution) or ds.crs.to_epsg() != EPSG:
        raise ValueError("Optical and reference inputs must nest exactly")
    return ds


def optical(year: int, root: Path, paths: dict[Scene, dict[str, Path]]) -> dict:
    scenes = [s for s in paths if s.group == OPTICAL and int(s.date[:4]) == year]
    first, last = scenes
    counts = np.zeros(3, dtype="int64")
    missing = np.zeros(len(FEATURES), dtype="int64")
    with ExitStack() as stack:
        sources = [
            {k: aligned(p, s.bands[k].resolution, stack) for k, p in paths[s].items()}
            for s in scenes
        ]
        masks = [d["scl"].read(1) for d in sources]
        masks_hist = [np.bincount(arr.ravel(), minlength=12).tolist() for arr in masks]
        valid = [clear(m) for m in masks]
        out = stack.enter_context(
            grid(
                root / f"optical-{year}.tif",
                FEATURES,
                scale=1 / UNITS,
                credit=NOTICE,
                first=first.item,
                second=last.item,
            )
        )
        provenance = stack.enter_context(
            grid(
                root / f"source-{year}.tif",
                ["source"],
                categorical=True,
                credit=NOTICE,
                first=first.item,
                second=last.item,
            )
        )
        for win in slabs():
            sl = slice(int(win.row_off), int(win.row_off + win.height))
            raw, ids = mosaic(
                block(sources[0], first, win),
                block(sources[1], last, win),
                valid[0][sl],
                valid[1][sl],
            )
            counts += np.bincount(ids.ravel(), minlength=3)
            output = encode(np.concatenate([raw, indices(raw)]))
            missing += np.count_nonzero(output == NA, axis=(1, 2))
            out.write(output, window=win)
            provenance.write(ids, 1, window=win)
    if counts.sum() != H * H or not counts[1]:
        raise ValueError("Empty or incomplete optical support")
    return {
        "scenes": [s.item for s in scenes],
        "dates": [s.date for s in scenes],
        "scene_class_histogram": masks_hist,
        "clear_after_buffer": [int(a.sum()) for a in valid],
        "missing": int(counts[0]),
        "primary": int(counts[1]),
        "fill": int(counts[2]),
        "valid_fraction": float(1 - counts[0] / (H * H)),
        "nodata": dict(zip(FEATURES, missing.tolist(), strict=True)),
    }


def majority(labels: np.ndarray) -> np.ndarray:
    """Require three matching 10 m reference labels in a 20 m pixel after regrouping."""
    if not np.isin(labels, list(IO_CLASSES)).all():
        raise ValueError("Unknown land-cover label")
    result = np.zeros((labels.shape[0] // 2, labels.shape[1] // 2), dtype="uint8")
    for group, values in enumerate(((1,), (2, 4, 5, 11), (7,)), 1):
        votes = np.count_nonzero(fold(np.isin(labels, values)), axis=(1, 3))
        result[votes >= 3] = group
    return result


def reference(scene: Scene, path: Path, root: Path) -> dict:
    raw = np.zeros(12, dtype="int64")
    counts = np.zeros(4, dtype="int64")
    with ExitStack() as stack:
        src = aligned(path, 10, stack)
        out = stack.enter_context(
            grid(
                root / f"reference-{scene.date}.tif",
                ["class"],
                categorical=True,
                credit=IO,
                scene=scene.item,
                recode="1 water, 2 vegetation, 3 built, 0 omitted or mixed",
            )
        )
        for win in slabs():
            part = src.read(1, window=Window(0, win.row_off * 2, win.width * 2, win.height * 2))
            label = majority(part)
            raw += np.bincount(part.ravel(), minlength=12)
            counts += np.bincount(label.ravel(), minlength=4)
            out.write(label, 1, window=win)
    return {
        "scene": scene.item,
        "original": {IO_CLASSES[k]: int(raw[k]) for k in IO_CLASSES},
        "regrouped": dict(zip(("omitted", *CLASSES), counts.tolist(), strict=True)),
    }


def thermal_valid(
    pixel: np.ndarray,
    saturation: np.ndarray,
    uncertainty: np.ndarray,
    temp_dn: np.ndarray,
    max_centikelvin: int | None = 300,
) -> np.ndarray:
    """USGS Collection 2 Level 2 QA flags for Landsat 8. Bit 7 denotes water and is retained."""
    return (
        ((pixel & 63) == 0)
        & (saturation == 0)
        & (uncertainty >= 0)
        & ((uncertainty <= max_centikelvin) if max_centikelvin is not None else True)
        & (temp_dn > 0)
    )


def thermal(scene: Scene, paths: dict[str, Path], root: Path) -> dict:
    n = SIDE // 30
    data = {}
    for key, path in paths.items():
        with rio.open(path) as ds:
            dst = np.empty((n, n), dtype=ds.dtypes[0])
            # Deliberately pass native arrays, including fill, through the same nearest-cell mapping.
            if ds.crs.to_epsg() != EPSG or ds.count != 1:
                raise ValueError("Unexpected thermal input")
            reproject(
                source=ds.read(1),
                destination=dst,
                src_transform=ds.transform,
                src_crs=ds.crs,
                dst_transform=transform(30),
                dst_crs=ds.crs,
                resampling=Resampling.nearest,
                num_threads=1,
            )
            data[key] = dst
    dn = data["lwir11"]
    # Keep valid temperatures and the uncertainty band together. Consumers can compare caps.
    mask = thermal_valid(data["qa_pixel"], data["qa_radsat"], data["qa"], dn, None)
    water = (data["qa_pixel"] & 128) != 0
    band = scene.bands["lwir11"]
    temp = dn.astype("f") * band.scale + band.offset - 273.15
    mask &= (temp >= -50) & (temp <= 85)
    if not mask.any():
        raise ValueError("No valid surface temperature samples")
    stack = np.stack([temp, data["qa"].astype("f") * scene.bands["qa"].scale, water.astype("f")])
    stack[:, ~mask] = np.nan
    with grid(
        root / f"thermal-{scene.date[:4]}.tif",
        ["surface_c", "uncertainty_k", "water_flag"],
        resolution=30,
        scale=0.01,
        credit=LANDSAT,
        scene=scene.item,
        date=scene.date,
    ) as out:
        out.write(encode(stack, 100))
    return {
        "scene": scene.item,
        "date": scene.date,
        "valid": int(mask.sum()),
        "land": int((mask & ~water).sum()),
        "share": float(mask.mean()),
        "uncertainty_sensitivity": {
            str(k): {
                "fraction": float((mask & (data["qa"] <= 100 * k)).mean()),
                "land": int((mask & ~water & (data["qa"] <= 100 * k)).sum()),
            }
            for k in (3, 4, 5)
        },
        "surface_c_p05_p50_p95": np.percentile(temp[mask], [5, 50, 95]).tolist(),
        "median_uncertainty_k": float(np.median(stack[1, mask])),
    }


def build(home: Path) -> dict:
    start = perf_counter()
    root = home / "silver" / "satellite"
    paths = {s: {k: path_for(home, s, k) for k in s.bands} for s in SCENES}
    with rio.Env(GDAL_CACHEMAX=32 * 1024 * 1024):
        optical_stats = {}
        for y in OPT_YEARS:
            optical_stats[str(y)] = optical(y, root, paths)
            print("optical", y, optical_stats[str(y)]["valid_fraction"], flush=True)
        labels = {
            s.date: reference(s, d["data"], root) for s, d in paths.items() if s.group == LABEL
        }
        heat = {s.date[:4]: thermal(s, d, root) for s, d in paths.items() if s.group == THERMAL}
    meta = {
        "epsg": EPSG,
        "affine": list(transform())[:6],
        "shape": [H, H],
        "source_objects": {p.name: p.parent.name for d in paths.values() for p in d.values()},
        "optical": optical_stats,
        "reference": labels,
        "thermal": heat,
        "files": {name: checksum(root / name) for name in FILES},
        "attribution": [NOTICE, IO, LANDSAT],
    }
    write_json(root / "manifest.json", {**meta, "id": fingerprint(meta)})
    return {**verify_bundle(root, FILES), "elapsed_seconds": perf_counter() - start}
