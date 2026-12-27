"""Prepare a compact GEOS oracle for a separate Apache Sedona and Spark study."""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import shapely

from geomind.io import checksum, read_json, staged, write_json

PANEL = "gold/full/panel.parquet"
ZONES = "sample/nyc/analysis.parquet"
PLACES = "sample/osm-nyc/places.jsonl.gz"


def check(path: Path, digest: str) -> None:
    if checksum(path) != digest:
        raise ValueError(f"Unexpected checksum for {path.name}")


def pair_table(geometry: np.ndarray, zone: np.ndarray, places: list[list]) -> pa.Table:
    """Include all covering zones, preserving boundary ties and explicitly unmatched points."""
    if not shapely.is_valid(geometry).all() or len(set(zone)) != len(geometry):
        raise ValueError("Invalid polygon cohort")
    if len({(row[0], row[1]) for row in places}) != len(places):
        raise ValueError("Non-unique OSM element")
    points = shapely.points(np.asarray([(p[3], p[4]) for p in places]))
    indices, poly = shapely.STRtree(geometry).query(points, predicate="covered_by")
    hits = np.bincount(indices, minlength=len(places))
    missing = np.flatnonzero(hits == 0)
    ii = np.concatenate([indices, missing])
    return pa.table(
        {
            "element": pa.array([places[i][0] for i in ii], type=pa.string()),
            "osm_id": pa.array([places[i][1] for i in ii], type=pa.int64()),
            "category": pa.array([places[i][2] for i in ii], type=pa.string()),
            "zone_id": pa.array(
                np.concatenate([zone[poly], np.zeros(len(missing))]).astype(np.int32)
            ),
        }
    ).sort_by([("element", "ascending"), ("osm_id", "ascending"), ("zone_id", "ascending")])


def prepare(data: Path, out: Path, *, spatial_only: bool = False) -> dict:
    started = perf_counter()
    sample = read_json(data / "sample/nyc/snapshot.json")
    osm = read_json(data / "sample/osm-nyc/observations.json")
    files = {
        ZONES: sample["files"]["analysis.parquet"],
        PLACES: osm["files"]["places.jsonl.gz"],
    }
    months = {}
    audit = {}
    if not spatial_only:
        gold = read_json(data / "gold/full/manifest.json")
        if (
            gold["dataset"] != sample["dataset"]
            or gold["zone_ids"] != sample["zone_ids"]
            or gold["missing_cells"]
            or gold["profile"] != "full"
        ):
            raise ValueError("Require the same full study and a complete gold grid")
        sources = {s["month"]: s for s in sample["sources"]}
        silver = {s["month"]: s for s in gold["partitions"]}
        if set(silver) != set(sources) or not silver:
            raise ValueError("Inconsistent partition list")
        files[PANEL] = gold["files"]["panel.parquet"]
        for month, part in sorted(silver.items()):
            if (
                part["input"] != sources[month]["input"]
                or part["accepted"] != sources[month]["accepted"]
            ):
                raise ValueError("Changed silver version")
            name = f"silver/yellow/month={month}/trips.parquet"
            files[name] = part["sha256"]
            months[month] = {"path": name, "accepted": part["accepted"]}
        audit = dict(panel=PANEL, cells=gold["cells"], zero=gold["zero_cells"])
    for name, digest in files.items():
        check(data / name, digest)
    geo = pq.read_table(data / ZONES, use_threads=False)
    column = json.loads(geo.schema.metadata[b"geo"])["columns"]["geometry"]
    if column["encoding"] != "WKB" or column["crs"]["id"] != {"authority": "EPSG", "code": 4326}:
        raise ValueError("Require WGS84 WKB in longitude, latitude order")
    if geo["zone_id"].to_pylist() != sample["zone_ids"]:
        raise ValueError("Unexpected geography")
    with gzip.open(data / PLACES) as fp:
        places = [json.loads(line) for line in fp]
    if Counter(p[2] for p in places) != osm["places"]:
        raise ValueError("Unexpected POI counts")
    scan_s = perf_counter() - started
    geom = shapely.from_wkb(geo["geometry"].to_pylist())
    expected = pair_table(geom, geo["zone_id"].to_numpy(), places)
    assignment_s = perf_counter() - started - scan_s
    path = out / "geos.parquet"
    with staged(path) as temporary:
        pq.write_table(expected, temporary, compression="zstd")
    meta = dict(
        dataset=sample["dataset"],
        silver=months,
        files=files,
        zones=ZONES,
        places=PLACES,
        bins=sample["bins"],
        pickups=sample["total"],
        **audit,
        zone_count=len(geom),
        poi=len(places),
        pair_rows=expected.num_rows,
        unmatched=int((expected["zone_id"].to_numpy() == 0).sum()),
        extra_matches=expected.num_rows - len(places),
        geos=shapely.geos_version_string,
        shapely=shapely.__version__,
        pyarrow=pa.__version__,
        reference_sha256=checksum(path),
        code=checksum(Path(__file__)),
        source_s=scan_s,
        assignment_s=assignment_s,
    )
    write_json(out / "manifest.json", meta)
    return meta


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, default=Path("runs/spark"))
    parser.add_argument(
        "--spatial-only",
        action="store_true",
        help="Use only the freely available checked-in archive",
    )
    args = parser.parse_args()
    audit = prepare(args.data, args.out, spatial_only=args.spatial_only)
    print({k: v for k, v in audit.items() if k not in ("files", "silver")})
