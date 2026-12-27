"""Development-only intent check. Never include these prompts in the evaluation set."""

import argparse
import platform
from pathlib import Path
from time import perf_counter

import numpy as np

from backend.snapshot import Snapshot
from geomind.copilot.provider import InferenceError, Provider, ProviderSettings, request_body
from geomind.copilot.retrieval import Retriever
from geomind.io import checksum, fingerprint, write_json

CASES = (
    ("Which zones have the highest predicted demand?", "forecast"),
    ("Compare transportation patterns in Brooklyn and Queens.", "compare"),
    ("Where should I position 100 additional vehicles?", "fleet"),
    ("Find five suitable restaurant locations.", "sites"),
    ("Which areas have insufficient hospital accessibility?", "access"),
    ("Show demand hotspots within a selected area.", "hotspots"),
    ("Explain why the forecasting model predicted a spike.", "explain"),
    ("Compare weekday and weekend transportation patterns.", "compare"),
    ("Generate a report for the selected neighbourhood.", "report"),
    ("Explain how vegetation coverage changed over time.", "imagery"),
    ("Assign 70 cars across NYC.", "fleet"),
    ("Could I launch a cafe in Queens?", "sites"),
    ("JFK to LaGuardia, please.", "route"),
    ("What about the greenery in Brooklyn?", "imagery"),
    ("What is the best type of piano?", "unsupported"),
    ("Who founded New York City?", "unsupported"),
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output", type=Path, default=Path("reports/copilot-local-development.json")
    )
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--cpu", required=True)
    args = parser.parse_args()
    settings = ProviderSettings()
    if settings.mode != "local":
        raise SystemExit("Use a local server with GEOMIND_LLM_MODE=local.")
    data = Snapshot(Path("data/sample/nyc"))
    index = Retriever(data.zones)
    engine = Provider(settings)
    records = []
    for message, expected in CASES:
        hints = index.suggestions(index.rank(message))
        t = perf_counter()
        try:
            answer = str(engine.propose(message, hints).intent)
        except InferenceError:
            answer = "invalid"
        elapsed = (perf_counter() - t) * 1000
        record = {
            "question": message,
            "expected": expected,
            "retrieved": [str(v) for v in hints],
            "proposal": answer,
            "correct": answer == expected,
            "ms": round(elapsed, 2),
            "payload_id": fingerprint(request_body(settings.model, message, hints, None)),
        }
        records.append(record)
        print(expected, answer, record["ms"], flush=True)
    index.close()
    result = {
        "scope": "Intent proposals only, development questions, single requests with a loaded server",
        "dataset": data.meta["dataset"],
        "index": index.info(),
        "runtime": args.runtime,
        "cpu": args.cpu,
        "os": platform.platform(),
        "provider_code": checksum(Path("geomind/copilot/provider.py")),
        "weights": checksum(args.weights),
        "proposals": records,
        "correct": sum(r["correct"] for r in records),
        "total": len(records),
        "retrieved_first": sum(
            bool(r["retrieved"]) and r["retrieved"][0] == r["expected"] for r in records
        ),
        "p50_ms": round(float(np.median([r["ms"] for r in records])), 2),
    }
    write_json(args.output, result)
    print({k: result[k] for k in ("correct", "total", "p50_ms", "retrieved_first")})


if __name__ == "__main__":
    main()
