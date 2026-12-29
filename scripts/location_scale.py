"""Rebuild the predeclared coordinate-resolution comparison from verified historical reports."""

from __future__ import annotations

import argparse
import hashlib
from datetime import datetime
from pathlib import Path

import geopandas as gpd
import h3.api.basic_int as h3
import numpy as np
from shapely.geometry import mapping

from geomind.config import Settings
from geomind.geospatial.civic import MONTHS, ZONES, Civic
from geomind.geospatial.civic_build import coordinate, mapped, records
from geomind.ingestion.civic import CRASHES, verified_inputs
from geomind.io import checksum, fingerprint, read_json, write_json
from geomind.research.locations import SCALES, evaluate

PROTOCOL = "423bbda7b05fce3a01609354e51e0b09739ec2d5"
LEVEL = 10
CODE = (
    "geomind/arrays.py",
    "geomind/research/locations.py",
    "scripts/location_scale.py",
    "geomind/geospatial/civic_build.py",
    "geomind/geospatial/places.py",
    "geomind/ingestion/civic.py",
    "geomind/geospatial/civic.py",
)


def support(geometries: np.ndarray) -> np.ndarray:
    """Construct eligibility entirely from polygon boundaries, before reading event coordinates."""
    cells: set[int] = set()
    for shape in geometries:
        region = h3.geo_to_h3shape(mapping(shape))
        cells.update(h3.h3shape_to_cells_experimental(region, LEVEL, contain="overlap"))
    if not cells:
        raise ValueError("Empty geographic support")
    return np.asarray(sorted(cells), dtype=np.int64)


def parent_groups(cells: np.ndarray) -> dict[int, np.ndarray]:
    if (
        cells.ndim != 1
        or not len(cells)
        or cells.dtype.kind not in "iu"
        or (cells[1:] <= cells[:-1]).any()
        or any(not h3.is_valid_cell(int(c)) or h3.get_resolution(int(c)) != LEVEL for c in cells)
    ):
        raise ValueError("Expected ordered resolution 10 cells")
    return {
        s: (
            cells
            if s == LEVEL
            else np.fromiter(
                (h3.cell_to_parent(int(c), s) for c in cells), dtype=np.int64, count=len(cells)
            )
        )
        for s in SCALES
    }


def positions(cells: np.ndarray, xy: np.ndarray) -> np.ndarray:
    if (
        xy.ndim != 2
        or xy.shape[1] != 2
        or not len(xy)
        or not np.isfinite(xy).all()
        or (np.abs(xy) > [180, 90]).any()
    ):
        raise ValueError("Invalid WGS84 coordinates")
    labels = np.fromiter((h3.latlng_to_cell(lat, lon, LEVEL) for lon, lat in xy), dtype=np.int64)
    ix = np.searchsorted(cells, labels)
    if np.any(ix >= len(cells)) or (cells[ix] != labels).any():
        raise ValueError("Report outside the fixed H3 support")
    return ix


def run(home: Path, bundle: Path) -> dict:
    meta = read_json(bundle / "snapshot.json")
    city = Civic(bundle / "civic", meta)
    shape = bundle / "analysis.parquet"
    receipt = verified_inputs(home)
    if (
        receipt["id"] != city.manifest["source_receipt"]["id"]
        or checksum(shape) != meta["files"][shape.name]
    ):
        raise ValueError("City inputs differ from the published study")
    zones = gpd.read_parquet(shape, columns=["zone_id", "geometry"])
    if zones.zone_id.tolist() != ZONES or zones.crs is None or zones.crs.to_epsg() != 4326:
        raise ValueError("Unexpected analytical geography")
    geom = zones.geometry.to_numpy()
    cells = support(geom)
    groups = parent_groups(cells)
    pairs = list(records(home, CRASHES))
    rows = [row for _, row in pairs]
    labels, stats = mapped(rows, geom)
    months = np.asarray([m for m, _ in pairs])
    assignments = city.counts["crashes"][:, 0, 0, :]
    coverage = {}
    for m, period in enumerate(MONTHS, 1):
        bins = np.bincount(labels[months == m], minlength=len(ZONES) + 1)
        if not np.array_equal(bins, assignments[m]):
            raise ValueError("Location assignment differs from the civic archive")
        coverage[period] = {
            "reported": int(bins.sum()),
            "unplaced": int(bins[0]),
            "included": int(bins[1:].sum()),
        }
    placed = labels > 0
    points = []
    dates = []
    for i in np.flatnonzero(placed):
        point, _ = coordinate(rows[i])
        if point is None:
            raise ValueError("Missing mapped coordinate")
        points.append(point)
        dates.append(datetime.fromisoformat(rows[i]["crash_date"]).day)
    indices = positions(cells, np.asarray(points))
    measured = evaluate(groups, indices, months[placed], np.asarray(dates))
    doc = {
        "protocol_revision": PROTOCOL,
        "dataset": meta["dataset"],
        "civic": city.manifest["release"],
        "source_sha256": {
            month: source["sha256"]
            for month, source in receipt["assets"]["crashes"]["parts"].items()
        },
        "geography_sha256": checksum(shape),
        "cells_sha256": hashlib.sha256(cells.astype("<i8").tobytes()).hexdigest(),
        "code_sha256": {k: checksum(Path(k)) for k in CODE},
        "h3": h3.versions(),
        "coverage": coverage,
        "spatial_audit": stats,
        **measured,
        "target": "Location cell conditional on a geocoded, mapped report. Revised historical archive. No road exposure denominator.",
    }
    return {**doc, "id": fingerprint(doc)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Settings().home)
    parser.add_argument("--bundle", type=Path, default=Path("data/sample/nyc"))
    parser.add_argument("--output", type=Path, default=Path("reports/location-scale.json"))
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    report = run(args.home, args.bundle)
    if args.verify:
        if report != read_json(args.output):
            raise ValueError("Location study differs from published result")
    else:
        write_json(args.output, report)
    print({k: report[k] for k in ("id", "choice", "support", "primary")})
