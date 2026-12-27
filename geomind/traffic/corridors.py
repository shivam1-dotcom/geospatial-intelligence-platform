"""Conservative corridor crosswalk for historical slowdown scenarios on OSM arcs."""

import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from geomind.io import checksum, fingerprint, read_json, staged, write_json
from geomind.traffic.replay import Replay
from geomind.transport.network import Network
from geomind.transport.search import Costs, PathResult

CORRIDORS = {
    "SIE": "Staten Island Expressway",
    "CVE": "Clearview Expressway",
    "VWE": "Van Wyck Expressway",
    "LIE": "Long Island Expressway",
    "BE": "Bruckner Expressway",
    "FDR": "FDR Drive",
    "BRP": "Bronx River Parkway",
    "HRP": "Hutchinson River Parkway",
    "GOW": "Gowanus Expressway",
    "CBE": "Cross Bronx Expressway",
    "BQE": "Brooklyn-Queens Expressway",
    "CIP": "Cross Island Parkway",
    "BELT PKWY": "Belt Parkway",
    "LAURELTON PKWY": "Laurelton Parkway",
    "MDE": "Major Deegan Expressway",
}
AXIS = {"N": (0, 1), "S": (0, -1), "W": (-1, 0), "E": (1, 0)}
MAX_GAP = 25.0
MIN_PROGRESS = 0.8
MIN_AXIS = 0.40
FACTOR_CAP = 4.0
CAVEAT = "Historical DOT corridor slowdown applied to matching OSM main carriageways. Unmatched edges retain class speeds. This is a static scenario, without live navigation or verified edge-level times."


def parse_label(label: str) -> tuple[str, str] | None:
    """Restrict to exact, reviewed road names. Exclude multi-corridor junction labels."""
    text = label.strip().upper()
    match = re.match(r"^([A-Z]+(?: PKWY)?) ([NSEW])B? (?!-)", text)
    if not match or match[1] not in CORRIDORS:
        return None
    return CORRIDORS[match[1]], match[2]


def orient(xy: np.ndarray, heading: str) -> np.ndarray | None:
    vec = xy[-1] - xy[0]
    along = float(vec @ AXIS[heading])
    length = float(np.linalg.norm(np.diff(xy, axis=0), axis=1).sum())
    if not length or abs(along) / length < MIN_AXIS:
        return None
    return xy if along > 0 else xy[::-1]


def compare(line, roads: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Screen projected arcs with seven along-edge probes and a directional progress test."""
    import shapely

    length = shapely.length(roads)
    probes = shapely.line_interpolate_point(
        roads[:, None], np.linspace(0.03, 0.97, 7), normalized=True
    )
    gap = shapely.distance(probes, line)
    stations = shapely.line_locate_point(line, probes)
    progress = (stations[:, -1] - stations[:, 0]) / np.maximum(0.94 * length, 0.01)
    good = (
        (gap.max(axis=1) <= MAX_GAP)
        & (progress >= MIN_PROGRESS)
        & (progress <= 1.30)
        & (np.diff(stations, axis=1).min(axis=1) >= -0.5)
        & (length >= 10)
    )
    return good, gap.max(axis=1), progress


def build(streets: Path, traffic: Path) -> dict:
    import shapely
    from pyproj import Transformer

    net = Network(streets)
    replay = Replay(traffic)
    tr = Transformer.from_crs(4326, 32618, always_xy=True)

    def project(points: np.ndarray) -> np.ndarray:
        return np.column_stack(tr.transform(points[:, 0], points[:, 1]))

    classes = [net.kinds.index(k) for k in ["motorway", "trunk"] if k in net.kinds]
    named = defaultdict(list)
    for e in np.flatnonzero(np.isin(net.category, classes)):
        named[net.name(int(e))].append(int(e))
    audit = []
    proposals: dict[int, list[tuple[int, float, float]]] = defaultdict(list)
    for j, link in enumerate(replay.links):
        record = {"link": link["id"], "label": link["name"], "decision": "unsupported_name"}
        audit.append(record)
        pair = parse_label(link["name"])
        if pair is None:
            continue
        road, heading = pair
        record.update({"street": road, "heading": heading})
        coords = project(np.array(link["geometry"]["coordinates"]))
        xy = orient(coords, heading)
        if xy is None:
            record.update({"decision": "ambiguous_direction"})
            continue
        record.update({"reversed": bool(np.array_equal(coords[0], xy[-1]))})
        line = shapely.LineString(xy)
        ids = named[road]
        if not ids:
            record["decision"] = "unmatched_name"
            continue
        arcs = np.array([shapely.LineString(project(net.coordinates(e))) for e in ids])
        good, gaps, progress = compare(line, arcs)
        record["decision"] = "no_agreement"
        for i in np.flatnonzero(good):
            proposals[ids[i]].append((j, float(gaps[i]), float(progress[i])))
    # Even a close second candidate can come from a different monitoring definition.
    keep = [(e, *group[0]) for e, group in sorted(proposals.items()) if len(group) == 1]
    if not keep:
        raise ValueError("No defensible road matches")
    edge = np.array([r[0] for r in keep], dtype="i4")
    source = np.array([r[1] for r in keep], dtype="i4")
    for j in np.unique(source):
        group = edge[source == j]
        audit[j].update(
            {
                "decision": "associated",
                "arcs": len(group),
                "metres": round(float(net.length[group].sum()), 1),
            }
        )
    file = streets / "corridors.npz"
    with staged(file) as tmp:
        np.savez_compressed(
            tmp,
            edges=edge,
            source=source,
            maximum_gap=np.array([r[2] for r in keep], dtype="f"),
            progress=np.array([r[3] for r in keep], dtype="f"),
        )
    info = {
        "network": net.meta["id"],
        "traffic": replay.meta["id"],
        "sha256": checksum(file),
        "audit": audit,
        "status": dict(Counter(row["decision"] for row in audit)),
        "arcs": len(edge),
        "ambiguous_arcs": len(proposals) - len(edge),
        "metres": round(float(net.length[edge].sum()), 1),
        "attribution": net.meta["attribution"],
        "license": net.meta["license"],
        "credit": replay.meta["credit"],
        "notice": CAVEAT,
        "projected_epsg": 32618,
        "max_gap_m": MAX_GAP,
        "min_progress": MIN_PROGRESS,
        "min_orientation": MIN_AXIS,
        "factor_cap": FACTOR_CAP,
    }
    info["id"] = fingerprint(info)
    write_json(streets / "corridors.json", info)
    return info


class Adjustment:
    """Costs and per-edge provenance for one departure, independent of other requests."""

    def __init__(
        self,
        net: Network,
        base: Costs,
        edges: np.ndarray,
        source: np.ndarray,
        slow: np.ndarray,
        sensor_ids: np.ndarray,
    ):
        if base.metric != "time":
            raise ValueError("Choose fastest time for a historical slowdown")
        self.net = net
        self.source = np.full(net.m, -1, dtype="i4")
        usable = np.isfinite(slow[source])
        self.source[edges[usable]] = sensor_ids[source[usable]]
        self.base = base
        seconds = base.seconds.copy()
        seconds[edges[usable]] *= np.clip(slow[source[usable]], 1, FACTOR_CAP)
        self.cost = Costs(seconds, seconds, "time")

    def coverage(self, route: PathResult) -> dict:
        edges = list(route.edges)
        sensors = self.source[edges]
        observed = sensors >= 0
        length = self.net.length[edges]
        return {
            "covered_fraction": round(float(length[observed].sum() / length.sum()), 5)
            if length.sum()
            else 0.0,
            "matched_metres": round(float(length[observed].sum()), 2),
            "sensors": np.unique(sensors[observed]).tolist(),
            "unmonitored_seconds": round(float(self.cost.seconds[edges][~observed].sum()), 3),
            "same_path_base_seconds": round(float(self.base.seconds[edges].sum()), 3),
            "same_path_adjusted_seconds": round(float(self.cost.seconds[edges].sum()), 3),
        }

    def relative_to(self, route: PathResult, original: dict) -> dict:
        """Tie of two fixed choices under a common multiplier on all unmonitored time."""
        details = self.coverage(route)
        margin = original["same_path_adjusted_seconds"] - details["same_path_adjusted_seconds"]
        extra = details["unmonitored_seconds"] - original["unmonitored_seconds"]
        details["unmonitored_tie_multiplier"] = (
            round(1 + margin / extra, 4) if margin > 0 and extra > 0 else None
        )
        return details


class Crosswalk:
    def __init__(self, streets: Path, traffic: Path, net: Network):
        meta = read_json(streets / "corridors.json")
        self.replay = Replay(traffic)
        self.net = net
        if (
            meta["id"] != fingerprint({k: v for k, v in meta.items() if k != "id"})
            or meta["network"] != net.meta["id"]
            or meta["traffic"] != self.replay.meta["id"]
            or checksum(streets / "corridors.npz") != meta["sha256"]
        ):
            raise ValueError("Incompatible sensor and street databases")
        self.id = meta["id"]
        with np.load(streets / "corridors.npz", allow_pickle=False) as data:
            self.edges = data["edges"]
            self.source = data["source"]
        self.sensor_ids = np.array([s["id"] for s in self.replay.links])

    def adjust(self, base: Costs, t: int) -> tuple[Adjustment, dict]:
        if not 0 <= t < self.replay.meta["steps"]:
            raise ValueError("Time outside DOT replay")
        factors = self.replay.reference / self.replay.arrays["speed"][t]
        change = Adjustment(self.net, base, self.edges, self.source, factors, self.sensor_ids)
        observed = self.replay.snapshot(t)
        return change, {
            "id": self.id,
            "interval": t,
            "observed_from": observed["issue"],
            "departure": observed["end"],
            "notice": CAVEAT,
            "credit": self.replay.meta["credit"],
            "factor_cap": FACTOR_CAP,
            "observed_arcs": int((change.source >= 0).sum()),
        }
