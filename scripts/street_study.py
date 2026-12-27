"""Verify modeled driving costs against independent algorithms on the bundled network."""

import argparse
import platform
import time
from importlib.metadata import version
from itertools import pairwise
from pathlib import Path

import numpy as np

from geomind.io import read_json, write_json
from geomind.transport.contracts import Directions, Isochrone, Nearest, Tour
from geomind.transport.search import NoPath, costs, search
from geomind.transport.service import Streets

TRIPS = [
    ("Midtown", (-73.9857, 40.7484), (-73.9772, 40.7527)),
    ("Midtown reverse", (-73.9772, 40.7527), (-73.9857, 40.7484)),
    ("Lower Manhattan to Brooklyn", (-74.006, 40.713), (-73.9903, 40.6935)),
    ("Brooklyn to Queens", (-73.9854, 40.6727), (-73.9128, 40.757)),
    ("Midtown to the Bronx", (-73.9857, 40.758), (-73.9272, 40.8296)),
    ("Staten Island to Brooklyn", (-74.0744, 40.6425), (-73.9832, 40.6758)),
    ("Uptown", (-73.944, 40.808), (-73.959, 40.775)),
    ("Queens", (-73.847, 40.7577), (-73.814, 40.706)),
]


def performance(service: Streets) -> dict:
    net = service.net
    rows = []
    for metric in ("distance", "time"):
        for name, src, dst in TRIPS:
            start, m1 = net.snap(src)
            end, m2 = net.snap(dst)
            scenario = costs(net, metric)
            algorithms = {}
            expected = None
            for method in ["dijkstra", "astar", "bidirectional", "sparse"]:
                begin = time.perf_counter()
                if method == "sparse":
                    tree = service.router.tree(service.router.graph(scenario), start)
                    route = tree.path(net, end)
                else:
                    route = search(net, start, end, scenario, method)
                elapsed = (time.perf_counter() - begin) * 1000
                edges = list(route.edges)
                if not edges or net.u[edges[0]] != start or net.v[edges[-1]] != end:
                    raise ValueError("Incorrect route endpoints")
                if any(net.v[i] != net.u[j] or (i, j) in net.forbidden for i, j in pairwise(edges)):
                    raise ValueError("Illegal turn or broken route")
                objective = float(scenario.weight[edges].sum())
                if expected is not None and not np.isclose(objective, expected, atol=1e-6, rtol=0):
                    raise ValueError(f"Different {metric} objective for {method} on {name}")
                expected = objective
                algorithms[method] = {
                    "ms": round(elapsed, 3),
                    "expanded": None if method == "sparse" else route.expanded,
                    "seconds": round(float(scenario.seconds[edges].sum()), 3),
                    "metres": round(float(net.length[edges].sum()), 2),
                }
            print(metric, name, expected, flush=True)
            rows.append(
                {
                    "trip": name,
                    "start": src,
                    "end": dst,
                    "metric": metric,
                    "snap_metres": [round(m1, 1), round(m2, 1)],
                    "results": algorithms,
                }
            )
    summary = {}
    for metric in ("distance", "time"):
        summary[metric] = {}
        for name in rows[0]["results"]:
            ms = [r["results"][name]["ms"] for r in rows if r["metric"] == metric]
            summary[metric][name] = {
                "median_ms": round(float(np.median(ms)), 3),
                "p95_ms": round(float(np.percentile(ms, 95)), 3),
            }
    return {"observations": rows, "summary": summary}


def study(path: Path) -> dict:
    service = Streets(path)
    start = time.perf_counter()
    net = service.net
    router = service.router
    load = time.perf_counter() - start
    records = performance(service)
    case = Directions.model_validate(read_json(Path("examples/route.json")))
    base = service.execute(case)
    options = base["routes"]
    changes = []
    for step in sorted(options[0]["steps"], key=lambda s: -s["metres"])[:3]:
        modified = case.scenario.model_copy(update={"closed": [step["way"]]})
        try:
            route = service.execute(case.model_copy(update={"scenario": modified, "count": 1}))[
                "routes"
            ][0]
            if any(s["way"] == step["way"] for s in route["steps"]):
                raise ValueError("Closure bypassed")
            changes.append(
                {
                    "closed": step["way"],
                    "name": step["name"],
                    "seconds": route["seconds"],
                    "metres": route["metres"],
                }
            )
        except NoPath:
            changes.append({"closed": step["way"], "name": step["name"], "reachable": False})
    nearest = service.execute(Nearest(start=case.start))
    contour = service.execute(Isochrone(start=case.start))
    tour = service.execute(Tour.model_validate(read_json(Path("examples/tour.json"))))
    if not tour["feasible"]:
        raise ValueError("Demonstration tour has no verified solution")
    return {
        "network": net.meta["id"],
        "source": net.meta["source"],
        "license": net.meta["license"],
        "as_of": net.meta["as_of"],
        "components": net.components,
        "core_nodes": len(net.core),
        "attribution": net.meta["attribution"],
        "transition_arcs": len(router.column),
        "load_seconds": round(load, 3),
        "os": platform.system(),
        "versions": {name: version(name) for name in ("scipy", "ortools", "numpy", "h3")},
        "method": "One timed run per method and objective per ordered trip after network initialization. Sparse includes one complete origin tree.",
        **records,
        "example": {
            "alternatives": [{k: r[k] for k in ("metres", "seconds", "edges")} for r in options],
            "closures": changes,
            "fuel": {k: nearest[k] for k in ("mapped", "eligible", "ms")},
            "catchment": {k: contour[k] for k in ("minutes", "reached_junctions", "cells", "ms")},
            "tour": {
                k: tour[k]
                for k in (
                    "selected",
                    "comparisons",
                    "matrix_ms",
                    "ms",
                    "solver_status",
                    "request_id",
                )
            },
        },
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--streets", type=Path, default=Path("data/sample/osm-nyc"))
    args = p.parse_args()
    write_json(Path("reports/street-study.json"), study(args.streets))
