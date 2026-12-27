"""A transportation network with rewards for marginal units of pickup capacity."""

from dataclasses import dataclass
from time import perf_counter

import numpy as np
from ortools.graph.python import min_cost_flow
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix, vstack

from geomind.fleet.contracts import Constraints


@dataclass(frozen=True)
class Allocation:
    matrix: np.ndarray
    km: float
    cost: float
    runtime: float
    method: str
    gap: float

    @property
    def parked(self) -> np.ndarray:
        return self.matrix.sum(axis=0)

    @property
    def moved(self) -> int:
        return int(self.matrix.sum() - np.trace(self.matrix))


def apportion(weights: np.ndarray, count: int) -> np.ndarray:
    """Hamilton's largest-remainder rule. Ties use stable zone order."""
    values = np.asarray(weights, dtype=float)
    if not len(values) or count < 0 or (values < 0).any() or not np.isfinite(values).all():
        raise ValueError("Invalid allocation weights")
    if values.sum() == 0:
        values = np.ones_like(values)
    fractional = count * values / values.sum()
    base = np.floor(fractional).astype(int)
    extra = count - int(base.sum())
    base[np.argsort(base - fractional, kind="stable")[:extra]] += 1
    return base


def _arcs(
    current: np.ndarray,
    goal: np.ndarray,
    eligible: np.ndarray,
    cost: np.ndarray,
    rules: Constraints,
):
    """First n nodes release supply. Next n receive vehicles before discharging to the sink."""
    n = len(current)
    fleet = rules.vehicles
    minimum = rules.minimum
    ceiling = rules.maximum or fleet
    if n * minimum > fleet or n * ceiling < fleet:
        raise ValueError("Infeasible fleet size and zone coverage")
    i, j = np.nonzero(eligible & (current[:, None] > 0))
    nodes = np.arange(n)
    start = [i]
    end = [j + n]
    bound = [current[i]]
    price = [cost[i, j]]
    # The mandatory lower-bound units are accounted for as destination demand.
    units = np.maximum(0, goal / rules.capacity - minimum)
    full = np.minimum(ceiling - minimum, np.floor(units).astype(int))
    fractional = np.clip(units - full, 0, 1)
    partial = ((fractional > 1e-9) & (full < ceiling - minimum)).astype(int)
    reward = rules.shortage_cost * rules.capacity
    for limit, benefit in (
        (full, np.full(n, reward)),
        (partial, fractional * reward),
        (ceiling - minimum - full - partial, np.zeros(n)),
    ):
        valid = limit > 0
        start.append(nodes[valid] + n)
        end.append(np.full(valid.sum(), 2 * n))
        bound.append(limit[valid])
        price.append(-benefit[valid])
    supply = np.r_[current, np.full(n, -minimum), n * minimum - fleet].astype(np.int64)
    return (
        np.concatenate(start),
        np.concatenate(end),
        np.concatenate(bound).astype(np.int64),
        np.concatenate(price),
        supply,
        len(i),
    )


def _budgeted(
    a: np.ndarray,
    b: np.ndarray,
    upper: np.ndarray,
    c: np.ndarray,
    supply: np.ndarray,
    k: int,
    budget: float,
) -> tuple[np.ndarray, float]:
    """Integral minimum-cost flow with a global expenditure constraint."""
    from threadpoolctl import threadpool_limits

    m = len(a)
    incidence = coo_matrix(
        (np.r_[np.ones(m), -np.ones(m)], (np.r_[a, b], np.tile(np.arange(m), 2))),
        shape=(len(supply), m),
    )
    costs = np.r_[c[:k], np.zeros(m - k)]
    constraints = LinearConstraint(
        vstack((incidence, coo_matrix(costs.reshape(1, -1)))).tocsc(),
        np.r_[supply, -np.inf],
        np.r_[supply, budget],
    )
    with threadpool_limits(limits=1):
        result = milp(
            c,
            integrality=np.ones(m),
            bounds=Bounds(np.zeros(m), upper),
            constraints=constraints,
            options={"time_limit": 12.0, "mip_rel_gap": 0.0001},
        )
    if result.x is None or result.status not in (0, 1):
        raise ValueError("No feasible plan found within budget and solver limits")
    return np.rint(result.x[:k]).astype(int), float(result.mip_gap or 0.0)


def optimize(
    current: np.ndarray,
    goal: np.ndarray,
    km: np.ndarray,
    minutes: np.ndarray,
    rules: Constraints,
    *,
    closed: tuple[int, ...] = (),
) -> Allocation:
    """Minimize shortfall penalty plus movement cost. A vehicle can take exactly one arc."""
    t0 = perf_counter()
    n = len(current)
    if (
        not n
        or current.shape != (n,)
        or goal.shape != (n,)
        or current.sum() != rules.vehicles
        or not np.issubdtype(current.dtype, np.integer)
        or (current < 0).any()
    ):
        raise ValueError("Initial vehicle counts must be nonnegative integers summing to the fleet")
    if (goal < 0).any() or not np.isfinite(goal).all():
        raise ValueError("Need finite nonnegative targets")
    for matrix in (km, minutes):
        if (
            matrix.shape != (n, n)
            or not np.isfinite(matrix).all()
            or (matrix < 0).any()
            or np.diag(matrix).any()
        ):
            raise ValueError("Invalid travel matrix")
    eligible = (km <= rules.max_km) & (minutes <= rules.travel_limit_min)
    if closed:
        eligible[list(closed), :] = False
        eligible[:, list(closed)] = False
        np.fill_diagonal(eligible, True)
    cost = rules.km_cost * km + rules.minute_cost * minutes
    a, b, upper, c, supply, k = _arcs(current, goal, eligible, cost, rules)
    if rules.budget is None:
        engine = min_cost_flow.SimpleMinCostFlow()
        # Rounding to a tenth of a cent makes the linear objective integral.
        engine.add_arcs_with_capacity_and_unit_cost(a, b, upper, np.rint(c * 1000).astype(np.int64))
        engine.set_nodes_supplies(np.arange(len(supply)), supply)
        status = engine.solve()
        if status != engine.OPTIMAL:
            raise ValueError("No feasible allocation. Relax travel or zone bounds.")
        flows = np.asarray(engine.flows(np.arange(k)), dtype=int)
        method = "OR-Tools minimum-cost flow"
        gap = 0.0
    else:
        flows, gap = _budgeted(a, b, upper, c, supply, k, rules.budget)
        method = "HiGHS mixed-integer flow"
    allocation = np.zeros((n, n), dtype=int)
    allocation[a[:k], b[:k] - n] = flows
    parked = allocation.sum(axis=0)
    spend = float(np.sum(allocation * cost))
    if (
        (allocation < 0).any()
        or not np.array_equal(allocation.sum(axis=1), current)
        or allocation[~eligible].any()
    ):
        raise RuntimeError("Rejected allocation due to conservation or routing violation")
    if (
        (parked < rules.minimum).any()
        or (parked > (rules.maximum or rules.vehicles)).any()
        or (rules.budget is not None and spend > rules.budget + 1e-6)
    ):
        raise RuntimeError("Rejected allocation due to coverage or budget violation")
    return Allocation(
        allocation, float(np.sum(allocation * km)), spend, perf_counter() - t0, method, gap
    )
