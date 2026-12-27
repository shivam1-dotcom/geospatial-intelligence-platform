"""Validate trip partitions. A row ID always points back to the immutable source."""

import time
from datetime import timedelta
from pathlib import Path
from typing import Any

from geomind.config import Settings
from geomind.ingestion.registry import resolve
from geomind.ingestion.tlc import inspect_trips, trip_source
from geomind.io import checksum, read_json, write_json
from geomind.lake.clock import bins, month_bounds
from geomind.lake.session import database, publish, sql_path

VERSION = "yellow-silver-1"


def silver_path(home: Path, month: str) -> Path:
    return home / "silver" / "yellow" / f"month={month}" / "trips.parquet"


def clean_month(
    cfg: Settings, month: str, source: Path | None = None, *, force: bool = False
) -> dict[str, Any]:
    started = time.perf_counter()
    source = source or resolve(cfg.home, trip_source(month))
    signature = checksum(source)
    target = silver_path(cfg.home, month)
    rejected = cfg.home / "quarantine" / "yellow" / f"month={month}" / "rejected.parquet"
    report = target.with_suffix(".json")
    if report.exists() and target.exists() and rejected.exists() and not force:
        previous = read_json(report)
        if (
            previous["input"] == signature
            and previous["version"] == VERSION
            and previous["sha256"] == checksum(target)
            and previous["quarantine_sha256"] == checksum(rejected)
        ):
            return previous
    total = inspect_trips(source)["rows"]
    start, end = month_bounds(month)
    slots = bins(start, end + timedelta(days=2))
    hours = slots[slots.unambiguous & (slots.wall.dt.minute == 0)][["ts", "wall"]]
    with database(cfg) as con:
        con.register("calendar_hours", hours)
        con.execute(f"""
          CREATE TEMP TABLE audit AS
          WITH source AS (
            SELECT file_row_number AS row_id, tpep_pickup_datetime AS pu, tpep_dropoff_datetime AS dr,
                   PULocationID AS origin, DOLocationID AS dest, trip_distance AS miles, fare_amount AS fare
            FROM read_parquet({sql_path(source)}, file_row_number=true)
          )
          SELECT row_id, pu, dr, origin, dest, miles, fare,
                 ph.ts + (pu-ph.wall) AS pickup_utc,
                 dh.ts + (dr-dh.wall) AS dropoff_utc,
                 CASE WHEN pu IS NULL THEN 'missing_pickup'
                      WHEN pu < DATE '{start}' OR pu >= DATE '{end}' THEN 'outside_partition'
                      WHEN ph.ts IS NULL THEN 'unresolved_pickup_clock'
                      WHEN origin IS NULL OR origin NOT BETWEEN 1 AND 263 THEN 'unmapped_pickup'
                 END AS reason
          FROM source
          LEFT JOIN calendar_hours ph ON ph.wall=date_trunc('hour',pu)
          LEFT JOIN calendar_hours dh ON dh.wall=date_trunc('hour',dr)
        """)
        # Hash every native source field. Identical records can represent different trips.
        duplicates = con.execute(f"""
            SELECT coalesce(sum(n-1),0) FROM (
              SELECT hash(t) AS fingerprint,count(*) AS n
              FROM read_parquet({sql_path(source)}) t GROUP BY 1 HAVING count(*)>1
            )
        """).fetchall()[0][0]
        reasons = dict(
            con.execute(
                "SELECT reason,count(*) FROM audit WHERE reason IS NOT NULL GROUP BY 1"
            ).fetchall()
        )
        publish(
            con,
            "SELECT row_id,pu,dr,origin,dest,miles,fare,reason FROM audit WHERE reason IS NOT NULL",
            rejected,
        )
        con.execute("""
            CREATE VIEW accepted AS SELECT row_id, pickup_utc,
                CASE WHEN dropoff_utc>pickup_utc AND dropoff_utc<=pickup_utc+INTERVAL '24 hours'
                     THEN dropoff_utc END AS dropoff_utc,
                origin::SMALLINT AS origin,
                CASE WHEN dest BETWEEN 1 AND 263 THEN dest::SMALLINT END AS destination,
                CASE WHEN isfinite(miles) AND miles BETWEEN 0 AND 150 THEN (1.609344*miles)::FLOAT END AS distance_km,
                CASE WHEN isfinite(fare) THEN fare::FLOAT END AS fare_usd
            FROM audit WHERE reason IS NULL
        """)
        accepted, bad_end, bad_dest, bad_dist, negative = con.execute("""
            SELECT count(*),count(*)-count(dropoff_utc),count(*)-count(destination),
                   count(*)-count(distance_km),count(*) FILTER(WHERE fare_usd<0) FROM accepted
        """).fetchall()[0]
        if not accepted or accepted + sum(reasons.values()) != total:
            raise ValueError(f"Empty or unreconciled {month} partition")
        publish(con, "SELECT * FROM accepted", target)
    info = {
        "version": VERSION,
        "month": month,
        "input": signature,
        "sha256": checksum(target),
        "quarantine_sha256": checksum(rejected),
        "raw": total,
        "accepted": accepted,
        "rejected": reasons,
        "possible_duplicate_excess": int(duplicates),
        "unusable_end": bad_end,
        "unmapped_destination": bad_dest,
        "invalid_distance": bad_dist,
        "negative_fare": negative,
        "seconds": round(time.perf_counter() - started, 3),
    }
    write_json(report, info)
    return info
