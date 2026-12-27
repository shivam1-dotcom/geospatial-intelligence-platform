"""NYC DOT sensor links and vehicle counts. Keep these reporting systems distinct."""

import csv
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode

from geomind.config import Settings
from geomind.ingestion import open_nyc as nyc
from geomind.ingestion.registry import Source, acquire, resolve
from geomind.io import write_json

PROVIDER = "City of New York Department of Transportation"
SPEED = "i4gi-tjb9"
VOLUME = "7ym2-wayt"
START = date(2024, 5, 1)
END = date(2024, 7, 1)
DAYS = tuple(START + timedelta(days=i) for i in range((END - START).days))
SPEED_FIELDS = (
    "data_as_of",
    "link_id",
    "speed",
    "travel_time",
    "status",
    "link_name",
    "borough",
    "link_points",
)
COUNT_FIELDS = (
    "requestid",
    "boro",
    "yr",
    "m",
    "d",
    "hh",
    "mm",
    "vol",
    "segmentid",
    "wktgeom",
    "street",
    "fromst",
    "tost",
    "direction",
)
SPEED_SCHEMA = dict.fromkeys(SPEED_FIELDS, "text") | {"data_as_of": "calendar_date"}
COUNT_SCHEMA = {
    field: (
        "number"
        if field in {"requestid", "yr", "m", "d", "hh", "mm", "vol", "segmentid"}
        else "text"
    )
    for field in COUNT_FIELDS
}


def window(start: date, end: date) -> str:
    return f"data_as_of >= '{start}T00:00:00' and data_as_of < '{end}T00:00:00'"


def observations(day: date) -> Source:
    if day not in DAYS:
        raise ValueError("Outside verified DOT study period")
    return nyc.export(
        SPEED,
        "dot-speeds-" + day.strftime("%Y%m%d"),
        PROVIDER,
        day.isoformat(),
        "TRANSCOM sensor link, ordered latitude/longitude string",
        "As received, about five minutes",
        "NYC daily, frozen 2024 study",
        "dot-link-v1",
        SPEED_FIELDS,
        window(day, day + timedelta(days=1)),
        "data_as_of,link_id,speed,travel_time",
    )


def counts(month: int) -> Source:
    if not 1 <= month <= 6:
        raise ValueError("Outside verified recorder study period")
    return nyc.export(
        VOLUME,
        f"dot-atr-2024{month:02d}",
        PROVIDER,
        f"2024-{month:02d}",
        "LION segment and recorder point",
        "15-minute count interval",
        "NYC six-month metadata cycle",
        "dot-atr-v1",
        COUNT_FIELDS,
        f"yr=2024 and m={month}",
        "segmentid,d,hh,mm,direction,requestid",
    )


SHAPE_FIELDS = (
    "data_as_of",
    "link_id",
    "link_name",
    "borough",
    "encoded_poly_line",
    "link_points",
    "speed",
    "travel_time",
    "status",
)


def shapes() -> Source:
    """Freeze the initial topology. Avoid using the June evaluation outcomes to map links."""
    return nyc.export(
        SPEED,
        "dot-link-geometry",
        PROVIDER,
        "2024-05-01, first 10 local minutes",
        "Ordered encoded line per DOT link",
        "Snapshot of received reports",
        "Static study geography",
        "dot-geometry-v1",
        SHAPE_FIELDS,
        "data_as_of >= '2024-05-01T00:00:00' and data_as_of < '2024-05-01T00:10:00'",
        "data_as_of,link_id",
    )


def total() -> Source:
    params = {
        "$select": "count(*) as total,min(data_as_of) as first,max(data_as_of) as last,count(distinct link_id) as n",
        "$where": window(START, END),
    }
    return Source(
        "dot-link-totals.csv",
        f"{nyc.DOMAIN}/resource/{SPEED}.csv?{urlencode(params)}",
        PROVIDER,
        nyc.TERMS,
        PROVIDER,
        f"{START} through {END} exclusive",
        "All links",
        "Whole study",
        "Recompute on refresh",
        "dot-total-v1",
    )


def read_totals(path: Path) -> dict:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        if reader.fieldnames != ["total", "first", "last", "n"] or len(rows) != 1:
            raise ValueError("Unexpected citywide DOT totals")
        row = rows[0]
        if int(row["total"]) <= 0 or int(row["n"]) <= 0:
            raise ValueError("DOT aggregate is empty")
        return {
            "rows": int(row["total"]),
            "links": int(row["n"]),
            "first": row["first"],
            "last": row["last"],
        }


def download(cfg: Settings, refresh: bool = False) -> dict:
    """Resume at the first missing daily partition. Assert complete counts before downstream use."""
    cfg.init()
    with nyc.connection() as client:
        catalogs = [
            nyc.metadata(cfg, client, nyc.catalog(key, PROVIDER, label), schema, refresh)
            for key, label, schema in [
                (SPEED, "dot-link", SPEED_SCHEMA | {"encoded_poly_line": "text"}),
                (VOLUME, "dot-atr", COUNT_SCHEMA),
            ]
        ]
        receipt = acquire(cfg.home, total(), read_totals, client, refresh=refresh)
        geometry = nyc.download_table(cfg, client, shapes(), SHAPE_FIELDS, refresh)
        volumes = []
        for month in range(1, 7):
            v = nyc.download_table(cfg, client, counts(month), COUNT_FIELDS, refresh)
            volumes.append(v)
            print(v["name"], v["schema"]["rows"], flush=True)
        speeds = []
        for day in DAYS:
            s = nyc.download_table(cfg, client, observations(day), SPEED_FIELDS, refresh)
            speeds.append(s)
            print(s["name"], s["schema"]["rows"], flush=True)
    expected = read_totals(resolve(cfg.home, total()))
    n = sum(v["schema"]["rows"] for v in speeds)
    if n != expected["rows"]:
        raise ValueError(
            f"Partition sum {n} differs from independent provider count {expected['rows']}"
        )
    result = {
        "catalogs": catalogs,
        "aggregate": receipt,
        "geometry": geometry,
        "links": speeds,
        "counts": volumes,
    }
    summary = {
        "link_rows": n,
        "links": expected["links"],
        "partitions": len(speeds),
        "volume_rows": sum(v["schema"]["rows"] for v in volumes),
    }
    write_json(cfg.home / "silver" / "dot" / "downloads.json", result | {"summary": summary})
    return summary
