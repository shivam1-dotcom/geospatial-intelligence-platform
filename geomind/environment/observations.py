"""Create auditable station-day and event tables. Never use absence as a dry or clean reading."""

from collections import Counter
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from pyproj import Transformer

from geomind.environment import sources as s
from geomind.geospatial.population import persist
from geomind.ingestion import open_nyc as portal
from geomind.ingestion.registry import receipt, resolve
from geomind.io import checksum, fingerprint, read_json, verify_bundle, write_json

FILES = ("pm25.parquet", "precipitation.parquet", "events.parquet", "deployments.parquet")
LOCAL = (-74.50, 40.28, -73.48, 41.18)
DATES = pd.date_range("2023-01-01", "2024-12-31")
NAD83 = Transformer.from_crs(4269, 4326, always_xy=True)


def normal_day(value: str, fmt: str) -> str:
    parsed = datetime.strptime(value, fmt)
    if parsed.year not in s.YEARS or parsed.strftime(fmt) != value:
        raise ValueError("Unexpected environmental reporting day")
    return parsed.date().isoformat()


def pm25(rows: Iterable[list[str]]) -> tuple[list[dict], dict]:
    kept = []
    count: Counter[str] = Counter()
    seen = set()
    for row in rows:
        count["incoming"] += 1
        if row[0] not in ("36", "34", "09"):
            count["outside"] += 1
            continue
        x, y = float(row[6]), float(row[5])
        if not np.isfinite([x, y]).all():
            raise ValueError("Invalid monitor coordinates")
        if not (LOCAL[0] <= x <= LOCAL[2] and LOCAL[1] <= y <= LOCAL[3]):
            count["outside"] += 1
            continue
        if (
            row[3] != "88101"
            or row[12] != "Micrograms/cubic meter (LC)"
            or row[7] not in ("WGS84", "NAD83")
        ):
            raise ValueError("Unrecognized EPA parameter, unit or datum")
        if row[9] != "1 HOUR":
            count["other_duration"] += 1
            continue
        if row[20] in ("236", "238"):
            count["superseded"] += 1
            continue
        if row[13] not in ("Included", "None"):
            count["event_exclusion_variant"] += 1
            continue
        n, coverage = int(row[14]), float(row[15])
        if not (0 <= n <= 24 and 0 <= coverage <= 100):
            raise ValueError("Invalid daily completeness")
        if n < 18 or coverage < 75:
            count["incomplete"] += 1
            continue
        site = "".join(row[:3])
        day = normal_day(row[11], "%Y-%m-%d")
        value = float(row[16])
        if not np.isfinite(value) or not site.isdigit() or len(site) != 9:
            raise ValueError("Invalid station or hourly mean")
        if (day, site) in seen:
            raise ValueError("Repeated site day. Inspect co-located samplers before pooling.")
        seen.add((day, site))
        if row[7] == "NAD83":
            x, y = NAD83.transform(x, y)
        count["negative_retained"] += int(value < 0)
        count["exception_retained"] += int(row[13] == "Included")
        kept.append(
            {
                "station": site,
                "name": row[22] or site,
                "date": day,
                "lon": x,
                "lat": y,
                "pm25": value,
                "hours": n,
                "percent": coverage,
                "event": row[13],
                "method": row[20],
                "poc": row[4],
                "input_datum": row[7],
            }
        )
    return kept, dict(count)


def rainfall(rows: Iterable[list[str]], site: dict) -> tuple[list[dict], dict]:
    kept = []
    count: Counter[str] = Counter()
    seen = set()
    for row in rows:
        if row[2] != "PRCP" or not "20230101" <= row[1] < "20250101":
            continue
        count["selected"] += 1
        day = normal_day(row[1], "%Y%m%d")
        if day in seen:
            raise ValueError("Repeated precipitation record")
        seen.add(day)
        if row[5] or row[4] not in ("", "T") or row[3] in ("-9999", ""):
            count["rejected"] += 1
            continue
        amount = int(row[3])
        trace = row[4] == "T"
        if amount < 0 or (trace and amount != 0):
            raise ValueError("Invalid or contradictory precipitation measurement")
        count["trace"] += int(trace)
        count["missing_observation_time"] += int(not row[7])
        kept.append(
            {
                "station": row[0],
                "name": site["name"],
                "date": day,
                "lon": site["point"][0],
                "lat": site["point"][1],
                "precip_mm": amount / 10,
                "trace": trace,
                "m_flag": row[4],
                "q_flag": row[5],
                "s_flag": row[6],
                "hour": row[7] or None,
            }
        )
    return kept, dict(count)


def station_frame(rows: list[dict], value: str, checks: dict) -> tuple[pd.DataFrame, dict]:
    df = pd.DataFrame(rows)
    if df.empty or df.duplicated(["station", "date"]).any():
        raise ValueError("Missing or repeated station days")
    df["date"] = pd.to_datetime(df.date)
    group = df.groupby("station")
    if (group[["name", "lon", "lat"]].nunique() > 1).any().any():
        raise ValueError("Station changed location or name")
    observed = group.size()
    counts = df.groupby("date").size().reindex(DATES, fill_value=0)
    qa = {
        "audit": checks,
        "stations": len(observed),
        "station_days": len(df),
        "grid_cells_without_readings": int(len(observed) * len(DATES) - len(df)),
        "daily_station_range": [int(counts.min()), int(counts.max())],
        "coverage_days": observed.to_dict(),
        "summary_min_median_max": [
            float(df[value].min()),
            float(df[value].median()),
            float(df[value].max()),
        ],
    }
    return df.sort_values(["date", "station"]).reset_index(drop=True), qa


def floods(
    sites: Iterable[dict], events: Iterable[dict]
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    loc = pd.DataFrame(sites).replace({"": None})
    obs = pd.DataFrame(events)
    if loc.empty or obs.empty or loc.sensor_id.isna().any() or loc.sensor_id.duplicated().any():
        raise ValueError("Expected a unique inventory and a non-empty event archive")
    if not obs.sensor_id.isin(loc.sensor_id).all():
        raise ValueError("Unknown flood sensor")
    if not loc.tidally_influenced.isin(["Yes", "No"]).all():
        raise ValueError("Invalid tidal category")
    loc["tidal"] = loc.pop("tidally_influenced") == "Yes"
    for key in ("latitude", "longitude", "lowest_point_height_delta_inches"):
        loc[key] = pd.to_numeric(loc[key], errors="raise")
    loc = loc.rename(
        columns={
            "latitude": "lat",
            "longitude": "lon",
            "lowest_point_height_delta_inches": "offset_in",
        }
    )
    if not (
        loc.lat.between(40.45, 40.96)
        & loc.lon.between(-74.3, -73.65)
        & loc.offset_in.between(0, 1000)
    ).all():
        raise ValueError("Flood sensor outside NYC study bounds or invalid offset")
    for k in ("date_installed", "date_removed"):
        loc[k] = pd.to_datetime(loc[k], format="ISO8601").dt.normalize()
    if loc.date_installed.isna().any() or (loc.date_removed < loc.date_installed).any():
        raise ValueError("Invalid deployment period")
    for k in ("flood_start_time", "flood_end_time"):
        obs[k] = pd.to_datetime(obs[k], format="ISO8601", utc=True)
    for k in ("max_depth_inches", "duration_mins", "duration_above_4_inches_mins"):
        obs[k] = pd.to_numeric(obs[k], errors="raise")
        if (obs[k] < 0).any() or not np.isfinite(obs[k]).all():
            raise ValueError("Invalid flood duration or depth")
    t = obs.flood_start_time
    if not t.dt.year.isin(s.YEARS).all() or obs.duplicated(["sensor_id", "flood_start_time"]).any():
        raise ValueError("Repeated event or incorrect calendar range")
    seconds = (obs.flood_end_time - t).dt.total_seconds()
    err = (seconds / 60 - obs.duration_mins).abs()
    if not (
        (err <= 0.05) & (seconds > 0) & (obs.duration_above_4_inches_mins <= obs.duration_mins)
    ).all():
        raise ValueError("Inconsistent event timing")
    devices = loc.set_index("sensor_id")
    dates = t.dt.tz_localize(None).dt.normalize()
    if not dates.between(
        obs.sensor_id.map(devices.date_installed),
        obs.sensor_id.map(devices.date_removed).fillna(pd.Timestamp("2100-01-01")),
    ).all():
        raise ValueError("Event outside deployment dates")
    loc["full_2024"] = (loc.date_installed < "2024-01-01") & (
        loc.date_removed.isna() | (loc.date_removed >= "2025-01-01")
    )
    qa = {
        "deployments": len(loc),
        "reporting": int(obs.sensor_id.nunique()),
        "events": len(obs),
        "events_by_utc_year": {str(k): int(v) for k, v in t.dt.year.value_counts().items()},
        "full_2024": int(loc.full_2024.sum()),
        "tidal": int(loc.tidal.sum()),
        "maximum_duration_difference_seconds": float(err.max() * 60),
        "support": "Deployment windows only. No continuous heartbeat or verified dry intervals.",
    }
    return loc, obs, qa


def station_inputs(home: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    air_rows: list[dict] = []
    checks = {}
    for year in s.YEARS:
        with s.air_rows(resolve(home, s.air(year)), year) as source:
            values, checks[str(year)] = pm25(source)
        air_rows.extend(values)
    air, audit = station_frame(air_rows, "pm25", checks)
    metadata = s.inventory(resolve(home, s.noaa()))["stations"]
    rain_rows: list[dict] = []
    stats = {}
    for key in s.GAUGES:
        values, stats[key] = rainfall(
            s.station_rows(resolve(home, s.noaa(key)), key), metadata[key]
        )
        rain_rows.extend(values)
    rain, quality = station_frame(rain_rows, "precip_mm", stats)
    return air, rain, {"pm25": audit, "precipitation": quality}


def build(home: Path) -> dict:
    started = perf_counter()
    air, rain, qa = station_inputs(home)
    with portal.table(home, s.flood(False)) as sites, portal.table(home, s.flood(True)) as events:
        loc, obs, qa["floods"] = floods(sites, events)
    sources = [source for source, _ in s.specifications() if not source.name.startswith("USGS")] + [
        s.flood(True),
        s.flood(False),
    ]
    dest = home / "silver" / "environment"
    dest.mkdir(exist_ok=True, parents=True)
    for key, df in zip(FILES, (air, rain, obs, loc), strict=True):
        persist(df, dest / key)
    meta = {
        "qa": qa,
        "sources": {src.name: read_json(receipt(home, src))["sha256"] for src in sources},
        "period": s.PERIOD,
        "files": {name: checksum(dest / name) for name in FILES},
    }
    write_json(dest / "manifest.json", {**meta, "id": fingerprint(meta)})
    return {**verify_bundle(dest, FILES), "seconds": perf_counter() - started}
