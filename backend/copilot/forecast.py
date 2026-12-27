"""Forecast answers and signed explanations from the same immutable issue."""

from dataclasses import dataclass

import numpy as np

from backend.copilot.base import PROJECT, Analysis, measure
from geomind.copilot.contracts import Area, Bar, Chart, Decline, Layer, Result, Tool
from geomind.copilot.database import Unavailable


@dataclass(frozen=True)
class Prediction:
    index: int
    name: str
    version: str
    point: np.ndarray
    lower: np.ndarray
    upper: np.ndarray
    cutoff: str
    coverage: float

    @property
    def uncertainty(self) -> str:
        return f"Nominal 90% zone intervals had {self.coverage:.2%} coverage across all evaluated zones and times for this model and horizon. Local coverage may differ. Bounds cannot be added to form an aggregate interval."


def predict(a: Analysis) -> Prediction:
    data, c = a.data, a.ctx
    archive = data.forecasts
    h, i = c.horizon, c.index
    if i is None or not archive.info:
        raise Unavailable("A published forecast and replay issue are required.")
    try:
        name = archive.resolve(i, h, c.model)
    except ValueError:
        name = None
    if not name:
        raise Decline("That model or forecast window is unavailable. Select a complete June issue.")
    point, lower, upper = archive.at(i, h, name)
    if not all(np.isfinite(arr).all() for arr in (point, lower, upper)) or not (
        np.all(lower <= point) and np.all(point <= upper)
    ):
        raise Unavailable("The forecast has an invalid estimate or interval.")
    stamp = data.stamp(i)
    cutoff = data.stamp(i - archive.info["available_after_bins"])
    run = archive.run(name)["id"]
    a.period = f"{stamp} to {data.stamp(i + h // 15)}"
    a.taxi()
    a.geography()
    a.cite(
        "GeoMind held-out pickup forecasts",
        PROJECT + "MODEL_CARD.md",
        a.period,
        "TLC study zones",
        run,
    )
    a.audit(
        Tool.FORECAST,
        {
            "model": name,
            "run": run,
            "index": i,
            "horizon": h,
            "zone_ids": a.ids,
            "issue": stamp,
            "through": cutoff,
        },
        f"Retrieved {len(a.ids)} zone forecasts and calibration bounds",
    )
    return Prediction(
        i,
        name,
        run,
        point,
        lower,
        upper,
        cutoff,
        archive.info["horizons"][str(h)]["test"][name]["coverage"],
    )


def forecast(a: Analysis) -> Result:
    p = predict(a)
    ctx, data = a.ctx, a.data
    rows = [
        dict(
            zone_id=data.ids[j],
            name=data.zones[j]["name"],
            borough=data.zones[j]["borough"],
            estimate=float(p.point[j]),
            lower=float(p.lower[j]),
            upper=float(p.upper[j]),
        )
        for j in data.keys(a.ids)
    ]
    rows.sort(key=lambda r: (-r["estimate"], r["zone_id"]))
    top = rows[0]
    total = sum(r["estimate"] for r in rows)
    unit = "pickups"
    message = f"{top['name']} has an estimate of {top['estimate']:,.1f} pickups over {ctx.horizon} minutes. Its zone interval spans {top['lower']:,.1f} to {top['upper']:,.1f}."
    if len(rows) > 1:
        message += (
            f" The combined point estimate for all {len(rows)} zones is {total:,.1f} pickups."
        )
    marks = [
        a.mark(r["zone_id"], r["estimate"], f"90% interval {r['lower']:.1f} to {r['upper']:.1f}")
        for r in rows
    ]
    metrics = (
        [
            measure("Point estimate", total, unit, 1),
            measure("Lower", top["lower"], unit, 1),
            measure("Upper", top["upper"], unit, 1),
        ]
        if len(rows) == 1
        else [
            measure("Selected total", total, unit, 1),
            measure("Top zone", top["estimate"], unit, 1),
            measure("Zones", len(rows)),
        ]
    )
    return a.answer(
        "Highest predicted pickups" if len(rows) > 1 else "Pickup forecast",
        message,
        "forecast",
        p.uncertainty,
        model=f"{p.name} · {p.version}",
        assumptions=(
            f"Historical replay. Inputs stop at {p.cutoff}.",
            "Ranked by model mean. A high rank is not a guarantee of realized demand.",
        ),
        metrics=metrics,
        chart=Chart(
            title="Expected pickups",
            primary="Model mean",
            unit=unit,
            bars=[
                Bar(label=r["name"], value=r["estimate"], zone_id=r["zone_id"])
                for r in rows[: ctx.limit]
            ],
        ),
        layer=Layer(title=f"{ctx.horizon}-minute forecast", unit=unit, marks=marks),
        detail={"rows": rows, "total": total, "through": p.cutoff, "coverage": p.coverage},
    )


def explain(a: Analysis) -> Result:
    p = predict(a)
    if p.name not in ("lightgbm", "xgboost", "poisson"):
        raise Decline(
            "Verified local contributions are available for LightGBM, XGBoost and Poisson GLM. Choose one of these models.",
            clarify=True,
        )
    ctx, data = a.ctx, a.data
    keys = data.keys(a.ids)
    week = data.forecasts.at(p.index, ctx.horizon, "week")[0]
    score = p.point - week if ctx.spike else p.point
    j = max(keys, key=lambda k: (score[k], -data.ids[k]))
    zid = data.ids[j]
    explanation = a.svc.explainer.explain(p.index, ctx.horizon, zid, p.name)
    if len(keys) > 1:
        selection = (
            "Largest point increase from the same window a week earlier"
            if ctx.spike
            else "Highest point forecast"
        )
        selection += f" within {a.scope}."
    else:
        selection = "Explaining the specified taxi zone."
    ref = Area(ids=(zid,))
    a.scope = a.svc.geo.label(ref)
    a.ctx = ctx.model_copy(update={"area": ref, "model": p.name})
    terms = explanation["terms"]
    effect = terms[0]
    value = explanation["estimate"]
    baseline = explanation["week"]
    change = value - baseline
    message = f"{explanation['zone']} is forecast at {value:,.1f} pickups versus {baseline:,.0f} in the same period a week earlier."
    if ctx.spike:
        message += (
            " This is not an increase on that reference."
            if change <= 0
            else f" That is an increase of {change:,.1f}. No statistical spike threshold is assumed."
        )
    message += f" {effect['label']} has the largest absolute contribution to this forecast ({effect['log_contribution']:+.3f} in log units)."
    a.audit(
        Tool.EXPLAIN,
        {
            "model": p.name,
            "index": p.index,
            "horizon": ctx.horizon,
            "zone_id": zid,
            "artifact": explanation["artifact_sha256"],
        },
        explanation["method"],
    )
    marks = [a.mark(zid, value, f"Week earlier {baseline:,.0f}")]
    return a.answer(
        "What shaped the forecast",
        message,
        "forecast",
        p.uncertainty,
        model=f"{p.name} · {p.version}",
        assumptions=(
            selection,
            explanation["notice"],
            "Contributions explain the estimate relative to the model baseline. The week-earlier count is only a comparison.",
        ),
        metrics=[
            measure("Estimate", value, "pickups", 1),
            measure("Week earlier", baseline, "pickups"),
            measure("Model baseline", explanation["baseline"], "pickups", 2),
        ],
        chart=Chart(
            title="Largest signed terms",
            primary="Contribution",
            unit="log units",
            bars=[Bar(label=t["label"], value=t["log_contribution"]) for t in terms[:8]],
        ),
        layer=Layer(title="Explained forecast", unit="pickups", marks=marks),
        detail=explanation,
    )
