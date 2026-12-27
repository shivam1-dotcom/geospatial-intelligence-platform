"""Read-only release audit for PostGIS, using the committed parent-table contracts."""

from __future__ import annotations

from collections.abc import Iterable
from importlib.metadata import version
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql as pg

from geomind.io import checksum, read_json
from geomind.lake.warehouse import MIGRATIONS, connect

CATALOG = MIGRATIONS.parent / "catalog.json"
TYPES: dict[str, Any] = {
    "bigint": sa.BigInteger,
    "boolean": sa.Boolean,
    "date": sa.Date,
    "double precision": pg.DOUBLE_PRECISION,
    "integer": sa.Integer,
    "jsonb": pg.JSONB,
    "numeric": sa.Numeric,
    "real": sa.REAL,
    "smallint": sa.SmallInteger,
    "text": sa.Text,
    "time without time zone": sa.Time,
    "timestamp with time zone": pg.TIMESTAMP(timezone=True),
    "uuid": pg.UUID,
}


def model(doc: dict) -> sa.MetaData:
    """Build expected parent relations, preserving primary and foreign key order."""
    metadata = sa.MetaData(schema="geo")
    for name, spec in doc["relations"].items():
        if spec["kind"] not in {"partitioned table", "table"}:
            continue
        columns = []
        for col in spec["columns"]:
            dtype = col["type"]
            typ = TYPES.get(dtype)
            if dtype.startswith("geometry(") and dtype.endswith(")"):
                shape, srid = dtype[9:-1].split(",")
                typ = Geometry(shape.upper(), srid=int(srid), spatial_index=False)
            if typ is None:
                raise ValueError("Unsupported physical type in schema catalog")
            columns.append(sa.Column(col["name"], typ, nullable=not col["required"]))
        links = [
            sa.ForeignKeyConstraint(
                k["fields"], ["geo." + k["parent"] + "." + x for x in k["targets"]]
            )
            for k in spec["fk"]
        ]
        sa.Table(name, metadata, *columns, sa.PrimaryKeyConstraint(*spec["pk"]), *links)
    return metadata


def compare(db: sa.Connection, metadata: sa.MetaData) -> None:
    inherited = {
        tuple(row)
        for row in db.execute(
            sa.text("""
        SELECT c.relname,k.conname FROM pg_constraint k
        JOIN pg_class c ON c.oid=k.conrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='geo' AND k.contype='f' AND k.conparentid<>0
    """)
        )
    }

    def include(obj: Any, name: str | None, kind: str, reflected: bool, other: Any) -> bool:
        if kind in {"index", "unique_constraint"}:
            return False
        # A reference to a partitioned table creates a separate internal FK
        # per partition. Only PostgreSQL's catalog may identify these as copies.
        if reflected and kind == "foreign_key_constraint":
            return (obj.table.name, name) not in inherited
        return True

    def selected(name: str | None, kind: str, parents: dict) -> bool:
        if kind == "schema":
            return name == "geo"
        if kind == "table":
            return "geo." + str(name) in metadata.tables
        return True

    # The numbered migrations own DDL and indexes. Check table columns and keys only.
    context = MigrationContext.configure(
        db,
        opts={
            "include_schemas": True,
            "include_name": selected,
            "include_object": include,
            "compare_type": True,
            "compare_server_default": False,
        },
    )
    changes = compare_metadata(context, metadata)
    if changes:
        raise ValueError(f"Alembic found {len(changes)} differences in parent relations")
    inspector = sa.inspect(db)
    for table in metadata.tables.values():
        if (
            list(table.primary_key.columns.keys())
            != inspector.get_pk_constraint(table.name, schema="geo")["constrained_columns"]
        ):
            raise ValueError(f"Primary key differs on {table.name}")


# Tuples are ordered for a streaming equality comparison, with NULL distinct from zero.
Days = list[tuple[Any, ...]]


def compact(bundle: Path) -> tuple[str, Days]:
    from backend.snapshot import Snapshot
    from geomind.copilot.database import aggregate_days

    source = Snapshot(bundle)
    table = aggregate_days(source).sort_by([("local_day", "ascending"), ("zone_id", "ascending")])
    return source.meta["dataset"], list(
        zip(*(table.column(c).to_pylist() for c in table.column_names[1:]), strict=True)
    )


def panel(gold: Path) -> tuple[str, Days]:
    import duckdb

    manifest = read_json(gold / "manifest.json")
    path = gold / "panel.parquet"
    if checksum(path) != manifest["files"]["panel.parquet"]:
        raise ValueError("Panel does not match the gold manifest")
    with duckdb.connect(config={"threads": 2, "memory_limit": "256MB"}) as local:
        rows = local.execute(
            """
            SELECT zone_id,wall::DATE,isodow(wall)>5,sum(pickups),count(pickups),count(*)
            FROM read_parquet(?) GROUP BY 1,2,3 ORDER BY 2,1
        """,
            [str(path)],
        ).fetchall()
    return manifest["dataset"], rows


def reconcile(key: str, expected: Days, actual: Iterable[Iterable[Any]]) -> dict[str, Any]:
    if not expected:
        raise ValueError("No expected daily records")
    pickups = missing = 0
    days, zones = set(), set()
    for source, observed in zip(expected, actual, strict=True):
        if tuple(observed) != source:
            raise ValueError(f"Daily mismatch on {source[1]} in zone {source[0]}")
        zone, day, _, count, covered, bins = source
        zones.add(zone)
        days.add(day)
        pickups += count or 0
        missing += bins - covered
    return {
        "dataset": key,
        "days": len(days),
        "zones": len(zones),
        "zone_days": len(expected),
        "pickups": pickups,
        "missing_bins": missing,
    }


def check_days(db: sa.Connection, key: str, rows: Days) -> dict:
    result = db.execution_options(stream_results=True).execute(
        sa.text("""
        SELECT zone_id,local_day,is_weekend,recorded,covered_bins,expected_bins
        FROM geo.analytics_days WHERE dataset_id=:key ORDER BY local_day,zone_id
    """),
        {"key": key},
    )
    try:
        return reconcile(key, rows, result)
    finally:
        result.close()
        db.execution_options(stream_results=False)


def zones(db: sa.Connection, meta: sa.MetaData) -> dict:
    obj = meta.tables["geo.dim_zone"]
    shape, anchor = obj.c.shape, obj.c.anchor
    valid = sa.and_(
        sa.func.ST_SRID(shape) == 4326,
        sa.func.ST_SRID(anchor) == 4326,
        sa.func.ST_IsValid(shape),
        sa.func.ST_Covers(shape, anchor),
        sa.func.abs(sa.func.ST_Area(sa.func.ST_Transform(shape, 32618)) / 1e6 - obj.c.area_km2)
        < 1e-5,
    )
    total, good = db.execute(
        sa.select(sa.func.count(), sa.func.count().filter(valid)).select_from(obj)
    ).one()
    if not total or good != total:
        raise ValueError(f"Only {good} of {total} zones passed geometry and metric area checks")
    return {
        "rows": total,
        "valid_shape_anchor_area": good,
        "metric_epsg": 32618,
        "tolerance_m2": 10,
    }


def reader(db: sa.Connection) -> list[str]:
    if db.scalar(sa.text("SELECT to_regrole('geomind_reader') IS NOT NULL")) is not True:
        raise ValueError("Install the analytics reader first")
    if db.scalar(sa.text("SELECT has_schema_privilege('geomind_reader','geo','CREATE')")):
        raise ValueError("Analytics reader can create objects in geo")
    rights = db.execute(
        sa.text("""
    SELECT c.relname,has_table_privilege('geomind_reader',c.oid,'SELECT'),
        has_any_column_privilege('geomind_reader',c.oid,'SELECT'),
        has_table_privilege('geomind_reader',c.oid,'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
        OR has_any_column_privilege('geomind_reader',c.oid,'INSERT,UPDATE,REFERENCES')
    FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
    WHERE n.nspname='geo' AND c.relkind IN ('r','v','m','p','f')
    """)
    )
    approved = {"analytics_days", "analytics_zones"}
    readable: set[str] = set()
    for name, can_read, partial, write in rights:
        if write or (partial and name not in approved):
            raise ValueError("Analytics reader has excessive geo relation privileges")
        if can_read:
            readable.add(str(name))
    if readable != approved:
        raise ValueError("Analytics reader must see exactly the two aggregate views")
    return sorted(readable)


def audit(bundle: Path, gold: Path | None = None, *, check_reader: bool = False) -> dict:
    doc = read_json(CATALOG)
    migrations = {path.name: checksum(path) for path in MIGRATIONS.glob("*.sql")}
    if doc["migrations"] != migrations:
        raise ValueError("Schema catalog must be refreshed")
    metadata = model(doc)
    expected = {"bundle": compact(bundle)}
    if gold is not None:
        expected["gold"] = panel(gold)
    engine = sa.create_engine(
        "postgresql+psycopg://", creator=connect, poolclass=sa.pool.NullPool, hide_parameters=True
    )
    with engine.connect() as db:
        db.execute(sa.text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        db.execute(sa.text("SET LOCAL statement_timeout='60s'"))
        db.execute(sa.text("SET LOCAL lock_timeout='3s'"))
        ledger = {
            str(name): str(digest)
            for name, digest in db.execute(
                sa.text("SELECT version,digest FROM public.geomind_migrations")
            )
        }
        if ledger != migrations:
            raise ValueError("Applied migrations differ from the release")
        compare(db, metadata)
        spatial = zones(db, metadata)
        views = reader(db) if check_reader else None
        comparisons = {
            label: check_days(db, key, items) for label, (key, items) in expected.items()
        }
        return {
            "mode": "read-only",
            "catalog_sha256": checksum(CATALOG),
            "migrations": migrations,
            "tables": len(metadata.tables),
            "columns": sum(len(t.columns) for t in metadata.tables.values()),
            "foreign_keys": sum(len(t.foreign_key_constraints) for t in metadata.tables.values()),
            "geometry": spatial,
            "reader_views": views,
            "comparisons": comparisons,
            "versions": {
                "PostgreSQL": db.scalar(sa.text("SHOW server_version")),
                "PostGIS": db.scalar(sa.text("SELECT postgis_lib_version()")),
                **{k: version(k) for k in ("alembic", "sqlalchemy", "geoalchemy2", "psycopg")},
            },
        }
