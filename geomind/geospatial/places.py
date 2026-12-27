"""Read-only OSM observations, with direct H3 and point-in-polygon membership."""

from __future__ import annotations

import gzip
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

import h3.api.basic_int as h3
import numpy as np
import orjson
import shapely

from geomind.io import checksum, fingerprint, read_json

MIN_RESOLUTION = 7
MAX_RESOLUTION = 9


@dataclass(frozen=True, slots=True)
class Place:
    kind: str
    code: int
    category: str
    lon: float
    lat: float
    name: str

    @property
    def key(self) -> str:
        return f"{self.kind}/{self.code}"


def memberships(xy: np.ndarray, ids: list[int], polygons: np.ndarray) -> tuple[np.ndarray, int]:
    """Assign one label per record. On borders choose the smallest covering zone ID."""
    if not ids or min(ids) <= 0 or len(ids) != len(polygons):
        raise ValueError("Expected a polygon for each positive zone ID")
    sentinel = max(ids) + 1
    zone = np.full(len(xy), sentinel, dtype=np.int64)
    rows, columns = shapely.STRtree(shapely.points(xy)).query(polygons, predicate="covers")
    np.minimum.at(zone, columns, np.asarray(ids)[rows])
    zone[zone == sentinel] = 0
    overlaps = int(np.count_nonzero(np.bincount(columns) > 1))
    zone.flags.writeable = False
    return zone, overlaps


class Places:
    """Load once per snapshot. Keep the map layer independent of the routing graph."""

    def __init__(self, root: Path, ids: list[int], polygons: np.ndarray):
        meta = read_json(root / "observations.json")
        path = root / "places.jsonl.gz"
        sha = checksum(path)
        if sha != meta["files"][path.name]:
            raise ValueError("Place layer does not match its source receipt")
        with gzip.open(path, "rb") as rows:
            self.items = tuple(Place(*orjson.loads(row)) for row in rows)
        if not self.items or Counter(p.category for p in self.items) != meta["places"]:
            raise ValueError("Place counts differ from the observation manifest")
        if any(
            p.kind not in {"node", "way"}
            or type(p.code) is not int
            or p.code <= 0
            or not isinstance(p.name, str)
            or len(p.name) > 150
            for p in self.items
        ):
            raise ValueError("Unexpected OSM element")
        self.xy = np.array([(p.lon, p.lat) for p in self.items], dtype=np.float64)
        if not np.isfinite(self.xy).all() or (np.abs(self.xy) > [180, 90]).any():
            raise ValueError("Expected finite WGS84 coordinates")
        self.xy.flags.writeable = False
        self.zones, overlap = memberships(self.xy, ids, polygons)
        self.categories = np.asarray([p.category for p in self.items])
        self.categories.flags.writeable = False
        self.source = {
            "version": fingerprint([meta["source"], sha]),
            "as_of": meta["as_of"],
            "sha256": sha,
            "bounds": meta["bounds"],
            "attribution": meta["attribution"],
            "license": meta["license"],
            "categories": meta["places"],
            "unassigned": int(np.count_nonzero(self.zones == 0)),
            "multiple_zones": overlap,
        }
        self._groups: dict[int, np.ndarray] = {}
        self._lock = Lock()

    def groups(self, resolution: int) -> np.ndarray:
        # H3 cell parents need not contain the source point at the new resolution.
        if not MIN_RESOLUTION <= resolution <= MAX_RESOLUTION:
            raise ValueError("Expected H3 resolution 7 through 9")
        with self._lock:
            if resolution not in self._groups:
                values = np.fromiter(
                    (h3.latlng_to_cell(p.lat, p.lon, resolution) for p in self.items),
                    count=len(self.items),
                    dtype=np.uint64,
                )
                values.flags.writeable = False
                self._groups[resolution] = values
            return self._groups[resolution]

    def rows(self, ids: list[int] | None, category: str | None, query: str | None) -> np.ndarray:
        if category is not None and category not in self.source["categories"]:
            raise ValueError("Unknown place category")
        mask = self.categories == category if category else np.ones(len(self.items), dtype=bool)
        if ids:
            mask &= np.isin(self.zones, ids)
        result = np.flatnonzero(mask)
        if query and (needle := query.casefold().strip()):
            result = np.fromiter(
                (i for i in result if needle in self.items[i].name.casefold()),
                dtype=np.intp,
            )
        return result

    def grid(self, resolution: int, rows: np.ndarray) -> list[dict]:
        """Only occupied cells. Cluster centers use mean coordinates of the selected elements."""
        cells, inverse, counts = np.unique(
            self.groups(resolution)[rows], return_counts=True, return_inverse=True
        )
        means = [
            np.bincount(inverse, weights=coordinates[rows]) / counts for coordinates in self.xy.T
        ]
        output = []
        for cell, n, lon, lat in zip(cells.tolist(), counts.tolist(), *means, strict=True):
            ring = [(round(x, 7), round(y, 7)) for y, x in h3.cell_to_boundary(cell)]
            output.append(
                {
                    "cell": h3.int_to_str(cell),
                    "count": n,
                    "point": (round(float(lon), 7), round(float(lat), 7)),
                    "ring": [*ring, ring[0]],
                }
            )
        return sorted(output, key=lambda x: -int(x["count"]))

    def members(
        self, resolution: int, rows: np.ndarray, cell: str, offset: int, limit: int
    ) -> tuple[int, list[dict]]:
        number = h3.str_to_int(cell)
        if not h3.is_valid_cell(number) or h3.get_resolution(number) != resolution:
            raise ValueError("Select a cell at the requested H3 resolution")
        matches = rows[self.groups(resolution)[rows] == number]
        result = []
        for i in matches[offset : offset + limit]:
            p = self.items[i]
            result.append(
                {
                    "ref": p.key,
                    "name": p.name or None,
                    "zone_id": int(self.zones[i]) or None,
                    "category": p.category,
                    "point": (p.lon, p.lat),
                }
            )
        return len(matches), result
