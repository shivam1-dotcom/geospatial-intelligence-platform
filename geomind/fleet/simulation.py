"""Paired, discrete-event replay. Request times, vehicle supply and service are simulated."""

import heapq
from dataclasses import dataclass

import numpy as np

from geomind.fleet.contracts import POLICIES, Scenario
from geomind.fleet.dispatch import Inputs, plan, summarize
from geomind.fleet.solver import Allocation


@dataclass(frozen=True)
class Events:
    at: np.ndarray
    origin: np.ndarray
    destination: np.ndarray
    duration: np.ndarray


def generate(
    quarter_hours: np.ndarray, training_flows: list[dict], inputs: Inputs, s: Scenario
) -> Events:
    """Draw service times and destinations from pre-validation OD summaries only."""
    if (
        quarter_hours.shape != (s.horizon // 15, len(inputs.ids))
        or not np.isfinite(quarter_hours).all()
        or (quarter_hours < 0).any()
    ):
        raise ValueError("Missing or invalid realized comparison window")
    rng = np.random.default_rng(s.seed)
    q = quarter_hours * inputs.factors[None, :]
    counts = np.floor(q).astype(int) + (rng.random(q.shape) < (q % 1))
    if counts.sum() > 200000:
        raise ValueError("Excessive scenario volume")
    tick, z = np.unravel_index(np.repeat(np.arange(counts.size), counts.ravel()), counts.shape)
    at = 15 * (tick + rng.random(len(tick)))
    by_origin: dict[int, list[dict]] = {}
    for row in training_flows:
        by_origin.setdefault(row["origin"], []).append(row)
    # The fallback is a same-zone 18-minute service when no training OD exists.
    dest = z.copy()
    mean = np.full(len(z), 18.0)
    key = {v: i for i, v in enumerate(inputs.ids)}
    for k in np.unique(z):
        rows = by_origin.get(inputs.ids[k], [])
        if rows:
            w = np.array([r["trips"] for r in rows], dtype=float)
            idx = np.flatnonzero(z == k)
            choose = rng.choice(len(rows), size=len(idx), p=w / w.sum())
            dest[idx] = np.array([key[r["destination"]] for r in rows])[choose]
            mean[idx] = np.array([r["mean_minutes"] or 18.0 for r in rows])[choose]
    variance = np.log1p(s.duration_cv**2)
    duration = (
        np.clip(
            rng.lognormal(np.log(np.maximum(mean, 1)) - variance / 2, np.sqrt(variance)), 3, 120
        )
        * s.slowdown
    )
    order = np.argsort(at, kind="stable")
    return Events(at[order], z[order], dest[order], duration[order])


def replay(events: Events, allocation: Allocation, travel: np.ndarray, horizon: int) -> dict:
    """One min-heap per destination stores absolute next-available vehicle minutes."""
    n = len(travel)
    free: list[list[float]] = [[] for _ in range(n)]
    moving_time = 0.0
    for i, j in zip(*np.nonzero(allocation.matrix), strict=True):
        count = int(allocation.matrix[i, j])
        free[j].extend([float(travel[i, j])] * count)
        moving_time += count * float(travel[i, j])
    for queue in free:
        heapq.heapify(queue)
    served = 0
    busy = 0.0
    unmet = np.zeros(n, dtype=int)
    for t, i, j, minutes in zip(
        events.at, events.origin, events.destination, events.duration, strict=True
    ):
        if free[i] and free[i][0] <= t:
            heapq.heappop(free[i])
            heapq.heappush(free[j], float(t + minutes))
            served += 1
            busy += float(min(minutes, horizon - t))
        else:
            unmet[i] += 1
    cars = int(allocation.matrix.sum())
    available = cars * horizon
    if (
        sum(map(len, free)) != cars
        or served + unmet.sum() != len(events.at)
        or busy + moving_time > available + 1e-5
    ):
        raise RuntimeError("Simulation accounting failed")
    return {
        "requests": len(events.at),
        "served": served,
        "simulated_shortfall": int(unmet.sum()),
        "service_rate": round(served / len(events.at), 6) if len(events.at) else None,
        "utilization": round(busy / available, 6),
        "moving_share": round(moving_time / available, 6),
    }


def compare(
    inputs: Inputs, scenario: Scenario, observed: np.ndarray, training_flows: list[dict]
) -> dict:
    events = generate(observed, training_flows, inputs, scenario)
    outcomes = []
    excluded = []
    for policy in POLICIES:
        try:
            decision = plan(inputs, scenario, policy)
        except ValueError as exc:
            if policy != "stay":
                raise
            excluded.append({"policy": policy, "reason": str(exc)})
            continue
        metrics = summarize(decision, inputs, scenario, policy)
        outcomes.append(metrics | replay(events, decision, inputs.minutes, scenario.horizon))
    return {
        "observed_pickups": int(observed.sum()),
        "simulated_requests": len(events.at),
        "results": outcomes,
        "excluded": excluded,
    }
