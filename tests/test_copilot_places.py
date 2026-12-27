from pathlib import Path

import numpy as np
import pytest

from backend.copilot.base import Analysis, Services
from backend.copilot.places import accessibility, population, recommend, route
from backend.snapshot import Snapshot
from geomind.copilot.contracts import PRIMARY, Chat, Decline, Intent
from geomind.copilot.planner import plan
from geomind.sites.contracts import Screen


@pytest.fixture(scope="module")
def svc():
    return Services(Snapshot(Path("data/sample/nyc")))


@pytest.fixture(scope="module")
def ask(svc):
    def send(text):
        ctx = plan(Chat(message=text), svc.geo, svc.data)
        answer = {
            Intent.ROUTE: route,
            Intent.ACCESS: accessibility,
            Intent.SITE: recommend,
            Intent.POPULATION: population,
        }[ctx.intent](Analysis(svc, ctx))
        assert PRIMARY[ctx.intent] in {c.tool for c in answer.calls}
        assert answer.status == "answered" and answer.model_dump_json() and answer.layer
        return answer

    return send


def test_routing_end_to_end(ask):
    r = ask("Calculate driving time from Times Square to JFK Airport")
    assert 1 < r.metrics[1].value < 100 and 1 < r.metrics[0].value < 180
    assert len(r.layer.line) > 100 and r.layer.credit
    assert abs(sum(b.value for b in r.chart.bars) - r.metrics[0].value) < 0.01
    assert r.layer.line == [tuple(x) for x in r.detail["routes"][0]["geometry"]["coordinates"]]
    assert r.context.area.ids == (230, 132) and "ms" not in r.detail
    assert ask("Calculate driving time from Times Square to JFK Airport").id == r.id
    dist = ask("Shortest route from Times Square to JFK")
    assert (
        dist.metrics[1].value <= r.metrics[1].value and r.metrics[0].value <= dist.metrics[0].value
    )
    assert dist.detail["metric"] == "distance"
    coord = ask("Driving time from -73.985,40.758 to -73.99,40.735")
    assert coord.metrics[0].value > 0
    with pytest.raises(Decline):
        ask("Drive from -73.985,40.758 to -73.985,40.758")
    with pytest.raises(Decline):
        ask("Drive from -73.985,40.758 to -73.112,40.735")


def test_population_support(ask, svc):
    n = ask("How many residents in NYC?")
    assert n.metrics[0].value == svc.census["totals"]["population"]
    assert len(n.layer.marks) == svc.census["mapped_tracts"]
    assert sum(m.value for m in n.layer.marks) == n.metrics[0].value
    b = ask("Population of Queens")
    assert b.metrics[0].value == svc.census["borough_population"]["Queens"]
    z = ask("How many residents live in zone 7?")
    assert z.metrics[0].value == z.layer.marks[0].value
    assert z.metrics[2].value > 0
    with pytest.raises(Decline):
        ask("Population of Newark Airport")


def test_sites_map_and_restrictions(ask, svc):
    study = ask("Find five suitable restaurant locations")
    assert study.metrics[0].value == 5 and len(study.layer.marks) == len(study.chart.bars) == 5
    ref = svc.sites.screen(Screen())
    assert study.detail["sites"] == ref["sites"][:5]
    assert study.detail["weights"] == ref["weights"]
    assert [m.value for m in study.layer.marks] == [r["score"] for r in ref["sites"][:5]]
    assert study.layer.credit and len(study.sources) >= 4
    result = ask("Recommend 3 candidate warehouse locations in Queens")
    assert all(
        r["land_use"]["storage_lots"] > 0 and r["area"] == "Queens" for r in result.detail["sites"]
    )
    restricted = ask("Find ten cafes in Brooklyn")
    assert len(restricted.layer.marks) == 8 and "Only 8" in restricted.message


def test_hospital_coverage_and_missing_support(ask, svc):
    study = ask("Which areas have insufficient hospital accessibility?")
    d = study.detail
    s = svc.sites
    gap = s.volume[s.existing["hospital"] > 600].sum()
    assert "clinical" in study.uncertainty
    assert d["supported"] == pytest.approx(s.volume.sum())
    assert d["outside"] == pytest.approx(gap)
    assert len(study.layer.marks) == 2324
    assert sum(m.value or 0 for m in study.layer.marks) == pytest.approx(gap)
    assert any(m.value is None for m in study.layer.marks)
    assert study.metrics[3].value == pytest.approx(s.people[~s.valid].sum())
    longer = ask("Show gaps in hospital access within 15 minutes")
    assert longer.metrics[0].value <= gap
    one = ask("Which areas in Queens lack pharmacy coverage within 5 minutes?")
    mask = np.array([t["borough"] == "Queens" for t in svc.tracts])[s.tract[s.valid]]
    expected = float(s.volume[mask & (s.existing["pharmacy"] > 300)].sum())
    assert one.metrics[0].value == pytest.approx(expected)
    assert all(m.label.startswith("Queens") for m in one.layer.marks)
