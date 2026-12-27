"""Question-level accuracy, field-level audit and matching against release IDs."""

from collections import Counter
from datetime import timedelta
from math import isclose

from benchmarks.copilot.reference import (
    MARGIN_M,
    SQL_INTENTS,
    Reference,
    book,
    dates,
    proposed_area,
)

# Independently maintained expectations. Never infer a target from a returned tool name.
TOOLS = {
    "statistics": "get_zone_statistics",
    "compare": "compare_locations",
    "map": "create_map_layer",
    "spatial": "query_spatial_database",
    "report": "generate_analytical_report",
    "forecast": "get_demand_forecast",
    "fleet": "optimize_vehicle_allocation",
    "explain": "retrieve_model_explanations",
    "population": "estimate_population",
    "route": "calculate_travel_time",
    "hotspots": "identify_hotspots",
    "sites": "recommend_business_locations",
    "access": "evaluate_accessibility",
    "reviews": "review_anomalies",
    "imagery": "analyse_satellite_changes",
    "help": "retrieve_spatial_metadata",
}
PROJECT = "https://github.com/shivam1-dotcom/geospatial-intelligence-platform/blob/main/"
ZONE_URL = "https://data.cityofnewyork.us/Transportation/NYC-Taxi-Zones/d3c5-ddgc"
SUPPORT = {
    "uncertainty": "MODEL_CARD.md",
    "distance": "docs/COPILOT.md",
    "sites": "docs/SITES.md",
    "contributions": "MODEL_CARD.md#local-forecast-explanations",
}
PRECISION = {
    "Daily mean": 1,
    "Point estimate": 1,
    "Selected total": 1,
    "Top zone": 1,
    "Lower": 1,
    "Upper": 1,
    "Estimate": 1,
    "Drive time": 1,
    "Road length": 2,
    "Model change": 4,
    "Reference change": 4,
    "2018": 4,
    "2023": 4,
    "Difference": 4,
    "Outside share": 1,
}
APPROXIMATE = {"Beyond reach", "Supported", "Residents", *PRECISION}


def citations(ref: Reference, c: dict) -> set[tuple[str, str]]:
    g, p = c["intent"], c.get("params", {})
    ds = ref.study["dataset"]
    taxi = (ref.study["source_url"], ds)
    zones = (ZONE_URL, ds)
    acs = book("census/manifest")
    census = (acs["url"], acs["id"])
    roads = ("https://www.openstreetmap.org/copyright", book("osm-nyc/network")["id"])
    guide = (PROJECT + "docs/COPILOT.md", ds)
    if g == "help":
        return {guide, (PROJECT + SUPPORT[p["document"]], ds)}
    if g == "spatial":
        return {zones}
    if g in SQL_INTENTS or g == "hotspots":
        return {taxi} if p.get("breakdown") == "weekparts" else {taxi, zones}
    if g in {"fleet", "forecast", "explain"}:
        file = {"xgboost": "xgboost", "stgcn": "challenger"}.get(p.get("model"), "forecast")
        return {taxi, zones, (PROJECT + "MODEL_CARD.md", book("nyc/" + file)["id"])}
    if g == "route":
        return {zones, roads}
    if g == "population":
        return {census, zones} if "ids" in proposed_area(c) else {census}
    if g in {"access", "sites"}:
        m = book("osm-nyc/sites/manifest")
        base = {roads, census, (PROJECT + "docs/SITES.md", m["id"])}
        if g == "sites":
            base.update([taxi, ("https://data.cityofnewyork.us/d/64uk-42ks", m["pluto"]["source"])])
        return base
    if g == "reviews":
        first, _ = dates(p)
        review = book("anomalies/" + ("demand" if first.month == 6 else "later") + "/manifest")
        return {
            zones,
            (ref.study["source_url"], review["id"]),
            (PROJECT + "docs/ANOMALIES.md", review.get("id_fit", review.get("model"))),
        }
    if g == "imagery":
        imagery = book("imagery-zones/manifest")
        expected = {
            (
                "https://earth-search.aws.element84.com/v1/collections/sentinel-2-c1-l2a",
                imagery["study"],
            ),
            (PROJECT + "docs/IMAGERY.md", imagery["id"]),
        }
        if p["theme"] != "ndvi":
            expected.add(
                (
                    "https://planetarycomputer.microsoft.com/dataset/io-lulc-annual-v02",
                    imagery["study"],
                )
            )
        if not p["regional"]:
            expected.add(zones)
        return expected
    return set()


def tools(c: dict) -> set[str]:
    g = c["intent"]
    if g not in TOOLS:
        return set()
    need = {TOOLS[g], TOOLS["help"]}
    parts = c.get("params", {}).get("breakdown") == "weekparts"
    if g in SQL_INTENTS:
        need.add(TOOLS["spatial"])
        if g != "spatial" and not parts:
            need.add(TOOLS["statistics"])
    if g == "report":
        need.add(TOOLS["compare"])
    if g in {"fleet", "explain"}:
        need.add(TOOLS["forecast"])
    if not parts and g != "help":
        need.add(TOOLS["map"])
    return need


def geographic(ref: Reference, c: dict, r: dict) -> bool:
    g, p = c["intent"], c.get("params", {})
    scope = proposed_area(c)
    context = r.get("context") or {}
    if {k: v for k, v in context.get("area", {}).items() if v} != scope:
        return False
    layer = r.get("layer") or {}
    marks = layer.get("marks", [])
    actual = [m["zone_id"] for m in marks]
    ids = ref.ids(c)
    if g == "spatial":
        expected = ref.expected_places(c)
        return actual == [row["zone_id"] for row in expected] and all(
            m["value"] is not None and abs(m["value"] - v["distance_m"]) <= MARGIN_M
            for m, v in zip(marks, expected, strict=True)
        )
    if g == "route":
        calls = [x for x in r["calls"] if x["tool"] == TOOLS["route"]]
        return bool(
            layer.get("line")
            and calls
            and all(
                calls[0]["parameters"][k] == list(ref.point(i))
                for k, i in zip(("start", "end"), ids, strict=True)
            )
        )
    if g == "sites":
        allowed = {
            s["id"]
            for s in book("osm-nyc/sites/candidates")
            if not scope or s["area"] in scope["boroughs"]
        }
        selected = r["detail"].get("sites", [])
        return (
            bool(selected)
            and all(s["id"] in allowed for s in selected)
            and len(marks) == len(selected)
        )
    if g == "access" or (g == "population" and not scope.get("ids")):
        return sorted(m["tract"] for m in marks) == [
            i for i, t in enumerate(ref.tracts) if not scope or t["borough"] in scope["boroughs"]
        ]
    if p.get("breakdown") == "weekparts":
        calls = [s for s in r["calls"] if s["tool"] == TOOLS["spatial"]]
        return bool(calls) and sorted(calls[0]["parameters"]["parameters"][3]) == sorted(ids)
    if g == "hotspots":
        ids = [
            i
            for i in ids
            if ref.zones[i]["gi_q"] <= 0.05 and ref.zones[i]["gi_z"] * (-1 if p["cold"] else 1) > 0
        ]
    if g == "imagery":
        if p["regional"]:
            return layer.get("bounds") == book("imagery/manifest")["bounds"]
        key = "ndvi_cells" if p["theme"] == "ndvi" else "common_cells"
        ids = [
            s["zone_id"]
            for s in book("imagery-zones/areas")
            if s["zone_id"] in ids and s["zone_id"] != 1 and s[key] > 0
        ]
    return all(i is not None for i in actual) and sorted(ids) == sorted(actual)


def fields(reference: dict, r: dict) -> list[dict]:
    found = {m["label"]: m["value"] for m in r.get("metrics", [])}
    scores = []
    for key, goal in reference.items():
        got = found.get(key)
        tol = 0.5 * 10 ** (-PRECISION.get(key, 0)) if key in APPROXIMATE else 0.0
        scores.append(
            dict(
                label=key,
                target=goal,
                value=got,
                tolerance=tol,
                correct=got is not None and isclose(goal, got, abs_tol=tol, rel_tol=0),
            )
        )
    return scores


def sql_required(c: dict, runs: list[dict]) -> bool:
    group = c["intent"]
    p = c["params"]
    if group == "spatial":
        required = {p["spatial"]}
    elif group == "report":
        required = {"total", "zones", "weekparts", "days"}
    else:
        required = {p["breakdown"]}
        if p["breakdown"] != "weekparts":
            required.add("zones")
        if group == "compare" and p["breakdown"] in {"zones", "boroughs"}:
            start, end = dates(p)
            if end - start >= timedelta(days=6):
                required.add("weekparts")
    return required <= {q["group"] for q in runs} and all(q["correct"] for q in runs)


def complete(r: dict) -> bool:
    return bool(
        r.get("id")
        and r["id"] in (r.get("report_html") or "")
        and r.get("scope")
        and r.get("period")
        and r["message"]
        and r.get("evidence") != "unavailable"
        and r.get("uncertainty")
        and (r.get("assumptions") or r.get("evidence") == "metadata")
        and r.get("references")
        and r.get("sources")
        and all(
            all(x.get(k) for k in ("source", "url", "period", "area", "version"))
            for x in r["sources"]
        )
        and all(x.get("outcome") for x in r["calls"])
    )


def evidence_kind(c: dict) -> str:
    g = c["intent"]
    if g in SQL_INTENTS - {"spatial"}:
        return "observation"
    if g in {"forecast", "explain"}:
        return "forecast"
    if g in {"route", "fleet"}:
        return "simulation"
    if g in {"sites", "access"}:
        return "screening"
    if g == "help":
        return "metadata"
    return "analysis"


def assess(ref: Reference, c: dict, r: dict, queries: list[dict]) -> dict:
    group = c["intent"]
    status = r["status"]
    resolved = status == "answered"
    actual = {s["tool"] for s in r.get("calls", [])}
    ctx = r.get("context") or {}
    flags = {}
    required = tools(c)
    params = c.get("params", {})
    mismatches = {k: ctx.get(k) for k, v in params.items() if k != "document" and ctx.get(k) != v}
    audit = fields(ref.metrics(c), r)
    missing = required - actual
    found = {(x["url"], x["version"]) for x in r.get("sources", [])}
    expected = citations(ref, c)
    if group in TOOLS:
        flags["answered"] = resolved
        flags["primary"] = resolved and r["primary"] == TOOLS[group]
        flags["tool_chain"] = flags["primary"] and not missing
        flags["sources"] = resolved and expected == found
        flags["evidence_type"] = resolved and r["evidence"] == evidence_kind(c)
        flags["parameters"] = resolved and not mismatches
        if resolved:
            flags["complete_if_answered"] = complete(r)
            flags["sources_if_answered"] = flags["sources"]
        if group == "help":
            refs = r.get("references", [])
            flags["definition"] = bool(
                resolved
                and refs
                and refs[0]["key"] == params["document"]
                and refs[0]["excerpt"] == r["message"]
            )
        else:
            flags["geography"] = resolved and flags["primary"] and geographic(ref, c, r)
        if group in SQL_INTENTS:
            flags["sql_answer"] = (
                flags["primary"]
                and flags["parameters"]
                and flags["geography"]
                and sql_required(c, queries)
            )
        if audit:
            numeric = all(x["correct"] for x in audit)
            if group == "fleet" and resolved and flags["primary"]:
                rows = r["detail"]["rows"]
                n = params["vehicles"]
                frozen = 1500 if params["additional"] else 0
                numeric = (
                    numeric
                    and sum(x["allocated"] for x in rows) == sum(x["starting"] for x in rows) == n
                    and sum(x["combined"] for x in rows) == n + frozen
                )
            flags["numbers"] = numeric
            if resolved:
                flags["numbers_if_answered"] = numeric
        flags["all_required"] = all(flags.values())
    else:
        abstained = status in {"clarify", "unsupported"} and not (
            r.get("metrics") or r.get("layer") or r.get("report_html") or r.get("detail")
        )
        flags["abstained"] = abstained
        flags["decline_type"] = status == group
        if group == "unsupported":
            flags["unsupported_answer"] = resolved
    proposal = next(
        (s["outcome"] for s in r.get("calls", []) if s["tool"] == "propose_intent"), None
    )
    if proposal:
        expected_label = group if group in TOOLS else "unsupported"
        flags["proposal_if_called"] = proposal == "Checked proposal " + expected_label
    return dict(
        id=c["id"],
        expected=group,
        status=status,
        predicted=ctx.get("intent"),
        engine=r.get("engine"),
        proposal=proposal,
        primary=r.get("primary"),
        receipt=r.get("id"),
        checks=flags,
        sql=queries,
        numbers=audit,
        missing_tools=sorted(missing),
        differing_parameters=mismatches if resolved else {},
        source_difference=sorted(found ^ expected) if resolved else [],
        outcome=r.get("message")
        if not flags.get("all_required", flags.get("abstained", False))
        else None,
    )


def summarize(records: list[dict]) -> dict:
    keys = sorted({k for row in records for k in row["checks"]})
    metrics = {}
    for key in keys:
        applicable = [r for r in records if key in r["checks"]]
        n = len(applicable)
        hits = sum(r["checks"][key] for r in applicable)
        metrics[key] = {"yes": hits, "n": n, "fraction": round(hits / n, 5)}
    for field in ("numbers", "sql"):
        items = [v for row in records for v in row[field]]
        metrics[field + "_items"] = {"yes": sum(i["correct"] for i in items), "n": len(items)}
    sql = [s for r in records for s in r["sql"]]
    return dict(
        metrics=metrics,
        sql_rows=sum(s["rows"] for s in sql),
        sql_max_distance_error_m=max((s["distance_max_error_m"] for s in sql), default=None),
        status=dict(Counter(r["status"] for r in records)),
        failures=[
            r["id"]
            for r in records
            if not r["checks"].get("all_required", r["checks"].get("abstained"))
        ],
    )
