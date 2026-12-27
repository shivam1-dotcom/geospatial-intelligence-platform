"""Fixed-location ECMWF IFS historical estimates, never future observations."""

from pathlib import Path

import httpx
import numpy as np
import pandas as pd

from geomind.config import Settings
from geomind.ingestion.registry import Source, acquire, resolve
from geomind.io import read_json

UNITS = {
    "temperature_2m": "°C",
    "relative_humidity_2m": "%",
    "rain": "mm",
    "snowfall": "cm",
    "wind_speed_10m": "km/h",
    "weather_code": "wmo code",
}
SOURCE = Source(
    "nyc-ifs-hourly.json",
    "https://archive-api.open-meteo.com/v1/archive?latitude=40.78&longitude=-73.97"
    "&start_date=2023-12-20&end_date=2024-07-01&hourly="
    + ",".join(UNITS)
    + "&models=ecmwf_ifs&timezone=GMT",
    "Open-Meteo, ECMWF IFS",
    "CC BY 4.0 data. Free endpoint for non-commercial use only",
    "Weather data by Open-Meteo and ECMWF. Historical IFS estimates, lagged and transformed by GeoMind.",
    "2023-12-20 to 2024-07-01 inclusive UTC",
    "One ~9 km model grid point near Manhattan",
    "Hourly",
    "Frozen study. Explicit refresh only",
    "open-meteo-ifs-v1",
)
DELAY = 12


def parse(path: Path) -> pd.DataFrame:
    payload = read_json(path)
    if payload["utc_offset_seconds"] != 0 or payload["hourly_units"] != {
        "time": "iso8601",
        **UNITS,
    }:
        raise ValueError("Unexpected time offset or weather units")
    if not (40.6 < payload["latitude"] < 40.95 and -74.15 < payload["longitude"] < -73.75):
        raise ValueError("Weather grid point outside study")
    table = pd.DataFrame(payload["hourly"])
    table.index = pd.to_datetime(table.pop("time"), utc=True)
    expected = pd.date_range("2023-12-20", "2024-07-02", inclusive="left", freq="h", tz="UTC")
    if not table.index.equals(expected) or set(table) != set(UNITS):
        raise ValueError("Unexpected weather grid or columns")
    table = table[list(UNITS)].astype("float32")
    if (
        not np.isfinite(table).all().all()
        or not table.relative_humidity_2m.between(0, 100).all()
        or (table[["rain", "snowfall", "wind_speed_10m"]] < 0).any().any()
        or not table.weather_code.between(0, 99).all()
    ):
        raise ValueError("Missing or out-of-range weather estimate")
    return table


def inspect(path: Path) -> dict:
    table = parse(path)
    raw = read_json(path)
    return {
        "hours": len(table),
        "units": UNITS,
        "latitude": raw["latitude"],
        "longitude": raw["longitude"],
        "start": table.index[0].isoformat(),
        "end": table.index[-1].isoformat(),
        "nonzero_rain_hours": int((table.rain > 0).sum()),
        "nonzero_snow_hours": int((table.snowfall > 0).sum()),
    }


def download(cfg: Settings, refresh: bool = False) -> dict:
    with httpx.Client(
        timeout=60, follow_redirects=True, headers={"User-Agent": "GeoMindAI/0.1 historical-study"}
    ) as client:
        return acquire(cfg.home, SOURCE, inspect, client, refresh=refresh)


def lagged(table: pd.DataFrame, issues: pd.DatetimeIndex, delay_hours: int = DELAY) -> pd.DataFrame:
    """Use the hour ending at or before issue minus delay. Never backfill from the future."""
    if delay_hours < 6 or issues.tz is None or table.index.tz is None or not table.index.is_unique:
        raise ValueError("Use aware times, unique weather rows and at least six hours of latency")
    observed = (issues.tz_convert("UTC") - pd.Timedelta(hours=delay_hours)).floor("h")
    out = table.reindex(observed)
    if out.isna().any().any():
        raise ValueError("Weather history missing for an issue")
    out.index = issues
    return out.add_prefix("lag_weather_")


def features(cfg: Settings, issues: pd.DatetimeIndex, delay_hours: int = DELAY) -> pd.DataFrame:
    return lagged(parse(resolve(cfg.home, SOURCE)), issues, delay_hours)
