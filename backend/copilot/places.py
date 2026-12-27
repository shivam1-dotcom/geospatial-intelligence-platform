"""Drive estimates, site ranking and access under declared spatial support."""

from collections import defaultdict

import numpy as np

from backend.copilot.base import NYC, OSM_URL, PROJECT, Analysis, measure
from geomind.copilot.contracts import Bar, Chart, Decline, Layer, Mark, Result, Tool
from geomind.copilot.database import Unavailable
from geomind.io import read_json
from geomind.sites.contracts import Screen
from geomind.sites.types import PROFILES
from geomind.transport.contracts import Directions, Scenario
from geomind.transport.search import NoPath

ACS = "ACS five-year 2018–2022"
PLUTO = "https://data.cityofnewyork.us/d/64uk-42ks"


def route(a: Analysis) -> Result:
    c = a.ctx
    if c.area.points:
        start, end = c.area.points
        labels = ["Origin", "Destination"]
    else:
        a.geography()
        start, end = [tuple(a.data.anchors[a.data.lookup[k]]) for k in c.area.ids]
        labels = [a.svc.geo.index[k]["name"] for k in c.area.ids]
    request = Directions(
        count=1,
        traffic_interval=None,
        start=start,
        end=end,
        scenario=Scenario(metric=c.route_metric, avoid_motorways=c.avoid_motorways),
    )
    try:
        result = a.svc.streets.execute(request)
    except NoPath:
        raise Decline(
            "There is no permitted path between these junctions in the study graph."
        ) from None
    except ValueError as exc:
        if "too far" in str(exc):
            raise Decline(
                "One endpoint is outside road coverage. Choose points near mapped junctions within NYC."
            ) from None
        raise
    result.pop("ms")
    best = result["routes"][0]
    if not best["geometry"]:
        raise Decline(
            "Both endpoints resolve to the same junction. Choose more widely separated points.",
            clarify=True,
        )
    minutes = best["seconds"] / 60
    km = best["metres"] / 1000
    method = "shortest" if c.route_metric == "distance" else "fastest modeled"
    steps: dict[str, float] = defaultdict(float)
    for segment in best["steps"]:
        steps[segment["class"]] += segment["seconds"] / 60
    a.period = result["as_of"]
    a.cite(
        "© OpenStreetMap contributors",
        OSM_URL,
        a.period,
        "New York study road graph",
        result["network"],
    )
    a.audit(
        Tool.ROUTE,
        request.model_dump(mode="json", exclude_none=True),
        f"{best['algorithm']} · {best['edges']} directed edges",
    )
    snap = [result[k]["offset_m"] for k in ("start", "end")]
    return a.answer(
        "Driving time and path",
        f"The {method} path from {labels[0]} to {labels[1]} takes an estimated {minutes:,.1f} minutes over {km:,.2f} km. The endpoints snap {snap[0]:,.0f} m and {snap[1]:,.0f} m to road junctions.",
        "simulation",
        result["notice"],
        assumptions=(
            "Road-class speeds on a directed graph with supported turn restrictions. No current traffic or access legs.",
            "Named zones use internal anchors. A path does not identify a building entrance.",
            f"Motorways {'excluded' if c.avoid_motorways else 'allowed'}.",
        ),
        model=f"{best['algorithm']} · {result['network']}",
        metrics=[
            measure("Drive time", minutes, "min", 1),
            measure("Road length", km, "km", 2),
            measure("Road arcs", best["edges"]),
        ],
        layer=Layer(
            title="Modeled drive",
            unit="m offset",
            marks=[
                Mark(id=k, label=labels[i], point=result[k]["point"], value=snap[i])
                for i, k in enumerate(("start", "end"))
            ],
            line=best["geometry"]["coordinates"],
            credit=result["attribution"],
        ),
        chart=Chart(
            title="Minutes by road class",
            primary="Drive time",
            unit="min",
            bars=[
                Bar(label=k.replace("_", " ").title(), value=v)
                for k, v in sorted(steps.items(), key=lambda t: -t[1])
            ],
        ),
        detail=result,
    )


def cite_acs(a: Analysis) -> None:
    meta = a.svc.census
    a.period = ACS
    a.cite(meta["attribution"], meta["url"], ACS, NYC, meta["id"])
    if not a.ctx.area.ids and not a.ctx.area.boroughs:
        a.scope = NYC


def chosen(a: Analysis, i: int) -> bool:
    return not a.ctx.area.boroughs or a.svc.tracts[i]["borough"] in a.ctx.area.boroughs


def population(a: Analysis) -> Result:
    cite_acs(a)
    meta = a.svc.census
    is_zone = bool(a.ctx.area.ids)
    rows = []
    marks = []
    if is_zone:
        a.geography()
        source = {r["zone_id"]: r for r in read_json(a.svc.path("CENSUS", "census") / "zones.json")}
        for zid in a.ids:
            item = source.get(zid)
            if not item or item["population"] is None:
                raise Decline(
                    "No NYC land-based population estimate exists for at least one selected zone."
                )
            row = {
                "name": a.svc.geo.index[zid]["name"],
                "population": item["population"],
                "moe": item["population_moe"],
                "zone_id": zid,
            }
            rows.append(row)
            marks.append(a.mark(zid, row["population"], "Land-weighted estimate"))
        note = "Allocated tract totals in proportion to overlapping land. This assumes uniform density across inhabited and uninhabited land. Residual land is unallocated."
        title = "Estimated population by zone"
    else:
        for name, count in meta["borough_population"].items():
            if not a.ctx.area.boroughs or name in a.ctx.area.boroughs:
                rows.append({"name": name, "population": count})
        for i, t in enumerate(a.svc.tracts):
            if chosen(a, i):
                marks.append(
                    Mark(
                        id=t["geoid"],
                        label=t["borough"] + " · " + t["geoid"],
                        tract=i,
                        value=t["population"],
                    )
                )
        if sum(r["population"] for r in rows) != sum(m.value or 0 for m in marks):
            raise Unavailable("The borough and census tract estimates could not be reconciled.")
        note = "Borough totals use complete tract estimates. The map shows tracts with land. All-water tracts have no estimated residents."
        title = "Estimated resident population"
    rows.sort(key=lambda r: (-r["population"], r["name"]))
    total = sum(r["population"] for r in rows)
    metrics = [measure("Residents", total, "people"), measure("Mapped units", len(marks))]
    if is_zone and len(rows) == 1 and rows[0]["moe"] is not None:
        metrics.append(measure("Approx. 90% margin", rows[0]["moe"], "people"))
    return a.answer(
        title,
        f"The five-year estimate for {a.scope} is {total:,.0f} residents.",
        "analysis",
        "ACS estimates carry sampling uncertainty. No combined margin is inferred across areas. They do not represent a current headcount.",
        assumptions=(note,),
        metrics=metrics,
        layer=Layer(title=title, unit="residents", marks=marks),
        chart=Chart(
            title="Resident estimates",
            primary="Residents",
            unit="people",
            bars=[
                Bar(label=r["name"], value=r["population"], zone_id=r.get("zone_id"))
                for r in rows[: a.ctx.limit]
            ],
        ),
        detail={"rows": rows},
    )


def cite_site(a: Analysis, ranking: bool = False) -> None:
    cite_acs(a)
    m = a.svc.sites.meta
    if m["census"] != a.svc.census["id"]:
        raise Unavailable("The access and population releases use different geographies.")
    a.cite("© OpenStreetMap contributors", OSM_URL, m["as_of"], NYC, m["network"])
    a.period = f"{ACS} · Roads and services {m['as_of'][:10]}"
    if ranking:
        if m["mobility"]["dataset"] != a.version:
            raise Unavailable("Refresh the site release for the active mobility dataset.")
        a.taxi()
        a.cite(m["pluto"]["attribution"], PLUTO, "December 2023", NYC, m["pluto"]["source"])
        a.period += f" · PLUTO Dec 2023 · Taxi {a.full}"
    a.cite("GeoMind site and network study", PROJECT + "docs/SITES.md", a.period, NYC, m["id"])


def recommend(a: Analysis) -> Result:
    c = a.ctx
    if not c.business:
        raise ValueError("Missing site profile")
    svc = a.svc.sites
    cite_site(a, True)
    req = Screen(business=c.business, minutes=c.minutes, areas=list(c.area.boroughs), pairwise=None)
    try:
        data = svc.screen(req)
    except ValueError as exc:
        if "No candidates" in str(exc):
            raise Decline("No study sites meet the selected area and eligibility rules.") from None
        raise
    rows = data["sites"][: c.limit]
    leader = rows[0]
    stability = data["stability"]
    total = len(data["sites"])
    p = PROFILES[c.business]
    label = p.label
    a.audit(
        Tool.SITE,
        data["request"],
        f"Scored {total} eligible candidates with {stability['samples']} weight perturbations",
    )
    strength = [data["criteria"][k]["label"].lower() for k in leader["strengths"]]
    message = f"{leader['name']} in {leader['area']} leads {total} eligible junctions, scoring {leader['score']:.3f}. It ranked first in {leader['win_fraction']:.1%} of the weight trials."
    if strength:
        message += " Its score benefits most from " + ", ".join(strength[:2]) + "."
    if total < c.limit:
        message += f" Only {total} candidates were eligible."
    return a.answer(
        f"{label} site shortlist",
        message,
        "screening",
        "Ranking stability measures sensitivity to stated weights. There are no observed commercial outcomes, lease prices, vacancies or permits.",
        assumptions=(
            p.qualification or "Neighbourhood suitability is an initial screen.",
            f"Default AHP priorities and TOPSIS ranking within this candidate set. Drive threshold {c.minutes} minutes.",
            stability["perturbation"],
        ),
        model="AHP / TOPSIS · " + data["archive"],
        metrics=[
            measure("Shortlist", len(rows), "junctions"),
            measure("Eligible", total),
            measure("Lead score", leader["score"], "", 3),
            measure("Ranks first", 100 * leader["win_fraction"], "%", 1),
        ],
        chart=Chart(
            title="Relative suitability",
            primary="TOPSIS",
            unit="score",
            bars=[Bar(label=r["name"], value=r["score"]) for r in rows],
        ),
        layer=Layer(
            title=label + " shortlist",
            unit="score",
            marks=[
                Mark(
                    id=str(r["id"]),
                    label=r["name"],
                    point=r["point"],
                    value=r["score"],
                    detail=f"Rank {r['rank']} · {r['area']}",
                )
                for r in rows
            ],
            credit=data["attribution"],
        ),
        detail={**data, "sites": rows, "eligible": total},
    )


def accessibility(a: Analysis) -> Result:
    c = a.ctx
    if not c.business:
        raise ValueError("Missing facility profile")
    cite_site(a)
    svc = a.svc.sites
    p = PROFILES[c.business]
    tracts = a.svc.tracts
    unit = svc.tract[svc.valid]
    seconds = svc.existing[c.business]
    support = np.bincount(unit, weights=svc.volume, minlength=len(tracts))
    outside = np.bincount(
        unit, weights=svc.volume * (seconds > c.minutes * 60), minlength=len(tracts)
    )
    rows = []
    marks = []
    for i, t in enumerate(tracts):
        if not chosen(a, i):
            continue
        people = float(support[i])
        missing = float(outside[i])
        share = 100 * missing / people if people > 0 else None
        label = f"{t['borough']} · {t['geoid']}"
        rows.append(
            dict(
                tract=i,
                geoid=t["geoid"],
                label=label,
                residents=t["population"],
                supported=people,
                outside=missing if people > 0 else None,
                outside_percent=share,
            )
        )
        marks.append(
            Mark(
                id=t["geoid"],
                label=label,
                tract=i,
                value=missing if people > 0 else None,
                detail=f"{share:.1f}% of modeled residents outside"
                if share is not None
                else "No supported residents",
            )
        )
    n = sum(r["supported"] for r in rows)
    if n <= 0:
        raise Decline("There are no supported residents in this selection.")
    count = sum(r["residents"] for r in rows)
    gap = sum(r["outside"] or 0 for r in rows)
    order = sorted([r for r in rows if r["outside"]], key=lambda r: (-r["outside"], r["geoid"]))
    top = order[: c.limit]
    name = p.label
    direction = "toward" if p.inbound else "from"
    message = f"{gap:,.0f} modeled residents ({gap / n:.1%} of those covered by the model) are beyond a {c.minutes}-minute drive {direction} a mapped {name.lower()} location."
    if top:
        message += (
            f" {top[0]['label']} has the largest count, about {top[0]['outside']:,.0f} residents."
        )
    snap = svc.meta["support"]
    peers = svc.meta["peer_counts"][c.business]
    a.audit(
        Tool.ACCESS,
        {
            "business": c.business,
            "minutes": c.minutes,
            "direction": direction,
            "areas": list(c.area.boroughs),
            "support": len(svc.volume),
            "mapped_junctions": peers["junctions"],
        },
        f"Aggregated existing travel times to {len(rows)} land tracts",
    )
    return a.answer(
        f"{name} access gaps",
        message,
        "screening",
        p.qualification
        or "OSM presence does not verify opening times, service capacity or access conditions.",
        assumptions=(
            "Rank by estimated residents beyond the chosen threshold. The threshold is a scenario assumption. No service standard is implied.",
            f"{snap['grid_m']} m grid intersected with tract land. Excludes residents more than {snap['max_snap_m']:g} m from a supported road junction. Uniform density within tract land.",
            f"Modeled directed drive {direction} the nearest of {peers['junctions']} distinct mapped facility junctions, with road-class speeds and no last-mile time. Facilities can lie outside selected boroughs.",
        ),
        metrics=[
            measure("Beyond reach", gap, "residents"),
            measure("Outside share", 100 * gap / n, "%", 1),
            measure("Supported", n, "residents"),
            measure("Excluded", max(0, count - n), "residents"),
        ],
        model=f"Shortest drive · {svc.meta['id']}",
        chart=Chart(
            title="Largest counts outside reach",
            unit="residents",
            primary="Beyond threshold",
            bars=[Bar(label=r["label"], value=r["outside"]) for r in top],
        )
        if top
        else None,
        layer=Layer(
            title=f"Outside {c.minutes} min · {name}",
            unit="residents",
            marks=marks,
            credit=svc.meta["attribution"],
        ),
        detail={
            "rows": top,
            "tracts": len(rows),
            "outside": gap,
            "supported": n,
            "total_population": count,
            "facilities": peers,
        },
    )
