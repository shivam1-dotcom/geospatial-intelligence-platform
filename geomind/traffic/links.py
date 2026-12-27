"""Clean NYC DOT geometry and screen link consistency without using future measurements."""

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from itertools import accumulate, pairwise

import numpy as np

from geomind.transport.network import metres

Point = tuple[float, float]
MPH_TO_MPS = 0.44704
MIN_COVERAGE = 0.70
LOW_RATIO = 0.7
HIGH_RATIO = 1.35
MAX_STEP = 2500


def decode(encoded: str) -> list[Point]:
    """Decode signed deltas in latitude/longitude order to WGS84 longitude first."""
    values = []
    value = shift = 0
    for ch in encoded:
        block = ord(ch) - 63
        if block < 0 or block >= 64 or shift > 30:
            raise ValueError("Invalid polyline symbol")
        value += (block & 31) << shift
        shift += 5
        if block < 32:
            values.append(-(value >> 1) - 1 if value & 1 else value >> 1)
            shift = value = 0
    if shift or len(values) < 4 or len(values) % 2:
        raise ValueError("Truncated polyline")
    xs = accumulate(values[1::2])
    ys = accumulate(values[0::2])
    return [(x / 1e5, y / 1e5) for x, y in zip(xs, ys, strict=True)]


def shape(text: str) -> tuple[list[Point], float]:
    pts = decode(text)
    if any(not (-74.30 <= x <= -73.65 and 40.46 <= y <= 40.96) for x, y in pts):
        raise ValueError("Outside NYC region")
    lengths = [metres(*a, *b) for a, b in pairwise(pts)]
    if max(lengths) > MAX_STEP or not 100 <= sum(lengths) <= 18000:
        raise ValueError("Implausible geometry length")
    return pts, sum(lengths)


def normalize(text: str) -> str:
    """Two source serializations add 6 or 8 backslashes before a pipe. Keep real symbols."""
    return re.sub(r"\\{8}(?=\|)|\\{6}(?=\|)", "", text)


def anchors_match(text: str, points: list[Point]) -> bool:
    """Independently check the parseable, plausible part of DOT's plain point list."""
    anchors: set[Point] = set()
    for item in text.split():
        try:
            y, x = map(float, item.split(","))
        except ValueError:
            continue
        if -74.30 <= x <= -73.65 and 40.46 <= y <= 40.96:
            anchors.add((x, y))
    hits = sum(any(metres(*a, *p) <= 3 for p in points) for a in anchors)
    return hits >= 2 and hits >= 0.8 * len(anchors)


def catalog(rows: Iterable[dict]) -> tuple[dict[int, dict], dict]:
    first: dict[int, dict] = {}
    failures: dict[int, str] = {}
    seen: set[int] = set()
    original: dict[int, set[str]] = defaultdict(set)
    fixed: set[int] = set()
    for row in rows:
        key = int(row["link_id"])
        seen.add(key)
        encoded = row["encoded_poly_line"]
        original[key].add(encoded)
        norm = normalize(encoded)
        if norm != encoded:
            fixed.add(key)
        try:
            pts, length = shape(norm)
            if not anchors_match(row["link_points"], pts):
                raise ValueError("Insufficient coordinate agreement")
        except ValueError as exc:
            failures[key] = str(exc)
            continue
        info = {
            "id": key,
            "name": row["link_name"],
            "borough": row["borough"],
            "metres": round(length, 1),
            "geometry": {"type": "LineString", "coordinates": pts},
            "raw": row["link_points"],
        }
        if key in first and first[key] != info:
            failures[key] = "Multiple definitions"
        first[key] = info
    for key in fixed:
        if len(original[key]) < 2 or len({normalize(code) for code in original[key]}) != 1:
            failures[key] = "Unconfirmed escape repair"
    for key in failures:
        first.pop(key, None)
    return first, {
        "links": len(seen),
        "valid_lines": len(first),
        "escape_variants": len(fixed),
        "repaired_and_valid": len(fixed & first.keys()),
        "excluded": dict(Counter(failures.values())),
    }


def select(
    info: dict[int, dict], ids: list[int], speed: np.ndarray, travel: np.ndarray, train_end: int
) -> tuple[list[int], list[dict]]:
    """Freeze eligibility using only observed paired values and initial metadata from May."""
    if (
        speed.shape != travel.shape
        or speed.shape[1] != len(ids)
        or not 1 <= train_end <= len(speed)
    ):
        raise ValueError("Incompatible measurements or training cutoff")
    used = []
    audit = []
    for j, key in enumerate(ids):
        x = speed[:train_end, j]
        y = travel[:train_end, j]
        valid = np.isfinite(x) & np.isfinite(y) & (x > 0) & (y > 0)
        coverage = float(valid.mean())
        ratio = None
        length = None
        if valid.any():
            length = float(np.median(x[valid].astype(float) * y[valid] * MPH_TO_MPS))
        if length and key in info:
            ratio = info[key]["metres"] / length
        problem = "accepted"
        if key not in info:
            problem = "missing_or_invalid_geometry"
        elif coverage < MIN_COVERAGE:
            problem = "sparse"
        elif ratio is None or not LOW_RATIO <= ratio <= HIGH_RATIO:
            problem = "inconsistent_distance"
        elif float(np.std(x[valid])) < 0.1:
            problem = "near_constant"
        else:
            used.append(j)
        audit.append(
            {
                "link_id": key,
                "train_coverage": round(coverage, 5),
                "implied_metres": None if length is None else round(length, 2),
                "geometry_to_implied": None if ratio is None else round(ratio, 5),
                "decision": problem,
            }
        )
    return used, audit


def proximity(links: list[dict], radius: float = 600.0, neighbors: int = 4) -> np.ndarray:
    """Symmetric proximity before normalization. No inferred direction from polyline order."""
    n = len(links)
    w = np.zeros((n, n))
    for i, a in enumerate(links):
        for j, b in enumerate(links[:i]):
            x = a["geometry"]["coordinates"]
            y = b["geometry"]["coordinates"]
            d = min(metres(*s, *t) for s in (x[0], x[-1]) for t in (y[0], y[-1]))
            if d <= radius:
                w[i, j] = w[j, i] = math.exp(-d / 350)
    for row in w:
        row[np.argsort(-row, kind="stable")[neighbors:]] = 0
    w = np.maximum(w, w.T)
    total = w.sum(axis=1, keepdims=True)
    return (w / np.where(total > 0, total, 1)).astype("f")
