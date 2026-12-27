"""Write an immutable local BigQuery import bundle from a verified GeoMind release."""

import argparse
import json
from collections.abc import Iterable, Iterator
from pathlib import Path

import shapely

from backend.snapshot import Snapshot
from geomind.copilot.database import History, aggregate_days
from geomind.io import checksum, fingerprint, verify_bundle, write_json

TABLES = ("zone_days.ndjson", "zone_shapes.ndjson")


def boundaries(source: History) -> Iterator[dict]:
    """Use the original analytical polygons, never the reduced display geometry."""
    if not source.precise:
        raise ValueError("Analytical zone shapes are required")
    if len(set(source.ids)) != len(source.ids):
        raise ValueError("Repeated zone")
    for zone_id, props, shape, (x, y) in zip(
        source.ids, source.zones, source.geometries, source.anchors, strict=True
    ):
        west, south, east, north = shape.bounds
        if (
            props["zone_id"] != zone_id
            or shape.geom_type not in ("Polygon", "MultiPolygon")
            or not (-180 <= west < east <= 180 and -90 <= south < north <= 90)
            or not shape.is_valid
            or not shape.covers(shapely.Point(x, y))
        ):
            raise ValueError(f"Invalid geography for zone {zone_id}")
        # BigQuery expects one GeoJSON geometry fragment, without a Feature wrapper.
        geometry = shapely.to_geojson(shape)
        if not shape.equals_exact(shapely.from_geojson(geometry), tolerance=1e-12):
            raise ValueError("GeoJSON round trip changed polygon coordinates")
        yield dict(
            dataset_id=source.meta["dataset"],
            zone_id=zone_id,
            zone_name=props["name"],
            borough=props["borough"],
            geometry_json=geometry,
            anchor_lon=float(x),
            anchor_lat=float(y),
        )


def observations(source: History) -> Iterator[dict]:
    total = expected = covered = 0
    for batch in aggregate_days(source).to_batches(max_chunksize=1024):
        for day in batch.to_pylist():
            total += day["recorded"] or 0
            expected += day["expected_bins"]
            covered += day["covered_bins"]
            yield dict(day, local_day=day["local_day"].isoformat())
    if (
        expected != len(source.ids) * source.meta["bins"]
        or expected - covered != source.meta["missing_cells"]
        or total != source.meta["total"]
    ):
        raise ValueError("Daily counts disagree with release totals")


def write_rows(path: Path, rows: Iterable[dict]) -> int:
    n = 0
    with path.open("x", encoding="utf-8", newline="\n") as output:
        for row in rows:
            print(
                json.dumps(row, separators=(",", ":"), allow_nan=False, ensure_ascii=False),
                file=output,
            )
            n += 1
    if not n:
        raise ValueError("Empty export")
    return n


def export(snapshot: Path, destination: Path) -> dict:
    source = Snapshot(snapshot)
    destination.mkdir(parents=True, exist_ok=False)
    counts = {
        "zone_shapes": write_rows(destination / TABLES[1], boundaries(source)),
        "zone_days": write_rows(destination / TABLES[0], observations(source)),
    }
    meta = source.meta
    manifest = dict(
        format="NEWLINE_DELIMITED_JSON",
        dataset=meta["dataset"],
        snapshot_sha256=checksum(snapshot / "snapshot.json"),
        start=meta["period"]["start"],
        end_exclusive=meta["period"]["end"],
        timezone=meta["timezone"],
        pickups=meta["total"],
        missing=meta["missing_cells"],
        crs="OGC:CRS84",
        rows=counts,
        files={k: checksum(destination / k) for k in TABLES},
    )
    write_json(destination / "manifest.json", dict(manifest, id=fingerprint(manifest)))
    return verify_bundle(destination, TABLES)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New local directory")
    parser.add_argument("--snapshot", type=Path, default=Path("data/sample/nyc"))
    parser.add_argument("--verify", action="store_true", help="Only recheck a previous export")
    args = parser.parse_args()
    result = (
        verify_bundle(args.destination, TABLES)
        if args.verify
        else export(args.snapshot, args.destination)
    )
    print(json.dumps(result, indent=2))
