"""Audit up to one day of historical pickup events with local and optional Kafka delivery."""

import argparse
import os
import platform
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np
import psutil

from geomind.io import checksum, fingerprint, read_json, write_json
from geomind.streaming.events import Event, Trip
from geomind.streaming.kafka import Broker, drain, send
from geomind.streaming.pickups import trips
from geomind.streaming.store import Channel, Consumer, Retryable, Store

START = datetime.fromisoformat("2024-06-18T00:00:00-04:00")
DUPLICATES = 8


def intervals(sink: Consumer) -> list[dict]:
    results: list[dict] = []
    while page := sink.intervals(limit=10000, offset=len(results)):
        results.extend(page)
        if len(page) < 10000:
            break
    return results


def stop(meta: dict) -> datetime:
    return START + timedelta(hours=meta["audit_hours"])


def reconstruction(rows: list[dict], meta: dict) -> dict:
    bins = meta["audit_hours"] * 4
    grid = np.zeros((bins, len(meta["zone_ids"])), dtype="int64")
    index = {str(k): i for i, k in enumerate(meta["zone_ids"])}
    if len(rows) > bins * len(index) * 8:
        raise ValueError("Unexpected result size")
    for row in rows:
        if row["kind"] != "trip" or row["measure"] != "pickups" or row["study"] != meta["dataset"]:
            raise ValueError("Wrong event stream")
        i = int((datetime.fromisoformat(row["start"]) - START).total_seconds() // 900)
        if i not in range(bins):
            raise ValueError("Unexpected quarter")
        grid[i, index[row["subject"]]] += int(row["amount"])
    published = read_json(Path("data/gold/full/manifest.json"))
    panel = Path("data/gold/full/panel.parquet")
    if (
        published["dataset"] != meta["dataset"]
        or checksum(panel) != published["files"]["panel.parquet"]
    ):
        raise ValueError("Unverified gold panel")
    import duckdb

    with duckdb.connect(config={"threads": "1"}) as connection:
        df = connection.execute(
            "select ts,zone_id,pickups from read_parquet(?) where ts>=? and ts<? order by ts,zone_id",
            [
                str(panel),
                START.astimezone(UTC).replace(tzinfo=None),
                stop(meta).astimezone(UTC).replace(tzinfo=None),
            ],
        ).fetchnumpy()
    target = df["pickups"].reshape(grid.shape)
    if not np.array_equal(df["zone_id"].reshape(grid.shape), np.tile(meta["zone_ids"], (bins, 1))):
        raise RuntimeError("Cannot verify geographic order")
    if not np.array_equal(target, grid):
        raise RuntimeError("Replayed results disagree with published panel")
    return dict(
        quarters=grid.sum(axis=1).tolist(),
        total=int(grid.sum()),
        zero=int((grid == 0).sum()),
        matched_cells=grid.size,
        grid=fingerprint(grid.tolist()),
    )


def replay_local(path: Path, topic: str, events: list[Event], study: dict) -> dict:
    start = perf_counter()
    with Store(path) as store:
        written = store.publish(topic, events)
        consumer = store.consumer("audit")
        summary = consumer.drain(topic)
        elapsed = perf_counter() - start
        if written != len(events) or summary["accepted"] != len(events):
            raise RuntimeError("Incomplete local ingestion")
        stats = reconstruction(intervals(consumer), study)
        # Keep test perturbations outside the throughput measurement.
        event = events[0]
        assert isinstance(event.data, Trip)
        conflict = event.model_copy(update={"data": Trip(zone=2 if event.data.zone == 1 else 1)})
        expired = event.model_copy(update={"key": "injected-very-late"})
        store.publish(topic, [*events[:DUPLICATES], conflict, expired, b'{"malformed":true}'])
        pending = consumer.pending(topic)

        def fail() -> None:
            raise Retryable("forced failure")

        try:
            consumer.apply(Channel(topic), pending, before_commit=fail, attempts=1)
        except Retryable:
            pass
        else:
            raise RuntimeError("Expected transaction to fail")
    with Store(path) as restored:
        sink = restored.consumer("audit")
        if len(sink.pending(topic)) != DUPLICATES + 3:
            raise RuntimeError("Uncommitted records were lost")
        audit = sink.drain(topic)
        expected = dict(duplicate=DUPLICATES, conflict=1, late=1, invalid=1, retries=0)
        if audit != expected:
            raise RuntimeError("Inconsistent quarantine counts")
        sink.seal(Channel(topic), stop(study))
        windows = intervals(sink)
        if not all(r["closed"] for r in windows) or reconstruction(windows, study) != stats:
            raise RuntimeError("Inconsistent final windows")
    return dict(
        elapsed_s=elapsed, events_per_s=written / elapsed, accepted=written, restart=audit, **stats
    )


class Interrupted(Exception):
    pass


def replay_broker(path: Path, topic: str, events: list[Event], study: dict) -> dict:
    from confluent_kafka import libversion

    broker = Broker()
    if broker.bootstrap.split(":")[0] not in ("127.0.0.1", "localhost", "kafka"):
        raise ValueError("This integration exercise uses an isolated local test broker")
    start = perf_counter()
    delivery = send(broker, topic, events)
    with Store(path) as store:
        consumer = store.consumer(topic)
        first = drain(broker, topic, consumer, limit=len(events), idle_s=30)
        elapsed = perf_counter() - start
        if first["counts"].get("accepted") != len(events):
            raise RuntimeError("Incomplete broker ingestion")
        stats = reconstruction(intervals(consumer), study)
    # Fresh group, same source. The interruption leaves a committed local prefix.
    reader = topic + "-crash"

    def interrupt() -> None:
        raise Interrupted()

    with Store(path) as store:
        other = store.consumer(reader)
        try:
            drain(broker, topic, other, limit=128, idle_s=30, after_local_commit=interrupt)
        except Interrupted:
            prefix = sum(r["accepted"] for r in other.status())
        else:
            raise RuntimeError("Expected the broker offset commit to be interrupted")
    with Store(path) as restored:
        sink = restored.consumer(reader)
        resume = drain(broker, topic, sink, limit=len(events), idle_s=30)
        if (
            not prefix
            or resume["counts"].get("recovered") != prefix
            or reconstruction(intervals(sink), study) != stats
        ):
            raise RuntimeError("Failed recovery of unacknowledged delivery")
        send(broker, topic, events[:DUPLICATES])
        again = drain(broker, topic, sink, limit=DUPLICATES, idle_s=30)
        if (
            again["counts"].get("duplicate") != DUPLICATES
            or reconstruction(intervals(sink), study) != stats
        ):
            raise RuntimeError("Duplicate broker delivery changed the aggregate")
    with Store() as blank:
        try:
            drain(broker, topic, blank.consumer(reader), limit=1, idle_s=15)
        except RuntimeError as e:
            if "ahead of local state" not in str(e):
                raise
        else:
            raise RuntimeError("Failed to detect missing sink state")
    return dict(
        missing_sink_rejected=True,
        elapsed_s=elapsed,
        events_per_s=len(events) / elapsed,
        producer=delivery,
        initial=first,
        committed_prefix=prefix,
        restart=resume,
        republished=again,
        client=version("confluent-kafka"),
        library=libversion()[0],
        **stats,
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cpu", required=True)
    p.add_argument("--hours", type=int, choices=range(1, 25), default=1)
    p.add_argument("--kafka", action="store_true")
    p.add_argument("--runtime")
    p.add_argument("--output", type=Path, default=Path("reports/stream-ingestion.json"))
    p.add_argument("--state", type=Path, default=Path("runs/stream-audit"))
    args = p.parse_args()
    if args.kafka and not args.runtime:
        p.error("Provide the broker version and configuration")
    meta = read_json(Path("data/sample/nyc/snapshot.json"))
    meta["audit_hours"] = args.hours
    t = perf_counter()
    events = list(trips(Path("data/silver/yellow"), meta, START, stop(meta)))
    source_s = perf_counter() - t
    if len(events) < 256 or any(e.occurred_at >= e.available_at for e in events):
        raise RuntimeError("Incomplete source coverage or missing release delays")
    name = "geomind-study-" + uuid4().hex[:12]
    root = args.state / name
    source = read_json(Path("data/silver/yellow/month=2024-06/trips.json"))
    data = dict(
        cpu=args.cpu,
        cores=os.cpu_count(),
        memory=psutil.virtual_memory().total,
        platform=platform.platform(),
        python=platform.python_version(),
        dataset=meta["dataset"],
        source=source["sha256"],
        start=START.isoformat(),
        stop_exclusive=stop(meta).isoformat(),
        events=len(events),
        release_delay="end of bin plus 15 minutes",
        topic=name,
        batch=500,
        lateness_seconds=1800,
        source_s=source_s,
        method="Single pass, producer through durable sink, including setup, excluding the common verified source scan, validation and fault injection. Kafka includes initial group assignment.",
        local=replay_local(root / "local.sqlite", name, events, meta),
        broker=args.runtime,
        kafka=replay_broker(root / "kafka.sqlite", name, events, meta) if args.kafka else None,
        code={
            name: checksum(Path("geomind/streaming") / name)
            for name in ("__init__.py", "events.py", "kafka.py", "pickups.py", "store.py")
        }
        | {"check_stream.py": checksum(Path(__file__))},
    )
    write_json(args.output, data)
    print(data["local"])
    if args.kafka:
        print(data["kafka"])


if __name__ == "__main__":
    main()
