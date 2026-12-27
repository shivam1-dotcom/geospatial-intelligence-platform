import numpy as np
import pytest
from pydantic import ValidationError

from geomind.fleet.contracts import Constraints, Scenario
from geomind.fleet.solver import apportion, optimize

KM = np.array([[0.0, 2.0, 5.0], [2.0, 0.0, 3.0], [5.0, 3.0, 0.0]])
CARS = np.array([8, 1, 0])
NEED = np.array([1.0, 1.0, 7.0])


def solve(**kwargs):
    return optimize(CARS, NEED, KM, KM * 3, Constraints(vehicles=9, capacity=1, **kwargs))


def test_hamilton_and_reachability() -> None:
    assert apportion(np.ones(3), 5).tolist() == [2, 2, 1]
    assert apportion(np.zeros(3), 3).tolist() == [1, 1, 1]
    plan = solve()
    assert plan.parked.tolist() == [1, 1, 7]
    assert np.array_equal(plan.matrix.sum(axis=1), CARS)
    assert plan.km == 35 and plan.moved == 7
    assert solve(max_km=0).moved == 0
    assert solve(travel_limit_min=10).matrix[0, 2] == 0
    assert solve(max_km=4).matrix[0, 2] == 0
    assert solve(minimum=2).parked.min() >= 2
    assert solve(maximum=4).parked.max() <= 4


def test_restrictions_cost_and_budget() -> None:
    closed = optimize(CARS, NEED, KM, KM * 3, Constraints(vehicles=9), closed=(2,))
    assert closed.parked[2] == 0
    assert solve(km_cost=30).moved == 0
    budget = solve(budget=12, km_cost=1, minute_cost=0)
    assert budget.cost <= 12 and np.array_equal(budget.matrix.sum(axis=1), CARS)
    assert budget.parked[2] == 2
    assert solve(budget=0).moved == 0


def test_infeasible_and_validation() -> None:
    for kwargs in (
        {"minimum": 4},
        {"maximum": 2},
        {"minimum": 1, "max_km": 0},
        {"minimum": 1, "budget": 0},
    ):
        with pytest.raises(ValueError):
            solve(**kwargs)
    for data in (
        {"vehicles": -1},
        {"speed_kmh": 0},
        {"current": {7: 1}},
        {"risk": 2},
        {"event_extra": 1},
    ):
        with pytest.raises(ValidationError):
            Scenario(index=5, **data)
    with pytest.raises(ValueError):
        optimize(CARS, NEED, KM, KM + 1, Constraints(vehicles=9))


def test_random_fleets_conserve_each_origin() -> None:
    rng = np.random.default_rng(8)
    for n in (2, 7, 20):
        xy = rng.uniform(0, 10, size=(n, 2))
        km = np.linalg.norm(xy[:, None] - xy[None, :], axis=-1)
        for _ in range(10):
            cars = rng.integers(1, 20, n)
            plan = optimize(
                cars,
                rng.uniform(0, 25, n),
                km,
                km * 3,
                Constraints(vehicles=int(cars.sum()), minimum=1),
            )
            assert np.array_equal(plan.matrix.sum(axis=1), cars)
            assert not plan.matrix[km > 5].any()
            assert plan.parked.min() >= 1
