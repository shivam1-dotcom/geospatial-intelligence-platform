"""Transactional PostGIS migrations and repeatable bulk loads.

Set GEOMIND_DSN or the libpq environment. No database URL is logged.
"""

import os
import tempfile
from pathlib import Path
from typing import Any

import duckdb
import holidays
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from geomind.config import Settings
from geomind.geospatial.zones import zone_path
from geomind.io import checksum, read_json
from geomind.lake.session import database, sql_path
from geomind.lake.silver import silver_path

MIGRATIONS = Path(__file__).resolve().parents[2] / "database" / "migrations"


def connect() -> psycopg.Connection:
    return psycopg.connect(os.environ.get("GEOMIND_DSN", ""), connect_timeout=10)


def migrate() -> list[str]:
    if not MIGRATIONS.is_dir():
        raise FileNotFoundError("Run migrations from an editable repository checkout")
    applied = []
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(723005)")
        db.execute(
            "CREATE TABLE IF NOT EXISTS public.geomind_migrations(version text PRIMARY KEY,digest text NOT NULL,applied_at timestamptz DEFAULT now())"
        )
        for path in sorted(MIGRATIONS.glob("*.sql")):
            digest = checksum(path)
            found = db.execute(
                "SELECT digest FROM public.geomind_migrations WHERE version=%s", (path.name,)
            ).fetchone()
            if found:
                if found[0] != digest:
                    raise ValueError(
                        f"Applied migration changed. Create a new file after {path.name}."
                    )
                continue
            db.execute(path.read_text(encoding="utf-8"))
            db.execute(
                "INSERT INTO public.geomind_migrations(version,digest) VALUES(%s,%s)",
                (path.name, digest),
            )
            applied.append(path.name)
    return applied


def copy_query(
    con: duckdb.DuckDBPyConnection, db: psycopg.Connection, table: str, query: str, scratch: Path
) -> None:
    path = scratch / "transfer.csv"
    con.execute(f"COPY ({query}) TO {sql_path(path)} (FORMAT CSV, HEADER FALSE)")
    with (
        db.cursor() as cur,
        cur.copy(
            sql.SQL("COPY {} FROM STDIN WITH (FORMAT csv)").format(sql.Identifier(table))
        ) as stream,
        path.open("rb") as handle,
    ):
        while chunk := handle.read(1024 * 1024):
            stream.write(chunk)
    path.unlink()


def load(cfg: Settings, *, include_trips: bool = False) -> dict[str, Any]:
    """Load the panel and flows atomically. Raw-level silver transfer is opt-in."""
    import geopandas as gpd

    manifest = read_json(cfg.gold / "manifest.json")
    key = manifest["dataset"]
    if not key.isalnum() or checksum(zone_path(cfg.home)) != manifest["zone_file"]:
        raise ValueError("Invalid version or modified geography")
    for asset in ("panel.parquet", "flows.parquet"):
        if checksum(cfg.gold / asset) != manifest["files"][asset]:
            raise ValueError(f"Modified {asset}, rebuild the panel")
    zones = gpd.read_parquet(zone_path(cfg.home)).to_crs(4326)
    with (
        connect() as db,
        database(cfg) as con,
        tempfile.TemporaryDirectory(dir=cfg.home / "tmp") as work,
    ):
        db.execute("SET LOCAL search_path=geo,public")
        db.execute("SET LOCAL TIME ZONE 'UTC'")
        db.execute("SELECT pg_advisory_xact_lock(723006)")
        if not db.execute("SELECT 1 FROM dataset WHERE dataset_id=%s", (key,)).fetchone():
            db.execute(
                "INSERT INTO dataset(dataset_id,source,manifest) VALUES (%s,'NYC TLC Yellow',%s)",
                (key, Jsonb(manifest)),
            )
            with db.cursor() as cur:
                cur.executemany(
                    """
                  INSERT INTO dim_zone VALUES(%s,'nyc',%s,%s,%s,ST_Multi(ST_GeomFromWKB(%s,4326)),
                                            ST_SetSRID(ST_Point(%s,%s),4326))
                  ON CONFLICT(zone_id) DO NOTHING
                """,
                    [
                        (r.zone_id, r.borough, r.name, r.area_km2, r.geometry.wkb, r.lon, r.lat)
                        for r in zones.itertuples()
                    ],
                )
                cur.execute(
                    """
                  INSERT INTO dim_date(day,iso_day,is_weekend)
                  SELECT d::date,extract(isodow from d),extract(isodow from d)>5
                  FROM generate_series(%s::timestamp,%s::timestamp-interval '1 day',interval '1 day') d ON CONFLICT DO NOTHING
                """,
                    (cfg.study.start, cfg.study.end),
                )
                cur.executemany(
                    "UPDATE dim_date SET holiday=%s WHERE day=%s",
                    [
                        (name, day)
                        for day, name in holidays.US(years=[cfg.study.start.year]).items()
                    ],
                )
            db.execute(
                "CREATE TEMP TABLE transfer(zone_id smallint,ts timestamp,local_day date,quarter smallint,pickups int,observed boolean,arrivals int) ON COMMIT DROP"
            )
            copy_query(
                con,
                db,
                "transfer",
                f"""
                SELECT zone_id,ts,wall::DATE,hour(wall)*4+minute(wall)//15,pickups,observed,arrivals
                FROM read_parquet({sql_path(cfg.gold / "panel.parquet")})
            """,
                Path(work),
            )
            db.execute(
                "INSERT INTO fact_zone_demand SELECT %s,zone_id,ts,local_day,quarter,pickups,observed FROM transfer",
                (key,),
            )
            db.execute(
                "INSERT INTO fact_zone_arrivals SELECT %s,zone_id,ts,arrivals FROM transfer", (key,)
            )
            copy_query(
                con,
                db,
                "origin_destination_matrix",
                f"""
               SELECT '{key}',origin,destination,trips,mean_km,mean_minutes FROM read_parquet({sql_path(cfg.gold / "flows.parquet")})
            """,
                Path(work),
            )
            db.execute("REFRESH MATERIALIZED VIEW daily_zone")
        if (
            include_trips
            and not db.execute(
                "SELECT 1 FROM fact_trips WHERE dataset_id=%s LIMIT 1", (key,)
            ).fetchone()
        ):
            for meta in manifest["partitions"]:
                month = meta["month"]
                part = silver_path(cfg.home, month)
                if checksum(part) != meta["sha256"]:
                    raise ValueError("Silver checksum mismatch")
                # Profile restricts pickup origins. Keep valid destinations citywide.
                selected = ",".join(str(int(i)) for i in manifest["zone_ids"])
                copy_query(
                    con,
                    db,
                    "fact_trips",
                    f"""
                   SELECT '{key}',DATE '{month}-01',row_id,pickup_utc,dropoff_utc,origin,destination,distance_km,fare_usd,1
                   FROM read_parquet({sql_path(part)}) WHERE origin IN ({selected})
                """,
                    Path(work),
                )
        count = db.execute(
            "SELECT count(*),sum(pickups) FROM fact_zone_demand WHERE dataset_id=%s", (key,)
        ).fetchone()
        if count != (manifest["cells"], manifest["pickups"]):
            raise ValueError("Warehouse reconciliation failed")
        n = db.execute("SELECT count(*) FROM fact_trips WHERE dataset_id=%s", (key,)).fetchone()
        if include_trips and n != (manifest["pickups"],):
            raise ValueError("Trip reconciliation failed")
        return {
            "dataset": key,
            "cells": count[0],
            "pickups": count[1],
            "trip_rows": n[0] if n else None,
        }
