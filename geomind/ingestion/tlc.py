"""TLC files. Meter timestamps have New York wall-clock semantics."""

import csv
import re
from functools import partial
from pathlib import Path
from typing import Any, Literal
from zipfile import ZipFile

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

from geomind.config import Settings
from geomind.ingestion.registry import Source, acquire, resolve

ROOT = "https://d37ci6vzurychx.cloudfront.net"
Kind = Literal["yellow", "green", "fhvhv"]


def asset(name: str, period: str = "Current published boundaries") -> Source:
    trip = name.endswith(".parquet")
    return Source(
        name,
        f"{ROOT}/{'trip-data' if trip else 'misc'}/{name}",
        "NYC TLC",
        "Unspecified · https://www.nyc.gov/main/terms-of-use",
        "NYC Taxi and Limousine Commission, Trip Record Data",
        period,
        "TLC taxi zone",
        "trip timestamps (local)" if trip else "static",
        "monthly" if trip else "on boundary revision",
        "tlc-2024-v1",
    )


LOOKUP = asset("taxi_zone_lookup.csv")
ZONES = asset("taxi_zones.zip")


def trip_source(month: str, kind: Kind = "yellow") -> Source:
    if kind not in ("yellow", "green", "fhvhv") or not re.fullmatch(
        r"20\d\d-(0[1-9]|1[0-2])", month
    ):
        raise ValueError("Unknown fleet or invalid YYYY-MM")
    return asset(f"{kind}_tripdata_{month}.parquet", month)


def columns(kind: Kind) -> dict[str, str]:
    prefix = {"yellow": "tpep_", "green": "lpep_", "fhvhv": ""}[kind]
    return {
        "pickup": prefix + "pickup_datetime",
        "dropoff": prefix + "dropoff_datetime",
        "origin": "PULocationID",
        "destination": "DOLocationID",
        "miles": "trip_miles" if kind == "fhvhv" else "trip_distance",
        "fare": "base_passenger_fare" if kind == "fhvhv" else "fare_amount",
    }


def inspect_trips(path: Path, kind: Kind = "yellow") -> dict[str, Any]:
    with pq.ParquetFile(path) as file:
        return inspect_metadata(file.metadata, kind)


def inspect_metadata(metadata: pq.FileMetaData, kind: Kind) -> dict[str, Any]:
    """Apply the same column contract to a registered file or a remote footer."""
    schema = metadata.schema.to_arrow_schema()
    if metadata.num_rows == 0:
        raise ValueError("No trip records")
    for key, name in columns(kind).items():
        if name not in schema.names:
            raise ValueError(f"Missing {name}")
        dtype = schema.field(name).type
        if key in ("pickup", "dropoff"):
            valid = pa.types.is_timestamp(dtype) and dtype.tz is None
        elif key in ("origin", "destination"):
            valid = pa.types.is_integer(dtype)
        else:
            valid = (
                pa.types.is_floating(dtype)
                or pa.types.is_integer(dtype)
                or pa.types.is_decimal(dtype)
            )
        if not valid:
            raise ValueError(f"Unexpected {name} type {dtype}")
    return {"rows": metadata.num_rows, "fields": {f.name: str(f.type) for f in schema}}


def inspect_lookup(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows or not {"LocationID", "Borough", "Zone", "service_zone"} <= set(rows[0]):
        raise ValueError("Unexpected lookup columns")
    ids = [int(row["LocationID"]) for row in rows]
    if set(ids) != set(range(1, 266)) or len(ids) != len(set(ids)):
        raise ValueError("Incomplete or duplicate TLC lookup IDs")
    return {"rows": len(rows), "fields": list(rows[0])}


def shape_member(path: Path) -> str:
    with ZipFile(path) as archive:
        members = archive.namelist()
        stems = [s[:-4] for s in members if s.endswith("taxi_zones.shp")]
        if len(stems) != 1 or any(seg in ("..", "") for seg in stems[0].split("/")):
            raise ValueError("Unexpected archive path")
        if sum(x.file_size for x in archive.infolist()) > 128 * 1024 * 1024:
            raise ValueError("Unexpectedly large zone archive")
        if (
            not all(stems[0] + ext in members for ext in (".dbf", ".shx", ".prj"))
            or archive.testzip()
        ):
            raise ValueError("Incomplete or damaged shapefile")
        return stems[0] + ".shp"


def inspect_shape(path: Path) -> dict[str, Any]:
    import pyogrio

    member = shape_member(path)
    info = pyogrio.read_info(f"/vsizip/{path.resolve().as_posix()}/{member}")
    if not info["crs"] or "LocationID" not in info["fields"] or info["features"] < 260:
        raise ValueError("Zone schema or CRS missing")
    return {"rows": info["features"], "crs": info["crs"], "fields": list(info["fields"])}


def download(
    cfg: Settings, kind: Kind = "yellow", refresh: bool = False, months: list[str] | None = None
) -> list[dict[str, Any]]:
    cfg.init()
    with httpx.Client(
        timeout=90, follow_redirects=True, headers={"User-Agent": "GeoMindAI/0.1 TLC-research"}
    ) as client:
        assets = [(LOOKUP, inspect_lookup), (ZONES, inspect_shape)]
        assets.extend(
            (trip_source(month, kind), partial(inspect_trips, kind=kind))
            for month in (months or cfg.study.months)
        )
        return [acquire(cfg.home, src, check, client, refresh=refresh) for src, check in assets]


def validate(cfg: Settings, kind: Kind = "yellow") -> dict[str, Any]:
    result = {
        LOOKUP.name: inspect_lookup(resolve(cfg.home, LOOKUP)),
        ZONES.name: inspect_shape(resolve(cfg.home, ZONES)),
    }
    for month in cfg.study.months:
        src = trip_source(month, kind)
        result[src.name] = inspect_trips(resolve(cfg.home, src), kind)
    return result
