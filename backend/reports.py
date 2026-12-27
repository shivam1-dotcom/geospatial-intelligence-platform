"""Rebuild the analysis from source IDs. Never accept a client-supplied result table."""

import json
from html import escape
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.planning import evaluate
from backend.snapshot import Snapshot
from geomind.fleet.contracts import Scenario
from geomind.io import fingerprint


class Analysis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    index: int = Field(ge=0)
    horizon: Literal[15, 30, 60] = 60
    ids: list[int] = Field(default_factory=list, max_length=300)
    model: str | None = Field(default=None, max_length=40)
    scenario: Scenario | None = None
    simulate: bool = False


def build(data: Snapshot, spec: Analysis) -> dict:
    """Capture the inputs and evidence for a repeatable, time-independent report."""
    frame = data.frame(spec.index, spec.horizon, spec.model)
    indices = data.keys(spec.ids)
    model = frame["model"]
    info = data.forecasts.run(model) if model else None
    rows = [
        {
            **{k: data.zones[i][k] for k in ("zone_id", "borough", "name")},
            **{
                k: frame[k][i] if frame[k] is not None else None
                for k in ("actual", "arrivals", "forecast", "lower", "upper")
            },
        }
        for i in indices
    ]

    def total(key: str) -> float | None:
        values = [row[key] for row in rows]
        return None if None in values else round(sum(values), 2)

    actual = total("actual")
    forecast = total("forecast")
    result = {
        "format_version": 1,
        "request": spec.model_dump(mode="json"),
        "dataset": data.meta["dataset"],
        "source": data.meta["source"],
        "url": data.meta["source_url"],
        "hashes": data.meta["files"],
        "issue": frame["issue"],
        "end": frame["end"],
        "model": model,
        "model_run": info["id"] if info else None,
        "model_revision": info.get("revisions", {}).get(str(spec.horizon), info["revision"])
        if info
        else None,
        "holdout_metrics": data.forecasts.info["horizons"][str(spec.horizon)]["test"][model]
        if info and data.forecasts.info
        else None,
        "summary": {
            "zones": len(rows),
            "pickups": actual,
            "arrivals": total("arrivals"),
            "prediction": forecast,
            "forecast_minus_recorded": round(forecast - actual, 2)
            if forecast is not None and actual is not None
            else None,
        },
        "zones": rows,
        "notes": [
            "Recorded Yellow Taxi pickups reflect completed records. Unserved demand and available taxis are not observed.",
            "The time window includes its start and excludes its end. Missing records remain unknown.",
            "Forecasts are sums of displayed zone estimates. The 90% marginal bounds are zone specific and cannot be added to obtain an aggregate interval.",
            "Holdout scores cover the whole study geography and all eligible test windows for this horizon.",
        ],
    }
    if spec.simulate and not spec.scenario:
        raise ValueError("Provide scenario parameters to include a policy comparison")
    if spec.scenario:
        s = spec.scenario
        if (s.index, s.horizon) != (spec.index, spec.horizon) or data.forecasts.resolve(
            s.index, s.horizon, s.model
        ) != model:
            raise ValueError("Scenario time, horizon and model must match the report")
        plan = evaluate(data, s, simulation=spec.simulate)
        # Wall clock varies between replays and is unrelated to the decision.
        plan["allocation"].pop("solver_ms")
        if spec.simulate:
            for row in [*plan["comparison"]["results"], plan["comparison"]["reference"]]:
                row.pop("solver_ms", None)
        result["citywide_fleet"] = plan
    result["id"] = fingerprint(result)
    return result


def render(report: dict) -> str:
    """Standalone print-friendly HTML. All dynamic text is escaped and scripts are disabled."""

    def val(x: object) -> str:
        if x is None:
            return "—"
        if isinstance(x, float):
            return f"{x:,.2f}"
        if isinstance(x, int):
            return f"{x:,}"
        return escape(str(x))

    def table(headers: list[str], rows: list[list]) -> str:
        head = "".join(f"<th>{val(h)}</th>" for h in headers)
        body = "".join(
            "<tr>" + "".join(f"<td>{val(x)}</td>" for x in row) + "</tr>" for row in rows
        )
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    def notes(clauses: list[str]) -> str:
        return "<ul>" + "".join(f"<li>{val(item)}</li>" for item in clauses) + "</ul>"

    summary = report["summary"]
    rows = sorted(report["zones"], key=lambda z: -(z["actual"] if z["actual"] is not None else -1))
    title = rows[0]["name"] if len(rows) == 1 else f"New York City · {len(rows)} taxi zones"
    parts = [
        """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>GeoMind AI · Mobility brief</title><style>
body{margin:auto;max-width:950px;padding:4%;font:15px/1.55 system-ui;color:#142d46}header{border-top:5px solid #087f81;padding:20px 0 12px}
h1{font-size:30px;line-height:1.2;margin:.4em 0}h2{font-size:20px;break-after:avoid;margin-top:28px}b{color:#086c70}small,li{color:#405775}
section{display:flex;flex-wrap:wrap;gap:8px}section div{background:#e8f6f5;flex:1;padding:14px}strong{display:block;font-size:22px}
table{border-collapse:collapse;font-size:13px;width:100%;font-variant-numeric:tabular-nums}th,td{border-bottom:1px solid #dce6ec;text-align:right;padding:7px}
tr{break-inside:avoid}tr:nth-child(2n){background:#f5f9fa}th:first-child,td:first-child{text-align:left}th{color:#075e66}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2f6fa;padding:14px;font-size:11px}footer{overflow-wrap:anywhere}
@media print{body{padding:0;font-size:11px}table,pre{font-size:9px}h1{font-size:23px}td,th{padding:4px}@page{margin:14mm}}
</style></head><body>""",
        f"<header><b>GEOMIND AI &nbsp; / &nbsp; MOBILITY BRIEF</b><h1>{val(title)}</h1>{val(report['issue'])} to {val(report['end'])} · New York time</header><section>",
    ]
    for label, k in (
        ("Recorded pickups", "pickups"),
        ("Arrivals", "arrivals"),
        ("Forecast", "prediction"),
        ("Forecast minus recorded", "forecast_minus_recorded"),
    ):
        parts.append(f"<div>{label}<strong>{val(summary[k])}</strong></div>")
    parts.append("</section>")
    if scores := report.get("holdout_metrics"):
        parts.append(
            f"<p>Model <b>{val(report['model'])}</b> · test MAE {val(scores['mae'])} pickups per zone window · marginal coverage {val(100 * scores['coverage'])}%</p>"
        )
    parts.append(notes(report["notes"]))
    if plan := report.get("citywide_fleet"):
        a = plan["allocation"]
        parts.append(
            f"<h2>Citywide dispatch simulation</h2><p>Under the {val(a['policy'])} strategy, {val(a['moved'])} of {val(a['vehicles'])} cars move {val(a['empty_km'])} empty km at a modeled cost of ${val(a['cost'])}.</p>"
        )
        if c := plan.get("comparison"):
            parts.append(
                f"<p>{val(c['simulated_requests'])} simulated requests seeded by {val(c['observed_pickups'])} recorded pickups. The reference removes shocks for the selected strategy.</p>"
            )
            rows_out = [
                [
                    r["policy"] if n else "Reference",
                    r["vehicles"],
                    r["requests"],
                    r["served"],
                    r["simulated_shortfall"],
                    r["empty_km"],
                    r["cost"],
                ]
                for n, r in enumerate([c["reference"], *c["results"]])
            ]
            parts.append(
                table(
                    ["Strategy", "Cars", "Requests", "Served", "Unserved", "Empty km", "Cost ($)"],
                    rows_out,
                )
            )
            parts.extend(
                f"<p>{val(r['policy'])} excluded. {val(r['reason'])}</p>" for r in c["excluded"]
            )
        parts.append(notes(plan["assumptions"]))
    parts.append("<h2>Zone observations and marginal intervals</h2>")
    parts.append(
        table(
            ["Taxi zone", "ID", "Pickups", "Arrivals", "Forecast", "Lower", "Upper"],
            [
                [
                    r[k]
                    for k in ("name", "zone_id", "actual", "arrivals", "forecast", "lower", "upper")
                ]
                for r in rows
            ],
        )
    )
    parts.append(
        "<h2>Reproduction details</h2><pre>"
        + escape(
            json.dumps(
                {
                    k: report[k]
                    for k in ("id", "dataset", "model_run", "model_revision", "request", "hashes")
                },
                sort_keys=True,
                indent=2,
            )
        )
        + "</pre>"
    )
    parts.append(
        f"<footer>Source · {val(report['source'])}<br>{val(report['url'])}</footer></body></html>"
    )
    return "\n".join(parts)


def routes(data: Snapshot) -> APIRouter:
    router = APIRouter(tags=["Reports"])

    @router.post("/reports/generate")
    def generate(
        body: Analysis, request: Request, format: Literal["json", "html"] = "json"
    ) -> Response:
        if body.scenario and request.state.role != "operator":
            raise HTTPException(403, "Operator access required for scenario reports")
        result = build(data, body)
        content = (
            render(result)
            if format == "html"
            else json.dumps(result, indent=2, sort_keys=True, allow_nan=False)
        )
        return Response(
            content,
            media_type="text/html" if format == "html" else "application/json",
            headers={
                "Content-Disposition": f'attachment; filename="geomind-{result["id"]}.{format}"',
                "Cache-Control": "no-store",
            },
        )

    return router
