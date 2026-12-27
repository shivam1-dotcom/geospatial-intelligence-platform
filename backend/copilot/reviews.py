"""Review historical pickups without interpreting a flag as an incident label."""

import numpy as np

from backend.copilot.base import PROJECT, Analysis, measure
from geomind.anomalies.investigate import reading
from geomind.anomalies.release import LABEL
from geomind.copilot.contracts import Bar, Chart, Layer, Result, Tool
from geomind.copilot.database import Unavailable


def reviews(a: Analysis) -> Result:
    c = a.ctx
    if not c.first or not c.last:
        raise ValueError("A review period is required")
    name = "june" if c.first.month == 6 else "july"
    layer = a.svc.review_layers().get(name)
    if not layer or not layer.start <= c.first <= c.last <= layer.last:
        raise Unavailable("The review release does not cover this period.")
    rule, method = layer.rule(None)
    columns = np.array([layer.column(str(z)) for z in a.ids])
    first = (c.first - layer.start).days * layer.daily
    stop = ((c.last - layer.start).days + 1) * layer.daily
    selected = method.direction[first:stop, columns]
    hit = selected != 0 if c.direction == "both" else selected == (1 if c.direction == "up" else -1)
    up = ((selected > 0) & hit).sum(axis=0)
    down = ((selected < 0) & hit).sum(axis=0)
    counts = (up + down).astype(int)
    total = int(counts.sum())
    items = []
    t, j = np.nonzero(hit)
    if total:
        t += first
        j = columns[j]
        order = np.lexsort(
            (j, t, -abs(layer.observed[t, j] - method.reference[t, j]), method.tail[t, j])
        )
        items = [reading(layer, method, int(t[k]), int(j[k])) for k in order[: c.limit]]
    ranked = sorted(
        [
            dict(
                zone_id=z,
                name=a.svc.geo.index[z]["name"],
                count=int(counts[k]),
                up=int(up[k]),
                down=int(down[k]),
            )
            for k, z in enumerate(a.ids)
        ],
        key=lambda r: (-r["count"], r["zone_id"]),
    )
    active = int((counts > 0).sum())
    a.geography()
    a.cite(
        layer.source,
        a.data.meta["source_url"],
        f"{layer.start} through {layer.last}",
        "Yellow Taxi zones",
        layer.release,
    )
    a.cite(
        "GeoMind retrospective detector study",
        PROJECT + "docs/ANOMALIES.md",
        a.period,
        a.scope,
        layer.model or layer.release,
    )
    a.audit(
        Tool.REVIEWS,
        {
            "method": rule,
            "direction": c.direction,
            "first": str(c.first),
            "last": str(c.last),
            "zone_ids": a.ids,
            "release": layer.release,
        },
        f"Examined {hit.size:,} quarter-hours by zone",
    )
    direction = {"both": "", "up": " upward", "down": " downward"}[c.direction]
    message = f"{LABEL[rule]} flagged {total:,}{direction} zone-quarters across {active} zones."
    if total:
        message += f" {ranked[0]['name']} had the most, with {ranked[0]['count']:,}."
    chart = (
        Chart(
            title="Zones with the most reviews",
            primary="Increases",
            secondary="Decreases",
            unit="quarters",
            bars=[
                Bar(label=r["name"], value=r["up"], secondary=r["down"], zone_id=r["zone_id"])
                for r in ranked[: min(c.limit, active)]
            ],
        )
        if total
        else None
    )
    return a.answer(
        "Pickup anomaly review",
        message,
        "analysis",
        "Flags are prompts for investigation. Contiguous quarters may belong to the same episode. There are no verified incident labels.",
        model=f"{LABEL[rule]} · {layer.model or layer.release}",
        assumptions=(
            method.comparison,
            layer.notice,
            "Each cell is one closed 15-minute interval in one zone. Inspection uses observed counts. June and July use different default detectors.",
        ),
        metrics=[
            measure("Flagged", total, "quarters"),
            measure("Higher", float(up.sum()), "quarters"),
            measure("Lower", float(down.sum()), "quarters"),
            measure("Examined", hit.size, "cells"),
        ],
        chart=chart,
        layer=Layer(
            title="Flagged quarters",
            unit="quarters",
            marks=[
                a.mark(r["zone_id"], r["count"], f"Up {r['up']} · Down {r['down']}") for r in ranked
            ],
        ),
        detail={
            "method": rule,
            "items": items,
            "rows": ranked,
            "daily": hit.reshape(-1, layer.daily, len(a.ids)).sum(axis=(1, 2)).tolist(),
        },
    )
