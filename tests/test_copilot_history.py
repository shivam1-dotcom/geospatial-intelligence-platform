from pathlib import Path

import numpy as np
import pytest

from backend.copilot.base import Analysis, Services
from backend.copilot.history import hotspots, observation, spatial
from backend.snapshot import Snapshot
from geomind.copilot.contracts import PRIMARY, Chat, Decline, Intent, Tool
from geomind.copilot.database import Unavailable
from geomind.copilot.planner import plan
from geomind.geospatial.operations import distance_m


@pytest.fixture(scope="module")
def svc():
    return Services(Snapshot(Path("data/sample/nyc")))


@pytest.fixture(scope="module")
def ask(svc):
    def send(text, **kwargs):
        ctx = plan(Chat(message=text, **kwargs), svc.geo, svc.data)
        method = {Intent.HOTSPOTS: hotspots, Intent.SPATIAL: spatial}.get(ctx.intent, observation)
        result = method(Analysis(svc, ctx))
        assert (
            result.status == "answered"
            and result.sources
            and result.uncertainty
            and len(result.id) == 16
        )
        assert PRIMARY[ctx.intent] in {c.tool for c in result.calls}
        assert result.model_dump_json()
        return result

    return send


def test_counts_reconcile_with_full_panel_and_chart(ask, svc):
    result = ask("How many Yellow Taxi pickups were recorded?")
    assert result.metrics[0].value == svc.data.pickups.sum(dtype=np.int64)
    assert len(result.layer.marks) == 263 and len(result.chart.bars) == 5
    assert sum(m.value for m in result.layer.marks) == result.metrics[0].value
    assert result.metrics[2].value == 182
    assert result.id == ask("Count recorded trips").id
    sql = [c for c in result.calls if c.tool == Tool.SQL]
    assert len(sql) == 2 and all(c.parameters["timeout_ms"] == 2500 for c in sql)
    assert all(
        c.parameters["sql"].startswith("SELECT ") and "?" in c.parameters["sql"] for c in sql
    )


def test_comparison_per_day_and_weekpart(ask, svc):
    answer = ask("Compare transportation patterns in Brooklyn and Queens in March")
    assert answer.chart.secondary == "Weekend" and answer.chart.unit == "pickups/day"
    for item, bar in zip(answer.detail["rows"], answer.chart.bars, strict=True):
        ids = [z["key"] for z in svc.data.zones if z["borough"] == item["borough"]]
        day_total = svc.data.pickups[60 * 96 : 91 * 96 - 4, ids].sum(dtype=np.int64)
        assert item["pickups"] == day_total
        assert bar.value * 21 + bar.secondary * 10 == pytest.approx(day_total)
    result = ask("Compare JFK vs LaGuardia")
    assert {b.zone_id for b in result.chart.bars} == {132, 138}
    weekends = ask("Compare weekdays and weekends in Queens")
    assert sum(m.value for m in weekends.metrics[:2]) == sum(
        z["pickups"] for z in svc.data.zones if z["borough"] == "Queens"
    )
    sat = ask("Pickups on weekends from June 1 through June 7")
    assert sat.metrics[1].value == 2 and sat.metrics[0].value == svc.data.pickups[
        14588 : 14588 + 192
    ].sum(dtype=np.int64)
    with pytest.raises(Decline):
        ask("Compare weekday and weekend taxi demand on June 1")
    with pytest.raises(Decline):
        ask("Weekday pickups on June 2")


def test_daily_aggregation_and_report_drilldown(ask):
    detail = ask("Report for the selected neighbourhood in March", selected=(230,))
    assert {Tool.REPORT, Tool.MAP, Tool.STATS, Tool.COMPARE, Tool.SQL} == {
        c.tool for c in detail.calls
    }
    assert len(detail.detail["sections"]) == 3 and len(detail.detail["daily"]) == 31
    assert len(detail.chart.bars) == 16 and len(detail.layer.marks) == 1
    assert detail.detail["daily"][9]["observed"] == 92
    assert sum(r["pickups"] for r in detail.detail["daily"]) == detail.metrics[0].value
    assert ask("Brief for Brooklyn").detail["sections"][1]["text"].endswith("of pickups.")
    daily = ask("Daily trend of pickups in zone 7 from May 6 through May 8")
    assert [r["pickups"] for r in daily.detail["rows"]] == [b.value for b in daily.chart.bars]
    assert len(ask("Report for JFK on May 1").chart.bars) == 1
    assert len(ask("Map pickups in Brooklyn").layer.marks) > 5
    assert len(ask("Show top 3 zones by pickups").chart.bars) == 3
    assert len(ask("Show pickups by borough").chart.bars) > 1


def test_unknown_coverage_refuses_false_totals(ask, svc, monkeypatch):
    original = svc.db.run

    def bad(q):
        a = original(q)
        a.rows[0]["observed"] -= 1
        return a

    monkeypatch.setattr(svc.db, "run", bad)
    with pytest.raises(Unavailable):
        ask("Total rides in March")


def test_spatial_point_anchor_and_no_matches(ask, svc):
    result = ask("Which zone contains -73.985, 40.758?")
    assert result.layer.marks[0].zone_id == 230
    point = ask("Show nearest 4 zones to -73.985, 40.758")
    assert len(point.detail["rows"]) == 4
    for row in point.detail["rows"]:
        coords = tuple(svc.data.anchors[svc.data.lookup[row["zone_id"]]])
        assert row["distance_m"] == pytest.approx(distance_m((-73.985, 40.758), coords), abs=0.01)
    anchored = ask("Find the 3 nearest zones to JFK")
    assert 132 not in {b.zone_id for b in anchored.chart.bars}
    empty = ask("Which zone contains 40.201, -74.42?")
    assert empty.metrics[0].value == 0 and empty.chart is None
    assert ask("Nearest zone within 5 m of 40.201, -74.42").metrics[0].value == 0


@pytest.mark.parametrize("word,sign", [("hotspots", 1), ("cold spots", -1)])
def test_citywide_statistic_then_filter(ask, svc, word, sign):
    expected = [z["zone_id"] for z in svc.data.zones if z["gi_q"] <= 0.05 and sign * z["gi_z"] > 0]
    result = ask(f"Show pickup {word}")
    assert {m.zone_id for m in result.layer.marks} == set(expected)
    assert len(result.layer.marks) > 0
    small = ask(f"Show demand {word} within selected zones", selected=(expected[0],))
    assert small.metrics[0].value == 1 and small.metrics[1].value == 1
    excluded = next(z for z in svc.data.ids if z not in expected)
    empty = ask(f"Show pickup {word} for zone {excluded}")
    assert not empty.layer.marks and empty.chart is None
