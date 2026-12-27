import pytest
from pydantic import ValidationError

from geomind.transport.contracts import Scenario, Stop, Tour, Vehicle
from geomind.transport.matrix import MatrixRouter
from geomind.transport.tours import baseline, locations, optimize, prepare, solve_tour, verify


def test_tsp_with_best_known_permutation(streets):
    from itertools import permutations

    job = Tour(
        stops=[Stop(id=f"job{i}", point=streets.xy(i)) for i in [1, 2, 3, 4]],
        vehicles=[Vehicle(id="truck", start=streets.xy(0))],
        scenario=Scenario(metric="distance"),
        budget_ms=200,
    )
    router = MatrixRouter(streets)
    model, _ = prepare(job, router, job.scenario.apply(streets))
    best = min(verify(model, [list(order)])["metres"] for order in permutations(range(4)))
    result = solve_tour(router, job)
    assert result["feasible"]
    selected = next(row for row in result["comparisons"] if row["policy"] == result["selected"])
    assert selected["metres"] == best
    assert result["routes"][0]["geometry"]["type"] == "LineString"
    assert [x["policy"] for x in result["comparisons"]] == [
        "ortools",
        "random",
        "nearest",
        "greedy",
    ]
    assert baseline(model, "random") == baseline(model, "random")


def test_multi_depot_with_pairs_and_windows(streets):
    req = Tour(
        stops=[
            Stop(id="pick", point=streets.xy(0), units=2, service_s=32, open_s=120, close_s=180),
            Stop(id="drop", point=streets.xy(2), units=2, delivery_of="pick", open_s=200),
            Stop(id="extra", point=streets.xy(3), units=1, service_s=50, close_s=80),
        ],
        vehicles=[
            Vehicle(id="A", start=streets.xy(0), capacity=2),
            Vehicle(id="B", start=streets.xy(3), end=streets.xy(2), capacity=1),
            Vehicle(id="off", start=(0, 0), available=False),
        ],
        budget_ms=150,
    )
    matrix = MatrixRouter(streets)
    model, _ = prepare(req, matrix, req.scenario.apply(streets))
    assert len(locations(req)[0]) == 6
    plans, _ = optimize(model)
    assert plans == [[0, 1], [2]]
    assert verify(model, plans)["feasible"]
    assert verify(model, [[1, 0], [2]])["violations"]["precedence"] == 1
    assert verify(model, [[0, 1, 2], [2]])["violations"]["visit_count"] == 1
    assert verify(model, [[2, 0, 1], []])["violations"]["capacity"] == 1
    decision = solve_tour(matrix, req)
    assert decision["unavailable"] == ["off"]
    assert decision["routes"][0]["peak_load"] == 2
    assert decision["routes"][0]["schedule"][0]["service_start_s"] == 120
    assert decision["routes"][1]["end"] == streets.xy(2)


@pytest.mark.parametrize(
    ("option", "value", "issue"),
    [("capacity", 1, "capacity"), ("max_distance_m", 5, "distance"), ("max_time_s", 1, "duration")],
)
def test_infeasible_limits(streets, option, value, issue):
    req = Tour(
        stops=[Stop(id="pickup", point=streets.xy(2), units=2)],
        vehicles=[Vehicle(id="A", start=streets.xy(0), **{option: value})],
        budget_ms=60,
    )
    result = solve_tour(MatrixRouter(streets), req)
    assert not result["feasible"] and not result["routes"] and result["selected"] is None
    assert result["comparisons"][1]["violations"][issue] == 1


def test_request_validation(streets):
    point = streets.xy(2)
    a = Stop(id="stop", point=point)
    v = Vehicle(id="A", start=point)
    for items in [
        [a, a],
        [Stop(id="missing", delivery_of="bad", point=point)],
        [a, Stop(id="wrong", units=2, delivery_of="stop", point=point)],
    ]:
        with pytest.raises(ValidationError):
            Tour(stops=items, vehicles=[v])
    with pytest.raises(ValidationError):
        Tour(stops=[a], vehicles=[v.model_copy(update={"available": False})])
    with pytest.raises(ValidationError):
        Stop(id="bad", point=point, open_s=14, close_s=13)
    with pytest.raises(ValidationError):
        Scenario(delays={15: 0.5})
    with pytest.raises(ValidationError):
        Stop(id="bad", point=(float("nan"), 0))
