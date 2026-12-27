"""Standalone worker. Run with python -m backend.worker in the same release as the API."""

import argparse
import logging
import os
import signal
from pathlib import Path
from time import time


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Run at most one queued job")
    parser.add_argument("--check", action="store_true", help="Check the worker heartbeat")
    args = parser.parse_args()
    heartbeat = Path(os.getenv("GEOMIND_WORKER_HEARTBEAT", "runs/jobs/worker.heartbeat"))
    if args.check:
        limit = int(os.getenv("GEOMIND_LEASE_SECONDS", "180")) + 10
        if not heartbeat.is_file() or not 0 <= time() - heartbeat.stat().st_mtime < limit:
            raise SystemExit("Worker heartbeat missing or stale")
        return

    from backend.explain import Explainer
    from backend.jobs.service import JobSettings, Runner
    from backend.snapshot import Snapshot

    logging.basicConfig(format="%(message)s", level=logging.WARNING)
    logging.getLogger("geomind").setLevel(logging.INFO)
    settings = JobSettings()
    if settings.job_mode == "disabled":
        raise SystemExit("Background execution is disabled in this deployment")
    data = Snapshot(Path(os.getenv("GEOMIND_BUNDLE", "data/sample/nyc")))
    worker = Runner(
        settings,
        Explainer(data),
        Path(os.getenv("GEOMIND_DEPLOYMENT_DIR", "models/operations")),
    )
    if args.once:
        worker.once()
        return
    if port := os.getenv("GEOMIND_WORKER_METRICS_PORT"):
        from prometheus_client import start_http_server

        start_http_server(int(port), addr=os.getenv("GEOMIND_WORKER_METRICS_HOST", "127.0.0.1"))
    heartbeat.parent.mkdir(parents=True, exist_ok=True)
    for event in (signal.SIGTERM, signal.SIGINT):
        signal.signal(event, lambda *_: worker.stop())
    try:
        worker.serve(heartbeat)
    finally:
        heartbeat.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
