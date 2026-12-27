"""Exercise a loopback deployment through the same origin a browser would use."""

import argparse
import hashlib
import json
import math
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import numpy as np
from websockets.sync.client import connect
from websockets.typing import Origin

from geomind.config import NY
from geomind.io import checksum, read_json, write_json

API = "/api/v1"
DATA = Path("data/sample/nyc")


def require(result: object, reason: str) -> None:
    if not result:
        raise RuntimeError(reason)


def local(url: str) -> str:
    parts = urlsplit(url)
    if (
        parts.scheme != "http"
        or parts.hostname not in {"localhost", "127.0.0.1", "::1"}
        or parts.port is None
        or parts.username is not None
        or parts.password is not None
        or parts.path not in {"", "/"}
        or parts.query
        or parts.fragment
    ):
        raise ValueError("Supply a loopback HTTP origin with an explicit port")
    return f"http://{parts.netloc}"


def march(zone: int, meta: dict) -> int:
    """Independent check on both SQL engines, including the spring clock change."""
    file = DATA / "history.npz"
    require(checksum(file) == meta["files"][file.name], "Local history checksum failed")
    start = datetime.fromisoformat(meta["start_utc"]).timestamp()
    left, right = [
        int((datetime(2024, month, 1, tzinfo=NY).timestamp() - start) / 900) for month in (3, 4)
    ]
    with np.load(file, allow_pickle=False) as data:
        values = data["pickups"][left:right, meta["zone_ids"].index(zone)]
        require(len(values) == 31 * 96 - 4 and np.all(values >= 0), "Incomplete March sample")
        return int(values.sum())


def task(client: httpx.Client, first: int, release: str) -> dict:
    body = {"issues": list(range(first, first + 4)), "zone_ids": [132, 230]}
    payload = {"kind": "forecast", **body}
    submitted = client.post(API + "/jobs", json=payload).raise_for_status()
    url = submitted.headers["location"]
    require(re.fullmatch(API + r"/jobs/[a-f0-9]{64}", url), "Unexpected job URL")
    require(submitted.status_code == 202, "Job not accepted")
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        record = client.get(url).raise_for_status().json()
        if record["status"] == "succeeded":
            break
        require(record["status"] in {"queued", "running"}, "Worker could not deliver the job")
        time.sleep(0.5)
    else:
        raise TimeoutError("Worker delivery timed out")
    job = client.get(url + "/result", headers={"Accept-Encoding": "identity"}).raise_for_status()
    digest = hashlib.sha256(job.content).hexdigest()
    require(record["result"]["sha256"] == digest, "Delivery digest differs")
    require(job.headers["etag"] == f'"{digest}"', "Unexpected job ETag")
    encoded = client.get(url + "/result", headers={"Accept-Encoding": "gzip"}).raise_for_status()
    require(encoded.content == job.content, "Decoded bytes differ from identity representation")
    require(encoded.headers["etag"].removeprefix("W/") == f'"{digest}"', "Unexpected proxy ETag")
    delivery = job.json()
    require(delivery.pop("submitted_generation") == delivery["generation"], "Generation changed")
    direct = client.post(API + "/forecast/batch", json=body).raise_for_status().json()
    require(delivery == direct and direct["id"] == release, "Worker and API forecasts differ")
    repeated = client.post(API + "/jobs", json=payload).raise_for_status()
    require(repeated.headers["location"] == url and repeated.json() == record, "Duplicate job")
    return {
        "sha256": digest,
        "encodings": [
            "identity",
            *(
                [encoded.headers["content-encoding"]]
                if "content-encoding" in encoded.headers
                else []
            ),
        ],
        "initial_status": submitted.json()["status"],
        "attempts": record["attempts"],
        "generation": delivery["generation"],
        "release": release,
        "verified_frames": len(delivery["frames"]),
        "zones": delivery["zone_ids"],
        "duplicate_reused": True,
    }


def replay(origin: str, first: int, token: str | None) -> list[int]:
    frames = []
    with connect(
        origin.replace("http:", "ws:") + API + "/replay/ws",
        origin=Origin(origin),
        proxy=None,
        open_timeout=30,
        close_timeout=5,
    ) as socket:
        for number in range(2):
            command = dict(index=first + number)
            socket.send(
                json.dumps({**command, "token": token} if not number and token else command)
            )
            message = json.loads(socket.recv(timeout=60))
            index = message["frame"]["index"]
            require(index == first + number and message["serial"] == number, "Replay seek failed")
            frames.append(index)
    return frames


def validate(client: httpx.Client, compose: bool, *, base: bool = False) -> dict:
    require(not (compose and base), "Base mode only covers the single-process demo")
    page = client.get("/").raise_for_status()
    require("GeoMind" in page.text, "Dashboard missing")
    script = client.get("/maplibre-gl-worker.mjs").raise_for_status()
    require("javascript" in script.headers["content-type"], "Wrong MapLibre MIME type")
    spec = client.get("/openapi.json").raise_for_status().json()
    require(API + "/jobs" in spec["paths"], "OpenAPI routes missing")
    hardware = client.get(API + "/experiments/acceleration").raise_for_status().json()
    original = client.get(API + "/experiments/acceleration/receipt").raise_for_status()
    require(
        hardware["audit"]["receipt"]
        == hashlib.sha256(original.content).hexdigest()
        == checksum(Path("reports/acceleration.json"))
        and hardware["bytes"] == len(original.content)
        and all(p["eligible"] == (p["median_ratio"] is not None) for p in hardware["comparisons"]),
        "Hardware evidence mismatch",
    )
    meta = read_json(DATA / "snapshot.json")
    health = client.get(API + "/health").raise_for_status()
    require(health.json()["status"] == "ok" and health.headers["x-request-id"], "API unhealthy")
    info = client.get(API + "/context").raise_for_status().json()
    cfg = client.get(API + "/pipelines").raise_for_status().json()
    first = meta["test_start"]
    require(
        meta["dataset"] == health.json()["dataset"] == info["dataset"] == cfg["dataset"]
        and first == info["test_start"] == cfg["forecast"]["first"],
        "Mixed release data",
    )
    actual = [cfg[k] for k in ("queue", "storage", "mode")]
    expected = ["redis", "s3", "external"] if compose else ["sqlite", "local", "local"]
    require(cfg["can_manage"] and actual == expected, "Need operator role and expected services")
    cp = client.get(API + "/copilot/context").raise_for_status().json()
    require(cp["analytics"] == ("postgis" if compose else "duckdb"), "Wrong SQL engine")
    body = {"message": "Generate a brief for my selection in March 2024", "selected": [230]}
    brief = client.post(API + "/copilot/chat", json=body).raise_for_status().json()
    require(brief["status"] == "answered", "Brief unavailable")
    count = march(230, meta)
    require(brief["metrics"][0]["value"] == count, "SQL and local pickup counts differ")
    frame = f"{API}/mobility/statistics?index={first}"
    initial = client.get(frame).raise_for_status()
    tag = initial.headers["etag"]
    repeated = client.get(frame, headers={"If-None-Match": tag})
    require(
        repeated.status_code == 304
        and not repeated.content
        and repeated.headers["x-geomind-cache"] == "HIT"
        and "private" in initial.headers["cache-control"],
        "Conditional frame caching failed",
    )
    model = "lightgbm" if base else "xgboost"
    explanation = (
        client.get(
            API + "/forecast/explain", params={"zone_id": 230, "index": first, "model": model}
        )
        .raise_for_status()
        .json()
    )
    total = explanation["base_log_mean"] + sum(t["log_contribution"] for t in explanation["terms"])
    require(
        explanation["method"] == "Exact TreeSHAP"
        and math.isclose(math.exp(total), explanation["estimate"], rel_tol=1e-4),
        "Explanation did not reproduce the native prediction",
    )
    return dict(
        dataset=meta["dataset"],
        api_paths=len(spec["paths"]),
        acceleration=hardware["audit"]["receipt"],
        services=actual,
        sql_engine=cp["analytics"],
        zone_230_march_pickups=count,
        revalidated=repeated.status_code,
        job=task(client, first, cfg["forecast"]["release"]),
        **{model: explanation["verification"]},
    )


def experiments(client: httpx.Client) -> dict:
    client.get("/health").raise_for_status()
    data = (
        client.post("/api/2.0/mlflow/experiments/search", json={"max_results": 100})
        .raise_for_status()
        .json()
    )
    records = data.get("experiments", [])
    require(records, "Tracking experiment list missing")
    result = {"experiments_returned": len(records)}
    ids = [x["experiment_id"] for x in records if x["name"] == "NYC historical releases"]
    require(len(ids) == 1, "Historical experiment missing or duplicated")
    query = {"experiment_ids": ids, "max_results": 100}
    runs = (
        client.post("/api/2.0/mlflow/runs/search", json=query)
        .raise_for_status()
        .json()
        .get("runs", [])
    )
    versions = read_json(Path("models/operations/catalog.json"))["state"]["versions"]
    matches = set()
    for run in runs:
        tags = {t["key"]: t["value"] for t in run["data"].get("tags", [])}
        if tags.get("origin") != "historical import" or run["info"]["status"] != "FINISHED":
            continue
        for version in versions:
            if tags.get("release") == version["id"]:
                require(version["id"] not in matches, "Duplicate imported run")
                require(
                    tags["source_run"] == version["run_id"]
                    and tags["source_revision"] == version["revision"],
                    "Tracking provenance mismatch",
                )
                matches.add(version["id"])
    require(len(matches) == len(versions), "Historical runs missing")
    result["verified_imports"] = len(matches)
    return result


def roles(origin: str, first: int, viewer: str, *, compose: bool) -> dict:
    """Verify the role overlay on a loopback origin. Never send keys to the tracking server."""
    from websockets.exceptions import ConnectionClosed

    origin = local(origin)
    with httpx.Client(base_url=origin, trust_env=False, timeout=50) as client:
        require(client.get(API + "/health").is_success, "Public health unavailable")
        require(client.get(API + "/context").status_code == 401, "Anonymous analysis allowed")
        require(client.get(API + "/jobs").status_code == 401, "Anonymous job read allowed")
        client.headers.update({"Authorization": "Bearer " + viewer})
        client.get(API + "/context").raise_for_status()
        require(
            client.get(API + "/pipelines").raise_for_status().json()["can_manage"] is False,
            "Expected viewer access",
        )
        require(client.get(API + "/jobs").status_code == 403, "Viewer job listing allowed")
        require(
            client.post(API + "/jobs", json={}).status_code == 403, "Viewer job submission allowed"
        )
        # The public nginx origin has no metrics route. FastAPI enforces the role
        # separately on the internal scrape listener.
        metrics = client.get("/metrics").status_code
        require(metrics == (404 if compose else 403), "Unexpected viewer metrics response")
    try:
        replay(origin, first, None)
    except ConnectionClosed as exc:
        require(exc.rcvd is not None and exc.rcvd.code == 4401, "Unexpected anonymous close code")
    else:
        raise RuntimeError("Replay allowed anonymous access")
    return dict(
        anonymous_http=401,
        anonymous_replay=4401,
        viewer_jobs=403,
        viewer_metrics=metrics,
        viewer_replay=replay(origin, first, viewer),
    )


def run(
    url: str,
    compose: bool,
    mlflow: str,
    token: str | None = None,
    viewer: str | None = None,
    *,
    base: bool = False,
) -> dict:
    origin = local(url)
    headers = {"Authorization": "Bearer " + token} if token else {}
    with httpx.Client(base_url=origin, trust_env=False, timeout=100, headers=headers) as client:
        report = validate(client, compose, base=base)
    first = read_json(DATA / "snapshot.json")["test_start"]
    report["replay"] = replay(origin, first, token)
    report["authenticated"] = bool(token)
    if viewer:
        require(token and viewer != token, "Set distinct operator and viewer keys")
        report["roles"] = roles(origin, first, viewer, compose=compose)
    if compose:
        with httpx.Client(base_url=local(mlflow), trust_env=False, timeout=45) as tracking:
            report["tracking"] = experiments(tracking)
    report["checked_utc"] = datetime.now(UTC).isoformat()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument(
        "--mode",
        choices=["base", "local", "compose"],
        default="compose",
        help="base checks LightGBM on a standalone demo. local and compose require XGBoost.",
    )
    parser.add_argument("--mlflow", default="http://127.0.0.1:5001")
    parser.add_argument("--report", type=Path)
    parser.add_argument(
        "--check-roles",
        action="store_true",
        help="Require viewer and operator files or keys. Check anonymous denials too.",
    )
    options = parser.parse_args()
    path = os.getenv("GEOMIND_OPERATOR_FILE")
    key = Path(path).read_text("utf8").strip() if path else os.getenv("GEOMIND_OPERATOR_KEY")
    viewer = None
    if options.check_roles:
        path = os.getenv("GEOMIND_VIEWER_FILE")
        viewer = Path(path).read_text("utf8").strip() if path else os.getenv("GEOMIND_VIEWER_KEY")
        require(key and viewer and key != viewer, "Set distinct viewer and operator credentials")
    evidence = run(
        options.url,
        options.mode == "compose",
        options.mlflow,
        key,
        viewer,
        base=options.mode == "base",
    )
    if options.report:
        write_json(options.report, evidence)
    print(json.dumps(evidence, indent=2))
