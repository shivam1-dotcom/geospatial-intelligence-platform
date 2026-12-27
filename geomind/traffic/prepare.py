"""Reconcile recorder counts and sensor reports into independent, time-aware datasets."""

import csv
import gzip
import math
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer

from geomind.config import NY, Settings
from geomind.ingestion import dot
from geomind.ingestion.open_nyc import table
from geomind.ingestion.registry import resolve
from geomind.io import checksum, fingerprint, read_json, staged, write_json
from geomind.traffic.links import catalog, proximity, select

TRAIN = 31 * 96
TEST = 45 * 96
BINS = len(dot.DAYS) * 96
COLUMNS = ["stamp", "link", "mph", "seconds"]
START = datetime(2024, 5, 1, tzinfo=NY)


def clean_day(
    path: Path, day: date, initial: dict[int, dict]
) -> tuple[pd.DataFrame, dict, set[int]]:
    """Count mutually exclusive reasons. Do not use the legacy status field as a quality code."""
    observed: set[int] = set()
    counts: Counter = Counter()
    statuses: Counter = Counter()
    retained = []
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file)
        if tuple(next(reader)) != dot.SPEED_FIELDS:
            raise ValueError("Bad speed schema")
        for timestamp, key, speed, t, flag, label, _, raw in reader:
            statuses[flag] += 1
            try:
                link = int(key)
                observed.add(link)
                current = datetime.fromisoformat(timestamp)
                x, y = float(speed), float(t)
            except (TypeError, OverflowError, ValueError):
                counts["parse"] += 1
                continue
            if current.date() != day or current.tzinfo is not None:
                counts["timestamp"] += 1
            elif not math.isfinite(x + y) or min(x, y) <= 0:
                counts["zero_negative_nonfinite"] += 1
            elif x < 2 or x > 100 or y < 5 or y > 3600:
                counts["extreme"] += 1
            elif link in initial and (
                initial[link]["raw"] != raw or initial[link]["name"] != label
            ):
                counts["changed_definition"] += 1
            else:
                retained.append((current, link, x, y))
    result = pd.DataFrame(retained, columns=COLUMNS)
    if result.empty:
        raise ValueError("No valid measurements for this day")
    result["stamp"] = pd.to_datetime(result["stamp"]).dt.tz_localize(NY)
    counts["identical_duplicates"] = int(result.duplicated().sum())
    result = result.drop_duplicates()
    if result.duplicated(["stamp", "link"]).any():
        # Conflicting values cannot be resolved from publication time. Exclude the whole pair.
        mask = result.duplicated(["stamp", "link"], keep=False)
        counts["conflicting_duplicates"] = int(mask.sum())
        result = result.loc[~mask]
    if len(result) + sum(counts.values()) != sum(statuses.values()):
        raise ValueError("Broken day balance")
    return (
        result,
        {
            "date": str(day),
            "rows": sum(statuses.values()),
            "retained": len(result),
            "exclusions": dict(counts),
            "status_counts": dict(statuses),
        },
        observed,
    )


def aggregate(frame: pd.DataFrame) -> pd.DataFrame:
    # Reported receipt timestamps are interpreted as local civil time. May and June have no DST transition.
    frame = frame.copy()
    frame["bin"] = ((frame.stamp - START).dt.total_seconds() // 900).astype(int)
    if not frame.bin.between(0, BINS - 1).all():
        raise ValueError("Invalid DOT timestamp bin")
    return (
        frame.groupby(["bin", "link"], sort=False)
        .agg(mph=("mph", "median"), seconds=("seconds", "median"), n=("mph", "size"))
        .reset_index()
    )


def recorder(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Treat the projected CRS as a documented study interpretation, checked against NYC bounds."""
    points = shapely.from_wkt(frame["wktgeom"].to_numpy(), on_invalid="ignore")
    transformer = Transformer.from_crs(2263, 4326, always_xy=True)
    x, y = transformer.transform(shapely.get_x(points), shapely.get_y(points))
    lon = np.asarray(x)
    lat = np.asarray(y)
    names = {"yr": "year", "m": "month", "d": "day", "hh": "hour", "mm": "minute"}
    parts = frame[list(names)].rename(columns=names).apply(pd.to_numeric, errors="coerce")
    stamp = pd.to_datetime(parts, errors="coerce").dt.tz_localize(
        NY, ambiguous="NaT", nonexistent="NaT"
    )
    values = pd.to_numeric(frame.vol, errors="coerce")
    invalid_time = (
        stamp.isna()
        | ~parts.minute.isin([0, 15, 30, 45])
        | ~parts.hour.between(0, 23)
        | ~parts.month.between(1, 6)
        | (parts.year != 2024)
    )
    bad_loc = ~((lon >= -74.30) & (lon <= -73.65) & (lat >= 40.46) & (lat <= 40.96))
    invalid_count = values.isna() | ~np.isfinite(values) | (values < 0) | (values % 1 != 0)
    problem = np.select(
        [invalid_time, bad_loc, invalid_count], ["timestamp", "location", "volume"], default="valid"
    )
    use = problem == "valid"
    out = frame.loc[
        use, ["segmentid", "direction", "requestid", "boro", "street", "fromst", "tost"]
    ].copy()
    out["stamp"] = stamp[use]
    out["vehicles"] = values[use].astype(int)
    out["lon"], out["lat"] = lon[use], lat[use]
    n = len(out)
    out = out.drop_duplicates()
    duplicates = n - len(out)
    why = Counter(problem.tolist())
    why.pop("valid", None)
    if len(out) + duplicates + sum(why.values()) != len(frame):
        raise ValueError("Broken recorder balance")
    return out, {
        "rows": len(frame),
        "retained": len(out),
        "excluded": dict(why),
        "duplicates": duplicates,
        "segments": int(out.segmentid.nunique()),
        "first": out.stamp.min().isoformat(),
        "last": out.stamp.max().isoformat(),
        "crs": "WKT assumed EPSG:2263 US survey feet, transformed to EPSG:4326 and range checked",
        "sample": "Request-specific 15-minute recorder counts. Unsampled intervals are missing.",
    }


def write_frame(path: Path, frame: pd.DataFrame) -> None:
    with staged(path) as tmp:
        frame.to_parquet(tmp, index=False, compression="zstd")


def process(cfg: Settings) -> dict:
    home = cfg.home
    root = home / "silver" / "dot"
    dest = home / "gold" / "traffic"
    report = read_json(root / "downloads.json")
    if "geometry" not in report:
        raise ValueError("Acquire the initial DOT link topology first")
    if resolve(home, dot.shapes()).parent.name != report["geometry"]["sha256"]:
        raise ValueError("Updated geometry file, rerun acquisition")
    with table(home, dot.shapes()) as stream:
        initial, geography = catalog(stream)
    parts = []
    audits = []
    observed: set[int] = set()
    for day, entry in zip(dot.DAYS, report["links"], strict=True):
        path = resolve(home, dot.observations(day))
        if path.parent.name != entry["sha256"]:
            raise ValueError("Updated daily report, rerun acquisition")
        frame, stats, daily_ids = clean_day(path, day, initial)
        observed.update(daily_ids)
        write_frame(root / "reports" / f"{day}.parquet", frame)
        parts.append(aggregate(frame))
        audits.append(stats)
    if (
        len(observed) != report["summary"]["links"]
        or sum(a["rows"] for a in audits) != report["summary"]["link_rows"]
    ):
        raise ValueError("Daily sensor observations differ from independent source counts")
    ids = sorted(observed)
    values = pd.concat(parts, ignore_index=True)
    del parts
    speed = np.full((BINS, len(ids)), np.nan, dtype="f")
    travel = np.full_like(speed, np.nan)
    n = np.zeros(speed.shape, dtype="uint16")
    rows = values.bin.to_numpy()
    cols = np.searchsorted(ids, values.link.to_numpy())
    speed[rows, cols] = values.mph.to_numpy()
    travel[rows, cols] = values.seconds.to_numpy()
    n[rows, cols] = values.n.to_numpy()
    del values
    keep, audit = select(initial, ids, speed, travel, TRAIN)
    if len(keep) < 5:
        raise ValueError("Insufficient defensible sensor links")
    links = [{k: v for k, v in initial[ids[j]].items() if k != "raw"} for j in keep]
    w = proximity(links)
    with staged(dest / "panel.npz") as tmp:
        np.savez_compressed(
            tmp, speed=speed[:, keep], seconds=travel[:, keep], n=n[:, keep], matrix=w
        )
    write_json(dest / "links.json", links)
    months = []
    for i in range(1, 7):
        src = resolve(home, dot.counts(i))
        if src.parent.name != report["counts"][i - 1]["sha256"]:
            raise ValueError("Updated count file")
        months.append(pd.read_csv(src, dtype="str", keep_default_na=False))
    recorded, volume = recorder(pd.concat(months, ignore_index=True))
    if volume["rows"] != report["summary"]["volume_rows"]:
        raise ValueError("Missing recorder rows")
    write_frame(dest / "recorders.parquet", recorded)
    errors: Counter = Counter()
    for row in audits:
        errors.update(row["exclusions"])
    info = {
        "study": "May–June 2024 link speeds, January–June recorder counts",
        "start": START.isoformat(),
        "train_until": TRAIN,
        "test_from": TEST,
        "provider": dot.PROVIDER,
        "license": dot.nyc.TERMS,
        "geometry": geography,
        "volume": volume,
        "quality": audit,
        "partitions": audits,
        "reports": report["summary"]["link_rows"],
        "excluded": dict(errors),
        "retained": sum(a["retained"] for a in audits),
        "modeled_links": len(keep),
        "model_measurements": int(n[:, keep].sum()),
        "model_observed_windows": int((n[:, keep] > 0).sum()),
        "model_windows": BINS * len(keep),
        "adjacent_pairs": int((w > 0).sum() // 2),
        "isolates": int((w.sum(axis=1) == 0).sum()),
        "files": {
            name: checksum(dest / name) for name in ("links.json", "recorders.parquet", "panel.npz")
        },
        "sources": [s["sha256"] for s in [report["geometry"], *report["links"], *report["counts"]]],
    }
    info["id"] = fingerprint(info)
    write_json(dest / "manifest.json", info)
    return info
