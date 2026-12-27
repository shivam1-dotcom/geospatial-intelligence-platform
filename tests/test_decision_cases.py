"""Release-level checks for paired case-study assumptions and feasible actions."""

import pytest

from geomind.io import fingerprint, read_json
from scripts.decisions import DATA, INPUTS, REPORT, closure, fleet


def test_all_nine_case_records():
    cases = read_json(REPORT)
    spec = read_json(INPUTS)
    assert cases["input_id"] == fingerprint(spec)
    scenarios = cases["fleet"]
    assert set(scenarios) == {"reference", "demand", "rain", "event", "fewer_cars", "budget"}
    for name, row in scenarios.items():
        expected = spec["fleet"]["reference"] | spec["fleet"]["variants"].get(name, {})
        assert expected.items() <= row["parameters"].items()
        assert row["recorded_pickups"] == scenarios["reference"]["recorded_pickups"]
        for policy in row["policies"].values():
            assert policy["vehicles"] == expected["vehicles"]
            assert policy["served"] + policy["simulated_shortfall"] == row["simulated_requests"]
            assert policy["service_rate"] == pytest.approx(
                policy["served"] / row["simulated_requests"], abs=0.000001
            )
            if name == "budget":
                assert policy["cost"] <= expected["budget"]
    assert scenarios["rain"]["simulated_requests"] == scenarios["demand"]["simulated_requests"]
    assert set(cases["facilities"]) == {"hospital", "charging", "hub"}
    for req in spec["facilities"]:
        added = cases["facilities"][req["business"]]
        assert req.items() <= added["request"].items()
        plan = added["result"]
        assert len(plan["proposed"]) == req["p"]
        for key in ["city", "delayed"]:
            geography = plan[key]
            assert geography["gained"] == pytest.approx(
                geography["scenario"]["within"] - geography["baseline"]["within"]
            )
        assert sum(site["unique_gain"] for site in plan["proposed"]) + plan[
            "overlap"
        ] == pytest.approx(plan["city"]["gained"])


def test_replay_route_avoids_requested_way():
    records = closure(read_json(INPUTS)["route"])
    previous = read_json(REPORT)["route"]
    assert records["open"]["seconds"] == pytest.approx(previous["open"]["seconds"], abs=0.005)
    assert records["closed"]["seconds"] > records["open"]["seconds"]
    assert records["closed"]["metres"] < records["open"]["metres"]


def test_replay_rain():
    from backend.snapshot import Snapshot

    options = read_json(INPUTS)["fleet"]
    record = fleet(Snapshot(DATA / "nyc"), options["reference"] | options["variants"]["rain"])
    archived = read_json(REPORT)["fleet"]["rain"]
    assert record["id"] == archived["id"]
    assert record["policies"]["robust"]["served"] == archived["policies"]["robust"]["served"]
