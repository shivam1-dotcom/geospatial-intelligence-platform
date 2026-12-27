"""Bounded historical observations. Only the inspected columns enter the warehouse."""

import csv
import io
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from geomind.config import Settings
from geomind.ingestion import open_nyc as portal
from geomind.ingestion.registry import Source, acquire
from geomind.io import fingerprint, write_json

YEARS = (2023, 2024)
PERIOD = "2023-01-01 through 2024-12-31"
AQS = "https://aqs.epa.gov/aqsweb/airdata/"
NODD = "https://noaa-ghcn-pds.s3.amazonaws.com/"
GAUGES = ("USW00014732", "USW00014734", "USW00094728", "USW00094741", "USW00094789")
TILES = {"n41w074": "20230227", "n41w075": "20221115"}
GHCN = ("ID", "DATE", "ELEMENT", "DATA_VALUE", "M_FLAG", "Q_FLAG", "S_FLAG", "OBS_TIME")
COLUMNS = tuple(
    (
        "State Code|County Code|Site Num|Parameter Code|POC|Latitude|Longitude|Datum|"
        "Parameter Name|Sample Duration|Pollutant Standard|Date Local|Units of Measure|Event Type|"
        "Observation Count|Observation Percent|Arithmetic Mean|1st Max Value|1st Max Hour|AQI|"
        "Method Code|Method Name|Local Site Name|Address|State Name|County Name|City Name|"
        "CBSA Name|Date of Last Change"
    ).split("|")
)


def air(year: int) -> Source:
    if year not in YEARS:
        raise ValueError("Unreviewed EPA year")
    name = f"daily_88101_{year}.zip"
    return Source(
        name,
        AQS + name,
        "US EPA",
        "Public domain, US EPA AQS",
        "US Environmental Protection Agency, Air Quality System Data Mart",
        f"Calendar {year}",
        "Monitor and sampling method at one site",
        "Daily, local",
        "Annual archive with revisions",
        "epa-88101-daily-v1",
    )


def noaa(station: str | None = None) -> Source:
    if station is not None and station not in GAUGES:
        raise ValueError("Unreviewed station")
    name = f"{station}.csv" if station else "ghcnd-stations.txt"
    return Source(
        name,
        NODD + ("csv/by_station/" if station else "") + name,
        "NOAA NCEI",
        "CC0 1.0 via NODD https://registry.opendata.aws/noaa-ghcn/",
        "GHCN-Daily, NOAA NCEI, via NOAA Open Data Dissemination",
        PERIOD + " selected from full station file"
        if station
        else "Station metadata at acquisition",
        "Weather station point",
        "Daily" if station else "Station inventory",
        "Daily archive with revisions",
        "ghcnd-nodd-csv-v1" if station else "ghcnd-fixed-width-v1",
    )


def dem(tile: str, suffix: str = "tif") -> Source:
    if tile not in TILES or suffix not in ("xml", "tif"):
        raise ValueError("Unreviewed elevation resource")
    stamp = TILES[tile]
    name = f"USGS_1_{tile}_{stamp}.{suffix}"
    url = f"https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/historical/{tile}/"
    return Source(
        name,
        url + name,
        "USGS",
        "US public domain with USGS standard disclaimer",
        "US Geological Survey 3D Elevation Program, describe modifications",
        f"Historical tile published {stamp}",
        "One arc second, NAD83, NAVD88 metres",
        "Multi-vintage mosaic",
        "Fixed historical edition",
        "3dep-1arc-" + suffix + "-v1",
    )


@contextmanager
def air_rows(path: Path, year: int) -> Iterator[Iterator[list[str]]]:
    name = f"daily_88101_{year}.csv"
    with zipfile.ZipFile(path) as z:
        if z.namelist() != [name] or z.getinfo(name).file_size > 800_000_000:
            raise ValueError("Unexpected EPA archive members or size")
        with z.open(name) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh, strict=True)
            if tuple(next(reader, ())) != COLUMNS:
                raise ValueError("Unexpected AirData fields")
            yield reader


def air_check(path: Path, year: int) -> dict:
    n = 0
    first, last = "9999", ""
    with air_rows(path, year) as rows:
        for n, row in enumerate(rows, 1):
            if (
                len(row) != len(COLUMNS)
                or row[3] != "88101"
                or not row[11].startswith(str(year) + "-")
            ):
                raise ValueError(f"Invalid EPA record {n}")
            first, last = min(row[11], first), max(row[11], last)
    if not n:
        raise ValueError("No PM2.5 observations")
    return {"rows": n, "fields": COLUMNS, "dates": [first, last], "parameter": "88101"}


def inventory(path: Path) -> dict:
    selected = {}
    with path.open(encoding="utf-8-sig") as f:
        for line in f:
            k = line[:11]
            if k in GAUGES:
                x, y = float(line[21:30]), float(line[12:20])
                if not (-74.5 < x < -73.48 and 40.28 < y < 41.18) or k in selected:
                    raise ValueError("Invalid or duplicate gauge in station inventory")
                selected[k] = {
                    "name": line[41:71].strip(),
                    "point": [x, y],
                    "state": line[38:40],
                    "elevation_m": float(line[31:37]),
                }
    if len(selected) != len(GAUGES):
        raise ValueError("Missing weather station metadata")
    return {"stations": selected}


def station_rows(path: Path, station: str) -> Iterator[list[str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.reader(f, strict=True)
        if tuple(next(rows, ())) != GHCN:
            raise ValueError("Unexpected station fields")
        for row in rows:
            if (
                len(row) != len(GHCN)
                or row[0] != station
                or len(row[1]) != 8
                or not row[1].isdigit()
            ):
                raise ValueError("Unexpected station or date")
            yield row


def station_check(path: Path, station: str) -> dict:
    n = selected = 0
    first, last = "99999999", ""
    for row in station_rows(path, station):
        n += 1
        first, last = min(row[1], first), max(row[1], last)
        if row[2] == "PRCP" and "20230101" <= row[1] < "20250101":
            selected += 1
    if not selected:
        raise ValueError("No precipitation for the study dates")
    return {"rows": n, "fields": GHCN, "dates": [first, last], "selected_prcp": selected}


def dem_info(path: Path, tile: str) -> dict:
    tree = ET.parse(path)
    meta = {
        k: tree.findtext(".//" + k)
        for k in (
            "title",
            "pubdate",
            "begdate",
            "enddate",
            "horizdn",
            "altdatum",
            "altunits",
            "accconst",
            "useconst",
        )
    }
    if (
        meta["pubdate"] != TILES[tile]
        or tile not in (meta["title"] or "")
        or meta["horizdn"] != "North American Datum of 1983"
        or meta["altdatum"] != "North American Vertical Datum of 1988"
        or meta["altunits"] != "meters"
        or not meta["begdate"]
        or not meta["enddate"]
    ):
        raise ValueError("Unknown elevation vintage or reference")
    return meta


def dem_check(path: Path, tile: str) -> dict:
    import rasterio as rio

    with rio.open(path) as ds:
        target = -int(tile[4:])
        if (
            ds.driver != "GTiff"
            or ds.dtypes != ("float32",)
            or ds.nodata != -999999
            or ds.shape != (3612, 3612)
            or ds.crs.to_epsg() != 4269
            or abs(ds.bounds.left + 6 / 3600 - target) > 1e-7
            or abs(ds.bounds.top - 6 / 3600 - 41) > 1e-7
            or any(abs(x - 1 / 3600) > 1e-9 for x in ds.res)
            or not ds.transform.is_rectilinear
            or ds.transform.e >= 0
            or ds.transform.a <= 0
        ):
            raise ValueError("Unexpected USGS elevation grid")
        return {
            "shape": ds.shape,
            "bounds": list(ds.bounds),
            "resolution": ds.res,
            "crs": ds.crs.to_string(),
            "nodata": ds.nodata,
            "dtype": ds.dtypes[0],
        }


PROVIDER = "FloodNet (New York University and The City University of New York), NYC DEP"
LOC = "kb2e-tjy3"
EVT = "aq7i-eu5q"
OBS = {
    "sensor_id": "text",
    "flood_start_time": "calendar_date",
    "flood_end_time": "calendar_date",
    "max_depth_inches": "number",
    "duration_mins": "number",
    "duration_above_4_inches_mins": "number",
}
SITE = {
    "sensor_id": "text",
    "sensor_name": "text",
    "latitude": "number",
    "longitude": "number",
    "date_installed": "calendar_date",
    "date_removed": "calendar_date",
    "tidally_influenced": "text",
    "lowest_point_height_delta_inches": "number",
    "borough": "text",
}


def flood(events: bool) -> Source:
    return portal.export(
        EVT if events else LOC,
        "flood-events" if events else "flood-locations",
        PROVIDER,
        PERIOD + " GMT" if events else "Installed through 2024",
        "Street sensor point",
        "One water event" if events else "Deployment",
        "Biweekly",
        "floodnet-nyc-v1",
        tuple(OBS if events else SITE),
        (
            "flood_start_time >= '2023-01-01T00:00:00' AND flood_start_time < '2025-01-01T00:00:00'"
            if events
            else "date_installed < '2025-01-01T00:00:00'"
        ),
        "flood_start_time,sensor_id" if events else "sensor_id",
    )


def specifications() -> Iterator[tuple[Source, Callable[[Path], dict]]]:
    from functools import partial

    for year in YEARS:
        yield air(year), partial(air_check, year=year)
    yield noaa(), inventory
    for station in GAUGES:
        yield noaa(station), partial(station_check, station=station)
    for tile in TILES:
        yield dem(tile, "xml"), partial(dem_info, tile=tile)
        yield dem(tile), partial(dem_check, tile=tile)


def download(
    cfg: Settings, output: Path, refresh: bool = False, mirror: Path | None = None
) -> dict:
    """A mirror may supply previously downloaded, unchanged federal files by their published names."""
    receipts = []
    with portal.connection() as client:
        for source, inspect in specifications():
            cached = (mirror / source.name) if mirror else None
            local = cached if cached and cached.is_file() else None
            print(source.name, flush=True)
            receipts.append(
                acquire(cfg.home, source, inspect, client, refresh=refresh, local=local)
            )
        for events in (False, True):
            source = flood(events)
            columns = OBS if events else SITE
            catalog = portal.catalog(EVT if events else LOC, PROVIDER, source.name.split(".")[0])
            receipts.append(portal.metadata(cfg, client, catalog, columns, refresh))
            receipts.append(portal.download_table(cfg, client, source, tuple(columns), refresh))
    hashes = {r["name"]: r["sha256"] for r in receipts}
    result = {
        "id": fingerprint(hashes),
        "files": len(hashes),
        "bytes": sum(r["bytes"] for r in receipts),
    }
    write_json(output, {**result, "sources": receipts})
    return result
