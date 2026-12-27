"""Load a verified release as a compact SQL mart. Never create imitation trip facts."""

import hashlib
import json
from pathlib import Path

import numpy as np
import psycopg
import shapely
from pyproj import Transformer

from backend.snapshot import Snapshot
from geomind.copilot.database import aggregate_days
from geomind.geospatial.zones import NY_METRIC
from geomind.lake.warehouse import connect


def _zones(db: psycopg.Connection, s: Snapshot) -> None:
    project = Transformer.from_crs(4326, NY_METRIC, always_xy=True)
    areas = (
        shapely.area(shapely.transform(s.geometries, project.transform, interleaved=False)) / 1e6
    )
    db.execute("""CREATE TEMP TABLE release_zones ON COMMIT DROP AS
        SELECT * FROM geo.dim_zone WITH NO DATA""")
    with db.cursor() as cur:
        cur.executemany(
            """INSERT INTO release_zones VALUES (%s,'nyc',%s,%s,%s,
            ST_Multi(ST_GeomFromWKB(%s,4326)),ST_SetSRID(ST_Point(%s,%s),4326))""",
            [
                (r["zone_id"], r["borough"], r["name"], float(area), geom.wkb, float(x), float(y))
                for r, area, geom, (x, y) in zip(
                    s.zones, areas, s.geometries, s.anchors, strict=True
                )
            ],
        )
    db.execute("INSERT INTO geo.dim_zone SELECT * FROM release_zones ON CONFLICT DO NOTHING")
    if (
        db.execute("""SELECT 1 FROM release_zones r JOIN geo.dim_zone z USING(zone_id)
        WHERE (r.name,r.borough,r.city_id) IS DISTINCT FROM (z.name,z.borough,z.city_id)
        OR NOT ST_Equals(z.anchor,r.anchor) OR NOT ST_Equals(z.shape,r.shape) LIMIT 1""").fetchone()
    ):
        raise ValueError("Zone vintage conflict. Use an isolated database.")


def seed(path: Path) -> dict:
    s = Snapshot(path)
    if not s.precise:
        raise ValueError("The SQL mart needs the analytical geometry")
    key = s.meta["dataset"]
    digest = hashlib.sha256(
        json.dumps([s.meta["files"], s.meta["period"], s.ids], sort_keys=True).encode()
    ).hexdigest()
    table = aggregate_days(s)
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(723006)")
        existing = db.execute(
            "SELECT digest FROM geo.snapshot WHERE dataset_id=%s", (key,)
        ).fetchone()
        if existing and existing != (digest,):
            raise ValueError("Existing snapshot version has different content")
        _zones(db, s)
        db.execute("""CREATE TEMP TABLE release_days ON COMMIT DROP AS
            SELECT * FROM geo.analytics_days WITH NO DATA""")
        with db.cursor() as cur, cur.copy("COPY release_days FROM STDIN") as stream:
            for batch in table.to_batches(max_chunksize=1024):
                for row in batch.to_pylist():
                    stream.write_row(tuple(row[name] for name in batch.schema.names))
        if not existing:
            db.execute("INSERT INTO geo.snapshot(dataset_id,digest) VALUES (%s,%s)", (key, digest))
            db.execute("""INSERT INTO geo.dim_date(day,iso_day,is_weekend)
                SELECT DISTINCT local_day,extract(isodow from local_day),is_weekend FROM release_days
                ON CONFLICT DO NOTHING""")
            db.execute("""INSERT INTO geo.snapshot_days
                SELECT dataset_id,zone_id,local_day,recorded,covered_bins,expected_bins FROM release_days""")
        # Include every date and missing cell. Compare the public view, including
        # the full warehouse if a quarter-level load already supersedes this mart.
        mismatch = db.execute(
            """WITH exposed AS (
            SELECT * FROM geo.analytics_days WHERE dataset_id=%s
            )
            (TABLE exposed EXCEPT ALL TABLE release_days)
            UNION ALL (TABLE release_days EXCEPT ALL TABLE exposed) LIMIT 1""",
            (key,),
        ).fetchone()
        if mismatch:
            raise ValueError("Published zone-days do not match the snapshot")
        return dict(
            dataset=key,
            digest=digest,
            loaded=existing is None,
            zones=len(s.ids),
            zone_days=len(table),
            pickups=int(np.nansum(s.pickups, dtype=np.float64)),
        )
