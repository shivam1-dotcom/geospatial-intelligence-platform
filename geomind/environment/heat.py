"""Same-date urban and vegetated land contrasts and coverage-aware tract summaries."""

import gc
from pathlib import Path
from time import perf_counter

import numpy as np
import rasterio as rio
from scipy.spatial import cKDTree

from geomind.environment.tracts import (
    Grid,
    aggregate,
    aligned,
    exposure,
    histogram,
    land_layer,
    ratio,
)
from geomind.io import checksum, fingerprint, staged, verify_bundle, write_json
from geomind.satellite.grid import OPT_YEARS, TEMP_YEARS, read, transform
from geomind.satellite.split import archive
from geomind.satellite.study import PREDICTIONS

CAPS = (3, 4, 5)
CUTS = np.arange(15.0, 55.25, 0.5)
BLOCK = 300


def block_average(a: np.ndarray, scale: int) -> tuple[np.ndarray, np.ndarray]:
    """300 m square means. Trim the same last 120 m in both products."""
    if a.ndim != 2 or scale not in (20, 30):
        raise ValueError("Use a native plane at 20 or 30 m")
    k = BLOCK // scale
    h, w = a.shape[0] // k, a.shape[1] // k
    if min(h, w) == 0:
        raise ValueError("Need a complete block")
    blocks = a[: h * k, : w * k].reshape(h, k, w, k)
    support = np.isfinite(blocks).sum(axis=(1, 3))
    return ratio(np.nansum(blocks, axis=(1, 3), dtype=float), support), support / k**2


def classes(ndvi: np.ndarray, reference: np.ndarray) -> dict[str, np.ndarray]:
    valid = np.isfinite(ndvi) & (reference > 0)
    veg = np.where(valid, ndvi, np.nan)
    mean, pct = block_average(veg, 20)
    water, leaf, built = (
        block_average(np.where(valid, reference == k, np.nan), 20)[0] for k in (1, 2, 3)
    )
    enough = (pct >= 0.5) & (water <= 0.1)
    return {
        "urban": enough & (built >= 0.9) & (mean <= 0.22),
        "green": enough & (leaf >= 0.65) & (mean >= 0.45),
    }


def contrast(groups: dict[str, np.ndarray], surface_c: np.ndarray, seed: int = 42) -> dict:
    mean, quality = block_average(surface_c, 30)
    if groups["urban"].shape != mean.shape or groups["green"].shape != mean.shape:
        raise ValueError("Optical and thermal block grids differ")
    dest = np.argwhere(groups["green"] & (quality >= 0.5))
    origin = np.argwhere(groups["urban"] & (quality >= 0.5))
    result = {"urban": len(origin), "green": len(dest), "matched": 0}
    if len(dest) == 0 or len(origin) == 0:
        return result
    distance, index = cKDTree(dest).query(origin, k=1)
    keep = distance * BLOCK <= 3000
    if not keep.any():
        return result
    u, g = origin[keep], dest[index[keep]]
    a = mean[u[:, 0], u[:, 1]]
    b = mean[g[:, 0], g[:, 1]]
    delta = a - b
    # Nearby urban blocks share surface conditions. Keep them together for resampling.
    blocks, inverse = np.unique(u // 5, axis=0, return_inverse=True)
    inverse = inverse.ravel()
    sums = np.bincount(inverse, weights=delta)
    count = np.bincount(inverse)
    ci = None
    if len(blocks) >= 10:
        samples = np.random.default_rng(seed).integers(len(blocks), size=(1000, len(blocks)))
        draws = sums[samples].sum(1) / count[samples].sum(1)
        ci = np.quantile(draws, [0.025, 0.975]).tolist()
    return {
        **result,
        "matched": len(u),
        "donors": len(np.unique(index[keep])),
        "origin_groups": len(blocks),
        "median_distance_m": float(np.median(distance[keep]) * BLOCK),
        "urban_mean_c": float(a.mean()),
        "vegetated_mean_c": float(b.mean()),
        "mean_difference_c": float(delta.mean()),
        "median_difference_c": float(np.median(delta)),
        "q025_q975_by_origin_group": ci,
    }


def ensure(ds: rio.DatasetReader, scale: int, grid: Grid) -> None:
    if (
        ds.crs.to_epsg() != 32618
        or ds.transform != transform(scale)
        or ds.shape != grid.inside.shape
    ):
        raise ValueError("Different projection or lattice")


def optical(grid: Grid, silver: Path, gold: Path) -> tuple[dict, dict, dict]:
    arrays = {"land_20": grid.n}
    local = {}
    report = {}
    for yr in OPT_YEARS:
        with rio.open(silver / f"optical-{yr}.tif") as ds:
            ensure(ds, 20, grid)
            ndvi, ndbi = read(ds, ["ndvi", "ndbi"])
        with rio.open(silver / f"reference-{yr}.tif") as ds:
            ensure(ds, 20, grid)
            ref = ds.read(1)
        with rio.open(gold / f"classification-{yr}.tif") as ds:
            ensure(ds, 20, grid)
            cover = ds.read(1)
        local[yr] = classes(ndvi, ref)
        valid = np.isfinite(ndvi) & np.isfinite(ndbi) & (cover > 0)
        eligible = (grid.inside >= 0) & valid
        count = None
        for name, v in (
            ("ndvi", ndvi),
            ("ndbi", ndbi),
            ("vegetation", cover == 2),
            ("built", cover == 3),
        ):
            count, mean = aggregate(grid.inside, np.where(valid, v, np.nan), grid.size)
            arrays[f"{name}_{yr}"] = mean.astype("float32")
        if count is None:
            raise ValueError("No optical input")
        arrays[f"optical_{yr}"] = count.astype("int32")
        report[str(yr)] = {
            "land_cells": int(eligible.sum()),
            "vegetation_cells": int((eligible & (cover == 2)).sum()),
            "vegetation_fraction": float((cover[eligible] == 2).mean()),
            "annual_reference_fraction_of_supported": float(
                (ref[eligible & (ref > 0)] == 2).mean()
            ),
            "median_ndvi": float(np.median(ndvi[eligible])),
        }
    return arrays, local, report


def filtered(planes: np.ndarray, cap: int) -> np.ndarray:
    if cap not in CAPS or planes.ndim != 3 or planes.shape[0] != 3:
        raise ValueError("Unknown surface quality cutoff")
    dn, qa, water = planes
    valid = (dn != -32768) & (qa >= 0) & (qa <= 100 * cap) & (water == 0)
    return np.where(valid, dn.astype("float64") / 100, np.nan)


def thermal(grid: Grid, silver: Path, population: np.ndarray, groups: dict) -> tuple[dict, dict]:
    arrays = {"land_30": grid.n, "temperature_cutoffs": CUTS}
    report = {}
    area = grid.inside
    for yr in TEMP_YEARS:
        context = min(2023, yr)
        with rio.open(silver / f"thermal-{yr}.tif") as ds:
            ensure(ds, 30, grid)
            if ds.scales != (0.01, 0.01, 0.01) or ds.descriptions != (
                "surface_c",
                "uncertainty_k",
                "water_flag",
            ):
                raise ValueError("Unexpected temperature bands or units")
            source = ds.read()
        for cap in CAPS:
            key = f"{yr}_{cap}"
            a = filtered(source, cap)
            counts = histogram(area, a, grid.size, CUTS)
            valid, mean = aggregate(area, a, grid.size)
            if not np.array_equal(valid, counts.sum(1)):
                raise ValueError("Temperature support mismatch")
            available, high = exposure(counts, grid.n, population)
            report[key] = {
                "year": yr,
                "context": context,
                "qa_cap_k": cap,
                "cells": int(valid.sum()),
                "mean_c": float(a[(area >= 0) & np.isfinite(a)].mean()),
                "supported_population": float(available.sum()),
                "population_fraction": float(available.sum() / population.sum()),
                "missing_population": float(population.sum() - available.sum()),
                "at_least_35_c": float(high[:, CUTS == 35].sum()),
                "at_least_35_c_after_uniform_2_c": float(high[:, CUTS == 33].sum()),
                "contrast": contrast(groups[context], a),
            }
            arrays["thermal_" + key] = mean.astype("float32")
            arrays["hist_" + key] = counts
    return arrays, report


def build(home: Path, output: Path) -> dict:
    started = perf_counter()
    silver, imagery = archive(home)
    gold = home / "gold" / "satellite"
    models = verify_bundle(gold, PREDICTIONS)
    if models["archive"] != imagery["id"]:
        raise ValueError("Imagery versions do not match")
    land, source = land_layer(home)
    pop = land.population.to_numpy(float)
    area = land.area.to_numpy(float)
    with rio.Env(GDAL_CACHEMAX=32 * 1024 * 1024):
        print("Measuring optical support", flush=True)
        grid = aligned(land, 20)
        first, local, labels = optical(grid, silver, gold)
        grids = {"20": grid.support(pop, area)}
        del grid
        gc.collect()
        print("Measuring thermal support", flush=True)
        grid = aligned(land, 30)
        grids["30"] = grid.support(pop, area)
        second, results = thermal(grid, silver, pop, local)
    dest = home / "gold" / "environment"
    with staged(dest / "heat.npz") as tmp:
        np.savez_compressed(
            tmp, allow_pickle=False, **first, **second, geoid=land.geoid.to_numpy(dtype="U11")
        )
    report = {
        "census": source,
        "archive": imagery["id"],
        "cover_id": models["id"],
        "grids": grids,
        "qa": list(CAPS),
        "primary": 4,
        "years": list(TEMP_YEARS),
        "optical": labels,
        "thermal": results,
        "dates": {k: v["date"] for k, v in imagery["thermal"].items()},
        "heat_sha256": checksum(dest / "heat.npz"),
        "notice": "Surface snapshots at the satellite overpass, not air temperature. Exposure assumes uniform tract residents. Missing land has unknown temperature. Urban blocks use nearby vegetated comparisons with replacement. The 2024 scene uses 2023 land context.",
    }
    write_json(dest / "heat.json", {**report, "id": fingerprint(report)})
    write_json(output, {**report, "seconds": perf_counter() - started})
    return {k: v for k, v in results.items() if v["qa_cap_k"] == 4}
