"""A reproducible retrospective TLC service comparison, isolated from fitted models."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import httpx
import numpy as np

from geomind.config import NY, Settings
from geomind.io import checksum, fingerprint, read_json, staged, verify_bundle, write_json
from geomind.lake.patterns import Calendar
from geomind.lake.service_counts import REASONS, SERVICES, VERSION, partition, validate_receipt

FILE = "counts.npz"


def identity(meta: dict, sources: dict, counts: np.ndarray) -> dict:
    # Local vs streamed reads and acquisition times must not change the data identifier.
    months = [p["month"] for p in meta["sources"]]
    return {
        "version": VERSION,
        "dataset": meta["dataset"],
        "history": meta["files"]["history.npz"],
        "zone_ids": meta["zone_ids"],
        "months": months,
        "services": list(SERVICES),
        "sources": {
            kind: {m: sources[kind][m]["source"]["sha256"] for m in months} for kind in SERVICES
        },
        "count_sha256": hashlib.sha256(counts.astype("<i4", copy=False).tobytes()).hexdigest(),
    }


def reconcile(
    meta: dict, pickups: np.ndarray, counts: np.ndarray, sources: dict
) -> tuple[Calendar, dict]:
    city = Calendar(meta)
    n = len(meta["zone_ids"])
    if (
        city.first
        != datetime.fromisoformat(city.months[0] + "-01").replace(tzinfo=NY).astimezone(UTC)
        or len(city.months) != len(set(city.months))
        or meta["bins"] % 4
        or meta["missing_cells"]
        or pickups.shape != (meta["bins"], n)
        or counts.shape != (len(SERVICES), meta["bins"] // 4, n)
        or counts.dtype != np.int32
        or np.any(counts < 0)
        or not np.isfinite(pickups).all()
        or (pickups < 0).any()
        or pickups.sum(dtype=np.int64) != meta["total"]
        or set(sources) != set(SERVICES)
    ):
        raise ValueError("Inconsistent service counts or study dimensions")
    if not np.array_equal(counts[0], pickups.reshape(-1, 4, n).sum(axis=1)):
        raise ValueError("Yellow count differs from the quarter-hour history")
    totals = {}
    for s, kind in enumerate(SERVICES):
        if set(sources[kind]) != set(city.months):
            raise ValueError("Missing or unexpected service partition")
        raw = 0
        rejected = dict.fromkeys(REASONS, 0)
        outside = {}
        for m, month in enumerate(city.months):
            entry = sources[kind][month]
            validate_receipt(entry, month, kind)
            if kind == "yellow":
                silver = meta["sources"][m]
                if (
                    entry["source"]["sha256"] != silver["input"]
                    or entry["accepted"] != silver["accepted"]
                    or entry["source"]["schema"]["rows"] != silver["raw"]
                    or {k: v for k, v in entry["excluded"].items() if v} != silver["rejected"]
                ):
                    raise ValueError("Yellow partition disagrees with the published audit")
            keep = int(counts[s, city.month[::4] == m].sum(dtype=np.int64))
            outside[month] = entry["accepted"] - keep
            if outside[month] < 0 or (n == 263 and outside[month] != 0):
                raise ValueError("Monthly total disagrees with service counts")
            raw += entry["source"]["schema"]["rows"]
            for k in rejected:
                rejected[k] += entry["excluded"][k]
        totals[kind] = {
            "raw": raw,
            "excluded": rejected,
            "outside_study": outside,
            "pickups": int(counts[s].sum(dtype=np.int64)),
        }
    return city, totals


def pins(expected: Path | None, meta: dict) -> dict:
    if expected is None:
        return {}
    ref = read_json(expected)
    if (
        ref["id"] != fingerprint({k: v for k, v in ref.items() if k != "id"})
        or ref["dataset"] != meta["dataset"]
    ):
        raise ValueError("Changed or incompatible expected service manifest")
    return ref


def publish(
    cfg: Settings,
    bundle: Path,
    *,
    ranged: bool = False,
    refresh: bool = False,
    expected: Path | None = None,
) -> dict:
    meta = read_json(bundle / "snapshot.json")
    history = bundle / "history.npz"
    if (
        [x["month"] for x in meta["sources"]] != cfg.study.months
        or meta["zone_ids"] != list(cfg.study.zone_ids or range(1, 264))
        or checksum(history) != meta["files"][history.name]
    ):
        raise ValueError("Profile or pickup history differs from this release")
    ref = pins(expected, meta)
    ids = np.array(meta["zone_ids"]) - 1
    counts = np.zeros((len(SERVICES), meta["bins"] // 4, len(ids)), dtype=np.int32)
    records: dict[str, dict] = {k: {} for k in SERVICES}
    with httpx.Client(timeout=100, headers={"User-Agent": "GeoMindAI/0.1 TLC-research"}) as client:
        for i, kind in enumerate(SERVICES):
            offset = 0
            for j, month in enumerate(cfg.study.months):
                sha = meta["sources"][j]["input"] if kind == "yellow" else None
                if ref:
                    sha = ref["sources"][kind][month]
                rec, matrix = partition(
                    cfg, kind, month, client, ranged=ranged, refresh=refresh, expected=sha
                )
                records[kind][month] = rec
                counts[i, offset : offset + len(matrix)] = matrix[:, ids]
                offset += len(matrix)
            if offset != counts.shape[1]:
                raise ValueError("Incomplete hourly service calendar")
    with np.load(history, allow_pickle=False) as data:
        _, totals = reconcile(meta, data["pickups"], counts, records)
    keys = identity(meta, records, counts)
    release = fingerprint(keys)
    if ref and ref["release"] != release:
        raise ValueError("Service result differs from the pinned release")
    home = bundle / "services"
    with staged(home / FILE) as temp:
        np.savez_compressed(temp, pickups=counts)
    record = {
        **keys,
        "release": release,
        "partitions": records,
        "totals": totals,
        "hours": counts.shape[1],
        "files": {FILE: checksum(home / FILE)},
    }
    record["id"] = fingerprint(record)
    write_json(home / "manifest.json", record)
    return record


class Services:
    """Immutable service, elapsed UTC hour and pickup-zone cube."""

    def __init__(self, home: Path, meta: dict, pickups: np.ndarray):
        rec = verify_bundle(home, (FILE,))
        with np.load(home / FILE, allow_pickle=False) as data:
            self.counts = data["pickups"]
        self.city, totals = reconcile(meta, pickups, self.counts, rec["partitions"])
        keys = identity(meta, rec["partitions"], self.counts)
        if (
            any(rec[k] != v for k, v in keys.items())
            or rec["hours"] != self.counts.shape[1]
            or rec["release"] != fingerprint(keys)
            or rec["totals"] != totals
        ):
            raise ValueError("Service archive disagrees with its manifest")
        self.counts.flags.writeable = False
        self.release = rec["release"]
        self.manifest = rec
