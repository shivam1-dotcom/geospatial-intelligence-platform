"""Reproduce the nine desk exercises in docs/CASES.md with local, typed public inputs."""

from __future__ import annotations

import argparse
from pathlib import Path

from backend.planning import evaluate
from backend.snapshot import Snapshot
from geomind.facilities import Expansion, compare
from geomind.fleet.contracts import POLICIES, Scenario
from geomind.io import fingerprint, read_json, write_json
from geomind.sites.service import Sites
from geomind.transport.contracts import Directions
from geomind.transport.service import Streets

DATA = Path("data/sample")
INPUTS = Path("examples/decisions.json")
REPORT = Path("reports/decision-cases.json")


def fleet(study: Snapshot, body: dict) -> dict:
    scenario = Scenario.model_validate(body)
    trial = evaluate(study, scenario, simulation=True)
    moves, sim = trial["allocation"], trial["comparison"]
    if (
        sum(moves["allocated"]) != scenario.vehicles
        or min(moves["allocated"]) < 0
        or {r["policy"] for r in sim["results"]} != set(POLICIES)
    ):
        raise ValueError("Incomplete allocation or policy comparison")
    results = {}
    for row in sim["results"]:
        if (
            row["vehicles"] != scenario.vehicles
            or row["requests"] != sim["simulated_requests"]
            or row["served"] + row["simulated_shortfall"] != sim["simulated_requests"]
        ):
            raise ValueError("Request or vehicle conservation failure")
        if scenario.budget is not None and row["cost"] > scenario.budget + 0.005:
            raise ValueError("Invalid relocation cost")
        results[row["policy"]] = {
            k: row[k]
            for k in (
                "vehicles",
                "moved",
                "empty_km",
                "cost",
                "served",
                "simulated_shortfall",
                "service_rate",
                "utilization",
                "optimality_gap",
                "method",
            )
        }
    chosen = results[scenario.policy]
    if chosen["moved"] != moves["moved"] or chosen["cost"] != moves["cost"]:
        raise ValueError("Deployment and replay disagree")
    return {
        "id": trial["id"],
        "run": trial["run"],
        "parameters": trial["parameters"],
        "recorded_pickups": sim["observed_pickups"],
        "simulated_requests": sim["simulated_requests"],
        "policies": results,
        "assumptions": trial["assumptions"],
    }


def closure(spec: dict) -> dict:
    service = Streets(DATA / "osm-nyc")
    baseline = read_json(Path(spec["reference"]))
    if baseline.get("scenario", {}).get("closed") or not spec["closed"]:
        raise ValueError("Expected an open baseline and a nonempty closure")
    case = {}
    for name, closed in (("open", []), ("closed", spec["closed"])):
        query = Directions.model_validate(
            {**baseline, "scenario": {**baseline["scenario"], "closed": closed}}
        )
        answer = service.execute(query)
        route = answer["routes"][0]
        ways = {s["way"] for s in route["steps"]}
        if (name == "open" and not set(spec["closed"]) <= ways) or ways.intersection(closed):
            raise ValueError(
                "Closure must affect the reference and be respected on the alternate path"
            )
        case[name] = {
            "request": query.model_dump(mode="json"),
            "request_id": answer["request_id"],
            "network": answer["network"],
            "seconds": route["seconds"],
            "metres": route["metres"],
            "steps": route["steps"],
            "attribution": answer["attribution"],
            "license": answer["license"],
        }
    if case["open"]["network"] != case["closed"]["network"]:
        raise ValueError("Network changed between routes")
    return case


def decisions() -> dict:
    specs = read_json(INPUTS)
    study = Snapshot(DATA / "nyc")
    ref = specs["fleet"]["reference"]
    cases = {}
    for key, variant in {"reference": {}, **specs["fleet"]["variants"]}.items():
        cases[key] = fleet(study, {**ref, **variant})
    detour = closure(specs["route"])
    sites = Sites(DATA / "osm-nyc/sites", DATA / "census")
    expansion = {}
    for item in specs["facilities"]:
        result = compare(sites, Expansion.model_validate(item))
        if not result.feasible or result.result is None:
            raise ValueError("No feasible expansion")
        for change in [result.result.city, result.result.delayed]:
            if (
                change.gained < 0
                or abs(change.scenario.within - change.baseline.within - change.gained) > 0.0001
            ):
                raise ValueError("Inconsistent incremental coverage")
        expansion[item["business"]] = result.model_dump(mode="json")
    return {
        "dataset": study.meta["dataset"],
        "issue": study.stamp(ref["index"]),
        "input_id": fingerprint(specs),
        "fleet": cases,
        "route": detour,
        "facilities": expansion,
        "notice": "Historical simulations. Fleet availability, travel times, request changes, costs and facility additions are assumptions. OSM-derived results retain source credits and license.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Compare current outputs with the committed reference without writing files",
    )
    parser.add_argument("--out", type=Path, default=REPORT)
    args = parser.parse_args()
    result = decisions()
    if args.verify:
        if read_json(args.out) != result:
            raise SystemExit(
                "Case results changed. Recompute to a separate file and inspect decisions, costs and solver gaps."
            )
    else:
        write_json(args.out, result)
    for name, trial in result["fleet"].items():
        chosen = trial["policies"][trial["parameters"]["policy"]]
        print(name, trial["simulated_requests"], chosen["served"], chosen["cost"])
    for action, route in result["route"].items():
        print(action, route["seconds"], route["metres"])
    for business, row in result["facilities"].items():
        print(business, round(row["result"]["city"]["gained"]))


if __name__ == "__main__":
    main()
