"""Compact directed road network. Retain every shape vertex between junctions."""

import gzip
import math
from array import array
from collections import Counter, defaultdict
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path

import numpy as np
import orjson
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from geomind.ingestion.osm import BOUNDS, SHA256, SOURCE, TIMESTAMP
from geomind.io import checksum, fingerprint, read_json, staged, write_json

RADIUS = 6371008.8
SCALE = 1e7
COS_LAT = math.cos(math.radians(40.7))


def metres(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Spherical distance. Arc sums and admissible A* lower bounds use the same metric."""
    a, b = math.radians(lat1), math.radians(lat2)
    h = (
        math.sin((a - b) * 0.5) ** 2
        + math.cos(a) * math.cos(b) * math.sin(math.radians(lon1 - lon2) * 0.5) ** 2
    )
    return 2 * RADIUS * math.asin(min(1.0, math.sqrt(h)))


def records(path: Path) -> Iterator[list]:
    with gzip.open(path, "rb") as f:
        for line in f:
            yield orjson.loads(line)


def turns(root: Path) -> tuple[set[int], dict[int, list]]:
    barriers: set[int] = set()
    rules: dict[int, list] = defaultdict(list)
    with (root / "controls.jsonl").open("rb") as f:
        for line in f:
            row = orjson.loads(line)
            if row[0] == "barrier":
                barriers.add(row[1])
            else:
                _, incoming, via, outgoing, kind = row
                rules[via].append((incoming, outgoing, kind))
    return barriers, rules


def prohibited(
    rules: dict[int, list],
    ids: np.ndarray,
    u: np.ndarray,
    v: np.ndarray,
    way: np.ndarray,
    offsets: np.ndarray,
) -> tuple[np.ndarray, int]:
    """Compile supported simple via-node restrictions to forbidden ordered edge pairs."""
    pairs = set()
    used = set()
    relevant = {idx: rules[int(key)] for idx, key in enumerate(ids) if key in rules}
    for e in np.flatnonzero(np.isin(v, list(relevant))):
        via = int(v[e])
        for source, target, name in relevant[via]:
            if way[e] != source:
                continue
            out = range(int(offsets[via]), int(offsets[via + 1]))
            if not any(way[j] == target for j in out):
                continue
            used.add((via, source, target, name))
            for j in out:
                matches = way[j] == target
                if source == target:
                    reversal = u[e] == v[j]
                    matches = matches and (reversal if name.endswith("u_turn") else not reversal)
                if matches != name.startswith("only_"):
                    pairs.add((int(e), j))
    return np.asarray(sorted(pairs), dtype=np.int32).reshape(-1, 2), len(used)


def build(src: Path, dest: Path) -> dict:
    manifest = read_json(src / "extract.json")
    if manifest["source"] != SHA256 or any(
        checksum(src / key) != digest for key, digest in manifest["files"].items()
    ):
        raise ValueError("Failed street extraction integrity check")
    path = src / "ways.jsonl.gz"
    barriers, rules = turns(src)
    seen: Counter = Counter()
    for *_, points in records(path):
        seen.update(p[0] for p in points)
    nodes: dict[int, int] = {}
    x = array("i")
    y = array("i")
    starts = array("i")
    ends = array("i")
    way_ids = array("q")
    coords = array("i")
    offsets = array("i", [0])
    ref = array("i")
    # Store each physical shape once and encode the direction in the sign of its reference.
    cm = array("i")
    ms = array("i")
    way_names = array("i")
    way_types = array("i")
    names = {"": 0}
    kinds: dict[str, int] = {}

    def node(p: list) -> int:
        k, lon, lat = p
        if k not in nodes:
            nodes[k] = len(nodes)
            x.append(lon)
            y.append(lat)
        return nodes[k]

    for osm_id, kind, direction, kmh, label, points in records(path):
        index = 0
        for end, p in enumerate(points):
            if end == 0:
                continue
            key = p[0]
            if (
                end != len(points) - 1
                and seen[key] < 2
                and key not in barriers
                and key not in rules
            ):
                continue
            segment = points[index : end + 1]
            index = end
            if segment[0][0] in barriers or key in barriers or segment[0][0] == key:
                continue
            length = sum(
                metres(a[1] / SCALE, a[2] / SCALE, b[1] / SCALE, b[2] / SCALE)
                for a, b in pairwise(segment)
            )
            if length <= 0:
                continue
            a, b = node(segment[0]), node(p)
            geom = len(offsets)
            for _, lon, lat in segment:
                coords.append(lon)
                coords.append(lat)
            offsets.append(len(coords) // 2)
            for i, j, d in ((a, b, 1), (b, a, -1)):
                if direction and direction != d:
                    continue
                starts.append(i)
                ends.append(j)
                way_ids.append(osm_id)
                way_names.append(names.setdefault(label, len(names)))
                way_types.append(kinds.setdefault(kind, len(kinds)))
                ref.append(d * geom)
                # Round upward so spherical distances remain lower bounds.
                cm.append(math.ceil(100 * length))
                ms.append(math.ceil(3600 * length / kmh))
    del seen
    if not len(starts):
        raise ValueError("No routable streets after filtering")
    n = len(nodes)
    ids = np.fromiter(nodes.keys(), dtype=np.int64)
    order = np.argsort(np.asarray(starts), kind="stable")
    u, v = np.asarray(starts)[order], np.asarray(ends)[order]
    way = np.asarray(way_ids)[order]
    ptr = np.r_[0, np.bincount(u, minlength=n).cumsum()].astype("i")
    forbidden, count = prohibited(rules, ids, u, v, way, ptr)
    arrays = {
        "osm_id": ids,
        "x": np.asarray(x),
        "y": np.asarray(y),
        "ptr": ptr,
        "u": u,
        "v": v,
        "way": way,
        "distance_cm": np.asarray(cm)[order],
        "duration_ms": np.asarray(ms)[order],
        "shape": np.asarray(ref)[order],
        "street": np.asarray(way_names)[order],
        "category": np.asarray(way_types, dtype=np.uint8)[order],
        "vertices": np.asarray(coords).reshape(-1, 2),
        "offsets": np.asarray(offsets),
        "forbidden": forbidden,
    }
    dest.mkdir(parents=True, exist_ok=True)
    with staged(dest / "roads.npz") as temp:
        np.savez_compressed(temp, **arrays)
    write_json(dest / "labels.json", {"names": list(names), "classes": list(kinds)})
    files = {name: checksum(dest / name) for name in ("roads.npz", "labels.json")}
    meta = {
        "source": SHA256,
        "as_of": TIMESTAMP,
        "bounds": BOUNDS,
        "license": SOURCE.license,
        "attribution": SOURCE.attribution,
        "extract_files": manifest["files"],
        "nodes": n,
        "directed_edges": len(u),
        "physical_segments": len(offsets) - 1,
        "turn_rules": count,
        "forbidden_pairs": len(forbidden),
        "blocked_nodes_in_extract": len(barriers),
        "street_names": len(names) - 1,
        "files": files,
        "version": 1,
    }
    meta["id"] = fingerprint(meta)
    write_json(dest / "network.json", meta)
    return meta


class Network:
    """Read-only CSR edge tables with a nearest-junction spatial index."""

    def __init__(self, path: Path):
        self.meta = read_json(path / "network.json")
        for key in ("roads.npz", "labels.json"):
            if checksum(path / key) != self.meta["files"][key]:
                raise ValueError("Street archive checksum failure")
        labels = read_json(path / "labels.json")
        self.names = labels["names"]
        self.kinds = labels["classes"]
        with np.load(path / "roads.npz", allow_pickle=False) as z:
            self.ids = z["osm_id"]
            self.lon = z["x"] / SCALE
            self.lat = z["y"] / SCALE
            self.u = z["u"]
            self.v = z["v"]
            self.ptr = z["ptr"]
            self.way = z["way"]
            self.street = z["street"]
            self.category = z["category"]
            self.length = z["distance_cm"] / 100
            self.seconds = z["duration_ms"] / 1000
            self.ref = z["shape"]
            self.vertices = z["vertices"]
            self.offsets = z["offsets"]
            self.forbidden = {(int(i), int(j)) for i, j in z["forbidden"]}
        self.n = len(self.ids)
        self.m = len(self.u)
        if (
            self.n != self.meta["nodes"]
            or self.m != self.meta["directed_edges"]
            or (self.seconds <= 0).any()
            or (self.length <= 0).any()
        ):
            raise ValueError("Corrupt road network")
        self.reverse_order = np.argsort(self.v, kind="stable").astype("i")
        self.reverse_ptr = np.r_[0, np.bincount(self.v, minlength=self.n).cumsum()].astype("i")
        self.fastest = float(np.max(self.length / self.seconds))
        adjacency = csr_matrix(
            (np.ones(self.m, dtype=np.int8), self.v, self.ptr), shape=(self.n, self.n)
        )
        parts, components = connected_components(adjacency, directed=True, connection="strong")
        self.components = parts
        self.core = np.flatnonzero(components == np.bincount(components).argmax())
        self.tree = cKDTree(np.column_stack([self.lon[self.core] * COS_LAT, self.lat[self.core]]))

    def out(self, node: int) -> range:
        return range(int(self.ptr[node]), int(self.ptr[node + 1]))

    def incoming(self, node: int) -> np.ndarray:
        return self.reverse_order[self.reverse_ptr[node] : self.reverse_ptr[node + 1]]

    def snap(self, point: tuple[float, float], max_metres: float = 2000) -> tuple[int, float]:
        lon, lat = point
        if not -180 <= lon <= 180 or not -90 <= lat <= 90:
            raise ValueError("Expected longitude and latitude")
        _, idx = self.tree.query([lon * COS_LAT, lat])
        node = int(self.core[idx])
        dist = metres(lon, lat, self.lon[node], self.lat[node])
        if dist > max_metres:
            raise ValueError("Point is too far from a covered road junction")
        return node, dist

    def xy(self, node: int) -> tuple[float, float]:
        return float(self.lon[node]), float(self.lat[node])

    def coordinates(self, edge: int) -> np.ndarray:
        ref = int(self.ref[edge])
        i = abs(ref)
        xy = self.vertices[self.offsets[i - 1] : self.offsets[i]] / SCALE
        return xy if ref > 0 else xy[::-1]

    def labels(self, lon: float, lat: float, zoom: int) -> list[dict]:
        """Position close-zoom street names on relatively straight, long segments."""
        radius = 0.11 * 2 ** (12 - zoom)
        inside = (np.abs(self.lon - lon) < radius) & (np.abs(self.lat - lat) < radius * COS_LAT)
        candidates = np.flatnonzero(
            inside[self.u] & inside[self.v] & (self.street > 0) & (self.length >= 35)
        )
        priority = {
            "primary": 4,
            "motorway": 4,
            "trunk": 4,
            "secondary": 3,
            "tertiary": 2,
            "residential": 1,
        }
        output = []
        seen = set()

        def importance(e: int) -> float:
            k = int(self.u[e])
            ratio = math.hypot((self.lon[k] - lon) * COS_LAT, self.lat[k] - lat) / radius
            return (
                priority.get(self.kinds[self.category[e]], 0)
                + min(float(self.length[e]) / 180, 1)
                - ratio
            )

        for e in sorted(map(int, candidates), key=importance, reverse=True):
            if self.street[e] in seen:
                continue
            a, b = self.xy(self.u[e]), self.xy(self.v[e])
            if metres(*a, *b) < 0.96 * self.length[e]:
                continue
            name = self.name(e)
            if len(name) > 38:
                continue
            seen.add(self.street[e])
            output.append({"a": a, "b": b, "text": name, "class": self.kinds[self.category[e]]})
            if len(output) >= 300:
                break
        return output

    def name(self, edge: int) -> str:
        return (
            self.names[self.street[edge]]
            or self.kinds[self.category[edge]].replace("_", " ").title()
        )
