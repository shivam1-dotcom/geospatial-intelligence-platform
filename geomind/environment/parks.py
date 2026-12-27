"""Reconstruct mapped park footprints and measure land coverage of straight-line buffers."""

import gzip
from collections import Counter
from pathlib import Path
from time import perf_counter

import geopandas as gpd
import numpy as np
import orjson
import shapely
from shapely.geometry import LineString, Polygon, mapping
from shapely.ops import polygonize_full

from geomind.geospatial.zones import NY_METRIC, polygons_only
from geomind.ingestion.osm import BOUNDS, SHA256, SOURCE, TIMESTAMP
from geomind.ingestion.registry import resolve
from geomind.io import checksum, fingerprint, staged, verify_bundle, write_json

BANDS = (0, 300, 500, 800, 1000, 1500)
FILES = ("parks.geojson.gz", "proximity.npz")
ALLOWED = (None, "yes", "permissive")


def rings(lines: list[list[tuple[float, float]]]) -> shapely.Geometry:
    if not lines:
        raise ValueError("No ring segments")
    faces, dangles, cuts, broken = polygonize_full([LineString(x) for x in lines])
    if any(not x.is_empty for x in (dangles, cuts, broken)) or faces.is_empty:
        raise ValueError("Open or inconsistent park ring")
    return polygons_only(shapely.union_all(shapely.get_parts(faces)))


def assemble(
    parts: list[tuple[int, str]], ways: dict[int, list[int]], nodes: dict[int, tuple[float, float]]
) -> shapely.Geometry:
    groups: dict[str, list] = {"outer": [], "inner": []}
    for ref, role in parts:
        if role not in groups:
            raise ValueError("Unknown park role")
        groups[role].append([nodes[n] for n in ways[ref]])
    shell = rings(groups["outer"])
    if groups["inner"]:
        holes = rings(groups["inner"])
        if not shell.covers(holes):
            raise ValueError("Park hole lies outside exterior")
        shell = polygons_only(shell.difference(holes))
    return shell


def extract(source: Path) -> tuple[gpd.GeoDataFrame, dict]:
    import osmium as osm

    counts: Counter[str] = Counter()
    relations = {}
    members: set[int] = set()
    selected = osm.filter.TagFilter(("leisure", "park"))
    for r in osm.FileProcessor(str(source), osm.osm.RELATION).with_filter(selected):
        if (
            not isinstance(r, osm.osm.Relation)
            or r.tags.get("type") != "multipolygon"
            or r.tags.get("access") not in ALLOWED
        ):
            continue
        if any(m.type == "r" and m.role in ("inner", "outer", "") for m in r.members):
            counts["nested_skipped"] += 1
            continue
        parts = [
            (int(m.ref), m.role or "outer")
            for m in r.members
            if m.type == "w" and m.role in ("outer", "inner", "")
        ]
        relations[int(r.id)] = ((r.tags.get("name") or "")[:150], parts)
        members.update(ref for ref, _ in parts)
    paths = {}
    individual = {}
    refs = set()
    # Two narrow, native filters avoid materializing all state ways in Python.
    for query in (osm.filter.TagFilter(("leisure", "park")), osm.filter.IdFilter(list(members))):
        for w in osm.FileProcessor(str(source), osm.osm.WAY).with_filter(query):
            if not isinstance(w, osm.osm.Way):
                continue
            key = int(w.id)
            if key not in members:
                if (
                    w.tags.get("access") not in ALLOWED
                    or not w.is_closed()
                    or w.tags.get("area") == "no"
                ):
                    counts["ineligible_way"] += 1
                    continue
                individual[key] = (w.tags.get("name") or "")[:150]
            path = [int(n.ref) for n in w.nodes]
            if len(path) >= 2:
                paths[key] = path
                refs.update(path)
    counts["needed_nodes"] = len(refs)
    west, south, east, north = BOUNDS
    nodes: dict[int, tuple[float, float]] = {}
    for n in osm.FileProcessor(str(source), osm.osm.NODE).with_filter(
        osm.filter.IdFilter(list(refs))
    ):
        if isinstance(n, osm.osm.Node) and n.location.valid():
            x, y = n.location.lon, n.location.lat
            if west - 0.12 <= x <= east + 0.12 and south - 0.12 <= y <= north + 0.12:
                nodes[int(n.id)] = (x, y)
    counts["area_nodes"] = len(nodes)
    viewport = shapely.box(west - 0.02, south - 0.02, east + 0.02, north + 0.02)
    records = []

    def add(name: str, kind: str, identity: int, g: shapely.Geometry) -> None:
        if viewport.intersects(g):
            records.append(
                {"name": name, "kind": kind, "id": identity, "geometry": polygons_only(g)}
            )
            counts["mapped_" + kind] += 1

    for code, label in individual.items():
        ids = paths.get(code, [])
        if not any(i in nodes for i in ids):
            continue
        if len(ids) < 4 or any(i not in nodes for i in ids):
            counts["incomplete_way"] += 1
            continue
        try:
            add(label, "way", code, Polygon([nodes[i] for i in ids]))
        except ValueError:
            counts["invalid_way"] += 1
    for code, (label, parts) in relations.items():
        if not any(i in nodes for ref, _ in parts for i in paths.get(ref, [])):
            continue
        try:
            add(label, "relation", code, assemble(parts, paths, nodes))
        except (KeyError, ValueError):
            counts["incomplete_relation"] += 1
    if not records:
        raise ValueError("No park geometry in the study area")
    frame = gpd.GeoDataFrame(records, geometry="geometry", crs=4326).to_crs(NY_METRIC)
    frame = frame.sort_values(["kind", "id"]).reset_index(drop=True)
    return frame, dict(counts)


def shares(tracts: np.ndarray, parks: np.ndarray, radius: int) -> np.ndarray:
    if radius < 0 or not len(parks) or np.any(shapely.area(tracts) <= 0):
        raise ValueError("Need positive area tracts, parks and non-negative distances")
    # A common union makes the numerator insensitive to overlapping park records.
    parts = parks if not radius else shapely.buffer(parks, radius, quad_segs=16)
    merged = shapely.union_all(parts, grid_size=0.05)
    strict = shapely.set_precision(merged, 0.05)
    shapely.prepare(strict)
    result = shapely.covers(strict, tracts).astype(float)
    boundaries = (result == 0) & shapely.intersects(strict, tracts)
    partial = tracts[boundaries]
    if len(partial):
        components = shapely.get_parts(strict)
        tree = shapely.STRtree(components)
        # Clip contiguous city-scale buffers into local windows for fast intersections.
        for offset in range(0, len(partial), 64):
            selected = partial[offset : offset + 64]
            extent = shapely.box(*shapely.total_bounds(selected))
            pieces = components[tree.query(extent)]
            in_view = shapely.clip_by_rect(pieces, *extent.buffer(1).bounds)
            local = shapely.union_all(shapely.make_valid(in_view))
            pieces_hit = shapely.intersection(selected, local, grid_size=0.01)
            result[np.flatnonzero(boundaries)[offset : offset + len(selected)]] = shapely.area(
                pieces_hit
            ) / shapely.area(selected)
    if not np.isfinite(result).all() or result.max() > 1.001:
        raise ValueError("Area ratio inconsistent with land geometry")
    return result.clip(0, 1)


def study(land: gpd.GeoDataFrame, parks: gpd.GeoDataFrame, access: Path) -> tuple[dict, dict]:
    if land.crs.to_epsg() != NY_METRIC or parks.crs != land.crs:
        raise ValueError("Use matched planar park coordinates")
    p = parks.geometry.to_numpy()
    t = land.geometry.to_numpy()
    population = land.population.to_numpy(float)
    results = {}
    earlier = np.zeros(len(land))
    with np.load(access, allow_pickle=False) as handle:
        unit = handle["population"]
        region = handle["tract"]
        old = handle["park_m"]
        xy = shapely.points(handle["x"], handle["y"])
    if not np.allclose(np.bincount(region, weights=unit, minlength=len(t)), population):
        raise ValueError("Integration points and tracts disagree")
    tree = shapely.STRtree(p)
    indices, dists = tree.query_nearest(xy, return_distance=True, all_matches=False)
    d = np.full(len(unit), np.inf)
    d[indices[0]] = dists
    if not np.isfinite(d).all():
        raise ValueError("No distance for a land sample")
    arrays = {"geoid": land.geoid.to_numpy(dtype="U11")}
    for threshold in BANDS:
        print("Overlay", threshold, flush=True)
        current = shares(t, p, threshold)
        if np.any(earlier - current > 0.002):
            raise ValueError("Park proximity must be nested by radius")
        earlier = np.maximum(earlier, current)
        arrays[f"within_{threshold}"] = earlier.astype("float32")
        results[str(threshold)] = {
            "area_km2": float(earlier @ land.area.to_numpy() / 1e6),
            "area_weighted_people": float(earlier @ population),
            "fraction": float(earlier @ population / population.sum()),
            "integration_people": float(unit[d <= threshold].sum()),
            "anchor_people": float(unit[old <= threshold].sum()),
        }
    return results, arrays


def outside_park(within: np.ndarray, interior: np.ndarray) -> np.ndarray:
    """Redistribute within each tract over non-park land only, retaining unsupported tracts."""
    if (
        within.shape != interior.shape
        or not np.isfinite([within, interior]).all()
        or np.any(interior < 0)
        or np.any(within > 1)
        or np.any(interior > within)
    ):
        raise ValueError("Invalid nested fractions")
    return np.divide(
        within - interior,
        1 - interior,
        out=np.full(within.shape, np.nan),
        where=interior < 1 - 1e-6,
    )


def run(home: Path, street: Path) -> dict:
    start = perf_counter()
    path = resolve(home, SOURCE)
    if path.parent.name != SHA256:
        raise ValueError("Different OpenStreetMap vintage")
    root = home / "gold" / "census"
    census = verify_bundle(root, ("land.parquet", "weights.parquet", "zones.parquet"))
    sites = verify_bundle(street / "sites", ("candidates.json", "nearby.json.gz", "access.npz"))
    land = gpd.read_parquet(root / "land.parquet")
    print("Reading historical park ways and relations", flush=True)
    parks, counts = extract(path)
    print(counts, flush=True)
    results, arrays = study(land, parks, street / "sites" / "access.npz")
    pop = land.population.to_numpy(float)
    for band in BANDS[1:]:
        reach = outside_park(
            arrays[f"within_{band}"].astype(float), arrays["within_0"].astype(float)
        )
        arrays[f"outside_{band}"] = reach.astype("float32")
        valid = np.isfinite(reach)
        results[str(band)].update(
            {
                "outside_people": float(reach[valid] @ pop[valid]),
                "outside_support": float(pop[valid].sum()),
                "outside_fraction": float(reach[valid] @ pop[valid] / pop[valid].sum()),
            }
        )
    dest = street / "parks"
    simplified = parks.copy()
    simplified.geometry = parks.geometry.simplify(4)
    geometries = simplified.to_crs(4326)
    features = [
        {
            "type": "Feature",
            "geometry": mapping(row.geometry),
            "properties": {"name": row.name, "source": row.kind, "id": row.id},
        }
        for row in geometries.itertuples()
    ]
    with staged(dest / FILES[0]) as tmp:
        tmp.write_bytes(
            gzip.compress(
                orjson.dumps({"type": "FeatureCollection", "features": features}), mtime=0
            )
        )
    with staged(dest / FILES[1]) as tmp:
        np.savez_compressed(tmp, allow_pickle=False, **arrays)
    meta = {
        "source": SHA256,
        "as_of": TIMESTAMP,
        "attribution": SOURCE.attribution,
        "license": SOURCE.license,
        "census": census["id"],
        "sites": sites["id"],
        "support": counts,
        "bands": BANDS,
        "results": results,
        "tracts": len(land),
        "people": int(land.population.sum()),
        "notice": "Uniform population over tract land. Straight-line proximity to park area ignores barriers, entrances, opening hours, and actual permission to enter.",
        "files": {name: checksum(dest / name) for name in FILES},
    }
    write_json(dest / "manifest.json", {**meta, "id": fingerprint(meta)})
    return {**verify_bundle(dest, FILES), "seconds": perf_counter() - start}
