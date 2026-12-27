"""Complete, resumable hourly TLC pickup counts. Keep unrelated service classes separate."""

from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any

import httpx
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from geomind.config import Settings
from geomind.ingestion.ranged import BATCH, scan
from geomind.ingestion.registry import receipt, resolve
from geomind.ingestion.tlc import Kind, columns, inspect_metadata, trip_source
from geomind.io import checksum, fingerprint, read_json, staged, write_json
from geomind.lake.clock import bins, month_bounds

VERSION = "tlc-hourly-1"
REASONS = ("missing_pickup", "outside_partition", "unresolved_pickup_clock", "unmapped_pickup")
SERVICES: tuple[Kind, ...] = ("yellow", "green", "fhvhv")


class Counts:
    """The Yellow silver rejection order, executed in bounded Arrow batches."""

    def __init__(self, month: str, kind: Kind):
        src = columns(kind)
        self.names = [src["pickup"], src["origin"]]
        start, end = month_bounds(month)
        clock = bins(start, end).iloc[::4]
        self.initial = np.datetime64(start, "h").astype(np.int64)
        self.hours = (end - start).days * 24
        self.lookup = np.full(self.hours, -1, dtype=np.int32)
        valid = clock.unambiguous.to_numpy()
        index = clock.wall.to_numpy().astype("datetime64[h]").astype(np.int64) - self.initial
        self.lookup[index[valid]] = np.arange(len(index), dtype=np.int32)[valid]
        self.counts = np.zeros((len(clock), 263), dtype=np.int64)
        self.rejected = dict.fromkeys(REASONS, 0)
        self.seen = 0

    def add(self, batch: pa.RecordBatch) -> None:
        self.seen += batch.num_rows
        time = batch.column(self.names[0]).to_numpy(zero_copy_only=False)
        zones = (
            batch.column(self.names[1]).fill_null(0).to_numpy(zero_copy_only=False).astype(np.int64)
        )
        absent = np.isnat(time)
        # Mask NaT before conversion to avoid arithmetic on the missing sentinel.
        local = time.astype("datetime64[h]").astype(np.int64)
        local[absent] = self.initial
        hour = local - self.initial
        inside = (hour >= 0) & (hour < self.hours) & ~absent
        resolved = self.lookup[hour.clip(0, self.hours - 1)]
        known = inside & (resolved >= 0)
        mapped = known & (zones >= 1) & (zones <= 263)
        for name, flag in zip(
            REASONS, (absent, ~absent & ~inside, inside & ~known, known & ~mapped), strict=True
        ):
            self.rejected[name] += int(flag.sum())
        np.add.at(self.counts, (resolved[mapped], zones[mapped] - 1), 1)

    def check(self, n: int) -> None:
        if self.seen != n or self.counts.sum() + sum(self.rejected.values()) != n:
            raise ValueError("Incomplete service reconciliation")
        if self.counts.max() > np.iinfo(np.int32).max:
            raise ValueError("Count outside archive bounds")


def validate_receipt(record: dict, month: str, kind: Kind) -> None:
    source = trip_source(month, kind)
    info = record["source"]
    raw = info["schema"]["rows"]
    rejected = record["excluded"]
    if (
        record["version"] != VERSION
        or record["id"] != fingerprint({k: v for k, v in record.items() if k != "id"})
        or any(info.get(k) != v for k, v in asdict(source).items())
        or not re.fullmatch("[a-f0-9]{64}", info["sha256"])
        or not re.fullmatch("[a-f0-9]{64}", record["archive_sha256"])
        or info["mode"] not in ("verified_local", "complete_ranged_scan")
        or info["quality"] != "schema_verified"
        or record["service"] != kind
        or raw <= 0
        or record["accepted"] < 0
        or set(rejected) != set(REASONS)
        or any(type(v) is not int or v < 0 for v in rejected.values())
        or record["accepted"] + sum(rejected.values()) != raw
    ):
        raise ValueError("Inconsistent monthly service receipt")


def validate(record: dict, matrix: np.ndarray, month: str, kind: Kind) -> None:
    validate_receipt(record, month, kind)
    n = len(bins(*month_bounds(month))) // 4
    if (
        matrix.shape != (n, 263)
        or matrix.dtype != np.int32
        or (matrix < 0).any()
        or record["accepted"] != int(matrix.sum())
    ):
        raise ValueError("Inconsistent monthly service counts")


def partition(
    cfg: Settings,
    kind: Kind,
    month: str,
    client: httpx.Client,
    *,
    ranged: bool = False,
    refresh: bool = False,
    expected: str | None = None,
) -> tuple[dict[str, Any], np.ndarray]:
    source = trip_source(month, kind)
    base = cfg.home / "service-counts" / kind
    manifest = base / (month + ".json")
    target = base / (month + ".npz")
    registered = receipt(cfg.home, source)
    local = registered.exists()
    path = resolve(cfg.home, source) if local else None
    if not refresh and manifest.is_file():
        rec = read_json(manifest)
        if checksum(target) != rec["archive_sha256"]:
            raise ValueError("Service-count cache changed. Rebuild with --refresh.")
        with np.load(target, allow_pickle=False) as archive:
            matrix = archive["pickups"]
        validate(rec, matrix, month, kind)
        if local and read_json(registered)["sha256"] != rec["source"]["sha256"]:
            raise ValueError("Registered source changed. Rebuild with --refresh.")
        if expected and expected != rec["source"]["sha256"]:
            raise ValueError("Cached source digest differs from the expected release")
        return rec, matrix

    counter = Counts(month, kind)
    if path is not None:
        info = read_json(registered)
        if expected and info["sha256"] != expected:
            raise ValueError("Registered service input digest mismatch")
        with pq.ParquetFile(path, pre_buffer=False) as file:
            if inspect_metadata(file.metadata, kind) != info["schema"]:
                raise ValueError("Input schema changed")
            for batch in file.iter_batches(
                columns=counter.names, batch_size=BATCH, use_threads=False
            ):
                counter.add(batch)
        info = {**info, "mode": "verified_local"}
    elif ranged:
        info = scan(client, kind, month, counter.names, counter.add, expected_sha256=expected)
    else:
        raise FileNotFoundError(f"Download {source.name} first or select --ranged")
    counter.check(info["schema"]["rows"])
    matrix = counter.counts.astype(np.int32)
    record = {
        "version": VERSION,
        "service": kind,
        "source": info,
        "accepted": int(matrix.sum()),
        "excluded": counter.rejected,
    }
    with staged(target) as tmp:
        np.savez_compressed(tmp, pickups=matrix)
        record["archive_sha256"] = checksum(tmp)
        record["id"] = fingerprint(record)
        validate(record, matrix, month, kind)
    write_json(manifest, record)
    return record, matrix
