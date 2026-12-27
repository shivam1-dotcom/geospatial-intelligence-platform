from pathlib import Path

import pytest

from backend.copilot.base import Analysis, Services
from backend.copilot.imagery import imagery
from backend.copilot.reviews import reviews
from backend.snapshot import Snapshot
from geomind.anomalies.investigate import queue
from geomind.copilot.contracts import Chat, Decline, Intent
from geomind.copilot.planner import plan
from geomind.io import read_json


@pytest.fixture(scope="module")
def svc():
    return Services(Snapshot(Path("data/sample/nyc")))


@pytest.fixture(scope="module")
def ask(svc):
    def send(text, **kwargs):
        ctx = plan(Chat(message=text, **kwargs), svc.geo, svc.data)
        answer = {Intent.IMAGERY: imagery, Intent.REVIEWS: reviews}[ctx.intent](Analysis(svc, ctx))
        assert answer.status == "answered" and answer.model_dump_json()
        return answer

    return send


def test_region_and_selection_have_different_denominators(ask):
    report = read_json(Path("reports/imagery-areas.json"))
    r = ask("Explain how vegetation coverage changed over time.")
    assert r.detail["summary"] == report["region"] and r.layer.imagery == "classification-2018.png"
    assert r.layer.imagery_next == "classification-2023.png" and "New Jersey" in r.scope
    city = ask("How did vegetation change in NYC from 2018 to 2023?")
    assert city.metrics[2].value == report["mapped"]["model"]["net_km2"][1]
    assert city.metrics[2].value * city.metrics[3].value < 0 and "disagree" in city.message
    assert city.detail["supported_zones"] == len(city.layer.marks) == report["zones_with_support"]
    assert sum(m.value for m in city.layer.marks) == pytest.approx(city.metrics[2].value)
    assert not city.layer.imagery
    built = ask("How has built area changed over time?")
    assert built.metrics[2].value == report["region"]["model"]["net_km2"][2]
    cover = ask("Show land cover change in Manhattan")
    assert "built-area" in cover.message and cover.context.area.boroughs == ("Manhattan",)
    with pytest.raises(Decline):
        ask("Vegetation change at Newark Airport")


def test_greenness_has_independent_support_and_named_followups(ask, svc):
    a = ask("Show NDVI change from 2018 to 2023")
    assert a.layer.imagery == "delta.png" and not a.layer.imagery_next
    assert a.detail["summary"]["common_cells"] != a.detail["summary"]["ndvi_cells"]
    b = ask("And in Times Square?", previous=a.context)
    reference = svc.zonal["rows"][230]
    assert b.context.theme == "ndvi" and b.context.area.ids == (230,)
    assert b.metrics[1].value == reference["ndvi"][1] / reference["ndvi_cells"]
    assert len(b.layer.marks) == 1 and b.layer.marks[0].zone_id == 230


@pytest.mark.parametrize("label", ["June", "July"])
def test_anomaly_tool_matches_published_workbench(svc, ask, label):
    law = svc.review_layers()[label.lower()]
    x = ask(f"Show pickup anomalies in {label} 2024")
    ref = queue(law, limit=5)
    assert x.detail["method"] == ref["method"] and x.detail["daily"] == ref["by_day"]
    assert x.metrics[0].value == ref["total"] and x.detail["items"] == ref["items"]
    assert sum(m.value for m in x.layer.marks) == ref["total"]
    result = ask(f"Show demand spikes for JFK in {label}")
    check = queue(law, site="132", kind="up", limit=5)
    assert result.metrics[0].value == check["total"] and result.metrics[2].value == 0
    assert result.detail["items"] == check["items"]
    sub = ask(f"Show pickup declines in Queens on {label} 2")
    assert all(svc.geo.index[m.zone_id]["borough"] == "Queens" for m in sub.layer.marks)
    assert len(sub.detail["daily"]) == 1 and sub.metrics[1].value == 0


def test_no_anomaly_does_not_mean_missing_data(ask):
    empty = ask("Show pickup anomalies for zone 1 on June 1")
    assert empty.metrics[-1].value == 96
    assert not empty.chart and empty.metrics[0].value == 0
