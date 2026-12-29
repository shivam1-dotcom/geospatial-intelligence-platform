"""Matched vegetation and development diagnostics at native cell resolution.

Build once using the raster extra. The small release table needs no GDAL server.
"""

from pathlib import Path

import numpy as np

from geomind.io import checksum, fingerprint, read_json, verify_bundle, write_json

CLASSES = ("water", "vegetation", "built")
KM2 = 20 * 20 / 1e6


def transitions(ids: np.ndarray, before: np.ndarray, after: np.ndarray, n: int) -> np.ndarray:
    zones = ids.astype(np.int64)
    if not (
        zones.shape == before.shape == after.shape
        and np.all((0 <= zones) & (zones < n))
        and np.isin(before, [1, 2, 3]).all()
        and np.isin(after, [1, 2, 3]).all()
    ):
        raise ValueError("Transition cells must have matching support and class codes")
    pos = 9 * zones + 3 * (before - 1) + (after - 1)
    return np.bincount(pos.ravel(), minlength=n * 9).reshape(n, 3, 3)


def aggregate(rows: list[dict]) -> dict:
    if not rows or len({r["zone_id"] for r in rows}) != len(rows):
        raise ValueError("Use distinct geographical units")
    grid = sum(r["grid_cells"] for r in rows)
    valid = sum(r["common_cells"] for r in rows)
    ndvi = sum(r["ndvi_cells"] for r in rows)
    out: dict = {
        "grid_cells": grid,
        "common_cells": valid,
        "ndvi_cells": ndvi,
        "common_km2": round(KM2 * valid, 4),
        "grid_km2": round(KM2 * grid, 4),
        "zone_km2": sum(r["area_km2"] or 0 for r in rows)
        if all(r["zone_id"] for r in rows)
        else None,
        "classes": list(CLASSES),
    }
    for key in ("model", "reference"):
        mat = np.sum([r[key] for r in rows], axis=0, dtype=np.int64)
        if mat.shape != (3, 3) or mat.sum() != valid or (mat < 0).any() or not 0 <= valid <= grid:
            raise ValueError("Invalid class support")
        start, end = mat.sum(1), mat.sum(0)
        out[key] = {
            "transition_cells": mat.tolist(),
            "before_km2": (start * KM2).round(4).tolist(),
            "after_km2": (end * KM2).round(4).tolist(),
            "net_km2": ((end - start) * KM2).round(4).tolist(),
        }
    if not 0 <= ndvi <= grid:
        raise ValueError("Invalid NDVI support")
    out["ndvi"] = [sum(r["ndvi"][i] for r in rows) / ndvi if ndvi else None for i in range(2)]
    return out


def archive(path: Path, atlas: dict, dataset: str, geometry_hash: str) -> dict:
    meta = verify_bundle(path, ("areas.json",))
    if (meta["study"], meta["atlas"], meta["dataset"], meta["geometry"]) != (
        atlas["study"],
        atlas["id"],
        dataset,
        geometry_hash,
    ):
        raise ValueError("Area summaries differ from active atlas or geography")
    rows = read_json(path / "areas.json")
    total = aggregate(rows)
    for key, reference in (
        ("model", "predicted_on_reference"),
        ("reference", "reference_on_common"),
    ):
        if total[key]["transition_cells"] != atlas["region"][reference]["transition_cells"]:
            raise ValueError("The sum of area transitions differs from the image study")
    return {"meta": meta, "rows": rows, "total": total}


def _sources(home: Path) -> tuple[Path, Path, dict]:
    from geomind.satellite.split import archive as silver_archive
    from geomind.satellite.study import PREDICTIONS

    silver, inputs = silver_archive(home)
    gold = home / "gold" / "satellite"
    model = verify_bundle(gold, PREDICTIONS)
    if model["archive"] != inputs["id"]:
        raise ValueError("Rebuild the image release on the active prediction grid")
    return silver, gold, model


def build(home: Path, mobility: Path, atlas: Path, dest: Path) -> dict:
    return _aggregate_grids(*_sources(home), mobility, atlas, dest)


def native_files() -> tuple[str, ...]:
    from geomind.satellite.grid import OPT_YEARS

    return tuple(
        f"{layer}-{year}.tif"
        for year in OPT_YEARS
        for layer in ("classification", "reference", "optical")
    )


def export_native(home: Path, dest: Path) -> None:
    """Project only the six native bands used for the area audit, without resampling."""
    import shutil

    import rasterio as rio

    from geomind.satellite.grid import OPT_YEARS, grid, read

    silver, gold, model = _sources(home)
    dest.mkdir(parents=True, exist_ok=True)
    for year in OPT_YEARS:
        for root, layer in ((gold, "classification"), (silver, "reference")):
            name = f"{layer}-{year}.tif"
            shutil.copyfile(root / name, dest / name)
        name = f"optical-{year}.tif"
        with rio.open(silver / name) as ds:
            index = ds.descriptions.index("ndvi")
            with grid(dest / name, ["ndvi"], scale=ds.scales[index]) as dst:
                dst.write(ds.read(index + 1), 1)
            with rio.open(dest / name) as out:
                if (
                    ds.transform != out.transform
                    or ds.crs != out.crs
                    or not np.array_equal(read(ds, ["ndvi"]), read(out, ["ndvi"]), equal_nan=True)
                ):
                    raise ValueError("Native NDVI cells changed during projection")
    payload = {"model": model, "files": {name: checksum(dest / name) for name in native_files()}}
    write_json(dest / "manifest.json", {**payload, "id": fingerprint(payload)})


def build_native(root: Path, mobility: Path, atlas: Path, dest: Path) -> dict:
    """Repeat the same native-grid audit from a verified minimal band export."""
    model = verify_bundle(root, native_files())["model"]
    if model["id"] != fingerprint({k: v for k, v in model.items() if k != "id"}):
        raise ValueError("Changed satellite study manifest")
    return _aggregate_grids(root, root, model, mobility, atlas, dest)


def _aggregate_grids(
    silver: Path, gold: Path, model: dict, mobility: Path, atlas: Path, dest: Path
) -> dict:
    import geopandas as gpd
    import rasterio as rio
    from rasterio.features import rasterize

    from geomind.satellite.atlas import Atlas
    from geomind.satellite.catalog import EPSG
    from geomind.satellite.grid import OPT_YEARS, H, read, transform

    maps = Atlas(atlas).meta
    if maps["study"] != model["id"]:
        raise ValueError("Rebuild the image release on the active prediction grid")
    path = mobility / "analysis.parquet"
    snapshot = read_json(mobility / "snapshot.json")
    geometry = checksum(path)
    if geometry != snapshot["files"]["analysis.parquet"]:
        raise ValueError("Unverified analytical geometry")
    zones = gpd.read_parquet(path).to_crs(epsg=EPSG).sort_values("zone_id")
    if zones.zone_id.to_list() != list(range(1, 264)) or not zones.is_valid.all():
        raise ValueError("Full NYC taxi zone boundaries are required")
    n = len(zones) + 1

    def band(path: Path, key: str | None = None) -> np.ndarray:
        with rio.open(path) as ds:
            if ds.crs.to_epsg() != EPSG or ds.transform != transform() or ds.shape != (H, H):
                raise ValueError("Grids must coincide exactly")
            return ds.read(1) if key is None else read(ds, [key])[0]

    with rio.Env(GDAL_CACHEMAX=32 * 1024 * 1024):
        # Last polygon wins if repaired shapes share a cell centre. Zero is outside the zone set.
        order = zones.iloc[::-1]
        grid = rasterize(
            zip(order.geometry, order.zone_id, strict=True),
            out_shape=(H, H),
            transform=transform(),
            all_touched=False,
            dtype="uint16",
            fill=0,
        )
        before, after = [band(gold / f"classification-{y}.tif") for y in OPT_YEARS]
        ref1, ref2 = [band(silver / f"reference-{y}.tif") for y in OPT_YEARS]
        use = (before > 0) & (after > 0) & (ref1 > 0) & (ref2 > 0)
        pred = transitions(grid[use], before[use], after[use], n)
        ref = transitions(grid[use], ref1[use], ref2[use], n)
        ndvi = [band(silver / f"optical-{y}.tif", "ndvi") for y in OPT_YEARS]
    linked = np.isfinite(ndvi[0]) & np.isfinite(ndvi[1])
    ndvi_n = np.bincount(grid[linked], minlength=n)
    sums = [np.bincount(grid[linked], weights=x[linked], minlength=n) for x in ndvi]
    counts = np.bincount(grid.ravel(), minlength=n)
    areas = [None, *list((zones.geometry.area / 1e6).round(6))]
    rows = [
        dict(
            zone_id=i,
            area_km2=areas[i],
            grid_cells=int(counts[i]),
            common_cells=int(pred[i].sum()),
            model=pred[i].tolist(),
            reference=ref[i].tolist(),
            ndvi_cells=int(ndvi_n[i]),
            ndvi=[float(s[i]) for s in sums],
        )
        for i in range(n)
    ]
    summary = aggregate(rows)
    for field, target in (
        ("model", "predicted_on_reference"),
        ("reference", "reference_on_common"),
    ):
        if summary[field]["transition_cells"] != model["region"][target]["transition_cells"]:
            raise ValueError("Zone partition lost native raster cells")
    write_json(dest / "areas.json", rows)
    meta = {
        "study": model["id"],
        "atlas": maps["id"],
        "dataset": snapshot["dataset"],
        "geometry": geometry,
        "epsg": EPSG,
        "cell_area_km2": KM2,
        "cells": int(counts.sum()),
        "zone_count": len(zones),
        "rule": "Cell centre, smallest zone ID on ties. Zone 0 retains regional cells outside the study zones.",
        "classes": list(CLASSES),
        "ndvi_cells": int(ndvi_n.sum()),
        "attribution": maps["attribution"][:2],
        "files": {"areas.json": checksum(dest / "areas.json")},
    }
    meta["id"] = fingerprint(meta)
    write_json(dest / "manifest.json", meta)
    result = archive(dest, maps, snapshot["dataset"], geometry)
    return {
        "id": meta["id"],
        "region": result["total"],
        "mapped": aggregate(rows[1:]),
        "zones_with_support": sum(r["common_cells"] > 0 for r in rows[1:]),
    }
