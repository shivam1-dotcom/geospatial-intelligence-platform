"""Constrained route plans with independent schedule reconstruction and baseline policies."""

import math
import random
import time
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from geomind.transport.contracts import Point, Tour
from geomind.transport.matrix import Legs, MatrixRouter
from geomind.transport.network import Network
from geomind.transport.search import Costs, PathResult, describe

Plans = list[list[int]]
BLOCKED = 10**9


def _integer(values: np.ndarray) -> np.ndarray:
    return np.ceil(np.where(np.isfinite(values), values, BLOCKED)).astype(np.int64)


@dataclass(frozen=True)
class Model:
    job: Tour
    starts: list[int]
    ends: list[int]
    travel: np.ndarray
    distance: np.ndarray
    objective: np.ndarray
    legs: Legs


def locations(job: Tour) -> tuple[list[Point], list[int], list[int]]:
    points = [s.point for s in job.stops]
    depots: dict[Point, int] = {}

    def add(point: Point) -> int:
        if point not in depots:
            depots[point] = len(points)
            points.append(point)
        return depots[point]

    starts = [add(v.start) for v in job.fleet]
    ends = [add(v.end or v.start) for v in job.fleet]
    return points, starts, ends


def prepare(job: Tour, router: MatrixRouter, scenario: Costs) -> tuple[Model, list[dict]]:
    points, starts, ends = locations(job)
    snaps = [router.net.snap(p) for p in points]
    legs = router.matrix([n for n, _ in snaps], scenario)
    travel = _integer(legs.seconds)
    distance = _integer(legs.metres)
    model = Model(
        job, starts, ends, travel, distance, travel if scenario.metric == "time" else distance, legs
    )
    return model, [
        {"point": p, "junction": router.net.xy(n), "offset_m": round(m, 1)}
        for p, (n, m) in zip(points, snaps, strict=True)
    ]


def optimize(model: Model) -> tuple[Plans | None, int]:
    """A bounded OR-Tools search. Return the solver status even if no incumbent was found."""
    job = model.job
    fleet = job.fleet
    n = len(model.travel)
    manager = pywrapcp.RoutingIndexManager(n, len(fleet), model.starts, model.ends)
    routing = pywrapcp.RoutingModel(manager)
    durations = model.travel.copy()
    for i, stop in enumerate(job.stops):
        durations[i] += stop.service_s
    # Register integer matrices directly. This avoids Python callbacks for every candidate arc.
    cost = routing.RegisterTransitMatrix(model.objective.tolist())
    travel = routing.RegisterTransitMatrix(durations.tolist())
    distance = routing.RegisterTransitMatrix(model.distance.tolist())
    changes = [s.change for s in job.stops] + [0] * (n - len(job.stops))
    load = routing.RegisterUnaryTransitVector(changes)
    routing.SetArcCostEvaluatorOfAllVehicles(cost)
    routing.AddDimensionWithVehicleCapacity(load, 0, [v.capacity for v in fleet], True, "Capacity")
    routing.AddDimensionWithVehicleCapacity(
        distance, 0, [v.max_distance_m for v in fleet], True, "Distance"
    )
    routing.AddDimension(travel, 172800, 172800, False, "Time")
    clock = routing.GetDimensionOrDie("Time")
    for i, stop in enumerate(job.stops):
        clock.CumulVar(manager.NodeToIndex(i)).SetRange(stop.open_s, stop.close_s)
    for k, vehicle in enumerate(fleet):
        routing.SetVehicleUsedWhenEmpty(True, k)
        clock.CumulVar(routing.Start(k)).SetValue(vehicle.start_s)
        clock.CumulVar(routing.End(k)).SetRange(
            vehicle.start_s, vehicle.start_s + vehicle.max_time_s
        )
    if job.pairs:
        # Same-place visits can take zero time, so use an explicit visit order dimension.
        routing.AddConstantDimension(1, n + 1, True, "Order")
        position = routing.GetDimensionOrDie("Order")
        for a, b in job.pairs.items():
            source, target = manager.NodeToIndex(a), manager.NodeToIndex(b)
            routing.AddPickupAndDelivery(source, target)
            routing.solver().Add(routing.VehicleVar(source) == routing.VehicleVar(target))
            routing.solver().Add(position.CumulVar(source) < position.CumulVar(target))
    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    )
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.FromMilliseconds(job.budget_ms)
    params.solution_limit = 250
    solution = routing.SolveWithParameters(params)
    status = int(routing.status())
    if not solution:
        return None, status
    plans: Plans = []
    for k in range(len(fleet)):
        cursor = routing.Start(k)
        visits = []
        while not routing.IsEnd(cursor):
            cursor = solution.Value(routing.NextVar(cursor))
            if not routing.IsEnd(cursor):
                visits.append(manager.IndexToNode(cursor))
        plans.append(visits)
    return plans, status


def check_route(model: Model, k: int, visits: list[int]) -> dict:
    """Replay earliest feasible service, independent of solver dimensions and slack values."""
    v = model.job.fleet[k]
    elapsed = v.start_s
    cargo = peak = total = duration = wait = 0
    times = []
    problems = []
    path = [model.starts[k], *visits, model.ends[k]]
    for seq, (i, j) in enumerate(pairwise(path)):
        travel = int(model.travel[i, j])
        if travel >= BLOCKED:
            problems.append("unreachable")
            break
        total += int(model.distance[i, j])
        duration += travel
        elapsed += travel
        if seq == len(visits):
            break
        stop = model.job.stops[j]
        begin = max(elapsed, stop.open_s)
        if begin > stop.close_s:
            problems.append("window")
        wait += begin - elapsed
        cargo += stop.change
        peak = max(peak, cargo)
        if cargo < 0 or cargo > v.capacity:
            problems.append("capacity")
        times.append(
            {
                "id": stop.id,
                "arrival_s": elapsed,
                "service_start_s": begin,
                "departure_s": begin + stop.service_s,
                "load": cargo,
                "point": stop.point,
            }
        )
        elapsed = begin + stop.service_s
    if total > v.max_distance_m:
        problems.append("distance")
    if elapsed - v.start_s > v.max_time_s:
        problems.append("duration")
    return {
        "vehicle": v.id,
        "schedule": times,
        "peak_load": peak,
        "wait_s": wait,
        "end_s": elapsed,
        "duty_s": elapsed - v.start_s,
        "metres": total,
        "seconds": duration,
        "violations": problems,
    }


def verify(model: Model, plans: Plans) -> dict:
    if len(plans) != len(model.starts):
        raise ValueError("Unexpected vehicle assignment")
    routes = [check_route(model, k, plan) for k, plan in enumerate(plans)]
    problems = [p for route in routes for p in route["violations"]]
    counts = Counter(i for plan in plans for i in plan)
    positions = {j: (k, p) for k, plan in enumerate(plans) for p, j in enumerate(plan)}
    for i in range(len(model.job.stops)):
        if counts[i] != 1:
            problems.append("visit_count")
    for a, b in model.job.pairs.items():
        if (
            a not in positions
            or b not in positions
            or positions[a][0] != positions[b][0]
            or positions[a][1] >= positions[b][1]
        ):
            problems.append("precedence")

    def total(key: str) -> int | None:
        return None if "unreachable" in problems else sum(r[key] for r in routes)

    return {
        "feasible": not problems,
        "violations": dict(Counter(problems)),
        "violation_count": len(problems),
        "seconds": total("seconds"),
        "metres": total("metres"),
        "duty_s": total("duty_s"),
        "used": sum(bool(plan) for plan in plans),
        "routes": routes,
    }


def baseline(model: Model, method: str) -> Plans:
    """Keep paired stops together. Use the same distance, time and vehicle constraints for scoring."""
    job = model.job
    result: Plans = [[] for _ in model.starts]
    pairs = job.pairs
    batches = [
        [i, pairs[i]] if i in pairs else [i] for i, s in enumerate(job.stops) if not s.delivery_of
    ]
    if method == "random":
        rng = random.Random(job.seed)
        rng.shuffle(batches)
        for batch in batches:
            rng.choice(result).extend(batch)
        return result
    if method not in ("greedy", "nearest"):
        raise ValueError("Unknown baseline")

    def options():
        for idx, batch in enumerate(batches):
            for k, plan in enumerate(result):
                positions = range(len(plan) + 1) if method == "greedy" else [len(plan)]
                for at in positions:
                    i = plan[at - 1] if at else model.starts[k]
                    j = plan[at] if at < len(plan) else model.ends[k]
                    value = int(model.objective[i, batch[0]])
                    if method == "greedy":
                        value += sum(int(model.objective[a, b]) for a, b in pairwise([*batch, j]))
                        value -= int(model.objective[i, j])
                    trial = plan[:at] + batch + plan[at:]
                    violations = len(check_route(model, k, trial)["violations"])
                    yield violations, value, idx, k, at

    while batches:
        _, _, idx, k, at = min(options())
        result[k][at:at] = batches.pop(idx)
    return result


def solve_tour(router: MatrixRouter, job: Tour) -> dict:
    start = time.perf_counter()
    scenario = job.scenario.apply(router.net)
    model, snaps = prepare(job, router, scenario)
    matrix_ms = round((time.perf_counter() - start) * 1000, 3)
    comparisons = []
    winner = None
    plan: Plans | None = None
    lowest = math.inf
    key = "seconds" if scenario.metric == "time" else "metres"
    status = None
    for name in ("ortools", "random", "nearest", "greedy"):
        tic = time.perf_counter()
        candidate: Plans | None
        if name == "ortools":
            candidate, status = optimize(model)
        else:
            candidate = baseline(model, name)
        if candidate is not None:
            checked = verify(model, candidate)
            if name == "ortools" and not checked["feasible"]:
                raise RuntimeError("Rejected infeasible solver output")
            checked.pop("routes")
            if checked["feasible"] and checked[key] < lowest:
                lowest = checked[key]
                winner, plan = name, candidate
        else:
            checked = {
                "feasible": False,
                "violations": {},
                "violation_count": None,
                "seconds": None,
                "metres": None,
                "duty_s": None,
                "used": None,
            }
        comparisons.append(
            {"policy": name, "ms": round((time.perf_counter() - tic) * 1000, 3), **checked}
        )
    routes = []
    if plan is not None:
        routes = verify(model, plan)["routes"]
        for k, visits in enumerate(plan):
            order = [model.starts[k], *visits, model.ends[k]]
            routes[k]["geometry"] = geometry(router.net, scenario, model.legs, order)
            routes[k]["start"] = job.fleet[k].start
            routes[k]["end"] = job.fleet[k].end or job.fleet[k].start
    return {
        "selected": winner,
        "feasible": winner is not None,
        "objective": key,
        "matrix_ms": matrix_ms,
        "solver_status": status,
        "routes": routes,
        "comparisons": comparisons,
        "snaps": snaps,
        "unavailable": [v.id for v in job.vehicles if not v.available],
        "note": "Best independently feasible plan found. Durations and metres round up per leg. Service starts within each window. Turns reset at stops.",
    }


def geometry(net: Network, scenario: Costs, legs: Legs, order: list[int]) -> dict | None:
    edges = tuple(edge for a, b in pairwise(order) for edge in legs.paths[a, b].edges)
    return describe(net, PathResult(edges, 0, "sparse"), scenario, detail=False)["geometry"]
