"""Generate independent Census overlays, site candidates and turn-aware travel-time matrices."""

import gc
import gzip
import shutil
from collections import Counter
from pathlib import Path
from time import perf_counter
from typing import Any

import geopandas as gpd
import numpy as np
import orjson
import pandas as pd
import psutil
import shapely
from scipy.spatial import cKDTree

from geomind.config import Settings
from geomind.geospatial.population import ADDITIVE, MEDIANS
from geomind.geospatial.zones import zone_path
from geomind.ingestion.census import ATTRIBUTION, RIGHTS
from geomind.ingestion.pluto import context as land_use_context
from geomind.io import checksum, fingerprint, read_json, staged, verify_bundle, write_json
from geomind.sites.places import observations
from geomind.sites.support import (
    GRID,
    MAX_OFFSET,
    PER_BOROUGH,
    disaggregate,
    pickup_context,
    project,
    sample,
    snap,
)
from geomind.sites.travel import Travel
from geomind.sites.types import COMMERCIAL, PROFILES, RADIUS, TRANSIT
from geomind.transport.network import Network

NOTICE = "Historical screening anchors at named junctions. No parcels, commercial lease quotes, pedestrian volumes, business outcomes or zoning permissions are observed. Road-class estimates exclude access from a location to its snapped junction."


def compact(path: Path, data: object) -> None:
    with (
        staged(path) as temp,
        temp.open("wb") as base,
        gzip.GzipFile(fileobj=base, filename="", mode="wb", mtime=0, compresslevel=5) as file,
    ):
        file.write(orjson.dumps(data, option=orjson.OPT_SERIALIZE_NUMPY | orjson.OPT_SORT_KEYS))


def census_bundle(home: Path, dest: Path, land: gpd.GeoDataFrame, source: dict) -> dict:
    layer = land.copy()
    layer.geometry = layer.geometry.simplify(15, preserve_topology=True)
    layer = layer.to_crs(4326)
    fields = ["geoid", "borough", "ALAND", "density_km2", *ADDITIVE, *MEDIANS]
    fields.extend(k + "_moe" for k in (*ADDITIVE, *MEDIANS))
    properties = orjson.loads(layer[fields].to_json(orient="records", double_precision=5))
    features = []
    for props, geom in zip(properties, layer.geometry, strict=True):
        if not geom.is_valid or geom.is_empty:
            raise ValueError("Invalid simplified Census polygon")
        features.append(
            {
                "type": "Feature",
                "id": props["geoid"],
                "properties": props,
                "geometry": orjson.loads(shapely.to_geojson(geom)),
            }
        )
    compact(dest / "land.geojson.gz", {"type": "FeatureCollection", "features": features})
    zone = pd.read_parquet(home / "zones.parquet")
    write_json(
        dest / "zones.json", orjson.loads(zone.to_json(orient="records", double_precision=6))
    )
    with staged(dest / "weights.parquet") as temp:
        shutil.copyfile(home / "weights.parquet", temp)
    details = {
        k: source[k]
        for k in (
            "study",
            "mapped_tracts",
            "water_only",
            "totals",
            "borough_population",
            "zones",
            "unavailable_estimates",
        )
    }
    details.update(
        {
            "attribution": ATTRIBUTION,
            "rights": RIGHTS,
            "source_id": source["id"],
            "url": "https://www.census.gov/programs-surveys/acs/data/summary-file.html",
            "detail": "2018–2022 estimates and 90% margins. Land areas exclude 2022 mapped water. Display polygons simplified by 15 m. No resident point locations observed.",
            "files": {
                k: checksum(dest / k) for k in ("land.geojson.gz", "zones.json", "weights.parquet")
            },
        }
    )
    details["id"] = fingerprint(details)
    write_json(dest / "manifest.json", details)
    return details


def features(
    land: gpd.GeoDataFrame,
    points: np.ndarray,
    junctions: np.ndarray,
    candidates: list[dict],
    poi: list[list],
    locations: np.ndarray,
) -> list[list]:
    """Population around each site uses an area-weighted disk, independent of the road catchment."""
    index = shapely.STRtree(land.geometry.array)
    count = cKDTree(junctions).query_ball_point(points, RADIUS, return_length=True)
    nearby = cKDTree(locations).query_ball_point(points, RADIUS)
    tags = np.array([s[2] for s in poi])
    transit = cKDTree(locations[np.isin(tags, TRANSIT)]).query(points)[0]
    details = []
    for k, (x, y) in enumerate(points):
        disk = shapely.Point(x, y).buffer(RADIUS, quad_segs=48)
        idx = index.query(disk, predicate="intersects")
        area = shapely.area(shapely.intersection(land.geometry.array[idx], disk))
        fraction = area / land.projected_area_m2.to_numpy()[idx]
        residents = float(fraction @ land.population.to_numpy()[idx])
        neighbours = sorted(
            nearby[k], key=lambda j: float(np.linalg.norm(locations[j] - points[k]))
        )
        local = Counter(str(tags[j]) for j in neighbours)
        candidates[k].update(
            {
                "local_population": residents,
                "local_land_km2": float(area.sum() / 1.0e6),
                "residents": float(residents * 1.0e6 / area.sum()),
                "transit": float(transit[k]),
                "roads": int(count[k]),
                "commerce": sum(local[t] for t in COMMERCIAL),
                "tags": dict(local),
            }
        )
        details.append([poi[j] for j in neighbours])
    return details


def run(cfg: Settings, streets: Path, nyc: Path, census: Path, dest: Path) -> dict:
    begin = perf_counter()
    process = psutil.Process()
    measurements = {}

    def measure(stage: str) -> None:
        measurements[stage] = process.memory_info().rss
        print(stage, measurements[stage] // 1024**2, "MiB RSS", flush=True)

    home = cfg.home / "gold" / "census"
    meta = verify_bundle(home, ("land.parquet", "zones.parquet", "weights.parquet"))
    if checksum(zone_path(cfg.home)) != meta["zone_geometry"]:
        raise ValueError("Mismatched taxi zone input")
    land = gpd.read_parquet(home / "land.parquet")
    zones = gpd.read_parquet(zone_path(cfg.home))
    demographics = census_bundle(home, census, land, meta)
    volume, vintage = pickup_context(nyc, zones)
    units = disaggregate(land)
    measure("census")
    print(f"Prepared {len(land)} tracts and {len(units)} integration points", flush=True)
    net = Network(streets)
    measure("network")
    poi = observations(streets)
    measure("places")
    candidates, nodes, junctions = sample(net, land, units, zones, volume)
    measure("candidates")
    centres = project(np.array([row["point"] for row in candidates]))
    xy = project(np.array([row[3:5] for row in poi]))
    nearby = features(land, centres, junctions, candidates, poi, xy)
    measure("profiles")
    context, pluto = land_use_context(cfg.home, centres, RADIUS)
    for row, local in zip(candidates, context, strict=True):
        row["land_use"] = local
    measure("land_use")
    named_intersections = len(junctions)
    del land, zones, junctions
    points = units[["x", "y"]].to_numpy()
    support, gap = snap(net, points)
    locations, access = snap(net, xy)
    tags = np.array([s[2] for s in poi])
    parks = cKDTree(xy[tags == "park"]).query(points)[0]
    del poi, xy
    gc.collect()
    valid = gap <= MAX_OFFSET
    router = Travel.from_network(net)
    measure("routing")
    arrays: dict[str, Any] = {
        "population": units.population.to_numpy(),
        "tract": units.tract.to_numpy(),
        "share": units.share.to_numpy(),
        "area_km2": units.area_m2.to_numpy() / 1.0e6,
        "x": units.x.to_numpy(),
        "y": units.y.to_numpy(),
        "park_m": parks.astype("f"),
        "snap_m": gap.astype("f"),
        "near_road": valid.copy(),
    }
    print(f"Screened {len(candidates)} junctions. Calculating directional travel.", flush=True)
    started = perf_counter()
    for key, inbound in [("inbound", True), ("outbound", False)]:
        t = np.stack([router.to_population(np.array([node]), support, inbound) for node in nodes])
        # Keep the same reachable population across all candidates in both directions.
        valid &= np.isfinite(t).all(axis=0)
        arrays[key] = t
        print(f"{key}: {t.shape}, {int(valid.sum())} covered", flush=True)
    arrays["valid"] = valid
    if float(units.population[valid].sum() / units.population.sum()) < 0.95:
        raise ValueError("Limited routing support")
    peer_counts = {}
    for kind, profile in PROFILES.items():
        competitors = np.isin(tags, profile.peers)
        eligible = competitors & (access <= MAX_OFFSET)
        facilities = np.unique(locations[eligible])
        peer_counts[kind] = {
            "mapped": int(competitors.sum()),
            "within_snap": int(eligible.sum()),
            "junctions": len(facilities),
        }
        arrays["existing_" + kind] = router.to_population(facilities, support, profile.inbound)
    run_seconds = perf_counter() - started
    measure("surfaces")
    compact(dest / "nearby.json.gz", nearby)
    write_json(dest / "candidates.json", candidates)
    with staged(dest / "access.npz") as tmp:
        np.savez_compressed(tmp, allow_pickle=False, **arrays)
    source = read_json(streets / "specialties.json")
    info = {
        "network": net.meta["id"],
        "census": demographics["id"],
        "poi": source["id"],
        "mobility": vintage,
        "notice": NOTICE,
        "candidates": len(candidates),
        "per_borough": PER_BOROUGH,
        "radius_m": RADIUS,
        "pluto": pluto,
        "peer_counts": peer_counts,
        "named_intersections": named_intersections,
        "max_centre_offset_m": max(c["centre_distance_m"] for c in candidates),
        "support": {
            "all_population": float(units.population.sum()),
            "supported_population": float(units.population[valid].sum()),
            "units": len(units),
            "eligible": int(valid.sum()),
            "max_snap_m": MAX_OFFSET,
            "grid_m": GRID,
            "unconnected_people": float(units.population[~valid].sum()),
            "distance_quantiles_m": np.quantile(gap, [0.5, 0.95, 0.99]).tolist(),
        },
        "attribution": net.meta["attribution"],
        "license": net.meta["license"],
        "as_of": net.meta["as_of"],
        "acs": demographics["attribution"],
        "pickups": "NYC TLC, January–June 2024 Yellow Taxi, native zone",
        "files": {
            f: checksum(dest / f) for f in ("candidates.json", "nearby.json.gz", "access.npz")
        },
    }
    info["id"] = fingerprint(info)
    write_json(dest / "manifest.json", info)
    return {
        "archive": info["id"],
        "rss_bytes": measurements,
        "peak_rss_bytes": getattr(process.memory_info(), "peak_wset", None),
        "source_ids": {k: info[k] for k in ("network", "census", "poi", "mobility")},
        "support": info["support"],
        "peer_counts": peer_counts,
        "candidates": len(candidates),
        "queries": 2 * len(nodes) + len(PROFILES),
        "travel_seconds": run_seconds,
        "seconds": perf_counter() - begin,
    }
