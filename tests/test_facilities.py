"""Reconcile expansion results on the shipped NYC travel surface."""

from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from backend.api import create_app
from geomind.cli import app
from geomind.facilities import Expansion, compare
from geomind.io import read_json
from geomind.sites.service import Sites

ROOT = Path("data/sample")


@pytest.fixture(scope="module")
def sites():
    return Sites(ROOT / "osm-nyc/sites", ROOT / "census")


@pytest.mark.parametrize(
    ("business", "direction"),
    [("hospital", "inbound"), ("charging", "inbound"), ("hub", "outbound")],
)
def test_attribution_coverage_and_direction(sites, business, direction):
    req = Expansion(business=business, p=2, minutes=8, areas=["Queens"], delay_factor=1.5)
    trial = compare(sites, req)
    outcome = trial.result
    assert outcome and trial.direction == direction
    assert outcome.sets_evaluated == 28
    assert len(outcome.proposed) == 2
    assert outcome.city.population == pytest.approx(sites.meta["support"]["supported_population"])
    assert all(site.area == "Queens" for site in outcome.proposed)
    # Independent check against every supported unit, with the correct direction.
    times = sites.times[direction][[sites.ids[s.id] for s in outcome.proposed]].astype("float64")
    base = sites.existing[business].astype("float64")
    after = np.minimum(base, times.min(axis=0))
    weights = sites.volume
    for change, factor in ((outcome.city, 1), (outcome.delayed, 1.5)):
        for model, arr in [(change.baseline, base), (change.scenario, after)]:
            assert model.within == pytest.approx(weights[arr * factor <= 480].sum())
            assert model.mean_minutes == pytest.approx(
                np.average(arr * factor, weights=weights) / 60
            )
        assert change.gained == pytest.approx(change.scenario.within - change.baseline.within)
        assert change.saved_minutes_per_person >= 0
    assert len(outcome.boroughs) == 5
    assert sum(d.gained for d in outcome.boroughs.values()) == pytest.approx(outcome.city.gained)
    assert outcome.overlap + sum(s.unique_gain for s in outcome.proposed) == pytest.approx(
        outcome.city.gained
    )
    layer = sites.layer(business, [p.id for p in outcome.proposed], 8, True)
    assert layer["newly_covered"] == pytest.approx(outcome.city.gained)
    assert layer["access"]["share"] == pytest.approx(outcome.city.scenario.share)


def test_budget_enforced_and_sites_fixed(sites):
    a, b = sorted(sites.ids)[:2]
    req = Expansion(
        business="charging",
        p=2,
        unit_cost=200,
        monthly_costs={a: 50, b: 25},
        monthly_budget=75,
        fixed=[a],
        objective="p_median",
    )
    result = compare(sites, req)
    assert result.result and result.result.monthly_cost == 75
    assert sorted(r.id for r in result.result.proposed) == [a, b]
    assert result.result.admissible_sets == 1
    rejected = compare(sites, req.model_copy(update={"monthly_budget": 74}))
    assert (
        rejected.id != result.id
        and not rejected.feasible
        and rejected.result is None
        and rejected.reason
    )
    with pytest.raises(ValueError, match="Complete"):
        compare(sites, Expansion(business="hub", monthly_costs={a: 10}))
    with pytest.raises(ValueError, match="eligible"):
        compare(sites, Expansion(business="hub", monthly_costs={1: 10}))


def test_same_support_for_delays_and_cost_neutrality(sites):
    first = compare(sites, Expansion(business="hub", delay_factor=1))
    second = compare(sites, Expansion(business="hub", unit_cost=100, delay_factor=2))
    assert first.result and second.result and first.id != second.id
    assert first.result.city == first.result.delayed == second.result.city
    assert first.result.proposed == second.result.proposed
    assert second.result.delayed.scenario.within <= second.result.city.scenario.within


def test_scenario_cli_api_parity_and_validation(tmp_path):
    saved = tmp_path / "expansion.json"
    path = Path("examples/extra-hospitals.json")
    status = CliRunner().invoke(app, ["sites", "expand", str(path), "--output", str(saved)])
    assert status.exit_code == 0, status.output
    with TestClient(create_app()) as client:
        endpoint = "/api/v1/simulation/facilities"
        payload = read_json(path)
        response = client.post(endpoint, json=payload)
        assert response.status_code == 200 and response.json() == read_json(saved)
        assert response.json()["result"]["sets_evaluated"] == 9880
        for invalid in [
            {"business": "unsupported"},
            {"p": 4},
            {"fixed": [1, 1]},
            {"areas": ["Atlantis"]},
            {"monthly_budget": 100},
            {"fixed": [1]},
            {"delay_factor": 0.9},
            {"cost": 9},
        ]:
            assert client.post(endpoint, json=payload | invalid).status_code == 422
