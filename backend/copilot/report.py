"""Self-contained printable evidence. No scripts, external embeds or raw user input."""

import json
from html import escape
from math import cos, radians
from urllib.parse import urlsplit

import shapely

from backend.snapshot import Snapshot
from geomind.copilot.contracts import Chart, Layer, Result

STYLE = """
*{box-sizing:border-box}
:root{color-scheme:light;--ink:#112739;--muted:#4d6474;--rule:#cddfdf;--green:#08675f}
body{margin:0;background:#edf3f3;color:var(--ink);font:16px/1.52 system-ui,sans-serif}
main{margin:32px auto;max-width:940px;background:white;padding:42px 50px}
header,footer,.kpi{display:flex;align-items:baseline;justify-content:space-between;gap:16px;flex-wrap:wrap}
header,footer{border-bottom:2px solid var(--green);padding-bottom:14px;font-size:13px}
header b{letter-spacing:.06em;text-transform:uppercase;color:var(--green)}
h1,h2,p{margin:0}h1{font:normal 40px/1.1 Georgia,serif;margin:28px 0 10px}
h2{font-size:18px;margin:22px 0 8px;break-after:avoid}h2 small{font-size:13px;font-weight:normal}
.lead{font-size:18px;margin:16px 0}.sub,small,footer{color:var(--muted)}
.kpi{border-block:1px solid var(--rule);padding:18px 0;margin:20px 0}
.kpi div{flex:1;min-width:120px}.kpi b{font-size:24px;display:block;font-weight:650}
.numbers{font-variant-numeric:tabular-nums}
.layout{display:grid;grid-template-columns:minmax(0,1.4fr) minmax(240px,1fr);gap:24px}
aside{background:#eaf5f1;border-left:3px solid var(--green);padding:12px 16px;margin-top:20px}
aside b{display:block;color:var(--green);margin-bottom:4px}
a{color:var(--green);text-underline-offset:3px}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{border-bottom:1px solid var(--rule);padding:6px 4px;text-align:right}
th:first-child,td:first-child{text-align:left}th{font-size:12px;color:var(--muted)}
td span{display:inline-block;min-width:62px}td i{display:block;height:3px;margin-top:2px;margin-left:auto;background:#108579}
td .neg{background:#b55d38}tr,li,aside,figure,.kpi{break-inside:avoid}
figure{margin:22px 0 0}figure svg{width:100%;display:block;border:1px solid var(--rule);background:#eff6f8}
figcaption{font-size:12px;color:var(--muted);margin-top:4px}
ol,ul{padding-left:22px;margin:4px 0}li{margin:5px 0}
details{border-top:1px solid var(--rule);margin-top:20px;padding-top:12px}
summary{cursor:pointer;color:var(--green);font-weight:600}pre,code{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}
footer{margin-top:28px}small{font-size:13px}.note{margin-top:12px}
@media(max-width:700px){main{margin:0;padding:20px}.layout{display:block}h1{font-size:32px}}
@page{size:A4;margin:15mm}
@media print{body{background:white;font-size:10pt}main{padding:0;margin:0}h1{font-size:26pt}.lead{font-size:12pt}
.kpi b{font-size:15pt}.kpi div{min-width:85px}details{display:none}table,figcaption,small{font-size:9pt}
h2{font-size:12pt}th,td{padding-block:4px}*{print-color-adjust:exact}}
"""


def link(url: str, title: str) -> str:
    label = escape(title)
    try:
        u = urlsplit(url)
    except ValueError:
        return label
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username
        or u.password
        or any(ord(c) < 33 for c in url)
    ):
        return label
    return f'<a href="{escape(url, quote=True)}" rel="noreferrer noopener">{label}</a>'


def number(x: float | None, precision: int) -> str:
    return "Unavailable" if x is None else f"{x:,.{precision}f}"


def chart(c: Chart) -> str:
    decimals = {
        "km²": 4,
        "score": 3,
        "NDVI": 4,
        "log units": 4,
        "pickups/day": 1,
        "m": 1,
        "z": 2,
        "min": 2,
    }.get(c.unit, 1 if c.unit == "pickups" else 0)
    max_value = max(
        [1e-10] + [abs(x) for b in c.bars for x in (b.value, b.secondary) if x is not None]
    )

    def cell(value: float | None) -> str:
        if value is None:
            return "<td>Unavailable</td>"
        width = 100 * abs(value) / max_value
        return f'<td><span>{number(value, decimals)}<i class="{"neg" if value < 0 else "pos"}" style="width:{width:.2f}%"></i></span></td>'

    secondary = f"<th>{escape(c.secondary)}</th>" if c.secondary else ""
    rows = "".join(
        f"<tr><td>{escape(r.label)}</td>{cell(r.value)}{cell(r.secondary) if c.secondary else ''}</tr>"
        for r in c.bars
    )
    return f'<section><h2>{escape(c.title)} <small>· {escape(c.unit)}</small></h2><table class="numbers"><thead><tr><th>Group</th><th>{escape(c.primary)}</th>{secondary}</tr></thead><tbody>{rows}</tbody></table></section>'


def locator(data: Snapshot, layer: Layer | None) -> str:
    if not layer or not layer.marks or any(m.tract is not None for m in layer.marks):
        return ""
    ids = {m.zone_id for m in layer.marks if m.zone_id}
    if not ids and not any(m.point for m in layer.marks):
        return ""
    points = [m for m in layer.marks if m.point and not m.zone_id]
    west, south, east, north = shapely.total_bounds(data.geometries)
    aspect = cos(radians((north + south) / 2))
    height = round(340 * (north - south) / ((east - west) * aspect)) + 16

    def xy(x: float, y: float) -> tuple[float, float]:
        return 8 + (x - west) * 340 / (east - west), 8 + (north - y) * (height - 16) / (
            north - south
        )

    drawings = []
    for zone, geo in zip(data.ids, shapely.simplify(data.geometries, 0.00085), strict=True):
        paths = []
        for poly in shapely.get_parts(geo):
            for ring in shapely.get_rings(poly):
                pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (xy(*p) for p in ring.coords))
                paths.append("M" + pts + "Z")
        fill = "#229283" if zone in ids else "#d0dee2"
        drawings.append(
            f'<path fill-rule="evenodd" d="{"".join(paths)}" fill="{fill}" stroke="#ffffff" stroke-width=".55"/>'
        )
    if layer.line:
        line = " ".join(f"{x:.1f},{y:.1f}" for x, y in (xy(*p) for p in layer.line))
        drawings.append(
            f'<polyline points="{line}" fill="none" stroke="#08675f" stroke-width="2"/>'
        )
    for mark in points:
        if mark.point:
            x, y = xy(*mark.point)
            drawings.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.6" fill="#bf4a28" stroke="white"/>'
            )
    note = "Selected reporting zones in green." if ids else "Study points in orange."
    return f'<figure><svg viewBox="0 0 356 {height}" role="img" aria-label="New York area locator"><title>Location within the taxi-zone study</title>{"".join(drawings)}</svg><figcaption>{note} Simplified TLC boundaries, north up. This locator shows scope only.</figcaption></figure>'


def render(result: Result, data: Snapshot) -> str:
    if result.status != "answered":
        raise ValueError("Only an executed analytical result can be exported")
    e = escape
    cards = "".join(
        f"<div><small>{e(m.label)}</small><b>{number(m.value, m.digits)}</b><small>{e(m.unit)}</small></div>"
        for m in result.metrics
    )
    metrics = f'<section class="kpi numbers">{cards}</section>' if cards else ""
    sources = "".join(
        f"<li>{link(s.url, s.source)}<br><small>{e(s.area)} · {e(s.period)} · {e(s.version)}</small></li>"
        for s in result.sources
    )
    analysis = chart(result.chart) if result.chart else ""
    diagram = locator(data, result.layer)
    if analysis and diagram:
        analysis = f'<div class="layout">{analysis}{diagram}</div>'
    else:
        analysis += diagram
    credit = e(result.layer.credit) if result.layer and result.layer.credit else ""
    limits = "".join(f"<li>{e(s)}</li>" for s in result.assumptions)
    assumptions = f"<h2>How to read this result</h2><ul>{limits}</ul>" if limits else ""
    model = f'<p class="note"><small>Model · {e(result.model)}</small></p>' if result.model else ""
    audit = e(
        json.dumps(
            [step.model_dump(mode="json") for step in result.calls], indent=2, ensure_ascii=False
        )
    )
    tools = " → ".join(e(c.tool.value) for c in result.calls)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{e(result.title)} · GeoMind AI</title><style>{STYLE}</style></head>
<body><main><header><b>GeoMind AI / Copilot</b><span>Historical study · {e(result.evidence)}</span></header>
<h1>{e(result.title)}</h1><p class="sub">{e(result.scope)} · {e(result.period)}</p>
<p class="lead">{e(result.message)}</p>{metrics}{analysis}{model}
<aside><b>Uncertainty and limits</b>{e(result.uncertainty)}</aside>
{assumptions}<h2>Evidence</h2><ol>{sources}</ol>
<p><small>{credit}</small></p><p class="note"><code>{tools}</code></p>
<details><summary>Analytical steps and query bindings</summary><pre>{audit}</pre></details>
<footer><span>{e(result.engine)}</span><code>GeoMind · {e(result.id)}</code></footer></main></body></html>"""
