"""Bounded OSM extraction, separating road topology, facilities and building summaries."""

import gc
import gzip
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path
from typing import Any

import h3
import orjson

from geomind.config import Settings
from geomind.ingestion.osm import BOUNDS, SHA256, SOURCE, TIMESTAMP
from geomind.ingestion.registry import resolve
from geomind.io import checksum, read_json, staged, write_json

SPEED_KMH = {
    "motorway": 72,
    "trunk": 55,
    "primary": 32,
    "secondary": 28,
    "tertiary": 25,
    "unclassified": 20,
    "residential": 18,
    "living_street": 10,
    "road": 18,
    "service": 12,
}
BLOCKED = {
    "private",
    "no",
    "emergency",
    "military",
    "delivery",
    "forestry",
    "agricultural",
    "customers",
    "destination",
    "permit",
}
POINTS = {
    "restaurant": "food",
    "fast_food": "food",
    "cafe": "food",
    "food_court": "food",
    "school": "school",
    "college": "school",
    "university": "school",
    "hospital": "hospital",
    "clinic": "health",
    "pharmacy": "pharmacy",
    "charging_station": "charging",
    "parking": "parking",
    "fuel": "fuel",
    "library": "library",
    "fire_station": "fire",
    "post_office": "post",
    "police": "police",
    "bus_station": "bus",
    "ferry_terminal": "ferry",
}
VERSION = 1


def inside(lon: float, lat: float) -> bool:
    return BOUNDS[0] <= lon <= BOUNDS[2] and BOUNDS[1] <= lat <= BOUNDS[3]


def allowed(tags: Any) -> bool:
    for key in ("motorcar", "motor_vehicle", "vehicle", "access"):
        if value := tags.get(key):
            return value not in BLOCKED
    return True


def speed(text: str | None, default: float) -> float:
    if not text:
        return default
    match = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*(mph|km/h|kph)?\s*", text.lower())
    if not match:
        return default
    value = float(match[1]) * (1.609344 if match[2] == "mph" else 1.0)
    return min(default, 0.85 * value) if value >= 2 else default


def road(tags: Any) -> tuple[str, int, float] | None:
    kind = tags.get("highway", "")
    base = kind.removesuffix("_link")
    if base not in SPEED_KMH or not allowed(tags) or tags.get("area") == "yes":
        return None
    if base == "service" and tags.get("service") in {
        "driveway",
        "parking_aisle",
        "drive-through",
        "emergency_access",
    }:
        return None
    if tags.get("junction") == "roundabout" or base == "motorway":
        direction = 1
    else:
        direction = 0
    one = tags.get("oneway")
    if one in ("yes", "true", "1"):
        direction = 1
    elif one in ("-1", "reverse"):
        direction = -1
    elif one in ("no", "false", "0"):
        direction = 0
    elif one in ("reversible", "alternating"):
        return None
    assumed = float(SPEED_KMH[base])
    if kind != base:
        assumed = min(assumed, 30.0)
    return kind, direction, round(speed(tags.get("maxspeed"), assumed), 3)


def category(tags: Any) -> str | None:
    if tags.get("access") in ("private", "no"):
        return None
    if cat := POINTS.get(tags.get("amenity", "")):
        return cat
    if tags.get("railway") in ("station", "halt", "subway_entrance"):
        return "rail"
    if tags.get("highway") == "bus_stop":
        return "bus"
    if tags.get("public_transport") in ("platform", "station", "stop_position"):
        return "transit"
    if tags.get("leisure") == "park":
        return "park"
    if tags.get("shop") in ("supermarket", "convenience", "greengrocer"):
        return "grocery"
    if tags.get("shop") not in (None, "vacant", "no"):
        return "shop"
    if tags.get("office") not in (None, "no"):
        return "office"
    if tags.get("landuse") in ("commercial", "industrial", "retail"):
        return "commercial"
    return None


def turn(obj: Any) -> tuple | None:
    tags = obj.tags
    if tags.get("type") != "restriction" or set(tags.get("except", "").split(";")) & {
        "motorcar",
        "motor_vehicle",
        "vehicle",
    }:
        return None
    rule = (
        tags.get("restriction:motorcar")
        or tags.get("restriction:motor_vehicle")
        or tags.get("restriction")
    )
    if not rule or not rule.startswith(("no_", "only_")):
        return None
    roles = sorted((m.role, m.type, m.ref) for m in obj.members)
    if [(r, k) for r, k, _ in roles] != [("from", "w"), ("to", "w"), ("via", "n")]:
        return None
    return (roles[0][2], roles[2][2], roles[1][2], rule)


def building(vertices: list[tuple[float, float]], totals: dict) -> None:
    """Aggregate simple closed building ways by vertex-mean H3 anchor, with local shoelace area."""
    if len(vertices) < 4 or vertices[0] != vertices[-1]:
        return
    n = len(vertices) - 1
    lon = sum(v[0] for v in vertices[:-1]) / n
    lat = sum(v[1] for v in vertices[:-1]) / n
    area = 0.5 * abs(
        sum((x - lon) * (v - lat) - (u - lon) * (y - lat) for (x, y), (u, v) in pairwise(vertices))
    )
    m2 = area * 111195**2 * math.cos(math.radians(lat))
    if 4 <= m2 <= 2e6:
        cell = h3.latlng_to_cell(lat, lon, 9)
        totals[cell][0] += 1
        totals[cell][1] += round(m2)


def stream(path: Path, root: Path, scratch: Path) -> dict:
    import osmium as osm

    keys = (
        "highway",
        "amenity",
        "shop",
        "railway",
        "leisure",
        "office",
        "landuse",
        "public_transport",
        "building",
        "barrier",
        "restriction",
        "restriction:motorcar",
        "restriction:motor_vehicle",
    )
    index = "sparse_file_array," + (scratch / "locations.idx").resolve().as_posix()
    source = (
        osm.FileProcessor(str(path)).with_locations(index).with_filter(osm.filter.KeyFilter(*keys))
    )
    counts: Counter = Counter()
    poi: Counter = Counter()
    aggregate: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    # Write compact line records, never retain a statewide in-memory object graph.
    with (
        (root / "ways.jsonl.gz").open("wb") as w,
        (root / "places.jsonl.gz").open("wb") as p,
        gzip.GzipFile(fileobj=w, mode="wb", compresslevel=2, mtime=0) as ways,
        gzip.GzipFile(fileobj=p, mode="wb", compresslevel=2, mtime=0) as places,
        (root / "controls.jsonl").open("wb") as controls,
    ):

        def line(file: Any, row: tuple) -> None:
            file.write(orjson.dumps(row, option=orjson.OPT_APPEND_NEWLINE))

        for obj in source:
            if isinstance(obj, osm.osm.Relation):
                restriction = turn(obj)
                if restriction:
                    line(controls, ("turn", *restriction))
                    counts["simple_turn_rules_statewide"] += 1
                elif obj.tags.get("type") == "restriction":
                    counts["unsupported_turn_rules_statewide"] += 1
                continue
            if isinstance(obj, osm.osm.Node):
                if not obj.location.valid():
                    continue
                lon, lat = obj.location.lon, obj.location.lat
                if not inside(lon, lat):
                    continue
                if (
                    obj.tags.get("barrier")
                    in (
                        "block",
                        "bollard",
                        "gate",
                        "lift_gate",
                        "chain",
                        "jersey_barrier",
                        "bus_trap",
                    )
                    and obj.tags.get("motorcar") != "yes"
                ):
                    line(controls, ("barrier", obj.id))
                    counts["barriers"] += 1
            elif isinstance(obj, osm.osm.Way):
                if len(obj.nodes) < 2 or not obj.nodes[0].location.valid():
                    continue
                start = obj.nodes[0].location
                if not inside(start.lon, start.lat):
                    continue
                if any(not n.location.valid() or not inside(n.lon, n.lat) for n in obj.nodes):
                    counts["clipped_or_invalid_ways"] += 1
                    continue
                if definition := road(obj.tags):
                    vertices = [(n.ref, n.location.x, n.location.y) for n in obj.nodes]
                    line(ways, (obj.id, *definition, obj.tags.get("name", ""), vertices))
                    counts["drivable_ways"] += 1
                    continue
                cat = category(obj.tags)
                is_building = obj.tags.get("building") not in (None, "no", "construction")
                if not cat and not is_building:
                    continue
                points = [(n.lon, n.lat) for n in obj.nodes]
                if is_building:
                    building(points, aggregate)
                if not cat:
                    continue
                if points[0] == points[-1]:
                    points.pop()
                lon = sum(v[0] for v in points) / len(points)
                lat = sum(v[1] for v in points) / len(points)
            else:
                continue
            cat = category(obj.tags)
            if cat:
                line(
                    places,
                    (
                        "node" if isinstance(obj, osm.osm.Node) else "way",
                        obj.id,
                        cat,
                        round(lon, 7),
                        round(lat, 7),
                        (obj.tags.get("name") or "")[:150],
                    ),
                )
                poi[cat] += 1
    del source
    gc.collect()
    counts["buildings"] = sum(row[0] for row in aggregate.values())
    write_json(root / "buildings.json", dict(aggregate))
    return {"counts": dict(counts), "places": dict(poi)}


def run_stream(path: Path, scratch: Path) -> dict:
    """Release the native memory map before the parent cleans temporary files on Windows."""
    if os.name != "nt":
        return stream(path, scratch, scratch)
    subprocess.run(
        [sys.executable, "-m", "geomind.transport.extract", str(path), str(scratch)],
        check=True,
    )
    return read_json(scratch / "summary.json")


def extract(cfg: Settings, force: bool = False) -> dict:
    cfg.init()
    os.environ.setdefault("OSMIUM_POOL_THREADS", str(cfg.threads))
    dest = cfg.home / "silver" / "osm"
    dest.mkdir(parents=True, exist_ok=True)
    manifest = dest / "extract.json"
    if not force and manifest.exists():
        previous = read_json(manifest)
        if (
            previous["version"] == VERSION
            and previous["source"] == SHA256
            and all(
                (dest / k).is_file() and checksum(dest / k) == v
                for k, v in previous["files"].items()
            )
        ):
            return previous
    path = resolve(cfg.home, SOURCE)
    start = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=cfg.home / "tmp") as td:
        scratch = Path(td)
        report = run_stream(path, scratch)
        if report["counts"].get("drivable_ways", 0) < 1000 or not report["places"].get("hospital"):
            raise ValueError("Incomplete New York street extraction")
        files = {}
        for name in ("ways.jsonl.gz", "controls.jsonl", "places.jsonl.gz", "buildings.json"):
            with staged(dest / name) as tmp:
                (scratch / name).replace(tmp)
            files[name] = checksum(dest / name)
    result = {
        "source": SHA256,
        "as_of": TIMESTAMP,
        "bounds": BOUNDS,
        "version": VERSION,
        "files": files,
        "attribution": SOURCE.attribution,
        "license": SOURCE.license,
        "seconds": round(time.perf_counter() - start, 2),
        **report,
    }
    write_json(manifest, result)
    return result


if __name__ == "__main__":
    source_path, workspace = map(Path, sys.argv[1:])
    write_json(workspace / "summary.json", stream(source_path, workspace, workspace))
