"""Trace one review back to its recorded value, historical support and comparison rules."""

from datetime import date
from math import isfinite, log10
from typing import Literal

import numpy as np

from geomind.anomalies.quality import LABELS, Quality
from geomind.anomalies.release import LABEL, Layer, Method

Kind = Literal["reviews", "up", "down", "quality"]
Order = Literal["rare", "change", "first", "latest"]


def number(x: float, digits: int = 3) -> float | None:
    # Web JSON exports canonicalize signed zeros, including log10(1).
    return (round(float(x), digits) or 0.0) if isfinite(x) else None


def rarity(tail: float) -> float | None:
    if not isfinite(tail):
        return None
    return number(min(100, -log10(tail) * 100 / 3), 2)


def reading(layer: Layer, m: Method, i: int, j: int) -> dict:
    x = float(layer.observed[i, j])
    ref = float(m.reference[i, j])
    tail = float(m.tail[i, j]) / m.denominator
    q = Quality(int(layer.quality[i, j]))
    return {
        "index": i,
        "time": layer.stamp(i),
        "site": layer.sites[j]["id"],
        "observed": number(x),
        "reference": number(ref),
        "delta": number(x - ref),
        "direction": int(m.direction[i, j]),
        "tail": number(tail, 10),
        "severity": rarity(tail),
        "support": m.history_size(i, j),
        "quality": q.name.lower(),
        "status": LABELS[q],
    }


def queue(
    layer: Layer,
    method: str | None = None,
    kind: Kind = "reviews",
    site: str | None = None,
    start: date | None = None,
    end: date | None = None,
    order: Order = "rare",
    offset: int = 0,
    limit: int = 12,
) -> dict:
    """Inclusive local dates. Return the review counts before filtering by direction."""
    code, m = layer.rule(method)
    start, end = start or layer.start, end or layer.last
    if not layer.start <= start <= end <= layer.last:
        raise ValueError(f"Use ordered dates from {layer.start} through {layer.last}")
    if not 1 <= limit <= 200 or offset < 0:
        raise ValueError("Use a page size between 1 and 200 and a nonnegative offset")
    first = (start - layer.start).days * layer.daily
    stop = ((end - layer.start).days + 1) * layer.daily
    column = layer.column(site) if site is not None else 0
    subset = (slice(first, stop), slice(column, column + 1 if site is not None else None))
    decisions = m.direction[subset]
    unknown = layer.quality[subset] != int(Quality.OK)
    up = int(np.count_nonzero(decisions > 0))
    down = int(np.count_nonzero(decisions < 0))
    if kind == "quality":
        match = unknown
    elif kind == "reviews":
        match = decisions != 0
    elif kind in ("up", "down"):
        match = decisions == (1 if kind == "up" else -1)
    else:
        raise ValueError("Unknown review kind")
    row, col = np.nonzero(match)
    row += first
    col += column
    if order not in ("rare", "change", "first", "latest"):
        raise ValueError("Unknown review sort order")
    if order in ("first", "latest") or kind == "quality":
        idx = np.lexsort((col, row if order == "first" else -row))
    else:
        tail = m.tail[row, col]
        delta = -abs(layer.observed[row, col] - m.reference[row, col])
        keys = (delta, tail) if order == "rare" else (tail, delta)
        idx = np.lexsort((col, row, *keys))
    rows = [reading(layer, m, int(row[k]), int(col[k])) for k in idx[offset : offset + limit]]
    locations, at, counts = np.unique(col[idx], return_index=True, return_counts=True)
    by_site = [
        {"site": layer.sites[j]["id"], "count": int(n), "index": int(row[idx[k]])}
        for j, k, n in zip(locations, at, counts, strict=True)
    ]
    return {
        "release": layer.release,
        "layer": layer.key,
        "method": code,
        "start": str(start),
        "end": str(end),
        "site": site,
        "unit": layer.unit,
        "kind": kind,
        "order": "latest" if kind == "quality" and order != "first" else order,
        "offset": offset,
        "total": len(row),
        "items": rows,
        "by_site": by_site,
        "by_day": match.reshape(-1, layer.daily, match.shape[1]).sum(axis=(1, 2)).tolist(),
        "counts": {
            "cells": int(decisions.size),
            "up": up,
            "down": down,
            "reviews": up + down,
            "quality": int(unknown.sum()),
        },
    }


def evidence(layer: Layer, i: int, j: int) -> dict:
    data = layer.evidence
    if layer.key == "june":
        slot = data["key"][i]
        return {
            "mean": number(data["mean"][slot, j]),
            "scale": number(data["sd"][slot, j]),
            "median": number(data["median"][slot, j]),
            "mad": number(data["mad"][slot, j]),
            "seasonal_n": int(data["support"][slot]),
            "z": number(data["z"][i, j]),
            "cusum": number(data["cusum"][i, j]),
            "neighbors": [
                {"site": layer.sites[k]["id"], "observed": number(layer.observed[i, k])}
                for k in data["neighbor_index"][j]
            ],
        }
    return {
        key: number(data[key][i, j])
        for key in ("forecast", "lower", "upper", "samples", "speed", "z", "hours", "trace")
        if key in data
    }


def detail(layer: Layer, index: int, site: str, method: str | None = None) -> dict:
    code, m = layer.rule(method)
    layer.stamp(index)
    j = layer.column(site)
    size = layer.daily if layer.daily > 1 else 31
    first = (
        (index // layer.daily) * layer.daily
        if layer.daily > 1
        else max(0, min(index - 15, len(layer.observed) - size))
    )
    history = [
        reading(layer, m, i, j) for i in range(first, min(first + size, len(layer.observed)))
    ]
    # This is a retrospective display. Later same-day points never enter the earlier scores.
    peers = [reading(layer, m, index, k) for k in range(len(layer.sites))]
    comparisons = [
        {"id": name, "name": LABEL[name], "cutoff": other.cutoff, **reading(layer, other, index, j)}
        for name, other in layer.methods.items()
    ]
    return {
        "layer": layer.key,
        "release": layer.release,
        "method": code,
        "selected": peers[j],
        "evidence": evidence(layer, index, j),
        "comparisons": comparisons,
        "history": history,
        "peers": peers,
        "unit": layer.unit,
        "source": layer.source,
        "comparison": m.comparison,
        "notice": layer.notice,
        "interval": layer.interval,
        "cutoff": m.cutoff,
        "model": layer.model,
        "accessible_at": "After the recorded interval closes and source data arrive",
        "confidence": "Historical upper-tail rank with ties included. Support counts earlier comparisons. No confirmed incident labels.",
    }
