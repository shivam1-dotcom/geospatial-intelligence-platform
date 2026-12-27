"""Whole fleet and incremental dispatch with explicit conservation checks."""

from dataclasses import replace

import numpy as np

from backend.copilot.base import Analysis, measure
from backend.copilot.forecast import predict
from backend.planning import inputs
from geomind.copilot.contracts import Bar, Chart, Layer, Result, Tool
from geomind.copilot.database import Unavailable
from geomind.fleet.contracts import Scenario
from geomind.fleet.dispatch import plan, summarize


def dispatch(a: Analysis) -> Result:
    c = a.ctx
    p = predict(a)
    if c.vehicles is None:
        raise ValueError("Specify a vehicle count")
    s = Scenario(index=p.index, horizon=c.horizon, model=p.name, vehicles=c.vehicles)
    x = inputs(a.data, s)
    frozen = np.zeros_like(x.starting)
    target = x.point + s.risk * (x.upper - x.point)
    reference = None
    if c.additional:
        # Reserve all capacity already provided by a separately optimized reference fleet.
        base = Scenario(index=s.index, horizon=s.horizon, model=s.model)
        previous = inputs(a.data, base)
        assigned = plan(previous, base, base.policy)
        reference = summarize(assigned, previous, base, base.policy, detail=True)
        reference.pop("solver_ms")
        frozen = assigned.parked
        a.audit(
            Tool.FLEET,
            {
                "stage": "reference",
                "policy": base.policy,
                "vehicles": base.vehicles,
                "capacity": base.capacity,
            },
            f"Froze the positions of {int(frozen.sum())} reference vehicles",
        )
    gap = np.maximum(0, target - frozen * s.capacity)
    remaining = np.maximum(0, x.point - frozen * s.capacity)
    # Calling the same robust policy with a degenerate interval applies no second uplift.
    residual = replace(x, point=gap, upper=gap) if c.additional else x
    result = plan(residual, s, s.policy)
    parked = result.parked
    if int(parked.sum()) != s.vehicles or not np.array_equal(result.matrix.sum(axis=1), x.starting):
        raise Unavailable("The proposed movements failed fleet conservation.")
    # Report point shortfalls separately from the robust target used by the solver.
    report = summarize(result, replace(x, point=remaining), s, s.policy, detail=True)
    report.pop("solver_ms")
    rows = [
        {
            "zone_id": zid,
            "name": a.svc.geo.index[zid]["name"],
            "starting": int(x.starting[k]),
            "allocated": int(parked[k]),
            "frozen": int(frozen[k]),
            "combined": int(parked[k] + frozen[k]),
            "target": float(gap[k]),
        }
        for k, zid in enumerate(x.ids)
    ]
    rows.sort(key=lambda r: (-r["allocated"], r["zone_id"]))
    active = [r for r in rows if r["allocated"]]
    title = "Additional vehicles" if c.additional else "Available fleet"
    a.audit(
        Tool.FLEET,
        {
            "stage": "increment" if c.additional else "full",
            "scenario": s.model_dump(mode="json", exclude_none=True),
        },
        f"{report['method']} assigned {s.vehicles:,} vehicles across {len(active)} zones",
    )
    message = f"Position {s.vehicles:,} {'additional ' if c.additional else ''}vehicles across {len(active)} zones. "
    message += "The largest allocations are " if len(active) > 1 else "The assigned zone is "
    message += ", ".join(f"{r['name']} ({r['allocated']})" for r in active[:3]) + "."
    message += f" Move {result.moved:,} from their assumed starts and keep {s.vehicles - result.moved:,} in place."
    if c.additional:
        message += f" This keeps {int(frozen.sum()):,} reference vehicles fixed."
    assumptions = [
        f"Assumed starts follow lagged arrivals from the hour ending {p.cutoff}. Each vehicle contributes {s.capacity} pickups of planning capacity.",
        f"The target adds {s.risk:.0%} of the distance from the point forecast to its upper bound. Shortfall penalty is ${s.shortage_cost:.2f} per pickup.",
        f"Zone anchors, detour factor {s.detour:g}, {s.speed_kmh:g} km/h. Limits are {s.max_km:g} km and {s.travel_limit_min:g} minutes with arrival before the horizon ends.",
        f"Movement cost assumes ${s.km_cost:.2f}/km plus ${s.minute_cost:.2f}/minute.",
    ]
    if c.additional:
        assumptions.append(
            f"The first solve assigns {int(frozen.sum()):,} vehicles. The second optimizes remaining target demand. Distances, movement and costs here are for the additional batch alone."
        )
    return a.answer(
        title + " · simulated placement",
        message,
        "simulation",
        "Starting supply, travel, costs and capacity are assumptions. This allocation is feasible within the scenario. Observed service gains and revenue are unknown.",
        model=f"{p.name} · {p.version} · {result.method}",
        assumptions=tuple(assumptions),
        metrics=[
            measure("Assigned", s.vehicles, "vehicles"),
            measure("Move", result.moved, "vehicles"),
            measure("Empty travel", result.km, "km", 1),
            measure("Modeled cost", result.cost, "USD", 2),
        ],
        chart=Chart(
            title="Placements and assumed starts",
            primary="Assigned",
            secondary="Start",
            unit="vehicles",
            bars=[
                Bar(
                    label=r["name"],
                    value=r["allocated"],
                    secondary=r["starting"],
                    zone_id=r["zone_id"],
                )
                for r in active[: c.limit]
            ],
        ),
        layer=Layer(
            title=title,
            unit="vehicles",
            marks=[
                a.mark(
                    r["zone_id"],
                    r["allocated"],
                    f"Start {r['starting']} · Combined {r['combined']}",
                )
                for r in rows
            ],
        ),
        detail={
            "rows": rows,
            "allocation": report,
            "reference": reference,
            "zone_ids": x.ids,
            "total_fleet": int((frozen + parked).sum()),
            "coverage": p.coverage,
        },
    )
