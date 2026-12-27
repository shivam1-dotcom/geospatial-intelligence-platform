"""Audit positional loss, aggregation cost and zone changes on mapped OSM elements."""

import argparse
import platform
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import perf_counter

import h3
import numpy as np
import orjson
import shapely
from pyproj import Geod

from backend.snapshot import Snapshot
from geomind.geospatial.places import Places, memberships
from geomind.io import checksum, write_json


def measure(index: Places, data: Snapshot, repeats: int) -> list[dict]:
    rows = index.rows(None, None, None)
    geod = Geod(ellps="WGS84")
    measured = []
    finer: list[str] = []
    for level in (9, 8, 7):
        start = perf_counter()
        labels = index.groups(level)
        build = (perf_counter() - start) * 1000
        samples = []
        for _ in range(repeats):
            start = perf_counter()
            cells = index.grid(level, rows)
            payload = orjson.dumps(cells)
            samples.append(round((perf_counter() - start) * 1000, 3))
        if sum(c["count"] for c in cells) != len(index.items):
            raise ValueError("Missing observations")
        ids, inv, counts = np.unique(labels, return_inverse=True, return_counts=True)
        centers = np.asarray([h3.cell_to_latlng(h3.int_to_str(n))[::-1] for n in ids.tolist()])
        zones, _ = memberships(centers, data.ids, data.geometries)
        distances = geod.inv(*index.xy.T, *centers[inv].T)[2]
        direct = [h3.int_to_str(n) for n in labels.tolist()]
        parent_error = (
            sum(h3.cell_to_parent(y, level) != x for x, y in zip(direct, finer, strict=True))
            if finer
            else None
        )
        finer = direct
        measured.append(
            {
                "resolution": level,
                "occupied": len(ids),
                "singleton_cells": int((counts == 1).sum()),
                "maximum_count": int(counts.max()),
                "center_mean_m": round(float(distances.mean()), 2),
                "center_p95_m": round(float(np.quantile(distances, 0.95)), 2),
                "zone_label_changes_at_center": int((zones[inv] != index.zones).sum()),
                "different_from_finer_parent": parent_error,
                "index_once_ms": round(build, 3),
                "grid_and_json_ms": samples,
                "grid_and_json_median_ms": median(samples),
                "grid_bytes": len(payload),
            }
        )
    return list(reversed(measured))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=Path("data/sample/nyc"))
    parser.add_argument("--places", type=Path, default=Path("data/sample/osm-nyc"))
    parser.add_argument("--out", type=Path, default=Path("reports/place-scales.json"))
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 100:
        parser.error("Use one to 100 grid trials")
    data = Snapshot(args.bundle)
    if not data.precise:
        raise ValueError("Require analytical coverage polygons")
    start = perf_counter()
    places = Places(args.places, data.ids, data.geometries)
    elapsed = perf_counter() - start
    receipt = {
        "time": datetime.now(UTC).isoformat(),
        "dataset": data.meta["dataset"],
        "polygons_sha256": data.meta["files"]["analysis.parquet"],
        "source": places.source,
        "observations": len(places.items),
        "index_and_spatial_join_ms": round(elapsed * 1000, 3),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "h3": h3.versions(),
        "shapely": shapely.__version__,
        "code": {
            name: checksum(Path(name))
            for name in ["scripts/place_scales.py", "geomind/geospatial/places.py"]
        },
        "results": measure(places, data, args.repeats),
    }
    write_json(args.out, receipt)
    print(
        receipt["observations"],
        "places",
        receipt["source"]["unassigned"],
        "unassigned",
        receipt["source"]["multiple_zones"],
        "ties",
    )
    for row in receipt["results"]:
        print(row)


if __name__ == "__main__":
    main()
