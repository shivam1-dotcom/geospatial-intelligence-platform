"""The planning adapter keeps actual outcomes on the scoring side of the boundary."""

import numpy as np
from fastapi import APIRouter

from backend.snapshot import Snapshot
from geomind.fleet.contracts import Scenario
from geomind.fleet.dispatch import Inputs, plan, prepare, summarize
from geomind.fleet.simulation import compare
from geomind.io import fingerprint

ASSUMPTIONS = [
    "Synthetic available fleet, allocated by lagged arrivals unless current stock is supplied.",
    "Travel uses projected zone anchors, a detour factor and constant speed. Closed zones cannot exchange empty vehicles.",
    "Planning capacity is a configurable proxy. Simulation capacity follows event times, service durations and vehicle availability.",
    "Recorded pickups seed a counterfactual request stream. Times are uniform within bins. Training-only top-16 OD shares and lognormal trip durations approximate subsequent availability. Fallback is 18 minutes within the same zone.",
    "No queue or abandonment model. Shortfall and costs are simulated, with no claim of missed historical requests or realized savings.",
]


def inputs(data: Snapshot, s: Scenario) -> Inputs:
    data.check(s.index, s.horizon)
    name = data.forecasts.resolve(s.index, s.horizon, s.model)
    if not name or not data.forecasts.info:
        raise ValueError("Planning requires a held-out forecast")
    end = s.index - data.forecasts.info["available_after_bins"]
    if end < 4:
        raise ValueError("Insufficient past arrivals")
    lagged = data.arrivals[end - 4 : end].sum(axis=0)
    point, _, upper = data.forecasts.at(s.index, s.horizon, name)
    history = data.forecasts.at(s.index, s.horizon, "average")[0]
    coords = np.array([[zone["lon"], zone["lat"]] for zone in data.zones])
    return prepare(s, data.ids, coords, lagged, point, upper, history)


def evaluate(data: Snapshot, s: Scenario, *, simulation: bool = False) -> dict:
    x = inputs(data, s)
    selected = plan(x, s, s.policy)
    info = data.forecasts.info
    if info is None:
        raise ValueError("No model")
    params = s.model_dump(mode="json")
    key = fingerprint([data.meta["dataset"], info["id"], params])
    result = {
        "id": key,
        "type": "Simulated fleet allocation",
        "assumptions": ASSUMPTIONS,
        "parameters": params,
        "dataset": data.meta["dataset"],
        "model": data.forecasts.resolve(s.index, s.horizon, s.model),
        "run": info["id"],
        "issue": data.stamp(s.index),
        "zone_ids": data.ids,
        "allocation": summarize(selected, x, s, s.policy, detail=True),
    }
    if simulation:
        observed = data.pickups[s.index : s.index + s.horizon // 15]
        result["comparison"] = compare(x, s, observed, data.training_flows)
    return result


def routes(data: Snapshot) -> APIRouter:
    router = APIRouter(tags=["Dispatch"])

    @router.post("/fleet/allocate")
    def allocate(body: Scenario) -> dict:
        return evaluate(data, body)

    @router.post("/simulation/run")
    @router.post("/simulation/compare")
    def simulate(body: Scenario) -> dict:
        return evaluate(data, body, simulation=True)

    return router
