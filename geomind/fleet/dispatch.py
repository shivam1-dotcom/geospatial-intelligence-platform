"""Plan with issue-time quantities only. Score later with a separate event generator."""

from dataclasses import dataclass

import numpy as np
from pyproj import Transformer
from scipy.spatial.distance import cdist

from geomind.fleet.contracts import Policy, Scenario
from geomind.fleet.solver import Allocation, apportion, optimize


@dataclass(frozen=True)
class Inputs:
    ids: list[int]
    starting: np.ndarray
    point: np.ndarray
    upper: np.ndarray
    history: np.ndarray
    km: np.ndarray
    minutes: np.ndarray
    closed: tuple[int, ...]
    factors: np.ndarray


def prepare(
    s: Scenario,
    ids: list[int],
    coordinates: np.ndarray,
    lagged_arrivals: np.ndarray,
    forecast: np.ndarray,
    upper: np.ndarray,
    historical: np.ndarray,
) -> Inputs:
    n = len(ids)
    if (
        len(set(ids)) != n
        or coordinates.shape != (n, 2)
        or any(v.shape != (n,) for v in (forecast, upper, historical, lagged_arrivals))
    ):
        raise ValueError("Inconsistent zone inputs")
    if not all(
        np.isfinite(a).all() for a in (forecast, upper, historical, lagged_arrivals, coordinates)
    ):
        raise ValueError("Incomplete history or forecast. Select a covered issue.")
    if (
        (forecast < 0).any()
        or (upper < forecast).any()
        or (historical < 0).any()
        or (lagged_arrivals < 0).any()
    ):
        raise ValueError("Invalid demand or stock")
    if (
        set(s.current or {}).difference(ids)
        or set(s.closed_zones).difference(ids)
        or (s.event_zone is not None and s.event_zone not in ids)
    ):
        raise ValueError("Unknown zone in scenario")
    if s.current is not None:
        starting = np.array([s.current.get(i, 0) for i in ids], dtype=int)
    else:
        # Lagged dropoffs are a proxy distribution, not observed vacant vehicles.
        starting = apportion(lagged_arrivals, s.vehicles)
    x, y = Transformer.from_crs(4326, 32618, always_xy=True).transform(*coordinates.T)
    xy = np.column_stack((x, y))
    km = cdist(xy, xy) * s.detour / 1000
    minutes = 60 * km / s.speed_kmh * s.slowdown
    factors = np.full(n, s.volume_multiplier, dtype=float)
    if s.event_zone is not None:
        factors[ids.index(s.event_zone)] *= 1 + s.event_extra
    return Inputs(
        ids,
        starting,
        forecast * factors,
        upper * factors,
        historical * factors,
        km,
        minutes,
        tuple(ids.index(i) for i in s.closed_zones),
        factors,
    )


def plan(data: Inputs, s: Scenario, policy: Policy) -> Allocation:
    if policy == "stay":
        if (data.starting < s.minimum).any() or (
            s.maximum is not None and (data.starting > s.maximum).any()
        ):
            raise ValueError("Current stock violates the requested coverage bounds")
        return Allocation(np.diag(data.starting), 0, 0, 0, "No repositioning", 0.0)
    if policy == "uniform":
        goal = apportion(np.ones(len(data.ids)), s.vehicles) * s.capacity
    elif policy == "historical":
        goal = data.history
    elif policy == "forecast":
        goal = data.point
    elif policy == "robust":
        goal = data.point + s.risk * (data.upper - data.point)
    else:
        raise ValueError("Unknown allocation policy")
    # Arrivals at or after the end of the horizon cannot serve this period.
    limits = s.model_copy(update={"travel_limit_min": min(s.travel_limit_min, s.horizon - 1e-6)})
    return optimize(data.starting, goal, data.km, data.minutes, limits, closed=data.closed)


def summarize(
    plan: Allocation, data: Inputs, s: Scenario, policy: Policy, *, detail: bool = False
) -> dict:
    alloc = plan.parked
    capacity = alloc * s.capacity
    short = np.maximum(0, data.point - capacity)
    metrics = {
        "policy": policy,
        "method": plan.method,
        "vehicles": int(alloc.sum()),
        "moved": plan.moved,
        "empty_km": round(plan.km, 3),
        "cost": round(plan.cost, 2),
        "estimated_shortfall": round(float(short.sum()), 2),
        "covered_zones": int((alloc > 0).sum()),
        "min_coverage": int(alloc.min()),
        "max_coverage": int(alloc.max()),
        "solver_ms": round(1000 * plan.runtime, 2),
        "optimality_gap": plan.gap,
        "estimated_extra_cars": int(np.ceil(short / s.capacity).sum()),
    }
    if detail:
        arcs = [
            {
                "origin": data.ids[i],
                "destination": data.ids[j],
                "cars": int(plan.matrix[i, j]),
                "km": round(float(data.km[i, j]), 3),
                "minutes": round(float(data.minutes[i, j]), 2),
            }
            for i, j in zip(*np.nonzero(plan.matrix), strict=True)
            if i != j
        ]
        metrics.update(
            starting=data.starting.tolist(),
            allocated=alloc.tolist(),
            expected=data.point.round(3).tolist(),
            shortfall=short.round(2).tolist(),
            moves=sorted(arcs, key=lambda a: (-a["cars"], a["origin"], a["destination"])),
        )
    return metrics
