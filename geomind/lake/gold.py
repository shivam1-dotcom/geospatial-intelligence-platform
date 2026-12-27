"""Build a complete panel and descriptive tables from audited partitions."""

import time
from datetime import UTC, datetime
from typing import Any

import duckdb
import pandas as pd

from geomind.config import NY, Settings
from geomind.geospatial.zones import build_zones, zone_path
from geomind.io import checksum, fingerprint, read_json, write_json
from geomind.lake.clock import bins
from geomind.lake.session import database, publish, sql_path
from geomind.lake.silver import clean_month, silver_path

VERSION = "gold-1"


def setup_views(con: duckdb.DuckDBPyConnection, cfg: Settings) -> None:
    files = ",".join(sql_path(silver_path(cfg.home, m)) for m in cfg.study.months)
    selected = (
        "TRUE"
        if not cfg.study.zone_ids
        else "zone_id IN (" + ",".join(map(str, cfg.study.zone_ids)) + ")"
    )
    con.execute(
        f"CREATE VIEW trips AS SELECT * FROM read_parquet([{files}],hive_partitioning=false)"
    )
    con.execute(
        f"CREATE VIEW zones AS SELECT * EXCLUDE (geometry) FROM read_parquet({sql_path(zone_path(cfg.home))}) WHERE {selected}"
    )


def aggregate(con: duckdb.DuckDBPyConnection, cfg: Settings) -> dict[str, Any]:
    grid = bins(cfg.study.start, cfg.study.end)
    con.register("time_grid", grid)
    setup_views(con, cfg)
    ids = [int(r[0]) for r in con.execute("SELECT zone_id FROM zones ORDER BY 1").fetchall()]
    if not ids or (cfg.study.zone_ids and len(ids) != len(cfg.study.zone_ids)):
        raise ValueError("Zone selection failed")
    path = cfg.gold / "panel.parquet"
    con.execute("""
       CREATE TEMP TABLE picked AS
       SELECT time_bucket(INTERVAL '15 minutes', pickup_utc) AS ts,origin AS zone_id,count(*)::INTEGER AS n
       FROM trips GROUP BY 1,2
    """)
    con.execute("""
       CREATE TEMP TABLE dropped AS
       SELECT time_bucket(INTERVAL '15 minutes',dropoff_utc) AS ts,destination AS zone_id,count(*)::INTEGER AS n
       FROM trips WHERE dropoff_utc IS NOT NULL AND destination IS NOT NULL GROUP BY 1,2
    """)
    # A completely empty city interval is an unverified data gap, even for a small profile.
    publish(
        con,
        """
      WITH valid AS (SELECT DISTINCT ts FROM picked),
      panel AS (
        SELECT t.ts, t.wall, z.zone_id::SMALLINT AS zone_id,
               t.unambiguous AND v.ts IS NOT NULL AS observed
        FROM time_grid t LEFT JOIN valid v ON v.ts=t.ts CROSS JOIN zones z
      )
      SELECT p.ts,p.wall,p.zone_id,p.observed,
             CASE WHEN p.observed THEN coalesce(pk.n,0) END AS pickups,
             CASE WHEN p.observed THEN coalesce(d.n,0) END AS arrivals
      FROM panel p LEFT JOIN picked pk USING(ts,zone_id) LEFT JOIN dropped d USING(ts,zone_id)
      ORDER BY p.ts,p.zone_id
    """,
        path,
    )
    con.execute(f"CREATE VIEW panel AS SELECT * FROM read_parquet({sql_path(path)})")
    rows, missing, total, zeros = con.execute("""
      SELECT count(*),count(*) FILTER (WHERE NOT observed),sum(pickups),
             count(*) FILTER(WHERE pickups=0) FROM panel
    """).fetchall()[0]
    expected = (
        con.execute("SELECT sum(n) FROM picked SEMI JOIN zones USING(zone_id)").fetchall()[0][0]
        or 0
    )
    if rows != len(grid) * len(ids) or total != expected:
        raise ValueError(f"Panel failed reconciliation. {total} vs {expected}, {rows} cells")
    publish(
        con,
        """
      SELECT zone_id,date_trunc('hour',ts) AS hour_utc, min(wall) AS local_start,
             count(pickups) AS bins,CASE WHEN count(pickups)=4 THEN sum(pickups)::INTEGER END AS pickups,
             CASE WHEN count(arrivals)=4 THEN sum(arrivals)::INTEGER END AS arrivals
      FROM panel GROUP BY 1,2 ORDER BY 2,1
    """,
        cfg.gold / "hourly.parquet",
    )
    # Include both an archive flow table and a strictly training-only one.
    train_end = (
        datetime.combine(cfg.study.validation, datetime.min.time(), tzinfo=NY)
        .astimezone(UTC)
        .replace(tzinfo=None)
    )
    for name, condition in (
        ("flows", "TRUE"),
        ("train_flows", f"dropoff_utc<TIMESTAMP '{train_end}'"),
    ):
        publish(
            con,
            f"""
           SELECT origin,destination,count(*) AS trips,avg(distance_km) AS mean_km,
                  avg(epoch(dropoff_utc-pickup_utc)/60) AS mean_minutes,
                  avg(fare_usd) AS mean_fare_usd
           FROM trips SEMI JOIN zones zo ON zo.zone_id=origin SEMI JOIN zones zd ON zd.zone_id=destination
           WHERE dropoff_utc IS NOT NULL AND {condition}
           GROUP BY 1,2 ORDER BY 3 DESC,1,2
        """,
            cfg.gold / (name + ".parquet"),
        )
    publish(
        con,
        """
       SELECT origin AS zone_id,count(*) AS trips,avg(distance_km) AS mean_distance_km,
         approx_quantile(distance_km,[0.1,0.5,0.9]) AS distance_deciles,
         approx_quantile(fare_usd,[0.1,0.5,0.9]) AS fare_deciles,
         avg(epoch(dropoff_utc-pickup_utc)/60) AS mean_duration_min
       FROM trips SEMI JOIN zones z ON z.zone_id=origin GROUP BY 1 ORDER BY 1
    """,
        cfg.gold / "trip_stats.parquet",
    )
    return {
        "zone_ids": ids,
        "bins": len(grid),
        "cells": rows,
        "missing_cells": missing,
        "zero_cells": zeros,
        "pickups": int(total),
    }


def process(cfg: Settings, *, force: bool = False) -> dict[str, Any]:
    start = time.perf_counter()
    cfg.init()
    spatial = build_zones(cfg)
    partitions = [clean_month(cfg, m, force=force) for m in cfg.study.months]
    dataset = fingerprint(
        [
            VERSION,
            spatial["sha256"],
            cfg.study.model_dump(mode="json"),
            [(p["input"], p["version"], p["sha256"]) for p in partitions],
        ]
    )
    target = cfg.gold / "manifest.json"
    if target.exists() and not force:
        old = read_json(target)
        if old["dataset"] == dataset and all(
            (cfg.gold / file).exists() and checksum(cfg.gold / file) == sha
            for file, sha in old["files"].items()
        ):
            return old
    with database(cfg) as con:
        result = aggregate(con, cfg)
    result.update(
        {
            "dataset": dataset,
            "version": VERSION,
            "study": cfg.study.model_dump(mode="json"),
            "profile": cfg.profile,
            "zone_file": spatial["sha256"],
            "partitions": partitions,
            "seconds": round(time.perf_counter() - start, 3),
            "files": {p.name: checksum(p) for p in sorted(cfg.gold.glob("*.parquet"))},
        }
    )
    write_json(target, result)
    return result


def load_panel(cfg: Settings) -> pd.DataFrame:
    """Lightweight access for small analyses. Training uses compact dense arrays."""
    return pd.read_parquet(cfg.gold / "panel.parquet")
