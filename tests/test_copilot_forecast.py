from pathlib import Path

import numpy as np
import pytest

from backend.copilot.base import Analysis, Services
from backend.copilot.dispatch import dispatch
from backend.copilot.forecast import explain, forecast
from backend.snapshot import Snapshot
from geomind.copilot.contracts import Chat, Decline, Tool
from geomind.copilot.planner import plan


@pytest.fixture(scope="module")
def svc():
    return Services(Snapshot(Path("data/sample/nyc")))


@pytest.fixture(scope="module")
def request_for(svc):
    def make(message, **kwargs):
        return Analysis(svc, plan(Chat(message=message, **kwargs), svc.geo, svc.data))

    return make


@pytest.mark.parametrize(
    "model,horizon", [("previous", 15), ("lightgbm", 60), ("xgboost", 30), ("stgcn", 15)]
)
def test_estimates_against_archive(request_for, svc, model, horizon):
    query = request_for(
        "Top 3 zones by predicted demand in Brooklyn", model=model, horizon=horizon, index=15000
    )
    answer = forecast(query)
    assert Tool.FORECAST in {s.tool for s in answer.calls} and len(answer.chart.bars) == 3
    values, lo, hi = svc.data.forecasts.at(15000, horizon, model)
    keys = [i for i, r in enumerate(svc.data.zones) if r["borough"] == "Brooklyn"]
    assert answer.metrics[0].value == values[keys].astype(float).sum()
    assert len(answer.layer.marks) == len(keys)
    for row in answer.detail["rows"]:
        k = svc.data.lookup[row["zone_id"]]
        assert (row["estimate"], row["lower"], row["upper"]) == (values[k], lo[k], hi[k])
    assert answer.chart.bars[0].value == max(values[keys])
    assert answer.detail["through"] == svc.data.stamp(14999)
    assert "90%" in answer.uncertainty
    assert (
        answer.id
        == forecast(
            request_for(
                "Top 3 zones by predicted demand in Brooklyn",
                model=model,
                horizon=horizon,
                index=15000,
            )
        ).id
    )


def test_single_issue_and_missing_graph_window(request_for):
    result = forecast(request_for("Forecast pickups for JFK on June 30 at 11pm"))
    assert (
        len(result.detail["rows"]) == 1
        and result.metrics[1].value <= result.metrics[0].value <= result.metrics[2].value
    )
    with pytest.raises(Decline):
        forecast(request_for("Forecast for JFK", model="stgcn", horizon=15, index=17467))


def test_explain_why_this_prediction(request_for, svc):
    trial = request_for("Explain why the forecasting model predicted a spike.")
    answer = explain(trial)
    data = answer.detail
    f = svc.data.forecasts
    diffs = f.at(14660, 60, "lightgbm")[0] - f.at(14660, 60, "week")[0]
    assert data["zone_id"] == svc.data.ids[int(diffs.argmax())]
    assert data["zone_id"] == answer.context.area.ids[0]
    assert answer.chart.bars[0].value == data["terms"][0]["log_contribution"]
    assert np.exp(
        data["base_log_mean"] + sum(t["log_contribution"] for t in data["terms"])
    ) == pytest.approx(data["estimate"], rel=2e-5)
    assert {c.tool for c in answer.calls} == {Tool.FORECAST, Tool.EXPLAIN, Tool.MAP}
    assert answer.model_dump_json()
    direct = explain(request_for("Why that forecast?", previous=answer.context))
    assert direct.detail["estimate"] == data["estimate"]
    with pytest.raises(Decline):
        explain(request_for("Explain the STGCN forecast for JFK"))


def test_explain_without_claiming_an_increase(request_for):
    result = explain(request_for("Explain why the Poisson model predicted a spike for zone 132"))
    assert result.context.area.ids == (132,) and result.detail["model"] == "poisson"
    assert ("not an increase" in result.message) == (
        result.detail["estimate"] <= result.detail["week"]
    )


@pytest.mark.parametrize("vehicles,mode", [(1, False), (100, True), (250, True), (1500, False)])
def test_dispatch_conserves_separate_fleets(request_for, svc, vehicles, mode):
    message = f"Where should I position {vehicles} " + ("additional " if mode else "") + "vehicles?"
    result = dispatch(request_for(message))
    details = result.detail
    batch, base = details["allocation"], details["reference"]
    assert (
        sum(r["allocated"] for r in details["rows"])
        == vehicles
        == sum(m.value for m in result.layer.marks)
    )
    assert details["total_fleet"] == vehicles + (1500 if mode else 0)
    assert batch["moved"] == sum(r["cars"] for r in batch["moves"])
    check = dict(zip(details["zone_ids"], batch["starting"], strict=True))
    for arc in batch["moves"]:
        assert arc["km"] <= 8 and arc["minutes"] <= 15
        check[arc["origin"]] -= arc["cars"]
        check[arc["destination"]] += arc["cars"]
    assert [check[k] for k in details["zone_ids"]] == batch["allocated"]
    assert "solver_ms" not in batch and result.model_dump_json()
    if mode:
        assert (
            sum(base["allocated"]) == 1500
            and len([t for t in result.calls if t.tool == Tool.FLEET]) == 2
        )
        full = dispatch(request_for("Allocate 1500 vehicles"))
        assert base == full.detail["allocation"]
        point, _, hi = svc.data.forecasts.at(14660, 60, "lightgbm")
        residual = np.maximum(
            0, point.astype(float) + 0.35 * (hi - point) - 2 * np.array(base["allocated"])
        )
        for row in details["rows"]:
            assert row["target"] == pytest.approx(residual[svc.data.lookup[row["zone_id"]]])
    else:
        assert base is None
