from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb

from geomind.config import Settings
from geomind.io import staged


@contextmanager
def database(cfg: Settings, *, spatial: bool = False) -> Iterator[duckdb.DuckDBPyConnection]:
    cfg.init()
    with duckdb.connect(
        config={
            "memory_limit": f"{cfg.memory_mb}MB",
            "threads": str(cfg.threads),
            "temp_directory": str((cfg.home / "tmp" / "duckdb").resolve()),
            "preserve_insertion_order": "false",
            "TimeZone": "UTC",
            "extension_directory": str((cfg.home / "tmp" / "extensions").resolve()),
        }
    ) as con:
        con.execute("SET enable_progress_bar=false")
        if spatial:
            con.execute("LOAD spatial")
        yield con


def sql_path(path: Path) -> str:
    return "'" + path.resolve().as_posix().replace("'", "''") + "'"


def publish(con: duckdb.DuckDBPyConnection, query: str, target: Path) -> None:
    with staged(target) as tmp:
        con.execute(
            f"COPY ({query}) TO {sql_path(tmp)} (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 65536)"
        )


def spatial_check(cfg: Settings, install: bool = False) -> dict:
    """Verify the signed extension and compare independent spatial and panel totals."""
    from geomind.geospatial.zones import zone_path
    from geomind.io import read_json

    with database(cfg) as con:
        if install:
            con.execute("INSTALL spatial FROM 'https://extensions.duckdb.org'")
        con.execute("LOAD spatial")
        counts = con.execute(f"""
           WITH z AS (SELECT zone_id, geometry FROM read_parquet({sql_path(zone_path(cfg.home))})),
           p AS (SELECT zone_id,sum(pickups) n FROM read_parquet({sql_path(cfg.gold / "panel.parquet")}) GROUP BY 1)
           SELECT count(*),sum(n),min(ST_Area(geometry))/1e6 FROM z JOIN p USING(zone_id) WHERE ST_IsValid(geometry)
        """).fetchall()[0]
        meta = read_json(cfg.gold / "manifest.json")
        if counts[:2] != (len(meta["zone_ids"]), meta["pickups"]) or counts[2] <= 0:
            raise ValueError("Invalid spatial dimension or inconsistent aggregation")
        return {"zones": counts[0], "pickups": counts[1], "smallest_area_km2": counts[2]}
