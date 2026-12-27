"""Run a fixed, bounded mix against a dedicated loopback GeoMind test server."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import gevent

# Run this file as a module in the dedicated client environment. Locust must
# patch networking before the first requests session or HTTP connection.
import locust
import psutil
import requests
from gevent.event import Event
from locust.env import Environment
from locust.exception import StopUser

from pipelines.load.contract import LIMITS, PATH, Case, cases, digest, origin, reference, summarize

PAUSE_SECONDS = 0.05


def headers() -> dict:
    token = os.getenv("GEOMIND_BENCHMARK_KEY")
    return {"Authorization": "Bearer " + token} if token else {}


def prime(url: str) -> tuple[dict, tuple[Case, ...], dict]:
    with requests.Session() as client:
        client.trust_env = False
        client.headers.update(headers())

        def request(path: str, method: str = "GET", body: dict | None = None) -> requests.Response:
            resp = client.request(method, url + path, json=body, allow_redirects=False, timeout=15)
            if resp.status_code != 200:
                raise ValueError(
                    f"Unexpected response {resp.status_code} from local service at {path}"
                )
            return resp

        health = request(PATH + "health").json()
        if health.get("status") != "ok" or health.get("zones") != 263 or not health.get("dataset"):
            raise ValueError("Expected local GeoMind with the packaged study")
        context = request(PATH + "context").json()
        if health["dataset"] != context["dataset"]:
            raise ValueError("Study changed during warmup")
        plan = cases(context)
        refs = {}
        for case in plan:
            first = request(case.path, case.method, case.body)
            doc = reference(case, first.content, context)
            for _ in range(2):
                repeat = request(case.path, case.method, case.body)
                if digest(repeat.content) != doc["sha256"]:
                    raise ValueError("Warmup responses differ")
            refs[case.name] = doc
        return context, plan, refs


def trial(url: str, clients: int, rounds: int, plan: tuple[Case, ...], refs: dict) -> dict:
    if clients not in LIMITS or not 2 <= rounds <= 100:
        raise ValueError("Unsupported load level")
    results: dict[str, list[tuple[float, int]]] = {c.name: [] for c in plan}
    ready, go, done = Event(), Event(), Event()
    started = []
    finished = []

    class Reader(locust.HttpUser):
        def on_start(self):
            self.client.trust_env = False
            self.client.headers.update(headers())
            self.position = len(started)
            started.append(self.position)
            if len(started) == clients:
                ready.set()

        @locust.task
        def read(self):
            go.wait()
            try:
                for step in range(rounds * len(plan)):
                    case = plan[(self.position + step) % len(plan)]
                    with self.client.request(
                        case.method,
                        case.path,
                        json=case.body,
                        name=case.name,
                        catch_response=True,
                        allow_redirects=False,
                        timeout=15,
                    ) as response:
                        ms = round(float(response.request_meta["response_time"]), 3)
                        hit = response.headers.get("X-GeoMind-Cache") == "HIT"
                        results[case.name].append((ms, int(hit)))
                        if response.status_code != 200:
                            response.failure(f"HTTP {response.status_code}")
                        elif digest(response.content) != refs[case.name]["sha256"]:
                            response.failure("Digest mismatch")
                        elif case.name == "summary" and not hit:
                            response.failure("Unexpected cold lookup")
                        else:
                            response.success()
                    if step + 1 < rounds * len(plan):
                        gevent.sleep(PAUSE_SECONDS)
            finally:
                finished.append(self.position)
                if len(finished) == clients:
                    done.set()
            raise StopUser()

    environment = Environment(user_classes=[Reader], host=url)
    runner = environment.create_local_runner()
    try:
        runner.start(user_count=clients, spawn_rate=clients * 10, wait=True)
        if not ready.wait(timeout=20):
            raise RuntimeError("Local readers did not initialize")
        start = time.perf_counter()
        go.set()
        if not done.wait(timeout=240):
            raise RuntimeError("Local sample exceeded its time budget")
        seconds = time.perf_counter() - start
        report = {}
        for case in plan:
            row = environment.stats.get(case.name, case.method)
            values = results[case.name]
            if row.num_requests != clients * rounds:
                raise ValueError("Missing Locust requests")
            report[case.name] = summarize(
                case.name,
                [v[0] for v in values],
                row.num_requests,
                row.num_failures,
                sum(v[1] for v in values),
            )
        if runner.exceptions or sorted(finished) != list(range(clients)):
            raise RuntimeError("A client stopped unexpectedly")
        n = environment.stats.total.num_requests
        return {
            "clients": clients,
            "seconds": round(seconds, 4),
            "requests": n,
            "rps": round(n / seconds, 3),
            "failures": environment.stats.total.num_failures,
            "results": report,
        }
    finally:
        go.set()
        runner.quit()


def run(port: int, rounds: int, revision: str) -> dict:
    if not re.fullmatch("[a-f0-9]{40}", revision) or not 2 <= rounds <= 100:
        raise ValueError("Supply a full source revision and 2 to 100 rounds")
    url = origin(port)
    context, plan, refs = prime(url)
    trials = [trial(url, c, rounds, plan, refs) for c in LIMITS]
    code = {
        p: digest(Path(p).read_bytes())
        for p in (
            "pipelines/load/contract.py",
            "pipelines/load/run.py",
            "pipelines/load/requirements.txt",
        )
    }
    report = {
        "completed": datetime.now(UTC).isoformat(),
        "revision": revision,
        "code_sha256": code,
        "dataset": context["dataset"],
        "pickups": context["total"],
        "zones": len(context["zone_ids"]),
        "client": {
            "os": platform.system(),
            "processor": platform.processor(),
            "cores": psutil.cpu_count(),
            "memory_bytes": psutil.virtual_memory().total,
            "python": platform.python_version(),
            "locust": locust.__version__,
        },
        "design": {
            "rounds_per_reader": rounds,
            "pause_seconds": PAUSE_SECONDS,
            "warmups_per_path": 3,
            "clients": LIMITS,
            "serial_trials": True,
            "duration": "Locust full-response time in ms. Fixed trials, staggered request order and persistent sessions. SHA-256 checked after timing. Nearest-rank quantiles.",
        },
        "references": refs,
        "trials": trials,
        "valid": all(v["valid"] for t in trials for v in t["results"].values()),
        "met": all(v["meets_target"] is not False for t in trials for v in t["results"].values()),
    }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8322)
    parser.add_argument("--rounds", type=int, default=50)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, default=Path("runs/load/observations.json"))
    options = parser.parse_args()
    doc = run(options.port, options.rounds, options.revision)
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(
        json.dumps(doc, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf8",
        newline="\n",
    )
    for t in doc["trials"]:
        print(
            t["clients"],
            t["rps"],
            "requests/sec",
            t["failures"],
            "failures",
            {k: v["p95_ms"] for k, v in t["results"].items()},
        )
    if not doc["valid"]:
        raise SystemExit(1)
