"""Measure the running service over loopback, with bounded load and a correctness check."""

import os
import platform
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
import numpy as np
import psutil


def measure(url: str, samples: int, workers: int) -> dict:
    parsed = urlsplit(url)
    if (
        parsed.hostname not in ("localhost", "127.0.0.1", "::1")
        or parsed.scheme not in ("http", "https")
        or parsed.username
    ):
        raise ValueError("Benchmark the local test instance over loopback")
    if not 1 <= workers <= 8 or not 5 <= samples <= 120:
        raise ValueError("Use 1–8 workers and 5–120 samples")
    key = os.getenv("GEOMIND_BENCHMARK_KEY")
    headers = {"Authorization": "Bearer " + key} if key else {}
    with httpx.Client(
        base_url=url.rstrip("/") + "/api/v1/", headers=headers, trust_env=False, timeout=20
    ) as client:
        context = client.get("context").raise_for_status().json()
        i = context["default_index"]
        cases = [
            ("summary", "GET", f"mobility/statistics?index={i}&horizon=60", None),
            (
                "polygon",
                "POST",
                "spatial/query",
                {"ring": [[-74.02, 40.747], [-73.97, 40.747], [-73.97, 40.787], [-74.02, 40.787]]},
            ),
        ]
        result = {}
        for name, method, path, body in cases:

            def query(
                _: int, method: str = method, path: str = path, body: dict | None = body
            ) -> tuple[float, bytes, str | None]:
                start = time.perf_counter_ns()
                response = client.request(method, path, json=body).raise_for_status()
                return (
                    (time.perf_counter_ns() - start) / 1e6,
                    response.content,
                    response.headers.get("X-GeoMind-Cache"),
                )

            values = []
            with ThreadPoolExecutor(max_workers=workers) as pool:
                warm = list(pool.map(query, range(3 * workers)))
                outputs = list(pool.map(query, range(samples)))
            for duration, data, _ in outputs:
                if data != warm[0][1]:
                    raise ValueError("The benchmark received inconsistent content")
                values.append(round(duration, 3))
            result[name] = {
                "path": path,
                "body": body,
                "sample_ms": values,
                "median_ms": round(float(np.median(values)), 3),
                "p95_ms": round(float(np.percentile(values, 95, method="inverted_cdf")), 3),
                "response_bytes": len(outputs[0][1]),
                "cache": {k: sum(header == k for _, _, header in outputs) for k in ("HIT", "MISS")},
            }
    return {
        "measured": datetime.now(UTC).isoformat(),
        "dataset": context["dataset"],
        "study_pickups": context["total"],
        "zones": len(context["zone_ids"]),
        "samples_per_case": samples,
        "concurrency": workers,
        "warmups_per_case": 3 * workers,
        "method": "Persistent HTTP connections over loopback. Full response, nearest-rank P95. Verify identical bodies.",
        "host": {
            "os": platform.system(),
            "python": platform.python_version(),
            "processor": platform.processor(),
            "cores": psutil.cpu_count(),
            "ram_bytes": psutil.virtual_memory().total,
        },
        "results": result,
    }
