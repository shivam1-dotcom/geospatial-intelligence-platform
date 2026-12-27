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
