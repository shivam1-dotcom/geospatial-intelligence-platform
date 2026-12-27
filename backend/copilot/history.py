"""Grounded observations, comparisons, map selections and multi-step area briefs."""

from datetime import timedelta
from math import ceil

import numpy as np

from backend.copilot.base import TAXI_NOTE, Analysis, measure
from geomind.copilot.contracts import Bar, Chart, Decline, Intent, Layer, Result, Tool
from geomind.copilot.database import Unavailable
from geomind.copilot.queries import MAX_ROWS, Group, Question

CLOCK = "Local calendar in America/New_York. Counts include all covered quarters, including shorter days during daylight saving transitions."


def fetch(a: Analysis, group: Group, selection: list[int] | None = None) -> list[dict]:
    ids = selection if selection is not None else a.ids
    ctx = a.ctx
    if not ctx.first or not ctx.last:
        raise ValueError("Observation dates required")
    rows = a.sql(
        Question(
            group=group,
            dataset=a.version,
            zones=tuple(ids),
            start=ctx.first,
            stop=ctx.last + timedelta(days=1),
            limit=MAX_ROWS,
        )
    )
    n = (ctx.last - ctx.first).days + 1
    support = sum(r["days"] * r["locations"] for r in rows)
    if support != n * len(ids) or any(
        r["pickups"] is None or r["observed"] != r["expected"] for r in rows
    ):
        raise Unavailable("Incomplete zone-day coverage. I cannot give a reliable total.")
    return rows


def parts(rows: list[dict]) -> list[dict]:
    return [
        {
            **r,
            "part": "Weekend" if r["is_weekend"] else "Weekday",
            "daily": r["pickups"] / r["days"],
        }
        for r in rows
    ]


def week_summary(rows: list[dict], need_both: bool) -> str:
    if len(rows) < 2:
        if need_both:
            raise Decline(
                "Choose dates covering weekdays and weekends for this comparison.", clarify=True
            )
        return "This period covers only one day type."
    wd, we = rows
    delta = we["daily"] - wd["daily"]
    status = "higher" if delta > 0 else "lower"
    comparison = (
        f"Weekend volume was {abs(delta):,.1f} pickups per day {status}."
        if delta
        else "Both daily averages were equal."
    )
    return f"Weekdays averaged {wd['daily']:,.1f} pickups per day and weekends averaged {we['daily']:,.1f}. {comparison}"


def history_chart(rows: list[dict]) -> Chart:
    # Serialize every day in the table, aggregate to temporally adjacent chart bins only.
    span = ceil(len(rows) / 30)
    bars = []
    for i in range(0, len(rows), span):
        batch = rows[i : i + span]
        label = batch[0]["local_day"][5:]
        if len(batch) > 1:
            label += " to " + batch[-1]["local_day"][5:]
        bars.append(Bar(label=label, value=sum(r["pickups"] for r in batch) / len(batch)))
    return Chart(
        title="Recorded pickups by day" if span == 1 else "Daily averages by date range",
        unit="pickups/day",
        primary="Daily pickups",
        bars=bars,
    )


def observation(a: Analysis) -> Result:
    ctx = a.ctx
    a.taxi()
    if ctx.breakdown == "weekparts" and ctx.intent != Intent.REPORT:
        rows = parts(fetch(a, "weekparts"))
        if ctx.part:
            rows = [r for r in rows if r["part"].lower() == ctx.part]
            if not rows:
                raise Decline("That date range has no days of the requested type.")
            r = rows[0]
            message = f"{r['days']} {ctx.part} days accounted for {r['pickups']:,} pickups, an average of {r['daily']:,.1f} per day."
        else:
            message = week_summary(rows, True)
        chart = Chart(
            title="Average pickups per local day",
            unit="pickups/day",
            primary="Daily average",
            bars=[Bar(label=r["part"], value=r["daily"]) for r in rows],
        )
        return a.answer(
            "Pickup activity by day type",
            message,
            "observation",
            TAXI_NOTE,
            assumptions=(
                CLOCK,
                "Weekends are Saturday and Sunday. Daily means use the number of observed days in each group. No adjustment for holidays.",
            ),
            metrics=[measure(r["part"] + " total", r["pickups"], "pickups") for r in rows]
            + [measure("Days", sum(r["days"] for r in rows))],
            chart=chart,
            detail={"rows": rows},
        )
    report = ctx.intent == Intent.REPORT
    group = "total" if report else ctx.breakdown
    rows = fetch(a, group)
    zones = rows if group == "zones" else fetch(a, "zones")
    total = sum(r["pickups"] for r in rows)
    if sum(r["pickups"] for r in zones) != total:
        raise Unavailable("The geographic results do not reconcile with the aggregate.")
    days = zones[0]["days"]
    detail = {"rows": rows}
    a.geography()
    a.audit(
        Tool.STATS,
        {"days": days, "zone_count": len(zones), "group": group},
        "Verified total against the geographic breakdown",
    )
    layer = Layer(
        title="Recorded Yellow Taxi pickups",
        unit="pickups",
        marks=[a.mark(r["zone_id"], r["pickups"], r["borough"]) for r in zones],
    )
    leader = zones[0]
    metrics = [
        measure("Pickup total", total, "pickups"),
        measure("Daily mean", total / days, "pickups/day", 1),
        measure("Days", days),
    ]
    title = "Recorded pickups"
    message = f"{total:,} pickups over {days:,} local days averaged {total / days:,.1f} per day."
    assumptions = [
        CLOCK,
        "Absolute counts reflect zone boundaries, population and activity. They have no population or area adjustment.",
    ]
    if group in ("zones", "boroughs") or (group == "total" and len(zones) > 1 and not report):
        ranked = rows if group == "boroughs" else zones
        key = "borough" if group == "boroughs" else "name"
        unit = "borough" if group == "boroughs" else "zone"
        count = len(ranked) if ctx.intent == Intent.COMPARE and len(ranked) <= 30 else ctx.limit
        bars = [
            Bar(label=r[key], value=r["pickups"], zone_id=r.get("zone_id")) for r in ranked[:count]
        ]
        chart = Chart(
            title=f"Pickups by {unit}", unit="pickups", primary="Recorded pickups", bars=bars
        )
        if group != "total":
            title = f"Pickup volume by {unit}"
            first = ranked[0]
            message = f"{first[key]} recorded {first['pickups']:,} pickups."
            if len(ranked) > 1:
                second = ranked[1]
                message += f" {second[key]} recorded {second['pickups']:,}, a difference of {first['pickups'] - second['pickups']:,}."
            if len(ranked) > len(bars):
                message += f" The chart shows {len(bars)} of {len(ranked)}. The total covers the full selection."
        else:
            message += f" {leader['name']} led the selection with {leader['pickups']:,}."
        if group == "boroughs":
            assumptions.append(
                "Borough labels follow TLC. Newark Airport has its own EWR category."
            )
        if ctx.intent == Intent.COMPARE and 1 < len(ranked) <= 6 and days >= 7:
            paired = []
            for place in ranked:
                ids = (
                    [place["zone_id"]]
                    if key == "name"
                    else [r["zone_id"] for r in zones if r["borough"] == place["borough"]]
                )
                wd, we = parts(fetch(a, "weekparts", ids))
                if wd["pickups"] + we["pickups"] != place["pickups"]:
                    raise Unavailable("Calendar and area totals differ.")
                place["weekday"] = wd
                place["weekend"] = we
                paired.append(
                    Bar(
                        label=place[key],
                        zone_id=place.get("zone_id"),
                        value=wd["daily"],
                        secondary=we["daily"],
                    )
                )
            chart = Chart(
                title="Daily pickup volume by calendar",
                unit="pickups/day",
                primary="Weekday",
                secondary="Weekend",
                bars=paired,
            )
            assumptions.append(
                "Local Saturday and Sunday counts are divided by weekend days. Weekday averages include weekday holidays."
            )
            message += (
                " Per day, "
                + " and ".join(
                    f"{p[key]} averaged {p['weekday']['daily']:,.1f} on weekdays versus {p['weekend']['daily']:,.1f} on weekends"
                    for p in ranked[:2]
                )
                + "."
            )
    else:
        daily = rows if group == "days" else fetch(a, "days")
        chart = history_chart(daily)
        detail["daily"] = daily
        peak = max(daily, key=lambda r: r["pickups"])
        if days > 1:
            message += f" The highest daily total was {peak['pickups']:,} on {peak['local_day']}."
        if report:
            title = "Neighbourhood mobility brief"
            by_part = parts(fetch(a, "weekparts"))
            a.audit(
                Tool.COMPARE,
                {"groups": ["weekday", "weekend"]},
                f"{len(by_part)} observed day types",
            )
            detail["weekparts"] = by_part
            detail["zones"] = zones
            take = min(5, len(zones))
            message += " " + week_summary(by_part, False)
            concentration = sum(r["pickups"] for r in zones[:take]) / total if total else None
            if len(zones) > take and concentration is not None:
                message += (
                    f" The {take} busiest zones accounted for {concentration:.1%} of pickups."
                )
            detail["sections"] = [
                {
                    "title": "Scope",
                    "text": f"{a.scope} · {days} local days · {len(zones)} taxi zones",
                },
                {"title": "Recorded activity", "text": message},
                {
                    "title": "Interpretation",
                    "text": TAXI_NOTE
                    + " Average day types mix calendar effects, weather and holidays. The comparison cannot isolate a cause.",
                },
            ]
    return a.answer(
        title,
        message,
        "observation",
        TAXI_NOTE,
        assumptions=tuple(assumptions),
        metrics=metrics,
        chart=chart,
        layer=layer,
        detail=detail,
    )


def spatial(a: Analysis) -> Result:
    ctx = a.ctx
    a.geography()
    by_point = bool(ctx.area.points)
    point = ctx.area.points[0] if by_point else tuple(a.data.anchors[a.data.lookup[a.ids[0]]])
    candidates = tuple(k for k in a.data.ids if by_point or k != a.ids[0])
    if not candidates:
        raise Decline("There are no other zones in this release.")
    covers = ctx.spatial == "contains"
    rows = a.sql(
        Question(
            group=ctx.spatial,
            dataset=a.version,
            zones=candidates,
            point=point,
            radius_m=ctx.radius_m,
            limit=MAX_ROWS if covers else ctx.limit,
        )
    )
    a.period = "TLC zone geography in the mobility snapshot"
    marks = [a.mark(r["zone_id"], r["distance_m"], r["borough"]) for r in rows]
    title = "Containing taxi zones" if covers else "Nearest zone anchors"
    if rows:
        top = rows[0]
        if covers:
            message = (
                "Covered by " + ", ".join(f"{r['name']} (zone {r['zone_id']})" for r in rows) + "."
            )
        else:
            message = f"The closest matching anchor is {top['name']} (zone {top['zone_id']}), {top['distance_m']:,.1f} m from the reference."
        chart = Chart(
            title="Straight-line anchor distance",
            primary="Geodesic distance",
            unit="m",
            bars=[
                Bar(label=r["name"], value=r["distance_m"], zone_id=r["zone_id"]) for r in rows[:30]
            ],
        )
    else:
        message = (
            "No study polygon covers this point."
            if covers
            else "No study anchor matches this search radius."
        )
        chart = None
    notes = [
        "Ellipsoidal distance to interior zone anchors. An anchor is a proxy location.",
        "Boundary points may match multiple polygons."
        if covers
        else "Results are sorted by metres and then by zone ID.",
    ]
    if not by_point:
        notes.append("The reference zone is excluded from nearby results.")
    if not a.data.precise:
        notes.append("This local release uses simplified display geometry.")
    if ctx.radius_m is not None:
        notes.append(f"Search radius {ctx.radius_m:,.1f} m.")
    return a.answer(
        title,
        message,
        "analysis",
        "Straight-line distance does not estimate a street route or arrival time.",
        assumptions=tuple(notes),
        metrics=[measure("Returned", len(rows), "zones")],
        chart=chart,
        layer=Layer(title=title, unit="m", marks=marks),
        detail={"rows": rows, "reference": list(point)},
    )


def hotspots(a: Analysis) -> Result:
    a.taxi()
    a.geography()
    m = a.data.meta["spatial"]["knn"]
    cold = a.ctx.cold
    sign = -1 if cold else 1
    label = "cold spots" if cold else "hotspots"
    rows = [
        {k: z[k] for k in ("zone_id", "name", "borough", "pickups", "gi_z", "gi_q")}
        for zid in a.ids
        if (z := a.svc.geo.index[zid])["gi_q"] <= 0.05
        and z["gi_z"] is not None
        and sign * z["gi_z"] > 0
    ]
    rows.sort(key=lambda r: (-sign * r["gi_z"], r["zone_id"]))
    title = "Demand " + label
    message = f"{len(rows)} of {len(a.ids)} zones met the {label[:-1]} rule."
    if rows:
        r = rows[0]
        message += f" {r['name']} had the strongest score in the selection (Gi* z {r['gi_z']:.2f}, adjusted p {r['gi_q']:.4f})."
    chart = (
        Chart(
            title="Strongest spatial scores",
            unit="z",
            primary="Gi* z",
            bars=[
                Bar(label=r["name"], value=r["gi_z"], zone_id=r["zone_id"])
                for r in rows[: a.ctx.limit]
            ],
        )
        if rows
        else None
    )
    if any(not np.isfinite(r["gi_z"]) for r in rows):
        raise Unavailable("A spatial score could not be verified.")
    return a.answer(
        title,
        message,
        "analysis",
        "Exploratory spatial tests depend on zone boundaries, neighbourhood choice and the permutation null. They do not forecast future activity.",
        assumptions=(
            "Gi* uses log(1 + pickups), each zone and its five nearest zone anchors.",
            f"Two-sided random labelling with {m['permutations']} permutations. Benjamini–Hochberg adjusted p ≤ 0.05 with a {'negative' if cold else 'positive'} score.",
            "The selection filters citywide results after testing. Neighbours outside it still count.",
        ),
        metrics=[
            measure("Qualifying", len(rows), "zones"),
            measure("Examined", len(a.ids), "zones"),
        ],
        layer=Layer(
            title=title,
            unit="Gi* z",
            marks=[a.mark(r["zone_id"], r["gi_z"], f"Adjusted p {r['gi_q']:.4f}") for r in rows],
        ),
        chart=chart,
        detail={"rows": rows, "permutations": m["permutations"]},
    )
