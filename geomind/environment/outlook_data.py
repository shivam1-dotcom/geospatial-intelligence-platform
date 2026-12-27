"""A separate follow-up using Open-Meteo's two-day lead archive and four midnight gauges."""

from pathlib import Path
from urllib.parse import urlencode

import numpy as np
import pandas as pd
from pyproj import Geod

from geomind.environment import sources as s
from geomind.ingestion.open_nyc import connection
from geomind.ingestion.registry import Source, acquire, receipt, resolve
from geomind.io import fingerprint, read_json, write_json

MODELS = ("ecmwf_ifs025", "gfs_global")
METRIC = "precipitation_previous_day2"
SITES = tuple(k for k in s.GAUGES if k != "USW00094741")
DAYS = pd.date_range("2024-01-01", "2025-12-31")
UTC = pd.date_range("2024-01-01", "2026-01-01 23:00", freq="h")
GEO = Geod(ellps="WGS84")


def archive(model: str, locations: dict) -> Source:
    if model not in MODELS:
        raise ValueError("Unexpected archive model")

    def column(i: int) -> str:
        return ",".join(f"{locations[k]['point'][i]:.4f}" for k in SITES)

    params = {
        "latitude": column(1),
        "longitude": column(0),
        "hourly": METRIC,
        "start_date": "2024-01-01",
        "end_date": "2026-01-01",
        "models": model,
        "timezone": "UTC",
        "precipitation_unit": "mm",
    }
    provider = "ECMWF IFS open data" if model == MODELS[0] else "NOAA GFS Global"
    return Source(
        f"{model}-2024-01-01-2026-01-01-4.json",
        "https://previous-runs-api.open-meteo.com/v1/forecast?" + urlencode(params),
        "Open-Meteo, " + provider,
        "CC BY 4.0 data, free API for noncommercial use https://open-meteo.com/en/terms",
        "Weather forecasts by Open-Meteo and " + provider + ". Aggregated to daily totals.",
        "2024-01-01 through 2026-01-01 UTC",
        "IFS 0.25 degrees" if model == MODELS[0] else "GFS Global near 0.1 degree",
        "Hourly previous-day-2 archive, nominal 48-hour lead",
        "Frozen study. Explicit refresh only",
        "previous-day2-precip-mm-v1",
    )


def parse(path: Path, locations: dict) -> tuple[np.ndarray, dict]:
    records = read_json(path)
    matrix = []
    grid = []
    expected = UTC.strftime("%Y-%m-%dT%H:%M").to_list()
    if not isinstance(records, list) or len(records) != len(SITES):
        raise ValueError("Unexpected size of multi-point response")
    for idx, (r, k) in enumerate(zip(records, SITES, strict=True)):
        if (
            r.get("location_id", 0) != idx
            or r["utc_offset_seconds"] != 0
            or r["timezone"] not in ("GMT", "UTC")
            or r["hourly_units"] != {"time": "iso8601", METRIC: "mm"}
            or set(r["hourly"]) != {"time", METRIC}
            or r["hourly"]["time"] != expected
        ):
            raise ValueError("Unexpected lead, forecast clock, units or site order")
        point = [float(r["longitude"]), float(r["latitude"])]
        distance = GEO.inv(*locations[k]["point"], *point)[2] / 1000
        if not np.isfinite(distance) or distance > 24:
            raise ValueError("Forecast grid outside expected neighbourhood")
        values = np.asarray(r["hourly"][METRIC], float)
        good = np.isfinite(values)
        if (
            values.shape != (len(UTC),)
            or np.isinf(values).any()
            or (values[good] < 0).any()
            or not good.any()
        ):
            raise ValueError("Invalid precipitation samples")
        matrix.append(values)
        grid.append(
            {
                "station": k,
                "point": point,
                "distance_km": distance,
                "valid": int(good.sum()),
                "first": expected[np.flatnonzero(good)[0]],
                "last": expected[np.flatnonzero(good)[-1]],
            }
        )
    return np.column_stack(matrix), {
        "locations": grid,
        "variable": METRIC,
        "unit": "mm",
        "hours": len(UTC),
        "utc_start": expected[0],
        "utc_end": expected[-1],
    }


def totals(hourly: np.ndarray, offset: int = 5) -> np.ndarray:
    """UTC offset is hours west of Greenwich. Each timestamp closes the preceding hour."""
    if hourly.shape != (len(UTC), len(SITES)) or offset not in (4, 5):
        raise ValueError("Use four complete hourly vectors and one documented clock")
    start = offset + 1
    return hourly[start : start + len(DAYS) * 24].reshape(len(DAYS), 24, len(SITES)).sum(axis=1)


def gauges(home: Path) -> tuple[np.ndarray, dict]:
    obs = pd.DataFrame(index=DAYS, columns=SITES, dtype=float)
    counts = {}
    for key in SITES:
        source = s.noaa(key)
        records = s.station_rows(resolve(home, source), key)
        by_date: dict[str, float] = {}
        for row in records:
            if row[2] != "PRCP" or not "20240101" <= row[1] < "20260101":
                continue
            if row[1] in by_date:
                raise ValueError("Duplicate precipitation gauge day")
            if row[7] != "2400" or row[4] not in ("T", "") or row[5] or not row[3]:
                continue
            value = int(row[3])
            if value < 0 or (row[4] == "T" and value != 0):
                raise ValueError("Unexpected precipitation quantity")
            by_date[row[1]] = value / 10
        dates = pd.to_datetime(list(by_date), format="%Y%m%d")
        obs.loc[dates, key] = list(by_date.values())
        counts[key] = {"rows": len(dates), "sha256": read_json(receipt(home, source))["sha256"]}
    return obs.to_numpy(), counts


def inputs(
    home: Path, report: Path, mirror: Path | None = None, refresh: bool = False
) -> tuple[dict[str, np.ndarray], np.ndarray, dict]:
    locations = s.inventory(resolve(home, s.noaa()))["stations"]
    files = []
    hourly = {}
    with connection() as client:

        def inspect(path: Path) -> dict:
            return parse(path, locations)[1]

        for key in MODELS:
            source = archive(key, locations)
            local = mirror / source.name if mirror is not None else None
            files.append(
                acquire(
                    home,
                    source,
                    inspect,
                    client,
                    local=local if local and local.is_file() else None,
                    refresh=refresh,
                )
            )
            hourly[key] = parse(resolve(home, source), locations)[0]
    obs, counts = gauges(home)
    version = fingerprint({"sources": [row["sha256"] for row in files], "gauges": counts})
    metadata = {
        "id": version,
        "sources": files,
        "observations": counts,
        "sites": [{"id": k, **locations[k]} for k in SITES],
    }
    write_json(report, metadata)
    return hourly, obs, metadata
