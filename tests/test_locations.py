from itertools import combinations
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from geomind.sites.contracts import Allocation, Screen
from geomind.sites.location import solve
from geomind.sites.rank import Decision, ahp, analyze, weights
from geomind.sites.service import Sites, preferences
from geomind.sites.types import CRITERIA


@pytest.fixture(scope="module")
def sites():
    return Sites(Path("data/sample/osm-nyc/sites"), Path("data/sample/census"))


def test_pairwise_consistency_and_validation():
    prior = np.array([1.0, 2.0, 4.0])
    w, ratio = ahp(prior[:, None] / prior[None, :])
    np.testing.assert_allclose(w, prior / 7)
    assert ratio < 0.001
    for malformed in (
        [[1, 4], [2, 1]],
        [[1, 9, 1 / 9], [1 / 9, 1, 9], [9, 1 / 9, 1]],
        [[1, 12], [1 / 12, 1]],
    ):
        with pytest.raises(ValueError):
            ahp(np.array(malformed))
    with pytest.raises(ValueError):
        weights([0.0, 0.0])
    n = len(CRITERIA)
    p = Screen(pairwise=np.ones((n, n)).tolist())
    np.testing.assert_allclose(preferences(p)[0], 1 / n)
    for wrong in [
        {"pairwise": [[1.0]]},
        {"weights": {"rent": 7}},
        {"business": "?"},
        {"weights": {"gap": -1}},
        {"include": [10], "exclude": [10]},
        {"areas": ["London"]},
    ]:
        with pytest.raises(ValidationError):
            Screen(**wrong)


def test_mixed_costs_benefits_ties_and_single_weight():
    d = Decision(
        np.array([[8.0, 2.0, 0.0], [4.0, 5.0, 0.0], [6.0, 2.0, 0.0]]), np.array([1, -1, 1])
    )
    np.testing.assert_allclose(d.normalized, [[1, 1, 0.5], [0, 0, 0.5], [0.5, 1, 0.5]])
    for method in ("topsis", "weighted"):
        w = weights(np.array([2.0, 1.0, 0.0]))
        rank = analyze(d, w, method, [66, 55, 44])
        assert rank["order"].tolist() == [0, 2, 1]
        assert rank["score"][0] == pytest.approx(1.0)
        assert rank["score"][1] == 0.0
        assert rank["win"][0] == 1.0
        equal = analyze(d, np.array([0.0, 0.0, 1.0]), method, [66, 55, 44])
        assert equal["order"].tolist() == [2, 1, 0]
        assert np.allclose(equal["score"], 0.5)
        assert np.isfinite(equal["ablation"]).all()


@pytest.mark.parametrize("objective", ["p_median", "max_cover"])
@pytest.mark.parametrize("p", [1, 2, 3])
def test_exact_against_independent_elementwise_loop(objective, p):
    rng = np.random.default_rng(53)
    seconds = rng.uniform(10, 300, (9, 30))
    pop = rng.integers(1, 150, 30)
    current = rng.uniform(20, 400, 30)
    charges = np.array([4, 8, 4, 3, 7, 2, 6, 9, 1.0])
    result = solve(
        seconds, pop, 100, p, objective, existing=current, prices=charges, budget=14, fixed=(2,)
    )
    possible = []
    for group in combinations(range(len(charges)), p):
        if 2 not in group or sum(charges[i] for i in group) > 14:
            continue
        durations = [min(current[j], *(seconds[i, j] for i in group)) for j in range(len(pop))]
        mean = sum(q * t for q, t in zip(pop, durations, strict=True)) / sum(pop)
        coverage = sum(q for q, t in zip(pop, durations, strict=True) if t <= 100)
        possible.append(
            ((mean, -coverage) if objective == "p_median" else (-coverage, mean), group)
        )
    assert result.indexes == min(possible)[1]
    assert result.admitted == len(possible) and result.spend <= 14
    assert solve(seconds, pop, 100, p, objective, prices=charges, budget=0) is None


def test_not_double_counting_and_no_order_dependency(sites):
    params = Screen(business="cafe", areas=["Queens"])
    first = sites.screen(params)
    assert len(first["sites"]) == 8 and first["stability"]["samples"] == 512
    assert first == sites.screen(params)
    order = [s["id"] for s in first["sites"]]
    gap = sites.screen(
        params.model_copy(update={"weights": {k: float(k == "gap") for k in CRITERIA}})
    )
    assert gap["sites"][0]["values"]["gap"] == max(x["values"]["gap"] for x in first["sites"])
    one, two = [sites.layer("cafe", [key], 10) for key in order[:2]]
    both = sites.layer("cafe", order[:2], 10)
    assert (
        max(one["newly_covered"], two["newly_covered"])
        <= both["newly_covered"]
        <= one["newly_covered"] + two["newly_covered"]
    )
    assert both["newly_covered"] == pytest.approx(
        np.dot(both["support"], [x or 0 for x in both["gain"]]), abs=30.0
    )
    assert {dot["role"] for dot in both["nearby"]} <= {"peer", "complement"}


def test_hard_constraints_and_cost_scenarios(sites):
    ids = list(sites.ids)[:4]
    prices = dict(zip(ids, [900, 400, 600, 100], strict=True))
    a = Allocation(
        p=2, business="hub", fixed=[ids[0]], include=ids, monthly_costs=prices, monthly_budget=1000
    )
    result = sites.allocate(a)
    assert result["feasible"] and set(result["best"]["ids"]) == {ids[0], ids[3]}
    assert result["best"]["monthly_cost"] == 1000 and result["admissible_sets"] == 1
    assert not sites.allocate(a.model_copy(update={"monthly_budget": 990}))["feasible"]
    with pytest.raises(ValueError):
        sites.screen(Screen(monthly_costs={ids[0]: 1}))
    with pytest.raises(ValueError):
        sites.screen(Screen(include=[1]))
    with pytest.raises(ValueError):
        sites.allocate(Allocation(fixed=[ids[0]], exclude=[ids[0]]))
    with pytest.raises(ValidationError):
        Allocation(monthly_budget=1)
    with pytest.raises(ValidationError):
        Allocation(p=2, fixed=ids)
