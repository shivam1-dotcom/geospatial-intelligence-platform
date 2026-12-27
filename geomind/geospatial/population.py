"""Tract statistics, land masks, and explicitly areal interpolation into TLC reporting zones."""

import gzip
from collections import Counter
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import csr_matrix

from geomind.config import Settings
from geomind.geospatial.zones import NY_METRIC, polygons_only, zone_path
from geomind.ingestion.census import NYC, TABLES, TRACTS, acs, geography, header
from geomind.ingestion.registry import Source, resolve
from geomind.io import checksum, fingerprint, read_json, staged, write_json

BOROUGHS = {
    "36005": "Bronx",
    "36047": "Brooklyn",
    "36061": "Manhattan",
    "36081": "Queens",
    "36085": "Staten Island",
}
ADDITIVE = (
    "population",
    "households",
    "family_households",
    "workers",
    "transit_commuters",
    "work_at_home",
    "age_16_plus",
    "civilian_labor_force",
    "employed",
    "unemployed",
)
MEDIANS = ("median_age", "median_income", "median_gross_rent")
# The selected estimands are all non-negative. Never interpret an annotation as a negative population.
ANNOTATIONS = {-999999999, -888888888, -666666666, -555555555, -333333333, -222222222}


def read_values(path: Path, group: str) -> tuple[pd.DataFrame, dict]:
    columns = header(group)
    include = {"GEO_ID": "geoid"}
    for idx, name in TABLES[group].fields.items():
        include[group + f"_E{idx:03}"] = name
        include[group + f"_M{idx:03}"] = name + "_moe"
    indices = {name: columns.index(key) for key, name in include.items()}
    prefixes = tuple(("1400000US" + county).encode() for county in NYC)
    rows = []
    with gzip.open(path, "rb") as f:
        if f.readline().decode("utf-8-sig").strip().split("|") != columns:
            raise ValueError("ACS headers changed")
        for line in f:
            if not line.startswith(prefixes):
                continue
            cells = line.decode("ascii").rstrip("\r\n").split("|")
            row = {field: cells[i] for field, i in indices.items()}
            row["geoid"] = row["geoid"][9:]
            rows.append(row)
    df = pd.DataFrame(rows).set_index("geoid", verify_integrity=True).sort_index()
    issues = {}
    for name in df.columns:
        values = pd.to_numeric(df[name].replace("", np.nan), errors="raise").astype(float)
        bad = values.isin(ANNOTATIONS) | values.isna()
        if ((values < 0) & ~bad).any() or np.isinf(values).any():
            raise ValueError(f"Unreviewed Census code in {name}")
        if bad.any():
            issues[name] = dict(Counter(df.loc[bad, name]))
        df[name] = values.mask(bad)
    return df, issues


def check_values(frame: pd.DataFrame) -> None:
    if (
        not frame.index.is_unique
        or frame.population.isna().any()
        or (frame.population < 0).any()
        or (frame.family_households > frame.households).any()
        or ((frame.work_at_home + frame.transit_commuters) > frame.workers).any()
        or ((frame.employed + frame.unemployed) != frame.civilian_labor_force).any()
    ):
        raise ValueError("Invalid or internally inconsistent tract estimates")


def land_mask(raw: gpd.GeoDataFrame, water: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Subtract same-vintage Census water areas in projected metres, county by county."""
    if raw.crs is None or water.crs is None:
        raise ValueError("Missing TIGER CRS")
    out = raw.loc[raw.ALAND > 0].copy().to_crs(NY_METRIC)
    if not out.is_valid.all():
        out.geometry = out.geometry.map(polygons_only)
    wet = water.to_crs(NY_METRIC).geometry.make_valid()
    if len(wet):
        mask = shapely.set_precision(wet.array, 0.01)
        shapes = shapely.set_precision(out.geometry.array, 0.01)
        i, j = shapely.STRtree(mask).query(shapes, predicate="intersects")
        # Small county batches. Union local waters once per affected tract.
        for idx in np.unique(i):
            pieces = mask[j[i == idx]]
            shapes[idx] = shapely.difference(shapes[idx], shapely.union_all(pieces))
        out.geometry = shapes
    if not out.is_valid.all() or out.is_empty.any() or (out.area <= 0).any():
        raise ValueError("Missing land geometry in a positive-land tract")
    out.geometry = out.geometry.map(polygons_only)
    out["projected_area_m2"] = out.area
    out["density_km2"] = out.population * 1e6 / out.ALAND
    return out


def interpolate(
    land: gpd.GeoDataFrame, zones: gpd.GeoDataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Allocate additive estimates by land overlap, preserving unmapped and zero-population tracts."""
    if land.crs is None or land.crs.to_epsg() != NY_METRIC or zones.crs != land.crs:
        raise ValueError("Use aligned NYC projected geometries")
    if land.geoid.duplicated().any() or zones.zone_id.duplicated().any():
        raise ValueError("Duplicate geographic ID")
    a = shapely.set_precision(land.geometry.array, 0.01)
    b = shapely.set_precision(zones.geometry.array, 0.01)
    i, j = shapely.STRtree(b).query(a, predicate="intersects")
    raw = shapely.area(shapely.intersection(a[i], b[j]))
    use = raw > 0
    raw, i, j = raw[use], i[use], j[use]
    true_area = shapely.area(a)
    totals = np.bincount(i, weights=raw, minlength=len(a))
    # If boundaries overlap, attenuate all contributions per tract so the sum cannot exceed one.
    weights = raw / np.maximum(totals, true_area)[i]
    matrix = csr_matrix((weights, (j, i)), shape=(len(b), len(a)))
    square = matrix.multiply(matrix)
    if (matrix.sum(axis=0).A1 > 1 + 1.0e-8).any():
        raise ValueError("Population allocated twice")
    contributions = pd.DataFrame(
        {
            "geoid": land.geoid.to_numpy()[i],
            "zone_id": zones.zone_id.to_numpy()[j],
            "metres2": raw,
            "weight": weights,
        }
    ).sort_values(["geoid", "zone_id"])
    table = zones[["zone_id"]].reset_index(drop=True).copy()
    table["land_km2"] = np.bincount(j, weights=raw, minlength=len(zones)) / 1.0e6
    for field in ADDITIVE:
        estimate = land[field].to_numpy(dtype=float)
        moe = land[field + "_moe"].to_numpy(dtype=float)
        ok = np.isfinite(estimate)
        present = matrix @ ok.astype(float)
        missing = matrix @ (~ok).astype(float)
        support = (present > 0) & (missing == 0)
        table[field] = np.where(support, matrix @ np.nan_to_num(estimate), np.nan)
        measured = matrix @ (~np.isfinite(moe)).astype(float)
        table[field + "_moe"] = np.where(
            support & (measured == 0), np.sqrt(square @ np.nan_to_num(moe) ** 2), np.nan
        )
    table["density_km2"] = table.population / table.land_km2.where(table.land_km2 > 0)
    population = land.population.to_numpy()
    lost = population @ (1 - matrix.sum(axis=0).A1)
    stats = {
        "intersections": len(raw),
        "uncovered_population": round(float(lost), 3),
        "covered_population": round(float(table.population.sum()), 3),
        "covered_share": float(1 - lost / population.sum()) if population.sum() else None,
        "excess_overlap_m2": round(float(np.maximum(totals - true_area, 0).sum()), 3),
        "zones_without_land": table.loc[table.land_km2 == 0, "zone_id"].tolist(),
    }
    return contributions, table, stats


def persist(df: pd.DataFrame, path: Path) -> None:
    with staged(path) as tmp:
        df.to_parquet(tmp, index=False, compression="zstd")


def process(cfg: Settings) -> dict:
    root = cfg.home / "silver" / "census"
    dest = cfg.home / "gold" / "census"
    report = read_json(root / "downloads.json")

    def asset(src: Source) -> Path:
        f = resolve(cfg.home, src)
        if f.parent.name != report["files"][src.name]["sha256"]:
            raise ValueError("Inconsistent ACS input")
        return f

    raw = gpd.read_file(asset(geography()))
    raw = (
        raw.loc[raw.GEOID.str[:5].isin(NYC)]
        .copy()
        .rename(columns={"GEOID": "geoid"})
        .set_index("geoid", verify_integrity=True)
        .sort_index()
    )
    if len(raw) != TRACTS or not raw.is_valid.all():
        raise ValueError("Missing or invalid original geography")
    raw["borough"] = raw.index.str[:5].map(BOROUGHS)
    errors = {}
    for group in TABLES:
        asset(acs(group, True))
        tab, issues = read_values(asset(acs(group)), group)
        if not tab.index.equals(raw.index):
            raise ValueError(f"Unmatched tracts in {group}")
        errors.update(issues)
        raw = raw.join(tab, validate="one_to_one")
    check_values(raw)
    if raw.population.loc[raw.ALAND == 0].sum() != 0:
        raise ValueError("Population in water-only tracts cannot be allocated")
    tracts = raw.reset_index()
    persist(tracts, root / "tracts.parquet")
    parts = []
    for code in NYC:
        source = tracts.loc[tracts.geoid.str.startswith(code)]
        water = gpd.read_file(asset(geography(code)))
        parts.append(land_mask(source, water))
    land = pd.concat(parts, ignore_index=True)
    persist(land, dest / "land.parquet")
    path = zone_path(cfg.home)
    z = gpd.read_parquet(path).to_crs(NY_METRIC)
    overlay, table, audit = interpolate(land, z)
    persist(overlay, dest / "weights.parquet")
    persist(table, dest / "zones.parquet")
    ratio = land.projected_area_m2 / land.ALAND
    meta = {
        "study": "NYC tracts, ACS 2018–2022 and 2022 TIGER/Line",
        "source": report["id"],
        "zone_geometry": checksum(path),
        "tracts": len(raw),
        "mapped_tracts": len(land),
        "reported_land_m2": int(raw.ALAND.sum()),
        "water_only": raw.index[raw.ALAND == 0].tolist(),
        "projected_land_m2": float(land.area.sum()),
        "area_ratios_p01_50_99": np.quantile(ratio, [0.01, 0.5, 0.99]).tolist(),
        "annotations": errors,
        "totals": {k: int(raw[k].sum()) for k in ADDITIVE},
        "borough_population": raw.groupby("borough").population.sum().astype(int).to_dict(),
        "unavailable_estimates": {k: int(raw[k].isna().sum()) for k in (*ADDITIVE, *MEDIANS)},
        "zones": audit,
        "crs": NY_METRIC,
        "raw_tract_sha256": checksum(root / "tracts.parquet"),
        "files": {
            k: checksum(dest / k) for k in ("land.parquet", "zones.parquet", "weights.parquet")
        },
    }
    meta["id"] = fingerprint(meta)
    write_json(dest / "manifest.json", meta)
    return meta
