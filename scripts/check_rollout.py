"""Check every served 60-minute cell after the historical activation rehearsal."""

import argparse
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from backend.explain import replay_features
from backend.snapshot import Snapshot
from geomind.io import checksum, read_json, write_json
from geomind.lifecycle.serving import Predictor, catalog


def check(home: Path, snapshot: Path, batch: Path, reference: Path) -> dict:
    state = catalog(home)
    data = Snapshot(snapshot)
    worker = Predictor(home, replay_features(data), state)
    h = worker.minutes
    times = worker.f.panel.times
    archive = data.forecasts.matrix(h, "lightgbm")[: worker.stop - worker.first]
    if not data.forecasts.info:
        raise ValueError("Missing archive")
    book = data.forecasts.info
    if (
        worker.card["validation"]["intervals"]
        != book["horizons"][str(h)]["calibration"]["lightgbm"]
    ):
        raise ValueError("Calibration did not reproduce")
    original = reference / str(h) / "lightgbm.txt"
    current = home / "packages" / worker.identifier / "model.txt"
    if original.read_text(encoding="utf8") != current.read_text(encoding="utf8"):
        raise ValueError("Original booster text differs after newline normalization")
    table = pq.ParquetFile(batch)
    meta = table.schema_arrow.metadata or {}
    if (
        meta[b"release"].decode() != worker.identifier
        or int(meta[b"generation"]) != worker.generation
    ):
        raise ValueError("Batch version mismatch")
    start = time.perf_counter()
    rows = 0
    for chunk in table.iter_batches(batch_size=16384, use_threads=False):
        z = np.arange(rows, rows + chunk.num_rows) % len(data.ids)
        t = worker.first + np.arange(rows, rows + chunk.num_rows) // len(data.ids)
        for name, values in (("index", t), ("zone_id", np.take(data.ids, z))):
            if not np.array_equal(chunk.column(name).to_numpy(), values):
                raise ValueError(f"Row key mismatch for {name}")
        for name, offset in (
            ("issue", 0),
            ("end", h // 15),
            ("observed_until_exclusive", -worker.f.lag),
        ):
            expected = times[t].tz_convert("UTC").tz_localize(None).to_numpy(
                dtype="datetime64[us]"
            ) + np.timedelta64(offset * 15, "m")
            if not np.array_equal(chunk.column(name).to_numpy(), expected):
                raise ValueError(f"Clock mismatch for {name}")
        point = archive[t - worker.first, z]
        widths = book["horizons"][str(h)]["calibration"]["lightgbm"]["widths"]
        radius = np.take(widths, np.digitize(point, book["edges"]))
        for name, values in (
            ("forecast", point),
            ("lower", np.maximum(0, point - radius)),
            ("upper", point + radius),
        ):
            if not np.array_equal(chunk.column(name).to_numpy(), values):
                raise ValueError(f"Prediction mismatch for {name}")
        rows += len(chunk)
    if rows != archive.size:
        raise ValueError("Incomplete output")
    batch_seconds = time.perf_counter() - start
    latency = []
    for index in np.linspace(worker.first, worker.stop - 1, 97, dtype=int):
        start = time.perf_counter()
        row = worker.infer([int(index)])["frames"][0]
        latency.append((time.perf_counter() - start) * 1000)
        for key, truth in zip(
            ("forecast", "lower", "upper"), data.forecasts.at(index, h, "lightgbm"), strict=True
        ):
            if not np.array_equal(row[key], truth):
                raise ValueError(f"Online disagreement for {key}")
    return dict(
        dataset=data.meta["dataset"],
        catalog_sha256=read_json(home / "catalog.json")["sha256"],
        id=worker.identifier,
        generation=worker.generation,
        horizon=h,
        reference_run=book["id"],
        reference_model_sha256=checksum(original),
        package_model_sha256=checksum(current),
        same_text_after_normalizing_line_endings=True,
        verified_columns=["forecast", "lower", "upper"],
        batch=dict(
            sha256=checksum(batch),
            rows=rows,
            issues=len(archive),
            zones=len(data.ids),
            bytes=batch.stat().st_size,
            verification_seconds=batch_seconds,
            unequal_rows=0,
        ),
        online=dict(
            issues=len(latency),
            rows=len(latency) * len(data.ids),
            unequal_rows=0,
            scope="Single-threaded native inference with preloaded features, one issue at a time, no HTTP",
            p50_ms=float(np.median(latency)),
            p95_ms=float(np.percentile(latency, 95)),
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, default=Path("runs/rehearsal/june.parquet"))
    parser.add_argument("--home", type=Path, default=Path("models/operations"))
    parser.add_argument("--output", type=Path, default=Path("runs/rehearsal/parity.json"))
    args = parser.parse_args()
    result = check(args.home, Path("data/sample/nyc"), args.batch, Path("models/nyc"))
    write_json(args.output, result)
    print(result)
