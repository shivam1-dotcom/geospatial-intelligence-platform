"""Small contracts for the local load client. No data-science or Locust dependencies."""

import hashlib
import json
import math
import statistics
from dataclasses import dataclass
from typing import Any

GOALS = {"summary": 300, "polygon": 1000}
PATH = "/api/v1/"
LIMITS = (1, 4, 8)


@dataclass(frozen=True)
class Case:
    name: str
    path: str
    body: dict | None = None

    @property
    def method(self) -> str:
        return "GET" if self.body is None else "POST"


def origin(port: int) -> str:
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Choose the port of a loopback GeoMind instance")
    return f"http://127.0.0.1:{port}"


def cases(context: dict) -> tuple[Case, ...]:
    k = context["default_index"]
    if len(context["zone_ids"]) != 263 or not isinstance(k, int) or context["total"] < 1:
        raise ValueError("Use the full packaged geographic release")
    return (
        Case("summary", PATH + f"mobility/statistics?index={k}&horizon=60"),
        Case(
            "polygon",
            PATH + "spatial/query",
            {"ring": [[-74.02, 40.747], [-73.97, 40.747], [-73.97, 40.787], [-74.02, 40.787]]},
        ),
        Case("civic", PATH + "map/civic?layer=crashes&month=2024-06"),
        Case("sources", PATH + "datasets/registry?category=Mobility&scope=stream"),
    )


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def reference(case: Case, content: bytes, context: dict) -> dict:
    """Reject a fast but incomplete or unrelated reference response before generating load."""
    result = json.loads(content)
    if case.name == "summary":
        valid = (
            result["index"] == context["default_index"]
            and result["horizon"] == 60
            and len(result["actual"])
            == len(result["forecast"])
            == len(result["upper"])
            == len(result["lower"])
            == 263
            and all(
                a >= 0 and 0 <= lo <= b <= hi
                for a, b, lo, hi in zip(
                    result["actual"],
                    result["forecast"],
                    result["lower"],
                    result["upper"],
                    strict=True,
                )
            )
        )
    elif case.name == "polygon":
        valid = (
            230 in result["ids"]
            and set(result["ids"]) < set(context["zone_ids"])
            and len(set(result["ids"])) == len(result["ids"])
            and "full" in result["method"]
        )
    elif case.name == "civic":
        totals = result["totals"]
        valid = (
            result["dataset"] == context["dataset"]
            and len(result["values"]) == 263
            and totals["reported"] == totals["mapped"] + totals["unplaced"]
            and totals["mapped"] == totals["selected"] > 0
        )
    elif case.name == "sources":
        valid = (
            result["registry"]["dataset"] == context["dataset"]
            and result["matched"] == len(result["assets"]) == 6
            and all(a["scope"] == "stream" for a in result["assets"])
        )
    else:
        raise ValueError("Unknown case")
    if not valid:
        raise ValueError(f"Failed semantic check for {case.name}")
    return {
        "sha256": digest(content),
        "bytes": len(content),
        "method": case.method,
        "path": case.path,
        "body": case.body,
    }


def summarize(name: str, times: list[float], n: int, failures: int, hits: int) -> dict[str, Any]:
    if (
        not times
        or len(times) != n
        or not all(math.isfinite(x) and x >= 0 for x in times)
        or not 0 <= failures <= n
        or not 0 <= hits <= n
    ):
        raise ValueError("Incomplete or invalid latency sample")
    ordered = sorted(times)
    p95 = ordered[math.ceil(n * 0.95) - 1]
    goal = GOALS.get(name)
    passed = not failures and (name != "summary" or hits == n)
    return {
        "requests": n,
        "failures": failures,
        "cache_hits": hits,
        "median_ms": round(statistics.median(ordered), 3),
        "p95_ms": p95,
        "p99_ms": ordered[math.ceil(n * 0.99) - 1],
        "maximum_ms": ordered[-1],
        "target_ms": goal,
        "valid": passed,
        "meets_target": None if goal is None else passed and p95 < goal,
        "latency_ms": times,
    }
