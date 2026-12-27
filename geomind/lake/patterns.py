"""Materialize exact historical flow and distance counts without exporting trips."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from geomind.config import NY, Settings
from geomind.io import checksum, fingerprint, read_json, staged, verify_bundle, write_json

VERSION = "patterns-1"
FILE = "counts.npz"
# The last three columns follow the mapped destinations. Apply rules in this order.
UNRESOLVED = ("invalid_time", "unmapped", "outside_study")
THRESHOLDS = (1, 2, 5, 10, 20, 40)
BANDS = (
    "0 km",
    ">0 to <1 km",
    "1 to <2 km",
    "2 to <5 km",
    "5 to <10 km",
    "10 to <20 km",
    "20 to <40 km",
    "40+ km",
    "Unknown",
)
PERIODS = ("overnight", "morning", "afternoon", "evening")


class Calendar:
    """Classify elapsed UTC intervals by local pickup date, weekend and six-hour band."""

    def __init__(self, meta: dict):
        first = datetime.fromisoformat(meta["start_utc"]).astimezone(UTC)
        if meta["minutes"] != 15 or meta["timezone"] != "America/New_York":
            raise ValueError("Expected quarter hours in the NYC release")
        self.months = [p["month"] for p in meta["sources"]]
        zone_times = [
            (first + timedelta(minutes=15 * i)).astimezone(NY) for i in range(meta["bins"])
        ]
        days = sorted({t.date() for t in zone_times})
        lookup = {d: i for i, d in enumerate(days)}
        self.date = np.asarray([lookup[t.date()] for t in zone_times], dtype=np.int32)
        self.hour = np.asarray([t.hour for t in zone_times], dtype=np.int32)
        self.weekday = np.asarray([t.weekday() for t in zone_times], dtype=np.int32)
        self.month = np.asarray(
            [self.months.index(t.date().isoformat()[:7]) for t in zone_times], dtype=np.int32
        )
        self.slot = self.month * 8 + (self.weekday >= 5) * 4 + self.hour // 6
        self.first = first
        self.blocks = len(self.months) * 8

    def check(self, counts: np.ndarray, flows: np.ndarray, distances: np.ndarray) -> None:
        n = counts.shape[1]
        if (
            flows.shape != (self.blocks, n, n + len(UNRESOLVED))
            or distances.shape != (self.blocks, n, len(BANDS))
            or len(counts) != len(self.slot)
            or any(a.dtype != np.int32 or np.any(a < 0) for a in (flows, distances))
        ):
            raise ValueError("Invalid aggregate shape or count")
        if not np.isfinite(counts).all() or np.any(counts < 0):
            raise ValueError("A complete pickup panel is required for exact reconciliation")
        expected = np.zeros((self.blocks, n), dtype=np.int64)
        np.add.at(expected, self.slot, counts.astype(np.int64))
        for title, cube in (("flows", flows), ("distances", distances)):
            if not np.array_equal(expected, cube.sum(axis=2, dtype=np.int64)):
                raise ValueError(f"Unreconciled {title} by local period and pickup zone")


def aggregate(
    cfg: Settings, calendar: Calendar, ids: Sequence[int]
) -> tuple[np.ndarray, np.ndarray]:
    import pandas as pd

    from geomind.lake.session import database, sql_path
    from geomind.lake.silver import silver_path

    n = len(ids)
    flows = np.zeros((calendar.blocks, n, n + len(UNRESOLVED)), dtype=np.int32)
    distances = np.zeros((calendar.blocks, n, len(BANDS)), dtype=np.int32)
    clock = pd.DataFrame(
        {
            "utc_hour": pd.date_range(
                calendar.first.replace(tzinfo=None), periods=len(calendar.slot[::4]), freq="h"
            ).as_unit("us"),
            "block_id": calendar.slot[::4],
        }
    )
    dimension = pd.DataFrame({"zone_id": ids, "pos": range(n)})
    bands = " ".join(f"WHEN distance_km<{v} THEN {i + 1}" for i, v in enumerate(THRESHOLDS))
    with database(cfg) as con:
        con.register("calendar_hours", clock)
        con.register("dimension", dimension)
        for month in calendar.months:
            # Unusable ends have precedence even when destination is also unknown.
            data = con.execute(f"""
                WITH classified AS (
                   SELECT block_id, a.pos AS origin_idx,
                      CASE WHEN dropoff_utc IS NULL THEN {n}
                           WHEN destination IS NULL THEN {n + 1}
                           ELSE coalesce(b.pos,{n + 2}) END AS dest_idx,
                      CASE WHEN distance_km IS NULL THEN {len(BANDS) - 1}
                           WHEN distance_km=0 THEN 0 {bands} ELSE {len(BANDS) - 2} END AS band
                   FROM read_parquet({sql_path(silver_path(cfg.home, month))},hive_partitioning=false) t
                   JOIN dimension a ON a.zone_id=t.origin
                   LEFT JOIN dimension b ON b.zone_id=t.destination
                   JOIN calendar_hours ON date_trunc('hour',pickup_utc)=utc_hour
                )
                SELECT block_id,origin_idx,coalesce(dest_idx,band) AS output_idx,
                       grouping(band) AS is_flow,count(*)::INTEGER AS trips
                FROM classified
                GROUP BY GROUPING SETS ((block_id,origin_idx,dest_idx),(block_id,origin_idx,band))
            """).fetchnumpy()
            for flag, cube in ((1, flows), (0, distances)):
                mask = data["is_flow"] == flag
                idx = tuple(data[k][mask] for k in ("block_id", "origin_idx", "output_idx"))
                cube[idx] = data["trips"][mask]
    return flows, distances


def publish(cfg: Settings, bundle: Path) -> dict:
    """Add an independent, content-addressed sidecar to an existing matching release."""
    from geomind.lake.session import database, sql_path
    from geomind.lake.silver import silver_path

    src = read_json(cfg.gold / "manifest.json")
    meta = read_json(bundle / "snapshot.json")
    if (
        src["dataset"] != meta["dataset"]
        or src["zone_ids"] != meta["zone_ids"]
        or [x["month"] for x in meta["sources"]] != cfg.study.months
        or [x["month"] for x in src["partitions"]] != cfg.study.months
        or src["pickups"] != meta["total"]
    ):
        raise ValueError("The snapshot and local trip release differ")
    history = bundle / "history.npz"
    matrix = cfg.gold / "flows.parquet"
    if (
        checksum(history) != meta["files"][history.name]
        or checksum(matrix) != src["files"][matrix.name]
    ):
        raise ValueError("Changed pickup history or origin-destination totals")
    for p in src["partitions"]:
        if checksum(silver_path(cfg.home, p["month"])) != p["sha256"]:
            raise ValueError("Changed cleaned trip partition")
    ids = src["zone_ids"]
    city = Calendar(meta)
    flows, distances = aggregate(cfg, city, ids)
    with np.load(history, allow_pickle=False) as values:
        city.check(values["pickups"], flows, distances)
    # Compare every origin and destination with the previously generated warehouse.
    reference = np.zeros((len(ids), len(ids)), dtype=np.int64)
    lookup = {z: i for i, z in enumerate(ids)}
    with database(cfg) as con:
        for a, b, count in con.execute(
            f"SELECT origin,destination,trips FROM read_parquet({sql_path(matrix)})"
        ).fetchall():
            reference[lookup[a], lookup[b]] = count
    if (
        not np.array_equal(reference, flows[:, :, : len(ids)].sum(axis=0))
        or flows.sum() != meta["total"]
    ):
        raise ValueError("Origin-destination matrix disagrees with the warehouse")
    dest = bundle / "patterns"
    with staged(dest / FILE) as temp:
        np.savez_compressed(temp, flows=flows, distances=distances)
    report = {
        "version": VERSION,
        "dataset": meta["dataset"],
        "zone_ids": ids,
        "history": checksum(history),
        "gold_matrix": checksum(matrix),
        "sources": {p["month"]: p["sha256"] for p in src["partitions"]},
        "files": {FILE: checksum(dest / FILE)},
        "months": city.months,
        "periods": list(PERIODS),
        "blocks": city.blocks,
        "pickups": int(flows.sum()),
        "paired": int(reference.sum()),
        "positive_pairs": int(np.count_nonzero(reference)),
        "same_zone": int(np.trace(reference)),
        "unresolved": {k: int(flows[:, :, len(ids) + i].sum()) for i, k in enumerate(UNRESOLVED)},
        "distance_bands": dict(zip(BANDS, distances.sum(axis=(0, 1)).tolist(), strict=True)),
    }
    report["id"] = fingerprint(report)
    write_json(dest / "manifest.json", report)
    return report


class Patterns:
    def __init__(self, home: Path, meta: dict, pickups: np.ndarray):
        rec = verify_bundle(home, (FILE,))
        if (
            rec["version"] != VERSION
            or rec["dataset"] != meta["dataset"]
            or rec["zone_ids"] != meta["zone_ids"]
            or rec["history"] != meta["files"]["history.npz"]
            or rec["months"] != [p["month"] for p in meta["sources"]]
        ):
            raise ValueError("Pattern archive belongs to another study")
        self.calendar = Calendar(meta)
        with np.load(home / FILE, allow_pickle=False) as data:
            self.flows = data["flows"]
            self.distances = data["distances"]
        self.calendar.check(pickups, self.flows, self.distances)
        n = len(meta["zone_ids"])
        matrix = self.flows[:, :, :n].sum(axis=0)
        if (
            rec["periods"] != list(PERIODS)
            or rec["blocks"] != self.calendar.blocks
            or rec["pickups"] != meta["total"]
            or self.flows.sum() != rec["pickups"]
            or rec["paired"] != matrix.sum()
            or rec["same_zone"] != np.trace(matrix)
            or rec["positive_pairs"] != np.count_nonzero(matrix)
            or rec["distance_bands"]
            != dict(zip(BANDS, self.distances.sum(axis=(0, 1)).tolist(), strict=True))
            or rec["unresolved"]
            != {k: int(self.flows[:, :, n + i].sum()) for i, k in enumerate(UNRESOLVED)}
        ):
            raise ValueError("Pattern archive totals differ from its manifest")
        self.flows.flags.writeable = False
        self.distances.flags.writeable = False
        self.id = rec["id"]
