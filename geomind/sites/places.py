"""Resolve food subtypes and a small additional set of commercial features in the same extract."""

import gzip
from collections import Counter
from pathlib import Path

import orjson

from geomind.config import Settings
from geomind.ingestion.osm import SHA256, SOURCE
from geomind.ingestion.registry import resolve
from geomind.io import checksum, fingerprint, read_json, staged, write_json
from geomind.transport.extract import inside
from geomind.transport.network import records

FOOD = ("cafe", "restaurant", "food_court", "fast_food")
SPECIAL = (
    ("building", "warehouse"),
    ("industrial", "warehouse"),
    ("office", "logistics"),
    ("amenity", "parcel_locker"),
)


def classify(tags: dict) -> str | None:
    kind = tags.get("amenity")
    if kind in FOOD:
        return "cafe" if kind == "cafe" else "restaurant"
    if tags.get("building") == "warehouse" or tags.get("industrial") == "warehouse":
        return "warehouse"
    if tags.get("office") == "logistics":
        return "logistics"
    if kind == "parcel_locker":
        return "locker"
    return None


def build(cfg: Settings, streets: Path) -> dict:
    """Selective two-pass extraction avoids keeping statewide node coordinates in memory."""
    import osmium as osm

    src = resolve(cfg.home, SOURCE)
    osm_meta = read_json(streets / "observations.json")
    poi = streets / "places.jsonl.gz"
    if (
        osm_meta["source"] != SHA256
        or checksum(src) != SHA256
        or checksum(poi) != osm_meta["files"][poi.name]
    ):
        raise ValueError("Different street and facility vintage")
    keys = [("amenity", v) for v in FOOD] + list(SPECIAL)
    wanted = {(record[0], record[1]) for record in records(poi) if record[2] == "food"}
    subtypes = {}
    extra = {}
    ways = {}
    needed = set()
    for obj in osm.FileProcessor(str(src), osm.osm.NODE | osm.osm.WAY).with_filter(
        osm.filter.TagFilter(*keys)
    ):
        if not isinstance(obj, (osm.osm.Node, osm.osm.Way)) or obj.tags.get("access") in (
            "private",
            "no",
        ):
            continue
        point = isinstance(obj, osm.osm.Node)
        key = ("node" if point else "way", int(obj.id))
        category = classify(dict(obj.tags))
        if category is None:
            continue
        if category in ("cafe", "restaurant"):
            if key in wanted:
                subtypes[key] = category
            continue
        name = (obj.tags.get("name") or "")[:150]
        if isinstance(obj, osm.osm.Node):
            if obj.location.valid() and inside(obj.location.lon, obj.location.lat):
                extra[key] = (category, obj.location.lon, obj.location.lat, name)
        else:
            refs = [n.ref for n in obj.nodes]
            if len(refs) > 1:
                if refs[0] == refs[-1]:
                    refs.pop()
                needed.update(refs)
                ways[key] = (category, refs, name)
    if set(subtypes) != wanted:
        raise ValueError("Food classifications disagree with the reference extract")
    coords = {}
    for obj in osm.FileProcessor(str(src), osm.osm.NODE).with_filter(
        osm.filter.IdFilter(list(needed))
    ):
        if (
            isinstance(obj, osm.osm.Node)
            and obj.location.valid()
            and inside(obj.location.lon, obj.location.lat)
        ):
            coords[int(obj.id)] = (obj.location.lon, obj.location.lat)
    for key, (category, refs, name) in ways.items():
        if all(node in coords for node in refs):
            x, y = zip(*(coords[node] for node in refs), strict=True)
            extra[key] = (category, round(sum(x) / len(x), 7), round(sum(y) / len(y), 7), name)
    file = streets / "specialties.jsonl.gz"
    totals: Counter = Counter()
    with (
        staged(file) as tmp,
        tmp.open("wb") as base,
        gzip.GzipFile(filename="", fileobj=base, mode="wb", mtime=0) as f,
    ):
        for key, category in sorted(subtypes.items()):
            f.write(orjson.dumps([*key, category], option=orjson.OPT_APPEND_NEWLINE))
            totals[category] += 1
        for key, values in sorted(extra.items()):
            f.write(orjson.dumps([*key, *values], option=orjson.OPT_APPEND_NEWLINE))
            totals[values[0]] += 1
    meta = {
        "sha256": checksum(file),
        "source": SHA256,
        "counts": dict(totals),
        "original": checksum(poi),
        "attribution": SOURCE.attribution,
        "license": SOURCE.license,
        "as_of": SOURCE.period,
    }
    meta["id"] = fingerprint(meta)
    write_json(streets / "specialties.json", meta)
    return meta


def observations(streets: Path) -> list[list]:
    meta = read_json(streets / "specialties.json")
    extra = streets / "specialties.jsonl.gz"
    poi = streets / "places.jsonl.gz"
    if meta["sha256"] != checksum(extra) or meta["original"] != checksum(poi):
        raise ValueError("Stale specialty observations")
    by_id = {(key, i): [key, i, cat, x, y, name] for key, i, cat, x, y, name in records(poi)}
    for row in records(extra):
        key = (row[0], row[1])
        if len(row) == 3:
            if by_id[key][2] != "food":
                raise ValueError("Unexpected food subtype")
            by_id[key][2] = row[2]
        else:
            by_id[key] = row
    return list(by_id.values())
