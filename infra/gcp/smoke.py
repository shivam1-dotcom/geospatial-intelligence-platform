"""Probe a locally built combined image from inside its isolated network namespace."""

from __future__ import annotations

import json
import math
import os
import re
import secrets
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = "http://127.0.0.1:8080"
API = "/api/v1"


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def environment(revision: str) -> dict[str, str]:
    require(
        bool(re.fullmatch("[0-9a-f]{40}", revision))
        and revision == os.getenv("GEOMIND_GIT_REVISION"),
        "Unexpected application image revision",
    )
    require(
        os.getenv("GEOMIND_JOB_MODE") == "disabled" and os.getenv("GEOMIND_REQUIRE_AUTH") == "true",
        "The cloud image must require authenticated API access and disable queue writes",
    )
    require(os.getuid() != 0, "Run as the image's non-root user")
    return {
        **os.environ,
        "GEOMIND_VIEWER_KEY": secrets.token_urlsafe(36),
        "GEOMIND_OPERATOR_KEY": secrets.token_urlsafe(36),
    }


def inspect(client: httpx.Client, env: dict[str, str]) -> dict:
    def headers(role: str) -> dict:
        return {"Authorization": "Bearer " + env["GEOMIND_" + role + "_KEY"]}

    viewer = headers("VIEWER")
    operator = headers("OPERATOR")

    def get(path: str, **params: object) -> dict:
        return client.get(API + path, headers=viewer, params=params).raise_for_status().json()

    require("GeoMind" in client.get("/").raise_for_status().text, "Static dashboard missing")
    require(
        "javascript"
        in client.get("/maplibre-gl-worker.mjs").raise_for_status().headers["content-type"],
        "Worker script has the wrong MIME type",
    )
    require(client.get(API + "/context").status_code == 401, "Anonymous data access")
    require(
        client.get("/metrics", headers=viewer).status_code == 403, "Viewer read operations metrics"
    )
    require(client.get("/metrics", headers=operator).status_code == 200, "Missing operator access")
    services = get("/pipelines")
    require(
        services["mode"] == "disabled"
        and not services["tasks"]
        and services["queue"] is None
        and services["storage"] is None,
        "Unexpected persistent queue",
    )
    require(
        client.get(API + "/jobs", headers=operator).status_code == 404, "Queue route still exposed"
    )
    require(
        API + "/jobs" not in client.get("/openapi.json").raise_for_status().json()["paths"],
        "Unexpected job specification",
    )
    context = get("/context")
    first = context["test_start"]
    keys = [132, 230]
    online = get("/forecast/online", index=first, zone_ids=keys)
    batch = (
        client.post(
            API + "/forecast/batch",
            json={"issues": [first, first + 1], "zone_ids": keys},
            headers=operator,
        )
        .raise_for_status()
        .json()
    )
    require(
        online["active"]
        and online["historical"]
        and online["id"] == batch["id"]
        and online["frames"] == batch["frames"][:1]
        and len(batch["frames"]) == 2,
        "Online and batch results differ",
    )
    frame = online["frames"][0]
    require(
        "actual" not in frame
        and len(frame["forecast"]) == len(keys)
        and all(math.isfinite(x) and x >= 0 for x in frame["forecast"]),
        "Invalid forecast",
    )
    mix = get("/mobility/services")
    civic = get("/map/civic")
    nyc = Path("data/sample/nyc")
    for name, result in [("services", mix), ("civic", civic)]:
        rec = json.loads((nyc / name / "manifest.json").read_bytes())
        require(
            rec["release"] == result["release"]
            and rec["dataset"] == context["dataset"] == result["dataset"],
            "Dashboard artifacts disagree",
        )
    require(mix["totals"]["yellow"] == context["total"], "Yellow pickup count mismatch")
    require(
        civic["totals"]["reported"] == civic["totals"]["mapped"] + civic["totals"]["unplaced"],
        "City record accounting error",
    )
    return {
        "checked_utc": datetime.now(UTC).isoformat(),
        "revision": env["GEOMIND_GIT_REVISION"],
        "dataset": context["dataset"],
        "active": online["id"],
        "online_batch_agreement": True,
        "index": first,
        "zones": keys,
        "forecast": frame["forecast"],
        "anonymous_context": 401,
        "viewer_metrics": 403,
        "operator_metrics": 200,
        "jobs": "disabled",
        "dashboard": True,
        "services": mix["release"],
        "civic": civic["release"],
        "local_only": True,
        "deployed": False,
    }


def run(revision: str) -> dict:
    env = environment(revision)
    command = [sys.executable, "-m", "geomind.cli", "serve", "--host", "0.0.0.0", "--port", "8080"]
    process = subprocess.Popen(command, env=env, stdout=sys.stderr)
    try:
        with httpx.Client(base_url=ROOT, trust_env=False, timeout=90) as client:
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    if (
                        client.get(API + "/health", timeout=5).raise_for_status().json()["status"]
                        == "ok"
                    ):
                        return inspect(client, env)
                except (httpx.ConnectError, httpx.TimeoutException):
                    pass
                time.sleep(0.5)
            raise RuntimeError("Combined application failed to start")
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1]), indent=2, sort_keys=True))
