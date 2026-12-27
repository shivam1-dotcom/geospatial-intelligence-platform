"""Run one sequential, reproducible FastAPI measurement and then score the saved responses."""

import argparse
import gzip
import json
import os
import platform
import subprocess
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import numpy as np
import psutil
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.core import Access
from benchmarks.copilot.reference import Reference
from benchmarks.copilot.score import assess, summarize
from geomind.copilot.database import Answer
from geomind.copilot.queries import Question
from geomind.io import checksum, fingerprint, read_json, write_json

HERE = Path("benchmarks/copilot")
QUESTIONS = HERE / "questions.jsonl"
MODES = ("offline", "postgis", "local")
FREEZE = Path("reports/copilot-freeze.json")
WEIGHTS = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"


def cases() -> list[dict]:
    if checksum(QUESTIONS) != "a2bfa6a03169f214a4fcaaba41f6c88e3d0e67b7efc2c65f554cef24eee462a7":
        raise ValueError("Changed internal question file")
    return [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines()]


def verify(frozen: dict) -> dict:
    current = {name: checksum(Path(name)) for name in frozen["files"]}
    if frozen["id"] != fingerprint(frozen["files"]):
        raise ValueError("Invalid Copilot manifest")
    return current


def snapshot_sql(answer: Answer) -> Answer:
    # All database fields are scalars. Copy before analytical decoration of grouped rows.
    return Answer([dict(row) for row in answer.rows], answer.statement)


def run(mode: str, questions: list[dict]) -> tuple[dict, list[tuple]]:
    assisted = mode == "local"
    store = "qdrant" if mode == "postgis" else "numpy"
    os.environ["GEOMIND_COPILOT_STORE"] = store
    if not assisted:
        os.environ["GEOMIND_LLM_MODE"] = "disabled"
    app = create_app(
        access=Access(require_auth=False, viewer_key=None, operator_key=None, requests_minute=360),
        static=Path("unused"),
    )
    copilot = app.state.copilot
    system = copilot.public()
    if (
        system["analytics"] != ("postgis" if mode == "postgis" else "duckdb")
        or system["retrieval"] != store
        or system["inference"]["mode"] != ("local" if assisted else "disabled")
    ):
        raise ValueError("Check the database and local inference configuration")
    db = copilot.svc.db
    execute = db.run
    captured: list[tuple[Question, Answer]] = []

    def record(query: Question) -> Answer:
        answer = execute(query)
        captured.append((query, snapshot_sql(answer)))
        return answer

    results = []
    with TestClient(app) as client, patch.object(db, "run", record):
        for case in questions:
            captured.clear()
            body = {
                "index": 14660,
                "message": case["message"],
                "use_model": assisted,
                **case.get("input", {}),
            }
            start = perf_counter()
            response = client.post("/api/v1/copilot/chat?include_report=true", json=body)
            data = response.json()
            duration = (perf_counter() - start) * 1000
            if response.status_code != 200:
                data = {"status": "http_error", "message": "HTTP " + str(response.status_code)}
            results.append((case, data, list(captured), duration))
            print(case["id"], data["status"], round(duration, 1), flush=True)
    system["index"] = copilot.index.info()
    copilot.index.close()
    return system, results


def score(measured: list[tuple]) -> tuple[list, dict]:
    oracle = Reference()
    records = []
    for case, data, captured, elapsed in measured:
        trace = [oracle.verify_statement(q.model_dump(), answer.rows) for q, answer in captured]
        row = assess(oracle, case, data, trace)
        row["ms"] = round(elapsed, 2)
        records.append(row)
    ms = [r["ms"] for r in records]
    warm = ms[1:]
    latency = {
        "first_ms": ms[0],
        "first_id": records[0]["id"],
        "subsequent": len(warm),
        "p50_ms": round(float(np.median(warm)), 2),
        "p95_ms": round(float(np.percentile(warm, 95)), 2),
        "max_ms": max(warm),
    }
    return records, summarize(records) | {"latency": latency}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("--cpu", required=True)
    parser.add_argument("--runtime", help="PostGIS or llama.cpp version and launch configuration")
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--raw", type=Path, help="Optional private .json.gz file for manual review")
    parser.add_argument(
        "--development",
        action="store_true",
        help="Permit a changed implementation for development only",
    )
    args = parser.parse_args()
    release = read_json(FREEZE)
    files = verify(release)
    code = fingerprint(files)
    if not args.development and code != release["id"]:
        parser.error("Implementation changed. Use --development for follow-up measurements.")
    if args.mode != "offline" and not args.runtime:
        parser.error("Supply a runtime description for the optional service")
    if args.mode == "local" and (not args.weights or checksum(args.weights) != WEIGHTS):
        parser.error("Use the pinned local model")
    phase = "development" if args.development else "frozen"
    dest = args.output or Path(f"reports/copilot-{phase}-{args.mode}.json")
    if dest.exists():
        parser.error("Select a fresh --output path to preserve prior measurements")
    questions = cases()
    packages = [
        "numpy",
        "duckdb",
        "geographiclib",
        "shapely",
        "pyproj",
        "pyarrow",
        "scipy",
        "scikit-learn",
        "fastapi",
        "httpx",
    ]
    if args.mode == "postgis":
        packages += ["psycopg", "qdrant-client"]
    system, measured = run(args.mode, questions)
    if args.raw:
        with gzip.open(args.raw, "xt", encoding="utf-8") as f:
            json.dump(
                [{"question": q["id"], "reply": v} for q, v, _, _ in measured], f, allow_nan=False
            )
    results, summary = score(measured)
    payload = {
        "phase": phase,
        "mode": args.mode,
        "system": system,
        "question_sha256": checksum(QUESTIONS),
        "implementation": code,
        "changes": {k: v for k, v in files.items() if v != release["files"][k]},
        "revision": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "scoring": {str(p.name): checksum(p) for p in HERE.glob("*.py")},
        "evaluator": "One FastAPI test client, first request separate, issue 14660, HTML included, SQL captured in memory, scoring after measurement",
        "runtime": args.runtime,
        "weights_sha256": WEIGHTS if args.mode == "local" else None,
        "cpu": args.cpu,
        "logical_cores": os.cpu_count(),
        "physical_memory": psutil.virtual_memory().total,
        "os": platform.platform(),
        "python": platform.python_version(),
        "packages": {p: version(p) for p in packages},
        "threads": {
            k: os.environ.get(k)
            for k in (
                "OMP_NUM_THREADS",
                "OPENBLAS_NUM_THREADS",
                "MKL_NUM_THREADS",
                "POLARS_MAX_THREADS",
            )
        },
        "summary": summary,
        "records": results,
    }
    write_json(dest, payload)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
