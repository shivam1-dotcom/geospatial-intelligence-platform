"""Execute a closed query vocabulary on a local daily mart or restricted PostGIS views."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from threading import Timer
from typing import TYPE_CHECKING, Protocol

import duckdb
import numpy as np
import pyarrow as pa
from pydantic import SecretStr
from pyproj import Geod
from shapely.geometry import Point

from geomind.config import NY
from geomind.copilot.queries import (
    TIMEOUT_MS,
    Dialect,
    Question,
    Statement,
    compile_query,
    validate,
)

if TYPE_CHECKING:
    import psycopg


class History(Protocol):
    meta: dict
    first: datetime
    ids: list[int]
    zones: list[dict]
    geometries: np.ndarray
    anchors: np.ndarray
    precise: bool
    pickups: np.ndarray


@dataclass(frozen=True)
class Answer:
    rows: list[dict]
    statement: Statement

    def evidence(self) -> dict:
        return {**self.statement.describe(), "rows": len(self.rows)}


class Unavailable(RuntimeError):
    """Safe to present without exposing a connection string or database error."""


def aggregate_days(source: History) -> pa.Table:
    """Roll up on local midnights, preserving 92/100-quarter days and unknown coverage."""
    period = source.meta["period"]
    first = date.fromisoformat(period["start"])
    last = date.fromisoformat(period["end"])
    days = [first + timedelta(days=i) for i in range((last - first).days)]
    moments = [datetime.combine(d, datetime.min.time(), NY) for d in (*days, last)]
    edge = np.array([int((dt.timestamp() - source.first.timestamp()) / 900) for dt in moments])
    lengths = np.diff(edge)
    if (
        edge[0] != 0
        or edge[-1] != len(source.pickups)
        or not np.isin(lengths, (92, 96, 100)).all()
        or source.pickups.shape[1] != len(source.ids)
    ):
        raise ValueError("Pickup support does not match local calendar")
    n = len(source.ids)
    mask = np.isfinite(source.pickups)
    observed = np.add.reduceat(mask, edge[:-1], axis=0, dtype=np.int64)
    recorded = np.add.reduceat(
        np.where(mask, source.pickups, 0), edge[:-1], axis=0, dtype=np.float64
    )
    if np.any(recorded < 0) or np.any(recorded != np.floor(recorded)):
        raise ValueError("Nonnegative whole pickup counts required")
    return pa.table(
        {
            "dataset_id": pa.array([source.meta["dataset"]] * (len(days) * n)),
            "zone_id": np.tile(np.asarray(source.ids, dtype="int16"), len(days)),
            "local_day": pa.array(np.repeat(np.asarray(days, dtype=object), n), type=pa.date32()),
            "is_weekend": np.repeat([d.weekday() >= 5 for d in days], n),
            "recorded": pa.array(recorded.astype("int64").ravel(), mask=observed.ravel() == 0),
            "covered_bins": observed.ravel(),
            "expected_bins": np.repeat(lengths, n),
        }
    )


def zone_table(source: History) -> pa.Table:
    if [r["zone_id"] for r in source.zones] != source.ids:
        raise ValueError("Incorrect taxi zone order")
    return pa.table({key: [r[key] for r in source.zones] for key in ("zone_id", "name", "borough")})


def locate(source: History, point: tuple[float, float], containment: bool) -> pa.Table:
    n = len(source.ids)
    x, y = np.full(n, point[0]), np.full(n, point[1])
    lon, lat = source.anchors.T
    distances = Geod(ellps="WGS84").inv(lon, lat, x, y)[-1]
    p = Point(point)
    return pa.table(
        {
            "zone_id": source.ids,
            "lon": x,
            "lat": y,
            "distance_m": distances,
            "covered": [containment and z.covers(p) for z in source.geometries],
        }
    )


def collect(cursor, limit: int) -> list[dict]:
    keys = [d[0] for d in cursor.description]
    items = cursor.fetchmany(limit + 1)
    if len(items) > limit or len(keys) != len(set(keys)):
        raise ValueError("Invalid query result shape")
    return [
        {k: v.isoformat() if isinstance(v, date) else v for k, v in zip(keys, r, strict=True)}
        for r in items
    ]


def local(q: Question, proposed: Statement, tables: dict[str, pa.Table]) -> list[dict]:
    query = validate(q, "duckdb", proposed)
    config: dict[str, str | bool | int | float | list[str]] = {
        "threads": "1",
        "memory_limit": "96MB",
        "max_temp_directory_size": "0B",
        "enable_external_access": "false",
        "autoload_known_extensions": "false",
        "autoinstall_known_extensions": "false",
    }
    try:
        with duckdb.connect(config=config) as db:
            db.execute("SET enable_progress_bar=false")
            db.execute("CREATE SCHEMA geo")
            for key in ("analytics_days", "analytics_zones", "point_matches"):
                if key in tables:
                    db.register("input_" + key, tables[key])
                    db.execute(f"CREATE VIEW geo.{key} AS SELECT * FROM input_{key}")
            db.execute("BEGIN TRANSACTION READ ONLY")
            timer = Timer(TIMEOUT_MS / 1000, db.interrupt)
            timer.daemon = True
            timer.start()
            try:
                return collect(db.execute(query.text, query.bindings()), q.limit)
            finally:
                timer.cancel()
                timer.join()
                db.rollback()
    except duckdb.Error:
        raise Unavailable("The local analytical query could not finish.") from None


def verify_reader(db: "psycopg.Connection") -> None:
    row = db.execute("""
        SELECT current_user='geomind_reader' AND session_user=current_user
        AND NOT (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls)
        AND current_setting('transaction_read_only')='on'
        AND NOT has_schema_privilege(current_user,'geo','CREATE')
        AND NOT has_schema_privilege(current_user,'public','CREATE')
        AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_auth_members WHERE member=r.oid)
        AND NOT EXISTS (
          SELECT 1 FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON c.relnamespace=n.oid
          WHERE n.nspname='geo' AND c.relkind IN ('r','v','m','p','f') AND
           (has_table_privilege(current_user,c.oid,'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES')
            OR (c.relname NOT IN ('analytics_days','analytics_zones') AND
                has_table_privilege(current_user,c.oid,'SELECT')))
        ) AS permitted
        FROM pg_catalog.pg_roles AS r WHERE r.rolname=current_user
    """).fetchone()
    if not row or row[0] is not True:
        raise Unavailable("The analytics login does not meet the read-only policy.")


def postgres(q: Question, proposed: Statement, dsn: SecretStr) -> list[dict]:
    query = validate(q, "postgis", proposed)
    try:
        import psycopg
        from psycopg.conninfo import conninfo_to_dict
    except ImportError:
        raise Unavailable("The warehouse driver is not installed.") from None
    try:
        config = dsn.get_secret_value()
        if conninfo_to_dict(config).get("user") != "geomind_reader":
            raise Unavailable("A dedicated analytics login is required.")
        with psycopg.connect(config, connect_timeout=4, application_name="geomind_analytics") as db:
            db.read_only = True
            db.execute("SET LOCAL search_path = pg_catalog,pg_temp")
            db.execute(f"SET LOCAL statement_timeout = '{TIMEOUT_MS}ms'")
            db.execute("SET LOCAL lock_timeout = '500ms'")
            verify_reader(db)
            return collect(db.execute(query.text, query.bindings()), q.limit)
    except (psycopg.Error, ValueError, UnicodeError):
        raise Unavailable(
            "The restricted PostGIS query could not finish. Check the analytics deployment."
        ) from None


class Catalog:
    """A request cannot select the driver, connection string, schemas or timeout."""

    def __init__(self, source: History, dsn: SecretStr | None = None):
        self.source = source
        self._dsn = dsn
        self.engine: Dialect = "postgis" if dsn is not None else "duckdb"
        self._daily = lru_cache(maxsize=1)(lambda: aggregate_days(source))
        self._zones = lru_cache(maxsize=1)(lambda: zone_table(source))

    def run(self, q: Question) -> Answer:
        if q.dataset != self.source.meta["dataset"] or not set(q.zones) <= set(self.source.ids):
            raise ValueError("Study or location is unavailable")
        period = self.source.meta["period"]
        if (q.start and q.start.isoformat() < period["start"]) or (
            q.stop and q.stop.isoformat() > period["end"]
        ):
            raise ValueError("Dates exceed the pickup study")
        stmt = compile_query(q, self.engine)
        if self._dsn is None:
            tables = {"analytics_zones": self._zones()}
            if q.point is not None:
                tables["point_matches"] = locate(self.source, q.point, q.group == "contains")
            else:
                tables["analytics_days"] = self._daily()
            rows = local(q, stmt, tables)
        else:
            rows = postgres(q, stmt, self._dsn)
        if q.point is None and (
            not rows or any(not r["days"] or r["expected"] is None for r in rows)
        ):
            raise Unavailable("The requested study has no matching analytical data.")
        return Answer(rows, stmt)
