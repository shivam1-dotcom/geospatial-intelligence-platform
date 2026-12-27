"""Build a bounded, version-linked release without duplicating map geometry."""

import gzip
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from geomind.environment.observations import DATES
from geomind.environment.observations import FILES as OBS
from geomind.environment.release import (
    CENSUS,
    FILES,
    PARKS,
    check_order,
    load_arrays,
    verify_panels,
    verify_release,
)
from geomind.io import checksum, fingerprint, read_json, staged, verify_bundle, write_json

GOLD = ("land.parquet", "weights.parquet", "zones.parquet")


def signed(path: Path) -> dict:
    d = read_json(path)
    if d.get("id") != fingerprint({k: v for k, v in d.items() if k != "id"}):
        raise ValueError("Source manifest changed")
    return d


def align(land: gpd.GeoDataFrame, census: Path, parks: Path, root: Path) -> dict:
    with gzip.open(census / "land.geojson.gz", "rt", encoding="utf8") as f:
        features = json.load(f)["features"]
    order = land.geoid.to_numpy(dtype="U11")
    heat = load_arrays(root / "heat.npz")
    terrain = load_arrays(root / "terrain.npz")
    park = load_arrays(parks / "proximity.npz")
    check_order(
        order,
        heat["geoid"],
        terrain["geoid"],
        park["geoid"],
        np.array([f["properties"]["geoid"] for f in features]),
    )
    if not np.array_equal(heat["land_30"], terrain["total"]) or land.crs.to_epsg() != 32618:
        raise ValueError("Inconsistent fine grid")
    pop = land.population.to_numpy(float)
    if not np.array_equal(pop, [f["properties"]["population"] for f in features]):
        raise ValueError("Population mismatch")
    pts = land.geometry.representative_point()
    return {
        "geoid": order,
        "population": pop,
        "borough": land.borough.to_numpy(dtype="U18"),
        "km": np.column_stack([pts.x, pts.y]) / 1000.0,
    }


def quality(silver: Path, root: Path, daily: dict) -> dict:
    def array(table: pd.DataFrame, ids: list[str], name: str) -> np.ndarray:
        rows = table.pivot(index="date", columns="station", values=name).reindex(
            index=DATES, columns=ids
        )
        return rows.to_numpy(dtype=float)

    stored = load_arrays(root / "daily.npz")
    result = {}
    for target, filename, field in (
        ("pm25", "pm25", "hours"),
        ("precip_mm", "precipitation", "trace"),
    ):
        table = pd.read_parquet(silver / f"{filename}.parquet")
        ids = [s["id"] for s in daily["stations"][target]]

        values = array(table, ids, target)
        if not np.array_equal(values, stored[f"{target}_observed"], equal_nan=True):
            raise ValueError("Observation panel changed")
        result[field] = array(table, ids, field).astype("float32")
    return result


def episodes(silver: Path, source: Path) -> bytes:
    sensors = read_json(source)
    by_id: dict[str, list[dict]] = {s["id"]: [] for s in sensors}
    table = pd.read_parquet(silver / "events.parquet").sort_values("flood_start_time")
    for e in table.itertuples():
        by_id[e.sensor_id].append(
            {
                "start": e.flood_start_time.isoformat(),
                "end": e.flood_end_time.isoformat(),
                "peak_inches": e.max_depth_inches,
                "minutes": e.duration_mins,
                "above_four_minutes": e.duration_above_4_inches_mins,
            }
        )
    for s in sensors:
        years = [int(e["start"][:4]) for e in by_id[s["id"]]]
        if s["count"] != [years.count(2023), years.count(2024)]:
            raise ValueError("Inconsistent sensor episode count")
    return gzip.compress(json.dumps(by_id, sort_keys=True, allow_nan=False).encode(), mtime=0)


def publish(
    home: Path, target: Path, census: Path, parks: Path, model: Path, comparison: Path
) -> dict:
    root = home / "gold" / "environment"
    silver = home / "silver" / "environment"
    obs = verify_bundle(silver, OBS)
    geo = home / "gold" / "census"
    land = verify_bundle(geo, GOLD)
    tracts = verify_bundle(census, CENSUS)
    park = verify_bundle(parks, PARKS)
    config = signed(model)
    score = read_json(comparison)
    heat, terrain, daily, outlook, reg = (
        signed(root / f"{name}.json")
        for name in ("heat", "terrain", "daily", "outlook", "spatial-error")
    )
    if (
        heat["census"] != land["id"]
        or terrain["census"] != land["id"]
        or park["census"] != land["id"]
        or tracts["source_id"] != land["id"]
        or reg["heat"] != heat["id"]
        or reg["terrain"] != terrain["id"]
    ):
        raise ValueError("Environmental study vintages differ")
    if (
        any(d["archive"] != obs["id"] for d in (daily, terrain, config, score))
        or config["station_order"] != daily["stations"]["pm25"]
        or config["selected"] != score["selected"]
        or score["model_sha256"] != checksum(model)
    ):
        raise ValueError("Station archives or interpolation estimates differ")
    expected = {
        "heat.npz": heat["heat_sha256"],
        "residual.npy": reg["residual_sha256"],
        "daily.npz": daily["daily_sha256"],
        "outlook.npz": outlook["outlook_sha256"],
        "terrain.npz": terrain["files"]["terrain.npz"],
        "sensors.json": terrain["files"]["sensors.json"],
    }
    if any(checksum(root / name) != digest for name, digest in expected.items()):
        raise ValueError("Environmental archive changed")
    units = align(gpd.read_parquet(geo / "land.parquet"), census, parks, root)
    flags = quality(silver, root, daily)
    records = episodes(silver, root / "sensors.json")
    for name in expected:
        with staged(target / name) as temp:
            temp.write_bytes((root / name).read_bytes())
    with staged(target / "events.json.gz") as tmp:
        tmp.write_bytes(records)
    for name, arrays in (("tracts", units), ("quality", flags)):
        with staged(target / f"{name}.npz") as tmp:
            np.savez_compressed(tmp, allow_pickle=False, **arrays)
    manifest = {
        "schema": 1,
        "census": tracts["id"],
        "parks": park["id"],
        "tracts": len(units["geoid"]),
        "daily": daily,
        "outlook": outlook,
        "heat": heat,
        "terrain": terrain,
        "regression": reg,
        "spatial": {
            **config,
            "diagnostic": score["diagnostic"],
            "test": score["test"],
            "inside": score["test_inside"],
            "notice": score["notice"],
        },
        "first": DATES[0].date().isoformat(),
        "last": DATES[-1].date().isoformat(),
        "credits": {
            "population": tracts["attribution"],
            "terrain": "USGS 3DEP. Modified elevation data.",
            "water": "FloodNet (New York University and The City University of New York), NYC DEP via NYC Open Data",
            "heat": "USGS Landsat, modified Copernicus Sentinel data 2018 and 2023, Impact Observatory annual land cover via Esri (CC BY 4.0)",
            "pm25": "US EPA Air Quality System Data Mart",
            "precip_mm": "NOAA NCEI GHCN-Daily (CC0), Open-Meteo, ECMWF and NOAA forecasts (CC BY 4.0), aggregated and calibrated",
        },
        "files": {n: checksum(target / n) for n in FILES},
    }
    verify_panels(
        manifest, load_arrays(target / "daily.npz"), load_arrays(target / "outlook.npz"), flags
    )
    write_json(target / "manifest.json", {**manifest, "id": fingerprint(manifest)})
    return verify_release(target, census, parks)[0]
