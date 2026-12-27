"""Independent event checks on a small and deliberately sited street sensor network."""

from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
import rasterio as rio
from pyproj import Transformer
from scipy.stats import rankdata, spearmanr

from geomind.environment.observations import FILES
from geomind.environment.terrain import BANDS, WEIGHTS, export, surface, terrain
from geomind.environment.tracts import Grid, aggregate, aligned, exposure, histogram, land_layer
from geomind.geospatial.zones import NY_METRIC
from geomind.io import checksum, fingerprint, staged, verify_bundle, write_json

CUTS = np.arange(0, 101, 5)
XY = Transformer.from_crs(4326, NY_METRIC, always_xy=True)


def agreement(score: np.ndarray, count: np.ndarray) -> dict:
    if (
        score.shape != count.shape
        or not np.isfinite(score).all()
        or not np.isfinite(count).all()
        or (count < 0).any()
    ):
        raise ValueError("Inconsistent sensor measurements")
    a = int((count > 0).sum())
    b = len(score) - a
    concordance = None
    if a > 0 and b > 0:
        rank = rankdata(score, method="average")
        concordance = float((rank[count > 0].sum() - a * (a + 1) / 2) / (a * b))
    rho = None
    if len(score) > 1 and np.ptp(score) > 0 and np.ptp(count) > 0:
        rho = float(spearmanr(score, count).statistic)
    return {
        "n": len(score),
        "with_recorded_event": a,
        "events": int(count.sum()),
        "spearman": rho,
        "auc_any_record": concordance,
    }


def sample_sites(
    grid: Grid, x: np.ndarray, y: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sample containing centres. For a shoreline miss, search nearest land within 60 m."""
    j, i = (~grid.transform) @ (x, y)
    h, w = grid.labels.shape
    if not ((i >= 0) & (i < h) & (j >= 0) & (j < w)).all():
        raise ValueError("Deployment beyond grid extent")
    row, col = np.floor(i).astype(int), np.floor(j).astype(int)
    water = grid.labels < 0
    misses = water[row, col]
    if misses.any():
        # Inspect exact sub-cell distances around each shoreline miss.
        for k in np.flatnonzero(misses):
            yr = np.arange(max(0, row[k] - 3), min(h, row[k] + 4))
            xr = np.arange(max(0, col[k] - 3), min(w, col[k] + 4))
            r, c = np.meshgrid(yr, xr, indexing="ij")
            d = np.where(water[r, c], np.inf, np.hypot(r + 0.5 - i[k], c + 0.5 - j[k]))
            if np.isfinite(d).any():
                p = int(np.argmin(d))
                row[k], col[k] = r.ravel()[p], c.ravel()[p]
    delta = np.hypot(row + 0.5 - i, col + 0.5 - j) * grid.transform.a
    delta[water[row, col] | (delta > 60)] = np.nan
    return row, col, delta


def check(
    grid: Grid, planes: dict[str, np.ndarray], loc: pd.DataFrame, events: pd.DataFrame
) -> tuple[dict, list[dict]]:
    frame = loc.copy().reset_index(drop=True)
    x, y = XY.transform(frame.lon.to_list(), frame.lat.to_list())
    row, col, offset = sample_sites(grid, np.asarray(x), np.asarray(y))
    known = np.isfinite(offset)
    for key in ("terrain_index", "equal", "low", "elevation_m"):
        frame[key] = np.where(known, planes[key][row, col], np.nan)
    frame["offset_m"] = offset
    for year in (2023, 2024):
        series = events[events.flood_start_time.dt.year == year]
        by_sensor = series.groupby("sensor_id")
        frame[f"events_{year}"] = frame.sensor_id.map(by_sensor.size()).fillna(0).astype(int)
        frame[f"peak_{year}"] = frame.sensor_id.map(by_sensor.max_depth_inches.max())
    result = {}
    full = frame.full_2024.to_numpy(bool) & known
    tidal = frame.tidal.to_numpy(bool)
    for group, eligible in (("all", full), ("tidal", full & tidal), ("non_tidal", full & ~tidal)):
        result[group] = {
            key: agreement(
                frame.loc[eligible, key].to_numpy(), frame.loc[eligible, "events_2024"].to_numpy()
            )
            for key in ("terrain_index", "equal", "low")
        }
    summary = {
        "by_site_type": result,
        "unmatched_all": int((~known).sum()),
        "unmatched_cohort": int((~known & frame.full_2024).sum()),
        "full_year": int(frame.full_2024.sum()),
        "offset_p50_p95_max": np.nanpercentile(offset, [50, 95, 100]).tolist(),
        "cutoff_m": 60,
        "scope": "One record means a recorded FloodNet event starting in 2024 GMT. Missing reports or sensor downtime can resemble a zero count. The sample is targeted, not representative.",
    }
    sensors = []
    for r in frame.itertuples():

        def valid(v: float) -> float | None:
            return float(v) if np.isfinite(v) else None

        sensors.append(
            {
                "id": r.sensor_id,
                "name": r.sensor_name,
                "point": [r.lon, r.lat],
                "borough": r.borough,
                "tidal": bool(r.tidal),
                "full": bool(r.full_2024),
                "score": valid(r.terrain_index),
                "elevation": valid(r.elevation_m),
                "offset": valid(r.offset_m),
                "lowest_gap_inches": float(r.offset_in),
                "installed": r.date_installed.date().isoformat(),
                "removed": None if pd.isna(r.date_removed) else r.date_removed.date().isoformat(),
                "count": [r.events_2023, r.events_2024],
                "peak": [valid(r.peak_2023), valid(r.peak_2024)],
            }
        )
    return summary, sensors


def build(home: Path, output: Path) -> dict:
    start = perf_counter()
    root = home / "silver" / "environment"
    observed = verify_bundle(root, FILES)
    land, source = land_layer(home)
    pop = land.population.to_numpy(float)
    dest = home / "gold" / "environment"
    print("Align territory and historical USGS tiles", flush=True)
    with rio.Env(GDAL_CACHEMAX=32 * 1024 * 1024):
        grid = aligned(land)
        elevations, qa = surface(home, grid)
        planes = terrain(elevations, grid.labels >= 0)
        del elevations
        export(dest / "terrain.tif", grid, planes)
    print("Summarize tracts and compare monitors", flush=True)
    arrays = {
        key: aggregate(grid.labels, planes[key], grid.size)[1].astype("float32") for key in BANDS
    }
    counts = histogram(grid.labels, planes["terrain_index"], grid.size, CUTS)
    arrays.update(
        {"geoid": land.geoid.to_numpy(dtype="U11"), "total": grid.n, "hist": counts, "cuts": CUTS}
    )
    support, high = exposure(counts, grid.n, pop)
    locations = pd.read_parquet(root / "deployments.parquet")
    events = pd.read_parquet(root / "events.parquet")
    assessment, sensors = check(grid, planes, locations, events)
    original = planes["terrain_index"]
    del planes
    variations = {}
    change = np.zeros(grid.size)
    for boundary in (-74.001, -73.999):
        print("Testing elevation seam", boundary, flush=True)
        with rio.Env(GDAL_CACHEMAX=32 * 1024 * 1024):
            z, _ = surface(home, grid, boundary)
        other = terrain(z, grid.labels >= 0)
        del z
        alternate = other["terrain_index"]
        mean = aggregate(grid.labels, alternate, grid.size)[1]
        change = np.maximum(change, np.abs(arrays["terrain_index"] - mean))
        changed = aggregate(grid.labels, (alternate >= 75) != (original >= 75), grid.size)[1]
        variations[str(boundary)] = {
            "maximum_tract_score_difference": float(
                np.nanmax(np.abs(mean - arrays["terrain_index"]))
            ),
            "changed_sides_at_75_people": float(np.nansum(changed * pop)),
            "record_comparison": check(grid, other, locations, events)[0]["by_site_type"]["all"][
                "terrain_index"
            ],
        }
        del other, alternate
    arrays["seam_change"] = change.astype("float32")
    qa["boundary_sensitivity"] = variations
    with staged(dest / "terrain.npz") as tmp:
        np.savez_compressed(tmp, allow_pickle=False, **arrays)
    write_json(dest / "sensors.json", sensors)
    report = {
        "archive": observed["id"],
        "census": source,
        "elevation": qa,
        "weights": list(WEIGHTS),
        "grid": grid.support(pop, land.area.to_numpy()),
        "support": float(support.sum()),
        "screened_by_cutoff": dict(zip(map(str, CUTS), high.sum(0).tolist(), strict=True)),
        "comparison": assessment,
        "files": {p: checksum(dest / p) for p in ("terrain.npz", "sensors.json", "terrain.tif")},
        "notice": "Exploratory terrain ranking. The screen omits rainfall, tides, drainage capacity, street features and flow. Never use it as a probability, depth estimate, or warning.",
    }
    write_json(dest / "terrain.json", {**report, "id": fingerprint(report)})
    write_json(output, {**report, "seconds": perf_counter() - start})
    return {"grid": report["grid"], "elevation": qa, "comparison": assessment}
