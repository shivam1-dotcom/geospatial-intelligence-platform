"""Map public inventory and dated city reports at their defensible spatial support."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import numpy as np
import shapely

from geomind.geospatial.civic import (
    BOROUGHS,
    DEFAULT,
    FILE,
    FULL_STREET,
    MONTHS,
    ZONES,
    identity,
    reconcile,
    shape,
)
from geomind.geospatial.places import memberships
from geomind.ingestion.civic import (
    ASSETS,
    BLOCKS,
    CRASHES,
    FACILITIES,
    METERS,
    PERMITS,
    Asset,
    verified_inputs,
)
from geomind.ingestion.open_nyc import table
from geomind.io import checksum, fingerprint, read_json, staged, write_json

Row = dict[str, str]


def records(home: Path, asset: Asset) -> Iterator[tuple[int, Row]]:
    ids = set()
    key = next(iter(asset.fields))
    for ix, period in enumerate(asset.periods, 1):
        with table(home, asset.rows(period)) as rows:
            for row in rows:
                if not row[key] or (asset.key != "permits" and row[key] in ids):
                    raise ValueError("Missing or duplicate city identifier")
                ids.add(row[key])
                if asset.time:
                    stamp = datetime.fromisoformat(row[asset.time])
                    if stamp.tzinfo is not None or stamp.strftime("%Y-%m") != period:
                        raise ValueError("Unexpected civic timestamp")
                yield ix if asset.time else 0, row


def coordinate(row: Row) -> tuple[tuple[float, float] | None, str]:
    x, y = (row["long"], row["lat"]) if "long" in row else (row["longitude"], row["latitude"])
    if not x or not y:
        return None, "missing"
    try:
        lon, lat = float(x), float(y)
    except ValueError:
        return None, "invalid"
    if not -180 <= lon <= 180 or not -90 <= lat <= 90:
        return None, "invalid"
    if lon == 0 and lat == 0:
        return None, "zero_pair"
    return (lon, lat), ""


def mapped(rows: list[Row], polygons: np.ndarray) -> tuple[np.ndarray, dict]:
    stats = dict.fromkeys(["missing", "invalid", "zero_pair", "outside"], 0)
    xy = []
    indices = []
    for i, row in enumerate(rows):
        point, why = coordinate(row)
        if point is not None:
            indices.append(i)
            xy.append(point)
        else:
            stats[why] += 1
    assigned = np.zeros(len(rows), dtype=np.int32)
    ties = 0
    if xy:
        labels, ties = memberships(np.asarray(xy), ZONES, polygons)
        assigned[indices] = labels
        stats["outside"] = int((labels == 0).sum())
    return assigned, {"unplaced": stats, "ties": ties, "mapped": int(np.count_nonzero(assigned))}


def reports(home: Path, polygons: np.ndarray) -> tuple[np.ndarray, dict]:
    periods, entries = zip(*records(home, CRASHES), strict=True)
    rows = list(entries)
    labels, info = mapped(rows, polygons)
    cube = np.zeros(shape("crashes", 1), dtype=np.int64)
    for m, z, row in zip(periods, labels, rows, strict=True):
        datetime.strptime(row["crash_time"], "%H:%M")
        injuries, killed, ped, cyclist = (
            int(row["number_of_" + suffix])
            for suffix in (
                "persons_injured",
                "persons_killed",
                "pedestrians_injured",
                "cyclist_injured",
            )
        )
        if min(injuries, killed, ped, cyclist) < 0:
            raise ValueError("Negative reported casualty count")
        cube[m, 0, :, z] += (1, int(injuries > 0), injuries, killed, ped, cyclist)
    cube[0] = cube[1:].sum(axis=0)
    return cube, {**info, "groups": [DEFAULT], "rows": len(rows)}


def category(value: str) -> str:
    return value.strip().title() or "Unknown"


def district(value: str) -> int:
    name = category(value)
    if name not in BOROUGHS:
        raise ValueError("Unknown city borough")
    return BOROUGHS.index(name) + 1


def inventory(home: Path, asset: Asset, polygons: np.ndarray) -> tuple[np.ndarray, dict]:
    rows = [row for _, row in records(home, asset)]
    info: dict = {}
    if asset == BLOCKS:
        labels = np.array([district(r["borough"]) for r in rows])
        values = [row["vehicle_ty"].strip() for row in rows]
    else:
        labels, info = mapped(rows, polygons)
        if asset == METERS:
            values = [category(row["status"]) for row in rows]
            numbers = Counter(row["meter_number"] for row in rows)
            info.update(
                {
                    "unique_meter_numbers": len(numbers),
                    "repeated_meter_numbers": sum(n > 1 for n in numbers.values()),
                }
            )
        elif asset == FACILITIES:
            values = [row["facgroup"].strip() for row in rows]
        else:
            raise ValueError("Unsupported city inventory")
    groups = [DEFAULT, *sorted(set(values))]
    cube = np.zeros(shape(asset.key, len(groups)), dtype=np.int64)
    categories = np.array([groups.index(v) for v in values])
    np.add.at(cube[0, :, 0], (categories, labels), 1)
    cube[0, 0, 0] = cube[0, 1:, 0].sum(axis=0)
    return cube, {**info, "groups": groups, "rows": len(rows)}


def permits(home: Path) -> tuple[np.ndarray, dict]:
    # A recurring permit contributes one ID per month it starts in and one in the six-month union.
    # Preserve every reported start. Duration is never inferred from anomalous end timestamps.
    catalog: dict[str, tuple[str, int, bool]] = {}
    sequence: dict[str, Counter[int]] = {}
    empty = backwards = n = 0
    for m, row in records(home, PERMITS):
        key = row["event_id"]
        a, b = (datetime.fromisoformat(row[x + "_date_time"]) for x in ("start", "end"))
        if b.tzinfo is not None:
            raise ValueError("Unexpected permit end clock")
        empty += int(b == a)
        backwards += int(b < a)
        group = (
            row["event_type"].strip(),
            district(row["event_borough"]),
            row["street_closure_type"].strip() == "Full Street Closure",
        )
        if catalog.setdefault(key, group) != group:
            raise ValueError("A permit ID spans boroughs, types or closure statuses")
        sequence.setdefault(key, Counter())[m] += 1
        n += 1
    groups = [DEFAULT, *sorted({x[0] for x in catalog.values()}), FULL_STREET]
    cube = np.zeros(shape("permits", len(groups)), dtype=np.int64)
    for key, (name, area, closed) in catalog.items():
        freq = sequence[key]
        for category_id in [0, groups.index(name), *([-1] if closed else [])]:
            cube[0, category_id, :, area] += (1, sum(freq.values()))
            for m, v in freq.items():
                cube[m, category_id, :, area] += (1, v)
    return cube, {
        "rows": n,
        "groups": groups,
        "distinct_ids": len(catalog),
        "zero_duration": empty,
        "end_before_start": backwards,
        "multi_month_ids": sum(len(months) > 1 for months in sequence.values()),
    }


def build(home: Path, bundle: Path) -> dict:
    import geopandas as gpd

    raw = verified_inputs(home)
    meta = read_json(bundle / "snapshot.json")
    path = bundle / "analysis.parquet"
    if (
        meta["zone_ids"] != ZONES
        or [p["month"] for p in meta["sources"]] != MONTHS
        or checksum(path) != meta["files"][path.name]
    ):
        raise ValueError("Use the matching full NYC release with verified analytical polygons")
    frame = gpd.read_parquet(path, columns=["zone_id", "geometry"])
    geometry = frame.geometry.to_numpy()
    if (
        frame["zone_id"].tolist() != ZONES
        or frame.crs is None
        or frame.crs.to_epsg() != 4326
        or not shapely.is_valid(geometry).all()
        or shapely.is_empty(geometry).any()
    ):
        raise ValueError("Expected 263 valid WGS84 taxi zones in order")
    layers = {}
    arrays = {}
    for spec in ASSETS:
        if spec == CRASHES:
            values, details = reports(home, geometry)
        elif spec == PERMITS:
            values, details = permits(home)
        else:
            values, details = inventory(home, spec, geometry)
        if values.max() > np.iinfo(np.int32).max:
            raise ValueError("City count overflow")
        key = spec.key
        arrays[key] = values.astype(np.int32)
        reconcile(key, arrays[key], details, raw["assets"][key])
        layers[key] = details
    out = bundle / "civic"
    with staged(out / FILE) as working:
        np.savez_compressed(
            working,
            crashes=arrays["crashes"],
            permits=arrays["permits"],
            meters=arrays["meters"],
            facilities=arrays["facilities"],
            blockfaces=arrays["blockfaces"],
        )
    keys = identity(meta, raw, {FILE: checksum(out / FILE)}, layers)
    publication = {**keys, "release": fingerprint(keys), "source_receipt": raw}
    publication["id"] = fingerprint(publication)
    write_json(out / "manifest.json", publication)
    return publication
