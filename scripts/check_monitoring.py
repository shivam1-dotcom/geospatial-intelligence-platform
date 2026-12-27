"""Verify live loopback metrics, the provisioned dashboard and trace correlation."""

import argparse
import json
import math
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from geomind.io import read_json, write_json
from scripts.check_stack import API, local, require

DASHBOARD = Path("infra/monitoring/health.json")


def query(client: httpx.Client, expression: str, prefix: str = "") -> list:
    result = (
        client.get(prefix + "/api/v1/query", params={"query": expression}).raise_for_status().json()
    )
    require(result["status"] == "success", "Prometheus query failed")
    return result["data"]["result"]


def collector(origin: str) -> dict:
    expected = {"geomind-api", "geomind-worker"}
    panels = read_json(DASHBOARD)["panels"]
    with httpx.Client(base_url=local(origin), timeout=15, trust_env=False) as client:
        client.get("/-/ready").raise_for_status()
        until = time.monotonic() + 100
        while time.monotonic() < until:
            rows = query(client, 'up{job=~"geomind-.*"}')
            up = {r["metric"]["job"] for r in rows if r["value"][1] == "1"}
            if up == expected:
                break
            time.sleep(3)
        else:
            raise TimeoutError("Both collectors must have successfully scraped their targets")
        lease = query(client, 'geomind_worker_lease_seconds{job="geomind-worker"}')
        last = query(client, 'time() - geomind_worker_last_poll_seconds{job="geomind-worker"}')
        require(lease and last, "Worker gauges missing")
        age = float(last[0]["value"][1])
        require(-1 <= age < float(lease[0]["value"][1]) + 10, "Worker clock stale")
        groups = client.get("/api/v1/rules").raise_for_status().json()["data"]["groups"]
        alerts = [
            rule["name"]
            for group in groups
            for rule in group["rules"]
            if rule["type"] == "alerting"
        ]
        require(
            {
                "GeoMindWorkerStalled",
                "GeoMindUnreachable",
                "GeoMindServerErrors",
                "GeoMindFailedJobs",
            }
            <= set(alerts),
            "Missing alerts",
        )
        for panel in panels:
            for target in panel["targets"]:
                query(client, target["expr"])
        return dict(
            jobs=sorted(up), poll_age_s=round(age, 2), alerts=sorted(alerts), queries=len(panels)
        )


def panels(client: httpx.Client, expected: list[dict], live: list[dict]) -> dict[str, int]:
    """Match the deployed series definitions and query through Grafana's own datasource."""

    def series(items: list[dict]) -> list[tuple]:
        return [
            (p["id"], p["title"], t["refId"], t["expr"], t["datasource"]["uid"])
            for p in items
            for t in p["targets"]
        ]

    require(series(expected) == series(live) and len(expected) == len(live), "Dashboard differs")
    observed = {}
    for _, title, ref, expression, uid in series(expected):
        require(uid == "geomind-local", "Unexpected dashboard source")
        rows = query(client, expression, "/api/datasources/proxy/uid/geomind-local")
        observed[title + " (" + ref + ")"] = sum(math.isfinite(float(r["value"][1])) for r in rows)
    return observed


def grafana(origin: str) -> dict:
    spec = read_json(DASHBOARD)
    with httpx.Client(base_url=local(origin), timeout=25, trust_env=False) as client:
        status = client.get("/api/health").raise_for_status().json()
        require(status["database"] == "ok", "Grafana database unavailable")
        state = (
            client.get("/api/dashboards/uid/" + spec["uid"]).raise_for_status().json()["dashboard"]
        )
        counts = panels(client, spec["panels"], state["panels"])
        rows = query(client, 'up{job="geomind-api"}', "/api/datasources/proxy/uid/geomind-local")
        require(rows and rows[0]["value"][1] == "1", "Dashboard query failed")
        return dict(
            uid=spec["uid"],
            version=status["version"],
            panels=len(state["panels"]),
            finite_series=counts,
        )


def tracing(origin: str, dashboard: str) -> dict:
    with httpx.Client(base_url=local(dashboard), timeout=15, trust_env=False) as client:
        route = API + "/health"
        ping = client.get(route).raise_for_status()
        trace = ping.headers.get("x-trace-id", "")
        request = ping.headers["x-request-id"]
        require(
            re.fullmatch("[a-f0-9]{32}", trace),
            "No trace. Set OTEL_EXPORTER_OTLP_TRACES_ENDPOINT on the API.",
        )
    with httpx.Client(base_url=local(origin), timeout=15, trust_env=False) as api:
        until = time.monotonic() + 45
        while time.monotonic() < until:
            reply = api.get("/api/traces/" + trace)
            if reply.status_code == 200 and reply.json().get("data"):
                root = reply.json()["data"][0]
                for span in root["spans"]:
                    fields = {item["key"]: item["value"] for item in span["tags"]}
                    if (
                        fields.get("geomind.request_id") == request
                        and fields.get("http.route") == route
                    ):
                        return dict(
                            service=root["processes"][span["processID"]]["serviceName"],
                            operation=span["operationName"],
                            request_matches=True,
                        )
            time.sleep(2)
    raise TimeoutError("No correlated span in the local trace store")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--prometheus", default="http://127.0.0.1:9090")
    parser.add_argument("--grafana", default="http://127.0.0.1:3001")
    parser.add_argument("--jaeger", default="http://127.0.0.1:16686")
    parser.add_argument(
        "--services",
        nargs="+",
        choices=["prometheus", "grafana", "jaeger"],
        default=["prometheus", "grafana", "jaeger"],
    )
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result: dict = {"utc": datetime.now(UTC).isoformat()}
    if "prometheus" in args.services:
        result["prometheus"] = collector(args.prometheus)
    if "grafana" in args.services:
        result["grafana"] = grafana(args.grafana)
    if "jaeger" in args.services:
        result["jaeger"] = tracing(args.jaeger, args.url)
    if args.report:
        write_json(args.report, result)
    print(json.dumps(result, indent=2))
