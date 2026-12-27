from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.planning import evaluate, inputs
from backend.snapshot import Snapshot
from geomind.fleet.contracts import Scenario
from geomind.fleet.dispatch import plan
from geomind.fleet.simulation import Events, replay
from geomind.fleet.solver import Allocation


def test_wait_for_reposition_and_release() -> None:
    movement = Allocation(np.array([[0, 1], [0, 0]]), 1, 1, 1, "fixture", 0)
    travel = np.array([[0, 2], [2, 0]])
    events = Events(
        np.array([1.0, 2.0, 3.0, 6.0]),
        np.array([1, 1, 0, 0]),
        np.array([0, 0, 1, 1]),
        np.full(4, 4.0),
    )
    result = replay(events, movement, travel, 10)
    assert result["served"] == 2 and result["simulated_shortfall"] == 2
    assert result["moving_share"] == 0.2 and result["utilization"] == 0.8


def test_issue_time_dispatch_and_matched_policies() -> None:
    data = Snapshot(Path("data/sample/nyc"))
    i = data.meta["default_index"]
    scenario = Scenario(index=i, vehicles=500, horizon=30)
    x = inputs(data, scenario)
    baseline = plan(x, scenario, "robust")
    data.pickups = data.pickups.copy()
    data.arrivals = data.arrivals.copy()
    data.pickups[i:] = 20
    data.arrivals[i - 1 :] = 0
    replan = plan(inputs(data, scenario), scenario, "robust")
    assert np.array_equal(baseline.matrix, replan.matrix)
    for _ in range(2):
        result = evaluate(data, scenario, simulation=True)
        outcomes = result["comparison"]["results"]
        assert len(outcomes) == 5
        assert all(
            row["served"] + row["simulated_shortfall"] == 20 * 2 * len(data.ids) for row in outcomes
        )
        assert all(row["vehicles"] == 500 for row in outcomes)
        assert all(0 <= row["utilization"] + row["moving_share"] <= 1.000001 for row in outcomes)
        if _ == 0:
            services = [row["served"] for row in outcomes]
        else:
            assert services == [row["served"] for row in outcomes]


def test_api_dispatch() -> None:
    with TestClient(create_app()) as c:
        index = c.app.state.data.meta["default_index"]
        body = {"index": index, "vehicles": 100, "current": {"230": 100}, "closed_zones": [230]}
        a = c.post("/api/v1/fleet/allocate", json=body)
        assert a.status_code == 200 and a.json()["allocation"]["moved"] == 0
        sim = c.post(
            "/api/v1/simulation/compare",
            json={"index": index, "vehicles": 1200, "volume_multiplier": 1.2},
        )
        assert sim.status_code == 200 and len(sim.json()["comparison"]["results"]) == 5
        comparison = sim.json()["comparison"]
        assert comparison["reference"]["requests"] == comparison["observed_pickups"]
        assert comparison["simulated_requests"] > comparison["reference"]["requests"]
        for invalid in (
            {"vehicles": 0},
            {"index": 0},
            {"event_zone": 0},
            {"minimum": 9},
            {"current": {"1": 2}},
        ):
            response = c.post("/api/v1/fleet/allocate", json={"index": index} | invalid)
            assert response.status_code == 422


def test_input_errors() -> None:
    data = Snapshot(Path("data/sample/nyc"))
    with pytest.raises(ValueError):
        inputs(data, Scenario(index=data.meta["default_index"], closed_zones=[999]))
